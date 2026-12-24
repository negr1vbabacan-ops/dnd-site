"""rollback: göç öncesi yedekten geri alma, ileri alma ve tam prova."""

import shutil
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import rollback

ROOT = Path(__file__).resolve().parent.parent


def tree(destination: Path, *, with_v2: bool) -> Path:
    """PROJECT'in .py dosyalarından (ve onların açılışta okuduğu metin dosyasından) bir kod ağacı; ``with_v2=False`` v2 göçünü çıkarır (eski sürüm)."""
    project = destination / "PROJECT"
    project.mkdir(parents=True)
    for source in (ROOT / "PROJECT").glob("*.py"):
        shutil.copy2(source, project / source.name)
    texts = Path("WORLDS", "vaelthar")
    (project / texts).mkdir(parents=True)
    for name in ("OPENINGS.json", "CHAPTERS.json", "JOURNEY.json", "VISIONS.json"):
        shutil.copy2(ROOT / "PROJECT" / texts / name, project / texts / name)
    if not with_v2:
        path = project / "schema.py"
        text = path.read_text(encoding="utf-8")
        assert "    _v2_version_stamps,\n" in text
        text = (
            text.replace("    _v2_version_stamps,\n", "")
            .replace("    _v3_goods,\n", "")
            .replace("    _v4_room_worlds,\n", "")
            .replace("    _v5_story_after,\n", "")
        )
        path.write_text(text, encoding="utf-8")
        # Eski sürümde yolun devamı da yoktu; bölüm tablosunu yalnız yeni kod okur.
        (project / texts / "JOURNEY.json").write_text("{}", encoding="utf-8")
    return destination


class RehearsalTests(unittest.TestCase):
    def test_full_rehearsal_passes_between_v1_and_v2_code(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            report = rollback.rehearse(
                tree(base / "eski", with_v2=False), tree(base / "yeni", with_v2=True), base / "calisma"
            )
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["steps"]), 6)

    def test_rehearsal_fails_loudly_when_nothing_migrates(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            same = tree(base / "ayni", with_v2=True)
            report = rollback.rehearse(same, same, base / "calisma")
        self.assertFalse(report["ok"])
        self.assertFalse(report["steps"][-1]["ok"])


class RestoreDbTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.db = self.dir / "k.sqlite"
        self.backup = self.dir / "yedek.sqlite"
        for path, value in ((self.db, "yeni"), (self.backup, "eski")):
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE t(v TEXT)")
                db.execute("INSERT INTO t VALUES (?)", (value,))
                db.commit()

    def value(self, path):
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT v FROM t").fetchone()[0]

    def test_plan_changes_nothing(self):
        plan = rollback.restore_db(self.db, self.backup)
        self.assertFalse(plan["applied"])
        self.assertEqual(self.value(self.db), "yeni")

    def test_apply_restores_and_keeps_a_safety_copy(self):
        plan = rollback.restore_db(self.db, self.backup, apply=True)
        self.assertEqual(self.value(self.db), "eski")
        self.assertEqual(self.value(plan["safety_copy"]), "yeni")
        self.assertEqual(self.value(self.backup), "eski")

    def test_without_any_backup_it_refuses(self):
        with self.assertRaises(rollback.RollbackError):
            rollback.restore_db(self.db)

    def test_corrupt_backup_is_refused_and_db_untouched(self):
        self.backup.write_bytes(b"bozuk")
        with self.assertRaises(rollback.RollbackError):
            rollback.restore_db(self.db, self.backup, apply=True)
        self.assertEqual(self.value(self.db), "yeni")


if __name__ == "__main__":
    unittest.main()
