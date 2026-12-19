"""Deterministic starter D&D rules and durable room encounters."""
import json

from d20_odds import attack_hits
from dice import crypto
from seats import SEAT_ORDER, LABELS as SEAT_LABELS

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
CREATE TABLE IF NOT EXISTS rules_checks (
 scope TEXT PRIMARY KEY REFERENCES scenes(scope), data TEXT NOT NULL
);
"""
LABELS = {**SEAT_LABELS, "enemy": "Haydut"}
ABILITIES = ("str", "dex", "con", "int", "wis", "cha")
# NPC demeanour as the table can see it. Observable bearing only: no numbers, no
# hidden intent, and an NPC with no witnessed history carries no label at all
# (AUTHENTICITY D01-D30: the screen never grades what the characters cannot see).
NPC_STATES = {"strain": "huzursuz", "trust": "ısınmış", "boundary": "mesafeli", "repair": "yumuşamış"}
#: Ready-made sheets for the seats a table may have. The two extra seats keep the
#: same shape as the original pair so the rules engine needs no special case; a
#: table only ever sees the seats its scene authorizes (see ``_party``).
SHEETS = {
    "onur": {"hp": 12, "ac": 15, "stats": (3, 1, 2, 0, 0, 0), "weapon": (8, 3), "slots": 0, "potion": 1},
    "guest": {"hp": 10, "ac": 14, "stats": (0, 2, 2, 0, 3, 0), "weapon": (6, 0), "slots": 2, "potion": 1},
    "p3": {"hp": 11, "ac": 14, "stats": (2, 1, 2, 0, 1, 0), "weapon": (8, 2), "slots": 0, "potion": 1},
    "p4": {"hp": 9, "ac": 13, "stats": (1, 2, 1, 1, 2, 0), "weapon": (6, 2), "slots": 2, "potion": 1},
}
POINT_COSTS = (0, 1, 2, 3, 4, 5, 7, 9)
SPECIES = {"human": "İnsan", "elf": "Elf"}
BACKGROUNDS = {"guard": ("Muhafız", ("str", "int", "wis")), "sage": ("Bilge", ("con", "int", "wis"))}
CLASSES = {"fighter": ("Savaşçı", 10, 0), "wizard": ("Büyücü", 6, 2)}
EQUIPMENT = {
    "heavy": ("fighter", "Zincir zırh ve çift elli kılıç", 16, False, (2, 6), False),
    "light": ("fighter", "Çivili deri zırh ve kısa kılıç", 12, True, (1, 6), True),
    "staff": ("wizard", "Asa, büyü kitabı ve giysi", 10, True, (1, 6), False),
    "dagger": ("wizard", "Hançer, büyü kitabı ve giysi", 10, True, (1, 4), True),
}


def build_character(form):
    name = form.get("name", "").strip()
    species, archetype, background, gear = (form.get(key) for key in ("species", "archetype", "background", "equipment"))
    if not 1 <= len(name) <= 36 or not name.isprintable() or species not in SPECIES or background not in BACKGROUNDS:
        raise ValueError("Geçerli bir isim, tür ve geçmiş seç.")
    if archetype not in CLASSES or gear not in EQUIPMENT or EQUIPMENT[gear][0] != archetype:
        raise ValueError("Sınıfına uygun başlangıç ekipmanını seç.")
    try:
        scores = tuple(int(form.get(ability, "")) for ability in ABILITIES)
    except ValueError:
        raise ValueError("Altı özellik için tam sayı gir.") from None
    if any(not 8 <= score <= 15 for score in scores) or sum(POINT_COSTS[score - 8] for score in scores) > 27:
        raise ValueError("Özellikler 8–15 arasında olmalı ve 27 puanı aşmamalı.")
    boost, minor = form.get("boost"), form.get("minor")
    if boost == minor or any(ability not in BACKGROUNDS[background][1] for ability in (boost, minor)):
        raise ValueError("Geçmişinin iki farklı özelliğine +2 ve +1 ver.")
    scores = tuple(score + (2 if ability == boost else 1 if ability == minor else 0)
                   for ability, score in zip(ABILITIES, scores))
    if gear == "heavy" and scores[0] < 13:
        raise ValueError("Bu masa zincir zırh için en az 13 Güç gerektirir.")
    stats = tuple((score - 10) // 2 for score in scores)
    _, _, armor, add_dex, (count, sides), finesse = EQUIPMENT[gear]
    attack = max(stats[0], stats[1]) if finesse else stats[0]
    _, die, slots = CLASSES[archetype]
    return {"name": name, "species": species, "archetype": archetype, "background": background,
            "gear": gear, "scores": scores, "stats": stats, "ac": armor + (stats[1] if add_dex else 0),
            "weapon": (sides, attack), "weapon_dice": count, "attack": attack,
            "hp": max(1, die + stats[2]), "slots": slots, "potion": 0}


def character_name(party, actor):
    return party[actor].get("build", {}).get("name", LABELS[actor])


ENEMY = {"initiative": 1, "hit": 3, "weapon": (6, 1), "save": 1, "edition": 2014}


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

    @staticmethod
    def _fresh(actor, sheet=None):
        sheet = sheet or SHEETS[actor]
        return {"hp": sheet["hp"], "max_hp": sheet["hp"], "potion": sheet["potion"], "slots": sheet["slots"],
                "stable": False, "dead": False, "prone": False, "dodge": False, "successes": 0, "failures": 0}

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
        stored = db.execute("SELECT player,data FROM rules_characters WHERE world=? AND campaign=?",
                            (scene.world_id, scene.campaign_id))
        state = {row["player"]: json.loads(row["data"]) for row in stored}
        return {actor: state.get(actor, self._fresh(actor)) for actor in self._table_seats(db, scene)}

    def adventure_modifier(self, db, scene, actor, ability):
        build = self._party(db, scene)[actor].get("build")
        return build["stats"][ABILITIES.index(ability)] if build else 2

    def create_character(self, scene, actor, form):
        if actor not in SHEETS:
            raise PermissionError("Karakteri kendi oyuncu koltuğunda oluştur.")
        build = build_character(form)
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), actor)
            previous = db.execute("""SELECT 1 FROM rules_characters
                WHERE world=? AND campaign=? AND player=?""", (scene.world_id, scene.campaign_id, actor)).fetchone()
            if previous:
                raise ValueError("Bu kampanyada kayıtlı karakterin var. Mevcut kayıt korundu.")
            pc = self._fresh(actor, build)
            pc["build"] = build
            db.execute("INSERT INTO rules_characters VALUES (?,?,?,?)",
                       (scene.world_id, scene.campaign_id, actor, json.dumps(pc)))

    def forget_character(self, scene, actor):
        """A seat handed back before play began: its next holder starts with a blank sheet."""
        with self.store._transaction(write=True) as db:
            db.execute("DELETE FROM rules_characters WHERE world=? AND campaign=? AND player=?",
                       (scene.world_id, scene.campaign_id, actor))

    def _log(self, db, scene, key, text):
        db.execute("INSERT INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
                   (self._scope(scene), "internal-rules:" + key, text))

    def _record(self, db, scene, actor, key, action, execute):
        packed = json.dumps(action, sort_keys=True)
        prior = db.execute("SELECT input,result FROM rules_commands WHERE scope=? AND actor=? AND key=?",
                           (self._scope(scene), actor, key)).fetchone()
        if prior:
            if prior["input"] != packed:
                raise ValueError("Bu istek anahtarı başka hamleye ait.")
            return json.loads(prior["result"])
        result = execute()
        db.execute("INSERT INTO rules_commands VALUES (?,?,?,?,?)",
                   (self._scope(scene), actor, key, packed, json.dumps(result)))
        self._log(db, scene, actor + ":" + key, result["text"])
        return result

    def _save(self, db, scene, fight, party):
        db.execute("""
            INSERT INTO rules_encounters VALUES (?,?)
            ON CONFLICT(scope) DO UPDATE SET data=excluded.data
        """, (self._scope(scene), json.dumps(fight)))
        for actor, pc in party.items():
            db.execute("""
                INSERT INTO rules_characters VALUES (?,?,?,?)
                ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data
            """, (scene.world_id, scene.campaign_id, actor, json.dumps(pc)))

    def _enemy(self, db, scene):
        row = self.store._load_scene(db, self._scope(scene))
        return self.store._load_combat_target(db, scene, row, self.store._primary_target(scene))

    def start(self, scene, key, distance):
        with self.store._transaction(write=True) as db:
            def start_once():
                old = self._load(db, scene)
                story = self.store.adventure._row(db, scene)
                if old or story and json.loads(story["state"])["ending"] or not self._enemy(db, scene)["hp"]:
                    raise ValueError("Burada yeni karşılaşma açılamıyor.")
                if db.execute("""
                    SELECT 1 FROM rules_encounters
                    WHERE json_extract(scope,'$[0]')=? AND json_extract(scope,'$[1]')=?
                    AND json_extract(data,'$.ended')=0 LIMIT 1
                """, (scene.world_id, scene.campaign_id)).fetchone():
                    raise ValueError("Bu kampanyada sürmekte olan bir karşılaşma var.")
                party = self._party(db, scene)
                if not any(p["hp"] for p in party.values()):
                    raise ValueError("Oyuncu karakterleri karşılaşmaya hazır değil.")
                if (story and story["pending"]) or db.execute(
                    "SELECT 1 FROM rules_checks WHERE scope=?", (self._scope(scene),)
                ).fetchone():
                    raise ValueError("Önce masadaki açık kontrolü çöz.")
                for pc in party.values():
                    pc["dodge"] = False
                stats = {actor: party[actor].get("build", SHEETS[actor])["stats"][1] for actor in party}
                stats["enemy"] = ENEMY["initiative"]
                initiative = {actor: (self.d20() + mod, mod) for actor, mod in stats.items()
                              if actor == "enemy" or not party[actor]["dead"]}
                order = sorted(initiative, key=lambda actor: (-initiative[actor][0], -initiative[actor][1], actor))
                fight = {"order": order, "index": 0, "round": 1,
                         "position": {**{seat: 0 for seat in party}, "enemy": distance},
                         "enemy_prone": False, "action": False, "bonus": False, "distance": 30, "ended": False,
                         "death_roll": False}
                db.execute("DELETE FROM attack_permissions WHERE scope=?", (self._scope(scene),))
                messages = ["Savaş sırası belirlendi."]
                self._automatic(db, scene, fight, party, messages)
                self._save(db, scene, fight, party)
                return {"text": " ".join(messages)}
            return self._record(db, scene, "dm", key, {"start": distance}, start_once)

    @staticmethod
    def _current(fight):
        return fight["order"][fight["index"]]

    def _next(self, fight, party):
        fight["index"] += 1
        if fight["index"] == len(fight["order"]):
            fight["index"] = 0
            fight["round"] += 1
        fight.update(action=False, bonus=False, distance=30, death_roll=False)
        actor = self._current(fight)
        if actor in party:
            party[actor]["dodge"] = False

    def _automatic(self, db, scene, fight, party, messages):
        if not self._enemy(db, scene)["hp"] or all(pc["dead"] or pc["stable"] for pc in party.values()):
            fight["ended"] = True
            return
        while True:
            actor = self._current(fight)
            if actor in party and not party[actor]["dead"] and not party[actor]["stable"]:
                return
            if actor == "enemy":
                targets = [name for name, pc in party.items() if pc["hp"] > 0]
                if targets:
                    target = min(targets, key=lambda name: (abs(fight["position"].get(name, 0) - fight["position"]["enemy"]), name))
                    pc = party[target]
                    before, after = fight["position"]["enemy"], fight["position"].get(target, 0)
                    reach = 15 if fight["enemy_prone"] else 30
                    fight["enemy_prone"] = False
                    gap = abs(before - after)
                    movement = min(reach, max(0, gap - 5))
                    fight["position"]["enemy"] += movement if after > before else -movement
                    if abs(fight["position"]["enemy"] - after) <= 5:
                        roll = mode_roll(self.d20, pc["prone"], pc["dodge"])
                        hit = attack_hits(roll, pc.get("build", SHEETS[target])["ac"], ENEMY["hit"])
                        if hit:
                            sides, bonus = ENEMY["weapon"]
                            hurt(pc, self.die(sides) + (self.die(sides) if roll == 20 else 0) + bonus, roll == 20)
                        messages.append(f"Haydut {character_name(party, target)} karakterine hamle yaptı. " +
                                        ("Darbe isabet etti." if hit else "Darbe ıskaladı."))
                        if pc["hp"] == 0:
                            messages.append(f"{character_name(party, target)} " + ("öldü." if pc["dead"] else "bilincini kaybetti."))
                    else:
                        messages.append("Haydut size doğru yaklaşıyor.")
                else:
                    messages.append("Haydut ayakta kalan bir rakip görmeyince mesafesini koruyor.")
            if all(pc["dead"] or pc["stable"] for pc in party.values()):
                fight["ended"] = True
                return
            self._next(fight, party)

    def act(self, scene, player, key, action, target=None, feet=None):
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), player)
            def once():
                fight = self._load(db, scene)
                if not fight or fight["ended"] or self._current(fight) != player:
                    raise ValueError("Bu hamle için etkin savaş sıran yok.")
                party = self._party(db, scene)
                pc = party[player]
                text = self._move(db, scene, key, fight, party, player, pc, action, target, feet)
                messages = [text]
                if action == "end":
                    db.execute("DELETE FROM rules_checks WHERE scope=?", (self._scope(scene),))
                    self._next(fight, party)
                    self._automatic(db, scene, fight, party, messages)
                if not self._enemy(db, scene)["hp"]:
                    fight["ended"] = True
                    db.execute("DELETE FROM rules_checks WHERE scope=?", (self._scope(scene),))
                    messages.append("Karşılaşma bitti.")
                self._save(db, scene, fight, party)
                return {"text": " ".join(messages)}
            return self._record(db, scene, player, key, {"action": action, "target": target, "feet": feet}, once)

    def _move(self, db, scene, key, fight, party, player, pc, action, target, feet):
        sheet = pc.get("build", SHEETS[player])
        if not pc["hp"] and action not in {"death_save", "end"}:
            raise ValueError("Bilinçsizken bu hamle yapılamaz.")
        if action == "death_save":
            if pc["hp"] or pc["stable"] or pc["dead"] or fight["death_roll"]:
                raise ValueError("Bu sırada ölüm zarı gerekmiyor.")
            death_save(pc, self.d20())
            fight["death_roll"] = True
            if pc["dead"]:
                return "Karakter öldü."
            if pc["stable"]:
                return "Karakter dengelendi."
            return "Karakter bilincini kazandı." if pc["hp"] else "Ölüm zarı kaydedildi."
        if action == "end":
            if not pc["hp"] and not pc["stable"] and not pc["dead"] and not fight["death_roll"]:
                raise ValueError("Önce ölüm zarını çöz.")
            return f"{character_name(party, player)} sırasını bitirdi."
        if action == "stand":
            if not pc["prone"] or fight["distance"] < 15:
                raise ValueError("Ayağa kalkmak için yeterli hareket yok.")
            pc["prone"] = False
            fight["distance"] -= 15
            return f"{character_name(party, player)} ayağa kalktı."
        positions = fight["position"]
        # A seat that joined while the fight was already running has no position yet.
        positions.setdefault(player, 0)
        if action == "move":
            if type(feet) is not int or not 1 <= abs(feet) <= 30:
                raise ValueError("Geçersiz adım.")
            cost = abs(feet) * (2 if pc["prone"] else 1)
            if cost > fight["distance"]:
                raise ValueError("Bu sırada o kadar hareketin kalmadı.")
            positions[player] += feet
            fight["distance"] -= cost
            return f"{character_name(party, player)} konum değiştirdi."
        bonus = action == "potion"
        action_slot = "bonus" if bonus else "action"
        if fight[action_slot]:
            raise ValueError("Bu sıradaki ilgili eylem harcandı.")
        if action in {"attack", "fire_bolt", "shove"}:
            gap = abs(positions[player] - positions["enemy"])
            enemy = self._enemy(db, scene)
            if not enemy["hp"] or gap > (120 if action == "fire_bolt" else 5):
                raise ValueError("Hedef menzilde veya ayakta değil.")
            if action == "shove":
                dc = 8 + 2 + sheet["stats"][0]
                fell = not check_success(self.d20(), ENEMY["save"], dc)
                fight["enemy_prone"] |= fell
                text = "Haydut yere düşürüldü." if fell else "İtme sonuç vermedi."
            else:
                if action == "fire_bolt" and sheet.get("archetype", "wizard" if player == "guest" else "") != "wizard":
                    raise ValueError("Bu karakter Alev Oku bilmiyor.")
                spell_ability = 3 if "build" in pc else 4
                mod = (sheet["stats"][spell_ability] if action == "fire_bolt"
                       else sheet.get("attack", sheet["stats"][0])) + 2
                roll = mode_roll(self.d20, fight["enemy_prone"] and gap <= 5,
                                 pc["prone"] or fight["enemy_prone"] and gap > 5 or action == "fire_bolt" and gap <= 5)
                hit = attack_hits(roll, enemy["armor_class"], mod)
                sides, fixed = (10, 0) if action == "fire_bolt" else sheet["weapon"]
                count = 1 if action == "fire_bolt" else sheet.get("weapon_dice", 1)
                damage = max(0, sum(self.die(sides) for _ in range(count * (2 if roll == 20 else 1))) + fixed) if hit else 0
                event = self.store._commit_npc_strike(db, scene, player, "internal-rules:" + key,
                                                      self.store._load_scene(db, self._scope(scene)),
                                                      self.store._primary_target(scene), enemy, roll, hit, damage)
                text = "Haydut yere düştü." if event["hp"] == 0 else (
                    "Kritik darbe isabet etti." if roll == 20 else "Hamle isabet etti." if hit else "Hamle ıskaladı."
                )
        elif action == "dodge":
            pc["dodge"] = True
            text = f"{character_name(party, player)} savunmaya hazırlanıyor."
        elif action in {"cure_wounds", "potion"}:
            recipient = target or player
            if recipient not in party or abs(positions[player] - positions[recipient]) > 5 or party[recipient]["dead"]:
                raise ValueError("İyileştirme hedefi geçersiz veya menzil dışında.")
            if action == "cure_wounds":
                if player != "guest" or "build" in pc or not pc["slots"]:
                    raise ValueError("Gerekli büyü veya büyü yuvası yok.")
                pc["slots"] -= 1
                amount = self.die(8) + self.die(8) + sheet["stats"][4]
            else:
                if not pc["potion"]:
                    raise ValueError("Envanterinde iksir yok.")
                pc["potion"] -= 1
                amount = self.die(4) + self.die(4) + 2
            heal(party[recipient], amount)
            text = f"{character_name(party, recipient)} iyileşti."
        else:
            raise ValueError("Geçersiz savaş eylemi.")
        fight[action_slot] = True
        return text

    def offer(self, scene, key, data):
        with self.store._transaction(write=True) as db:
            def once():
                self.store._load_scene(db, self._scope(scene), data["player"])
                fight = self._load(db, scene)
                if fight and not fight["ended"]:
                    if self._current(fight) != data["player"] or fight["action"]:
                        raise ValueError("Kuralı sınayacak oyuncunun kullanılabilir eylemi yok.")
                    data["round"] = fight["round"]
                if db.execute("SELECT 1 FROM rules_checks WHERE scope=?", (self._scope(scene),)).fetchone():
                    raise ValueError("Masada bekleyen bir yetenek kontrolü var.")
                db.execute("INSERT INTO rules_checks VALUES (?,?)", (self._scope(scene), json.dumps(data)))
                return {"text": data["stakes"]}
            return self._record(db, scene, "dm", key, dict(data), once)

    def resolve_check(self, scene, player, key):
        with self.store._transaction(write=True) as db:
            self.store._load_scene(db, self._scope(scene), player)
            def once():
                row = db.execute("SELECT data FROM rules_checks WHERE scope=?", (self._scope(scene),)).fetchone()
                check = json.loads(row[0]) if row else None
                if not check or check["player"] != player:
                    raise ValueError("Bu oyuncuyu bekleyen bir kontrol yok.")
                fight = self._load(db, scene)
                if check.get("round") is not None:
                    if not fight or fight["ended"] or fight["round"] != check["round"] or self._current(fight) != player or fight["action"]:
                        raise ValueError("Kontrol artık bu sıraya ait değil.")
                    fight["action"] = True
                    self._save(db, scene, fight, self._party(db, scene))
                pc = self._party(db, scene)[player]
                if not pc["hp"]:
                    raise ValueError("Bilinçsiz karakter kontrol yapamaz.")
                base = pc.get("build", SHEETS[player])["stats"][ABILITIES.index(check["ability"])]
                proficiency = 2 if check["proficient"] else 0
                modifier = base + proficiency
                die = mode_roll(self.d20, check["advantage"], check["disadvantage"])
                success = check_success(die, modifier, check["dc"])
                # mode_roll rolls a single die when both flags agree, so report "normal".
                mode = ("advantage" if check["advantage"] and not check["disadvantage"]
                        else "disadvantage" if check["disadvantage"] and not check["advantage"]
                        else "normal")
                db.execute("DELETE FROM rules_checks WHERE scope=?", (self._scope(scene),))
                # The breakdown travels with the answer so the table can show where the
                # modifier came from. No check has an equipment component today: armour
                # and weapon dice come from EQUIPMENT, they never touch ability modifiers.
                return bounded_check(check, die, success, modifier=modifier, mode=mode,
                                     parts=(("Temel", base), ("Ustalık", proficiency)))
            return self._record(db, scene, player, key, {"check": True}, once)

    def projection(self, scene, player):
        with self.store._transaction() as db:
            fight = self._load(db, scene)
            check = db.execute("SELECT data FROM rules_checks WHERE scope=?", (self._scope(scene),)).fetchone()
            check = json.loads(check[0]) if check else None
            party = self._party(db, scene)
            pc = party.get(player) if fight else None
            own = party.get(player)
            sheet = own.get("build", SHEETS[player]) if own else None
            created = sheet is not None and "name" in sheet
            eligible = own is not None and not db.execute("""SELECT 1 FROM rules_characters
                WHERE world=? AND campaign=? AND player=?""", (scene.world_id, scene.campaign_id, player)).fetchone()
            identity = {"name": sheet["name"], "species": SPECIES[sheet["species"]],
                        "archetype": CLASSES[sheet["archetype"]][0], "background": BACKGROUNDS[sheet["background"]][0],
                        "scores": sheet["scores"], "equipment": EQUIPMENT[sheet["gear"]][1],
                        "weapon_dice": sheet["weapon_dice"]} if created else {}
            public_party = [
                {"id": actor, "name": character_name(party, actor),
                 **{key: member[key] for key in ("hp", "max_hp", "dead", "stable", "prone", "dodge")}}
                for actor, member in party.items()
            ]
            gap = abs(fight["position"].get(player, 0) - fight["position"]["enemy"]) if pc and not fight["ended"] else None
            states = self.store.memory.relationship_states(scene, player, (player,), database=db)
            return {"party": public_party,
                    "npcs": [{"id": npc, "state": NPC_STATES[change]}
                             for npc, change in sorted(states.items()) if change in NPC_STATES],
                    "creator": {"species": SPECIES, "classes": {key: data[0] for key, data in CLASSES.items()},
                                "backgrounds": BACKGROUNDS, "equipment": {key: data[:2] for key, data in EQUIPMENT.items()},
                                "costs": POINT_COSTS} if eligible else None,
                    "spells": (["fire_bolt"] if sheet["archetype"] == "wizard" else []) if created
                              else ["fire_bolt", "cure_wounds"] if player == "guest" else [],
                    "sheet": {"hp": own["hp"], "max_hp": own["max_hp"], "armor": sheet["ac"],
                              "modifiers": sheet["stats"], "weapon": sheet["weapon"],
                              "slots": own["slots"], "potions": own["potion"], **identity} if own else None,
                    "combat": bool(fight and not fight["ended"]),
                    "turn": self._current(fight) if fight and not fight["ended"] else None,
                    "round": fight["round"] if fight else None,
                    "own_hp": pc["hp"] if pc else None, "slots": pc["slots"] if pc else None,
                    "potions": pc["potion"] if pc else None,
                    "prone": pc["prone"] if pc else False,
                    "dead": pc["dead"] if pc else False,
                    "stable": pc["stable"] if pc else False,
                    "enemy_distance": ("yakınında" if gap <= 5 else "uzakta" if gap <= 120 else "çok uzakta")
                                      if gap is not None else None,
                    "check": bool(check and player == check["player"]),
                    "proposed_stakes": check["stakes"] if check else None}
