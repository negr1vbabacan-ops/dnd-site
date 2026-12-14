from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from game_store import GameStore
from dm_turn import Decision
from room_app import create_app, scene_for


WAV = (Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes()


class RoomAppTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "room.sqlite"
        self.app = create_app(GameStore(self.path, roll_d20=lambda: 17),
                              {"onur": "alpha-join", "guest": "bravo-join"})
        self.first = TestClient(self.app, base_url="http://localhost")
        self.second = TestClient(self.app, base_url="http://localhost")
        self.addCleanup(self.first.close)
        self.addCleanup(self.second.close)

    def join(self, client, code):
        response = client.post("/api/join", json={"code": code})
        self.assertEqual(response.status_code, 200)
        self.assertIn("httponly", response.headers["set-cookie"].lower())

    def test_character_sheet_and_party_use_the_players_rule_state(self):
        for client, code, hp, potions in (
            (self.first, "alpha-join", 12, 1),
            (self.second, "bravo-join", 10, 1),
        ):
            self.join(client, code)
            state = client.get("/api/state").json()
            rules = next(s["rules"] for s in state["scenes"] if s["id"] == "alley")
            self.assertEqual(rules["sheet"]["hp"], hp)
            self.assertEqual(rules["sheet"]["potions"], potions)
            self.assertEqual(len(rules["sheet"]["modifiers"]), 6)
            self.assertEqual([member["hp"] for member in rules["party"]], [12, 10])
            self.assertTrue(all("potions" not in member for member in rules["party"]))

    def test_local_menu_starts_joins_and_resumes_isolated_rooms(self):
        base = "/api/scenes/alley"
        self.assertEqual(self.first.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False).status_code, 303)
        first = self.first.get("/api/state").json()
        self.assertEqual(first["player"], "onur")
        invite = first["local_room"]["guest_code"]
        resume = first["local_room"]["host_code"]
        self.first.post(base + "/table", json={"text": "Uyarı çanını çalıyorum.", "request_key": "signal"}).raise_for_status()
        self.assertEqual(self.second.post("/?menu=join", headers={"origin": "http://localhost"}, data={"code": invite},
                                          follow_redirects=False).status_code, 303)
        guest = self.second.get("/api/state").json()
        self.assertEqual(guest["player"], "guest")
        self.assertNotIn("host_code", guest["local_room"])
        self.assertEqual(len(guest["scenes"]), 1)
        self.assertGreater(guest["scenes"][0]["adventure"]["world_minute"], 0)
        form = dict(name="Mira", species="human", archetype="wizard", background="sage",
                    equipment="staff", boost="int", minor="con",
                    str="8", dex="14", con="13", int="15", wis="10", cha="12")
        saved_character = self.second.post("/", headers={"origin": "http://localhost"}, data=form, follow_redirects=False)
        self.assertEqual(saved_character.headers["location"], "/?character=saved")
        start = {"request_key": "fight", "distance": 5}
        self.assertEqual(self.second.post(base + "/rules/start", json=start).status_code, 403)
        self.first.post(base + "/rules/start", json=start).raise_for_status()
        self.assertEqual(self.first.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False).status_code, 303)
        other = self.first.get("/api/state").json()
        self.assertNotEqual(other["local_room"]["guest_code"], invite)
        self.assertEqual(other["scenes"][0]["adventure"]["world_minute"], 0)
        reopened = create_app(GameStore(self.path), {"onur": "new-first", "guest": "new-second"})
        with TestClient(reopened, base_url="http://localhost") as host:
            wrong = host.post("/?menu=join", headers={"origin": "http://localhost"}, data={"code": "wrong"}, follow_redirects=False)
            self.assertEqual(wrong.headers["location"], "/?menu=invalid")
            self.assertEqual(host.get("/api/state").status_code, 401)
            resumed = host.post("/?menu=join", headers={"origin": "http://localhost"}, data={"code": resume}, follow_redirects=False)
            self.assertEqual(resumed.headers["location"], "/?play=1")
            saved = host.get("/api/state").json()
            self.assertEqual(saved["local_room"]["guest_code"], invite)
            self.assertGreater(saved["scenes"][0]["adventure"]["world_minute"], 0)
            self.assertEqual([member["name"] for member in saved["scenes"][0]["rules"]["party"]],
                             ["Öncü", "Mira"])

    def test_unauthenticated_and_invalid_code(self):
        self.assertEqual(self.first.get("/api/state").status_code, 401)
        self.assertEqual(self.first.post("/api/scenes/alley/attack", json={"request_key": "x"}).status_code, 401)
        self.assertEqual(self.first.post("/api/join", json={"code": "yanlış"}).status_code, 401)
        self.assertEqual(self.first.get("/").status_code, 200)
        self.assertEqual(self.first.get("/REFERENCES/README.md").status_code, 404)

    def test_lan_room_cookie_and_host_are_restricted(self):
        app = create_app(GameStore(self.path), {"onur": "alpha", "guest": "bravo"}, lan_ip="192.168.1.30")
        with TestClient(app, base_url="https://192.168.1.30") as laptop, \
             TestClient(app, base_url="https://192.168.1.30") as phone:
            login = laptop.post("/api/join", json={"code": "alpha"})
            self.assertIn("; Secure", login.headers["set-cookie"])
            phone.post("/api/join", json={"code": "bravo"}).raise_for_status()
            floor_url = "/api/scenes/alley/voice-floor"
            laptop.post(floor_url, json={}).raise_for_status()
            observed = phone.get("/api/state").json()["scenes"][0]["voice_floor"]
            self.assertIsNotNone(observed["token"])
            self.assertEqual(phone.get(floor_url).json()["floor"], observed)
            self.assertEqual(phone.get("/api/scenes/secret/voice-floor").status_code, 404)
            self.assertEqual(phone.post("/api/scenes/secret/voice-floor", json={}).status_code, 404)
            self.assertEqual(laptop.get("/", headers={"host": "untrusted.example"}).status_code, 400)

    def test_playtest_tracks_duplicate_entry_and_cached_provider(self):
        for provider in ("local", "charon"):
            with self.subTest(provider=provider):
                app = create_app(GameStore(self.path), {"onur": "lead", "guest": "side"},
                                 decide=lambda turn: Decision("Yağmur yağıyor."))
                traces = []

                @app.middleware("http")
                async def probe(request, call_next):
                    request.state.playtest = {}
                    traces.append(request.state.playtest)
                    return await call_next(request)

                with TestClient(app, base_url="http://localhost") as client:
                    client.post("/?menu=start", headers={"origin": "http://localhost"}).raise_for_status()
                    base = "/api/scenes/alley"
                    body = {"text": "Dışarıda ne duyuyorum?", "request_key": "retry", "spoken": True}
                    for _ in range(2):
                        entry = client.post(base + "/table", json=body).json()
                    self.assertEqual(traces[-2:], [{"entry_id": entry["id"]}] * 2)
                    msg = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
                    with (patch("gemini_voice.GeminiVoice.synthesize",
                                return_value=WAV if provider == "charon" else None) as gemini,
                          patch("fish_voice.FishVoice.synthesize", return_value=None),
                          patch("room_app.speak_turkish", return_value=WAV)):
                        for _ in range(2):
                            self.assertEqual(client.get(f"{base}/narration/{msg}.wav").content, WAV)
                        gemini.assert_awaited_once()
                        self.assertEqual(traces[-2:], [{"provider": provider, "part": None}] * 2)

    def test_spoken_turn_uses_authenticated_speaker_and_private_audio(self):
        used = []
        def decide(turn):
            used.append(turn)
            return Decision("Yağmurun sesi elverirse işaret kıyıya ulaşır.", adventure_move=("signal", "safe", False))
        app = create_app(GameStore(self.path), {"onur": "lead", "guest": "side"}, decide=decide, adventure=True)
        with TestClient(app, base_url="http://localhost") as first, TestClient(app, base_url="http://localhost") as guest:
            self.join(first, "lead")
            self.join(guest, "side")
            base = "/api/scenes/alley"
            body = {"spoken": True, "request_key": "voice", "text": "Tamam."}
            self.assertEqual(guest.post(base + "/table", json=body).json()["kind"], "ignored")
            self.assertEqual(guest.post(base + "/table", json={**body, "text": "Plan ne?", "channel": "table"}).json()["kind"], "ignored")
            self.assertEqual(guest.post("/api/scenes/secret/voice-floor", json={}).status_code, 404)
            guest.post(base + "/voice-floor", json={}).raise_for_status()
            self.assertTrue(first.get("/api/state").json()["scenes"][0]["voice_floor"])
            body.update(text="Çanın ipini çekiyorum.", alternatives=["Çanın ipini çekerim."])
            posted = guest.post(base + "/table", json=body)
            self.assertEqual(posted.json()["author"], "guest")
            guest.post(base + "/table", json=body).raise_for_status()
            self.assertEqual(len(used), 1)
            self.assertEqual(used[0].alternatives, ("Çanın ipini çekerim.",))
            shared = guest.get("/api/state").json()["scenes"][0]
            self.assertTrue(shared["adventure"]["confirm"])
            public_id = shared["messages"][-1]["id"]
            hidden = first.post("/api/scenes/secret/table", json={"text": "Özel bir soru.", "request_key": "private"})
            hidden.raise_for_status()
            secret_id = first.get("/api/state").json()["scenes"][1]["messages"][-1]["id"]
            with patch("room_app.speak_turkish", return_value=WAV) as synth:
                self.assertEqual(guest.get(f"/api/scenes/secret/narration/{secret_id}.wav").status_code, 404)
                self.assertEqual(first.get(base + f"/narration/{posted.json()['id']}.wav").status_code, 404)
                self.assertEqual(guest.get(base + f"/narration/{public_id}.wav").content, WAV)
                self.assertEqual(first.get(base + f"/narration/{public_id}.wav").content, WAV)
                synth.assert_awaited_once()

    def test_two_players_see_same_roll_and_reload(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        payload = {"request_key": "one-turn"}
        first = self.first.post("/api/scenes/alley/attack", json=payload)
        self.assertEqual(first.status_code, 200, first.text)
        retry = self.first.post("/api/scenes/alley/attack", json=payload)
        self.assertEqual(retry.json(), first.json())
        for client in (self.first, self.second):
            response = client.get("/api/state")
            self.assertEqual(response.headers["cache-control"], "no-store")
            shared = response.json()["scenes"][0]
            self.assertNotIn("hp", shared)
            self.assertEqual(shared["events"], [first.json()])
            self.assertNotIn("armor_class", shared)
            self.assertNotIn("probability", shared["events"][0])
        restarted = create_app(GameStore(self.path), {"onur": "new-alpha", "guest": "new-bravo"})
        with TestClient(restarted, base_url="http://localhost") as client:
            self.join(client, "new-bravo")
            self.assertEqual(client.get("/api/state").json()["scenes"][0]["events"], [first.json()])

    def test_guest_is_read_only_and_private_scene_is_hidden(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        guest_scenes = self.second.get("/api/state").json()["scenes"]
        self.assertEqual([scene["id"] for scene in guest_scenes], ["alley"])
        blocked = self.second.post("/api/scenes/alley/attack", json={"request_key": "forbidden"})
        self.assertEqual(blocked.status_code, 403)
        spoofed = self.second.post("/api/scenes/alley/attack",
                                   json={"request_key": "fake", "player": "onur"})
        self.assertEqual(spoofed.status_code, 422)
        hidden = self.second.post("/api/scenes/secret/attack", json={"request_key": "hidden"})
        self.assertEqual(hidden.status_code, 404)
        private = self.first.post("/api/scenes/secret/attack", json={"request_key": "internal"})
        self.assertEqual(private.status_code, 200)
        self.assertEqual(self.second.get("/api/state").json()["scenes"][0]["events"], [])



    def test_older_manual_roll_keeps_its_retry_key(self):
        stored = GameStore(self.path, roll_d20=lambda: 17).attack(scene_for("alley"), "onur", "old-key")
        self.join(self.first, "alpha-join")
        retried = self.first.post("/api/scenes/alley/attack", json={"request_key": "old-key"})
        self.assertEqual(retried.json()["event_id"], stored["event_id"])
        self.assertEqual(len(self.first.get("/api/state").json()["scenes"][0]["events"]), 1)

    def speak(self, client, text, **options):
        payload = {"text": text, "request_key": options.pop("key", "speech-1"), **options}
        return client.post("/api/scenes/alley/utterance", json=payload)

    def confirm(self, client, token, scene="alley"):
        return client.post(f"/api/scenes/{scene}/confirm", json={"token": token})

    def test_reflex_ignores_partial_noise_and_out_of_character_speech(self):
        self.join(self.first, "alpha-join")
        for text, options, action in [
            ("Saldırıyorum", {"channel": "table"}, "ignored"),
            ("hedefe saldırıyorum", {"final": False}, "listening"),
            ("Hedefe saldır…", {}, "listening"),
            ("hahaha!", {}, "ignored"),
            ("öksürük", {"alternatives": ["saldırıyorum"]}, "ignored"),
            ("saldıralım mı?", {}, "ignored"),
            ("evet", {}, "ignored"),
        ]:
            with self.subTest(text=text, options=options):
                response = self.speak(self.first, text, **options)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["kind"], action)
        self.assertEqual(self.first.get("/api/state").json()["scenes"][0]["events"], [])

    def test_conflicting_transcript_only_commits_on_bound_confirmation(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        result = self.speak(self.first, "Hedefe saldırıyorum.", alternatives=["Hedeften uzaklaşıyorum."]).json()
        self.assertEqual(result["kind"], "confirm")
        self.assertFalse(self.first.get("/api/state").json()["scenes"][0]["target_fallen"])
        self.assertEqual(self.confirm(self.second, result["token"]).status_code, 409)
        self.assertEqual(self.confirm(self.first, result["token"], "secret").status_code, 409)
        self.assertEqual(self.speak(self.first, "Evet").json()["kind"], "ignored")
        committed = self.confirm(self.first, result["token"])
        self.assertEqual(committed.status_code, 200, committed.text)
        self.assertEqual(set(committed.json()["event"]), {"event_id", "text", "cue"})
        self.assertEqual(self.confirm(self.first, result["token"]).json(), committed.json())
        self.assertEqual(len(self.second.get("/api/state").json()["scenes"][0]["events"]), 1)

    def test_self_correction_cancels_pending_and_same_phrase_does_not_roll(self):
        self.join(self.first, "alpha-join")
        result = self.speak(self.first, "Saldırsam?", key="question").json()
        self.assertEqual(result["kind"], "confirm")
        corrected = self.speak(self.first, "Saldırıyorum, yok vazgeçtim.", key="correction")
        self.assertEqual(corrected.json()["kind"], "cancelled")
        self.assertEqual(self.confirm(self.first, result["token"]).status_code, 409)
        self.assertEqual(self.first.get("/api/state").json()["scenes"][0]["events"], [])

    def test_clear_intent_and_retry_use_one_authoritative_result(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        first = self.speak(self.first, "HEDEFE SALDIRIYORUM!", alternatives=["hedefe saldırıyorum"], key="clear")
        retry = self.speak(self.first, "Hedefe saldırıyorum", key="clear")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json(), retry.json())
        self.assertEqual(set(first.json()["event"]), {"event_id", "text", "cue"})
        self.assertEqual(self.speak(self.second, "Saldırıyorum").status_code, 403)
        self.assertEqual(len(self.second.get("/api/state").json()["scenes"][0]["events"]), 1)


    def test_darius_cue_is_public_scene_only_and_changes_no_combat_state(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        response = self.speak(self.first, "Şu mağaraya girsek mi?")
        self.assertEqual(response.status_code, 200, response.text)
        dialogue = response.json()
        self.assertEqual(dialogue["kind"], "dialogue")
        self.assertEqual([line["speaker_id"] for line in dialogue["lines"]], ["dm", "darius"])
        self.assertNotEqual(dialogue["lines"][0]["voice_profile_id"], dialogue["lines"][1]["voice_profile_id"])
        self.assertEqual(self.second.get("/api/scenes/alley/dialogue").json(), dialogue)
        self.assertEqual(self.first.get("/api/scenes/secret/dialogue").status_code, 404)
        self.assertFalse(self.second.get("/api/state").json()["scenes"][0]["target_fallen"])
        self.assertEqual(self.second.get("/api/state").json()["scenes"][0]["events"], [])

    def test_darius_audio_requires_a_join_and_protects_its_assets(self):
        self.join(self.first, "alpha-join")
        clip = self.first.get("/api/scenes/alley/dialogue").json()["lines"][1]["audio_url"]
        self.assertEqual(self.second.get(clip).status_code, 401)
        self.join(self.second, "bravo-join")
        response = self.second.get(clip)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content[:4], b"RIFF")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.second.get(clip.replace("/alley/", "/secret/")).status_code, 404)


    def test_pacing_hints_only_after_distinct_in_character_stalls(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        first = self.speak(self.first, "Ne yapacağımı bilmiyorum.", key="stall-1")
        self.assertEqual(first.json()["kind"], "ignored")
        self.assertEqual(self.speak(self.first, "Ne yapacağımı bilmiyorum.", key="stall-1").json()["kind"], "ignored")
        self.assertEqual(self.speak(self.second, "Karar veremedim", channel="table", key="outside").json()["kind"], "ignored")
        self.assertEqual(self.speak(self.second, "Karar veremedim", final=False, key="partial").json()["kind"], "listening")
        self.assertEqual(self.speak(self.second, "Karar veremedim", key="stall-2").json()["kind"], "ignored")
        hint = self.speak(self.first, "Ne yapacağımı bilmiyorum", key="stall-3").json()
        self.assertEqual(hint["kind"], "initiative")
        self.assertEqual(hint["speaker"], "Anlatıcı")
        self.assertIn("ışık", hint["message"])
        repeated = self.speak(self.first, "Ne yapacağımı bilmiyorum", key="stall-3")
        self.assertEqual(repeated.json(), hint)
        self.assertEqual(self.speak(self.second, "Karar veremedim", key="stall-4").json()["kind"], "ignored")
        self.assertEqual(self.second.get("/api/state").json()["scenes"][0]["events"], [])


    def test_pacing_waits_for_an_unconfirmed_attack(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        proposal = self.speak(self.first, "Saldırsam?", key="awaiting").json()
        self.assertEqual(proposal["kind"], "confirm")
        for index in range(3):
            result = self.speak(self.second, "Karar veremedim", key=f"wait-{index}").json()
            self.assertEqual(result["kind"], "ignored")
        self.assertNotIn("initiative", self.second.get("/api/state").json()["scenes"][0])
        self.speak(self.first, "Vazgeçtim", key="cancel")
        for index in range(3):
            result = self.speak(self.second, "Karar veremedim", key=f"resume-{index}").json()
        self.assertEqual(result["kind"], "initiative")

    def test_pacing_does_not_send_shared_scene_hint_to_private_scene(self):
        self.join(self.first, "alpha-join")
        for index in range(3):
            response = self.first.post("/api/scenes/secret/utterance", json={
                "text": "Karar veremedim", "request_key": f"private-{index}",
            })
            self.assertEqual(response.json()["kind"], "ignored")


    def test_passive_expertise_and_routine_checks(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        lead = self.speak(self.first, "Kapıya yaklaşıyorum").json()
        self.assertEqual(lead["kind"], "observation")
        self.assertIn("menteşe", lead["message"])
        self.assertEqual(self.speak(self.second, "Kapıya yaklaşıyorum").json()["kind"], "ignored")
        self.assertEqual(self.speak(self.first, "Kapıya yaklaşıyorum", final=False).json()["kind"], "listening")
        self.assertEqual(self.speak(self.first, "İpi bağlıyorum").json()["kind"], "risk")
        safe = self.first.post("/api/scenes/secret/utterance", json={
            "text": "İpi bağlıyorum", "request_key": "safe-knot",
        }).json()
        self.assertEqual(safe["kind"], "success")
        for scene in self.first.get("/api/state").json()["scenes"]:
            self.assertEqual(scene["events"], [])


    def test_half_hp_does_not_assign_npc_behavior(self):
        self.join(self.first, "alpha-join")
        self.join(self.second, "bravo-join")
        self.assertNotIn("morale", self.first.get("/api/state").json()["scenes"][0])
        command = {"request_key": "morale"}
        rolled = self.first.post("/api/scenes/alley/attack", json=command).json()
        self.assertEqual(GameStore(self.path).view(scene_for("alley"), "onur")["hp"], 4)
        self.assertEqual(self.first.post("/api/scenes/alley/attack", json=command).json(), rolled)
        for client in (self.first, self.second):
            scene = client.get("/api/state").json()["scenes"][0]
            self.assertNotIn("morale", scene)
            self.assertEqual(scene["events"], [rolled])
        self.first.post("/api/scenes/alley/attack", json={"request_key": "final"})
        self.assertNotIn("morale", self.second.get("/api/state").json()["scenes"][0])

    def test_dm_narration_and_player_actions_are_shared_by_scene(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            app = create_app(GameStore(Path(directory) / "table.sqlite"),
                             {"onur": "front", "guest": "friend", "dm": "keeper"})
            with TestClient(app, base_url="http://localhost") as dm, TestClient(app, base_url="http://localhost") as player:
                self.join(dm, "keeper")
                self.join(player, "friend")
                route = "/api/scenes/alley/table"
                self.assertEqual(dm.post(route, json={"text": "Kapı açılıyor.", "request_key": "n"}).json()["kind"], "narration")
                move = {"text": "Kapıya bakıyorum.", "request_key": "m"}
                first = player.post(route, json=move)
                self.assertEqual(first.json()["kind"], "action")
                self.assertEqual(player.post(route, json=move).json(), first.json())
                self.assertEqual(len(dm.get("/api/state").json()["scenes"][0]["messages"]), 2)
                self.assertEqual(player.post("/api/scenes/secret/table", json=move).status_code, 404)
                self.assertEqual(player.get("/api/state").json()["scenes"][0]["events"], [])


    def test_background_is_advisory_and_never_sent_to_players(self):
        from dm_turn import Decision
        contexts = []
        def decide(context):
            contexts.append(context)
            return Decision("Muhafız geri adım atıyor.", allow_attack=context.action == "Hedefe saldırıyorum", target_id="opponent_bandit")
        app = create_app(GameStore(self.path, roll_d20=lambda: 17),
                         {"onur": "lead", "guest": "friend"}, decide=decide)
        with TestClient(app, base_url="http://localhost") as player:
            self.join(player, "lead")
            attack = "/api/scenes/alley/attack"
            table = "/api/scenes/alley/table"
            self.assertEqual(player.post(attack, json={"request_key": "early"}).status_code, 409)
            action = {"text": "Selam veriyorum", "request_key": "hello"}
            self.assertEqual(player.post(table, json=action).status_code, 200)
            player.post(table, json=action)
            self.assertEqual(len(contexts), 1)
            self.assertEqual(contexts[0].question, "Bu duruma göre şu an ne yapılmalı?")
            self.assertIsNotNone(contexts[0].attack_odds)
            self.assertEqual(player.post(attack, json={"request_key": "early"}).status_code, 409)
            player.post(table, json={"text": "Hedefe saldırıyorum", "request_key": "action"})
            body = {"request_key": "resolution"}
            event = player.post(attack, json=body).json()
            self.assertEqual(set(event), {"event_id", "text", "cue"})
            self.assertEqual(player.post(attack, json=body).json(), event)
            self.assertEqual(player.post(attack, json={"request_key": "second"}).status_code, 409)
            public = player.get("/api/state").json()["scenes"][0]
            self.assertNotIn("hp", public)
            self.assertNotIn("armor_class", public)
            self.assertEqual(public["events"], [event])


    def test_dm_permission_survives_restart_and_is_spent_once(self):
        from dm_turn import Decision

        def judge(turn):
            return Decision("Karşındaki pozisyon alıyor.", allow_attack=True, target_id="opponent_bandit")

        codes = {"onur": "lead", "guest": "friend"}
        body = {"text": "Hedefe saldırıyorum", "request_key": "persistent-action"}
        route = "/api/scenes/alley/attack"
        with TestClient(create_app(GameStore(self.path), codes, decide=judge),
                        base_url="http://localhost") as first:
            self.join(first, "lead")
            self.assertEqual(first.post("/api/scenes/alley/table", json=body).status_code, 200)
        restarted = create_app(GameStore(self.path, roll_d20=lambda: 17), codes, decide=judge)
        with TestClient(restarted, base_url="http://localhost") as player:
            self.join(player, "lead")
            self.assertTrue(player.get("/api/state").json()["scenes"][0]["can_attack"])
            result = player.post(route, json={"request_key": "resolution"})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(player.post(route, json={"request_key": "resolution"}).json(), result.json())
            self.assertEqual(player.post(route, json={"request_key": "different"}).status_code, 409)
            player.post("/api/scenes/alley/table", json=body)
            self.assertFalse(player.get("/api/state").json()["scenes"][0]["can_attack"])


    def test_managed_table_can_continue_locally_during_provider_failure(self):
        from ollama_dm import ModelUnavailable
        calls = []
        def unavailable(turn):
            calls.append(turn.action)
            raise ModelUnavailable("raw provider failure")
        app = create_app(GameStore(self.path), {"onur": "lead", "guest": "peer"}, decide=unavailable)
        path = "/api/scenes/alley/table"
        with TestClient(app, base_url="http://localhost") as client:
            client.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False)
            body = {"text": "Uyarı çanını çalıyorum.", "request_key": "online"}
            failed = client.post(path, json=body)
            self.assertEqual(failed.status_code, 503)
            self.assertIn("Yerel hamleler", failed.json()["detail"])
            self.assertNotIn("raw provider", failed.text)
            self.assertEqual(client.get("/api/state").json()["scenes"][0]["adventure"]["world_minute"], 0)
            self.assertEqual(client.post(path, json={**body, "text": "Her şeyi bitir.", "local": True}).status_code, 422)
            local = {**body, "request_key": "local", "local": True}
            client.post(path, json=local).raise_for_status()
            client.post(path, json=local).raise_for_status()
            scene = client.get("/api/state").json()["scenes"][0]
            self.assertEqual((scene["adventure"]["world_minute"], scene["events"], scene["can_attack"]), (5, [], False))
        self.assertEqual(calls, [body["text"]])

    def test_dm_provider_failure_does_not_commit_outcome_and_same_key_retries(self):
        from dm_turn import Decision
        from ollama_dm import ModelUnavailable
        calls = iter([False, True])
        def decide(_turn):
            if not next(calls):
                raise ModelUnavailable("RAW TECHNICAL ERROR")
            return Decision("Çanın sesi vadide yankılanıyor.")
        app = create_app(GameStore(self.path), {"onur": "lead", "guest": "peer"}, decide=decide)
        with TestClient(app, base_url="http://localhost") as client:
            self.join(client, "lead")
            path = "/api/scenes/alley/table"
            body = {"text": "Çanı çalıyorum.", "request_key": "retry"}
            failed = client.post(path, json=body)
            self.assertEqual(failed.status_code, 503)
            self.assertNotIn("RAW", failed.text)
            pending = client.get("/api/state").json()["scenes"][0]
            self.assertEqual(len(pending["messages"]), 1)
            self.assertEqual(pending["events"], [])
            self.assertFalse(pending["can_attack"])
            self.assertEqual(client.post(path, json=body).status_code, 200)
            state = client.get("/api/state").json()["scenes"][0]
            self.assertEqual(len(state["messages"]), 2)
            self.assertEqual(state["messages"][-1]["text"], "Çanın sesi vadide yankılanıyor.")

    def test_sentence_parts_and_websocket_floor_push(self):
        from dm_turn import Decision
        from voice_output import split_voice_chunks, voice_segments
        narration = 'Selma fısıldayarak kapağa yaklaştı: "Bu açık kalırsa dere evlere dolacak. Çabuk olun!" Su yükseliyor.'
        chunks = split_voice_chunks(narration, "alley", directed=True)
        self.assertGreaterEqual(len(chunks), 2)
        expected_actor, _, expected_mood = voice_segments(narration, "alley", directed=True)[1]
        self.assertEqual(expected_mood, "whispering")
        for _, segs in chunks[:-1]:
            for seg in segs:
                if seg[0] != "dm":
                    self.assertEqual((seg[0], seg[2]), (expected_actor, expected_mood))

        app = create_app(GameStore(self.path), {"onur": "lead", "guest": "peer"},
                         decide=lambda _turn: Decision(narration))
        with (
            patch("gemini_voice.GeminiVoice.synthesize", return_value=None),
            patch("fish_voice.FishVoice.synthesize", return_value=None),
            TestClient(app, base_url="http://localhost") as client,
        ):
            self.join(client, "peer")
            peer_cookie = client.cookies.get("vaelthar_session")
            self.join(client, "lead")
            lead_cookie = client.cookies.get("vaelthar_session")

            # Missing or cross-site Origin must be rejected (4403), and CSP must not allow arbitrary ws:/wss:.
            csp = client.get("/").headers["content-security-policy"]
            self.assertIn("connect-src 'self' ws://localhost wss://localhost", csp)
            from starlette.websockets import WebSocketDisconnect
            with self.assertRaises(WebSocketDisconnect) as missing_origin:
                with client.websocket_connect("ws://localhost/api/ws"):
                    pass
            self.assertEqual(missing_origin.exception.code, 4403)
            with self.assertRaises(WebSocketDisconnect) as bad_origin:
                with client.websocket_connect("ws://localhost/api/ws", headers={"origin": "https://evil.example"}):
                    pass
            self.assertEqual(bad_origin.exception.code, 4403)

            # Without narration demand, prewarm does not run.
            with patch("room_app.speak_turkish", return_value=WAV) as synth:
                client.post("/api/scenes/alley/table", json={"text": "Selma?", "request_key": "m0"})
                self.assertEqual(synth.await_count, 0)

            # Peer connects via WebSocket and enables narration demand; malformed/binary frames are ignored safely.
            with client.websocket_connect(
                "ws://localhost/api/ws",
                headers={"origin": "http://localhost", "cookie": f"vaelthar_session={peer_cookie}"},
            ) as ws:
                ws.send_text("{not-json")
                ws.send_bytes(b"\x00\x01")
                ws.send_json({"type": "narration", "enabled": True})
                with patch("room_app.speak_turkish", return_value=WAV) as synth:
                    client.cookies.set("vaelthar_session", lead_cookie)
                    # Private secret scene must NOT broadcast to peer or prewarm from peer's demand.
                    client.post("/api/scenes/secret/table", json={"text": "Gizli soru.", "request_key": "sec1"})
                    client.post("/api/scenes/alley/table", json={"text": "Selma?", "request_key": "m1"})
                    msg_id = client.get("/api/state").json()["scenes"][0]["messages"][-1]["id"]
                    pushed_refresh = ws.receive_json()
                    self.assertEqual(pushed_refresh, {"type": "refresh", "scene_id": "alley"})
                    self.assertGreaterEqual(synth.await_count, 1)
                    self.assertEqual(client.get(f"/api/scenes/alley/narration/{msg_id}.wav?part=0").content, WAV)
                    self.assertEqual(client.get(f"/api/scenes/alley/narration/{msg_id}.wav?part=1").content, WAV)
                    self.assertEqual(client.get(f"/api/scenes/alley/narration/{msg_id}.wav?part=9").status_code, 404)
                # Interrupting secret scene must not fail or leak to peer.
                self.assertEqual(client.post("/api/scenes/secret/voice-floor").status_code, 200)
                self.assertEqual(client.post("/api/scenes/alley/voice-floor").status_code, 200)
                pushed_floor = ws.receive_json()
                self.assertEqual(pushed_floor["type"], "voice_floor")
                self.assertEqual(pushed_floor["scene_id"], "alley")
                self.assertEqual(pushed_floor["floor"]["after"], msg_id)
                # Disabling narration clears demand (0 speculative calls).
                ws.send_json({"type": "narration", "enabled": False})
                with patch("room_app.speak_turkish", return_value=WAV) as synth:
                    client.post("/api/scenes/alley/table", json={"text": "Darius?", "request_key": "m2"})
                    self.assertEqual(synth.await_count, 0)

    def test_room_dispatch_dynamic_room_ws_loop_and_notifications(self):
        from local_rooms import ROOM_COOKIE
        app = create_app(GameStore(self.path), {"onur": "lead", "guest": "peer"}, self_service=True)
        with TestClient(app, base_url="http://localhost") as client:
            start = client.post("/?menu=start", headers={"origin": "http://localhost"}, follow_redirects=False)
            self.assertEqual(start.status_code, 303)
            host_cookie = client.cookies.get(ROOM_COOKIE)
            self.assertTrue(host_cookie)
            guest_code = client.get("/api/state").json()["local_room"]["guest_code"]
            client.cookies.clear()
            self.assertEqual(client.post("/?menu=join", headers={"origin": "http://localhost"}, data={"code": guest_code}, follow_redirects=False).status_code, 303)
            guest_cookie = client.cookies.get(ROOM_COOKIE)
            self.assertTrue(guest_cookie)
            with client.websocket_connect(
                "ws://localhost/api/ws",
                headers={"origin": "http://localhost", "cookie": f"{ROOM_COOKIE}={guest_cookie}"},
            ) as ws:
                client.cookies.set(ROOM_COOKIE, host_cookie)
                self.assertEqual(client.post("/api/scenes/alley/voice-floor").status_code, 200)
                pushed = ws.receive_json()
                self.assertEqual(pushed["type"], "voice_floor")
                self.assertEqual(pushed["scene_id"], "alley")


if __name__ == "__main__":
    unittest.main()
