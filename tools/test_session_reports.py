"""dm_turn_report ve survey_report CLI'ları."""

import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import dm_turn_report
import survey_report
from session_survey import KEYS, SurveyLog


class ReportTests(unittest.TestCase):
    def run_cli(self, module, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = module.main(argv)
        return code, out.getvalue()

    def test_dm_turn_report_reads_the_log(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "dm_turns.jsonl"
            rows = [
                {
                    "ts": "2026-12-20T18:00:00",
                    "duration_ms": 900,
                    "outcome": "ok",
                    "provider": "gemini",
                    "model": "m",
                    "tokens": {"total": 100},
                },
                {
                    "ts": "2026-12-20T18:01:00",
                    "duration_ms": 3000,
                    "outcome": "error",
                    "error": "ProviderUnavailable",
                    "error_status": 503,
                    "configured": "cloud:gemini",
                },
            ]
            path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            code, text = self.run_cli(dm_turn_report, ["--log", str(path)])
            self.assertEqual(code, 0)
            self.assertIn("DM turu: 2", text)
            self.assertIn("ProviderUnavailable(503)=1", text)
            code, text = self.run_cli(dm_turn_report, ["--log", str(path), "--since", "2026-12-20T18:00:30", "--json"])
            self.assertEqual(json.loads(text)["turns"], 1)

    def test_survey_report_summarizes_the_latest_run(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "surveys.jsonl"
            log = SurveyLog(path)
            for seat in ("onur", "guest", "p3"):
                log.submit(
                    run="r2",
                    room="fixed",
                    session="s1",
                    seat=seat,
                    name=seat.title(),
                    answer={
                        "scores": {key: 5 for key in KEYS},
                        "come_back": "yes",
                        "favorite_moment": "Köprü sahnesi.",
                    },
                    ending=True,
                )
            code, text = self.run_cli(survey_report, ["--log", str(path), "--show-comments"])
            self.assertEqual(code, 0)
            self.assertIn("B6 (4 oyuncudan en az 3'ü 'gelirim'): KARŞILANDI", text)
            self.assertIn("Onur · en sevdiği an: Köprü sahnesi.", text)


if __name__ == "__main__":
    unittest.main()
