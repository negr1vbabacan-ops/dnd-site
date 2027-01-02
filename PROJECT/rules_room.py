"""Deterministic starter D&D rules and durable room encounters."""

import json
import re
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

import class_powers
import combat_prose
import journey_map
import moves
from chapter_book import rivals
from d20_odds import attack_hits
from dice import crypto
from homelands import HOMELANDS
from npc_profiles import NPC_STATES
from openings import opening_for
from player_intent import DEFAULT_TARGET, GUEST_OBJECTS, PEDDLER, possible_guests
from portraits import FACE_SPECIES, PORTRAITS, art_file, fits
from reflex import words

from seats import LABELS as SEAT_LABELS
from seats import SEAT_ORDER

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules_encounters (
 scope TEXT PRIMARY KEY REFERENCES scenes(scope), data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rules_characters (
 world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, data TEXT NOT NULL,
 PRIMARY KEY(world,campaign,player)
);
CREATE TABLE IF NOT EXISTS rules_commands (
 scope TEXT NOT NULL REFERENCES scenes(scope), actor TEXT NOT NULL,
 key TEXT NOT NULL, input TEXT NOT NULL, result TEXT NOT NULL,
 PRIMARY KEY(scope,actor,key)
);
CREATE TABLE IF NOT EXISTS rules_score_rolls (
 world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, data TEXT NOT NULL,
 PRIMARY KEY(world,campaign,player)
);
CREATE TABLE IF NOT EXISTS rules_checks (
 scope TEXT PRIMARY KEY REFERENCES scenes(scope), data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rules_auto_checks (
 scope TEXT NOT NULL REFERENCES scenes(scope), player TEXT NOT NULL, skill TEXT NOT NULL,
 after_id INTEGER NOT NULL, PRIMARY KEY(scope,player,skill)
);
"""
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
# NPC demeanour as the table can see it. Observable bearing only: no numbers, no
# hidden intent, and an NPC with no witnessed history carries no label at all
# (AUTHENTICITY D01-D30: the screen never grades what the characters cannot see).
#: Ready-made sheets for the seats a table may have. The two extra seats keep the
#: same shape as the original pair so the rules engine needs no special case; a
#: table only ever sees the seats its scene authorizes (see ``_party``).
SHEETS = {
    "onur": {"hp": 12, "ac": 15, "stats": (3, 1, 2, 0, 0, 0), "weapon": (8, 3), "slots": 0, "potion": 1},
    "guest": {"hp": 10, "ac": 14, "stats": (0, 2, 2, 0, 3, 0), "weapon": (6, 0), "slots": 2, "potion": 1},
    "p3": {"hp": 11, "ac": 14, "stats": (2, 1, 2, 0, 1, 0), "weapon": (8, 2), "slots": 0, "potion": 1},
    "p4": {"hp": 9, "ac": 13, "stats": (1, 2, 1, 1, 2, 0), "weapon": (6, 2), "slots": 2, "potion": 1},
}
# Character creation lives in srd52 (SRD 5.2.1, D&D 5.5e). The names below stay
# importable for older callers.
from srd52 import (
    BACKGROUNDS,
    BREATH_DIE,
    BREATH_REACH,
    CLASSES,
    DAMAGE_LABELS,
    EQUIPMENT,
    LEVEL,
    LEVEL_CAP,
    ORIGIN_FEATS,
    SKILLS,
    SPECIES,
    SPECIES_RARITY,
    SPELL_LISTS,
    CharacterError,
    at_level,
    build_character,
    creator_options,
    daily_uses,
    roll_scores,
)

PEOPLES_PATH = Path(__file__).parent / "WORLDS" / "vaelthar" / "PEOPLES_REACTIONS.json"


@lru_cache(maxsize=1)
def peoples_lore():
    """LB43: public first reactions and rumours for the 24 non-SRD peoples."""
    try:
        return json.loads(PEOPLES_PATH.read_text(encoding="utf-8")).get("halklar", {})
    except (OSError, ValueError):
        return {}


def _label(table, key):
    """Display name of a stored key; sheets saved before SRD 5.2.1 keep their raw key."""
    value = table.get(key)
    if isinstance(value, dict):
        return value["name"]
    return value[0] if isinstance(value, (tuple, list)) else value or key


def lucky(sheet, roll, reroll):
    """Halfling Luck (SRD 5.2.1): a 1 on a D20 Test is rolled again, new roll stands."""
    return reroll() if roll == 1 and sheet.get("species") == "halfling" and "edition" in sheet else roll


def speed(sheet):
    return sheet.get("speed", 30)


def character_name(party, actor):
    return party[actor].get("build", {}).get("name", SEAT_LABELS[actor])


ENEMY = {"initiative": 1, "hit": 3, "weapon": (6, 1), "save": 1, "edition": 2014}
#: Level 4'e kadar Bardic Inspiration ve Cutting Words zarı.
INSPIRED = 6
#: Who can stand on the other side of a fight (KR16). Only the bandit wants one. ``holds``:
#: fights back against whoever attacked, never kills, stops when the attacks stop.
#: ``flees``: runs instead of fighting. HP and AC live in ``player_intent.ROLE_STATS``.
FOES = {
    "enemy": ENEMY,
    "guard": {**ENEMY, "temper": "holds"},
    "companion": {**ENEMY, "temper": "holds"},
    "worker": {**ENEMY, "initiative": 0, "save": 0, "temper": "flees"},
}


#: Class'ı olmayan hazır karakterin level başına kazandığı can (d10 gibi: 6 + CON'suz).
PRESET_HP = 6

#: Attacks and their reach in feet; a weapon reaches 5.
REACH = {
    "fire_bolt": 120,
    "eldritch_blast": 120,
    "hunters_mark": 90,
    "breath_weapon": BREATH_REACH,
    "scorching_ray": 120,
    "shatter": 60,
    "divine_spark": 30,
    "quickened_spell": 120,
    "magic_missile": 120,
    "guiding_bolt": 120,
}
#: Slot harcamayan saldırı büyüleri.
CANTRIPS = {"fire_bolt": "Fire Bolt", "eldritch_blast": "Eldritch Blast"}
STRIKES = {"attack", "shove", "breath_weapon", "quickened_spell", *CANTRIPS, *class_powers.AIMED, *class_powers.FISTS}
#: Söylenince sırası gelene dek bekletilen, zarla çözülen saldırılar. Action Surge söylenince iki kez vurulur.
DECLARED = {"attack", "action_surge", *CANTRIPS, *class_powers.AIMED}
SPELL_ATTACKS = {"scorching_ray", "quickened_spell", "guiding_bolt", *CANTRIPS}
MELEE_WEAPON = {"attack", "reckless", "divine_smite"}
#: İyileştirme büyüsü → slot seviyesi.
CURES = {"cure_wounds": 1, "cure_wounds_2": 2}
#: Wild Shape'teyken yapılamayanlar (SRD 5.2.1: hayvan hâlinde büyü yok).
CASTS = {*SPELL_ATTACKS, *CURES, "shatter", "thunderwave", "magic_missile"}
#: Preserve Life level başına bu kadar can dağıtır.
PRESERVED = 5


def foe_stats(scene, foe):
    """The foe's rules plus the name this table knows them by."""
    opening = opening_for(scene)
    if foe == DEFAULT_TARGET:
        return {**FOES["enemy"], "name": opening["enemy"]["name"], "object": opening["enemy"]["accusative"]}
    visitor = next((person for person in possible_guests(scene) if person.id == foe), None)
    if visitor:
        rival = rivals().get(foe)
        role = {**ENEMY, **rival["rules"], "weapon": tuple(rival["rules"]["weapon"])} if rival else FOES["worker"]
        return {
            **role,
            "name": visitor.name,
            "object": GUEST_OBJECTS[foe],
            "retreat": opening["retreat"],
        }
    role = (
        "worker" if foe == PEDDLER else next(role for role in ("guard", "companion", "worker") if opening[role] == foe)
    )
    person = next(item for item in opening["entities"] if item["id"] == foe)
    return {**FOES[role], "name": person["name"], "object": person["object"], "retreat": opening["retreat"]}


#: Silahlı rakibin canı, karşısındaki oyuncu sayısına göre. SRD Bandit'i (11) ilk
#: iyi vuruşta düşüyordu; dövüş iki üç tur sürsün diye tek kişiye 16, her yeni oyuncuda daha çok. Ölçüm: tools/combat_difficulty.py.
FOE_HP = {1: 16, 2: 32, 3: 44, 4: 56}
#: Sonraki bölümlerin silahlı rakibinin canı: karşısındaki her oyuncu için, grubun level'ı başına. Büyüyle dövüşen
#: class'lar daha az vurduğundan daha az can getirir; yoksa iki büyücünün dövüşü iki savaşçınınkinin iki katı sürerdi.
RIVAL_HP, GENTLE_HP = 11, 7
#: Rakip yarı cana indiğinde grubun canı hâlâ bu oranın üstündeyse kendini sakınmayı bırakır: silahı iki zarla vurur.
#: Böylece güçlü ikili de tehlikeyi görür, zor dayanan grubun dövüşü ağırlaşmaz. Ölçüm: tools/combat_difficulty.py.
FRESH = 0.6


def foe_strikes(fighters: int) -> int:
    """Rakibin sırasındaki hamle sayısı: iki ve daha çok kişiyle çevrilince iki ayrı kişiye vurur."""
    return 2 if fighters > 1 else 1


#: Can çubuğunun kademe sayısı. Oyuncuya can, hasar ya da yüzde değil, yalnız bu kaba kademe gider.
#: Haydudun 8 canı var: kademe can sayısına yaklaşırsa çubuk gerçek canı ele verir.
HEALTH_STEPS = 5


def health_step(start, now):
    """Kaba can kademesi. İlk yara hep görünür; ayakta kalan rakip 1'in altına inmez."""
    if now <= 0:
        return 0
    if now >= start:
        return HEALTH_STEPS
    return max(1, min(round(now * HEALTH_STEPS / start), HEALTH_STEPS - 1))


def foe_id(fight):
    """Fights saved before KR16 have no foe on record: they were all with the bandit."""
    return fight.get("foe", DEFAULT_TARGET)


from v4_turn import bounded_check


def check_success(die, modifier, dc):
    return die + modifier >= dc


def mode_roll(d20, advantage=False, disadvantage=False):
    first = d20()
    if advantage == disadvantage:
        return first
    return (max if advantage else min)(first, d20())


def hurt(pc, damage, critical=False):
    if damage <= 0 or pc["dead"]:
        return
    if damage - pc["hp"] >= pc["max_hp"]:
        pc["hp"], pc["dead"] = 0, True
    elif pc["hp"] == 0:
        pc["stable"] = False
        pc["failures"] += 2 if critical else 1
        pc["dead"] = pc["failures"] >= 3
    else:
        pc["hp"] = max(0, pc["hp"] - damage)
        if pc["hp"] == 0 and pc.get("relentless"):
            # Orc Relentless Endurance (SRD 5.2.1): not killed outright → 1 HP, once per Long Rest.
            pc["hp"], pc["relentless"] = 1, False
            return "relentless"
    if pc["hp"] == 0:
        pc["prone"] = True
        pc["dodge"] = False


def heal(pc, amount):
    if pc["dead"]:
        raise ValueError("Ölmüş karakter iyileştirme ile dönmez.")
    pc["hp"] = min(pc["max_hp"], pc["hp"] + amount)
    pc["successes"], pc["failures"], pc["stable"] = 0, 0, False


def death_save(pc, roll):
    if roll == 20:
        heal(pc, 1)
    elif roll >= 10:
        pc["successes"] += 1
        if pc["successes"] == 3:
            pc["stable"], pc["successes"], pc["failures"] = True, 0, 0
    else:
        pc["failures"] += 2 if roll == 1 else 1
        pc["dead"] = pc["failures"] >= 3


class Report(list):
    """What happened, twice: ``facts`` for the DM model and the prose the table reads."""

    def __init__(self, *lines):
        super().__init__(lines)
        self.facts = list(lines)

    def tell(self, fact, prose=None):
        self.facts.append(fact)
        self.append(prose or fact)

    def result(self, **more):
        return {"text": " ".join(self), "facts": " ".join(self.facts), **more}


def rested(pc, sheet):
    """Long Rest (SRD 5.2.1): can, spell slot ve günlük kullanımlar döner. Ölüye uygulanmaz."""
    pc.update(
        hp=pc["max_hp"],
        slots=sheet["slots"],
        stable=False,
        prone=False,
        successes=0,
        failures=0,
        spent={},
        **daily_uses(sheet),
    )


_THROWN_AND_SAID = re.compile(r"\batiyorum\b.*\bdiyorum\b")


class RulesRoom:
    def __init__(self, store, d20, die=None):
        self.store = store
        self.d20 = d20
        # Fall back to the store's dice source so an injected seed reaches every
        # roll, not just initiative and attacks.
        source = getattr(store, "dice", None) or crypto()
        self.die = die or source.die

    @staticmethod
    def _scope(scene):
        return json.dumps(scene)

    def _load(self, db, scene):
        row = db.execute("SELECT data FROM rules_encounters WHERE scope=?", (self._scope(scene),)).fetchone()
        return json.loads(row["data"]) if row else None

    def _load_for(self, db, scene, player):
        """Bu oyuncunun gördüğü savaş: başka yerde süren savaş ona görünmez."""
        fight = self._load(db, scene)
        if not fight or fight["ended"] or player not in self._table_seats(db, scene):
            return fight
        near = self.store.vision.near(db, scene, player)
        return fight if {player, *near} & set(fight["position"]) else None

    def fight_running(self, scene, player=None) -> bool:
        """``player`` verilirse yalnız onun bulunduğu yerdeki savaş."""
        with self.store._transaction() as db:
            fight = self._load_for(db, scene, player) if player else self._load(db, scene)
        return bool(fight and not fight["ended"])

    # --- bekleyen kontroller: koltuk başına bir tane, tek satırda ---
    def _checks(self, db, scene) -> dict[str, dict]:
        row = db.execute("SELECT data FROM rules_checks WHERE scope=?", (self._scope(scene),)).fetchone()
        packed = json.loads(row["data"]) if row else {}
        checks = packed["many"] if "many" in packed else {packed["player"]: packed} if packed else {}
        return {seat: check for seat, check in checks.items() if not self._misheard(db, scene, check)}

    def _misheard(self, db, scene, check) -> bool:
        """27 Aralık 2026'ya kadar "pelerini atıyorum ve diyorum ki" Insight isteği sanılıyordu; o zar masada beklemez."""
        if check.get("auto") != "player" or check.get("skill") != "insight" or check.get("topic"):
            return False
        from roll_intent import detect

        row = db.execute(
            """SELECT said.text FROM rules_commands AS offer JOIN table_messages AS said
            ON offer.key='auto-check:' || said.id AND said.scope=offer.scope
            WHERE offer.scope=? AND offer.actor='dm' AND offer.input=? ORDER BY said.id DESC LIMIT 1""",
            (self._scope(scene), json.dumps(check, sort_keys=True)),
        ).fetchone()
        return bool(row) and bool(_THROWN_AND_SAID.search(words(row["text"]))) and detect(row["text"]) is None

    def _keep_checks(self, db, scene, checks):
        """Tek kontrol eski biçimiyle yazılır: önceki sürüm de okuyabilsin."""
        db.execute("DELETE FROM rules_checks WHERE scope=?", (self._scope(scene),))
        if checks:
            packed = next(iter(checks.values())) if len(checks) == 1 else {"many": checks}
            db.execute("INSERT INTO rules_checks VALUES (?,?)", (self._scope(scene), json.dumps(packed)))

    def _spend_checks(self, db, scene, seats):
        checks = self._checks(db, scene)
        if set(checks) & set(seats):
            self._keep_checks(db, scene, {seat: check for seat, check in checks.items() if seat not in seats})

    def join(self, db, scene, seat):
        """Savaşın sürdüğü yere giren, sıranın sonuna eklenir."""
        fight = self._load(db, scene)
        if not fight or fight["ended"] or seat in fight["position"]:
            return
        if not set(self.store.vision.near(db, scene, seat)) & set(fight["position"]):
            return
        party = self._party(db, scene)
        if party[seat]["dead"]:
            return
        fight["order"].append(seat)
        fight["position"][seat] = 0
        self._save(db, scene, fight, party)
        self._log(db, scene, f"dm:join:{uuid4().hex}", f"{character_name(party, seat)} dövüşün içine giriyor.", seat)

    @staticmethod
    def _fresh(actor, sheet=None):
        sheet = sheet or SHEETS[actor]
        return {
            "hp": sheet["hp"],
            "max_hp": sheet["hp"],
            "potion": sheet["potion"],
            "slots": sheet["slots"],
            "stable": False,
            "dead": False,
            "prone": False,
            "dodge": False,
            "successes": 0,
            "failures": 0,
            **RulesRoom._daily(sheet),
        }

    @staticmethod
    def _daily(sheet):
        """Uses a Long Rest restores (SRD 5.2.1): Breath Weapon, Relentless Endurance, free casts."""
        return daily_uses(sheet)

    def _table_seats(self, db, scene):
        """Seats at this table, in canonical order.

        The scene's own audience is the authority: a two-seat room keeps exactly
        its two seats in the party, and a four-seat room adds the two extra seats
        without ever showing a seat that was not invited.
        """
        row = db.execute("SELECT visible_to FROM scenes WHERE scope=?", (self._scope(scene),)).fetchone()
        invited = set(json.loads(row["visible_to"])) if row is not None else set()
        return [seat for seat in SEAT_ORDER if seat in invited and seat in SHEETS]

    def _party(self, db, scene):
        stored = db.execute(
            "SELECT player,data FROM rules_characters WHERE world=? AND campaign=?", (scene.world_id, scene.campaign_id)
        )
        state = {row["player"]: json.loads(row["data"]) for row in stored}
        return {actor: state.get(actor, self._fresh(actor)) for actor in self._table_seats(db, scene)}

    def adventure_modifier(self, db, scene, actor, ability):
        build = self._party(db, scene)[actor].get("build")
        return build["stats"][ABILITIES.index(ability)] if build else 2

    def called(self, db, scene, actor) -> str | None:
        """Oyuncunun karakterine verdiği ad; hazır karakterle oturan koltukta None."""
        return self._party(db, scene).get(actor, {}).get("build", {}).get("name")

    def sheets(self, scene) -> dict[str, dict]:
        """Koltuk -> oyuncunun kendi kurduğu karakter kâğıdı; hazır karakterle oturan koltuk yoktur."""
        with self.store._transaction() as db:
            party = self._party(db, scene)
        return {seat: pc["build"] for seat, pc in party.items() if "name" in pc.get("build", {})}

    def _open_sheet(self, db, scene, actor) -> bool:
        """Bu koltuk kendi karakterini kaydedebilir mi? Kapanan bölüm, dinlenme ya da savaş hazır karaktere
        de satır yazar; o satır oyuncunun kendi karakteri değildir, sihirbazdaki oyuncunun önünü kesmez."""
        row = db.execute(
            "SELECT data FROM rules_characters WHERE world=? AND campaign=? AND player=?",
            (scene.world_id, scene.campaign_id, actor),
        ).fetchone()
        if row is None:
            return True
        pc = json.loads(row["data"])
        if "build" in pc or pc["dead"]:
            return False
        # Yaralı hazır karakter dövüşün ortasında dinç biriyle değişmez.
        fight = self._load(db, scene)
        fighting = fight and not fight["ended"] and actor in fight["position"]
        return not fighting or pc["hp"] == pc["max_hp"]

    @staticmethod
    def unready(db, scene) -> set:
        """Masanın beklemeyeceği koltuklar: ölenler ve yeni karakterini henüz yaratmakta olanlar."""
        pcs = {
            row["player"]: json.loads(row["data"])
            for row in db.execute(
                "SELECT player,data FROM rules_characters WHERE world=? AND campaign=?",
                (scene.world_id, scene.campaign_id),
            )
        }
        out = {seat for seat, pc in pcs.items() if pc.get("dead") and seat in SHEETS}
        for alias, pc in pcs.items():
            seat = alias.partition(".")[0]
            if alias in SHEETS or "left_at" not in pc or "build" in pcs.get(seat, {}):
                continue
            # Hazır karakterle sürdürmeyi seçen, ilk sözüyle hikâyeye döner.
            spoke = db.execute(
                "SELECT 1 FROM table_messages WHERE scope=? AND author=? AND channel='character' AND id>?",
                (json.dumps(scene), seat, pc["left_at"]),
            ).fetchone()
            out |= set() if spoke else {seat}
        return out

    def create_character(self, scene, actor, form):
        if actor not in SHEETS:
            raise PermissionError("Karakteri kendi oyuncu koltuğunda oluştur.")
        with self.store._transaction(write=True) as db:
            rolled = db.execute(
                "SELECT data FROM rules_score_rolls WHERE world=? AND campaign=? AND player=?",
                (scene.world_id, scene.campaign_id, actor),
            ).fetchone()
            build = build_character(form, json.loads(rolled[0]) if rolled else None)
            portrait = form.get("portrait") or ""
            if portrait and portrait not in PORTRAITS:
                raise CharacterError("Listedeki yüzlerden birini seç.")
            if portrait and not fits(portrait, build["species"], form.get("species_custom") or ""):
                raise CharacterError("Bu yüz halkına uymuyor; listedekilerden birini seç.")
            if portrait:
                build["portrait"] = portrait
            self.store._load_scene(db, self._scope(scene), actor)
            if not self._open_sheet(db, scene, actor):
                raise ValueError("Bu kampanyada kayıtlı karakterin var. Mevcut kayıt korundu.")
            # Sonradan gelen ya da ölenin yerine geçen, grubun kazandığı level'da başlar.
            build = at_level(build, self.party_level(db, scene))
            pc = self._fresh(actor, build)
            pc["build"] = build
            db.execute(
                """INSERT INTO rules_characters VALUES (?,?,?,?)
                ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data""",
                (scene.world_id, scene.campaign_id, actor, json.dumps(pc)),
            )
            journey_map.start_with(self.store, db, scene, actor, build)

    @staticmethod
    def party_level(db, scene) -> int:
        """Bu kampanyada ulaşılan en yüksek level; ölen ve ayrılan karakterler de sayılır."""
        rows = db.execute(
            "SELECT data FROM rules_characters WHERE world=? AND campaign=?", (scene.world_id, scene.campaign_id)
        )
        pcs = [json.loads(row["data"]) for row in rows]
        return max((pc.get("build", pc).get("level", LEVEL) for pc in pcs), default=LEVEL)

    def advance_party(self, db, scene, level):
        """Kapanan bölüm grubu ``level``'a çıkarır (milestone). Ölüye ve zaten orada olana dokunmaz."""
        for actor, pc in self._party(db, scene).items():
            if pc["dead"]:
                continue
            old = pc.get("build", {"hp": pc["max_hp"], "slots": pc["slots"]})
            if "build" in pc:
                new = at_level(old, level)
            elif pc.get("level", LEVEL) < min(level, LEVEL_CAP):  # hazır karakterin class'ı yoktur: yalnız canı artar
                rise = min(level, LEVEL_CAP) - pc.get("level", LEVEL)
                new = {**old, "hp": old["hp"] + PRESET_HP * rise}
                pc["level"] = min(level, LEVEL_CAP)
            else:
                continue
            if new is old:
                continue
            if "build" in pc:
                pc["build"] = new
            rise = new["hp"] - old["hp"]
            pc["max_hp"] += rise
            pc["hp"] += rise if pc["hp"] else 0  # baygın olan level ile ayılmaz
            pc["slots"] += new["slots"] - old["slots"]
            db.execute(
                """INSERT INTO rules_characters VALUES (?,?,?,?)
                ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data""",
                (scene.world_id, scene.campaign_id, actor, json.dumps(pc)),
            )

    def forget_character(self, scene, actor):
        """A seat handed back before play began: its next holder starts with a blank sheet."""
        with self.store._transaction(write=True) as db:
            db.execute(
                "DELETE FROM rules_characters WHERE world=? AND campaign=? AND player=?",
                (scene.world_id, scene.campaign_id, actor),
            )
            db.execute(
                "DELETE FROM rules_score_rolls WHERE world=? AND campaign=? AND player=?",
                (scene.world_id, scene.campaign_id, actor),
            )
            self.store.goods.forget(db, scene, actor)

    def roll_scores(self, scene, actor):
        """4d6 drop lowest, six times, by the server's die. One roll per seat and campaign:
        asking again returns the same six numbers (no fishing for better scores)."""
        if actor not in SHEETS:
            raise PermissionError("Zarları kendi oyuncu koltuğunda at.")
        with self.store._transaction(write=True) as db:
            key = (scene.world_id, scene.campaign_id, actor)
            row = db.execute(
                "SELECT data FROM rules_score_rolls WHERE world=? AND campaign=? AND player=?", key
            ).fetchone()
            if row:
                return json.loads(row[0])
            if not self._open_sheet(db, scene, actor):
                raise ValueError("Bu kampanyada kayıtlı karakterin var.")
            scores = roll_scores(self.die)
            db.execute("INSERT INTO rules_score_rolls VALUES (?,?,?,?)", (*key, json.dumps(scores)))
            return scores

    def long_rest(self, scene, key):
        """DM's Long Rest: HP, spell slots and once-per-rest uses come back (not for the dead)."""
        with self.store._transaction(write=True) as db:

            def once():
                fight = self._load(db, scene)
                if fight and not fight["ended"]:
                    raise ValueError("Savaş sürerken uzun dinlenme yapılamaz.")
                party = self._party(db, scene)
                for actor, pc in party.items():
                    if pc["dead"]:
                        continue
                    sheet = pc.get("build", SHEETS[actor])
                    rested(pc, sheet)
                for actor, pc in party.items():
                    db.execute(
                        """INSERT INTO rules_characters VALUES (?,?,?,?)
                        ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data""",
                        (scene.world_id, scene.campaign_id, actor, json.dumps(pc)),
                    )
                self.foe_rests(db, scene)
                return {"text": "Grup uzun dinlenmeyi tamamladı."}

            return self._record(db, scene, "dm", key, {"long_rest": True}, once)

    def foe_rests(self, db, scene):
        """Geri çekilen grup dinlenirse yarım kalan dövüşün rakibi de dinlenir; yoksa her zor dövüş bedavaya gelir."""
        fight = self._load(db, scene)
        if not fight or not fight.get("retreated"):
            return
        foe = foe_id(fight)
        if not self._enemy(db, scene, foe)["hp"] or foe in self.store.captives.rows(db, scene):
            return
        if foe == DEFAULT_TARGET:
            db.execute("UPDATE scenes SET hp=checkpoint_hp WHERE scope=?", (self._scope(scene),))
        else:
            db.execute(
                "UPDATE combat_targets SET hp=checkpoint_hp WHERE scope=? AND target_id=?", (self._scope(scene), foe)
            )

    def rest_alone(self, scene, actor):
        """Oturum arasında tek oyuncunun Long Rest'i. Kâğıdı olmayan koltuğa satır yazılmaz
        (karakter oluşturma açık kalır), ölü dinlenmez."""
        with self.store._transaction(write=True) as db:
            row = db.execute(
                "SELECT data FROM rules_characters WHERE world=? AND campaign=? AND player=?",
                (scene.world_id, scene.campaign_id, actor),
            ).fetchone()
            pc = json.loads(row["data"]) if row else None
            if pc is None or pc["dead"]:
                return
            rested(pc, pc.get("build", SHEETS[actor]))
            db.execute(
                "UPDATE rules_characters SET data=? WHERE world=? AND campaign=? AND player=?",
                (json.dumps(pc), scene.world_id, scene.campaign_id, actor),
            )
            self.foe_rests(db, scene)

    def rest_on_the_road(self, db, scene):
        """Günler süren yolda herkes uyur: kayıtlı ve sağ karakterler Long Rest almış sayılır."""
        for row in db.execute(
            "SELECT player, data FROM rules_characters WHERE world=? AND campaign=?",
            (scene.world_id, scene.campaign_id),
        ).fetchall():
            pc = json.loads(row["data"])
            if pc["dead"] or row["player"] not in SHEETS:
                continue
            rested(pc, pc.get("build", SHEETS[row["player"]]))
            db.execute(
                "UPDATE rules_characters SET data=? WHERE world=? AND campaign=? AND player=?",
                (json.dumps(pc), scene.world_id, scene.campaign_id, row["player"]),
            )

    def travellers(self, db, scene) -> list[str]:
        """Yola çıkan sağ karakterlerin oyuncunun verdiği adları; hazır kâğıdın adı yoktur."""
        party = self._party(db, scene)
        return [pc["build"]["name"] for pc in party.values() if not pc["dead"] and pc.get("build", {}).get("name")]

    def condition(self, scene, actor):
        """``"dead"``, ``"down"`` (0 HP) ya da ayaktaysa None."""
        with self.store._transaction() as db:
            pc = self._party(db, scene).get(actor)
        return None if pc is None else "dead" if pc["dead"] else None if pc["hp"] else "down"

    def fallen(self, scene) -> dict[str, str]:
        """Ölen oyuncu karakterleri: koltuk ya da emekli kimlik -> ad."""
        with self.store._transaction() as db:
            party = self._party(db, scene)
            rows = db.execute(
                "SELECT player, data FROM rules_characters WHERE world=? AND campaign=? ORDER BY rowid",
                (scene.world_id, scene.campaign_id),
            ).fetchall()
        dead = {row["player"]: pc for row in rows if (pc := json.loads(row["data"])).get("dead")}
        return {
            who: character_name(party, who) if who in party else pc.get("build", {}).get("name") or "Bir yol arkadaşı"
            for who, pc in dead.items()
        }

    def retire_character(self, scene, actor, alias, *, name=None, died=False):
        """LB29: after play the sheet stays in the story under the departed character's
        retired id; the seat's next holder creates their own character."""
        with self.store._transaction(write=True) as db:
            db.execute(
                "UPDATE rules_characters SET player=? WHERE world=? AND campaign=? AND player=?",
                (alias, scene.world_id, scene.campaign_id, actor),
            )
            if died:  # yeni karakter gelene kadar masa bu koltuğu beklemez (``unready``)
                last = db.execute("SELECT MAX(id) FROM table_messages WHERE scope=?", (self._scope(scene),)).fetchone()[
                    0
                ]
                db.execute(
                    "UPDATE rules_characters SET data=json_set(data,'$.left_at',?) "
                    "WHERE world=? AND campaign=? AND player=?",
                    (last or 0, scene.world_id, scene.campaign_id, alias),
                )
            self.store.goods.forget(db, scene, actor, heir=alias)
            # LB30: a fight in progress loses the departed character; the next holder
            # of the chair is not dropped into it (they join the next encounter).
            verb = "savaş alanında kaldı" if died else "savaştan çekildi"
            self._drop(db, scene, {actor: name or "Bir yol arkadaşı"}, "retire:" + alias, verb)

    def withdraw(self, scene, leavers, *, keep_last=False):
        """Take seats nobody holds out of the running fight; ``leavers`` maps seat -> name.

        ``keep_last``: a seat its owner can come back to (the host's, or a fixed table's)
        stays when no other fighter could go on, so the fight waits instead of ending.
        """
        with self.store._transaction(write=True) as db:
            if keep_last:
                fight = self._load(db, scene)
                if not fight or fight["ended"]:
                    return False
                party = self._party(db, scene)
                if not any(
                    seat not in leavers and not party[seat]["dead"] and not party[seat]["stable"]
                    for seat in fight["position"]
                    if seat in party
                ):
                    return False
            return self._drop(db, scene, leavers, "withdraw:" + uuid4().hex)

    def empty_fighters(self, scene, taken):
        """Seats in the running fight that nobody at the table holds."""
        with self.store._transaction() as db:
            fight = self._load(db, scene)
        if not fight or fight["ended"]:
            return ()
        return tuple(seat for seat in fight["position"] if seat != "enemy" and seat not in taken)

    def _drop(self, db, scene, leavers, key, verb="savaştan çekildi"):
        # An open check of someone who left would block every later check at the table.
        self._spend_checks(db, scene, leavers)
        fight = self._load(db, scene)
        if not fight or fight["ended"]:
            return False
        gone = [seat for seat in leavers if seat in fight["position"]]
        if not gone:
            return False
        current = self._current(fight)
        for seat in gone:
            if seat in fight["order"]:
                removed = fight["order"].index(seat)
                fight["order"].pop(removed)
                if removed < fight["index"]:
                    fight["index"] -= 1
            del fight["position"][seat]
            fight.get("declared", {}).pop(seat, None)
        party = self._party(db, scene)
        messages = Report(*(f"{leavers[seat]} {verb}." for seat in gone))
        if current in gone:
            # Their turn ends with them; the next in order acts now.
            fight["index"] -= 1
            self._next(fight, party)
            self._automatic(db, scene, fight, party, messages)
        self._save(db, scene, fight, party, messages)
        self._log(db, scene, "dm:" + key, " ".join(messages), next(iter(gone)))
        return True

    def _log(self, db, scene, key, text, near=None):
        """``near``: satırı yalnız bu oyuncunun yanındakiler duyar; yoksa herkes."""
        said = db.execute(
            "INSERT INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
            (self._scope(scene), "internal-rules:" + key, text),
        )
        if near:
            self.store._heard(db, scene, said.lastrowid, near)

    def _record(self, db, scene, actor, key, action, execute, *, quiet=False):
        packed = json.dumps(action, sort_keys=True)
        prior = db.execute(
            "SELECT input,result FROM rules_commands WHERE scope=? AND actor=? AND key=?",
            (self._scope(scene), actor, key),
        ).fetchone()
        if prior:
            if prior["input"] != packed:
                raise ValueError("Bir şey ters gitti. Sayfayı yenileyip yeniden dene.")
            return json.loads(prior["result"])
        result = execute()
        db.execute(
            "INSERT INTO rules_commands VALUES (?,?,?,?,?)",
            (self._scope(scene), actor, key, packed, json.dumps(result)),
        )
        if not quiet:
            # Savaşın ve kontrolün sözü, geçtiği yerde duyulur; uzun dinlenme bütün masanındır.
            fight = self._load(db, scene) if {"start", "skip"} & set(action) else None
            fighter = next((seat for seat in fight["position"] if seat != "enemy"), None) if fight else None
            self._log(
                db,
                scene,
                actor + ":" + key,
                result["text"],
                action.get("player") or fighter or (actor != "dm" and actor),
            )
        return result

    @staticmethod
    def _come_round(fight, party, messages):
        """Biten dövüşte 0 HP'de kalıp ölmeyen 1 HP ile ayılır. SRD'nin 1d4 saatlik beklemesi atlanır:
        savaş dışında ölüm zarı yok, oyuncu yoksa dinlenmeye kadar oyunun dışında kalırdı."""
        for actor in fight["position"]:
            pc = party.get(actor)
            if pc is None or pc["dead"]:
                continue
            pc["prone"] = False
            if not pc["hp"]:
                pc.update(hp=1, stable=False, successes=0, failures=0)
                messages.tell(f"{character_name(party, actor)} güçlükle kendine geldi.")

    def _save(self, db, scene, fight, party, messages=None):
        if messages is not None and fight["ended"]:
            self._come_round(fight, party, messages)
        db.execute(
            """
            INSERT INTO rules_encounters VALUES (?,?)
            ON CONFLICT(scope) DO UPDATE SET data=excluded.data
        """,
            (self._scope(scene), json.dumps(fight)),
        )
        for actor, pc in party.items():
            if fight and actor not in fight["position"]:
                continue  # not in this fight: their sheet (or its absence) stays as it is
            db.execute(
                """
                INSERT INTO rules_characters VALUES (?,?,?,?)
                ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data
            """,
                (scene.world_id, scene.campaign_id, actor, json.dumps(pc)),
            )

    def _enemy(self, db, scene, foe):
        row = self.store._load_scene(db, self._scope(scene))
        return self.store._load_combat_target(db, scene, row, self._target(scene, foe))

    def _size_up(self, db, scene, party, foe):
        """Yara almamış silahlı rakip, karşısındaki gruba denk bir canla başlar."""
        if self._wounds(db, scene, foe):
            return
        count = min(sum(not pc["dead"] for pc in party.values()), max(FOE_HP))
        if foe != DEFAULT_TARGET:
            standing = [pc.get("build", {}) for pc in party.values() if not pc["dead"]]
            each = [GENTLE_HP if one.get("archetype") in class_powers.GENTLE else RIVAL_HP for one in standing]
            hp = sum(each) * self.party_level(db, scene)
            db.execute(
                "UPDATE combat_targets SET hp=?, checkpoint_hp=? WHERE scope=? AND target_id=?",
                (hp, hp, self._scope(scene), foe),
            )
            return
        hp = FOE_HP[count]
        # Açılıştaki rakibin canı sahne satırındadır (game_store._combat_profile).
        db.execute("UPDATE scenes SET hp=?, checkpoint_hp=? WHERE scope=?", (hp, hp, self._scope(scene)))

    def _wounds(self, db, scene, foe):
        return db.execute(
            """SELECT json_extract(payload,'$.hp_before') hp FROM mutations
            WHERE scope=? AND json_extract(payload,'$.target_id') IS ? AND json_extract(payload,'$.damage')>0
            ORDER BY sequence""",
            (self._scope(scene), self._target(scene, foe)),
        ).fetchall()

    def _foe_health(self, db, scene, fight):
        """Rakibin çubuğu; rakip savaşı bırakıp gittiyse çubuk da yoktur."""
        if not fight:
            return None
        foe = foe_id(fight)
        now = self._enemy(db, scene, foe)["hp"]
        if fight["ended"] and now:
            return None
        hits = self._wounds(db, scene, foe)
        start = hits[0]["hp"] if hits else now
        return {
            "id": foe,
            "name": foe_stats(scene, foe)["name"],
            "step": health_step(start, now),
            "steps": HEALTH_STEPS,
            "hits": len(hits),  # kademe değişmese de isabet görünsün
        }

    def _target(self, scene, foe):
        """The store's id for the foe; the opponent of a scene without named targets has none."""
        return self.store._primary_target(scene) if foe == DEFAULT_TARGET else foe

    def start(
        self,
        scene,
        key,
        distance,
        seated=None,
        foe=DEFAULT_TARGET,
        declared=None,
        opening=None,
        lethal=(),
        gone=(),
        starter=None,
    ):
        """``seated``: seats somebody holds. An empty chair is never in the fight (its
        turn would never end). None means every invited seat. ``foe``: DEFAULT_TARGET or one of the scene's people.
        ``declared``: {seat: attack} already said aloud, rolled when that seat's turn comes.
        ``lethal``: seats that said they mean to kill; everybody else's melee blows knock out.
        ``gone``: seats whose player dropped; their open dice are put away. ``starter``: who drew first."""
        with self.store._transaction(write=True) as db:

            def start_once():
                old = self._load(db, scene)
                story = self.store.adventure._row(db, scene)
                # The bandit is fought once; a person who stood down or fled can be attacked again.
                # So can a beaten opponent who came round (captives.py).
                held = foe in self.store.captives.rows(db, scene)
                once = foe == DEFAULT_TARGET and not held and not (old or {}).get("retreated")
                spent = old and (not old["ended"] or once and foe == foe_id(old))
                if spent or not self._enemy(db, scene, foe)["hp"]:
                    raise ValueError("Burada yeni karşılaşma açılamıyor.")
                if db.execute(
                    """
                    SELECT 1 FROM rules_encounters
                    WHERE json_extract(scope,'$[0]')=? AND json_extract(scope,'$[1]')=?
                    AND json_extract(data,'$.ended')=0 LIMIT 1
                """,
                    (scene.world_id, scene.campaign_id),
                ).fetchone():
                    raise ValueError("Bu kampanyada sürmekte olan bir karşılaşma var.")
                party = self._party(db, scene)
                if seated is not None:
                    party = {seat: pc for seat, pc in party.items() if seat in seated}
                # Yeni karakterini yaratmakta olan savaşa girmez; sırası gelse oynayamazdı.
                waiting = {seat for seat in self.unready(db, scene) if not party.get(seat, {}).get("dead")}
                party = {seat: pc for seat, pc in party.items() if seat not in waiting}
                # Rakibin karşısında olmayan, başka odadaki arkadaş bu savaşta değildir.
                there = self._target(scene, foe)
                party = {
                    seat: pc
                    for seat, pc in party.items()
                    if there not in (self.store.vision.away(db, scene, seat) or ())
                }
                if not any(p["hp"] for p in party.values()):
                    raise ValueError("Oyuncu karakterleri karşılaşmaya hazır değil.")
                # Kopan oyuncu zarını atamaz; düşen ve ölen de. Beklenen zarları savaşı tutmaz.
                silent = {seat for seat, pc in party.items() if seat in gone or pc["dead"] or not pc["hp"]}
                for seat in silent:
                    self.store.adventure.cancel_pending(db, scene, seat)
                self._spend_checks(db, scene, silent)
                holding = ({*self.store.adventure.waiting(story), *self._checks(db, scene)} & set(party)) - silent
                if holding and starter not in holding and starter is not None:
                    names = " ve ".join(character_name(party, seat) for seat in party if seat in holding)
                    raise ValueError(f"Önce açık bir zar var: {names} zarını atınca yeniden dene.")
                if holding:
                    raise ValueError("Masada bekleyen bir zar var. Önce o atılmalı.")
                for pc in party.values():
                    pc["dodge"] = False
                if foe == DEFAULT_TARGET or foe in rivals():
                    self._size_up(db, scene, party, foe)
                # Alert (origin feat) adds the Proficiency Bonus to Initiative.
                stats = {
                    actor: party[actor].get("build", SHEETS[actor])["stats"][1]
                    + (
                        party[actor]["build"].get("proficiency", 2)
                        if "alert" in party[actor].get("build", {}).get("feats", ())
                        else 0
                    )
                    for actor in party
                }
                stats["enemy"] = foe_stats(scene, foe)["initiative"]
                initiative = {
                    # Initiative is a Dexterity check, so Halfling Luck applies to it (KR08).
                    actor: (
                        (lucky(party[actor].get("build", {}), self.d20(), self.d20) if actor != "enemy" else self.d20())
                        + mod,
                        mod,
                    )
                    for actor, mod in stats.items()
                    if actor == "enemy" or not party[actor]["dead"]
                }
                order = sorted(initiative, key=lambda actor: (-initiative[actor][0], -initiative[actor][1], actor))
                fight = {
                    "foe": foe,
                    "provoked": [],
                    "declared": dict(declared or {}),
                    "lethal": sorted(lethal),
                    "order": order,
                    "index": 0,
                    "round": 1,
                    "position": {**{seat: 0 for seat in party}, "enemy": distance},
                    "enemy_prone": False,
                    "action": False,
                    "bonus": False,
                    "ended": False,
                    "death_roll": False,
                }
                first = order[0]
                fight["distance"] = speed(party[first].get("build", {})) if first in party else 30
                db.execute("DELETE FROM attack_permissions WHERE scope=?", (self._scope(scene),))
                messages = Report(opening or "Savaş sırası belirlendi.")
                self._automatic(db, scene, fight, party, messages)
                self._save(db, scene, fight, party, messages)
                self._overheard(db, scene, party, key)
                return messages.result()

            action = {"start": distance} if foe == DEFAULT_TARGET else {"start": distance, "foe": foe}
            return self._record(db, scene, "dm", key, action, start_once)

    def _overheard(self, db, scene, fighters, key):
        """Başka yerde duranlara savaşın yalnız sesi ulaşır."""
        near = {name for seat in fighters for name in self.store.vision.near(db, scene, seat)}
        for seat in set(self._table_seats(db, scene)) - near:
            if noise := self.store.vision.ripple(db, scene, seat, "fight", True):
                self.store.adventure._say(db, scene, f"fight:{key}:{seat}", noise, seats=(seat,))

    @staticmethod
    def _current(fight):
        return fight["order"][fight["index"]]

    def _next(self, fight, party):
        fight["index"] += 1
        if fight["index"] == len(fight["order"]):
            fight["index"] = 0
            fight["round"] += 1
        actor = self._current(fight)
        fight.update(
            action=False,
            bonus=False,
            death_roll=False,
            disengaged=None,
            distance=speed(party[actor].get("build", {})) if actor in party else 30,
        )
        fight.pop("surge", None)
        # Süresi geçen Advantage söner; düşen druid kendi hâline döner.
        fight["edge"] = {seat: until for seat, until in fight.get("edge", {}).items() if until >= fight["round"]}
        fight["wild"] = {seat: left for seat, left in fight.get("wild", {}).items() if party[seat]["hp"]}
        if actor == "enemy":
            fight["reacted"] = False
        fight["exposed"] = [seat for seat in fight.get("exposed", ()) if seat != actor]
        if actor in party:
            party[actor]["dodge"] = False

    def _automatic(self, db, scene, fight, party, messages):
        # Only those in the fight count: a chair taken mid-fight joins the next one (LB30).
        fighters = {name: pc for name, pc in party.items() if name in fight["position"]}
        foe = foe_stats(scene, foe_id(fight))
        if not self._enemy(db, scene, foe_id(fight))["hp"]:
            fight["ended"] = True
            return
        if self._all_down(fight, fighters, foe, messages):
            return
        while True:
            if self._called_off(fight, party, fighters, messages):
                return
            withdrawn = fight.get("withdrawn", ())
            actor = self._current(fight)
            if actor in party and actor not in withdrawn and not party[actor]["dead"] and not party[actor]["stable"]:
                return
            if actor == "enemy" and "temper" in foe:
                self._person_acts(scene, fight, party, foe, messages)
                if fight["ended"]:
                    return
            elif actor == "enemy":
                targets = [name for name, pc in fighters.items() if pc["hp"] > 0 and name not in withdrawn]
                if targets:
                    targets.sort(
                        key=lambda name: (abs(fight["position"].get(name, 0) - fight["position"]["enemy"]), name)
                    )
                    self._foe_strikes(scene, fight, party, targets[0], foe, messages)
                    # İkinci hamle yalnız yanına kadar gelmiş başka birine: uzakta duran güvendedir.
                    for other in targets[1 : foe_strikes(len(fighters))]:
                        if abs(fight["position"].get(other, 0) - fight["position"]["enemy"]) <= 5:
                            self._foe_strikes(scene, fight, party, other, foe, messages)
                else:
                    messages.tell(f"{foe['name']} ayakta kalan bir rakip görmeyince mesafesini koruyor.")
            # Only fighters count here too: a chair that joined mid-fight must not keep an
            # all-down fight alive (the loop would otherwise never find anyone to act).
            if self._all_down(fight, fighters, foe, messages):
                return
            self._next(fight, party)

    @staticmethod
    def _all_down(fight, fighters, foe, messages) -> bool:
        """Ayakta ya da ölüm zarı atan kimse kalmadıysa dövüş kaybedilmiştir."""
        if not all(pc["dead"] or pc["stable"] for pc in fighters.values()):
            return False
        fight["ended"] = True
        if foe_id(fight) == DEFAULT_TARGET:  # bölüm rakibinin kazanınca ne yaptığı yazılıdır (chapters._lost)
            fight["retreated"] = True  # yeniden karşısına çıkılabilir
            alive = not any(pc["dead"] for pc in fighters.values())
            messages.tell("Grup dövüşü kaybetti. Karşılaşma bitti.", combat_prose.beaten(foe, alive=alive))
        return True

    @staticmethod
    def _called_off(fight, party, fighters, messages) -> bool:
        """Ayakta kalan herkes geri çekildiyse savaş biter; kimse kovalamaz, düşen arkadaş geride bırakılmaz."""
        withdrawn = [seat for seat in fight.get("withdrawn", ()) if party[seat]["hp"] > 0]
        if not withdrawn or any(pc["hp"] > 0 and seat not in withdrawn for seat, pc in fighters.items()):
            return False
        for seat, pc in fighters.items():
            if not pc["hp"] and not pc["dead"]:
                pc["stable"] = True
                name = character_name(party, seat)
                messages.tell(f"{name} geri çekilirken taşındı; durumu dengede.", f"{name} yerde bırakılmıyor.")
        fight.update(ended=True, retreated=True)
        messages.tell("Grup geri çekildi, kimse peşlerinden gelmedi. Karşılaşma bitti.", combat_prose.RETREATED)
        return True

    def _slips_away(self, scene, fight, party, player, messages):
        """Opportunity Attack (SRD 5.2.1): Disengage etmeden menzilden çıkana, rakibin tepkisi varsa tek darbe."""
        foe = foe_stats(scene, foe_id(fight))
        if "temper" in foe or fight.get("reacted") or fight.get("disengaged") == player or fight["enemy_prone"]:
            return
        fight["reacted"] = True
        name = character_name(party, player)
        messages.tell(f"{name} uzaklaşırken {foe['name']} fırsatı kullandı.", combat_prose.turned_back(foe, name))
        self._foe_swing(scene, fight, party, player, foe, messages)

    def _foe_strikes(self, scene, fight, party, target, foe, messages):
        """The foe closes in and, within reach, swings once at ``target``."""
        before, after = fight["position"]["enemy"], fight["position"].get(target, 0)
        reach = 15 if fight["enemy_prone"] else 30
        fight["enemy_prone"] = False
        gap = abs(before - after)
        movement = min(reach, max(0, gap - 5))
        fight["position"]["enemy"] += movement if after > before else -movement
        if abs(fight["position"]["enemy"] - after) > 5:
            messages.tell(f"{foe['name']} size doğru yaklaşıyor.", combat_prose.closing_in(foe, fight["round"]))
            return
        self._foe_swing(scene, fight, party, target, foe, messages)

    def _foe_swing(self, scene, fight, party, target, foe, messages):
        """One blow at somebody already within reach."""
        pc, name = party[target], character_name(party, target)
        sapped = fight.pop("sapped", False)
        roll = mode_roll(self.d20, pc["prone"] or target in fight.get("exposed", ()), pc["dodge"] or sapped)
        sheet = pc.get("build", SHEETS[target])
        armor = class_powers.WOLF["ac"] if target in fight.get("wild", ()) else class_powers.armor(sheet)
        hit = attack_hits(roll, armor, foe["hit"])
        if hit and roll != 20:
            hit = not self._cutting_words(fight, party, foe, roll + foe["hit"] - armor, messages)
        messages.tell(
            f"{foe['name']} {name} karakterine hamle yaptı. Darbe {'isabet etti' if hit else 'ıskaladı'}.",
            combat_prose.foe_blow(scene, foe_id(fight), foe, name, self._beat(fight), hit=hit),
        )
        if not hit:
            return
        sides, bonus = foe["weapon"]
        dice = (1 + bool(fight.get("fury"))) * (2 if roll == 20 else 1)
        damage = sum(self.die(sides) for _ in range(dice)) + bonus
        if target in fight.get("raging", ()):
            damage //= 2  # Rage: silah hasarına Resistance
        damage = self._deflected(fight, target, sheet, name, damage, messages)
        if not damage:
            return
        damage = self._hide(fight, target, name, damage, messages)
        spares = "temper" in foe
        # Knocking a creature out (SRD 5.2.1): the blow stops at 0 HP and the target is stable.
        endured = hurt(pc, min(damage, pc["hp"]) if spares else damage, roll == 20)
        self._hold_mark(fight, target, pc, damage, messages)
        if endured == "relentless":
            messages.tell(f"{name} yere düşmeyi reddetti ve ayakta kaldı.")
        if pc["hp"] == 0:
            pc["stable"] = pc["stable"] or spares
            messages.tell(f"{name} " + ("öldü." if pc["dead"] else "bilincini kaybetti."))
            if spares:
                messages.tell(f"{foe['name']} son darbeyi indirmedi.")

    def _deflected(self, fight, player, sheet, name, damage, messages) -> int:
        """Deflect Attacks (SRD 5.2.1): monk turda bir kez, tepkisiyle darbeyi saptırır."""
        if not class_powers.is_at(sheet, "monk", 3) or fight.get("deflected", {}).get(player) == fight["round"]:
            return damage
        fight["deflected"] = {**fight.get("deflected", {}), player: fight["round"]}
        damage = max(0, damage - self.die(10) - sheet["stats"][1] - sheet["level"])
        messages.tell(
            f"{name} Deflect Attacks ile darbeyi {'hafifletti' if damage else 'tamamen saptırdı'}.",
            combat_prose.deflected(name, whole=not damage),
        )
        return damage

    @staticmethod
    def _hide(fight, player, name, damage, messages) -> int:
        """Wild Shape: önce hayvanın geçici canı gider; kalan hasar oyuncuya geçer."""
        wild = fight.get("wild", {})
        if player not in wild:
            return damage
        left = max(0, damage - wild[player])
        fight["wild"] = {**wild, player: max(0, wild[player] - damage)}
        return left

    def _hold_mark(self, fight, player, pc, damage, messages):
        """Concentration (SRD 5.2.1): yara alan ranger CON save'i tutturamazsa Hunter's Mark söner."""
        if player not in fight.get("marking", ()):
            return
        if pc["hp"]:
            sheet = pc["build"]
            bonus = sheet["stats"][2] + (sheet.get("proficiency", 2) if "con" in sheet.get("saves", ()) else 0)
            if check_success(lucky(sheet, self.d20(), self.d20), bonus, max(10, damage // 2)):
                return
        fight["marking"] = [seat for seat in fight["marking"] if seat != player]
        messages.tell("Acı dikkati dağıttı; Hunter's Mark söndü.")

    @staticmethod
    def _use(fight, slot):
        """Eylemi harcar; Action Surge'ün verdiği fazladan eylem varsa önce o gider."""
        if slot != "action" or not fight.pop("surge", False):
            fight[slot] = True

    @staticmethod
    def _check_slot(fight, sheet, check):
        """Dövüşte zar eylem ister; Thief'in Fast Hands'i Sleight of Hand'i bonus action yapar."""
        quick = check.get("skill") == "sleight_of_hand" and class_powers.is_at(sheet, "rogue", 3)
        return "bonus" if quick and not fight["bonus"] else "action"

    def _cutting_words(self, fight, party, foe, margin, messages) -> bool:
        """College of Lore: ayakta bir bard, zarı çevirebilecekse, inen darbeyi bir lafla şaşırtır."""
        if margin > 5:
            return False
        for seat in fight["position"]:
            pc = party.get(seat)
            sheet = (pc or {}).get("build", {})
            if (
                not pc
                or not pc["hp"]
                or seat in fight.get("withdrawn", ())
                or fight.get("quipped", {}).get(seat) == fight["round"]
                or not class_powers.is_at(sheet, "bard", class_powers.SUBCLASS_LEVEL)
                # Son hak kendiliğinden gitmez: onu arkadaşına vermek oyuncunun kararıdır.
                or class_powers.left(pc, sheet, "inspiration") <= (class_powers.pools(sheet)["inspiration"] > 1)
            ):
                continue
            class_powers.spend(pc, sheet, "inspiration")
            fight["quipped"] = {**fight.get("quipped", {}), seat: fight["round"]}
            turned = self.die(INSPIRED) > margin
            name = character_name(party, seat)
            messages.tell(
                f"{name} Cutting Words kullandı" + ("; darbe şaştı." if turned else " ama darbe yine geldi."),
                combat_prose.quip(foe, name, turned=turned),
            )
            if turned:
                return True
        return False

    @staticmethod
    def _edge(fight, seat, rounds=1):
        """``seat``'in rakibe sonraki vuruşu Advantage alır; ``rounds`` tur içinde kullanılmazsa söner."""
        fight["edge"] = {**fight.get("edge", {}), seat: fight["round"] + rounds}

    @staticmethod
    def _spend_edge(fight, player) -> bool:
        """Bekleyen Advantage varsa bu vuruşa harcanır: önce oyuncunun kendisininki, sonra herkese açık olan."""
        edge = dict(fight.get("edge", {}))
        fight["edge"] = edge
        return any(edge.pop(seat, 0) >= fight["round"] for seat in (player, "any") if seat in edge)

    def _lifted(self, fight, player, short) -> bool:
        """Bardic Inspiration: kaçan zara 1d6 eklenir; yetmeyecekse harcanmaz."""
        if player not in fight.get("inspired", ()) or not 0 < short <= INSPIRED:
            return False
        fight["inspired"] = [seat for seat in fight["inspired"] if seat != player]
        return self.die(INSPIRED) >= short

    @staticmethod
    def _beat(fight):
        """Counts blows so that the prose varies without spending a die."""
        fight["beat"] = fight.get("beat", -1) + 1
        return fight["beat"]

    def _person_acts(self, scene, fight, party, foe, messages):
        """A person who never wanted this fight (KR16): answers only whoever attacked since
        their last turn, and ends it once a whole round passes without an attack."""
        attackers = [seat for seat in fight["provoked"] if seat in fight["position"] and party[seat]["hp"] > 0]
        fight["provoked"] = []
        if not attackers and fight["round"] == 1:
            # The declared attack may still be waiting for its turn.
            messages.tell(f"{foe['name']} geri çekilip gard aldı ama ilk darbeyi vurmadı.")
        elif foe["temper"] == "flees":
            fight["ended"] = True
            messages.tell(f"{foe['name']} dövüşmedi, {foe['retreat']} doğru kaçtı. Karşılaşma bitti.")
        elif attackers:
            self._foe_strikes(scene, fight, party, attackers[-1], foe, messages)
        else:
            fight["ended"] = True
            messages.tell(f"{foe['name']} saldırı durunca silahını indirdi. Karşılaşma bitti.")

    def act(self, scene, player, key, action, target=None, feet=None, *, quiet=False):
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), player)

            def once():
                fight = self._load(db, scene)
                if not fight or fight["ended"] or self._current(fight) != player:
                    raise ValueError("Şu an sıra sende değil.")
                party = self._party(db, scene)
                pc = party[player]
                messages, swing = Report(), {}
                self._move(db, scene, key, fight, party, player, pc, action, target, feet, messages, swing)
                if action in STRIKES | DECLARED:
                    fight.get("declared", {}).pop(player, None)
                self._settle(db, scene, fight, party, messages, turn_over=action in {"end", "retreat"})
                result = messages.result()
                return {**result, "success": swing.pop("hit"), "roll": swing} if swing else result

            return self._record(
                db, scene, player, key, {"action": action, "target": target, "feet": feet}, once, quiet=quiet
            )

    def _settle(self, db, scene, fight, party, messages, *, turn_over):
        """After a move: a fallen foe ends the fight, a finished turn passes on."""
        fallen = not self._enemy(db, scene, foe_id(fight))["hp"]
        if turn_over or fallen:
            self._spend_checks(db, scene, fight["position"])
        if turn_over:
            # A declaration is for one turn: whatever ends the turn also spends it.
            fight.get("declared", {}).pop(self._current(fight), None)
            self._next(fight, party)
            self._automatic(db, scene, fight, party, messages)
        if fallen:
            fight["ended"] = True
            messages.tell("Karşılaşma bitti.")
        self._save(db, scene, fight, party, messages)

    def shaken(self, scene) -> bool:
        """Rakip canının yarısını yitirdi mi, ya da baştan dövüşmek istemiyor muydu? O zaman uzatılan aman işe yarar."""
        with self.store._transaction() as db:
            fight = self._load(db, scene)
            if not fight or fight["ended"]:
                return False
            hits = self._wounds(db, scene, foe_id(fight))
            now = self._enemy(db, scene, foe_id(fight))["hp"]
            return "temper" in foe_stats(scene, foe_id(fight)) or bool(hits) and now * 2 <= hits[0]["hp"]

    def spare(self, scene, player, key) -> dict:
        """Oyuncu dövüşü rakibini öldürmeden bitirdi. Bölümün rakibi çekilir gider; ötekiler silahını bırakır."""
        with self.store._transaction(write=True) as db:

            def once():
                fight = self._load(db, scene)
                party = self._party(db, scene)
                if not fight or fight["ended"] or player not in fight["order"] or not party[player]["hp"]:
                    raise ValueError("Bu savaşta sözün geçmiyor.")
                foe, messages = foe_id(fight), Report()
                self._spend_checks(db, scene, fight["position"])
                fight.update(ended=True, spared=True)
                self._save(db, scene, fight, party, messages)
                name, told = foe_stats(scene, foe)["name"], False
                if "temper" not in foe_stats(scene, foe):
                    told = self.store.chapters.stands_down(db, scene, foe)
                    if not told:
                        self.store.captives.knock_out(db, scene, foe)
                        self.store.captives.recovered(db, scene, foe)
                messages.tell(
                    f"{name} silahını bıraktı; oyuncu canını bağışladı. Karşılaşma bitti.",
                    f"{name} nefes nefese duruyor. Silahı parmaklarının arasından kayıp yere düşüyor; "
                    "ellerini iki yana açıyor ve ilk kez gözlerinizin içine bakıyor.",
                )
                return {**messages.result(), "told": told}

            return self._record(db, scene, player, key, {"spare": True}, once, quiet=True)

    def declare(self, scene, player, attack, *, lethal=False, away=False):
        """The player said the attack aloud: hold it until their turn, where ``strike`` rolls it.

        ``away``: "vurup çekiliyorum", they leave the fight right after the blow."""
        with self.store._transaction(write=True) as db:
            fight = self._load(db, scene)
            party = self._party(db, scene)
            if not fight or fight["ended"] or player not in fight["order"]:
                raise ValueError("Şu an sıra sende değil.")
            if not party[player]["hp"]:
                raise ValueError("Baygınken saldıramazsın.")
            if self._current(fight) == player and fight["action"] and attack != "action_surge":
                raise ValueError("Bu sıradaki asıl hamleni yaptın. Sıranı bitirince savaş ilerler.")
            if self._current(fight) == player and fight["bonus"] and attack == "divine_smite":
                raise ValueError("Divine Smite bonus action ister; bu sıradakini kullandın.")
            if player in fight.get("wild", ()) and attack in CASTS:
                raise ValueError("Wild Shape'teyken büyü yapamazsın; önce kendi hâline dön.")
            if attack == "again":  # "bir daha": son söylediği saldırı; hakkı bittiyse düz darbe
                attack = fight.get("last", {}).get(player, "attack")
                try:
                    self._able(party[player], player, attack)
                except ValueError:
                    attack = "attack"
            self._able(party[player], player, attack)
            fight.setdefault("declared", {})[player] = attack
            fight["last"] = {**fight.get("last", {}), player: attack}
            calls = fight.setdefault("calls", {})
            calls[player] = calls.get(player, 0) + 1  # yeniden söylenince kapatılmış zar ekranı yine açılır
            if player in fight.get("withdrawn", ()):
                fight["withdrawn"].remove(player)
            fight["lethal"] = [seat for seat in fight.get("lethal", ()) if seat != player] + [player] * lethal
            if away or player in fight.get("away", ()):
                fight["away"] = [seat for seat in fight.get("away", ()) if seat != player] + [player] * away
            self._save(db, scene, fight, party)

    def said(self, scene, player, message_id, *, mark=False):
        """Was this spoken line already turned into a combat move? A resend must not repeat it."""
        with self.store._transaction(write=mark) as db:
            if mark:
                db.execute(
                    "INSERT OR IGNORE INTO rules_commands VALUES (?,?,?,?,?)",
                    (self._scope(scene), player, f"said:{message_id}", "{}", "{}"),
                )
            row = db.execute(
                "SELECT 1 FROM rules_commands WHERE scope=? AND actor=? AND key=?",
                (self._scope(scene), player, f"said:{message_id}"),
            ).fetchone()
            return row is not None

    def withdraw_declaration(self, scene, player):
        """The player took back an attack that was said but not rolled yet."""
        with self.store._transaction(write=True) as db:
            fight = self._load(db, scene)
            if fight and fight.get("declared", {}).pop(player, None):
                self._save(db, scene, fight, self._party(db, scene))

    def strike(self, scene, player, key, *, quiet=False):
        """The declared attack as one flow (KR18): close in, roll, and pass the turn on,
        so the answer already holds the other side's reply."""
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), player)

            def once():
                fight = self._load(db, scene)
                attack = (fight or {}).get("declared", {}).get(player)
                party = self._party(db, scene)
                if self._dying(fight, party, player):
                    return self._clings(db, scene, key, fight, party, player)
                if not attack or fight["ended"] or self._current(fight) != player:
                    raise ValueError("Bekleyen bir saldırın yok.")
                pc, position = party[player], fight["position"]
                position.setdefault(player, 0)

                messages, swing = Report(), {}

                def move(action, feet=None, swing=None, report=messages, key=key):
                    self._move(db, scene, key, fight, party, player, pc, action, None, feet, report, swing)

                surging = attack == "action_surge"
                if surging or attack == "divine_smite" and fight["bonus"]:  # bonus action arada harcandı: düz darbe
                    attack = "attack"

                if pc["prone"] and fight["distance"] >= speed(pc.get("build", SHEETS[player])) // 2:
                    move("stand")
                gap = position["enemy"] - position[player]
                reach = REACH.get(attack, 5)
                step = min(abs(gap) - reach, fight["distance"] // (2 if pc["prone"] else 1))
                if step > 0:
                    move("move", step if gap > 0 else -step, report=Report())
                if abs(position["enemy"] - position[player]) <= reach:
                    if surging:
                        move("action_surge")
                    move(attack, swing=swing)
                    if surging and not fight["action"] and self._enemy(db, scene, foe_id(fight))["hp"]:
                        again = {}
                        move(attack, swing=again, key=key + ":surge")
                        swing = max(swing, again, key=lambda one: (one["hit"], one["die"]))
                else:
                    messages.tell(f"{character_name(party, player)} yaklaşıyor ama bu sırada yetişemiyor.")
                if player in fight.get("away", ()):
                    fight["away"].remove(player)
                    if fight["action"] and not pc["prone"] and self._enemy(db, scene, foe_id(fight))["hp"]:
                        move("retreat")
                self._settle(
                    db, scene, fight, party, messages, turn_over=bool(self._enemy(db, scene, foe_id(fight))["hp"])
                )
                result = messages.result(success=swing.pop("hit", False))
                return {**result, "roll": swing} if swing else result

            return self._record(db, scene, player, key, {"strike": True}, once, quiet=quiet)

    def _dying(self, fight, party, player) -> bool:
        """Sırası gelen oyuncu baygın ve bu sıranın ölüm zarını atmadı mı?"""
        if not fight or fight["ended"] or self._current(fight) != player or fight["death_roll"]:
            return False
        pc = party[player]
        return not (pc["hp"] or pc["stable"] or pc["dead"])

    def _clings(self, db, scene, key, fight, party, player):
        """Ölüm zarı tek hamlede çözülür: ayılmayanın sırası kendiliğinden geçer, 20 atan aynı sırada oynar."""
        messages, swing, pc = Report(), {}, party[player]
        self._move(db, scene, key, fight, party, player, pc, "death_save", None, None, messages, swing)
        self._settle(db, scene, fight, party, messages, turn_over=not pc["hp"])
        return messages.result(success=swing.pop("hit"), roll=swing, death_save=True)

    def redeclare(self, scene, player):
        """Oyuncu zarı yeniden istedi: kapattığı zar ekranı bir kez daha açılır."""
        with self.store._transaction(write=True) as db:
            fight = self._load(db, scene)
            if fight and not fight["ended"]:
                calls = fight.setdefault("calls", {})
                calls[player] = calls.get(player, 0) + 1
                self._save(db, scene, fight, self._party(db, scene))

    def skip_turn(self, scene, key, seat, round_number, *, away):
        """The host passes the turn of a player who dropped and did not come back.

        ``away`` is the server's own verdict that the seat is gone; without it nobody's
        turn is ever taken from them. The character stands on Dodge while their player is
        away. No die is rolled for them: a dying character's death save waits for its owner.
        """
        with self.store._transaction(write=True) as db:

            def once():
                fight = self._load(db, scene)
                if not fight or fight["ended"] or self._current(fight) != seat or fight["round"] != round_number:
                    raise ValueError("Sıra bu arada değişti; geçilecek bir sıra yok.")
                if not away:
                    raise ValueError("Bu oyuncu masada; sırasını yalnız kendisi bitirir.")
                party = self._party(db, scene)
                pc = party[seat]
                name = character_name(party, seat)
                if pc["hp"] and not fight["action"]:
                    pc["dodge"] = True
                messages = Report(
                    f"{name} bağlı değil; savunmada bekliyor, sırası geçti."
                    if pc["dodge"]
                    else f"{name} bağlı değil; sırası geçti."
                )
                self._spend_checks(db, scene, (seat,))
                fight.get("declared", {}).pop(seat, None)
                self._next(fight, party)
                self._automatic(db, scene, fight, party, messages)
                self._save(db, scene, fight, party, messages)
                return messages.result()

            return self._record(db, scene, "dm", key, {"skip": seat, "round": round_number}, once)

    def _able(self, pc, player, action):
        """Karakter bu saldırıyı ya da gücü biliyor ve kullanabiliyor mu?"""
        if action in CANTRIPS and action not in self._spells(pc, player):
            raise ValueError(f"Bu karakter {CANTRIPS[action]} bilmiyor.")
        if action in class_powers.POWERS:
            power, sheet = class_powers.POWERS[action], pc.get("build", {})
            if not class_powers.knows(sheet, action):
                raise ValueError(f"Bu karakter {power['label']} kullanamıyor.")
            if "pool" in power and not class_powers.left(pc, sheet, power["pool"]):
                raise ValueError(f"{power['label']} için hakkın kalmadı; Long Rest ile döner.")

    @staticmethod
    def _spells(pc, player):
        if "build" in pc:
            build = pc["build"]
            known = build.get("spells", ["fire_bolt"] if build.get("archetype") == "wizard" else [])
            if class_powers.is_at(build, "druid", 3) and "fire_bolt" not in known:  # Circle Spells
                return [*known, "fire_bolt"]
            return [*known, "eldritch_blast"] if class_powers.is_at(build, "warlock", 1) else known
        return ["fire_bolt", "cure_wounds"] if player == "guest" else []

    @staticmethod
    def _casting_mod(pc, spell=None):
        """Spellcasting ability modifier: the class's ability or Magic Initiate's (SRD),
        Wisdom for the preset healer."""
        if "build" not in pc:
            return SHEETS["guest"]["stats"][4]
        build = pc["build"]
        ability = (
            build.get("spell_ability", {}).get(spell)
            or build.get("casting")
            or ("int" if build.get("archetype") == "wizard" else "wis")
        )
        return build["stats"][ABILITIES.index(ability)]

    @staticmethod
    def _fall(foe, event):
        return f"{foe['name']} yere düştü" + (
            ". Ölmedi: nefes alıyor ama kendinde değil." if event.get("knocked_out") else " ve öldü."
        )

    def _move(self, db, scene, key, fight, party, player, pc, action, target, feet, messages, swing=None):
        """``swing``: a dict that receives the attack roll, for the table to show."""
        prose = None
        sheet = pc.get("build", SHEETS[player])
        if not pc["hp"] and action not in {"death_save", "end"}:
            raise ValueError("Baygınken bu hamle yapılamaz.")
        if action == "death_save":
            if pc["hp"] or pc["stable"] or pc["dead"] or fight["death_roll"]:
                raise ValueError("Bu sırada ölüm zarı gerekmiyor.")
            die = lucky(sheet, self.d20(), self.d20)
            death_save(pc, die)
            if swing is not None:
                swing.update(die=die, modifier=0, total=die, hit=die >= 10)
            fight["death_roll"] = True
            name = character_name(party, player)
            if pc["dead"]:
                return messages.tell("Karakter öldü.", f"{name} son nefesini veriyor.")
            if pc["stable"]:
                return messages.tell("Ölüm tehlikesi geçti.", f"{name} hâlâ baygın ama nefesi düzene giriyor.")
            if pc["hp"]:
                return messages.tell("Karakter bilincini kazandı.", f"{name} gözlerini açıyor.")
            return messages.tell(
                "Ölüm zarı kaydedildi.", combat_prose.clings(name, die, pc["successes"], pc["failures"])
            )
        if action == "end":
            if not pc["hp"] and not pc["stable"] and not pc["dead"] and not fight["death_roll"]:
                raise ValueError("Önce ölüm zarını at.")
            return messages.tell(f"{character_name(party, player)} sırasını bitirdi.")
        if action == "stand":
            # SRD 5.2.1: standing up costs an amount of movement equal to half your Speed.
            half = speed(sheet) // 2
            if not pc["prone"] or fight["distance"] < half:
                raise ValueError("Ayağa kalkmak için yeterli hareket yok.")
            pc["prone"] = False
            fight["distance"] -= half
            return messages.tell(f"{character_name(party, player)} ayağa kalktı.")
        positions = fight["position"]
        # A seat that joined while the fight was already running has no position yet.
        positions.setdefault(player, 0)
        if action == "move":
            if type(feet) is not int or not 1 <= abs(feet) <= speed(sheet):
                raise ValueError("O kadar yürüyemezsin.")
            cost = abs(feet) * (2 if pc["prone"] else 1)
            if cost > fight["distance"]:
                raise ValueError("Bu sırada o kadar hareketin kalmadı.")
            fight["distance"] -= cost
            if abs(positions[player] - positions["enemy"]) <= 5 < abs(positions[player] + feet - positions["enemy"]):
                self._slips_away(scene, fight, party, player, messages)
                if not pc["hp"]:
                    fight["death_roll"] = True  # bu sırada bir de ölüm zarı atılmaz
                    return None
            positions[player] += feet
            return messages.tell(f"{character_name(party, player)} konum değiştirdi.")
        if action == "retreat":
            name = character_name(party, player)
            if pc["prone"]:
                raise ValueError("Yerdeyken geri çekilemezsin; önce ayağa kalk.")
            near = abs(positions[player] - positions["enemy"]) <= 5
            if near and fight["action"] and class_powers.is_at(sheet, "rogue", 2) and not fight["bonus"]:
                fight["bonus"] = True  # Cunning Action: Disengage
            elif near and fight["action"]:  # Disengage için eylem kalmadı
                self._slips_away(scene, fight, party, player, messages)
                if not pc["hp"]:
                    fight["death_roll"] = True
                    return None
            fight["action"] = True
            positions[player] += fight["distance"] * (1 if positions[player] >= positions["enemy"] else -1)
            fight["distance"] = 0
            fight["withdrawn"] = [*fight.get("withdrawn", ()), player]
            return messages.tell(f"{name} geri çekildi.", combat_prose.fell_back(name, fight["round"]))
        self._able(pc, player, action)
        wild = player in fight.get("wild", ())
        if wild and action in CASTS | {"flurry", "martial_arts"}:
            raise ValueError("Wild Shape'teyken büyü yapamazsın; önce kendi hâline dön.")
        if action == "sacred_weapon":  # Attack action'ın parçasıdır; ayrı bir hak yemez
            if player in fight.get("sacred", ()):
                raise ValueError("Silahın zaten parlıyor.")
            class_powers.spend(pc, sheet, "channel")
            fight["sacred"] = [*fight.get("sacred", ()), player]
            return messages.tell(
                f"{character_name(party, player)} Sacred Weapon kullandı.",
                f"{character_name(party, player)} silahına bir söz fısıldıyor; çelik kendi ışığını buluyor.",
            )
        if action == "action_surge":
            class_powers.spend(pc, sheet, "surge")
            if fight["action"]:
                fight["action"] = False
            else:
                fight["surge"] = True
            return messages.tell(
                f"{character_name(party, player)} Action Surge kullandı.",
                f"{character_name(party, player)} yorgunluğunu bir kenara itiyor; bir hamlelik daha gücü var.",
            )
        cunning = action == "disengage" and class_powers.is_at(sheet, "rogue", 2) and not fight["bonus"]
        action_slot = "bonus" if action == "potion" or cunning or action in class_powers.BONUS else "action"
        if fight[action_slot] or action == "divine_smite" and fight["bonus"]:
            raise ValueError("Bu sırada o hakkını kullandın.")
        if action in STRIKES:
            gap = abs(positions[player] - positions["enemy"])
            foe = foe_stats(scene, foe_id(fight))
            enemy = self._enemy(db, scene, foe_id(fight))
            # Knocking out needs a melee attack (SRD 5.2.1); fire and breath kill.
            spare = action in class_powers.MELEE and player not in fight.get("lethal", ())
            reach = REACH.get(action, 5)
            if not enemy["hp"] or gap > reach:
                raise ValueError("Rakibe buradan yetişemezsin ya da rakip zaten yerde.")
            fight["provoked"] = [seat for seat in fight.get("provoked", ()) if seat != player] + [player]
            if action == "breath_weapon":
                # Dragonborn Breath Weapon (SRD 5.2.1): replaces an attack; Dex save
                # DC 8 + Con + PB; 1d10 of the ancestry's type, half on a success.
                if not sheet.get("breath"):
                    raise ValueError("Bu karakterin Breath Weapon'ı yok.")
                if not pc.get("breath"):
                    raise ValueError("Breath Weapon kullanımın kalmadı; uzun dinlenmede geri gelir.")
                pc["breath"] -= 1
                dc = 8 + sheet["stats"][2] + sheet["proficiency"]
                saved = check_success(self.d20(), foe["save"], dc)
                rolled = self.die(BREATH_DIE)
                damage = rolled // 2 if saved else rolled
                event = self.store._commit_npc_strike(
                    db,
                    scene,
                    player,
                    "internal-rules:" + key,
                    self.store._load_scene(db, self._scope(scene)),
                    self._target(scene, foe_id(fight)),
                    enemy,
                    None,
                    damage > 0,
                    self._braced(fight, enemy, damage),
                )
                element = DAMAGE_LABELS[sheet["breath"]]
                text = (
                    self._fall(foe, event)
                    if event["hp"] == 0
                    else f"{foe['name']} {element} nefesinden kısmen kaçtı."
                    if saved
                    else f"{element.capitalize()} nefesi {foe['object']} tam içine aldı."
                )
            elif action in class_powers.BLASTS:
                pool, count, sides, resists = class_powers.BLASTS[action]
                class_powers.spend(pc, sheet, pool)
                dc = 8 + sheet["proficiency"] + self._casting_mod(pc, action)
                saved = resists and check_success(self.d20(), foe["save"], dc)
                rolled = sum(self.die(sides) for _ in range(count)) + (0 if resists else count)
                if action == "divine_spark":
                    rolled += max(0, self._casting_mod(pc, action))
                label = class_powers.POWERS[action]["label"]
                event = self.store._commit_npc_strike(
                    db,
                    scene,
                    player,
                    "internal-rules:" + key,
                    self.store._load_scene(db, self._scope(scene)),
                    self._target(scene, foe_id(fight)),
                    enemy,
                    None,
                    True,
                    self._braced(fight, enemy, rolled // 2 if saved else rolled),
                )
                text = (
                    self._fall(foe, event)
                    if event["hp"] == 0
                    else f"{label} {foe['object']} sarstı."
                    if saved
                    else f"{label} {foe['object']} tam ortasında yakaladı."
                )
                fell = event["hp"] == 0
                tell = {"divine_spark": combat_prose.spark, "magic_missile": combat_prose.missiles}
                prose = tell.get(action, combat_prose.burst)(foe, fallen=fell)
            elif action == "shove":
                dc = 8 + 2 + sheet["stats"][0]
                fell = not check_success(self.d20(), foe["save"], dc)
                fight["enemy_prone"] |= fell
                text = f"{foe['name']} yere düşürüldü." if fell else "İtme sonuç vermedi."
            else:
                spell = action in SPELL_ATTACKS
                if "pool" in class_powers.POWERS.get(action, ()) and action != "divine_smite":
                    class_powers.spend(pc, sheet, class_powers.POWERS[action]["pool"])
                gift = class_powers.mastery(sheet) if action in MELEE_WEAPON and not wild else None
                advantage = fight["enemy_prone"] and gap <= 5 or action == "reckless" or self._spend_edge(fight, player)
                advantage |= spell and player in fight.get("innate", ())
                disadvantage = pc["prone"] or fight["enemy_prone"] and gap > 5 or spell and gap <= 5
                if action == "reckless":
                    fight["exposed"] = [*fight.get("exposed", ()), player]
                fists = max(sheet["stats"][0], sheet["stats"][1])
                mod = (
                    self._casting_mod(pc, action)
                    if spell
                    else fists
                    if action in class_powers.FISTS
                    else sheet.get("attack", sheet["stats"][0])
                ) + sheet.get("proficiency", 2)
                if wild:
                    mod = class_powers.WOLF["hit"]
                    advantage |= any(
                        abs(positions[seat] - positions["enemy"]) <= 5
                        for seat in positions
                        if seat in party and seat not in {player, *fight.get("withdrawn", ())} and party[seat]["hp"]
                    )  # Pack Tactics
                if not spell and player in fight.get("sacred", ()):
                    mod += max(1, sheet["stats"][5])
                allies = [
                    seat
                    for seat in positions
                    if seat in party and seat not in {player, *fight.get("withdrawn", ())} and party[seat]["hp"]
                ]
                roll, hit, critical, damage = 0, False, False, 0
                for _ in range(class_powers.SWINGS.get(action, 1)):
                    die = mode_roll(lambda: lucky(sheet, self.d20(), self.d20), advantage, disadvantage)
                    lands = attack_hits(die, enemy["armor_class"], mod)
                    if not lands and die != 1 and self._lifted(fight, player, enemy["armor_class"] - die - mod):
                        lands = True
                        messages.tell(
                            f"Bardic Inspiration {character_name(party, player)} karakterinin ıskalayacak darbesini "
                            "isabete çevirdi.",
                            combat_prose.lifted(character_name(party, player)),
                        )
                    sharp = die == 20 or lands and die == 19 and action in MELEE_WEAPON and bool(sheet.get("crit"))
                    damage += self._damage(
                        fight, pc, player, action, enemy, allies, lands, sharp, not hit, advantage, disadvantage
                    )
                    roll, hit, critical = max(roll, die), hit or lands, critical or sharp
                smites = hit and action == "divine_smite"
                if smites:  # isabetten sonra harcanır (SRD 5.2.1)
                    class_powers.spend(pc, sheet, "smite")
                    fight["bonus"] = True
                if swing is not None:
                    swing.update(die=roll, modifier=mod, total=roll + mod, hit=hit)
                if hit and action == "flurry" and class_powers.is_at(sheet, "monk", 3):
                    dc = 8 + sheet["proficiency"] + sheet["stats"][4]
                    fight["enemy_prone"] |= not check_success(self.d20(), foe["save"], dc)
                if hit and wild:
                    fight["enemy_prone"] = True
                if hit and action == "guiding_bolt":
                    self._edge(fight, "any")
                if hit and gift == "vex":
                    self._edge(fight, player)
                if hit and gift == "sap":
                    fight["sapped"] = True
                damage = self._braced(fight, enemy, damage)
                event = self.store._commit_npc_strike(
                    db,
                    scene,
                    player,
                    "internal-rules:" + key,
                    self.store._load_scene(db, self._scope(scene)),
                    self._target(scene, foe_id(fight)),
                    enemy,
                    roll,
                    hit or damage > 0,  # Potent Cantrip: ıska da yakar
                    damage,
                    spare=spare,
                )
                text = (
                    self._fall(foe, event)
                    if event["reaction"] == "fallen"
                    else (
                        "Kritik darbe isabet etti." if critical else "Hamle isabet etti." if hit else "Hamle ıskaladı."
                    )
                )
                prose = (
                    combat_prose.fallen(foe, event["sequence"], spared=event.get("knocked_out", False))
                    if event["reaction"] == "fallen"
                    else combat_prose.player_blow(
                        scene,
                        foe_id(fight),
                        foe,
                        event["sequence"],
                        hit=hit,
                        critical=critical,
                        hp=event["hp"],
                        was=enemy["hp"],
                        top=enemy["checkpoint_hp"],
                        spell=action if spell else None,
                    )
                )
                if wild and hit and event["hp"] and event["reaction"] != "fallen":
                    text += f" Kurt {foe['object']} yere serdi."
                if smites:
                    text = "Divine Smite patladı. " + text
                    prose = f"{combat_prose.SMITE} {prose}"
                if damage and not hit and event["hp"]:
                    if gift == "graze":
                        text = "Hamle ıskaladı ama ağır silahın ucu yine de sıyırdı."
                        prose = f"{prose} {combat_prose.GRAZED}"
                    else:
                        text = "Hamle ıskaladı ama büyünün kıyısı yine de yaktı."
        elif action == "disengage":
            fight["disengaged"] = player
            text = f"{character_name(party, player)} gardını bozmadan uzaklaşmaya hazırlanıyor."
        elif action == "dodge":
            pc["dodge"] = True
            text = f"{character_name(party, player)} savunmaya hazırlanıyor."
        elif action == "rage":
            if player in fight.get("raging", ()):
                raise ValueError("Zaten Rage içindesin.")
            class_powers.spend(pc, sheet, "rage")
            fight["raging"] = [*fight.get("raging", ()), player]
            text = f"{character_name(party, player)} Rage kullandı."
            prose = f"{character_name(party, player)} dişlerini sıkıyor; gözlerinden başka hiçbir şey sakin değil."
        elif action == "innate_sorcery":
            if player in fight.get("innate", ()):
                raise ValueError("Büyün zaten taşıyor.")
            class_powers.spend(pc, sheet, "innate")
            fight["innate"] = [*fight.get("innate", ()), player]
            text = f"{character_name(party, player)} Innate Sorcery kullandı."
            prose = f"{character_name(party, player)} ellerini açıyor; damarlarının altında soluk bir ışık geziniyor."
        elif action == "steady_aim":
            if fight["distance"] < speed(sheet):
                raise ValueError("Steady Aim için bu sırada hiç hareket etmemiş olmalısın.")
            fight["distance"] = 0
            self._edge(fight, player, 0)
            text = f"{character_name(party, player)} nişan aldı."
            prose = f"{character_name(party, player)} kıpırdamıyor; yalnız gözleri rakibinin adımlarını sayıyor."
        elif action == "wild_shape":
            name = character_name(party, player)
            if wild:
                fight["wild"] = {seat: left for seat, left in fight["wild"].items() if seat != player}
                text, prose = f"{name} kendi hâline döndü.", f"{name} doğruluyor; kürkün yerini yine kendi yüzü alıyor."
            else:
                class_powers.spend(pc, sheet, "wild")
                fight["wild"] = {**fight.get("wild", {}), player: sheet["level"]}
                text = f"{name} Wild Shape ile kurda dönüştü."
                prose = (
                    f"{name} öne eğiliyor, elleri yere değdiğinde artık pençe. Yerinde iri, sessiz bir kurt duruyor."
                )
        elif action == "bardic_inspiration":
            allies = [seat for seat in positions if seat in party and seat != player and party[seat]["hp"]]
            if target is None and len(allies) == 1:
                target = allies[0]
            if target is None or target == player or target not in positions or not party[target]["hp"]:
                raise ValueError("Bardic Inspiration ayakta duran bir arkadaşına verilir.")
            if target in fight.get("inspired", ()):
                raise ValueError("Arkadaşın zaten ilham aldı.")
            class_powers.spend(pc, sheet, "inspiration")
            fight["inspired"] = [*fight.get("inspired", ()), target]
            names = character_name(party, player), character_name(party, target)
            text = f"{names[0]} Bardic Inspiration ile {names[1]} karakterini yüreklendirdi."
            prose = f"{names[0]} iki satırlık bir ezgi tutturuyor. {names[1]} omuzlarını dikleştiriyor."
        elif action == "preserve_life":
            hurting = [
                seat
                for seat in positions
                if seat in party
                and not party[seat]["dead"]
                and party[seat]["hp"] < party[seat]["max_hp"] // 2
                and abs(positions[seat] - positions[player]) <= 30
            ]
            if not hurting:
                raise ValueError("Yanında ağır yaralı kimse yok.")
            class_powers.spend(pc, sheet, "channel")
            pool = PRESERVED * sheet["level"]
            for seat in sorted(hurting, key=lambda seat: party[seat]["hp"]):
                given = min(pool, party[seat]["max_hp"] // 2 - party[seat]["hp"])
                pool -= given
                if given:
                    heal(party[seat], given)
            text = " ve ".join(character_name(party, seat) for seat in hurting) + " Preserve Life ile toparlandı."
            prose = f"{character_name(party, player)} sembolünü kaldırıyor; ılık bir ışık yaraların üstünden geçiyor."
        elif action == "help":
            others = [seat for seat in positions if seat in party and seat != player and party[seat]["hp"]]
            if not others:
                raise ValueError("Yanında yardım edecek kimse yok.")
            if abs(positions[player] - positions["enemy"]) > speed(sheet):
                raise ValueError("Rakibi oyalamak için çok uzaktasın.")
            for seat in others[:1] if target is None else [target]:
                self._edge(fight, seat)
            text = f"{character_name(party, player)} rakibi oyalıyor; arkadaşına açık bıraktı."
            prose = combat_prose.helped(foe_stats(scene, foe_id(fight)), character_name(party, player))
        elif action == "hunters_mark":
            if player in fight.get("marking", ()):
                raise ValueError("Rakip zaten işaretli.")
            if abs(positions[player] - positions["enemy"]) > REACH[action]:
                raise ValueError("Rakibe buradan yetişemezsin.")
            class_powers.spend(pc, sheet, "mark")
            fight["marking"] = [*fight.get("marking", ()), player]
            text = f"{character_name(party, player)} Hunter's Mark kullandı."
            prose = f"{character_name(party, player)} gözünü rakibinden ayırmıyor; artık her adımını önceden görüyor."
        elif action == "second_wind":
            if pc["hp"] >= pc["max_hp"]:
                raise ValueError("Canın zaten tam.")
            class_powers.spend(pc, sheet, "wind")
            heal(pc, self.die(10) + sheet.get("level", LEVEL))
            text = f"{character_name(party, player)} Second Wind ile toparlandı."
            prose = f"{character_name(party, player)} derin bir nefes alıyor; omuzları yeniden dikleşiyor."
        elif action in {*CURES, "potion", "lay_on_hands"}:
            recipient = target or player
            if (
                recipient not in party
                or abs(positions[player] - positions.get(recipient, 0)) > 5
                or party[recipient]["dead"]
            ):
                raise ValueError("İyileştirmek istediğin kişi yetişemeyeceğin kadar uzakta.")
            if action == "lay_on_hands":
                amount = party[recipient]["max_hp"] - party[recipient]["hp"]
                if not amount:
                    raise ValueError("İyileştirilecek yarası yok.")
                amount = min(amount, class_powers.left(pc, sheet, "lay"))
                class_powers.spend(pc, sheet, "lay", amount)
            elif action == "cure_wounds_2":
                class_powers.spend(pc, sheet, "slots2")
                amount = sum(self.die(8) for _ in range(4)) + self._casting_mod(pc, "cure_wounds")
            elif action == "cure_wounds":
                free = pc.get("free_casts", {})
                if "cure_wounds" not in self._spells(pc, player) or not (free.get("cure_wounds") or pc["slots"]):
                    raise ValueError("Bu büyüyü bilmiyorsun ya da spell slot’un kalmadı.")
                if free.get("cure_wounds"):
                    free["cure_wounds"] -= 1  # Magic Initiate: the free cast goes first.
                else:
                    pc["slots"] -= 1
                amount = self.die(8) + self.die(8) + self._casting_mod(pc, "cure_wounds")
            else:
                if not pc["potion"]:
                    raise ValueError("Envanterinde iksir yok.")
                pc["potion"] -= 1
                amount = self.die(4) + self.die(4) + 2
            if action in CURES and class_powers.is_at(sheet, "cleric", 3):
                amount += 2 + CURES[action]  # Disciple of Life
            heal(party[recipient], amount)
            text = f"{character_name(party, recipient)} iyileşti."
        else:
            raise ValueError("Savaşta böyle bir hamle yok.")
        self._use(fight, action_slot)
        messages.tell(text, prose)
        if fight.get("braced") == "now":
            fight["braced"] = "done"
            foe = foe_stats(scene, foe_id(fight))
            fighters = [party[seat] for seat in positions if seat in party]
            if sum(one["hp"] for one in fighters) >= FRESH * sum(one["max_hp"] for one in fighters):
                fight["fury"] = True
                messages.tell(
                    f"{foe['name']} artık kendini sakınmıyor; darbeleri daha ağır.",
                    combat_prose.fury(foe, fight["round"]),
                )
            messages.tell(
                f"{foe['name']} sendeledi ama düşmedi; dişini sıkıp yeniden gardını aldı.",
                combat_prose.braces(foe, fight["round"]),
            )

    @staticmethod
    def _braced(fight, enemy, damage) -> int:
        """Bölümün silahlı rakibi tek darbede bitmez: canı yarıya inen darbe onu orada durdurur, dövüşte bir kez.

        Bütün güçlerini bir anda harcayan grup son dövüşü iki turda bitirmesin; silahla vuranınkini uzatmasın."""
        half = enemy["checkpoint_hp"] // 2
        if foe_id(fight) not in rivals() or fight.get("braced") or not enemy["hp"] > half > enemy["hp"] - damage:
            return damage
        fight["braced"] = "now"
        return enemy["hp"] - half

    def _damage(self, fight, pc, player, action, enemy, allies, lands, sharp, first, advantage, disadvantage) -> int:
        """Tek vuruşun hasarı. ``first``: bu hamlede isabet eden ilk vuruş; turda bir kez gelen ekler ona biner."""
        sheet = pc.get("build", SHEETS[player])
        weapon = action in MELEE_WEAPON
        wild = player in fight.get("wild", ())
        if action in {"fire_bolt", "quickened_spell"}:
            count, sides, fixed = 1, 10, 0
        elif action == "eldritch_blast":  # Agonizing Blast
            count, sides, fixed = 1, 10, sheet["stats"][5] if class_powers.is_at(sheet, "warlock", 2) else 0
        elif action == "guiding_bolt":
            count, sides, fixed = 4, 6, 0
        elif action == "scorching_ray":
            count, sides, fixed = 2, 6, 0
        elif weapon and wild:
            (sides, fixed), count = class_powers.WOLF["bite"], 1
        elif weapon:
            (sides, fixed), count = sheet["weapon"], sheet.get("weapon_dice", 1)
        else:
            count, sides, fixed = 1, 6, max(sheet["stats"][0], sheet["stats"][1])
        times = 2 if sharp else 1
        if not lands:
            if weapon and not wild and class_powers.mastery(sheet) == "graze":
                return max(0, sheet["stats"][0])
            # Potent Cantrip (Evoker): ıskalayan cantrip hasarının yarısını verir.
            potent = action == "fire_bolt" and class_powers.is_at(sheet, "wizard", 3)
            return self.die(sides) // 2 if potent else 0
        damage = sum(self.die(sides) for _ in range(count * times))
        if weapon and "savage_attacker" in sheet.get("feats", ()):
            # Savage Attacker: roll the weapon's damage dice twice, use either total.
            damage = max(damage, sum(self.die(sides) for _ in range(count * times)))
        if weapon and first:
            raging = player in fight.get("raging", ())
            fixed += 2 * raging
            foe_at = fight["position"]["enemy"]
            flanked = any(abs(fight["position"].get(seat, 0) - foe_at) <= 5 for seat in allies)
            extra = class_powers.sneaks(sheet, advantage=advantage, disadvantage=disadvantage, flanked=flanked)
            if raging and action == "reckless" and class_powers.is_at(sheet, "barbarian", 3):
                extra += 2  # Frenzy
            damage += sum(self.die(6) for _ in range((extra + (player in fight.get("marking", ()))) * times))
            if action == "divine_smite":
                damage += sum(self.die(8) for _ in range(2 * times))
            if class_powers.is_at(sheet, "ranger", 3) and enemy["hp"] < enemy["checkpoint_hp"]:
                damage += sum(self.die(8) for _ in range(times))  # Colossus Slayer
        return max(0, damage + fixed)

    def offer(self, scene, key, data):
        with self.store._transaction(write=True) as db:

            def once():
                self.store._load_scene(db, self._scope(scene), data["player"])
                fight = self._load_for(db, scene, data["player"])
                if fight and not fight["ended"]:
                    sheet = self._party(db, scene)[data["player"]].get("build", {})
                    if self._current(fight) != data["player"] or fight[self._check_slot(fight, sheet, data)]:
                        raise ValueError("Bu oyuncu bu sıradaki hamlesini yaptı; sırası gelince zar istenebilir.")
                    data["round"] = fight["round"]
                checks = self._checks(db, scene)
                if data["player"] in checks:
                    raise ValueError("Masada bekleyen bir zar var. Önce o atılmalı.")
                self._keep_checks(db, scene, {**checks, data["player"]: data})
                return {"text": data["stakes"]}

            # Kendiliğinden açılan zar ekranda zaten görünür; hikâyeye yazılırsa DM'in sözünü örter ve seslendirilir.
            return self._record(db, scene, "dm", key, dict(data), once, quiet=bool(data.get("auto")))

    def rollable(self, db, scene, player, fight, party) -> tuple[dict, set] | None:
        """Zar tuşları için (skill -> bonus, durum değişmeden atılamayanlar); şimdi zar istenemiyorsa None."""
        pc = party.get(player)
        if pc is None or not pc["hp"] or player in self._checks(db, scene):
            return None
        if fight and not fight["ended"] and (self._current(fight) != player or fight["action"]):
            return None
        sheet = pc.get("build", SHEETS[player])
        bonuses = {
            key: sum(self._check_parts(sheet, {"ability": ability, "skill": key, "proficient": False}))
            for key, (_, ability) in SKILLS.items()
        }
        rolled = db.execute(
            "SELECT skill FROM rules_auto_checks WHERE scope=? AND player=?", (self._scope(scene), player)
        ).fetchall()
        return bonuses, {key for (key,) in rolled if self._too_soon(db, scene, player, key)}

    def _too_soon(self, db, scene, player, key) -> bool:
        last = db.execute(
            "SELECT after_id FROM rules_auto_checks WHERE scope=? AND player=? AND skill=?",
            (self._scope(scene), player, key),
        ).fetchone()
        if last is None:
            return False
        turns = db.execute(
            """SELECT COUNT(*) FROM table_messages WHERE scope=? AND author='dm'
            AND request_key LIKE 'internal-turn:%' AND id>?""",
            (self._scope(scene), last[0]),
        ).fetchone()[0]
        return turns < self.AUTO_COOLDOWN

    #: Aynı oyuncu aynı beceriyi, sonuç çıktıktan sonra bu kadar DM anlatısı geçmeden
    #: kendiliğinden yeniden açamaz (SRD: durum değişmeden aynı kontrol tekrarlanmaz).
    AUTO_COOLDOWN = 2

    def failed_attempt(self, scene, player, attempt):
        with self.store._transaction() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM rules_commands WHERE scope=? AND actor=? AND key=?",
                    (self._scope(scene), player, "failed-attempt:" + attempt),
                ).fetchone()
            )

    def offer_auto(self, scene, player, key, request_key, *, dc, origin, frame=None, again=False, attempt=None):
        """Oyuncu niyetinden (``origin``: "player" ya da "dm") yetenek kontrolü açar.

        Zarı yine ``resolve_check`` atar; burada yalnız bekleyen kontrol yazılır.
        Açılamıyorsa ValueError ile oyuncuya söylenebilir bir neden döner. ``frame``: kontrolün
        konusu (goods.Goods.frame); konu yeni bir ayrıntıyla açıldıysa tekrar yasağı uygulanmaz.
        ``again``: oyuncu yeni bir bedensel hamle yaptı, tekrar yasağı uygulanmaz.
        """
        from roll_intent import label

        skill = key if key in SKILLS else None
        ability = SKILLS[key][1] if skill else key
        if ability not in ABILITIES:
            raise ValueError("Böyle bir zar yok.")
        with self.store._transaction() as db:
            if not again and not (frame and frame.get("topic")):
                if self._too_soon(db, scene, player, key):
                    raise ValueError("Aynı durumda aynı zar yeniden atılmaz. Durum değişince yeniden deneyebilirsin.")
        name = label(key)
        who = SEAT_LABELS.get(player, player)
        data = {
            "impossible": False,
            "player": player,
            "ability": ability,
            "dc": int(dc),
            "proficient": False,
            "skill": skill,
            "save": False,
            "advantage": False,
            "disadvantage": False,
            "stakes": f"{who} için {name} kontrolü.",
            "success": f"{name} kontrolü başarılı.",
            "failure": f"{name} kontrolü başarısız.",
            "auto": origin,
            "label": name,
        }
        if attempt:
            data["attempt"] = attempt
        if frame:
            data |= {key: frame[key] for key in ("topic", "dc", "advantage", "disadvantage") if key in frame}
        return self.offer(scene, request_key, data)

    def cancel_check(self, scene, player):
        """Oyuncu yalnız kendi niyetinden açılan kontrolü geri alabilir; DM'in istediği zar kalır."""
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), player)
            check = self._checks(db, scene).get(player)
            if not check or check.get("auto") != "player":
                raise ValueError("Geri alınabilecek bir zar isteğin yok.")
            self._spend_checks(db, scene, (player,))
            self._log(db, scene, f"{player}:cancel:{uuid4().hex}", f"{check['label']} zarı geri alındı.", player)
            return {"text": f"{check['label']} zarı geri alındı."}

    def pending_check(self, scene, player=None):
        """Bekleyen kontrol; ``player`` verilirse yalnız onunki."""
        with self.store._transaction() as db:
            checks = self._checks(db, scene)
        return checks.get(player) if player else next(iter(checks.values()), None)

    @staticmethod
    def _check_parts(sheet, check):
        """(ability modifier, proficiency) of an offered check on this sheet."""
        base = sheet["stats"][ABILITIES.index(check["ability"])]
        # A named skill on a created sheet: the sheet decides proficiency, not the
        # offer (SRD 5.2.1 ability check = d20 + ability modifier + PB if proficient).
        skill = check.get("skill")
        if skill == "athletics" and class_powers.is_at(sheet, "rogue", 3):
            base = max(base, sheet["stats"][1])  # Second-Story Work
        if check.get("save") and "saves" in sheet:
            proficient = check["ability"] in sheet["saves"]
        elif skill and "skills" in sheet:
            proficient = skill in sheet["skills"]
        else:
            proficient = check["proficient"]
        bonus = sheet.get("proficiency", 2)
        if not proficient:
            # Jack of All Trades (SRD 5.2.1): bilinmeyen skill'e bonusun yarısı; save'e eklenmez.
            return base, bonus // 2 if skill and sheet.get("jack") and not check.get("save") else 0
        return base, bonus * 2 if skill in class_powers.expertise(sheet) else bonus

    @staticmethod
    def _strike_label(fight, player):
        """Söylenen saldırının zar ekranında yazan adı; düz darbede None."""
        said = (fight or {}).get("declared", {}).get(player)
        return CANTRIPS.get(said) or class_powers.POWERS.get(said, {}).get("label")

    def _public_parts(self, own, player, check):
        base, proficiency = self._check_parts(own.get("build", SHEETS[player]), check)
        parts = [{"label": check["ability"].upper(), "value": base}]
        return parts + ([{"label": "Proficiency", "value": proficiency}] if proficiency else [])

    def passive_score(self, scene, player, skill):
        """Pasif kontrol (SRD 5.2.1): 10 + kontrolün modifier'ı. Karakteri olmayan için None."""
        with self.store._transaction() as db:
            pc = self._party(db, scene).get(player)
        if pc is None:
            return None
        check = {"ability": SKILLS[skill][1], "skill": skill, "proficient": False}
        return 10 + sum(self._check_parts(pc.get("build", SHEETS[player]), check))

    def resolve_check(self, scene, player, key, *, quiet=False, apart=False):
        """``quiet``: sonucu DM anlatacak; "kontrolü başarısız" satırı hikâyeye yazılmaz.
        ``apart``: zar yalnız sahibinin; dövüşün herkesi ilgilendiren devamı ``reply``de ayrı döner."""
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), player)

            def once():
                check = self._checks(db, scene).get(player)
                if not check:
                    raise ValueError("Senden istenen bir zar yok.")
                fight = self._load(db, scene)
                if check.get("round") is not None:
                    build = self._party(db, scene)[player].get("build", {})
                    if (
                        not fight
                        or fight["ended"]
                        or fight["round"] != check["round"]
                        or self._current(fight) != player
                        or fight[slot := self._check_slot(fight, build, check)]
                    ):
                        raise ValueError("Bu zarın sırası geçti.")
                    if not check.get("save"):  # save tepkidir, eylem yemez
                        self._use(fight, slot)
                else:
                    fight = None
                party = self._party(db, scene)
                pc = party[player]
                if not pc["hp"]:
                    raise ValueError("Baygın karakter bu zarı atamaz.")
                sheet = pc.get("build", SHEETS[player])
                base, proficiency = self._check_parts(sheet, check)
                modifier = base + proficiency
                if check.get("save") and check["ability"] == "dex" and sheet.get("danger_sense"):
                    check = {**check, "advantage": True}
                die = mode_roll(lambda: lucky(sheet, self.d20(), self.d20), check["advantage"], check["disadvantage"])
                success = check_success(die, modifier, check["dc"])
                after = Report()
                if fight:
                    if not success and self._lifted(fight, player, check["dc"] - die - modifier):
                        success = True
                        name = character_name(party, player)
                        after.tell(f"Bardic Inspiration {name} için zarı kurtardı.", combat_prose.lifted(name))
                    if success and not check.get("save"):
                        self._pays_off(scene, fight, party, player, check, after)
                    self._settle(db, scene, fight, party, after, turn_over=fight["action"] and not check.get("save"))
                # mode_roll rolls a single die when both flags agree, so report "normal".
                mode = (
                    "advantage"
                    if check["advantage"] and not check["disadvantage"]
                    else "disadvantage"
                    if check["disadvantage"] and not check["advantage"]
                    else "normal"
                )
                self._spend_checks(db, scene, (player,))
                if not success and check.get("attempt"):
                    db.execute(
                        "INSERT OR IGNORE INTO rules_commands VALUES (?,?,?,?,?)",
                        (self._scope(scene), player, "failed-attempt:" + check["attempt"], "{}", "{}"),
                    )
                if check.get("auto"):
                    latest = (
                        db.execute(
                            "SELECT MAX(id) FROM table_messages WHERE scope=?", (self._scope(scene),)
                        ).fetchone()[0]
                        or 0
                    )
                    db.execute(
                        """INSERT INTO rules_auto_checks VALUES (?,?,?,?)
                        ON CONFLICT(scope,player,skill) DO UPDATE SET after_id=excluded.after_id""",
                        (self._scope(scene), player, check.get("skill") or check["ability"], latest),
                    )
                # The breakdown travels with the answer so the table can show where the
                # modifier came from. No check has an equipment component today: armour
                # and weapon dice come from EQUIPMENT, they never touch ability modifiers.
                result = bounded_check(
                    check, die, success, modifier=modifier, mode=mode, parts=(("Temel", base), ("Ustalık", proficiency))
                )
                if after:  # sıra geçti: rakibin karşılığı. Sessiz kontrolde DM'in sözünden sonra ayrıca yazılır.
                    alone = quiet or apart
                    result["reply" if alone else "text"] = " ".join(after if alone else (result["text"], *after))
                return result

            return self._record(db, scene, player, key, {"check": True}, once, quiet=quiet)

    def _pays_off(self, scene, fight, party, player, check, messages):
        """Dövüşte tutan zarın karşılığı: Medicine düşen arkadaşı dengeler, ötekiler sonraki vuruşa açık yaratır.

        Yoksa yaratıcı hamle, sırayı harcadığı için düz vurmaktan hep kötü olurdu."""
        fallen = [
            seat
            for seat in fight["position"]
            if seat in party and seat != player and not party[seat]["hp"] and not party[seat]["dead"]
        ]
        if check.get("skill") == "medicine" and fallen:
            seat = next((seat for seat in fallen if not party[seat]["stable"]), fallen[0])
            party[seat].update(stable=True, successes=0, failures=0)
            name = character_name(party, seat)
            messages.tell(f"{name} için ölüm tehlikesi geçti.", f"{name} hâlâ baygın ama nefesi düzene giriyor.")
        elif not check.get("topic"):
            self._edge(fight, "any")
            foe = foe_stats(scene, foe_id(fight))
            messages.tell(f"{foe['name']} bir an açık verdi; sıradaki vuruş Advantage alır.", combat_prose.opening(foe))

    def occupy(self, scene, player, key) -> dict:
        """Zarsız, dövüş dışı hamle de eylemdir: sıra geçer, rakip karşılık verir. Metni çağıran yazar."""
        with self.store._transaction(write=True) as db:

            def once():
                fight = self._load(db, scene)
                if not fight or fight["ended"] or self._current(fight) != player or fight["action"]:
                    raise ValueError("Şu an sıra sende değil.")
                party, messages = self._party(db, scene), Report()
                self._use(fight, "action")
                self._settle(db, scene, fight, party, messages, turn_over=fight["action"])
                return messages.result()

            return self._record(db, scene, player, key, {"occupy": True}, once, quiet=True)

    def projection(self, scene, player):
        with self.store._transaction() as db:
            fight = self._load_for(db, scene, player)
            checks = self._checks(db, scene)
            near = self.store.vision.near(db, scene, player)
            waiting = (seat for seat in near if seat in checks)
            check = checks.get(player) or next(
                (checks[seat] for seat in waiting if not self.store.own_check(db, scene, seat, checks[seat])), None
            )
            party = self._party(db, scene)
            pc = party.get(player) if fight else None
            own = party.get(player)
            sheet = own.get("build", SHEETS[player]) if own else None
            created = sheet is not None and "name" in sheet
            rolled = db.execute(
                "SELECT data FROM rules_score_rolls WHERE world=? AND campaign=? AND player=?",
                (scene.world_id, scene.campaign_id, player),
            ).fetchone()
            eligible = own is not None and self._open_sheet(db, scene, player)
            identity = (
                {
                    "name": sheet["name"],
                    "species": (
                        sheet["species_label"] + " (temel: " + _label(SPECIES, sheet["species"]) + ")"
                        if sheet.get("species_label")
                        else _label(SPECIES, sheet["species"])
                    ),
                    **({"species_note": sheet["species_note"]} if sheet.get("species_note") else {}),
                    **(
                        {"species_lore": peoples_lore()[sheet["species_label"]]}
                        if sheet.get("species_label") in peoples_lore()
                        else {}
                    ),
                    **(
                        {
                            "species_rarity": sheet["species_rarity"],
                            "species_reaction": SPECIES_RARITY.get(sheet["species_rarity"], ""),
                        }
                        if sheet.get("species_rarity")
                        else {}
                    ),
                    **(
                        {"homeland": HOMELANDS[sheet["homeland"]]["people"]}
                        if sheet.get("homeland") in HOMELANDS
                        else {}
                    ),
                    "archetype": _label(CLASSES, sheet["archetype"]),
                    "background": _label(BACKGROUNDS, sheet["background"]),
                    "background_about": BACKGROUNDS.get(sheet["background"], {}).get("summary", ""),
                    "scores": sheet["scores"],
                    "equipment": EQUIPMENT[sheet["gear"]]["label"],
                    "weapon_dice": sheet["weapon_dice"],
                    **(
                        {
                            "lineage": SPECIES[sheet["species"]]["lineage"][sheet["lineage"]]
                            if sheet.get("lineage")
                            else None,
                            "speed": sheet["speed"],
                            "proficiency": sheet["proficiency"],
                            "skills": [SKILLS[key][0] for key in sheet["skills"]],
                            "skill_bonuses": {
                                SKILLS[key][0]: sheet["stats"][ABILITIES.index(SKILLS[key][1])]
                                + sheet["proficiency"] * (2 if key in class_powers.expertise(sheet) else 1)
                                for key in sheet["skills"]
                            },
                            "saves": list(sheet["saves"]),
                            "feats": [ORIGIN_FEATS[key] for key in sheet["feats"]],
                            "tool": sheet["tool"],
                            "traits": list(sheet["traits"]),
                            "breath_type": DAMAGE_LABELS.get(sheet.get("breath")),
                            "magic_initiate": [
                                {
                                    "list": name.capitalize(),
                                    "cantrips": [SPELL_LISTS[name]["cantrips"][key] for key in choice["cantrips"]],
                                    "spell": SPELL_LISTS[name]["level1"][choice["spell"]],
                                    "ability": choice["ability"],
                                }
                                for name, choice in sheet.get("magic_initiate", {}).items()
                            ],
                        }
                        if "edition" in sheet
                        else {}
                    ),
                }
                if created
                else {}
            )
            public_party = [
                {
                    "id": actor,
                    "name": character_name(party, actor),
                    "portrait": art_file(member.get("build", {}).get("portrait")),
                    "archetype": member.get("build", {}).get("archetype"),
                    **{key: member[key] for key in ("hp", "max_hp", "dead", "stable", "prone", "dodge")},
                }
                for actor, member in party.items()
            ]
            gap = (
                abs(fight["position"].get(player, 0) - fight["position"]["enemy"])
                if pc and not fight["ended"]
                else None
            )
            states = self.store.memory.relationship_states(scene, player, (player,), database=db)
            mine = pc and not fight["ended"] and self._current(fight) == player
            waits = mine and player in fight.get("declared", {})
            rollable = self.rollable(db, scene, player, fight, party)
            return {
                # Sırası gelen oyuncunun tuşları (moves.py); saldırısı zar bekliyorsa yeni hamle sorulmaz.
                "moves": moves.in_fight(
                    fight,
                    party,
                    player,
                    sheet,
                    spells=self._spells(pc, player),
                    casts=CASTS,
                    reach=REACH,
                    stride=speed(sheet),
                    names={seat: character_name(party, seat) for seat in party},
                )
                if mine
                else [],
                "rollable": None if waits else rollable,
                "party": public_party,
                "npcs": [
                    {"id": npc, "state": NPC_STATES[change]}
                    for npc, change in sorted(states.items())
                    if change in NPC_STATES
                ],
                "creator": {
                    **creator_options(),
                    "portraits": PORTRAITS,
                    "portrait_species": FACE_SPECIES,
                    "peoples_lore": peoples_lore(),
                    "rolled": json.loads(rolled[0]) if rolled else None,
                }
                if eligible
                else None,
                "spells": self._spells(own, player) if own else [],
                "powers": class_powers.shown(own, own.get("build", {})) if own else [],
                "sheet": {
                    "hp": own["hp"],
                    "max_hp": own["max_hp"],
                    "armor": class_powers.armor(sheet),
                    "modifiers": sheet["stats"],
                    "weapon": sheet["weapon"],
                    "slots": own["slots"],
                    "potions": own["potion"],
                    "breath": own.get("breath", 0),
                    "relentless": own.get("relentless", False),
                    "level": sheet.get("level", own.get("level", LEVEL)),
                    "gains": class_powers.features(sheet),
                    "subclass": class_powers.subclass(sheet),
                    "slots_max": sheet["slots"],
                    "free_casts": own.get("free_casts", {}),
                    **identity,
                }
                if own
                else None,
                "combat": bool(fight and not fight["ended"]),
                "turn": self._current(fight) if fight and not fight["ended"] else None,
                "round": fight["round"] if fight else None,
                "order": list(fight["order"]) if fight and not fight["ended"] else [],
                "foe": foe_id(fight) if fight else None,
                "retreated": bool(fight and fight.get("retreated")),
                "withdrawn": list(fight.get("withdrawn", ())) if fight and not fight["ended"] else [],
                "foe_name": foe_stats(scene, foe_id(fight))["name"] if fight else None,
                "foe_health": self._foe_health(db, scene, fight),
                "own_hp": pc["hp"] if pc else None,
                "slots": pc["slots"] if pc else None,
                "potions": pc["potion"] if pc else None,
                "prone": pc["prone"] if pc else False,
                "dead": pc["dead"] if pc else False,
                "stable": pc["stable"] if pc else False,
                "dying": (dying := bool(pc) and self._dying(fight, party, player)),
                "death_saves": [pc["successes"], pc["failures"]] if pc and not pc["hp"] and not pc["stable"] else None,
                "strike": dying
                or bool(
                    fight
                    and not fight["ended"]
                    and self._current(fight) == player
                    and player in fight.get("declared", {})
                    and (not fight["action"] or fight["declared"][player] == "action_surge")
                ),
                "strike_calls": (fight or {}).get("calls", {}).get(player, 0),
                "strike_with": "Ölüm zarı" if dying else self._strike_label(fight, player),
                "acted": bool(fight and not fight["ended"] and fight["action"]),
                "enemy_distance": ("yakınında" if gap <= 5 else "uzakta" if gap <= 120 else "çok uzakta")
                if gap is not None
                else None,
                "check": bool(check and player == check["player"]),
                "proposed_stakes": check["stakes"] if check else None,
                "check_label": check.get("label") if check and player == check["player"] else None,
                # Zar atılmadan önce oyuncu kendi bonusunu görür; zorluk (DC) yalnız sonuçla gelir.
                "check_parts": self._public_parts(own, player, check) if check and player == check["player"] else None,
                "check_cancellable": bool(check and player == check["player"] and check.get("auto") == "player"),
            }
