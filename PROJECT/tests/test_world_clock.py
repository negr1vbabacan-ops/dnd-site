import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from memory_store import EntityRef
from ollama_dm import make_dm
from plot import plot_for

from game_store import GameStore
from room_app import create_app, scene_for


class WorldClockTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "world.sqlite"
        self.store = GameStore(self.db, roll_d20=lambda: 17)
        self.scene = scene_for("alley")
        self.codes = {"onur": "lead", "guest": "side", "dm": "guide"}
        self.app = create_app(self.store, self.codes, adventure=True)

    def leave(self):
        for player in ("onur", "guest"):
            entry = self.store.post_table_message(self.scene, player, "leave", "Yüksek yola çekiliyorum.")
            self.store.record_dm_decision(
                self.scene, player, entry["id"], "Adımlar geçitten uzaklaşıyor.", None, ("withdraw", "safe", False)
            )
        self.assertEqual(self.store.adventure.snapshot(self.scene)[0].ending, "withdrawn")

    def news(self, store, npc):
        rows = store.memory.retrieve(
            self.scene, "Karanlık Geçit işçi haber söylenti", viewers=("onur", "guest"), speakers=(npc,)
        )
        return [r for r in rows if any(ref.id.startswith("world:") for ref in r.subjects)]

    def test_causal_agenda_survives_reopening_and_large_time_jump(self):
        self.leave()
        world = self.store.world
        self.assertEqual(world.minute(self.scene), 5)
        self.assertEqual(world.advance(self.scene, "dispatch", 20), 25)
        self.assertEqual(self.news(self.store, "companion_darius"), [])
        reopened = GameStore(self.db)
        create_app(reopened, self.codes, adventure=True)
        self.assertEqual(reopened.world.advance(self.scene, "march", 35), 60)
        self.assertEqual(reopened.world.advance(self.scene, "march", 35), 60)
        with self.assertRaises(ValueError):
            reopened.world.advance(self.scene, "march", 36)
        self.assertEqual({r.kind for r in self.news(reopened, "companion_darius")}, {"fact", "rumor"})
        self.assertEqual(self.news(reopened, "guard_selma"), [])
        self.assertEqual(reopened.world.minute(self.scene._replace(campaign_id="independent")), 0)
        with closing(sqlite3.connect(self.db)) as db:
            events = db.execute("SELECT id,cause_id,due,phase,result FROM world_events ORDER BY id").fetchall()
        self.assertEqual([row[2] for row in events], [5, 25, 40, 60])
        self.assertEqual([row[1] for row in events], [None, *[row[0] for row in events[:-1]]])
        self.assertEqual(events[-1][-1], "search_started")
        self.assertEqual(reopened.adventure.snapshot(self.scene)[0].ending, "withdrawn")

    def test_dead_courier_cannot_deliver(self):
        for index in range(2):
            player = "onur"
            entry = self.store.post_table_message(self.scene, player, f"attack-{index}", "İşçiye saldırıyorum.")
            self.store.record_dm_decision(self.scene, player, entry["id"], "İşçi geri çekiliyor.", "worker_mill")
            self.store.attack(self.scene, player, f"resolution-{index}", require_approval=True)
        self.leave()
        self.store.world.advance(self.scene, "long", 80)
        self.assertEqual(self.news(self.store, "companion_darius"), [])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(
                db.execute("SELECT result FROM world_events WHERE phase='dispatch'").fetchone()[0], "no_courier"
            )

    def test_menu_table_uses_configured_dm_and_saved_character_context_after_restart(self):
        sent = []

        def chat(payload):
            context = json.loads(payload["messages"][1]["content"])
            sent.append(context)
            action = context["player_action"]
            result = {
                "narration": "Çanın sesi yüksek yola ulaşıyor.",
                "intent": "action",
                "target_id": None,
                "allow_attack": False,
                "adventure_move": "signal",
                "adventure_risk": "safe",
            }
            if "Selma" in action:
                result.update(
                    narration="Selma, uyarının yüksek yola ulaştığını söylüyor.",
                    intent="npc_speech",
                    target_id="guard_selma",
                    adventure_move="none",
                )
            return {"message": {"content": json.dumps(result)}}

        dm = make_dm("fixture", chat)
        app = create_app(self.store, self.codes, decide=dm)
        host_code = ""
        with TestClient(app, base_url="http://localhost") as host:
            host.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False)
            active = host.get("/api/state").json()
            host_code = active["local_room"]["host_code"]
            room_id = active["local_room"]["id"]
            form = dict(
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
            self.assertEqual(
                host.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False).headers[
                    "location"
                ],
                "/?character=saved",
            )
            host.post(
                "/api/scenes/alley/table", json={"request_key": "alert", "text": "Uyarı çanını çalıyorum."}
            ).raise_for_status()
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]["player_character"]["name"], "Ada")
            self.assertEqual(sent[0]["player_character"]["background"], "Soldier")
            self.assertEqual(sent[0]["player_character"]["ability_scores"]["str"], 17)

        store = GameStore(self.store._path)
        scene = self.scene._replace(campaign_id="masa-" + room_id, session_id="karanlik-gecit")
        store.memory.remember(
            scene,
            "bell-test",
            level=3,
            kind="fact",
            content="Bakır çanın uyarısı yüksek yola ulaştı.",
            subjects=(EntityRef("npc", "guard_selma"),),
            audience=("onur", "guest"),
            known_by=("guard_selma",),
        )
        reopened = create_app(store, self.codes, decide=dm)
        with TestClient(reopened, base_url="http://localhost") as host:
            host.post(
                "/?menu=join", headers={"origin": "http://localhost"}, data={"code": host_code}, follow_redirects=False
            )
            host.post(
                "/api/scenes/alley/table",
                json={"request_key": "recap", "text": "Selma, bakır çanın uyarısı yüksek yola ulaştı mı?"},
            ).raise_for_status()
            view = host.get("/api/state").json()["scenes"][0]
            self.assertIn("Selma", view["messages"][-1]["text"])
            self.assertEqual(view["adventure"]["world_minute"], 5)
        resumed = sent[-1]
        self.assertEqual(resumed["player_character"]["name"], "Ada")
        self.assertEqual(resumed["world_minute"], 5)
        self.assertTrue(resumed["adventure"]["signal"])
        self.assertTrue(any("Uyarı çanını çalıyorum." in line for _, line in resumed["recent_in_scene_dialogue"]))
        self.assertIn("guard_selma", resumed["npc_context"]["profiles"])
        self.assertTrue(any("Bakır çanın" in record["content"] for record in resumed["recalled_memory"]))

    def test_open_adventure_accepts_a_courier_mention_inside_the_correct_npc_replay(self):
        # Geçersiz yanıt bir kez uyarıyla yeniden sorulur: ikinci deneme de aynı geçersiz yanıtı verir.
        def replies_gen():
            yield 'Selma başını kaldırıyor. “Uyarıyı değirmen işçisi duymuş.”'
            while True:
                yield 'Selma sustu. Değirmen işçisi, “Burada kimseyi görmedim,” diyor.'

        replies = replies_gen()

        def chat(_request):
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": next(replies),
                            "intent": "npc_speech",
                            "target_id": "guard_selma",
                            "allow_attack": False,
                        }
                    )
                }
            }

        app = create_app(self.store, self.codes, decide=make_dm("fixture", chat))
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False)
            info = client.get("/api/state").json()["local_room"]
            scene = self.scene._replace(campaign_id="masa-" + info["id"], session_id="karanlik-gecit")
            self.store.memory.remember(
                scene,
                "quoted",
                level=3,
                kind="fact",
                content="Uyarıyı değirmen işçisi duydu.",
                subjects=(EntityRef("npc", "guard_selma"),),
                audience=("onur", "guest"),
                known_by=("guard_selma",),
            )
            beats = plot_for(scene)["beats"]
            for key in ("valid", "invalid"):
                result = client.post(
                    "/api/scenes/alley/table",
                    json={"request_key": key, "text": "Selma, uyarıyı değirmen işçisi duydu mu?"},
                )
                result.raise_for_status()
                state = client.get("/api/state").json()["scenes"][0]
                state["messages"] = [line for line in state["messages"] if line["text"] not in beats]
                if key == "valid":
                    self.assertIn("işçisi duymuş", state["messages"][-1]["text"])
                else:
                    self.assertTrue(state["messages"][-1]["text"].startswith("Selma "))  # muhatap susmaz
                    self.assertNotIn("kimseyi görmedim", state["messages"][-1]["text"])
                self.assertEqual(
                    (state["adventure"]["world_minute"], state["events"], state["can_attack"]),
                    (0 if key == "valid" else 5, [], False),  # ikinci sözde sahne bir adım ilerler
                )

    def test_managed_host_advances_world_only_after_closure(self):
        with (
            TestClient(self.app, base_url="http://localhost") as host,
            TestClient(self.app, base_url="http://localhost") as guest,
        ):
            host.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False)
            code = host.get("/api/state").json()["local_room"]["guest_code"]
            guest.post(
                "/?menu=join", headers={"origin": "http://localhost"}, data={"code": code}, follow_redirects=False
            )
            advance = {"request_key": "travel", "minutes": 45}
            self.assertEqual(host.post("/api/world/advance", json=advance).status_code, 409)
            self.assertEqual(guest.post("/api/world/advance", json=advance).status_code, 403)
            for client in (host, guest):
                client.post(
                    "/api/scenes/alley/table", json={"text": "Yüksek yola çekiliyorum.", "request_key": "withdraw"}
                ).raise_for_status()
            response = host.post("/api/world/advance", json=advance)
            self.assertEqual(response.json(), {"world_minute": 50})
            self.assertEqual(guest.get("/api/state").json()["scenes"][0]["adventure"]["world_minute"], 50)

    def test_only_dm_can_advance_after_closure(self):
        payload = {"request_key": "go", "minutes": 50}
        with TestClient(self.app, base_url="http://localhost") as client:
            client.post("/api/join", json={"code": "lead"}).raise_for_status()
            self.assertEqual(client.post("/api/world/advance", json=payload).status_code, 403)
            client.post("/api/join", json={"code": "guide"}).raise_for_status()
            self.assertEqual(client.post("/api/world/advance", json=payload).status_code, 409)
            self.leave()
            response = client.post("/api/world/advance", json=payload)
            self.assertEqual(response.json(), {"world_minute": 55})

    def test_news_uses_only_the_recipient_records_after_delivery(self):
        self.leave()
        sent = []

        def chat(payload):
            context = json.loads(payload["messages"][1]["content"])
            sent.append(context["news_question"]["delivered_to_speaker"])
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": 'Darius nefesini toparlıyor. “İşçi yolcunun içeride kaldığını söylüyor.”',
                            "intent": "npc_speech",
                            "target_id": "companion_darius",
                            "allow_attack": False,
                        }
                    )
                }
            }

        app = create_app(self.store, self.codes, adventure=True, decide=make_dm("fixture", chat))
        with TestClient(app, base_url="http://localhost") as player:
            player.post("/api/join", json={"code": "lead"}).raise_for_status()
            path = "/api/scenes/alley/table"

            def ask(key, name):
                player.post(
                    path, json={"request_key": key, "text": f"{name}, Karanlık Geçit hakkında yeni haber geldi mi?"}
                ).raise_for_status()
                return player.get("/api/state").json()["scenes"][0]["messages"][-1]["text"]

            self.assertIn("yeni bir haber almadığını", ask("before", "Darius"))
            self.store.world.advance(self.scene, "travel", 55)
            self.assertIn("İşçi yolcunun içeride kaldığını", ask("received", "Darius"))
            self.assertIn("yeni bir haber almadığını", ask("other-recipient", "Selma"))
        self.assertEqual(len(sent), 1)
        self.assertEqual({r["kind"] for r in sent[0]}, {"fact", "rumor"})
