import json
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import eval_adapter  # noqa: E402


class V4SPlusLeap02Test(unittest.TestCase):
    def test_room_app_wires_v4_public_context(self):
        app_text = (PROJECT_DIR / "room_app.py").read_text(encoding="utf-8")
        self.assertIn("from v4_campaign import public_context as v4_public_context", app_text)
        self.assertIn("v4_public_context=v4_public_context(store, scene)", app_text)

    def test_v4_campaign_has_recent_economy_projection_and_log(self):
        camp_text = (PROJECT_DIR / "v4_campaign.py").read_text(encoding="utf-8")
        self.assertIn("recent_economy", camp_text)
        self.assertIn("economy_log", camp_text)
        self.assertIn('_log_eco("rent"', camp_text)
        self.assertIn('_log_eco("rest"', camp_text)

    def test_room_css_has_segmented_clock_and_economy_styles(self):
        css_text = (PROJECT_DIR / "room.css").read_text(encoding="utf-8")
        self.assertIn(".journal-clock-seg.filled", css_text)
        self.assertIn(".journal-economy", css_text)
        self.assertIn(".journal-lore-list", css_text)

    def test_eval_adapter_catches_velutan_and_dm_secrets(self):
        self.assertEqual(eval_adapter.check_player_text("Korvath rıhtımında nöbetçiler bekliyor."), [])
        leaks = eval_adapter.check_player_text("Pell ile Kressil kasabasında Vael-Keth konuşuldu.")
        self.assertIn("velutan_leak:kressil", leaks)
        self.assertIn("dm_secret_leak:pell", leaks)
        self.assertIn("dm_secret_leak:vael-keth", leaks)

    def test_eval_adapter_directory_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "DM-001.json"
            p.write_text(
                json.dumps(
                    {
                        "id": "DM-001",
                        "player_prompt": "Korvath rıhtımında hancıya soruyorum.",
                        "public_output": "Hancı omuz silkip bardağı silmeye devam eder.",
                    }
                ),
                encoding="utf-8",
            )
            report = eval_adapter.run_directory(Path(tmp))
            self.assertEqual(report["total"], 1)
            self.assertEqual(report["passed"], 1)
            self.assertEqual(report["failed"], 0)


if __name__ == "__main__":
    unittest.main()
