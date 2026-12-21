"""rollback.py'nin yardımcı süreci: kampanya veritabanını SEÇİLEN kod ağacıyla açar.

``python -P tools/rollback_probe.py <komut> --db DOSYA`` ve ``PYTHONPATH=<ağaç>/PROJECT``
ile çalışır; böylece aynı veritabanı eski ve yeni kodla ayrı ayrı denenebilir.
Son satır tek bir JSON nesnesidir. Veritabanı açılamazsa ``{"error": ...}`` yazar ve 3 döner.

Komutlar: ``open`` (aç, göç et, özet ver) ve ``play`` (``--n`` masa mesajı yaz, özet ver).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path

#: Karşılaştırmada yok sayılan tablolar: göçle yeni gelen ölçüm tabloları.
IGNORED_TABLES = {"campaign_version_stamps"}


def fingerprint(path: Path) -> dict:
    """Her kullanıcı tablosu için satır sayısı ve içerik özeti (sıradan bağımsız)."""
    tables = {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        names = [
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        for name in names:
            if name in IGNORED_TABLES:
                continue
            rows = sorted(json.dumps(list(row), default=repr) for row in db.execute(f'SELECT * FROM "{name}"'))
            tables[name] = {"rows": len(rows), "sha": sha256("\n".join(rows).encode()).hexdigest()[:16]}
        version = db.execute("PRAGMA user_version").fetchone()[0]
    return {"user_version": version, "tables": tables}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("open", "play"))
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--prefix", default="p")
    args = parser.parse_args(argv)
    try:
        from game_store import GameStore, Scene

        store = GameStore(args.db)
        if args.command == "play":
            scene = Scene("vaelthar", "kampanya-1", "s1", "alley")
            try:
                store.create_scene(
                    scene,
                    visible_to=("onur", "ece"),
                    active_player="onur",
                    hp=10,
                    armor_class=12,
                    attack_modifier=2,
                    damage_on_hit=3,
                )
            except sqlite3.IntegrityError:
                pass
            for index in range(args.n):
                store.post_table_message(scene, "onur", f"{args.prefix}-{index}", f"Hamle {args.prefix}-{index}")
    except Exception as error:  # SchemaTooNew dahil: rehearse bunu "beklenen ret" diye okur.
        print(json.dumps({"error": type(error).__name__, "message": str(error)}, ensure_ascii=False))
        return 3
    print(json.dumps({"ok": True, **fingerprint(args.db)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
