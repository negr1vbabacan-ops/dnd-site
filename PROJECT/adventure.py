"""Authoritative in-room state for the Karanlık Geçit one-shot."""

import json
from dataclasses import asdict, dataclass, replace

from memory_store import EntityRef
from rules_room import check_success

OPENING = (
    "Geçidin demir kapağına yağmur vuruyor. İçeriden bir yolcunun sesi geliyor: "
    "“Yukarı çıkabildim ama su yükseliyor!” Muhafız Selma kapağı tutuyor. "
    "“Bu açık kalırsa dere, aşağıdaki evlere dolacak.” Darius sesi dinlemek için bir adım öne çıkıyor. "
    "Yüksek yoldaki işçi sizi henüz fark etmedi. Onun ilerisinde bir satıcı, saçak altına çektiği arabasının tuvalini çekiştiriyor. Kapının yanında bir çan ve bir fener var."
)
MOVES = ("signal", "open_route", "secure", "extract", "withdraw", "wait")
CHECK_ABILITIES = {"signal": "wis", "open_route": "str", "secure": "dex", "extract": "str"}
CONFIRM_ACTION = {
    "signal": "Yardım çağrısı yapmak istediğini mi söylüyorsun?",
    "open_route": "Yolcuya ulaşacak bir geçiş açmak mı istiyorsun?",
    "secure": "Yolcuya güvenli bir tutunma noktası hazırlamak mı istiyorsun?",
    "extract": "Yolcuyu şimdi geçitten çıkarmak mı istiyorsun?",
}
RESULTS = {
    "signal": "Yüksek yoldaki işçi işareti anlıyor. Yardım etmek için yaklaşırken aşağıdaki evlere haber salıyor.",
    "open_route": "Yüksek bakım çıkıntısına ulaşan bir güzergâh açılıyor. Yolcunun sesi artık daha net.",
    "secure": "Geçidin sağlam kısmında tutunacak güvenli bir dayanak hazırlanıyor.",
    "extract": "Yolcu sağlam yere ulaşıyor. Ancak o zaman Selma kapağı kapatıyor. Aşağıdaki evlere su ulaşmıyor.",
    "withdraw": "Grup yüksek yola çekiliyor. Selma, aşağıdaki evleri korumak için kapağı kapatıyor. Yolcu içerideki çıkıntıda kalıyor.",
    "wait": "Yağmur dinmiyor. Geçidin ağzında su birikmeye devam ediyor.",
}
FAILURES = {
    "signal": "Yardım çağrısı yağmurun içinde kayboluyor. Yüksek yoldan karşılık gelmiyor.",
    "open_route": "Yerinden oynayan taşlar bu denemede güvenli bir yol bırakmıyor.",
    "secure": "Islak taş dayanağın tutmasına izin vermiyor. Güvenliğe kavuşmak için başka bir yol gerek.",
    "extract": "Yolcu ilk denemede geçemiyor ve yüksek çıkıntıya geri tutunuyor.",
}
PRESSURE = (
    "Su alt basamakları örttü.",
    "Suyun uğultusu içerideki sesi bastırmaya başladı.",
    "Selma kapağı tek başına tutmakta zorlanıyor.",
)
TERMINAL = {
    "rescued": "Yolcu güvende. Selma kapağı kapattı.",
    "withdrawn": "Grup çekildi. Evler korundu, yolcu içeride kaldı.",
    "flooded": "Su geçidi doldurdu. Selma kapağı son anda kapattı. Yolcu yüksek çıkıntıda mahsur kaldı.",
}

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

    def context(self):
        return asdict(self)

    def public(self):
        if self.ending:
            message = self.ending_text or TERMINAL[self.ending]
        elif self.pressure >= 4:
            message = PRESSURE[-1]
        elif self.pressure >= 2:
            message = PRESSURE[0]
        else:
            message = "Yolcu içeride. Su yükseliyor."
        return {"closed": bool(self.ending), "message": message}


class Adventure:
    def __init__(self, transaction, memory, roll, world, modifier):
        self.transaction = transaction
        self.memory = memory
        self.roll = roll
        self.world = world
        self.modifier = modifier

    @staticmethod
    def _row(db, scene):
        return db.execute("SELECT * FROM adventure_runs WHERE scope=?", (json.dumps(scene),)).fetchone()

    def start(self, scene):
        with self.transaction(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO adventure_runs(scope,state) VALUES (?,?)",
                (json.dumps(scene), json.dumps(StoryState().context())),
            )
            self._say(db, scene, "opening", OPENING)
            state = StoryState(**json.loads(self._row(db, scene)["state"]))
            if state.ending:
                self.world.closed_adventure(db, scene, state.ending, alerted=state.signal)

    @staticmethod
    def _say(db, scene, key, text):
        db.execute(
            "INSERT OR IGNORE INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
            (json.dumps(scene), f"internal-adventure:{key}", text),
        )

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
            self._say(db, scene, key, "Su yolcuyla aranızdaki yolu kapatıyor. Henüz güvenli bir geçiş yok.")
            return
        if step in {"signal", "open_route", "secure"} and getattr(state, step):
            return
        if step == "withdraw":
            audience = json.loads(
                db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
            )
            leaving = set(state.leaving) | {player}
            if not set(audience) <= leaving:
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
            ability = CHECK_ABILITIES[pending["step"]] if risky else None
            modifier = self.modifier(db, scene, player, ability) if risky else None
            dc = (15 if state.pressure >= 4 else 12) if risky else None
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
        previous_pressure = state.pressure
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
            SELECT 1 FROM campaign_deaths WHERE world_id=? AND campaign_id=? AND target_id='guard_selma'
        """,
            (scene.world_id, scene.campaign_id),
        ).fetchone()
        if state.ending:
            ending = TERMINAL[state.ending]
            if not guard_present:
                ending = ending.replace("Selma kapağı kapattı.", "Kapak suyun ağırlığıyla kapandı.").replace(
                    "Selma kapağı son anda kapattı.", "Kapak suyun ağırlığıyla kapandı."
                )
            state = replace(state, ending_text=ending)
        db.execute(
            "UPDATE adventure_runs SET state=?, pending=NULL WHERE scope=?",
            (json.dumps(state.context()), json.dumps(scene)),
        )
        text = "" if quiet else (RESULTS[step] if success else FAILURES[step])
        if state.ending:
            text = (
                state.ending_text
                if step in {"extract", "withdraw"} and success
                else " ".join(part for part in (text, state.ending_text) if part)
            )
        elif not state.ending and state.pressure in {2, 4, 6} and state.pressure != previous_pressure:
            cue = PRESSURE[state.pressure // 2 - 1]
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
                content="Karanlık Geçit macerasının sonucu. " + state.ending_text,
                subjects=(EntityRef("location", "karanlik_gecit"),),
                audience=tuple(audience),
                known_by=("guard_selma", "companion_darius", "worker_mill"),
                database=db,
            )
