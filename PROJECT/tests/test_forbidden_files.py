import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[2] / "tools" / "check_forbidden_files.py"
_spec = importlib.util.spec_from_file_location("check_forbidden_files", _PATH)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


def test_forbidden_patterns_are_caught():
    bad = [
        "PROJECT/private/draskeld.json",
        ".env",
        "PROJECT/.env.local",
        "game.sqlite",
        "x/rooms.db",
        "rec/oturum.wav",
        "kayit.MP3",
        "certs/server.key",
    ]
    assert [p for p, _ in guard.violations(bad)] == bad


def test_allowed_files_pass():
    ok = [
        ".env.example",
        "PROJECT/.env.example",
        "PROJECT/audio/dm.wav",
        "PROJECT/audio/darius.wav",
        "PROJECT/room.js",
        "docs/privacy.md",
    ]
    assert list(guard.violations(ok)) == []
