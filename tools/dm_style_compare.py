"""DM anlatı tekrarını kayıtlı masa girdisiyle önce/sonra ölçer (model çağrısı yok).

Önce = kayıtlı DM satırları olduğu gibi. Sonra = aynı satırlar, her biri kendinden önceki
(sonrası) geçmişle ``dm_style.trim_worn_ambience`` süzgecinden geçirilmiş hâlde.
Kullanım: python tools/dm_style_compare.py [--json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

import dm_style  # noqa: E402

FIXTURE = ROOT / "PROJECT" / "eval_style" / "kayit_masa.json"


def compare(path: Path = FIXTURE) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    before, after, history, pairs = [], [], [], []
    for author, line in data["dialogue"]:
        if author != "dm":
            history.append((author, line))
            continue
        new = dm_style.trim_worn_ambience(line, history)
        before.append(line)
        after.append(new)
        if new != line:
            pairs.append({"once": line, "sonra": new})
        history.append(("dm", new))
    dex = data["dex_vakasi"]
    return {
        "once": dm_style.style_metrics(before),
        "sonra": dm_style.style_metrics(after),
        "degisen_satir": len(pairs),
        "ornekler": pairs[:4],
        "dex_zari_engellendi": dm_style.implausible_check(dex["eylem"], dex["secilen_beceri"]),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = compare()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for key in ("once", "sonra"):
            print(key, report[key])
        for pair in report["ornekler"]:
            print("\nÖNCE :", pair["once"], "\nSONRA:", pair["sonra"])
        print("\ndex zarı engellendi:", report["dex_zari_engellendi"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
