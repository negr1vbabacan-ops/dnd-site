"""20 golden conversation testi: sabit olay akışı + beklenen DM özellikleri.

    python -B tools/golden_conversations.py                 # hızlı mod (sahte model, ağ yok); CI'da pytest de koşar
    python -B tools/golden_conversations.py --only GC-004   # tek konuşma
    python -B tools/golden_conversations.py --json
    python -B tools/golden_conversations.py --chain --max 5 --pause 6   # ELLE: ücretsiz bulut zinciri (kota dikkatli)
    python -B tools/golden_conversations.py --live          # ELLE: gerçek model (kota harcar); yalnız değişmezleri denetler

Senaryolar PROJECT/eval_golden/GC-*.json; ayrıntı PROJECT/golden_conversations.py.
Çıkış kodu: hepsi geçtiyse 0, değilse 1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

import golden_conversations as golden  # noqa: E402


def _load_env(path: Path) -> None:
    """Yerel, git'e girmeyen .env'den KEY=VALUE yükler (room_app ile aynı kural). Değer asla yazdırılmaz."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return
    for line in lines:
        name, sep, value = line.strip().partition("=")
        name, value = name.strip(), value.strip().strip('"').strip("'")
        if sep and value and not name.startswith("#") and name.replace("_", "").isalnum():
            os.environ.setdefault(name, value)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--live", action="store_true", help="Gerçek model (elle; yerel Ollama, --model gerekir)")
    ap.add_argument(
        "--chain",
        action="store_true",
        help="Ücretsiz bulut zinciri (GEMINI_API_KEY + VAELTHAR_FREE_TIER=gemini; .env okunur)",
    )
    ap.add_argument("--max", type=int, default=0, help="--chain: en çok bu kadar konuşma (kotayı korur)")
    ap.add_argument("--pause", type=float, default=0.0, help="--chain: konuşmalar arası bekleme (sn)")
    ap.add_argument("--model", default="golden", help="--live için Ollama model adı")
    args = ap.parse_args(argv)
    chat = None
    ids = None
    if args.chain:
        from cloud_dm import chain_chat, chain_plan

        for env_file in (ROOT / ".env", ROOT / "PROJECT" / ".env"):
            _load_env(env_file)
        if not chain_plan():
            print(
                "ÖLÇÜLEMEDİ: ücretsiz DM anahtarı yok (GEMINI_API_KEY + VAELTHAR_FREE_TIER=gemini; .env de okunur).",
                file=sys.stderr,
            )
            return 2
        _name, chat = chain_chat()
        args.model = "chain"
        ids = [c["id"] for c in golden.load_conversations() if not args.only or c["id"] == args.only]
        if args.max:
            ids = ids[: args.max]
    elif args.live:
        from ollama_dm import local_chat

        chat = local_chat  # yerel Ollama; bulut zinciri için e2e_play --live kullan
    if ids is not None:
        results = []
        for n, cid in enumerate(ids):
            if n and args.pause:
                time.sleep(args.pause)
            results.extend(golden.run_directory(live_chat=chat, only=cid, model=args.model)["results"])
        report = golden.summarize(results)
    else:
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
