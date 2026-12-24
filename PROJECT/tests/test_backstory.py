"""DX40: DM'in geçmişi oynatma kuralları ve yeni oyuncuya beş kısa soru."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backstory import FIRST_TOUCH, TOUCH_EVERY, harms, scope_for, touch
from cloud_dm import GROQ_PROMPT_CHARS, _groq_messages
from fastapi.testclient import TestClient
from ollama_dm import make_dm
from openings import load_openings

from game_store import GameStore
from room_app import create_app

JOY = {"traits": {"joy": "Kız kardeşim Mira. Benden iyi kürek çeker."}}


class HarmTests(unittest.TestCase):
    def test_finished_harm_to_the_loved_one_is_caught(self):
        for line in (
            "Haberci başını eğiyor. Mira öldü.",
            "Kız kardeşin geçen gece kaçırıldı.",
            "Kardeşinin cesedi kıyıda.",
            '"Mira sana ihanet etti," diyor.',
        ):
            with self.subTest(line):
                self.assertTrue(harms(line, JOY))

    def test_threat_other_people_and_ordinary_lines_pass(self):
        for line in (
            "Mira'yı bulursam öldürürüm, diyor haydut.",
            "Kaptanın kardeşi öldü.",
            "Mira diye biri kürek çekmeyi iyi bilirdi, diyor.",
            "Ne oldu? Mira iyi mi?",
        ):
            with self.subTest(line):
                self.assertFalse(harms(line, JOY))

    def test_what_the_player_already_said_is_not_news(self):
        self.assertFalse(harms("Mira öldü, evet.", JOY, "Mira öldü diye duydum."))

    def test_custom_bond_is_protected_too(self):
        own = {"npc_bond": {"npc": "custom", "name": "Halvard"}}
        self.assertTrue(harms("Halvard'ı öldürdüler.", own))
        self.assertFalse(harms("Halvard öldü.", {}))


class TouchTests(unittest.TestCase):
    OWN = {"hook": "Borcum var.", "traits": {"joy": "Kardeşim Mira.", "unfinished": "Tekneyi bitirmedim."}}

    def test_everyone_gets_a_turn_and_pieces_rotate(self):
        due = [count for count in range(30) if touch(count, self.OWN)]
        self.assertEqual(due, [FIRST_TOUCH + TOUCH_EVERY * n for n in range(4)])
        pieces = [touch(count, self.OWN) for count in due]
        self.assertEqual([p["parca"] for p in pieces[:3]], ["Kardeşim Mira.", "Tekneyi bitirmedim.", "Borcum var."])
        self.assertTrue(pieces[0]["bicim"].startswith("benzeri"))
        self.assertTrue(pieces[1]["bicim"].startswith("izi"))

    def test_closed_subject_is_never_suggested(self):
        self.assertEqual(touch(FIRST_TOUCH, self.OWN, "Kardeşime bir şey olmasın")["parca"], "Tekneyi bitirmedim.")
        self.assertIsNone(touch(FIRST_TOUCH, {}))


class ScopeTests(unittest.TestCase):
    def test_only_present_fields_are_explained(self):
        short = scope_for({"current_character": {"hook": "x"}})
        for absent in ("npc_remembers bir", "between_sessions", "traits.joy", "hands_off", "past_touch"):
            self.assertNotIn(absent, short)
        self.assertIn("secret_pressure_left", short)
        full = scope_for({"current_character": {"traits": {"joy": "a", "hands_off": "b"}}, "npc_remembers": {}})
        for present in ("traits.joy", "traits.hands_off", "npc_remembers bir", "masadan ayrıldı"):
            self.assertIn(present, full)


class TableTests(unittest.TestCase):
    """Gerçek masa, sahte model: istemde ne var, kötü cevap ne oluyor."""

    LINES = ["Etrafıma bakıyorum, ne görüyorum?", "Muhafız, dün gece buradan kim geçti?", "Merdivenden iniyorum."]
    TRAITS = {
        "origin": "Balıkçı köyünden geldim.",
        "joy": "Kız kardeşim Mira.",
        "unfinished": "Komşuya tekne sözüm var.",
        "together": "Yolu o biliyor.",
        "hands_off": "Annem yaşıyor, ona bir şey olmasın.",
    }

    def play(self, opening, narration, lines=LINES, **package):
        seen, replies = [], []

        def chat(payload):
            seen.append(payload["messages"])
            text = narration[min(len(seen), len(narration)) - 1]
            reply = {"narration": text, "intent": "open", "target_id": None, "allow_attack": False}
            return {"message": {"content": json.dumps(reply)}}

        origin = {"origin": "http://localhost"}
        with TemporaryDirectory() as directory, patch("local_rooms.pick_opening", lambda *_: opening):
            store = GameStore(Path(directory) / "room.sqlite")
            app = create_app(store, {"onur": "a", "guest": "b"}, decide=make_dm("mock", chat), adventure=True)
            real, saved = store.characters.dm_context, []

            def context(scene, player, *args, **kwargs):
                if not saved:
                    saved.append(store.characters.save_backstory(scene, player, **package))
                return real(scene, player, *args, **kwargs)

            with (
                patch.object(store.characters, "dm_context", context),
                TestClient(app, base_url="http://localhost") as client,
            ):
                client.post("/?menu=start&seats=2", headers=origin)
                scene = client.get("/api/state").json()["scenes"][0]["id"]
                for index, text in enumerate(lines):
                    body = {"text": text, "request_key": f"k{index}"}
                    replies.append(client.post(f"/api/scenes/{scene}/table", headers=origin, json=body).text)
        return seen, replies

    def test_answers_and_touch_reach_the_model(self):
        opening = load_openings()
        opening = next(iter(opening))
        seen, _ = self.play(opening, ["Taş zemin ıslak."], self.LINES * 2, traits=self.TRAITS)
        contexts = [json.loads(messages[1]["content"]) for messages in seen]
        self.assertEqual(contexts[0]["character_memory"]["current_character"]["traits"], self.TRAITS)
        self.assertIn("traits.hands_off dokunulmazdır", contexts[0]["character_memory_scope"])
        self.assertTrue(any("past_touch" in context["character_memory"] for context in contexts))
        self.assertFalse(all("past_touch" in context["character_memory"] for context in contexts))

    def test_dm_cannot_kill_the_loved_one_offstage(self):
        opening = next(iter(load_openings()))
        bad, good = "Uzaktan bir çan duyuluyor. Mira öldü.", "Uzaktan bir çan duyuluyor."
        seen, replies = self.play(opening, [bad, good], self.LINES[:1], traits=self.TRAITS)
        self.assertEqual(len(seen), 2)
        self.assertIn("sevdiği kişiye", str(seen[1]))
        self.assertNotIn("Mira öldü", replies[0])
        _, replies = self.play(opening, [bad], self.LINES[:1], traits=self.TRAITS)
        self.assertNotIn("Mira öldü", replies[0])

    def test_groq_still_fits_when_every_field_is_full(self):
        story = "Sazlıkta doğdum. " + "Kumaş pazarında uzun uzun oyalandım. " * 150
        traits = {key: "yorgun bir demirci " * 10 for key in ("look", "personality", "ideal", "flaw", *self.TRAITS)}
        hook = "Borcumu almaya geldim. " * 10
        for opening in load_openings():
            with self.subTest(opening):
                seen, _ = self.play(opening, ["Taş zemin ıslak."], story=story, hook=hook, traits=traits)
                self.assertTrue(seen)
                for messages in seen:
                    sent = _groq_messages(messages)
                    self.assertLessEqual(sum(len(item["content"]) for item in sent), GROQ_PROMPT_CHARS)
                    memory = json.loads(sent[1]["content"])["character_memory"]["current_character"]
                    self.assertIn("joy", memory["traits"])
                    self.assertIn("hands_off", memory["traits"])


if __name__ == "__main__":
    unittest.main()
