import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import voice_latency_report as report  # noqa: E402

T = 1_766_000_000_000.0


def server(path, start, elapsed, seat=1, method="POST", status=200, **extra):
    return {"layer": "server", "seat": seat, "path": path, "method": method, "status": status,
            "start_ms": T + start, "elapsed_ms": elapsed, **extra}


def browser(name, at, seat, ident=None, aligned=True):
    return {"layer": "browser", "seat": seat, "name": name, "id": ident, "client_ms": T + at,
            "aligned_ms": T + at if aligned else None, "calibration_rtt_ms": 4}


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
        rows = [server("/api/scenes/alley/table", 0, 900, entry_id=20),
                browser("playing", 500, 1, 7),
                server("/api/scenes/alley/voice-floor", 1000, 15, seat=2),
                browser("floor-pause", 1600, 1, 7)]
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


if __name__ == "__main__":
    unittest.main()
