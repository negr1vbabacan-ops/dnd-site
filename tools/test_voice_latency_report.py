import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_latency_report as report  # noqa: E402

T = 1_766_000_000_000.0


def server(path, start, elapsed, seat=1, method="POST", status=200, **extra):
    return {
        "layer": "server",
        "seat": seat,
        "scene": path.split("/")[3],
        "path": path,
        "method": method,
        "status": status,
        "start_ms": T + start,
        "elapsed_ms": elapsed,
        **extra,
    }


def browser(name, at, seat, ident=None, aligned=True):
    return {
        "layer": "browser",
        "seat": seat,
        "name": name,
        "id": ident,
        "client_ms": T + at,
        "aligned_ms": T + at if aligned else None,
        "calibration_rtt_ms": 4,
    }


def wrap(session, mode, rows):
    """Launcher bicimi: oturum ayiraclari ve her satirda ``session`` alani."""
    start = {"layer": "session", "name": "session-start", "wall_ms": T, "mode": mode, "origin": "https://x"}
    end = {"layer": "session", "name": "session-end", "wall_ms": T + 1}
    return [dict(row, session=session) for row in [start, *rows, end]]


SESSION = [
    browser("mic-final", -100, 1),
    server("/api/scenes/alley/table", 0, 900, seat=1, entry_id=10),
    server("/api/scenes/alley/narration/11.wav", 950, 600, seat=1, method="GET", provider="charon", part=0),
    browser("playing", 1700, 1, 11),
    browser("playing", 1850, 2, 11),
    browser("mic-click", 3000, 2),
    server("/api/scenes/alley/voice-floor", 3100, 20, seat=2),
    browser("pause-call", 3050, 2, 11),
    browser("floor-pause", 3320, 1, 11),
    browser("play-blocked", 4000, 2, 11),
    browser("ready", 0, 3, aligned=False),
]


class VoiceLatencyReportTest(unittest.TestCase):
    def test_first_audio_is_measured_from_mic_final_for_each_listener(self):
        data = report.report(SESSION)
        turn = data["first_audio"]["turns"][0]
        self.assertEqual(turn["dm_id"], 11)
        self.assertEqual(turn["from"], "mic-final")
        self.assertEqual(turn["listeners"], [{"seat": 1, "ms": 1800}, {"seat": 2, "ms": 1950}])
        self.assertEqual(turn["synth_ms"], 600)
        self.assertEqual(data["first_audio"]["verdict"], "HEDEF KARŞILANDI")

    def test_remote_interrupt_counts_only_other_seats(self):
        floor = report.report(SESSION)["remote_interrupt"]["floors"][0]
        self.assertEqual(floor["remote"], [{"seat": 1, "ms": 220}])
        self.assertEqual(floor["local_pause_ms"], 50)
        self.assertEqual(floor["trigger_to_request_ms"], 100)

    def test_flags_and_uncalibrated_events(self):
        data = report.report(SESSION)
        self.assertEqual(data["blocked_autoplay"], 1)
        self.assertEqual(data["uncalibrated_browser_events"], 1)

    def test_missing_reply_and_slow_interrupt_verdicts(self):
        rows = [
            server("/api/scenes/alley/table", 0, 900, entry_id=20),
            browser("playing", 500, 1, 7),
            server("/api/scenes/alley/voice-floor", 1000, 15, seat=2),
            browser("floor-pause", 1600, 1, 7),
        ]
        data = report.report(rows)
        self.assertIsNone(data["first_audio"]["turns"][0]["dm_id"])
        self.assertEqual(data["first_audio"]["verdict"], "VERİ YOK")
        self.assertEqual(data["remote_interrupt"]["verdict"], "HEDEF KARŞILANMADI")

    def test_early_acceptance_band(self):
        rows = [server("/api/scenes/alley/table", 0, 3000, entry_id=1), browser("playing", 4000, 1, 2)]
        self.assertEqual(report.report(rows)["first_audio"]["verdict"], "ERKEN TEST KABULÜ (hedef değil)")

    def test_cli_reads_log_and_skips_bad_lines(self):
        with tempfile.TemporaryDirectory() as work:
            log = Path(work) / "events-test.jsonl"
            log.write_text("\n".join(json.dumps(row) for row in SESSION) + "\n{bozuk\n", encoding="utf-8")
            self.assertEqual(report.main([str(log), "--json"]), 0)
            self.assertEqual(report.main([str(Path(work) / "yok.jsonl")]), 2)

    def test_default_log_is_persistent_playtest_log(self):
        self.assertEqual(report.LOG_PATH, Path(__file__).resolve().parent.parent / "PLAYTEST_LOGS" / "events.jsonl")

    def test_newest_playtest_session_only_and_check_skipped(self):
        # Eski prova: ayni entry/DM kimlikleri ama cok yavas; yeni oturuma karismamali.
        old = [
            dict(row, start_ms=row["start_ms"] + 9000)
            if row["layer"] == "server"
            else dict(row, aligned_ms=row["aligned_ms"] and row["aligned_ms"] + 9000)
            for row in SESSION
        ]
        rows = (
            wrap("A", "playtest", old) + wrap("B", "playtest", SESSION) + wrap("C", "check", [browser("ready", 0, 1)])
        )
        session, picked = report.pick_session(rows)
        self.assertEqual(session, "B")
        self.assertTrue(all(row["session"] == "B" and row["layer"] != "session" for row in picked))
        data = report.report(picked)
        self.assertEqual(
            data["first_audio"]["turns"][0]["listeners"], [{"seat": 1, "ms": 1800}, {"seat": 2, "ms": 1950}]
        )
        self.assertEqual(data["first_audio"]["turns"][0]["scene"], "alley")
        self.assertEqual(data["remote_interrupt"]["floors"][0]["scene"], "alley")
        self.assertEqual(report.pick_session(rows, "A")[0], "A")
        self.assertEqual(report.pick_session(rows, "C")[0], "C")
        self.assertEqual(report.pick_session(rows, "Z")[0], None)
        self.assertEqual([info["session"] for info in report.sessions(rows)], ["A", "B", "C"])

    def test_cli_session_flags(self):
        rows = wrap("20261219T100000000000Z-1", "playtest", SESSION) + wrap("20261219T110000000000Z-2", "check", [])
        with tempfile.TemporaryDirectory() as work:
            log = Path(work) / "events.jsonl"
            log.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(report.main([str(log), "--list-sessions", "--json"]), 0)
            listed = json.loads(out.getvalue())
            self.assertEqual([(i["mode"], i["ended"]) for i in listed], [("playtest", True), ("check", True)])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(report.main([str(log), "--json"]), 0)
            self.assertEqual(json.loads(out.getvalue())["session"], "20261219T100000000000Z-1")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(report.main([str(log), "--session", "20261219T10"]), 0)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(report.main([str(log), "--session", "yok"]), 2)

    def test_launcher_rows_round_trip(self):
        # Launcher'in gercek session_log ciktisi rapora dogrudan girer.
        import rehearsal_launcher as launcher

        with tempfile.TemporaryDirectory() as work:
            with launcher.session_log(work, mode="playtest", origin="https://x") as (path, session, record):
                for row in SESSION:
                    record(**{k: v for k, v in row.items()})
            with launcher.session_log(work, mode="check", origin="https://x") as (_, other, record):
                record(layer="browser", seat=1, name="ready", id=None, client_ms=T, aligned_ms=T)
            picked_session, picked = report.pick_session(report.load(path))
            self.assertEqual(picked_session, session)
            self.assertNotEqual(other, session)
            self.assertEqual(report.report(picked)["first_audio"]["verdict"], "HEDEF KARŞILANDI")


if __name__ == "__main__":
    unittest.main()
