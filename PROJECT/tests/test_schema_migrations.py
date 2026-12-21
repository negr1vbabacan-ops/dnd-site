"""3.4: şema sürümü ve göç zinciri kampanya verisini korur."""

import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import schema
import session_survey

from game_store import GameStore, Scene

SCENE = Scene("vaelthar", "ashes", "session-1", "alley")

# Sürüm numarasından önceki (user_version = 0) bir dosyanın, sihirbaz ve oturum arası
# sütunları eklenmeden önceki hâli. Satırlar korunmalı, eksik sütunlar eklenmeli.
LEGACY_SQL = """
CREATE TABLE character_backstories (
    world_id TEXT NOT NULL, campaign_id TEXT NOT NULL, seat TEXT NOT NULL,
    hook TEXT, secret TEXT, PRIMARY KEY (world_id, campaign_id, seat)
);
INSERT INTO character_backstories VALUES ('vaelthar', 'ashes', 'onur', 'Kayıp kardeş', 'DM-only');
CREATE TABLE downtime_choices (
    world_id TEXT NOT NULL, campaign_id TEXT NOT NULL, seat TEXT NOT NULL,
    session_ordinal INTEGER NOT NULL, activity TEXT NOT NULL,
    PRIMARY KEY (world_id, campaign_id, seat, session_ordinal)
);
INSERT INTO downtime_choices VALUES ('vaelthar', 'ashes', 'onur', 1, 'carousing');
CREATE TABLE rules_characters (
 world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, data TEXT NOT NULL,
 PRIMARY KEY(world,campaign,player)
);
INSERT INTO rules_characters VALUES ('vaelthar', 'ashes', 'onur', '{"name": "Draskeld"}');
"""


def _columns(path, table):
    with closing(sqlite3.connect(path)) as db:
        return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}


def _version(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


class SchemaMigrationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.path = self.dir / "campaign.sqlite"

    def test_new_file_is_stamped_with_current_version(self):
        store = GameStore(self.path)
        self.assertEqual(_version(self.path), schema.SCHEMA_VERSION)
        self.assertEqual(store.schema_versions, (0, schema.SCHEMA_VERSION))
        with closing(sqlite3.connect(self.path)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        # Anket JSONL'dedir; oturum arası, sihirbaz, Session 0 ve lobi tabloları dosyada.
        for table in (
            "downtime_choices",
            "character_backstories",
            "rules_characters",
            "rules_score_rolls",
            "decisions",
            "table_lobby",
            "local_room_members",
        ):
            self.assertIn(table, tables)

    def test_legacy_unversioned_file_keeps_rows_and_gains_columns(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(LEGACY_SQL)
        GameStore(self.path)
        self.assertEqual(_version(self.path), schema.SCHEMA_VERSION)
        self.assertTrue({"story", "traits", "npc_bond_name"} <= _columns(self.path, "character_backstories"))
        self.assertTrue({"detail", "narrated"} <= _columns(self.path, "downtime_choices"))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute("SELECT hook, secret FROM character_backstories").fetchall(), [("Kayıp kardeş", "DM-only")]
            )
            self.assertEqual(
                db.execute("SELECT activity, narrated FROM downtime_choices").fetchall(), [("carousing", 0)]
            )
            self.assertEqual(
                json.loads(db.execute("SELECT data FROM rules_characters").fetchone()[0]), {"name": "Draskeld"}
            )
        # Hiçbir yedek alınmadı: sürümsüz dosyada taban adımı yalnız ekler.
        self.assertFalse((self.dir / schema.BACKUP_DIR_NAME).exists())

    def test_reopening_is_a_no_op_and_keeps_game_state(self):
        store = GameStore(self.path, roll_d20=lambda: 17)
        store.create_scene(
            SCENE,
            visible_to=("onur", "guest"),
            active_player="onur",
            hp=8,
            armor_class=15,
            attack_modifier=3,
            damage_on_hit=4,
        )
        store.attack(SCENE, "onur", "first")
        again = GameStore(self.path)
        self.assertEqual(again.schema_versions, (schema.SCHEMA_VERSION, schema.SCHEMA_VERSION))
        self.assertEqual(again.view(SCENE, "guest")["hp"], 4)

    def test_newer_file_is_refused_without_writing(self):
        GameStore(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(f"PRAGMA user_version = {schema.SCHEMA_VERSION + 1}")
            db.commit()
        with self.assertRaises(schema.SchemaTooNew):
            GameStore(self.path)
        self.assertEqual(_version(self.path), schema.SCHEMA_VERSION + 1)

    def test_versioned_upgrade_backs_up_first_and_runs_in_order(self):
        GameStore(self.path)
        calls = []

        def v2(db):
            calls.append(2)
            db.execute("ALTER TABLE downtime_choices ADD COLUMN v2_note TEXT")

        def v3(db):
            calls.append(3)

        base = schema.SCHEMA_VERSION
        steps = [*schema.MIGRATIONS, v2, v3]
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            self.assertEqual(schema.migrate(db, path=self.path, migrations=steps), (base, base + 2))
        self.assertEqual(calls, [2, 3])
        self.assertEqual(_version(self.path), base + 2)
        self.assertIn("v2_note", _columns(self.path, "downtime_choices"))
        backups = list((self.dir / schema.BACKUP_DIR_NAME).glob("*.sqlite"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(_version(backups[0]), base)
        self.assertNotIn("v2_note", _columns(backups[0], "downtime_choices"))

    def test_failed_step_rolls_back_schema_and_version(self):
        GameStore(self.path)

        def v2(db):
            db.execute("ALTER TABLE downtime_choices ADD COLUMN half_done TEXT")
            raise RuntimeError("göç yarıda kaldı")

        with closing(sqlite3.connect(self.path, isolation_level=None)) as db, self.assertRaises(RuntimeError):
            schema.migrate(db, path=self.path, migrations=[*schema.MIGRATIONS, v2])
        self.assertEqual(_version(self.path), schema.SCHEMA_VERSION)
        self.assertNotIn("half_done", _columns(self.path, "downtime_choices"))


class SurveyFormatTests(unittest.TestCase):
    def test_rows_carry_format_and_unknown_formats_are_skipped(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "surveys.jsonl"
            log = session_survey.SurveyLog(path)
            answer = {"scores": {key: 4 for key in session_survey.KEYS}, "come_back": "yes"}
            row = log.submit(run="r", room="m", session="s1", seat="onur", name=None, answer=answer, ending=True)
            self.assertEqual(row["format"], session_survey.ROW_FORMAT)
            legacy = {key: value for key, value in row.items() if key != "format"} | {"seat": "guest"}
            future = row | {"seat": "x", "format": session_survey.ROW_FORMAT + 1}
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(legacy) + "\n" + json.dumps(future) + "\n")
            self.assertEqual([r["seat"] for r in log.rows()], ["onur", "guest"])


if __name__ == "__main__":
    unittest.main()
