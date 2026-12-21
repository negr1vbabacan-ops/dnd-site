"""NPC demeanour labels: observable bearing only, never a hidden number.

Covers article 9 of the table UI plan against AUTHENTICITY D01-D30: the label
carries no score, appears only after an event the player could witness, and
never guesses a state for an NPC with no history.
"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from eval_adapter import check_projection_visibility
from rules_room import NPC_STATES

from game_store import GameStore
from room_app import scene_for


class NpcMoodTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "mood.sqlite"
        self.store = GameStore(self.path, roll_d20=lambda: 17)
        self.scene = scene_for("alley")

    def _states(self, player="onur"):
        return GameStore(self.path).rules.projection(self.scene, player)["npcs"]

    def test_npc_without_history_carries_no_label(self):
        self.assertEqual(self._states(), [])

    def test_witnessed_event_becomes_observable_bearing(self):
        self.store.memory.relationship(self.scene, "helped", "companion_darius", "onur",
                                       "trust", "Yaralandığında omuz verdi.", audience=("onur",))
        self.assertEqual(self._states(), [{"id": "companion_darius", "state": "ısınmış"}])

    def test_latest_change_wins(self):
        for key, change in (("first", "strain"), ("second", "repair")):
            self.store.memory.relationship(self.scene, key, "companion_darius", "onur",
                                           change, key, audience=("onur",))
        self.assertEqual(self._states(), [{"id": "companion_darius", "state": "yumuşamış"}])

    def test_label_is_text_and_carries_no_number(self):
        self.store.memory.relationship(self.scene, "strain", "companion_darius", "onur",
                                       "strain", "Oyuncu ona saldırdı.", audience=("onur",))
        for entry in self._states():
            self.assertEqual(set(entry), {"id", "state"})
            self.assertTrue(all(isinstance(value, str) for value in entry.values()))
            self.assertIn(entry["state"], NPC_STATES.values())

    def test_unwitnessed_event_stays_hidden(self):
        # audience excludes this player: somebody else saw it, so it is not ours to show.
        self.store.memory.relationship(self.scene, "private", "companion_darius", "guest",
                                       "strain", "Yalnız kaldığında konuştu.", audience=("guest",))
        self.assertEqual(self._states("onur"), [])

    def test_other_campaign_does_not_leak(self):
        self.store.memory.relationship(self.scene, "helped", "companion_darius", "onur",
                                       "trust", "Yaralandığında omuz verdi.", audience=("onur",))
        other = self.scene._replace(campaign_id="other")
        self.assertEqual(GameStore(self.path).rules.projection(other, "onur")["npcs"], [])

    def test_projection_still_passes_leak_guard(self):
        self.store.memory.relationship(self.scene, "strain", "companion_darius", "onur",
                                       "strain", "Oyuncu ona saldırdı.", audience=("onur",))
        projection = GameStore(self.path).rules.projection(self.scene, "onur")
        self.assertEqual(check_projection_visibility(projection), [])
        self.assertNotIn("beliefs", projection)
        self.assertNotIn("notes", projection)


if __name__ == "__main__":
    unittest.main()
