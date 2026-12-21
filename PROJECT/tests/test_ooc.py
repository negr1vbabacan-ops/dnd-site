"""Off-table ("masa dışı" / OOC) isolation.

The story box, the story history and the DM's own context are in-fiction surfaces.
An off-table line must reach exactly one place: the OOC channel. Before the channel
column existed, a *spoken* off-table line was stored as an ordinary action, so the DM
read it as table talk and answered it in character.
"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dm_turn import Decision
from fastapi.testclient import TestClient

from game_store import GameStore, Scene
from room_app import create_app

BASE = "/api/scenes/alley"
OOC_LINE = "Sesim sana geliyor mu?"


class OocIsolationTests(unittest.TestCase):
    def room(self, tmp, decide):
        return create_app(GameStore(Path(tmp) / "room.db"), {"onur": "lead", "guest": "side"}, decide=decide)

    def join(self, client, code):
        client.post("/api/join", json={"code": code}).raise_for_status()

    def test_an_off_table_line_never_reaches_the_story_or_the_dm(self):
        seen = []

        def decide(turn):
            seen.append((turn.action, turn.recent_dialogue))
            return Decision("Yağmur yağıyor.")

        with TemporaryDirectory() as tmp:
            app = self.room(tmp, decide)
            with TestClient(app, base_url="http://localhost") as client:
                self.join(client, "lead")
                outside = client.post(
                    BASE + "/table",
                    json={
                        "text": OOC_LINE,
                        "spoken": True,
                        "channel": "table",
                        "request_key": "ooc-1",
                    },
                )
                self.assertEqual(outside.status_code, 200)
                body = outside.json()
                self.assertTrue(body["outside"])
                self.assertEqual(body["kind"], "action")
                # Masa dışı satır DM'e ulaşır ama yalnız masa dışı yanıt için (oyun içi talimat değil).
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0][0], OOC_LINE)

                scene = client.get("/api/state").json()["scenes"][0]
                self.assertEqual(scene["ooc"][0]["text"], OOC_LINE)
                # DM'in yanıtı da masa dışı kanalda kalır, hikâye kutusuna girmez.
                self.assertEqual(scene["ooc"][1]["text"], "Yağmur yağıyor.")
                self.assertNotIn(OOC_LINE, [message["text"] for message in scene["messages"]])
                self.assertNotIn("Yağmur yağıyor.", [message["text"] for message in scene["messages"]])

                # The next in-character turn must not see the off-table line either.
                client.post(
                    BASE + "/table",
                    json={
                        "text": "Feneri kaldırıyorum.",
                        "request_key": "turn-1",
                    },
                ).raise_for_status()
                self.assertEqual(len(seen), 2)
                history = [text for _, text in seen[1][1]]
                self.assertNotIn(OOC_LINE, history)
                self.assertIn("Feneri kaldırıyorum.", seen[1][0])

    def test_a_typed_off_table_line_is_stored_without_the_legacy_prefix(self):
        with TemporaryDirectory() as tmp:
            with TestClient(
                self.room(tmp, lambda turn: Decision("Yağmur yağıyor.")), base_url="http://localhost"
            ) as client:
                self.join(client, "lead")
                body = client.post(
                    BASE + "/table",
                    json={
                        "text": "OOC: kısa geçer misin?",
                        "channel": "table",
                        "request_key": "ooc-2",
                    },
                ).json()
                self.assertTrue(body["outside"])
                self.assertEqual(body["text"], "kısa geçer misin?")
                scene = client.get("/api/state").json()["scenes"][0]
                self.assertEqual(
                    [message["text"] for message in scene["ooc"]], ["kısa geçer misin?", "Yağmur yağıyor."]
                )
                self.assertFalse(any(m["text"].startswith("OOC") for m in scene["messages"]))

    def test_the_store_keeps_the_channel_and_rejects_an_unknown_one(self):
        with TemporaryDirectory() as tmp:
            store = GameStore(Path(tmp) / "room.db")
            scene = Scene("w", "c", "s", "alley")
            store.create_scene(
                scene,
                visible_to=("onur",),
                active_player="onur",
                hp=6,
                armor_class=15,
                attack_modifier=3,
                damage_on_hit=4,
            )
            store.post_table_message(scene, "onur", "k1", "Masa dışı.", channel="table")
            store.post_table_message(scene, "onur", "k2", "Oyun içi.")
            channels = [(row["text"], row["channel"]) for row in store.table_messages(scene, "onur")]
            self.assertEqual(channels, [("Masa dışı.", "table"), ("Oyun içi.", "character")])
            with self.assertRaises(ValueError):
                store.post_table_message(scene, "onur", "k3", "x", channel="shout")
