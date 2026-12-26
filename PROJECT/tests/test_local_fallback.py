"""Bütün ücretsiz sağlayıcılar susunca masa durmaz: yerel anlatıcı turu sürdürür."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from ollama_dm import ModelUnavailable, ProviderUnavailable

from game_store import GameStore
from room_app import create_app


class LocalFallbackTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.error = ProviderUnavailable("RAW", status=429, attempts=5, lasting=True)
        self.calls = 0
        app = create_app(
            GameStore(Path(directory.name) / "room.sqlite"), {"onur": "lead", "guest": "peer"}, decide=self.decide
        )
        self.client = TestClient(app, base_url="http://localhost")
        self.client.post("/api/join", json={"code": "lead"}).raise_for_status()

    def decide(self, _turn):
        self.calls += 1
        raise self.error

    def say(self, text, key):
        return self.client.post("/api/scenes/alley/table", json={"text": text, "request_key": key})

    def messages(self):
        return self.client.get("/api/state").json()["scenes"][0]["messages"]

    def test_a_lasting_outage_is_answered_at_once_and_labelled(self):
        reply = self.say("Etrafa bakıyorum.", "f1")
        self.assertEqual(reply.status_code, 200)
        self.assertIn("modelden gelmedi", reply.json()["dm_note"])
        self.assertEqual([m["author"] for m in self.messages()], ["onur", "dm"])
        self.assertEqual(self.say("Etrafa bakıyorum.", "f1").status_code, 200)
        self.assertEqual((self.calls, len(self.messages())), (1, 2))  # aynı anahtar ikinci yanıt üretmez

    def test_the_canned_line_does_not_repeat_back_to_back(self):
        for number in range(3):
            self.say("Taşlara dokunuyorum.", f"r{number}").raise_for_status()
        lines = [m["text"] for m in self.messages() if m["author"] == "dm"]
        self.assertEqual(len(set(lines)), 3, lines)

    def test_an_addressed_npc_answers_by_name(self):
        self.say("Selma, beni duyuyor musun?", "n1").raise_for_status()
        self.assertIn("Selma", self.messages()[-1]["text"])

    def test_a_brief_outage_waits_once_then_goes_local(self):
        self.error = ProviderUnavailable("RAW", status=503, attempts=3)
        first = self.say("Çanı çalıyorum.", "b1")
        self.assertEqual((first.status_code, "retry-after" in first.headers), (503, True))
        self.assertEqual(self.say("Çanı çalıyorum.", "b1").status_code, 200)
        self.assertEqual(len(self.messages()), 2)

    def test_a_slow_failure_is_not_waited_for_twice(self):
        self.error = ModelUnavailable("timed out")
        with patch("local_fallback.MAX_FIRST_WAIT_SECONDS", 0.0):
            self.assertEqual(self.say("Etrafa bakıyorum.", "s1").status_code, 200)

    def test_a_bug_in_the_dm_code_does_not_stop_the_table(self):
        self.error = AttributeError("'_Sink' object has no attribute 'extend'")
        first = self.say("Etrafıma bakıyorum.", "c1")
        self.assertEqual(first.status_code, 503)
        self.assertNotIn("_Sink", first.text)
        self.assertEqual(self.say("Etrafıma bakıyorum.", "c1").status_code, 200)
        self.assertEqual([m["author"] for m in self.messages()], ["onur", "dm"])

    def test_an_attack_still_goes_through_the_server_rules(self):
        self.say("Selma'ya saldırıyorum.", "a1").raise_for_status()
        scene = self.client.get("/api/state").json()["scenes"][0]
        self.assertEqual(scene["events"], [])  # anlatıcı isabet ya da hasar yazmaz; zarı oyuncu atar


if __name__ == "__main__":
    unittest.main()
