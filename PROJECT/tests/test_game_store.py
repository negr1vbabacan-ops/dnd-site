import json
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from game_store import GameStore, Scene

SCENE = Scene("vaelthar", "ashes", "session-1", "alley")

# Kill the real SQLite writer at the transaction boundary, with an open DB handle.
CRASH_SCRIPT = """
import os
import sqlite3
import sys
from unittest.mock import patch
from game_store import GameStore, Scene

path, phase = sys.argv[1:]
original_connect = sqlite3.connect

class CrashConnection(sqlite3.Connection):
    def commit(self):
        if phase == 'after':
            super().commit()
        os._exit(91)

store = GameStore(path, roll_d20=lambda: 17)
def crashing_connect(*args, **kwargs):
    return original_connect(*args, factory=CrashConnection, **kwargs)

with patch('game_store.sqlite3.connect', crashing_connect):
    store.attack(Scene('vaelthar', 'ashes', 'session-1', 'alley'), 'onur', 'attack')
"""


class GameStoreTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "game.sqlite"
        self.rolls = 0
        self.store = GameStore(self.path, roll_d20=self.roll)
        self.store.create_scene(
            SCENE,
            visible_to=("onur", "guest"),
            active_player="onur",
            hp=8,
            armor_class=15,
            attack_modifier=3,
            damage_on_hit=4,
        )

    def roll(self):
        self.rolls += 1
        return 17

    def test_concurrent_retry_records_exactly_one_roll_and_effect(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: self.store.attack(SCENE, "onur", "same"), range(2)))
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual(self.rolls, 1)
        self.assertEqual(self.store.view(SCENE, "guest")["hp"], 4)
        self.assertEqual(len(self.store.view(SCENE, "guest")["events"]), 1)

    def test_turn_and_scene_visibility(self):
        private = Scene("vaelthar", "ashes", "session-1", "secret")
        self.store.create_scene(
            private,
            visible_to=("onur",),
            active_player="onur",
            hp=8,
            armor_class=15,
            attack_modifier=3,
            damage_on_hit=4,
        )
        with self.assertRaises(PermissionError):
            self.store.attack(SCENE, "guest", "wrong-turn")
        result = self.store.attack(private, "onur", "secret")
        self.assertEqual(result["visible_to_players"], ["onur"])
        for scope, player in (
            (private, "guest"),
            (private._replace(world_id="other"), "onur"),
            (private._replace(session_id="other"), "onur"),
        ):
            with self.subTest(scope=scope, player=player), self.assertRaises(PermissionError):
                self.store.view(scope, player)
        self.assertEqual(self.store.view(SCENE, "guest")["events"], [])
        self.assertEqual(self.store.dm_attack_odds(private).hit, Fraction(9, 20))
        self.assertNotIn("armor_class", self.store.view(private, "onur"))
        self.assertNotIn("probability", result)

    def test_checkpoint_recovery_and_canon(self):
        self.assertTrue(self.store.npc_can_speak(SCENE))
        first = self.store.attack(SCENE, "onur", "first")
        self.store.checkpoint(SCENE)
        second = self.store.attack(SCENE, "onur", "second")
        reopened = GameStore(self.path, roll_d20=self.roll)
        self.assertFalse(reopened.npc_can_speak(SCENE))
        with self.assertRaises(ValueError):
            reopened.attack(SCENE, "onur", "after-death")
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("UPDATE scenes SET hp = 8")
        self.assertEqual(reopened.recover(SCENE), 0)
        self.assertEqual(reopened.view(SCENE, "guest")["hp"], 0)
        self.assertEqual(reopened.view(SCENE, "guest")["events"], [first, second])
        self.assertEqual(reopened.attack(SCENE, "onur", "second"), second)
        self.assertEqual(self.rolls, 2)

    def test_multi_target_checkpoint_and_permission_recovery(self):
        self.store.register_combat_targets(SCENE, {"companion_darius": (12, 14)})
        message = self.store.post_table_message(SCENE, "onur", "intent", "Darius'a saldırıyorum.")
        self.store.record_dm_decision(SCENE, "onur", message["id"], "Darius gard alıyor.", "companion_darius")
        reopened = GameStore(self.path, roll_d20=self.roll)
        self.assertTrue(reopened.attack_approved(SCENE, "onur"))
        with self.assertRaises(PermissionError):
            reopened.attack(SCENE, "guest", "no", require_approval=True)
        result = reopened.attack(SCENE, "onur", "resolution", require_approval=True)
        self.assertEqual(result["target_id"], "companion_darius")
        reopened.checkpoint(SCENE)
        reopened.attack(SCENE, "onur", "bandit")
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("UPDATE combat_targets SET hp = 0")
            db.execute("UPDATE scenes SET hp = 0")
        self.assertEqual(reopened.recover(SCENE), 4)
        self.assertEqual(reopened.combat_status(SCENE, "onur"), {"companion_darius": 8, "opponent_bandit": 4})
        self.assertEqual(reopened.attack(SCENE, "onur", "resolution", require_approval=True), result)
        self.assertEqual(self.rolls, 2)

    def test_legacy_permission_is_migrated_to_original_defender(self):
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("ALTER TABLE attack_permissions DROP COLUMN target_id")
            db.execute("INSERT INTO attack_permissions VALUES (?, ?)", (json.dumps(SCENE), "onur"))
        reopened = GameStore(self.path, roll_d20=self.roll)
        result = reopened.attack(SCENE, "onur", "legacy", require_approval=True)
        self.assertEqual(result["target_id"], "opponent_bandit")

    def test_hard_process_exit_before_and_after_commit(self):
        for phase, expected_hp in (("before", 8), ("after", 4)):
            with self.subTest(phase=phase):
                child = subprocess.run(
                    [sys.executable, "-B", "-c", CRASH_SCRIPT, str(self.path), phase],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(child.returncode, 91, child.stderr)
                reopened = GameStore(self.path, roll_d20=self.roll)
                self.assertEqual(reopened.recover(SCENE), expected_hp)
                self.assertEqual(reopened.view(SCENE, "guest")["hp"], expected_hp)
        result = self.store.attack(SCENE, "onur", "attack")
        self.assertEqual(result["roll"], 17)
        self.assertEqual(self.rolls, 0)

    def test_recovery_rejects_a_missing_mutation(self):
        self.store.attack(SCENE, "onur", "first")
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("DELETE FROM mutations")
        with self.assertRaisesRegex(ValueError, "Incomplete mutation chain"):
            self.store.recover(SCENE)
        self.assertEqual(self.store.view(SCENE, "guest")["hp"], 4)

    def test_miss_is_persisted_without_dealing_damage(self):
        store = GameStore(self.path, roll_d20=lambda: 1)
        result = store.attack(SCENE, "onur", "miss")
        self.assertEqual((result["hit"], result["damage"], result["hp"]), (False, 0, 8))
        self.assertEqual(store.recover(SCENE), 8)


if __name__ == "__main__":
    unittest.main()
