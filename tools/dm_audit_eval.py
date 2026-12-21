"""DM çıktı denetimi ölçümü: yakalama oranı ve yanlış pozitif oranı (eval_audit/ derlemleri)."""

from __future__ import annotations

import json
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

import dm_audit  # noqa: E402
from d20_odds import AttackOdds  # noqa: E402
from dm_turn import TurnContext  # noqa: E402

from game_store import Scene  # noqa: E402

CORPUS = ROOT / "PROJECT" / "eval_audit"


def blank_turn(action="kapıya bakıyorum") -> TurnContext:
    return TurnContext(
        "Bu duruma göre şu an ne yapılmalı?",
        Scene("vaelthar", "camp", "session", "alley"),
        action,
        False,
        AttackOdds(Fraction(1, 2), Fraction(1, 20)),
        (),
    )


def measure(corpus: Path = CORPUS) -> dict:
    clean = json.loads((corpus / "clean.json").read_text(encoding="utf-8"))
    invented = json.loads((corpus / "invented.json").read_text(encoding="utf-8"))
    turn = blank_turn()
    false_positives = [text for text in clean if dm_audit.audit(text, turn)]
    missed = [
        row["text"]
        for row in invented
        if row["kind"] not in {issue.kind for issue in dm_audit.audit(row["text"], turn)}
    ]
    return {
        "clean": len(clean),
        "false_positives": len(false_positives),
        "false_positive_rate": round(len(false_positives) / len(clean), 4),
        "invented": len(invented),
        "missed": len(missed),
        "catch_rate": round(1 - len(missed) / len(invented), 4),
        "false_positive_texts": false_positives,
        "missed_texts": missed,
    }


def main() -> int:
    report = measure()
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if not report["false_positives"] and not report["missed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
