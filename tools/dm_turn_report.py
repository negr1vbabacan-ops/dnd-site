"""Oturum sonrası DM tur özeti: PLAYTEST_LOGS/dm_turns.jsonl'dan sağlayıcı, süre, token, yedek, hata.

Kullanım (depo kökünden):
    python -B tools/dm_turn_report.py                      # tüm kayıt
    python -B tools/dm_turn_report.py --since 2026-12-20   # bu tarihten sonrası
    python -B tools/dm_turn_report.py --session s1 --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

from dm_turn_log import DEFAULT_PATH, read_rows, summarize  # noqa: E402


def render(summary: dict) -> str:
    d = summary["duration_ms"]
    lines = [f"DM turu: {summary['turns']}",
             "Sonuç: " + ", ".join(f"{k}={v}" for k, v in sorted(summary["outcomes"].items())),
             "Sağlayıcı/model: " + ", ".join(f"{k}={v}" for k, v in sorted(summary["providers"].items())),
             f"Süre ms: p50={d['p50']} p95={d['p95']} en uzun={d['max']}",
             "Token: " + (", ".join(f"{k}={v}" for k, v in sorted(summary["tokens"].items())) or "kayıt yok"),
             f"Zincir yedeğine düşen tur: {summary['chain_fallback_turns']}",
             f"Yeniden denenen tur: {summary['retried_turns']}",
             "Hatalar: " + (", ".join(f"{k}={v}" for k, v in sorted(summary["errors"].items())) or "yok")]
    if summary["paid_usage_turns"]:
        lines.append(f"UYARI: ücret bildiren tur: {summary['paid_usage_turns']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--session")
    parser.add_argument("--since", help="ISO tarih/saat (UTC), ör. 2026-12-20")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.log.exists():
        print(f"Kayıt yok: {args.log}")
        return 1
    summary = summarize(read_rows(args.log, session=args.session, since=args.since))
    print(json.dumps(summary, ensure_ascii=False, indent=2) if args.json else render(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
