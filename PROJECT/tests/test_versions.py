"""Sürüm damgası: ruleset/world/prompt sürümü DM tur kaydına ve kampanya verisine yazılır."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import dm_turn_log
import versions
from dm_turn import Decision

from game_store import GameStore, Scene

SCENE = Scene("vaelthar", "kampanya-1", "s1", "alley")


class FakeTurn:
    class scene:
        session_id = "s1"
        scene_id = "alley"

    message_id = 1
    player = "onur"
    spoken = False


class VersionTests(unittest.TestCase):
    def test_ruleset_version_is_content_derived_and_stable(self):
        first = versions.ruleset_version()
        self.assertRegex(first, r"^srd5\.2\.1-[0-9a-f]{10}$")
        self.assertEqual(first, versions.ruleset_version())

    def test_ruleset_digest_ignores_crlf(self):
        with TemporaryDirectory() as directory:
            lf, crlf = Path(directory, "a.py"), Path(directory, "b.py")
            lf.write_bytes(b"x = 1\ny = 2\n")
            crlf.write_bytes(b"x = 1\r\ny = 2\r\n")
            self.assertEqual(versions._normalized(lf), versions._normalized(crlf))

    def test_world_version_comes_from_pack_and_tolerates_missing_pack(self):
        pack = json.loads(versions.PACK_PATH.read_text(encoding="utf-8"))
        self.assertEqual(versions.world_version(), pack["world_version"])
        with TemporaryDirectory() as directory:
            self.assertIsNone(versions.world_version(Path(directory, "yok.json")))
            broken = Path(directory, "bozuk.json")
            broken.write_text("{", encoding="utf-8")
            self.assertIsNone(versions.world_version(broken))

    def test_stamp_has_the_three_keys(self):
        self.assertEqual(set(versions.stamp()), set(versions.STAMP_KEYS))

    def test_turn_rows_carry_all_three_versions(self):
        with TemporaryDirectory() as directory:
            log = dm_turn_log.TurnLog(Path(directory, "dm_turns.jsonl"))
            recorded = dm_turn_log.record_turns(lambda turn: Decision("Sis."), log, configured="cloud:gemini")
            recorded(FakeTurn)
        [row] = log.rows
        self.assertEqual(row["ruleset_version"], versions.ruleset_version())
        self.assertEqual(row["world_version"], versions.world_version())
        self.assertEqual(len(row["prompt_version"]), 12)

    def test_local_turn_still_records_ruleset_and_world(self):
        log = dm_turn_log.TurnLog(None)
        dm_turn_log.record_turns(lambda turn: Decision("Sis."), log)(FakeTurn)
        [row] = log.rows
        self.assertEqual(row["ruleset_version"], versions.ruleset_version())
        self.assertEqual(row["world_version"], versions.world_version())
        self.assertNotIn("prompt_version", row)


class CampaignStampTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = GameStore(Path(directory.name) / "kampanya.sqlite")

    def create(self, scene=SCENE):
        self.store.create_scene(
            scene,
            visible_to=("onur", "ece"),
            active_player="onur",
            hp=10,
            armor_class=12,
            attack_modifier=2,
            damage_on_hit=3,
        )

    def test_scene_creation_writes_the_stamp_once(self):
        self.create()
        self.store.record_dm_decision(SCENE, "onur", 0, "Sis kalkıyor.", None)
        [stamp] = self.store.version_stamps(SCENE)
        self.assertEqual(stamp["ruleset_version"], versions.ruleset_version())
        self.assertEqual(stamp["world_version"], versions.world_version())
        self.assertEqual(stamp["prompt_version"], versions.prompt_version())

    def test_a_new_version_adds_a_row_and_keeps_the_old_one(self):
        self.create()
        changed = dict(versions.stamp(), world_version="1329KS-yeni")
        with patch.object(versions, "stamp", return_value=changed):
            self.store.record_dm_decision(SCENE, "onur", 0, "Yeni kanon.", None)
        worlds = [row["world_version"] for row in self.store.version_stamps(SCENE)]
        self.assertEqual(worlds, [versions.world_version(), "1329KS-yeni"])

    def test_stamps_are_per_campaign(self):
        self.create()
        other = Scene("vaelthar", "kampanya-2", "s1", "alley")
        self.create(other)
        self.assertEqual(len(self.store.version_stamps(SCENE)), 1)
        self.assertEqual(len(self.store.version_stamps(other)), 1)

    def test_stamp_failure_never_breaks_play(self):
        with patch.object(versions, "stamp", side_effect=sqlite3_error()):
            self.create()
        self.assertEqual(self.store.version_stamps(SCENE), [])


def sqlite3_error():
    import sqlite3

    return sqlite3.OperationalError("disk")


if __name__ == "__main__":
    unittest.main()
