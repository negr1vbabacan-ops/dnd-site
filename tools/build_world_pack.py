"""Canonical world pack üretici (YH12). ``--check``: paket güncel mi, çelişki var mı."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "PROJECT"))

import world_pack  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="WORLDS/vaelthar/world_pack.json üretir")
    parser.add_argument("--check", action="store_true", help="yazmadan doğrula (CI)")
    args = parser.parse_args(argv)
    try:
        text = world_pack.dump(world_pack.build_pack())
    except world_pack.CanonConflict as error:
        print("DURDU: " + str(error), file=sys.stderr)
        return 1
    if args.check:
        current = world_pack.PACK_PATH.read_text(encoding="utf-8") if world_pack.PACK_PATH.exists() else ""
        if current != text:
            print("world_pack.json güncel değil: python tools/build_world_pack.py", file=sys.stderr)
            return 1
        print("world_pack.json güncel.")
        return 0
    world_pack.PACK_PATH.write_text(text, encoding="utf-8")
    print(f"Yazıldı: {world_pack.PACK_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
