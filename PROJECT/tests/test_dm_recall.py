from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import dm_recall_eval  # noqa: E402


class DMRecallTests(unittest.TestCase):
    def test_early_promises_reach_model_after_30_turns_without_secret_leak(self):
        hits, total, leaked = dm_recall_eval.run()
        self.assertEqual((hits, leaked), (total, 0))


if __name__ == "__main__":
    unittest.main()
