"""Authoritative in-room state for the one-shot a table opens with.

The rules are the same in every corner of the world; the words come from ``openings.py``.
"""

import json
from dataclasses import asdict, dataclass, replace

from chapter_book import with_hook
from memory_store import EntityRef
from openings import opening_for, opening_text
from rules_room import check_success
from vision import check_ability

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

    def context(self):
        return asdict(self)

    def public(self, opening):
        if self.ending:
            message = self.ending_text or opening["terminal"][self.ending]
        elif self.pressure >= 4:
            message = opening["pressure"][-1]
        elif self.pressure >= 2:
            message = opening["pressure"][0]
        else:
            message = opening["status"]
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

    @staticmethod
    def _row(db, scene):
        return db.execute("SELECT * FROM adventure_runs WHERE scope=?", (json.dumps(scene),)).fetchone()

    @staticmethod
    def read(row) -> StoryState:
        return StoryState(**json.loads(row["state"]))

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

    @staticmethod
    def _say(db, scene, key, text):
        db.execute(
            "INSERT OR IGNORE INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
            (json.dumps(scene), f"internal-adventure:{key}", text),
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
        return set(audience) & members or set(audience)

    def snapshot(self, scene):
        with self.transaction() as db:
            row = self._row(db, scene)
            if row is None:
                return None, None
            return StoryState(**json.loads(row["state"])), json.loads(row["pending"]) if row["pending"] else None

    def propose(self, db, scene, player, action_id, move):
        row = self._row(db, scene)
        if row is None or move is None:
            return
        state = StoryState(**json.loads(row["state"]))
        step, risk, needs_confirmation = move
        key = f"turn:{action_id}"
        if state.ending:
            return
        if step == "extract" and not state.open_route:
            self._say(db, scene, key, opening_for(scene)["blocked"])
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
                self._say(db, scene, key, "Çekilmek istediğini söyledin. Diğer oyuncu kendi kararını verebilir.")
                return
            self._apply(db, scene, state, key, step, True)
            return
        if row["pending"]:
            self._say(db, scene, key, "Başka bir oyuncunun riskli hamlesi çözülmeyi bekliyor.")
            return
        if player in state.leaving:
            state = replace(state, leaving=tuple(member for member in state.leaving if member != player))
            db.execute(
                "UPDATE adventure_runs SET state=? WHERE scope=?", (json.dumps(state.context()), json.dumps(scene))
            )
        if step == "extract" and not (state.signal and state.secure):
            risk = "risky"
        if (risk == "risky" and step != "wait") or needs_confirmation:
            db.execute(
                "UPDATE adventure_runs SET pending=? WHERE scope=?",
                (
                    json.dumps(
                        {
                            "player": player,
                            "step": step,
                            "action_id": action_id,
                            "risk": risk,
                            "confirm": needs_confirmation,
                        }
                    ),
                    json.dumps(scene),
                ),
            )
        else:
            self._apply(db, scene, state, key, step, True)

    def cancel_pending(self, db, scene, player):
        row = self._row(db, scene)
        if row and row["pending"] and json.loads(row["pending"])["player"] == player:
            db.execute("UPDATE adventure_runs SET pending=NULL WHERE scope=?", (json.dumps(scene),))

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
            if row is None or not row["pending"]:
                raise ValueError("No check is pending")
            pending = json.loads(row["pending"])
            if pending["player"] != player or pending["action_id"] != action_id:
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
            self._apply(db, scene, state, f"check:{action_id}", pending["step"], success)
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
        if not state.ending:
            self._apply(db, scene, state, f"combat:{event_id}", "wait", True, quiet=True)

    def _apply(self, db, scene, state, key, step, success, *, quiet=False):
        opening = opening_for(scene)
        previous_pressure = state.pressure
        again = state.tries > 0
        if step != "wait":
            state = replace(state, tries=0 if success else state.tries + 1)
        if success and step in {"signal", "open_route", "secure"}:
            state = replace(state, **{step: True})
        if success and step in {"extract", "withdraw"}:
            state = replace(state, ending="rescued" if step == "extract" else "withdrawn")
        else:
            state = replace(state, pressure=state.pressure + 1)
            if state.pressure >= (8 if state.signal else 7):
                state = replace(state, ending="flooded")
        guard_present = not db.execute(
            """
            SELECT 1 FROM campaign_deaths WHERE world_id=? AND campaign_id=? AND target_id=?
        """,
            (scene.world_id, scene.campaign_id, opening["guard"]),
        ).fetchone() and opening["guard"] not in self.downed(db, scene)
        if state.ending:
            endings = opening["terminal" if guard_present else "terminal_unguarded"]
            state = replace(state, ending_text=with_hook(scene, state.ending, endings[state.ending]))
        db.execute(
            "UPDATE adventure_runs SET state=?, pending=NULL WHERE scope=?",
            (json.dumps(state.context()), json.dumps(scene)),
        )
        text = "" if quiet else opening["results" if success else "failures"][step]
        if text and again and not success:
            text = AGAIN[state.tries % len(AGAIN)]
        if state.ending:
            text = (
                state.ending_text
                if step in {"extract", "withdraw"} and success
                else " ".join(part for part in (text, state.ending_text) if part)
            )
        elif not state.ending and state.pressure in {2, 4, 6} and state.pressure != previous_pressure:
            cue = opening["pressure"][state.pressure // 2 - 1]
            text = " ".join(part for part in (text, cue) if part)
        if text:
            self._say(db, scene, key, text)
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
