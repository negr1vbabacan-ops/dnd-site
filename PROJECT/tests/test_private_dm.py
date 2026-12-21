"""Private scene ("ÖZEL SAHNE · YALNIZ SEN") must be answered by the DM model.

Measured on the live table: the spoken line "beni duyuyorsan merhaba de" produced
three byte-identical DM rows ("Köşedeki fener kısık yanıyor…"). The message was not
lost and not off-table — `decide()` returned `local_dm(turn)` for every scene that was
not the alley before the model was ever called, so the table saw a scene description
instead of an answer. These tests pin the model path for the private scene and the
honest `dm_note` the table now gets when a canned line is used instead.
"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dm_turn import Decision, TurnContext, local_dm
from fastapi.testclient import TestClient
from ollama_dm import PRIVATE_NOTE, make_dm

from game_store import GameStore, Scene
from room_app import create_app

SECRET = "/api/scenes/secret"


def turn(action="beni duyuyorsan merhaba de", scene_id="secret"):
    return TurnContext(
        "?",
        Scene("vaelthar", "kullerin-mirasi", "masa-denemesi", scene_id),
        action,
        False,
        None,
        (),
        spoken=True,
        player="onur",
    )


class PrivateSceneDecisionTests(unittest.TestCase):
    def test_private_scene_reaches_the_model_with_a_private_brief(self):
        seen = {}

        def chat(payload):
            seen["system"] = payload["messages"][0]["content"]
            seen["context"] = json.loads(payload["messages"][1]["content"])
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "narration": "Evet, seni duyuyorum. Fener kısık, masa boş.",
                            "intent": "out_of_character",
                            "target_id": None,
                            "allow_attack": False,
                        }
                    )
                }
            }

        decision = make_dm("fixture", chat)(turn())
        self.assertEqual(decision.narration, "Evet, seni duyuyorum. Fener kısık, masa boş.")
        self.assertFalse(getattr(decision, "fallback", False))
        # The alley passage note used to be sent here, so the DM described a cave door.
        self.assertIn(PRIVATE_NOTE, seen["system"])
        self.assertIn("scene_scope", seen["context"])
        self.assertIn("Özel sahne", seen["context"]["scene_scope"])

    def test_an_unknown_scene_still_uses_the_canned_line_but_says_so(self):
        decide = make_dm("fixture", lambda _payload: self.fail("the model must not be called"))
        decision = decide(turn(scene_id="corridor"))
        self.assertEqual(decision.narration, local_dm(turn(scene_id="corridor")).narration)
        self.assertTrue(getattr(decision, "fallback", False))


class FallbackNoteTests(unittest.TestCase):
    def room(self, tmp, decide):
        return create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=decide)

    def test_a_canned_reply_is_reported_on_the_turn_status(self):
        with TemporaryDirectory() as tmp:
            with TestClient(
                self.room(tmp, lambda _turn: Decision("Fener kısık.", fallback=True)), base_url="http://localhost"
            ) as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                body = client.post(
                    SECRET + "/table",
                    json={
                        "text": "beni duyuyorsan merhaba de",
                        "spoken": True,
                        "request_key": "p-1",
                    },
                ).json()
                self.assertEqual(body["dm_note"], "Yerel DM yedeği: bu yanıt modelden gelmedi.")

    def test_a_verbatim_repeat_is_reported_instead_of_looking_answered(self):
        with TemporaryDirectory() as tmp:
            with TestClient(
                self.room(tmp, lambda _turn: Decision("Köşedeki fener kısık yanıyor.")), base_url="http://localhost"
            ) as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                first = client.post(
                    SECRET + "/table",
                    json={
                        "text": "beni duyuyorsan merhaba de",
                        "spoken": True,
                        "request_key": "p-2",
                    },
                ).json()
                self.assertNotIn("dm_note", first)
                second = client.post(
                    SECRET + "/table",
                    json={
                        "text": "duyuyor musun",
                        "spoken": True,
                        "request_key": "p-3",
                    },
                ).json()
                self.assertEqual(second["dm_note"], "DM önceki cümlesini aynen tekrarladı; model yanıtı gelmedi.")

    def test_a_real_model_answer_carries_no_note(self):
        with TemporaryDirectory() as tmp:
            with TestClient(
                self.room(tmp, lambda _turn: Decision("Seni duyuyorum.")), base_url="http://localhost"
            ) as client:
                client.post("/api/join", json={"code": "lead"}).raise_for_status()
                body = client.post(
                    SECRET + "/table",
                    json={
                        "text": "beni duyuyorsan merhaba de",
                        "spoken": True,
                        "request_key": "p-4",
                    },
                ).json()
                self.assertNotIn("dm_note", body)


if __name__ == "__main__":
    unittest.main()
