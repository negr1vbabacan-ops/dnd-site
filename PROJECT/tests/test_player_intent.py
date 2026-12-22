import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from ollama_dm import make_dm
from player_intent import Intent, narration_oversteps, resolve, scene_entities

from game_store import GameStore
from room_app import create_app, scene_for


class PlayerIntentTests(unittest.TestCase):
    def test_classifies_contextual_turkish_without_committing_proposals(self):
        entities = scene_entities("alley", False, similar_name_fixture=True)
        cases = {
            "Çanı çalsak köylüler duyar mı?": Intent("question", "warning_bell"),
            "Çanın ipini çekiyorum.": Intent("action", "warning_bell"),
            "Bu ipi çeksek.": Intent("hypothetical"),
            "Bence çanı çalmalıyız.": Intent("planning", "warning_bell"),
            "Arkadaşlarıma dönüp bence çanı çalmalıyız diyorum.": Intent("planning", "warning_bell"),
            "Selma'ya haydudu durdurmasını söylüyorum.": Intent("npc_speech", "guard_selma"),
            "Karar veremedim.": Intent("uncertain"),
            "Hayduda saldırıyorum… yok, vazgeçtim.": Intent("correction"),
            "(OOC) Hayduda saldırıyorum.": Intent("out_of_character"),
            "Selin'e yaralıları nereye götüreceğini soruyorum.": Intent("npc_speech", "rescuer_selin"),
            "Bilerek Darius'a saldırıyorum.": Intent("action", "companion_darius", True),
            "Hayduda mı Selma'ya mı saldırıyorum?": Intent("question", "opponent_bandit"),
            "Hayduda ve Selma'ya saldırıyorum.": Intent("action", None, True),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(resolve(text, entities), expected)

    def test_observable_cues_and_dialogue_are_allowed_but_assigned_acts_are_blocked(self):
        self.assertFalse(
            narration_oversteps('Çanın hemen altında bir ip görüyorsun. Selma, “Dışarı çıkacaksın!” diye bağırıyor.')
        )
        self.assertFalse(narration_oversteps("Silahlı haydut geçidin önünde duruyor."))
        self.assertTrue(narration_oversteps("Elini uzatıp çanın ipini çekiyorsun."))
        self.assertTrue(narration_oversteps("Çanın ipini çektin."))
        sentence = "Uyarı çanının ipine uzanıldığında, işçi başını mağaraya çevirir."
        self.assertTrue(narration_oversteps(sentence, uncommitted=True))
        self.assertFalse(narration_oversteps(sentence))
        self.assertFalse(narration_oversteps("Çan çalarsa işçi işitebilir.", uncommitted=True))

    def test_server_rejects_swapped_defender_and_never_rolls_ally_into_bandit(self):
        contexts = []
        narration = ["Selma silahını kaldırıyor."]

        def chat(payload):
            context = json.loads(payload["messages"][1]["content"])
            contexts.append(context)
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": narration[0],
                            "intent": context["intent"],
                            "target_id": context["target_id"],
                            "allow_attack": True,
                        }
                    )
                }
            }

        with TemporaryDirectory() as directory:
            store = GameStore(Path(directory) / "scene.sqlite", roll_d20=lambda: 17)
            app = create_app(store, {"onur": "lead-fixture", "guest": "guest-fixture"}, decide=make_dm("fixture", chat))
            with TestClient(app, base_url="http://localhost") as player:
                player.post("/api/join", json={"code": "lead-fixture"}).raise_for_status()
                base = "/api/scenes/alley"

                def turn(key, text):
                    return player.post(base + "/table", json={"request_key": key, "text": text})

                ooc = "(OOC) Kimse hamle yapmadı."
                self.assertEqual(turn("ooc", ooc).status_code, 200)
                self.assertEqual(contexts, [])
                self.assertEqual(turn("wrong-target", "Hayduda saldırıyorum.").status_code, 503)
                self.assertNotIn(ooc, str(contexts[-1]["recent_in_scene_dialogue"]))
                narration[0] = "Darius tabureyi araya alıp geri adım atıyor."
                self.assertEqual(turn("ally-target", "Darius'a saldırıyorum.").status_code, 200)
                self.assertEqual(contexts[-1]["target_id"], "companion_darius")
                self.assertTrue(contexts[-1]["direct_attack_available"])
                self.assertTrue(player.get("/api/state").json()["scenes"][0]["can_attack"])
                # The public button accepts a request key only; callers cannot swap the approved target.
                swapped = player.post(
                    base + "/attack",
                    json={
                        "request_key": "resolve",
                        "target_id": "opponent_bandit",
                    },
                )
                self.assertEqual(swapped.status_code, 422)
                strike = player.post(base + "/attack", json={"request_key": "resolve"})
                strike.raise_for_status()
                self.assertIn("Darius", strike.json()["text"])
                self.assertEqual(player.post(base + "/attack", json={"request_key": "resolve"}).json(), strike.json())
                self.assertEqual(player.post(base + "/attack", json={"request_key": "spent"}).status_code, 409)
                scene = player.get("/api/state").json()["scenes"][0]
                self.assertEqual(scene["events"], [strike.json()])
                self.assertFalse(scene["can_attack"])
                self.assertFalse(scene["has_dialogue"])
                self.assertNotIn("hp", strike.json())
                self.assertNotIn("Selma silahını kaldırıyor.", str(scene["messages"]))
                persisted = GameStore(Path(directory) / "scene.sqlite")
                world = persisted.combat_status(scene_for("alley"), "onur")
                self.assertEqual((world["companion_darius"], world["opponent_bandit"]), (8, 8))
                [event] = persisted.view(scene_for("alley"), "onur")["events"]
                self.assertEqual(
                    (event["target_id"], event["damage"], event["reaction"]), ("companion_darius", 4, "wounded")
                )
                narration[0] = "Çanın ipini çekiyorsun. Ses avluya yayılıyor."
                # Oyuncuya eylem atfeden iki yanıt yayınlanmaz; soru yine de sahne kaydından cevap bulur.
                assigned = turn("assigned", "Çanı çalsak köylüler duyar mı?")
                self.assertEqual(assigned.status_code, 200)
                self.assertNotIn("Çanın ipini çekiyorsun", assigned.text)
                self.assertEqual(contexts[-1]["intent"], "question")
                self.assertFalse(contexts[-1]["direct_attack_available"])
                self.assertEqual(
                    contexts[-1]["previous_attacks"],
                    [
                        {"target_id": "companion_darius", "actor": "onur", "reaction": "wounded"},
                    ],
                )

    def test_voice_correction_revokes_a_confirmed_text_attack(self):
        from dm_turn import Decision

        with TemporaryDirectory() as directory:
            store = GameStore(Path(directory) / "scene.sqlite", roll_d20=lambda: 17)
            app = create_app(
                store,
                {"onur": "lead", "guest": "guest"},
                decide=lambda _turn: Decision("Haydut savunmaya geçiyor.", True, "opponent_bandit"),
            )
            with TestClient(app, base_url="http://localhost") as player:
                player.post("/api/join", json={"code": "lead"}).raise_for_status()
                base = "/api/scenes/alley"
                player.post(
                    base + "/table",
                    json={
                        "request_key": "attack",
                        "text": "Hayduda saldırıyorum.",
                    },
                ).raise_for_status()
                self.assertTrue(player.get("/api/state").json()["scenes"][0]["can_attack"])
                player.post(
                    base + "/utterance",
                    json={
                        "request_key": "cancel",
                        "text": "Yok, vazgeçtim.",
                    },
                ).raise_for_status()
                self.assertEqual(player.post(base + "/attack", json={"request_key": "blocked"}).status_code, 409)
                self.assertEqual(player.get("/api/state").json()["scenes"][0]["events"], [])

    def test_later_attacks_keep_targets_separate_and_dead_npc_remains_silent(self):
        from dm_turn import local_dm

        with TemporaryDirectory() as directory:
            path = Path(directory) / "scene.sqlite"
            codes = {"onur": "lead", "guest": "peer"}
            app = create_app(GameStore(path, roll_d20=lambda: 17), codes, decide=local_dm)
            with TestClient(app, base_url="http://localhost") as player:
                player.post("/api/join", json={"code": "lead"}).raise_for_status()
                base = "/api/scenes/alley"

                def act(number, text):
                    player.post(
                        base + "/table", json={"request_key": f"turn-{number}", "text": text}
                    ).raise_for_status()
                    return player.post(base + "/attack", json={"request_key": f"strike-{number}"})

                for number in range(3):
                    result = act(number, "Darius'a saldırıyorum.")
                    result.raise_for_status()
                self.assertIn("kıpırdamıyor", result.json()["text"])
                self.assertEqual(act(3, "Darius'a saldırıyorum.").status_code, 409)
                self.assertEqual(player.get(base + "/dialogue").status_code, 404)
                act(4, "Hayduda saldırıyorum.").raise_for_status()
                act(5, "Hayduda saldırıyorum.").raise_for_status()
                self.assertTrue(player.get("/api/state").json()["scenes"][0]["target_fallen"])
                act(6, "Selma'ya saldırıyorum.").raise_for_status()
                act(7, "Değirmen işçisine saldırıyorum.").raise_for_status()
            restored = GameStore(path)
            status = restored.combat_status(scene_for("alley"), "onur")
            self.assertEqual(
                status,
                {"companion_darius": 0, "guard_selma": 8, "worker_mill": 2, "worker_peddler": 6, "opponent_bandit": 0},
            )

    def test_named_interlocutor_cannot_be_replaced_in_prose(self):
        from dm_turn import TurnContext

        from game_store import Scene

        def chat(_payload):
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Selma, yaralıları kilerde toplayacağını söylüyor.",
                            "intent": "npc_speech",
                            "target_id": "rescuer_selin",
                            "allow_attack": False,
                        }
                    )
                }
            }

        decide = make_dm("fixture", chat, similar_name_fixture=True)
        turn = TurnContext(
            "Bu duruma göre şu an ne yapılmalı?",
            Scene("vaelthar", "campaign", "session", "alley"),
            "Selin'e yaralıları nereye götüreceğini soruyorum.",
            False,
            None,
            (),
        )
        decision = decide(turn)
        self.assertTrue(decision.fallback and decision.narration.startswith("Selin "))
        self.assertNotIn("kilerde", decision.narration)
