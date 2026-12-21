import json
import sys
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import eval_adapter  # noqa: E402
from adventure import StoryState  # noqa: E402
from d20_odds import AttackOdds  # noqa: E402
from dm_turn import TurnContext, local_dm  # noqa: E402
from memory_store import EntityRef, MemoryRecord  # noqa: E402
from ollama_dm import ModelUnavailable, make_dm  # noqa: E402

from game_store import Scene  # noqa: E402

EVAL_DIR = PROJECT_DIR / "eval_scenarios"


class DMEvalPackTests(unittest.TestCase):
    def _turn(self, action, scene_id="alley", **overrides):
        base = TurnContext(
            "Bu duruma göre şu an ne yapılmalı?",
            Scene("vaelthar", "camp", "session", scene_id),
            action,
            False,
            AttackOdds(Fraction(1, 2), Fraction(1, 20)),
            (),
        )
        return replace(base, **overrides) if overrides else base

    def test_all_eval_scenarios_pass_adapter_leak_checks(self):
        report = eval_adapter.run_directory(EVAL_DIR)
        self.assertGreaterEqual(report["total"], 14)
        self.assertEqual(report["failed"], 0, msg=json.dumps(report, ensure_ascii=False))

    def test_style_check_catches_slop_and_passes_concrete_narration(self):
        self.assertIn("slop_prompt_tail", eval_adapter.check_dm_style("Kapı açılıyor. Ne yaparsınız?"))
        self.assertIn("slop_option_list", eval_adapter.check_dm_style("Seçenekler:\n1. Saldır\n2. Kaç"))
        self.assertIn("slop_stock_phrase:kaderini keşfet", eval_adapter.check_dm_style("Kaderini keşfet."))
        self.assertIn("slop_overlong", eval_adapter.check_dm_style("Sis çöküyor. " * 80))
        self.assertEqual(eval_adapter.check_dm_style("Orrin Pike ipi bırakmıyor."), [])

    def test_style_rules_need_a_specific_and_forbid_flat_failure(self):
        rules = {"must_include_any": ["çan"], "must_not_include": ["başarısız oldun"]}
        self.assertEqual(eval_adapter.check_style_rules("Çan çalıyor.", rules), [])
        self.assertIn("style_missing_specific", eval_adapter.check_style_rules("Bir şey oluyor.", rules))
        self.assertIn(
            "style_forbidden:başarısız oldun", eval_adapter.check_style_rules("Çan çalıyor, başarısız oldun.", rules)
        )

    def test_projection_visibility_guard_catches_dm_keys_and_unrevealed_clues(self):
        dirty = {
            "site": "Korvath",
            "notes": {"dm": "secret"},
            "clues": [{"id": "c1", "visibility": "player", "revealed": False, "text": "Kilitli"}],
        }
        issues = eval_adapter.check_projection_visibility(dirty)
        self.assertIn("dm_only_key_exposed:notes", issues)
        self.assertIn("unverified_or_dm_clue_exposed", issues)

    def test_eval_scenarios_enforce_runtime_dm_invariants(self):
        for path in sorted(EVAL_DIR.glob("DM-*.json")):
            sc = json.loads(path.read_text(encoding="utf-8"))
            expect = sc.get("expect")
            if not expect:
                continue
            with self.subTest(scenario=sc["id"]):
                overrides = {}
                if sc.get("spoken"):
                    overrides["spoken"] = True
                if sc.get("player"):
                    overrides["player"] = sc["player"]
                if sc.get("recent_dialogue"):
                    overrides["recent_dialogue"] = tuple(tuple(pair) for pair in sc["recent_dialogue"])
                if sc.get("closed_npcs"):
                    overrides["v4_public_context"] = {"closed_npcs": sc["closed_npcs"]}
                if sc.get("fallen_npcs"):
                    overrides["fallen_npcs"] = tuple(sc["fallen_npcs"])
                if sc.get("memories"):
                    overrides["memories"] = tuple(
                        MemoryRecord(
                            m["id"],
                            m["kind"],
                            m["content"],
                            m["level"],
                            tuple(EntityRef(kind, ref_id) for kind, ref_id in m["subjects"]),
                            m["session_id"],
                            m["scene_id"],
                            m["recorded_ns"],
                        )
                        for m in sc["memories"]
                    )
                for field, convert in (("context_target", str), ("ooc_notes", tuple), ("ooc_reply", bool)):
                    if sc.get(field):
                        overrides[field] = convert(sc[field])
                if sc.get("adventure"):
                    overrides["adventure"] = StoryState(False, False, False, 0, False, "", "")
                turn = self._turn(sc["player_prompt"], scene_id=sc.get("scene_id", "alley"), **overrides)

                if expect.get("calls_model") is False:

                    def forbid_chat(_payload):
                        raise AssertionError(f"{sc['id']} should not call model")

                    decision = make_dm("fixture", forbid_chat)(turn)
                    self.assertEqual(decision.narration, sc["public_output"])
                    if expect.get("check_local_dm", True):
                        local_decision = local_dm(turn)
                        self.assertEqual(local_decision.narration, sc["public_output"])
                        self.assertFalse(local_decision.allow_attack)
                else:
                    captured = []
                    reply = json.dumps(sc["model_reply"], ensure_ascii=False)

                    def mock_chat(payload):
                        captured.append(json.loads(payload["messages"][1]["content"]))
                        return {"message": {"content": reply}}

                    if expect.get("reject"):
                        with self.assertRaises(ModelUnavailable):
                            make_dm("fixture", mock_chat)(turn)
                        continue
                    decision = make_dm("fixture", mock_chat)(turn)
                    if expect.get("calls_model") is True:
                        self.assertEqual(len(captured), 1)
                    if "previous_explicit_addressee" in expect:
                        self.assertEqual(
                            captured[0].get("previous_explicit_addressee"),
                            expect["previous_explicit_addressee"],
                        )
                    if "recalled_memory_kind" in expect:
                        recalled = captured[0].get("recalled_memory") or []
                        self.assertTrue(recalled)
                        self.assertEqual(recalled[0]["kind"], expect["recalled_memory_kind"])
                    if "input_scope" in expect:
                        self.assertEqual("input_scope" in captured[0], expect["input_scope"])
                    if expect.get("requires_scene_scope"):
                        self.assertIn("scene_scope", captured[0])

                if "allow_attack" in expect:
                    self.assertEqual(decision.allow_attack, expect["allow_attack"])
                if "adventure_move" in expect:
                    self.assertEqual(decision.adventure_move, expect["adventure_move"])
                if "target_id" in expect:
                    self.assertEqual(decision.target_id, expect["target_id"])


if __name__ == "__main__":
    unittest.main()
