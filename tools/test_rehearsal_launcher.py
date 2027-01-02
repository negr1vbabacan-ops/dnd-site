import json
import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from tools.rehearsal_launcher import (
    detect_remote_ip,
    ensure_tls,
    open_when_ready,
    read_session,
    session_log,
    watched_scene,
)


class RehearsalTests(unittest.TestCase):
    def test_reuse_and_ca_rotation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            public = root / "public.cer"
            server = root / "server.pem"

            def prepare():
                ensure_tls("192.168.1.22", root, public)
                cert = x509.load_pem_x509_certificate(server.read_bytes())
                ca = x509.load_der_x509_certificate(public.read_bytes())
                cert.verify_directly_issued_by(ca)
                self.assertEqual(ca.public_bytes(Encoding.PEM), (root / "ca.pem").read_bytes())
                return cert

            first = prepare()
            public.write_bytes(b"stale")
            self.assertEqual(first, prepare())
            (root / "ca-key.pem").unlink()
            self.assertNotEqual(first, prepare())

    def test_a_remote_friend_gets_the_same_certificate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            server = root / "server.pem"
            ensure_tls("192.168.1.22", root, root / "public.cer")
            alone = server.read_bytes()
            ensure_tls("192.168.1.22", root, root / "public.cer", remote="100.101.102.103")
            cert = x509.load_pem_x509_certificate(server.read_bytes())
            names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            self.assertNotEqual(alone, server.read_bytes())
            self.assertEqual(
                {"192.168.1.22", "100.101.102.103"}, {str(ip) for ip in names.get_values_for_type(x509.IPAddress)}
            )

    def test_only_a_tailscale_address_counts_as_remote(self):
        for found, expected in (("100.101.102.103", "100.101.102.103"), ("192.168.1.22", None), ("100.20.1.1", None)):
            with unittest.mock.patch("socket.socket") as sock:
                sock.return_value.__enter__.return_value.getsockname.return_value = (found, 1)
                self.assertEqual(expected, detect_remote_ip())

    def test_launcher_prints_public_instructions_without_join_secrets(self):
        import subprocess
        import sys

        code = """
from pathlib import Path
import tempfile
import sys
from unittest.mock import patch
import tools.rehearsal_launcher as r
sys.path.insert(0, str(r.PROJECT))
import room_app
room_app.load_local_env = lambda path: []
with tempfile.TemporaryDirectory() as tmp:
    r.TLS_DIR = Path(tmp)
    r.PUBLIC_CA = Path(tmp) / "public.cer"
    r.LOG_DIR = Path(tmp) / "logs"
    r.SAVE_DB = Path(tmp) / "save" / "oyun.sqlite"
    r.detect_lan_ip = lambda: "192.168.1.22"
    r.detect_remote_ip = lambda: None
    r.env_files = lambda: []  # bilgisayardaki gerçek .env okunmaz
    with patch.dict(r.os.environ, {"VAELTHAR_FREE_TIER": ""}), patch.object(r, 'load_gemini_key', return_value='fake-key'), patch('uvicorn.Server.run') as run:
        try:
            r.serve()
        except SystemExit as exc:
            assert 'BLOCKED' in str(exc)
        else:
            raise AssertionError("Unconfirmed account allowed")
        run.assert_not_called()
        r.os.environ["VAELTHAR_FREE_TIER"] = "gemini"
        r.os.environ["FISH_AUDIO_FREE_CONFIRMED"] = "yes"
        r.os.environ["FISH_AUDIO_API_KEY"] = "fake-fish"
        r.serve()
        assert r.os.environ.get("FISH_AUDIO_API_KEY") == "fake-fish"
        run.assert_called_once()
        r.os.environ["FISH_AUDIO_FREE_CONFIRMED"] = "no"
        r.serve()
        assert not r.os.environ.get("FISH_AUDIO_API_KEY")
        log = r.LOG_DIR / "events.jsonl"
        rows = [__import__("json").loads(line) for line in log.read_text("utf-8").splitlines()]
        starts = [row for row in rows if row["name"] == "session-start"]
        assert len(starts) == 2 and starts[0]["session"] != starts[1]["session"], rows
        assert all(row["mode"] == "playtest" for row in starts)
        assert sum(row["name"] == "session-end" for row in rows) == 2
        assert not list(Path(tmp).glob("events-*.jsonl"))
"""
        output = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1])
        self.assertIn(b"PC ve 2. cihaz: https://", output)
        self.assertIn(b"public.cer", output)
        self.assertNotIn(b"fake-key", output)
        self.assertNotIn(b"fake-fish", output)
        self.assertNotIn(b"Onur:", output)


class BrowserTests(unittest.TestCase):
    def test_the_game_opens_at_todays_address_once_the_server_listens(self):
        with unittest.mock.patch("webbrowser.open") as opened:
            open_when_ready(unittest.mock.Mock(started=True), "https://10.0.0.7:8765/")
        opened.assert_called_once_with("https://10.0.0.7:8765/")

    def test_a_server_that_never_starts_opens_nothing(self):
        with unittest.mock.patch("webbrowser.open") as opened:
            open_when_ready(unittest.mock.Mock(started=False, should_exit=True), "https://10.0.0.7:8765/")
        opened.assert_not_called()


class CheckTests(unittest.TestCase):
    def test_the_check_leaves_no_line_in_the_session_transcript(self):
        import subprocess
        import sys

        code = """
import sys
from unittest.mock import patch
import tools.rehearsal_launcher as r
r.detect_lan_ip = lambda: "192.168.1.22"
r.detect_remote_ip = lambda: None
sys.path.insert(0, str(r.PROJECT))
import room_app
inherited = {key: "fake-key" for key in (*r.KEY_NAMES.values(), "FISH_AUDIO_API_KEY")}
def isolated(*, load_env):
    assert not load_env
    assert not any(r.os.environ.get(key) for key in inherited)
    print(*sys.argv, file=sys.__stdout__)
with (
    patch.dict(r.os.environ, inherited),
    patch.object(r, "env_files", side_effect=AssertionError("check must not look up keys")),
    patch.object(room_app, "main", isolated),
):
    r.serve(check=True)
"""
        output = subprocess.check_output([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1])
        self.assertIn(b"--no-transcript", output)


class SavedGameTests(unittest.TestCase):
    """Sunucu penceresi kapaninca oyun siliniyordu: veritabani gecici klasordeydi."""

    def test_a_table_is_still_there_after_the_server_restarts(self):
        import subprocess
        import sys

        code = """
from pathlib import Path
import tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient
import tools.rehearsal_launcher as r
import sys
sys.path.insert(0, str(r.PROJECT))
import room_app
room_app.load_local_env = lambda path: []
r.env_files = lambda: []
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    r.TLS_DIR = Path(tmp)
    r.PUBLIC_CA = Path(tmp) / "public.cer"
    r.LOG_DIR = Path(tmp) / "logs"
    r.SAVE_DB = Path(tmp) / "save" / "oyun.sqlite"
    r.detect_lan_ip = lambda: "192.168.1.22"
    r.detect_remote_ip = lambda: None
    seen, cookies = [], {}

    def visit(server, *args, **kwargs):
        with TestClient(server.config.app, base_url="https://192.168.1.22:8765") as client:
            client.headers["origin"] = "https://192.168.1.22:8765"
            client.cookies.update(cookies)
            if not cookies:
                assert client.post("/?menu=start", follow_redirects=False).status_code == 303
                cookies.update(client.cookies)
            seen.append(client.get("/api/state").raise_for_status().json()["local_room"])

    with (
        patch.dict(r.os.environ, {"VAELTHAR_FREE_TIER": "gemini"}),
        patch.object(r, "load_gemini_key", return_value="fake-key"),
        patch("uvicorn.Server.run", visit),
    ):
        r.serve()
        assert not list(r.SAVE_DB.parent.glob("yedekler/*.sqlite"))
        r.serve()
    assert seen[0] and seen[0] == seen[1], seen
    assert len(list(r.SAVE_DB.parent.glob("yedekler/*.sqlite"))) == 1
"""
        subprocess.check_output([sys.executable, "-B", "-c", code], cwd=Path(__file__).resolve().parents[1])

    def test_a_broken_save_is_not_opened_or_replaced(self):
        import sys

        import tools.rehearsal_launcher as r

        with TemporaryDirectory() as tmp, unittest.mock.patch.object(sys, "path", [str(r.PROJECT), *sys.path]):
            save = Path(tmp) / "oyun.sqlite"
            save.write_bytes(b"bozuk kayit")
            with self.assertRaises(SystemExit):
                r.open_save(save)
            self.assertEqual(save.read_bytes(), b"bozuk kayit")


class MeasurementLogTests(unittest.TestCase):
    def test_server_pattern_is_scene_agnostic(self):
        for path, scene in [
            ("/api/scenes/alley/table", "alley"),
            ("/api/scenes/karanlik_gecit/voice-floor", "karanlik_gecit"),
            ("/api/scenes/magara-devri/narration/12.wav", "magara-devri"),
        ]:
            self.assertEqual(watched_scene(path), scene)
        for path in [
            "/api/scenes/alley/memory",
            "/api/scenes//table",
            "/api/scenes/a/b/table",
            "/api/scenes/alley/narration/x.wav",
            "/api/state",
        ]:
            self.assertIsNone(watched_scene(path))

    @unittest.mock.patch("tools.rehearsal_launcher.os.getpid", return_value=1234)
    @unittest.mock.patch("tools.rehearsal_launcher.datetime")
    def test_log_appends_with_session_separators(self, clock, _pid):
        from datetime import UTC, datetime

        clock.now.return_value = datetime(2026, 12, 31, 12, 0, 0, 123456, tzinfo=UTC)
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "kalici"
            with session_log(root, mode="playtest") as (path, first, record):
                record(layer="server", scene="alley", path="/api/scenes/alley/table")
            with session_log(root, mode="playtest") as (same, second, record):
                record(layer="server", scene="koprubasi", path="/api/scenes/koprubasi/table")
            self.assertEqual(path, same)
            self.assertNotEqual(first, second)
            rows = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
            self.assertEqual(
                [row["name"] if row["layer"] == "session" else row["scene"] for row in rows],
                ["session-start", "alley", "session-end", "session-start", "koprubasi", "session-end"],
            )
            self.assertEqual(
                [row["scene"] for row in read_session(path, second) if row["layer"] == "server"], ["koprubasi"]
            )


class ProviderStatusTests(unittest.TestCase):
    def test_check_line_names_keys_and_attestation_but_never_values(self):
        from unittest.mock import patch

        import tools.rehearsal_launcher as r

        with patch.dict(r.os.environ, {"VAELTHAR_FREE_TIER": "gemini,openrouter"}, clear=True):
            line = r.provider_status({"gemini": "g-secret-value", "groq": "q-secret-value"})
        self.assertIn("GEMINI_API_KEY: tanimli + ucretsiz onayli", line)
        self.assertIn("GROQ_API_KEY: tanimli, VAELTHAR_FREE_TIER onayi yok (kullanilmaz)", line)
        self.assertIn("OPENROUTER_API_KEY: tanimsiz", line)
        self.assertNotIn("secret", line)

    def test_provider_keys_come_from_env_or_private_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        import tools.rehearsal_launcher as r

        with TemporaryDirectory() as tmp:
            private = Path(tmp) / ".env"
            private.write_text('GROQ_API_KEY="q-file"\nOPENROUTER_API_KEY=\n', encoding="utf-8")
            with (
                patch.object(r, "env_files", return_value=[private]),
                patch.dict(r.os.environ, {"GEMINI_API_KEY": "g-env"}, clear=True),
            ):
                self.assertEqual(r.load_provider_keys(), {"gemini": "g-env", "groq": "q-file"})


class FreeTierConfirmationFileTests(unittest.TestCase):
    """Kullanici VAELTHAR_FREE_TIER'i PROJECT/.env'e yazdi ama baslatici yalniz eski ozel dosyaya bakiyordu."""

    def test_env_line_formats_the_user_may_type(self):
        import tools.rehearsal_launcher as r

        for line in (
            "VAELTHAR_FREE_TIER=gemini",
            "VAELTHAR_FREE_TIER = gemini",
            'VAELTHAR_FREE_TIER="gemini"',
            "export VAELTHAR_FREE_TIER=gemini",
            "VAELTHAR_FREE_TIER='gemini'  # ucretsiz hesap",
            "\ufeffVAELTHAR_FREE_TIER=gemini",
            "  VAELTHAR_FREE_TIER=gemini  ",
        ):
            self.assertEqual(r.parse_env_line(line), ("VAELTHAR_FREE_TIER", "gemini"), line)
        for line in ("", "# VAELTHAR_FREE_TIER=gemini", "yorum satiri", "=x"):
            self.assertIsNone(r.parse_env_line(line), line)

    def test_confirmation_in_project_env_unblocks_the_launcher_and_first_file_wins(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        import tools.rehearsal_launcher as r

        with TemporaryDirectory() as tmp:
            project, old = Path(tmp) / "project.env", Path(tmp) / "old.env"
            project.write_text("# yerel\r\nVAELTHAR_FREE_TIER = gemini,groq\r\n", encoding="utf-8")
            old.write_text("GEMINI_API_KEY=g-old\nVAELTHAR_FREE_TIER=openrouter\n", encoding="utf-8")
            with patch.object(r, "env_files", return_value=[project, old]), patch.dict(r.os.environ, {}, clear=True):
                keys = r.load_provider_keys()
                self.assertEqual(keys, {"gemini": "g-old"})
                self.assertEqual(r.os.environ["VAELTHAR_FREE_TIER"], "gemini,groq")
                self.assertEqual(r.provider_status(keys).count("ucretsiz onayli"), 1)

    def test_lock_stays_when_no_file_confirms_and_names_the_fix(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        import tools.rehearsal_launcher as r

        with TemporaryDirectory() as tmp:
            env = Path(tmp) / ".env"
            env.write_text("GEMINI_API_KEY=g-key\n", encoding="utf-8")
            with patch.object(r, "env_files", return_value=[env]), patch.dict(r.os.environ, {}, clear=True):
                keys = r.load_provider_keys()
                from free_tier import confirmed

                self.assertEqual(keys, {"gemini": "g-key"})
                self.assertFalse(confirmed("gemini"))  # kilit kalkmadi: onay yoksa kullanilmaz
