"""Oturum sonu anketi özeti: PLAYTEST_LOGS/surveys.jsonl'dan 7 başlık ortalaması ve B6 ölçütü.

Kullanım (depo kökünden):
    python -B tools/survey_report.py                  # son sunucu çalışması
    python -B tools/survey_report.py --all            # her çalışma ayrı ayrı
    python -B tools/survey_report.py --show-comments  # en sevilen an ve notlar
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

from session_survey import DEFAULT_PATH, RETURN_CHOICES, latest, read_rows, summarize  # noqa: E402


def render(run: str, rows: list[dict], comments: bool) -> str:
    summary = summarize(rows)
    out = [f"Çalışma {run} · yanıt: {summary['responses']}"]
    for item in summary["averages"].values():
        out.append(f"  {item['title']:<26} ort={item['average']}  en düşük={item['lowest']}")
    back = summary["come_back"]
    out.append("  Bir sonraki oturum: " + ", ".join(f"{RETURN_CHOICES[k]}={v}" for k, v in back.items()))
    out.append("  B6 (4 oyuncudan en az 3'ü 'gelirim'): " + ("KARŞILANDI" if summary["b6_met"] else "karşılanmadı"))
    if comments:
        for row in rows:
            who = row.get("name") or row.get("seat")
            for key, label in (("favorite_moment", "en sevdiği an"), ("note", "not")):
                if row.get(key):
                    out.append(f"  - {who} · {label}: {row[key]}")
    return "\n".join(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--all", action="store_true", help="Her sunucu çalışmasını ayrı özetle")
    parser.add_argument("--show-comments", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.log.exists():
        print(f"Anket kaydı yok: {args.log}")
        return 1
    rows = latest(read_rows(args.log))
    runs = sorted({row.get("run") or "?" for row in rows})
    if not args.all:
        runs = runs[-1:]
    groups = {run: [row for row in rows if (row.get("run") or "?") == run] for run in runs}
    if args.json:
        print(json.dumps({run: summarize(group) for run, group in groups.items()}, ensure_ascii=False, indent=2))
    else:
        print("\n\n".join(render(run, group, args.show_comments) for run, group in groups.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
