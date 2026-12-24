"""Hedefli regresyon testleri: ses provasi oncesi duzeltme paketi.

1. Yavas DM karari (decide 12-35 s) turn_lock'u tutmamali.
2. prewarm_narration baska bir ses parcasini bloklamamali.
3. Gizli sahnedeki olum baska sahnede 0 HP olarak sizmamali; WAL acik olmali.
4. Origin/Referer dogrulanmayan POST / 403 dönmeli.
"""

import sqlite3
import threading
import unittest
from asyncio import sleep as async_sleep
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from dm_turn import Decision
from fastapi.testclient import TestClient
from voice_output import trim_silence

from game_store import GameStore, Scene
from room_app import create_app

WAV = trim_silence((Path(__file__).resolve().parents[1] / "audio" / "dm.wav").read_bytes())  # served clips are trimmed
ORIGIN = {"origin": "http://localhost"}


class PreVoiceFixTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "room.sqlite"

    def join(self, client, code):
        response = client.post("/api/join", json={"code": code})
        self.assertEqual(response.status_code, 200)

    def messages(self, client, scene=0):
        return client.get("/api/state").json()["scenes"][scene]["messages"]

    def dm_messages(self, client, scene=0):
        return [message for message in self.messages(client, scene) if message["author"] == "dm"]

    # (a) ------------------------------------------------------------------
    def test_slow_dm_decision_blocks_nothing_but_the_next_answer(self):
        entered, release = threading.Event(), threading.Event()
        decisions = []

        def decide(_turn):
            decisions.append(1)
            if len(decisions) == 1:
                entered.set()
                release.wait(15)
                return Decision("İlk yanıt: kılıç havada kalıyor.")
            return Decision("İkinci yanıt: kapı aralığından ışık sızıyor.")

        self.addCleanup(release.set)
        app = create_app(GameStore(self.path, roll_d20=lambda: 17), {"onur": "lead", "guest": "side"}, decide=decide)
        with (
            TestClient(app, base_url="http://localhost") as lead,
            TestClient(app, base_url="http://localhost") as guest,
        ):
            self.join(lead, "lead")
            self.join(guest, "side")
            first = {}

            def slow_turn():
                first["response"] = lead.post(
                    "/api/scenes/alley/table", json={"text": "Kılıcımı çekiyorum.", "request_key": "slow-1"}
                )

            worker = threading.Thread(target=slow_turn)
            worker.start()
            waiting = {}

            def next_turn():
                waiting["response"] = guest.post(
                    "/api/scenes/alley/table", json={"text": "Kapıya bakıyorum.", "request_key": "fast-1"}
                )

            follower = threading.Thread(target=next_turn)
            try:
                self.assertTrue(entered.wait(10), "İlk DM kararı başlamadı")
                follower.start()
                started = perf_counter()
                # Masanın geri kalanı DM düşünürken de çalışır; yalnız ikinci hikâye cevabı sırasını bekler.
                self.assertEqual(guest.get("/api/state").status_code, 200)
                aside = guest.post(
                    "/api/scenes/alley/table",
                    json={"text": "Bir çay alıp geliyorum.", "request_key": "ooc-1", "channel": "table"},
                )
                elapsed = perf_counter() - started
                self.assertEqual(len(decisions), 1)
            finally:
                release.set()
                worker.join(20)
                follower.join(20)
            self.assertFalse(worker.is_alive() or follower.is_alive(), "Yavaş istek kapanmadı")
            self.assertEqual((aside.status_code, waiting["response"].status_code), (200, 200))
            self.assertLess(elapsed, 1.5, f"Masa yavaş DM kararına takıldı: {elapsed:.2f} s")
            self.assertEqual(first["response"].status_code, 200)

            # Ayni istek anahtari tek mesaj ve tek DM yaniti uretir (idempotency korunur).
            repeat = lead.post("/api/scenes/alley/table", json={"text": "Kılıcımı çekiyorum.", "request_key": "slow-1"})
            self.assertEqual(repeat.json(), first["response"].json())
            self.assertEqual(len(self.dm_messages(lead)), 2)
            self.assertEqual(
                sorted(m["text"] for m in self.dm_messages(lead)),
                ["İkinci yanıt: kapı aralığından ışık sızıyor.", "İlk yanıt: kılıç havada kalıyor."],
            )

    # (b) ------------------------------------------------------------------
    def test_prewarm_does_not_block_another_clip(self):
        narrations = iter(
            [
                "Selma kapağa yaklaştı. Bu açık kalırsa dere evlere dolacak.",
                "Yavas yavas ilerliyorsun. Su yükseliyor. Kapağı aç ve çık.",
            ]
        )
        app = create_app(
            GameStore(self.path, roll_d20=lambda: 17),
            {"onur": "lead", "guest": "peer"},
            decide=lambda _turn: Decision(next(narrations)),
        )
        started = threading.Event()
        calls = []

        async def fake_speech(text, segments=()):
            calls.append(text)
            if "yavas" in text.lower():
                started.set()
                await async_sleep(3)
            return WAV

        with (
            patch("room_app.speak_turkish", side_effect=fake_speech),
            patch("gemini_voice.GeminiVoice.synthesize", return_value=None),
            patch("fish_voice.FishVoice.synthesize", return_value=None),
        ):
            with TestClient(app, base_url="http://localhost") as client:
                self.join(client, "peer")
                peer_cookie = client.cookies.get("vaelthar_session")
                self.join(client, "lead")
                lead_cookie = client.cookies.get("vaelthar_session")

                # 1) Once talep yokken tek parcalik anlatim: prewarm calismaz, klip sonradan uretilir.
                client.post("/api/scenes/alley/table", json={"text": "Selma?", "request_key": "m0"})
                idle_id = self.dm_messages(client)[-1]["id"]
                self.assertEqual(calls, [])

                with client.websocket_connect(
                    "ws://localhost/api/ws",
                    headers={"origin": "http://localhost", "cookie": f"vaelthar_session={peer_cookie}"},
                ) as ws:
                    ws.send_json({"type": "narration", "enabled": True})
                    client.cookies.set("vaelthar_session", lead_cookie)
                    # 2) Iki parcali anlatim: prewarm ilk parcayi (3 s) sentezlemeye baslar.
                    client.post("/api/scenes/alley/table", json={"text": "Devam ediyorum.", "request_key": "m1"})
                    self.assertTrue(started.wait(5), "prewarm sentezi başlamadı")

                    measured = perf_counter()
                    clip = client.get(f"/api/scenes/alley/narration/{idle_id}.wav?part=0")
                    elapsed = perf_counter() - measured

                self.assertEqual(clip.status_code, 200)
                self.assertEqual(clip.content, WAV)
                self.assertLess(elapsed, 1.5, f"Canlı klip prewarm arkasında bekledi: {elapsed:.2f} s")

    # (c) ------------------------------------------------------------------
    def test_secret_death_does_not_leak_and_wal_is_enabled(self):
        store = GameStore(self.path, roll_d20=lambda: 17)
        alley = Scene("world", "campaign", "living", "alley")
        secret = alley._replace(scene_id="secret")
        store.create_scene(
            alley,
            visible_to=("onur", "guest"),
            active_player="guest",
            hp=8,
            armor_class=15,
            attack_modifier=3,
            damage_on_hit=4,
        )
        store.create_scene(
            secret, visible_to=("onur",), active_player="onur", hp=8, armor_class=15, attack_modifier=3, damage_on_hit=4
        )
        profile = {"companion_darius": (4, 10)}
        for scene in (alley, secret):
            store.register_combat_targets(scene, profile)

        # Gizli sahnede Darius ölür (onay -> saldırı -> 0 HP).
        message = store.post_table_message(secret, "onur", "target", "Darius'a saldırıyorum.")
        store.record_dm_decision(secret, "onur", message["id"], "Darius yere yığılıyor.", "companion_darius")
        strike = store.attack(secret, "onur", "swing", require_approval=True)
        self.assertEqual(strike["hp"], 0)

        # Ölüm, onu görmeyen oyuncuya/sahneye 0 HP olarak sızmaz.
        self.assertEqual(store.combat_status(secret, "onur", audience=("onur",))["companion_darius"], 0)
        self.assertEqual(store.combat_status(alley, "guest", audience=("guest",))["companion_darius"], 4)
        self.assertIsNotNone(store.dm_attack_odds(alley, "companion_darius", player="guest"))
        self.assertGreater(store.attack(alley, "guest", "leak-check")["hp"], 0)
        # DM mekaniği (izleyici kimliği yok) kampa düzeyinde ölüyü bilmeye devam eder.
        self.assertEqual(store.combat_status(alley, "guest")["companion_darius"], 0)

        # WAL + busy timeout dosya tabanlı veritabanında etkin.
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
        connection = store._connect()
        self.addCleanup(connection.close)
        self.assertEqual(connection.execute("PRAGMA busy_timeout").fetchone()[0], 30000)

    # (d) ------------------------------------------------------------------
    def test_form_post_requires_same_origin(self):
        app = create_app(
            GameStore(self.path, roll_d20=lambda: 17), {"onur": "lead", "guest": "side"}, self_service=False
        )
        form = dict(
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
        with TestClient(app, base_url="http://localhost") as client:
            self.join(client, "lead")
            # Origin yok, Referer yok: sessizce gecmemeli.
            self.assertEqual(client.post("/", data=form, follow_redirects=False).status_code, 403)
            # Yabanci Origin reddedilir.
            rejected = client.post("/", data=form, follow_redirects=False, headers={"origin": "https://evil.example"})
            self.assertEqual(rejected.status_code, 403)
            # Ayni kaynakli Referer (Origin gondermeyen istemci) kabul edilir.
            referer = client.post(
                "/", data=form, follow_redirects=False, headers={"referer": "http://localhost/?play=1"}
            )
            self.assertEqual(referer.status_code, 303)
            self.assertEqual(referer.headers["location"], "/?character=saved")
            # Ayni kaynakli Origin kabul edilir (karakter zaten var, kayit korunur).
            same = client.post("/", data=form, follow_redirects=False, headers=ORIGIN)
            self.assertEqual(same.status_code, 303)
            self.assertTrue(same.headers["location"].startswith("/?character="))


if __name__ == "__main__":
    unittest.main()
