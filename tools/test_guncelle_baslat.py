import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from tools import guncelle_baslat as g

NETSTAT = """
  Proto  Yerel Adres          Yabanci Adres        Durum           PID
  TCP    0.0.0.0:8765           0.0.0.0:0              DINLENIYOR      4321
  TCP    [::]:8765              [::]:0                 DINLENIYOR      4321
  TCP    192.168.1.5:50000      192.168.1.9:8765       ESTABLISHED     999
  TCP    0.0.0.0:87650          0.0.0.0:0              LISTENING       555
  TCP    0.0.0.0:445            0.0.0.0:0              LISTENING       4
"""
SS = 'LISTEN 0 100 0.0.0.0:8765 0.0.0.0:* users:(("python",pid=77,fd=5))\nLISTEN 0 1 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=8,fd=3))\n'


class ParseTests(unittest.TestCase):
    def test_netstat_locale_independent(self):
        self.assertEqual(g.parse_netstat(NETSTAT, 8765), [4321])

    def test_ss(self):
        self.assertEqual(g.parse_ss(SS, 8765), [77])
        self.assertEqual(g.parse_ss(SS, 9999), [])

    def test_ownership(self):
        self.assertTrue(
            g.is_vaelthar_server(
                r'"C:\Users\Ömer Çağlar\vaelthar-temiz\.venv\Scripts\python.exe" -B tools\rehearsal_launcher.py'
            )
        )
        self.assertTrue(g.is_vaelthar_server("python room_app.py --port 8765"))
        self.assertFalse(g.is_vaelthar_server("node server.js"))
        self.assertFalse(g.is_vaelthar_server(""))


@unittest.skipIf(os.name == "nt", "POSIX surec testi")
class PortTests(unittest.TestCase):
    def free_port(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def listener(self, port, marker):
        code = (
            "import socket,time;s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);"
            f"s.bind(('0.0.0.0',{port}));s.listen();time.sleep(60)  # {marker}"
        )
        proc = subprocess.Popen([sys.executable, "-c", code])
        for _ in range(50):
            if proc.pid in g.listening_pids(port):
                return proc
            time.sleep(0.1)
        proc.kill()
        self.skipTest("ss ile port gorulemedi")

    def test_kills_vaelthar_holder(self):
        port = self.free_port()
        proc = self.listener(port, "rehearsal_launcher")
        try:
            self.assertTrue(g.free_port(port))
            self.assertIsNotNone(proc.wait(5))
        finally:
            proc.kill()

    def test_refuses_foreign_holder(self):
        port = self.free_port()
        proc = self.listener(port, "baska-program")
        try:
            self.assertFalse(g.free_port(port))
            self.assertIsNone(proc.poll())
        finally:
            proc.kill()
            proc.wait()

    def test_dry_run_keeps_process(self):
        port = self.free_port()
        proc = self.listener(port, "room_app")
        try:
            self.assertTrue(g.free_port(port, dry_run=True))
            self.assertIsNone(proc.poll())
        finally:
            proc.kill()
            proc.wait()


class EnvReportTests(unittest.TestCase):
    def test_no_values_printed(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("GEMINI_API_KEY=SECRET123\nVAELTHAR_FREE_TIER=gemini\n", encoding="utf-8")
            from tools import rehearsal_launcher as launcher

            with (
                mock.patch.object(launcher, "env_files", return_value=[env]),
                mock.patch.dict(os.environ, {}, clear=False),
            ):
                for name in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "VAELTHAR_FREE_TIER"):
                    os.environ.pop(name, None)
                ok, lines = g.env_report()
            self.assertTrue(ok)
            self.assertNotIn("SECRET123", "\n".join(lines))
            self.assertIn("ucretsiz onayli", "\n".join(lines))

    def test_missing_approval_blocks(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("GEMINI_API_KEY=x\n", encoding="utf-8")
            from tools import rehearsal_launcher as launcher

            with mock.patch.object(launcher, "env_files", return_value=[env]):
                for name in ("GEMINI_API_KEY", "VAELTHAR_FREE_TIER"):
                    os.environ.pop(name, None)
                ok, lines = g.env_report()
            self.assertFalse(ok)
            self.assertIn("ONAY YOK", "\n".join(lines))


class GitTests(unittest.TestCase):
    def repo(self, tmp):
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        }

        def sh(*a, cwd):
            subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=env)

        origin, clone = Path(tmp) / "origin", Path(tmp) / "clone"
        origin.mkdir()
        sh("git", "init", "-b", g.BRANCH, cwd=origin)
        (origin / "a.txt").write_text("1")
        sh("git", "add", ".", cwd=origin)
        sh("git", "commit", "-m", "ilk", cwd=origin)
        sh("git", "clone", str(origin), str(clone), cwd=tmp)
        (origin / "a.txt").write_text("2")
        sh("git", "commit", "-am", "ikinci", cwd=origin)
        return origin, clone

    def test_updates_and_blocks_dirty(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(g, "ROOT", Path(tmp) / "clone"):
            self.repo(tmp)
            clone = Path(tmp) / "clone"
            (clone / "a.txt").write_text("yerel")
            self.assertEqual(g.update_code(), (False, False))
            self.assertEqual((clone / "a.txt").read_text(), "yerel")
            subprocess.run(["git", "checkout", "a.txt"], cwd=clone, check=True, capture_output=True)
            (clone / "yeni.txt").write_text("izlenmeyen")  # engellemez
            self.assertEqual(g.update_code(dry_run=True), (True, False))
            self.assertEqual((clone / "a.txt").read_text(), "1")
            self.assertEqual(g.update_code(), (True, False))
            self.assertEqual((clone / "a.txt").read_text(), "2")
            self.assertEqual(g.update_code(), (True, False))

    def test_manifest_only_dirty_restored(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(g, "ROOT", Path(tmp) / "clone"):
            origin, clone = self.repo(tmp)
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@t",
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@t",
            }
            (clone / "MANIFEST.sha256").write_text("v1")
            subprocess.run(["git", "add", "."], cwd=clone, check=True)
            subprocess.run(["git", "commit", "-qm", "manifest"], cwd=clone, check=True, env=env)
            subprocess.run(["git", "push", "-q", "origin", f"HEAD:refs/heads/{g.BRANCH}-x"], cwd=clone, check=True)
            subprocess.run(["git", "reset", "-q", "--hard", "HEAD~1"], cwd=clone, check=True, env=env)
            # origin'e MANIFEST ekle (clone'da yok -> once clone'a cek, sonra bozdur)
            (origin / "MANIFEST.sha256").write_text("v1")
            subprocess.run(["git", "add", "."], cwd=origin, check=True)
            subprocess.run(["git", "commit", "-qm", "m"], cwd=origin, check=True, env=env)
            self.assertEqual(g.update_code(), (True, False))
            (clone / "MANIFEST.sha256").write_text("backup yazdi")
            (origin / "MANIFEST.sha256").write_text("v2")
            subprocess.run(["git", "commit", "-qam", "m2"], cwd=origin, check=True, env=env)
            self.assertEqual(g.update_code(), (True, False))
            self.assertEqual((clone / "MANIFEST.sha256").read_text(), "v2")
            (clone / "MANIFEST.sha256").write_text("backup")
            (clone / "a.txt").write_text("gercek degisiklik")
            self.assertEqual(g.update_code(), (False, False))
            self.assertEqual((clone / "a.txt").read_text(), "gercek degisiklik")


if __name__ == "__main__":
    unittest.main()
