"""İç ses: yalnız sahibine gelir, puanı yetmeyene varlığı bile gitmez, DM sırrı ve DC taşımaz."""

import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import dm_audit
import whispers
from dm_turn import build_turn
from fastapi.testclient import TestClient
from openings import load_openings

from game_store import GameStore
from room_app import create_app, scene_for


def line(number, author, text="…"):
    return {"id": number, "author": author, "text": text}


class WhisperRuleTests(unittest.TestCase):
    ITEM = {"id": "x", "skill": "insight", "dc": 12, "after": 2, "speaker": "selma", "text": "Bakışı kayıyor."}

    def heard(self, score, messages):
        with patch.object(whispers, "load_whispers", return_value={"o": [self.ITEM]}):
            return whispers.heard("o", messages, lambda text: {"selma"} if "Selma" in text else set(), lambda _: score)

    def test_passive_score_decides_and_the_whisper_waits_for_its_line(self):
        story = [line(1, "dm", "Selma"), line(2, "onur"), line(3, "dm", "Yağmur"), line(4, "dm", "Selma")]
        self.assertEqual(self.heard(11, story), [])
        self.assertEqual(self.heard(12, story[:3]), [])
        self.assertEqual(
            self.heard(12, story), [{"id": "x", "after": 4, "skill": "Insight", "text": "Bakışı kayıyor."}]
        )

    def test_every_opening_has_whispers_and_their_speakers_exist(self):
        openings = load_openings()
        self.assertEqual(set(whispers.load_whispers()), set(openings))
        for key, items in whispers.load_whispers().items():
            known = json.dumps(openings[key], ensure_ascii=False)
            self.assertEqual(len({item["id"] for item in items}), len(items))
            for item in items:
                self.assertIn(item["skill"], whispers.LABELS)
                self.assertGreaterEqual(item["after"], 1)
                if item.get("speaker"):
                    self.assertIn(f'"{item["speaker"]}"', known, item["id"])

    def test_repeating_a_whisper_is_caught_until_the_table_has_heard_it(self):
        secret = ["Taştaki ıslak çizgi, suyun bir karış üstünde. Az önce orası da kuruydu."]
        told = "Taştaki ıslak çizgi suyun bir karış üstünde duruyor; az önce orası kuruydu."
        self.assertTrue(whispers.repeats(told, secret))
        self.assertFalse(whispers.repeats("Su yükseliyor, Selma kapağı tutuyor.", secret))
        self.assertFalse(whispers.repeats(told, secret, "Bakın, taştaki ıslak çizgi suyun üstünde! Orası kuruydu!"))
        self.assertFalse(whispers.repeats(told, []))

    def test_the_public_opening_text_never_counts_as_a_leak(self):
        """Sahnenin kendi anlatımı fısıltı sanılsaydı her cevap boşuna yeniden üretilirdi."""
        openings = load_openings()
        for key, items in whispers.load_whispers().items():
            narration = " ".join(value for value in openings[key].values() if isinstance(value, str))
            for item in items:
                self.assertFalse(whispers.repeats(narration, [item["text"]], narration), item["id"])
                self.assertTrue(whispers.repeats(item["text"], [item["text"]]), item["id"])


class WhisperPrivacyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = GameStore(Path(directory.name) / "room.sqlite", roll_d20=lambda: 17)
        self.store = store
        app = create_app(store, {"onur": "alpha-join", "guest": "bravo-join", "dm": "guide-join"})
        self.seats = {}
        for seat, code in (("onur", "alpha-join"), ("guest", "bravo-join"), ("dm", "guide-join")):
            client = TestClient(app, base_url="http://localhost")
            self.addCleanup(client.close)
            client.post("/api/join", json={"code": code}).raise_for_status()
            self.seats[seat] = client

    def test_only_the_seat_whose_passive_score_is_enough_receives_it(self):
        self.seats["dm"].post(
            "/api/scenes/alley/table", json={"text": "Yağmur kapağa vuruyor.", "request_key": "dm-line"}
        ).raise_for_status()
        scores = {"onur": 30, "guest": 5}
        with patch.object(self.store.rules, "passive_score", side_effect=lambda scene, player, skill: scores[player]):
            answers = {seat: client.get("/api/state").text for seat, client in self.seats.items()}
        scene = json.loads(answers["onur"])["scenes"][0]
        self.assertTrue(scene["whispers"])
        self.assertEqual(json.loads(answers["guest"])["scenes"][0]["whispers"], [])
        self.assertNotIn("whispers", json.loads(answers["dm"])["scenes"][0])
        for item in scene["whispers"]:
            self.assertEqual(set(item), {"id", "after", "skill", "text"})
            for other in ("guest", "dm"):
                self.assertNotIn(item["text"], answers[other])
                self.assertNotIn(item["id"], answers[other])

    def test_the_dm_knows_only_the_whispers_of_the_player_who_speaks(self):
        self.seats["dm"].post(
            "/api/scenes/alley/table", json={"text": "Yağmur kapağa vuruyor.", "request_key": "dm-line"}
        ).raise_for_status()
        scores = {"onur": 30, "guest": 5}
        with patch.object(self.store.rules, "passive_score", side_effect=lambda scene, player, skill: scores[player]):
            turns = {seat: build_turn(self.store, scene_for("alley"), seat, "Etrafa bakıyorum.") for seat in scores}
        self.assertTrue(turns["onur"].inner_voice)
        self.assertEqual(turns["guest"].inner_voice, ())
        whisper = turns["onur"].inner_voice[0]
        self.assertIn("whisper_leak", {issue.kind for issue in dm_audit.audit(whisper, turns["onur"])})
        self.assertNotIn("whisper_leak", {issue.kind for issue in dm_audit.audit(whisper, turns["guest"])})

    def test_check_bonus_is_shown_only_to_its_owner_and_never_with_the_difficulty(self):
        self.seats["dm"].post(
            "/api/scenes/alley/rules/offer",
            json={
                "request_key": "offer", "player": "onur", "ability": "wis", "skill": "perception", "dc": 23,
                "proficient": True, "advantage": False, "disadvantage": False,
                "stakes": "Su yükselir.", "success": "Duydun.", "failure": "Duymadın.",
            },
        ).raise_for_status()  # fmt: skip
        own = self.seats["onur"].get("/api/state").json()["scenes"][0]["rules"]
        self.assertEqual([part["label"] for part in own["check_parts"]], ["WIS", "Proficiency"])
        self.assertNotRegex(json.dumps(own), re.compile(r'"dc"|\b23\b'))
        self.assertIsNone(self.seats["guest"].get("/api/state").json()["scenes"][0]["rules"]["check_parts"])


if __name__ == "__main__":
    unittest.main()
