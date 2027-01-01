"""Authoritative in-room state for the one-shot a table opens with.

The rules are the same in every corner of the world; the words come from ``openings.py``.
"""

import json
from dataclasses import asdict, dataclass, replace

import gathering
from chapter_book import with_hook
from goods import wares
from memory_store import EntityRef
from openings import load_openings, opening_for, opening_id, opening_text
from plot import beat_every, chooses, load_plots, plot_for
from rules_room import RulesRoom, check_success
from vision import check_ability

import seats

MOVES = ("signal", "open_route", "secure", "extract", "withdraw", "wait")
CHECK_ABILITIES = {"signal": "wis", "open_route": "str", "secure": "dex", "extract": "str"}
#: Onay sorusu gerektirebilen adımlar; soruların metni açılıştadır.
CONFIRMABLE = ("signal", "open_route", "secure", "extract")

#: Üst üste tutmayan denemede aynı cümle yinelenmez; yaklaşıldığı duyulur.
AGAIN = (
    "Yine olmuyor, ama aradaki mesafe bu kez bir kol boyu kalıyor.",
    "Bu da tutmuyor, yine de tutunacak sağlam yer artık belli.",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS adventure_runs (
    scope TEXT PRIMARY KEY REFERENCES scenes(scope),
    state TEXT NOT NULL,
    pending TEXT
);
CREATE TABLE IF NOT EXISTS adventure_rolls (
    scope TEXT NOT NULL REFERENCES adventure_runs(scope),
    player TEXT NOT NULL,
    request_key TEXT NOT NULL,
    result TEXT NOT NULL,
    PRIMARY KEY(scope, player, request_key)
);
"""


@dataclass(frozen=True)
class StoryState:
    pressure: int = 0
    signal: bool = False
    open_route: bool = False
    secure: bool = False
    ending: str = ""
    ending_text: str = ""
    leaving: tuple[str, ...] = ()
    #: Üst üste tutmayan denemeler: her biri sonrakini kolaylaştırır, kötü zar masayı kilitlemez.
    tries: int = 0
    #: Son hamleden beri geçen söz sayısı ve anlatılan gelişmeler (``drift``).
    idle: int = 0
    beat: int = 0
    #: Son karar sahibi (kapanışta teyit eden koltuk) ve muhafızdan bir kez alınan süre.
    vow: str = ""
    held: bool = False
    #: Olaydan önceki buluşma (``gathering``): anlatılan bekleyiş adımı; -1 ise bekleyiş yok ya da bitti.
    hall: int = -1
    gathered: bool = False
    #: Bekleyişte kesinleşen ve unutulmayacak olaylar.
    deeds: tuple[str, ...] = ()
    #: Aynı kararı daha önce söylemiş, kendi teyidi beklenen diğer koltuklar.
    other_vows: tuple[str, ...] = ()
    hall_message: int = 0  # Aynı bekleme isteği, yeniden bağlantıda ikinci adımı atmasın.

    @property
    def pending_vows(self) -> tuple[str, ...]:
        return (*self.other_vows, self.vow) if self.vow and not self.ending else ()

    def without_vow(self, player):
        remaining = tuple(seat for seat in self.pending_vows if seat != player)
        return replace(self, vow=remaining[-1] if remaining else "", other_vows=remaining[:-1])

    @property
    def waiting(self) -> bool:
        return self.hall >= 0

    def context(self):
        data = asdict(self)
        if not self.hall_message:
            data.pop("hall_message")
        if not self.other_vows:
            data.pop("other_vows")  # Eski tek koltuklu biçimi ve buluşmanın başlangıç karşılaştırmasını koru.
        return data

    def public(self, opening):
        # Oyuncunun yaptığı sahnede değişiklik yarattıysa durum satırı da onu söyler.
        done = [step for step in ("open_route", "secure") if getattr(self, step)]
        moved = opening.get("progress", {}).get("both" if len(done) == 2 else done[0]) if done else None
        if self.waiting:
            book = gathering.gathering_of(opening)
            message = gathering.status(self, book)
            if gathering.moment_open(self, book):
                message += " “Bekliyorum” dersen müdahale etmeden geçersin."
            else:
                message += " Zamanı ilerletmek için “Bekliyorum” de."
        elif self.ending:
            message = self.ending_text or opening["terminal"][self.ending]
        elif self.pressure >= 4:
            message = " ".join(filter(None, (opening["pressure"][-1], moved)))
        elif self.pressure >= 2:
            message = " ".join(filter(None, (opening["pressure"][0], moved)))
        else:
            # İlk gelişmeden sonra durum satırı neyin söz konusu olduğunu da söyler.
            stakes = next((load_plots()[key]["else"] for key, item in load_openings().items() if item is opening), None)
            message = moved or (stakes if self.beat else None) or opening["status"]
        return {"closed": bool(self.ending), "message": message}


class Adventure:
    def __init__(self, transaction, memory, roll, world, modifier):
        self.transaction = transaction
        self.memory = memory
        self.roll = roll
        self.world = world
        self.modifier = modifier
        #: Bilinçsiz yatanlar (captives.Captives.down); depo bağlar.
        self.downed = lambda db, scene: set()
        #: Koltuğun karakter adı (rules_room.RulesRoom.called); depo bağlar.
        self.called = lambda db, scene, player: None
        #: Kimin duyduğu (vision.Vision) ve verilen sözler (deeds.Deeds); depo bağlar.
        self.vision = self.deeds = self.goods = None

    @staticmethod
    def _row(db, scene):
        return db.execute("SELECT * FROM adventure_runs WHERE scope=?", (json.dumps(scene),)).fetchone()

    @staticmethod
    def read(row) -> StoryState:
        return StoryState(**json.loads(row["state"]))

    def told(self, scene, action_id) -> str:
        """Riskli hamlenin masaya yazılan sonucu."""
        with self.transaction() as db:
            row = db.execute(
                "SELECT text FROM table_messages WHERE scope=? AND request_key=?",
                (json.dumps(scene), f"internal-adventure:check:{action_id}"),
            ).fetchone()
        return row["text"] if row else ""

    def start(self, scene):
        with self.transaction(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO adventure_runs(scope,state) VALUES (?,?)",
                (json.dumps(scene), json.dumps(StoryState().context())),
            )
            self._say(db, scene, "opening", opening_text(opening_for(scene)))
            state = StoryState(**json.loads(self._row(db, scene)["state"]))
            if state.ending:
                self.world.closed_adventure(db, scene, state.ending, alerted=state.signal)

    def gather(self, scene) -> bool:
        """Masa açılırken olay beklemeye alınır: önce ekibin buluştuğu yer yaşanır."""
        if gathering.planned(opening_for(scene)) is None:
            return False
        with self.transaction(write=True) as db:
            row = self._row(db, scene)
            if row is None or json.loads(row["state"]) != json.loads(json.dumps(StoryState().context())):
                return False
            self._keep(db, scene, StoryState(hall=0))
            return True

    @staticmethod
    def _keep(db, scene, state):
        db.execute("UPDATE adventure_runs SET state=? WHERE scope=?", (json.dumps(state.context()), json.dumps(scene)))

    def unname(self, db, scene, player) -> None:
        """Verisi silinen oyuncunun karakter adı buluşmanın satırlarından çıkar."""
        name, row = self.called(db, scene, player), self._row(db, scene)
        if not name or row is None:
            return
        state = self.read(row)
        self._keep(
            db, scene, replace(state, deeds=tuple(deed.replace(name, gathering.SOMEONE) for deed in state.deeds))
        )
        db.execute(
            "UPDATE table_messages SET text=replace(text, ?, ?) "
            "WHERE scope=? AND author='dm' AND request_key LIKE 'internal-adventure:hall:%'",
            (name, gathering.SOMEONE, json.dumps(scene)),
        )

    def turned(self, scene) -> int:
        """Buluşmayı bitiren DM satırının kimliği; buluşma olmadıysa 0."""
        with self.transaction() as db:
            row = db.execute(
                "SELECT id FROM table_messages WHERE scope=? AND author='dm' AND request_key='internal-adventure:turn'",
                (json.dumps(scene),),
            ).fetchone()
        return row["id"] if row else 0

    def gathered_in(self, scene) -> int:
        """Buluşma yerini anlatan DM satırının kimliği; buluşma olmadıysa 0."""
        with self.transaction() as db:
            row = self._row(db, scene)
            story = row and self.read(row)
            if not story or not (story.waiting or story.gathered):
                return 0
            return db.execute(
                "SELECT id FROM table_messages WHERE scope=? AND author='dm' "
                "AND request_key='internal-adventure:opening'",
                (json.dumps(scene),),
            ).fetchone()["id"]

    def _wait(self, db, scene, player, state) -> None:
        """Bekleyişin sıradaki adımı: yerin kendi olayı büyür, an geçer, sonra açılışın olayı başlar."""
        opening, book = opening_for(scene), gathering.gathering_for(scene)
        able = all(self._able(db, scene, opening[role]) for role in ("guard", "companion"))
        name = self.called(db, scene, player) or gathering.SOMEONE
        if able and gathering.moment_open(state, book):  # soruldu, kimse karışmadı
            key = self._settle(db, scene, state, "pass", name)
        elif able and state.hall < len(book["beats"]):
            key = f"hall:{state.hall + 1}"
            self._keep(db, scene, replace(state, hall=state.hall + 1, idle=0))
            self._say(db, scene, key, book["beats"][state.hall].replace("{name}", name))
        else:
            key = "turn"
            self._keep(db, scene, replace(state, hall=-1, gathered=True, idle=0))
            self._say(db, scene, key, gathering.turn_text(opening, able=able))
        self.world.advance(scene, "adventure:" + json.dumps(scene) + ":" + key, 5, database=db)

    def _settle(self, db, scene, state, result, name) -> str:
        """Anın yazılı sonu masaya düşer ve hafızada kalır."""
        book = gathering.gathering_for(scene)
        deed = book["deeds"][result].format(place=book["name"], name=name)
        self._keep(db, scene, replace(state, deeds=(*state.deeds, deed), idle=0))
        self._say(db, scene, "hall:end", book["moment"][result].replace("{name}", name))
        return "hall:end"

    def moment(self, scene, player, success, die) -> str:
        """Ana karışan oyuncunun zarı. Yazılı sonuç masaya düşer; DM ayrıca anlatmaz."""
        result, book = gathering.moment_result(success, die), gathering.gathering_for(scene)
        with self.transaction(write=True) as db:
            state, name = self.read(self._row(db, scene)), (self.called(db, scene, player) or gathering.SOMEONE)
            if gathering.moment_open(state, book):
                self._settle(db, scene, state, result, name)
        return book["moment"][result].replace("{name}", name)

    def hold_breath(self, scene, message_id) -> None:
        """Zar atılana kadar masada duran satır."""
        with self.transaction(write=True) as db:
            self._say(db, scene, f"hall:held:{message_id}", gathering.gathering_for(scene)["moment"]["held"])

    def _say(self, db, scene, key, text, *, near=None, seats=None, own=False):
        """``near``: yalnız bu oyuncunun yanındakiler duyar. ``seats``: yalnız bu koltuklar duyar."""
        said = db.execute(
            "INSERT OR IGNORE INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
            (json.dumps(scene), f"internal-adventure:{key}", text),
        )
        if near and seats is None:
            seats = self.vision.near(db, scene, near)
        if seats is not None and said.rowcount == 1:
            self.vision.overhear(db, scene, said.lastrowid, seats, own=own)

    @staticmethod
    def waiting(row) -> dict[str, dict]:
        """Koltuk -> zarı bekleyen riskli hamlesi. Herkesin kendi zarı vardır, kimse ötekininkini beklemez."""
        packed = json.loads(row["pending"]) if row and row["pending"] else {}
        return packed["many"] if "many" in packed else {packed["player"]: packed} if packed else {}

    @staticmethod
    def _await(db, scene, waiting):
        """Tek hamle eski biçimiyle yazılır: önceki sürüm de okuyabilsin."""
        packed = next(iter(waiting.values())) if len(waiting) == 1 else {"many": waiting}
        db.execute(
            "UPDATE adventure_runs SET pending=? WHERE scope=?",
            (json.dumps(packed) if waiting else None, json.dumps(scene)),
        )

    @staticmethod
    def _seated(db, scene, audience):
        """Seats whose word counts. An empty chair cannot agree to leave, so a table of one
        would otherwise never be able to withdraw."""
        members = set()
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='local_room_members'").fetchone():
            members = {
                row["seat"]
                for row in db.execute(
                    "SELECT seat FROM local_room_members WHERE 'masa-' || room_id = ?", (scene.campaign_id,)
                )
            }
        # The dead cannot speak and a player who dropped cannot answer: neither holds the others back.
        silent = RulesRoom.unready(db, scene)
        room = scene.campaign_id.removeprefix("masa-")
        silent |= {seat for seat in members if (seats.away_seconds(room, seat) or 0) >= seats.GONE_AFTER}
        seated = set(audience) & members or set(audience)
        return seated - silent or seated

    def snapshot(self, scene, player=None):
        """(macera, bekleyen riskli hamle). ``player`` verilirse yalnız onun hamlesi."""
        with self.transaction() as db:
            row = self._row(db, scene)
            if row is None:
                return None, None
            waiting = self.waiting(row)
            pending = waiting.get(player) if player else next(iter(waiting.values()), None)
            return StoryState(**json.loads(row["state"])), pending

    def propose(self, db, scene, player, action_id, move):
        row = self._row(db, scene)
        if row is None or move is None:
            return
        state = StoryState(**json.loads(row["state"]))
        step, risk, needs_confirmation = move
        key = f"turn:{action_id}"
        if state.ending or state.waiting:
            return
        if step == "extract" and not state.open_route:
            self._say(db, scene, key, opening_for(scene)["blocked"], near=player)
            return
        if step in {"signal", "open_route", "secure"} and getattr(state, step):
            return
        if step == "withdraw":
            audience = json.loads(
                db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
            )
            leaving = set(state.leaving) | {player}
            if not self._seated(db, scene, audience) <= leaving:
                state = replace(state, leaving=tuple(sorted(leaving)))
                db.execute(
                    "UPDATE adventure_runs SET state=? WHERE scope=?", (json.dumps(state.context()), json.dumps(scene))
                )
                self._say(db, scene, key, "Sen kararını verdin. Ötekiler kendi kararını kendi verir.", seats=(player,))
                return
            self._apply(db, scene, state, key, step, True, player=player)
            return
        waiting = self.waiting(row)
        if any(other["step"] == step for seat, other in waiting.items() if seat != player):
            self._say(db, scene, key, "Yol arkadaşının eli zaten orada. İki kişi aynı işe sığmıyor.", seats=(player,))
            return
        if player in state.leaving:
            state = replace(state, leaving=tuple(member for member in state.leaving if member != player))
            db.execute(
                "UPDATE adventure_runs SET state=? WHERE scope=?", (json.dumps(state.context()), json.dumps(scene))
            )
        if step == "extract" and not (state.signal and state.secure):
            risk = "risky"
        if (risk == "risky" and step != "wait") or needs_confirmation:
            waiting[player] = {
                "player": player,
                "step": step,
                "action_id": action_id,
                "risk": risk,
                "confirm": needs_confirmation,
            }
            self._await(db, scene, waiting)
        else:
            self._apply(db, scene, state, key, step, True, player=player)

    def drift(self, scene, player, action_id, *, hold=False) -> bool:
        """Oyuncular konuşurken ya da gezerken sahne beklemez: birkaç sözde bir kendi kendine bir adım ilerler.

        ``hold``: bekleyen zar ya da araya giren olay var; söz sayılır, gelişme sonraki söze kalır."""
        with self.transaction(write=True) as db:
            row = self._row(db, scene)
            if row is None or self.vision._ground(db, scene)[0] is not None:
                return False  # ekranlı yerde zamanı yürüyüş ilerletir
            state = StoryState(**json.loads(row["state"]))
            if state.ending or state.waiting:
                return False
            # Kararı beklenen oyuncu konuyu değiştirdiyse sonraki "evet" eski soruya ait sayılmaz.
            state = replace(state.without_vow(player), idle=state.idle + 1)
            audience = json.loads(
                db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
            )
            due = state.idle >= beat_every(len(self._seated(db, scene, audience)), state.beat)
            if hold or self.waiting(row) or not due:
                db.execute(
                    "UPDATE adventure_runs SET state=? WHERE scope=?", (json.dumps(state.context()), json.dumps(scene))
                )
                return False
            self._apply(
                db, scene, state, f"drift:{action_id}", "wait", True, quiet=True, beats=plot_for(scene)["beats"]
            )
            return True

    def decide(self, scene, player, message_id, text, entities=()) -> bool:
        """Sahnenin asıl kararında önce bedel görünür, ikinci sözde geri dönüşü yoktur.

        Karara karşı çıkan muhafızdan bir kez süre alabilir. Cevap masaya yazıldıysa True."""
        with self.transaction(write=True) as db:
            key = f"choice:{message_id}"
            if db.execute(
                "SELECT 1 FROM table_messages WHERE scope=? AND author='dm' AND request_key=?",
                (json.dumps(scene), f"internal-adventure:{key}"),
            ).fetchone():
                return True  # Aynı istek ikinci söz sayılmaz, kapanıştan sonra da ilk cevap geçerlidir.
            row = self._row(db, scene)
            if row is None or self.vision._ground(db, scene)[0] is not None:
                return False
            state = self.read(row)
            if (state.waiting or state.gathered) and gathering.advances(text):
                if state.hall_message >= message_id:
                    return True
                if state.waiting:
                    if self.waiting(row) or self.vision.store.rules._checks(db, scene):
                        return False
                    self._wait(db, scene, player, replace(state, hall_message=message_id))
                    return True
            if state.ending or state.waiting or not (rule := plot_for(scene).get("choice")):
                return False
            sworn = player in state.pending_vows
            what = chooses(text, scene, entities, sworn=sworn)
            opening = opening_for(scene)
            if what == "again":
                said = "Emin misin?"
            elif what == "do" and not sworn:
                state = replace(state, vow=player, other_vows=state.pending_vows, idle=0)
                said = rule["asks"] if self._able(db, scene, opening["companion"]) else rule["truth"] + " Emin misin?"
            elif what == "do":
                self._apply(db, scene, state, key, "withdraw", True, player=player, told=rule["did"])
                return True
            elif what == "hold" and (sworn or not state.held) and self._able(db, scene, opening["guard"]):
                spare = max(0, state.pressure - 1) if not state.held else state.pressure
                state = replace(state.without_vow(player), held=True, idle=0, pressure=spare)
                said = rule["holds"]
            else:
                return False
            self._keep(db, scene, state)
            self._say(db, scene, key, said)
            return True

    def cancel_pending(self, db, scene, player):
        waiting = self.waiting(self._row(db, scene))
        if waiting.pop(player, None):
            self._await(db, scene, waiting)

    def resolve(self, scene, player, request_key, action_id):
        scope = json.dumps(scene)
        with self.transaction(write=True) as db:
            prior = db.execute(
                "SELECT result FROM adventure_rolls WHERE scope=? AND player=? AND request_key=?",
                (scope, player, request_key),
            ).fetchone()
            if prior:
                result = json.loads(prior["result"])
                if result["action_id"] != action_id:
                    raise ValueError("Request belongs to another check")
                return self._answer(result)
            row = self._row(db, scene)
            pending = self.waiting(row).get(player)
            if pending is None:
                raise ValueError("No check is pending")
            if pending["action_id"] != action_id:
                raise ValueError("Check belongs to another action")
            state = StoryState(**json.loads(row["state"]))
            risky = pending.get("risk", "risky") == "risky"
            die = self.roll() if risky else None
            if risky and (type(die) is not int or not 1 <= die <= 20):
                raise ValueError("Invalid d20")
            ability = (check_ability(scene, pending["step"]) or CHECK_ABILITIES[pending["step"]]) if risky else None
            modifier = self.modifier(db, scene, player, ability) if risky else None
            dc = (15 if state.pressure >= 4 else 12) - 2 * min(state.tries, 3) if risky else None
            success = not risky or check_success(die, modifier, dc)
            result = {"success": success, "action_id": action_id, "roll": die}
            if risky:
                result.update(ability=ability, modifier=modifier, dc=dc)
            db.execute("INSERT INTO adventure_rolls VALUES (?,?,?,?)", (scope, player, request_key, json.dumps(result)))
            self._apply(db, scene, state, f"check:{action_id}", pending["step"], success, player=player)
            return self._answer(result)

    @staticmethod
    def _answer(result):
        """The roller's own die travels with the verdict so the table can show it."""
        answer = {"success": result["success"], "action_id": result["action_id"]}
        if result.get("modifier") is not None:
            modifier = result["modifier"]
            answer["roll"] = {
                "die": result["roll"],
                "modifier": modifier,
                "total": result["roll"] + modifier,
                "dc": result["dc"],
            }
        return answer

    def combat(self, db, scene, event_id):
        row = self._row(db, scene)
        if row is None:
            return
        state = StoryState(**json.loads(row["state"]))
        if not state.ending and not state.waiting:
            self._apply(db, scene, state, f"combat:{event_id}", "wait", True, quiet=True)

    def _able(self, db, scene, npc) -> bool:
        """Kişi yaşıyor ve ayakta mı?"""
        dead = db.execute(
            "SELECT 1 FROM campaign_deaths WHERE world_id=? AND campaign_id=? AND target_id=?",
            (scene.world_id, scene.campaign_id, npc),
        ).fetchone()
        return not dead and npc not in self.downed(db, scene)

    def _apply(self, db, scene, state, key, step, success, *, quiet=False, player=None, beats=(), told=""):
        """``player``: hamleyi yapan. Sonucu yanındakiler, zamanın sesini herkes duyar. ``beats``: hamlesiz geçen
        zamanda sırayla anlatılacak gelişmeler; bitince sahne kendi sonuna varır. ``told``: asıl kararın sonucu."""
        opening = opening_for(scene)
        previous_pressure = state.pressure
        again = state.tries > 0
        state = replace(state, idle=0)
        if step != "wait":
            state = replace(state, tries=0 if success else state.tries + 1)
        if success and step in {"signal", "open_route", "secure"}:
            state = replace(state, **{step: True})
        if success and step in {"extract", "withdraw"}:
            state = replace(state, ending="rescued" if step == "extract" else "withdrawn")
        else:
            state = replace(state, pressure=state.pressure + 1)
            if state.pressure >= (8 if state.signal else 7) or beats and state.beat >= len(beats):
                state = replace(state, ending="flooded")
        fresh = beats[state.beat] if len(beats) > state.beat and not state.ending else ""
        if fresh:
            state = replace(state, beat=state.beat + 1)
        guard_present = self._able(db, scene, opening["guard"])
        if state.ending:
            state = replace(state, vow=player if told else "", other_vows=())
            endings = opening["terminal" if guard_present else "terminal_unguarded"]
            state = replace(state, ending_text=with_hook(scene, state.ending, told or endings[state.ending]))
        waiting = {} if state.ending else self.waiting(self._row(db, scene))
        waiting.pop(player, None)
        near = self.vision.near(db, scene, player) if player else self.vision._seats(db, scene)
        rest = {seat: self.vision.ripple(db, scene, seat, step, success) for seat in self.vision._seats(db, scene)}
        db.execute("UPDATE adventure_runs SET state=? WHERE scope=?", (json.dumps(state.context()), json.dumps(scene)))
        self._await(db, scene, waiting)
        cue = ""
        text = "" if quiet else opening["results" if success else "failures"][step]
        if text and again and not success:
            text = AGAIN[state.tries % len(AGAIN)]
        if state.ending:
            cue = state.ending_text
            text = (
                state.ending_text
                if step in {"extract", "withdraw"} and success
                else " ".join(part for part in (text, state.ending_text) if part)
            )
        elif not state.ending and state.pressure in {2, 4, 6} and state.pressure != previous_pressure:
            cue = opening["pressure"][state.pressure // 2 - 1]
            text = " ".join(part for part in (text, cue) if part)
        if fresh and not state.ending and all(self._able(db, scene, opening[role]) for role in ("guard", "companion")):
            text, cue = (" ".join(part for part in (line, fresh) if part) for line in (text, cue))
        if state.ending == "rescued" and player and self.goods.find_map(db, scene, player):
            text += " " + wares()["road_map"]["given"][opening_id(scene)]
        if text:
            self._say(db, scene, key, text, seats=near)
        for seat, noise in rest.items():
            told = " ".join(part for part in ("" if quiet else noise, cue) if part)
            if seat not in near and told:
                self._say(db, scene, f"{key}:{seat}", told, seats=(seat,))
        if state.ending:
            self.deeds.reckon(db, scene, state.ending, key)
        self.world.advance(scene, "adventure:" + json.dumps(scene) + ":" + key, 5, database=db)
        if state.ending:
            self.world.closed_adventure(db, scene, state.ending, alerted=state.signal)
            audience = json.loads(
                db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
            )
            self.memory.remember(
                scene,
                "internal-adventure:ending",
                level=3,
                kind="fact",
                content=opening["news"]["memory"] + " " + state.ending_text,
                subjects=(EntityRef("location", opening["news"]["location"]),),
                audience=tuple(audience),
                known_by=(opening["guard"], opening["companion"], opening["worker"]),
                database=db,
            )
