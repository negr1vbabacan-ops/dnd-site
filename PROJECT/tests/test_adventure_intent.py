import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import rules_room
from dm_turn import Decision
from fastapi.testclient import TestClient
from ollama_dm import make_dm
from player_intent import resolve, scene_entities

from game_store import GameStore
from room_app import create_app, scene_for


class AdventureIntentTests(unittest.TestCase):
    def test_similar_word_endings_do_not_turn_declared_actions_into_conditions(self):
        entities = scene_entities("alley", False)
        for action in (
            "Yüksek yola çıkıyorum.",
            "Gevşek halatı taşın etrafına bağlıyorum.",
            "Dirsek hizasında şu feneri tutuyom.",
            "Tümsekten geçiyoz.",
        ):
            with self.subTest(action=action):
                self.assertEqual(resolve(action, entities).kind, "action")
        self.assertEqual(resolve("Şu ipi çeksek.", entities).kind, "hypothetical")
        self.assertEqual(resolve("Hayduda vurmuyorum.", entities).kind, "correction")
        self.assertFalse(resolve("Uyarı çanına vuruyom.", entities).attack)
        self.assertTrue(resolve("Hayduda vuruyom.", entities).attack)
        self.assertFalse(resolve("Hayduda saldırıyorum mu", entities).attack)
        self.assertEqual(resolve("Nasıl çalıştığına bakıp feneri kaldırıyorum.", entities).kind, "action")

    def test_contextual_ellipsis_requires_owners_confirmation_without_a_second_call(self):
        requests = []

        def chat(payload):
            context = json.loads(payload["messages"][1]["content"])
            requests.append(context)
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": (
                                "Sağlam taş, halat için uygun bir dayanak olabilir."
                                if len(requests) == 1
                                else "Fenerin ışığı yosunlu çıkıntıya vuruyor; dayanak orada duruyor."
                            ),
                            "intent": "open",
                            "target_id": None,
                            "allow_attack": False,
                            "adventure_move": "secure",
                            "adventure_risk": "safe",
                        }
                    )
                }
            }

        with TemporaryDirectory() as tmp:
            store = GameStore(Path(tmp) / "test.sqlite", roll_d20=lambda: self.fail("Safe action rolled"))
            app = create_app(store, {"onur": "first", "guest": "other"}, decide=make_dm("mock", chat), adventure=True)
            with (
                TestClient(app, base_url="http://localhost") as lead,
                TestClient(app, base_url="http://localhost") as guest,
            ):
                lead.post("/api/join", json={"code": "first"}).raise_for_status()
                guest.post("/api/join", json={"code": "other"}).raise_for_status()
                base = "/api/scenes/alley"
                for key, text in (("question", "Halatı şuraya bağlasak?"), ("fragment", "Şu sağlam taşa, halatı.")):
                    lead.post(base + "/table", json={"request_key": key, "text": text}).raise_for_status()
                    self.assertFalse(store.adventure.snapshot(scene_for("alley"))[0].secure)
                    if key == "question":
                        self.assertIsNone(store.adventure.snapshot(scene_for("alley"))[1])
                adventure = lead.get("/api/state").json()["scenes"][0]["adventure"]
                self.assertTrue(adventure["confirm"])
                body = {"request_key": "resolve", "action_id": adventure["check_action"]}
                self.assertEqual(guest.post(base + "/adventure-check", json=body).status_code, 409)
                for _ in range(2):
                    lead.post(base + "/adventure-check", json=body).raise_for_status()
                resolved, _ = store.adventure.snapshot(scene_for("alley"))
                self.assertTrue(resolved.secure)
                self.assertEqual(resolved.pressure, 1)
                self.assertEqual(len(requests), 2)

    @patch.dict(rules_room.FOE_HP, {2: 9})  # tek darbede düşsün; burada denenen maceranın bütünü
    def test_created_party_explores_fights_and_saves_rescue_in_one_adventure(self):
        moves = {
            "Çan nerede?": Decision("Çan, fenerin hemen yanında."),
            "Çanı çalıyorum.": Decision("Ses yüksek yola ulaşıyor.", adventure_move=("signal", "safe", False)),
            "Bakım geçidini açıyorum.": Decision(
                "Su, geçidi zorlaştırıyor.", adventure_move=("open_route", "risky", False)
            ),
            "Halatı sağlam taşa bağlıyorum.": Decision(
                "Taş, halatı tutuyor.", adventure_move=("secure", "safe", False)
            ),
            "Yolcuyu çıkarıyorum.": Decision("Yolcu halata tutunuyor.", adventure_move=("extract", "safe", False)),
        }
        rolls = iter((9, 18, 12, 2, 11, 12, 11))
        used_dice = []

        def die(sides):
            used_dice.append(sides)
            return 5 if sides == 10 else 2

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "full-adventure.sqlite"
            store = GameStore(path, roll_d20=lambda: next(rolls), roll_die=die)
            scene = scene_for("alley")
            app = create_app(
                store,
                {"onur": "lead", "guest": "side", "dm": "guide"},
                decide=lambda turn: moves[turn.action],
                adventure=True,
            )
            base = "/api/scenes/alley"
            with (
                TestClient(app, base_url="http://localhost") as lead,
                TestClient(app, base_url="http://localhost") as guest,
                TestClient(app, base_url="http://localhost") as dm,
            ):
                for client, code in ((lead, "lead"), (guest, "side"), (dm, "guide")):
                    client.post("/api/join", json={"code": code}).raise_for_status()
                fighter = dict(
                    name="Ada",
                    species="elf",
                    archetype="fighter",
                    background="soldier",
                    lineage="high",
                    species_skill="perception",
                    class_skill_1="acrobatics",
                    class_skill_2="survival",
                    equipment="heavy",
                    boost="str",
                    minor="con",
                    str="15",
                    dex="14",
                    con="13",
                    int="10",
                    wis="12",
                    cha="8",
                )
                wizard = dict(
                    name="Mira",
                    species="human",
                    archetype="wizard",
                    background="sage",
                    species_skill="insight",
                    species_feat="magic_initiate_druid",
                    class_skill_1="investigation",
                    class_skill_2="religion",
                    mi_wizard_cantrip_1="light",
                    mi_wizard_cantrip_2="mage_hand",
                    mi_wizard_spell="shield",
                    mi_wizard_ability="int",
                    mi_druid_cantrip_1="druidcraft",
                    mi_druid_cantrip_2="guidance",
                    mi_druid_spell="goodberry",
                    mi_druid_ability="wis",
                    equipment="staff",
                    boost="int",
                    minor="con",
                    str="8",
                    dex="14",
                    con="13",
                    int="15",
                    wis="10",
                    cha="12",
                )
                for client, form in ((lead, fighter), (guest, wizard)):
                    self.assertEqual(
                        client.post(
                            "/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False
                        ).headers["location"],
                        "/?character=saved",
                    )

                def room(client):
                    return next(view for view in client.get("/api/state").json()["scenes"] if view["id"] == "alley")

                def say(client, key, text):
                    client.post(base + "/table", json={"request_key": key, "text": text}).raise_for_status()

                self.assertIn("yağmur", room(lead)["messages"][0]["text"])
                say(lead, "look", "Çan nerede?")
                self.assertEqual(room(lead)["messages"][-1]["text"], "Çan, fenerin hemen yanında.")
                self.assertEqual(store.adventure.snapshot(scene)[0].pressure, 0)
                say(guest, "signal", "Çanı çalıyorum.")
                say(lead, "route", "Bakım geçidini açıyorum.")
                check = {"request_key": "route-d20", "action_id": room(lead)["adventure"]["check_action"]}
                self.assertEqual(guest.post(base + "/adventure-check", json=check).status_code, 409)
                result = lead.post(base + "/adventure-check", json=check).json()
                self.assertTrue(result["success"])  # natural 9 + Ada's Strength 3 against DC 12
                # The roller's own die rides along so the cinematic die can land on it.
                self.assertEqual(result["roll"], {"die": 9, "modifier": 3, "total": 12, "dc": 12})
                self.assertEqual(lead.post(base + "/adventure-check", json=check).json(), result)
                dm.post(base + "/rules/start", json={"request_key": "fight", "distance": 5}).raise_for_status()
                self.assertEqual(room(lead)["rules"]["turn"], "onur")
                lead.post(base + "/rules/action", json={"request_key": "strike", "action": "attack"}).raise_for_status()
                lead.post(base + "/rules/action", json={"request_key": "end-turn", "action": "end"}).raise_for_status()
                guest.post(
                    base + "/rules/action", json={"request_key": "fire", "action": "fire_bolt"}
                ).raise_for_status()
                self.assertFalse(room(guest)["rules"]["combat"])
                # Greatsword 2d6 twice (Soldier's Savage Attacker), then Fire Bolt 1d10.
                self.assertEqual(used_dice, [6, 6, 6, 6, 10])
                say(guest, "rope", "Halatı sağlam taşa bağlıyorum.")
                say(lead, "rescue", "Yolcuyu çıkarıyorum.")
                self.assertTrue(room(guest)["adventure"]["closed"])

            fresh = GameStore(path)
            saved, pending = fresh.adventure.snapshot(scene)
            self.assertEqual(saved.ending, "rescued")
            self.assertTrue(saved.signal and saved.open_route and saved.secure)
            self.assertIsNone(pending)
            self.assertEqual(fresh.world.minute(scene), 30)
            self.assertEqual([event["damage"] for event in fresh.view(scene, "guest")["events"]], [7, 5])
            self.assertEqual(
                [member["name"] for member in fresh.rules.projection(scene, "guest")["party"]], ["Ada", "Mira"]
            )
            memories = fresh.memory.retrieve(scene, "Karanlık Geçit sonucu", viewers=("guest",))
            self.assertEqual(sum("Yolcu güvende" in item.content for item in memories), 1)
            with closing(sqlite3.connect(path)) as db:
                rolls_saved = db.execute("SELECT result FROM adventure_rolls").fetchall()
            self.assertEqual(len(rolls_saved), 1)
            roll = json.loads(rolls_saved[0][0])
            self.assertEqual((roll["roll"], roll["ability"], roll["modifier"], roll["dc"]), (9, "str", 3, 12))
            reopened = create_app(fresh, {"onur": "lead", "guest": "side"}, adventure=True)
            with TestClient(reopened, base_url="http://localhost") as seat:
                seat.post("/api/join", json={"code": "side"}).raise_for_status()
                view = room(seat)
                self.assertTrue(view["adventure"]["closed"])
                self.assertIn("Yolcu güvende. Selma kapağı kapattı.", view["adventure"]["message"])
                self.assertEqual(view["rules"]["sheet"]["name"], "Mira")

    def test_failed_checks_advance_water_without_committing_success(self):
        with TemporaryDirectory() as tmp:
            store = GameStore(Path(tmp) / "test.sqlite", roll_d20=lambda: 2)
            scene = scene_for("alley")
            app = create_app(store, {"onur": "first", "guest": "other"}, adventure=True)
            self.assertIsNotNone(app)
            for index in range(7):
                note = store.post_table_message(scene, "onur", str(index), "İpi kaygan taşa bağlıyorum.")
                store.record_dm_decision(
                    scene, "onur", note["id"], "Su taşlara vuruyor.", None, ("secure", "risky", False)
                )
                result = store.adventure.resolve(scene, "onur", str(index), note["id"])
                self.assertFalse(result["success"])
                self.assertEqual(result["roll"]["die"], 2)
                self.assertEqual(store.adventure.resolve(scene, "onur", str(index), note["id"]), result)
            fresh = GameStore(Path(tmp) / "test.sqlite")
            state, pending = fresh.adventure.snapshot(scene)
            self.assertEqual(state.ending, "flooded")
            self.assertFalse(state.secure)
            self.assertIsNone(pending)
            self.assertEqual(len(fresh.memory.retrieve(scene, "Karanlık Geçit sonucu", viewers=("guest",))), 1)
