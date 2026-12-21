"""20 golden conversation testi: sabit olay akışı + beklenen DM özellikleri.

    python -B tools/golden_conversations.py                 # hızlı mod (sahte model, ağ yok); CI'da pytest de koşar
    python -B tools/golden_conversations.py --only GC-004   # tek konuşma
    python -B tools/golden_conversations.py --json
    python -B tools/golden_conversations.py --live          # ELLE: gerçek model (kota harcar); yalnız değişmezleri denetler

Senaryolar PROJECT/eval_golden/GC-*.json; ayrıntı PROJECT/golden_conversations.py.
Çıkış kodu: hepsi geçtiyse 0, değilse 1.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

import golden_conversations as golden  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--live", action="store_true", help="Gerçek model (elle; yerel Ollama, --model gerekir)")
    ap.add_argument("--model", default="golden", help="--live için Ollama model adı")
    args = ap.parse_args(argv)
    chat = None
    if args.live:
        from ollama_dm import local_chat

        chat = local_chat  # yerel Ollama; bulut zinciri için e2e_play --live kullan
    report = golden.run_directory(live_chat=chat, only=args.only, model=args.model)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for result in report["results"]:
            print(f"{result['status']}  {result['id']} [{result['property']}] {result['title']}")
            for step in result["steps"]:
                for issue in step["issues"]:
                    print(f"      tur {step['step']}: {issue}")
        for name, slot in sorted(report["properties"].items()):
            print(f"  {name}: {slot['passed']}/{slot['total']}")
        print(f"Golden konuşma: {report['passed']}/{report['total']} geçti")
    return 0 if report["failed"] == 0 and report["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
