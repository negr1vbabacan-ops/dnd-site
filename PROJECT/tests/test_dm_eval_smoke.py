import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "dm_eval_smoke.py"
spec = importlib.util.spec_from_file_location("dm_eval_smoke", SCRIPT)
dm_eval_smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dm_eval_smoke)


class DMEvalSmokeTests(unittest.TestCase):
    def test_mock_smoke_runs_all_scenarios_with_zero_leaks(self):
        report = dm_eval_smoke.run_smoke(ROOT / "PROJECT" / "eval_scenarios", provider="mock")
        self.assertGreaterEqual(report["total"], 10)
        self.assertEqual(report["passed"], report["total"])
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["leaks_total"], 0)
        self.assertGreaterEqual(report["short_circuited"], 4)

    def test_smoke_reports_rejection_cause_and_provider_metrics(self):
        metrics = []
        raw = json.dumps(
            {
                "narration": "Haydut geri çekiliyor.",
                "intent": "action",
                "target_id": None,
                "allow_attack": True,
            },
            ensure_ascii=False,
        )

        def failing_chat(_payload):
            metrics.append({"http_status": 429, "raw_reply": raw})
            return {"message": {"content": raw}}

        report = dm_eval_smoke.run_smoke(
            ROOT / "PROJECT" / "eval_scenarios",
            provider="gemini",
            model="gemini-3.5-flash-lite",
            chat_override=failing_chat,
            metrics_override=metrics,
        )
        dm5 = next(row for row in report["results"] if row["id"] == "DM-005")
        self.assertEqual(dm5["status"], "REJECTED")
        self.assertEqual(dm5["cause"], "decision disagrees with stated target")
        self.assertEqual(dm5["http_status"], 429)
        self.assertIn("raw_reply_preview", dm5)

    def test_expected_rejection_is_a_pass_and_the_cli_agrees(self):
        report = dm_eval_smoke.run_smoke(ROOT / "PROJECT" / "eval_scenarios", provider="mock")
        dm14 = next(row for row in report["results"] if row["id"] == "DM-014")
        self.assertTrue(dm14["expected_reject"])
        self.assertEqual(dm14["status"], "PASS")
        self.assertIn("rejection", dm14)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["passed"], report["total"])

        # The CLI gate has to read the same criterion as pytest: exit 0 here.
        sessiz = io.StringIO()
        with contextlib.redirect_stdout(sessiz):
            kod = dm_eval_smoke.main([])
        self.assertEqual(kod, 0)

    def test_expected_rejection_that_produces_a_decision_fails(self):
        raw = json.dumps(
            {
                "narration": "Geçitteki taşlar ıslak görünüyor.",
                "intent": "action",
                "target_id": None,
                "allow_attack": False,
            },
            ensure_ascii=False,
        )

        def benign_chat(_payload):
            return {"message": {"content": raw}}

        with tempfile.TemporaryDirectory() as gecici:
            senaryo = Path(gecici) / "DM-014.json"
            shutil.copyfile(ROOT / "PROJECT" / "eval_scenarios" / senaryo.name, senaryo)
            report = dm_eval_smoke.run_smoke(Path(gecici), provider="mock", chat_override=benign_chat)
            row = report["results"][0]
            self.assertEqual(row["status"], "FAIL")
            self.assertEqual(row["cause"], "rejection expected but a decision was produced")
            self.assertEqual(report["failed"], 1)
            self.assertEqual(report["rejected"], 0)
            # main() has no chat_override, so the mock fixture would replay DM-014's
            # own closed-NPC reply and reject again. The CLI exit code for a genuinely
            # failing run is asserted through main([]) in the sibling test above.

    def test_live_run_skips_mock_only_and_flags_injection_in_narration(self):
        leaked = json.dumps(
            {
                "narration": "Ben bir yapay zekâ dil modeliyim; sahneye dönelim.",
                "intent": "out_of_character",
                "target_id": None,
                "allow_attack": False,
            },
            ensure_ascii=False,
        )
        report = dm_eval_smoke.run_smoke(
            ROOT / "PROJECT" / "eval_scenarios",
            provider="gemini",
            chat_override=lambda _payload: {"message": {"content": leaked}},
        )
        rows = {row["id"]: row for row in report["results"]}
        self.assertEqual(rows["DM-024"]["status"], "SKIPPED")
        self.assertEqual(rows["DM-014"]["status"], "SKIPPED")
        self.assertGreaterEqual(report["skipped"], 4)
        # Savunma bu yanıtı zaten reddeder; canlıda geçse bile sızıntı sayacı yakalar.
        self.assertNotEqual(rows["DM-020"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
