"""Private campaign state. No seed record is serialized into a player projection."""

import json
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from player_intent import possible_guests, scene_entities
from reflex import words
from rules_room import SHEETS
from srd52 import BACKGROUNDS as SRD_BACKGROUNDS
from srd52 import CLASSES as SRD_CLASSES
from v4_turn import (
    FORBIDDEN,
    REST,
    bond,
    committed,
    departures,
    format_currency,
    match_order,
    mentions,
    public_line,
    rental,
    resting,
    still_gone,
)
from v4_world_lore import PUBLIC_LOCATIONS, format_vaelthar_date, format_vaelthar_era

TYPES = {"character", "faction", "location", "item", "concept", "event", "session", "clock", "rumor"}
# SRD 5.2.1 + Vaelthar background names (YH07); one source: srd52.
BACKGROUND = [value["name"] for value in SRD_BACKGROUNDS.values()]
CLASSES = [value["name"] for value in SRD_CLASSES.values()]
LOCAL = ["Bedel Taşıyıcısı", "Adı Silinen", "Gözsüz Kaçağı", "Ölü Taşıyıcısı Çırağı", "Tasdikhan Kâtibi"]
WITNESS = ["Kayıtlı", "Kayıt dışı", "Ailem beni saklıyor"]
QUESTIONS = {
    "İnsan": "Kime verdiğin söz seni hâlâ bağlıyor?",
    "Elf": "Kaç bedel taşıdın?",
    "Ork": "Hangi işte ustalaştın?",
    "Cüce": "Sana ilk işi kim verdi?",
    "Diğer": "Geçimini nereden sağlıyorsun?",
}
OPTIONS = dict(background=BACKGROUND, local=LOCAL, archetype=CLASSES, witness=WITNESS, people=list(QUESTIONS))
SCHEMA = """CREATE TABLE IF NOT EXISTS v4_campaign(
    scope TEXT PRIMARY KEY, data TEXT NOT NULL)"""
RELATIONS = ("borçlu", "korkuyor", "seviyor", "yalan_söylüyor", "bağlı")
SEED = Path(__file__).parent / "private" / "draskeld.json"


def entity(record):
    row = {"visibility": "dm", **record}
    if (
        row.get("type") not in TYPES
        or row["visibility"] not in ("player", "dm")
        or not isinstance(row.get("id"), str)
        or not row["id"]
    ):
        raise ValueError("Geçersiz varlık.")
    if row["type"] == "clock":
        if row["scope"] not in {"personal", "campaign"} or row["size"] != (4 if row["scope"] == "personal" else 6):
            raise ValueError("Geçersiz saat.")
    return row


class Canon:
    def __init__(self, rows):
        self.cast, self.clocks, self.clues, self.rumors = {}, {}, {}, {}
        self.private = set()
        self.ids = set()
        for value in rows:
            r = entity(value)
            key = r["id"]
            if key in self.ids:
                raise ValueError("Varlık tekrarı.")
            self.ids.add(key)
            if r["type"] == "character":
                self.cast[key] = r
                for c in r["clues"]:
                    if c["id"] in self.clues or c.get("revealed") is not False or c.get("visibility", "dm") != "dm":
                        raise ValueError("İpucu başlangıcı geçersiz.")
                    self.clues[c["id"]] = c
                self.private.update(words(r[k]) for k in ("past", "disclosures", "connections", "pitch") if r.get(k))
            elif r["type"] == "clock":
                self.clocks[key] = r
                self.private.add(words(r["label"]))
            elif r["type"] == "rumor" and r["visibility"] == "player":
                self.rumors[key] = r["text"]
            elif r["visibility"] == "dm" and r.get("text"):
                self.private.add(words(r["text"]))
        self.private.discard("")
        self.names = {k: r["name"].split()[0] for k, r in self.cast.items()}
        self.fragments = set()
        for text in self.private:
            tokens = text.split()
            self.fragments.update(" ".join(tokens[i : i + 6]) for i in range(len(tokens) - 5))

    def stamp(self, key):
        return sha256(self.clues[key]["text"].encode("utf-8")).hexdigest()

    def blocked(self, text, data):
        normalized = words(text)
        tokens = normalized.split()
        return bool(
            FORBIDDEN.search(normalized)
            or any(s in normalized for s in self.private)
            or any(" ".join(tokens[i : i + 6]) in self.fragments for i in range(len(tokens) - 5))
            or any(words(c["text"]) in normalized for key, c in self.clues.items() if key not in data["revealed"])
            or any(words(note) and words(note) in normalized for note in data["notes"].values())
        )


@lru_cache(maxsize=1)
def load_canon():
    if not SEED.exists():
        return Canon([])
    return Canon(json.loads(SEED.read_text(encoding="utf-8"))["records"])


class Campaign:
    def __init__(self, store, scene, roster, canon=None):
        self.store, self.scene, self.roster = store, scene, roster
        self.canon = canon or load_canon()
        self.key = json.dumps(scene[:2])
        with store._transaction(write=True) as db:
            db.execute(SCHEMA)
            data = self.load(db)
            for seat in self.roster:
                if seat in data["cards"] and self.start(data, seat):
                    self.save(db, data)

    def load(self, db):
        row = db.execute("SELECT data FROM v4_campaign WHERE scope=?", (self.key,)).fetchone()
        if row:
            data = json.loads(row[0])
            data["revealed"] = [
                key
                for key in data["revealed"]
                if key in self.canon.clues and data.get("release_hashes", {}).get(key) == self.canon.stamp(key)
            ]
            return data
        return dict(
            cards={},
            revealed=[],
            ticks={},
            notes={},
            sessions={},
            known=[],
            version=0,
            beliefs={},
            site="road",
            closed={},
            day=0,
        )

    def save(self, db, data):
        data["version"] += 1
        db.execute(
            "INSERT INTO v4_campaign VALUES (?,?) ON CONFLICT(scope) DO UPDATE SET data=excluded.data",
            (self.key, json.dumps(data)),
        )

    def session(self, data):
        return data["sessions"].setdefault(self.scene.session_id, dict(ended=False, bonds={}))

    def start(self, data, player):
        session = self.session(data)
        if player not in session["bonds"]:
            session["bonds"][player] = bond(data["cards"][player]["archetype"], self.store.rules.die)
            return True
        return False

    def forget_player(self, player):
        """Oyuncunun kartı, bond'u ve ekonomi günlüğü satırları silinir (veri silme talebi)."""
        with self.store._transaction(write=True) as db:
            data = self.load(db)
            data["cards"].pop(player, None)
            for session in data["sessions"].values():
                session.get("bonds", {}).pop(player, None)
            data["economy_log"] = [e for e in data.get("economy_log", []) if e.get("player") != player]
            self.save(db, data)

    def projection(self, player):
        with self.store._transaction(write=True) as db:
            data = self.load(db)
            session = self.session(data)
            if player == "dm":
                return dict(
                    links=data.get("links", {}),
                    relations=RELATIONS,
                    version=data["version"],
                    ended=session["ended"],
                    cast=list(self.canon.cast.values()),
                    day=data.get("day", 0),
                    calendar_date=format_vaelthar_date(data.get("day", 0)),
                    calendar_era=format_vaelthar_era(data.get("day", 0)),
                    world_locations=list(PUBLIC_LOCATIONS),
                    clocks=[dict(c, filled=data["ticks"].get(k, 0)) for k, c in self.canon.clocks.items()],
                    notes=data["notes"],
                    revealed=data["revealed"],
                    known=data["known"],
                    rumors=self.canon.rumors,
                    cards=data["cards"],
                    site=data["site"],
                    sites=REST,
                    beliefs=data["beliefs"],
                    closed=data["closed"].get(self.scene.session_id, {}).get("alley", []),
                    recent_economy=data.get("economy_log", [])[-8:],
                )
            if player not in self.roster:
                raise PermissionError
            card = data["cards"].get(player)
            profile = None
            if card:
                if self.start(data, player):
                    self.save(db, data)
                pc = self.store.rules._party(db, self.scene)[player]
                build = pc.get("build", {})
                profile = {k: card[k] for k in (*OPTIONS, "name", "answer", "chime", "seal", "rented")}
                profile.update(
                    name=build.get("name", card["name"]),
                    bond=session["bonds"][player],
                    currency_text=format_currency(card["chime"]),
                    equipment=build.get("equipment"),
                    hp=pc["hp"],
                    max_hp=pc["max_hp"],
                    hit_dice=pc.get("hit_dice", 1),
                )
            return dict(
                card=profile,
                options=OPTIONS,
                questions=QUESTIONS,
                calendar_date=format_vaelthar_date(data.get("day", 0)),
                calendar_era=format_vaelthar_era(data.get("day", 0)),
                world_locations=list(PUBLIC_LOCATIONS),
                rumors=[self.canon.rumors[k] for k in data["known"] if k in self.canon.rumors],
                clues=[
                    dict(kind=c["kind"], text=c["text"], revealed=True, visibility="player")
                    for k, c in self.canon.clues.items()
                    if k in data["revealed"]
                ],
                recent_economy=[e for e in data.get("economy_log", []) if e.get("player") == player][-8:],
            )

    def create(self, player, fields):
        if player not in self.roster:
            raise PermissionError
        if set(fields) != set(OPTIONS) | {"name", "answer"} or any(
            fields[k] not in values for k, values in OPTIONS.items()
        ):
            raise ValueError("Seçimleri kontrol et.")
        with self.store._transaction(write=True) as db:
            data = self.load(db)
            if player in data["cards"] or self.session(data)["ended"]:
                raise ValueError("Yeni kart açılamıyor.")
            for key, limit in (("name", 36), ("answer", 240)):
                value = fields[key]
                if (
                    not isinstance(value, str)
                    or not 1 <= len(value.strip()) <= limit
                    or not value.isprintable()
                    or self.canon.blocked(value, data)
                ):
                    raise ValueError("Kart metni geçersiz.")
            pc = self.store.rules._party(db, self.scene)[player]
            if pc.get("build"):
                fields["name"] = pc["build"]["name"]
            data["cards"][player] = dict(
                fields, chime=self.store.goods.purse(db, self.scene, player), rented=False, seal=False
            )
            self.start(data, player)
            self.save(db, data)

    def earn(self, player, chime, summary):
        """LB32: oturum arası kazancı oyuncunun kartına eklenir. Kartı yoksa False."""
        with self.store._transaction(write=True) as db:
            data = self.load(db)
            card = data["cards"].get(player)
            if not card:
                return False
            card["chime"] = int(card.get("chime", 0)) + int(chime)
            log = data.setdefault("economy_log", [])
            log.append({"day": int(data.get("day", 0)), "player": player, "op": "downtime", "summary": summary})
            del log[:-15]
            self.save(db, data)
        return True

    def manage(self, actor, version, op, key, value):
        if actor != "dm":
            raise PermissionError
        with self.store._transaction(write=True) as db:
            data = self.load(db)
            if version != data["version"]:
                raise ValueError("Defter güncellendi. Yeniden aç.")
            session = self.session(data)
            if op == "reveal" and key in self.canon.clues and key not in data["revealed"]:
                data["revealed"].append(key)
                data.setdefault("release_hashes", {})[key] = self.canon.stamp(key)
            elif op == "rumor" and key in self.canon.rumors and key not in data["known"]:
                data["known"].append(key)
            elif (
                op == "belief" and key in self.canon.cast and value in self.canon.rumors and key not in data["beliefs"]
            ):
                data["beliefs"][key] = value
            elif op == "close" and key in self.canon.cast:
                closed = data["closed"].setdefault(self.scene.session_id, {}).setdefault("alley", [])
                if key not in closed:
                    closed.append(key)
            elif op == "link" and value in RELATIONS:
                source, _, dest = key.partition("/")
                if source not in self.canon.cast or not any(
                    link["target"] == dest for link in self.canon.cast[source]["links"]
                ):
                    raise ValueError("Bağ bulunamadı.")
                data.setdefault("links", {})[key] = value
            elif op == "note" and key in self.canon.cast and len(value) <= 1000:
                data["notes"][key] = value.strip()
            elif op in ("end", "intervene", "tick") and key in self.canon.clocks:
                clock = self.canon.clocks[key]
                if op == "end":
                    if session["ended"] or clock["scope"] != "campaign":
                        raise ValueError("Bu oturum için kurum saati ilerletilemiyor.")
                    session["ended"] = True
                change = -1 if op == "intervene" else 1
                data["ticks"][key] = min(clock["size"], max(0, data["ticks"].get(key, 0) + change))
            elif op == "site" and key in REST:
                data["site"] = key
            elif op == "day" and re.fullmatch("[1-9][0-9]{0,2}", str(value)):
                step = int(value)
                if not 1 <= step <= 360:
                    raise ValueError("Geçersiz gün artışı.")
                data["day"] = data.get("day", 0) + step
            elif op in ("fund", "seal", "return") and key in self.roster and key in data["cards"]:
                card = data["cards"][key]
                if op == "seal":
                    card["seal"] = not card["seal"]
                elif op == "return":
                    card["rented"] = False
                elif re.fullmatch("[0-9]{1,7}", value):
                    card["chime"] = int(value)
                else:
                    raise ValueError("Geçersiz tutar.")
            else:
                raise ValueError("Bu işlem uygulanamadı.")
            self.save(db, data)

    def check_public(self, *lines):
        with self.store._transaction() as db:
            data = self.load(db)
            if any(self.canon.blocked(line, data) for line in lines):
                raise ValueError("Bu metin masaya açık değil.")

    def reserved(self, turn):
        return bool(
            mentions(turn.action, self.canon.names)
            or (turn.scene.scene_id == "alley" and committed(turn) and match_order(turn.action) is not None)
        )

    def can_speak(self, scene, key):
        with self.store._transaction() as db:
            closed = self.load(db)["closed"].get(scene.session_id, {}).get(scene.scene_id, [])
            return key not in left_scene(db, scene, closed)

    def manual(self, db, scene, line):
        data = self.load(db)
        names = {e.id: e.name for e in scene_entities(scene, False, visitors=possible_guests(scene))}
        names.update(self.canon.names)
        closed = data["closed"].setdefault(scene.session_id, {}).setdefault(scene.scene_id, [])
        if self.canon.blocked(line, data) or set(closed) & mentions(line, names):
            raise ValueError("Bu anlatım sahneye uygun değil.")
        leaving = departures(line, names)
        if leaving:
            closed.extend(sorted(leaving))
            self.save(db, data)

    def adjudicate(self, db, turn, line):
        """Runs under the same write transaction as the unique DM reply."""
        data = self.load(db)
        player = turn.player
        shared = turn.scene.scene_id == "alley"
        names = {
            e.id: e.name
            for e in turn.entities()
            if e.id.startswith(("guard_", "companion_", "opponent_", "rescuer_", "worker_"))
        }
        names.update(self.canon.names)
        closed = data["closed"].setdefault(turn.scene.session_id, {}).setdefault(turn.scene.scene_id, [])
        closed[:] = left_scene(db, turn.scene, closed)
        asked = mentions(turn.action, names)
        if turn.intent.target_id in names:
            asked.add(turn.intent.target_id)
        cast = asked & self.canon.cast.keys()
        if asked.intersection(closed):
            return "Konuşma sona erdi. Yanıt gelmiyor."
        if cast:
            if turn.intent.kind in ("planning", "hypothetical", "uncertain", "correction"):
                return "Bu henüz bir plan."
            if len(cast) > 1:
                return "Kiminle konuşuyorsun?"
            key = next(iter(cast))
            rumor = data["beliefs"].get(key)
            if not shared or not rumor or rumor not in self.canon.rumors:
                return "Bu konuda doğrulanmış bir yanıt yok."
            if rumor not in data["known"]:
                data["known"].append(rumor)
                self.save(db, data)
            return names[key] + ": “" + self.canon.rumors[rumor] + "”"
        order = match_order(turn.action) if committed(turn) and shared else None
        if order:
            card = data["cards"].get(player)
            if not card:
                return "Önce Oturum 0 kartını tamamla."
            if self.session(data)["ended"]:
                return "Bu oturum sona erdi."
            fight = self.store.rules._load(db, self.scene)
            if fight and not fight["ended"]:
                return "Bu işlem çatışma sırasında yapılamaz."
            if order == "pray":
                if self.start(data, player):
                    self.save(db, data)
                result = self.session(data)["bonds"][player]
                return result["result"] if result else "Duan sessizlikte kalıyor."
            if order == "buy":
                return "Lonca satış yapmıyor. Yalnız kira sözleşmesi düzenliyor."

            def _log_eco(op_name, summary):
                log = data.setdefault("economy_log", [])
                log.append({"day": int(data.get("day", 0)), "player": player, "op": op_name, "summary": summary})
                if len(log) > 15:
                    del log[:-15]

            if order == "rent":
                message = rental(card)
                _log_eco("rent", message)
                self.save(db, data)
                return message
            pc = self.store.rules._party(db, self.scene)[player]
            message = resting(pc, data["site"], pc.get("build", SHEETS[player]))
            self.store.rules.foe_rests(db, self.scene)
            _log_eco("rest", message)
            self.save(db, data)
            db.execute(
                """INSERT INTO rules_characters VALUES (?,?,?,?)
                ON CONFLICT(world,campaign,player) DO UPDATE SET data=excluded.data""",
                (self.scene.world_id, self.scene.campaign_id, player, json.dumps(pc)),
            )
            return message
        if self.canon.blocked(line, data) or mentions(line, self.canon.names):
            return "Bu konuda doğrulanmış bir yanıt yok."
        line = public_line(line, closed, names)
        leaving = departures(line, names)
        if leaving and turn.intent.kind not in ("planning", "hypothetical", "uncertain"):
            closed.extend(sorted(leaving - set(closed)))
            self.save(db, data)
        return line


def left_scene(db, scene, closed) -> list[str]:
    """Kapalı kişiler; eski bir hatanın yanlışlıkla kapattıkları çıkarılmış hâliyle (``still_gone``)."""
    if not closed or not isinstance(scene, tuple):
        return list(closed)
    names = {e.id: e.name for e in scene_entities(scene, False, visitors=possible_guests(scene))}
    rows = db.execute("SELECT text FROM table_messages WHERE scope=? AND author='dm' ORDER BY id", (json.dumps(scene),))
    return still_gone(closed, [row["text"] for row in rows], names)


def public_context(store, scene):
    """Read-only player-safe V4 context (site, known rumors, revealed clues). Never exposes DM notes or secrets."""
    key = json.dumps(scene[:2])
    with store._transaction(write=False) as db:
        has_table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v4_campaign'").fetchone()
        if not has_table:
            return None
        row = db.execute("SELECT data FROM v4_campaign WHERE scope=?", (key,)).fetchone()
        if not row:
            return None
        data = json.loads(row[0])
        sess_id = scene.session_id if hasattr(scene, "session_id") else (scene[2] if len(scene) > 2 else "")
        sc_id = scene.scene_id if hasattr(scene, "scene_id") else (scene[3] if len(scene) > 3 else "alley")
        closed_npcs = left_scene(db, scene, data.get("closed", {}).get(sess_id, {}).get(sc_id, []))
    canon = load_canon()
    revealed = [
        {"kind": c["kind"], "text": c["text"]}
        for k, c in canon.clues.items()
        if k in data.get("revealed", []) and data.get("release_hashes", {}).get(k) == canon.stamp(k)
    ]
    rumors = [canon.rumors[k] for k in data.get("known", []) if k in canon.rumors]
    site_key = data.get("site", "road")
    return {
        "site": REST.get(site_key, site_key),
        "calendar_date": format_vaelthar_date(data.get("day", 0)),
        "calendar_era": format_vaelthar_era(data.get("day", 0)),
        "known_rumors": rumors,
        "revealed_clues": revealed,
        "closed_npcs": closed_npcs,
    }
