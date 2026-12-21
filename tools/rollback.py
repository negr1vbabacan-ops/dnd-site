"""Geri alma: kod, veritabanı, world pack ve prompt için tek komutlu, belgeli yol.

Belge: ``docs/GERI-ALMA.md``. Hiçbir komut ``git reset --hard`` ya da silme yapmaz;
geri alınan şeyin önceki hâli her zaman yanına saklanır.

    python tools/rollback.py status
    python tools/rollback.py db   --db KAMPANYA.sqlite [--backup DOSYA]   # --apply ile uygular
    python tools/rollback.py code --ref v0.3.0 --dir TEMIZ_KLASOR          # yeni klasöre çıkarır
    python tools/rollback.py world  --ref v0.3.0                            # --apply ile uygular
    python tools/rollback.py prompt --ref v0.3.0                            # --apply ile uygular
    python tools/rollback.py rehearse --old v0.3.0 --new HEAD               # tam prova, çalışma ağacına dokunmaz
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "PROJECT"))

import db_backup  # noqa: E402  (yol ayarından sonra)

PROBE = ROOT / "tools" / "rollback_probe.py"
GOC_YEDEKLERI = "goc-yedekleri"
SAFETY_DIR = "geri-alma-oncesi"
#: ``world`` ve ``prompt`` geri almalarının dokunduğu yollar (depo köküne göre).
WORLD_PATHS = ("PROJECT/WORLDS/vaelthar", "PROJECT/v4_world_lore.py")
PROMPT_PATHS = ("PROJECT/ollama_dm.py",)


class RollbackError(RuntimeError):
    pass


def git(*args: str, cwd: Path = ROOT, binary: bool = False):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True)
    if result.returncode != 0:
        raise RollbackError(f"git {' '.join(args)}: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout if binary else result.stdout.decode().strip()


# --- veritabanı -----------------------------------------------------------------------


def schema_version(path: Path) -> int:
    with closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True)) as db:
        return int(db.execute("PRAGMA user_version").fetchone()[0])


def migration_backups(db: Path) -> list[Path]:
    """Göçten hemen önce alınan yedekler, en yeni önce."""
    folder = Path(db).parent / GOC_YEDEKLERI
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.glob("*.sqlite") if db_backup.integrity_ok(p)), reverse=True)


def restore_db(db: Path, backup: Path | None = None, *, apply: bool = False) -> dict:
    """``db``'yi ``backup``'tan geri yükler (verilmezse en yeni göç öncesi yedek).

    Önce mevcut dosya ``geri-alma-oncesi/`` altına doğrulanmış bir kopya olarak saklanır;
    ileri alma (roll-forward) için bu kopya kullanılır. ``apply`` verilmezse yalnız plan döner.
    Sunucu çalışırken çalıştırma: önce oturumu kapat.
    """
    db = Path(db)
    if not db.is_file():
        raise RollbackError(f"Veritabanı yok: {db}")
    backup = Path(backup) if backup else next(iter(migration_backups(db)), None)
    if backup is None:
        raise RollbackError("Geri yüklenecek yedek bulunamadı (--backup ver ya da goc-yedekleri/ kontrol et)")
    if not db_backup.integrity_ok(backup):
        raise RollbackError(f"Yedek bütünlük kontrolünden geçmedi: {backup}")
    plan = {
        "db": str(db),
        "backup": str(backup),
        "backup_schema": schema_version(backup),
        "current_schema": schema_version(db),
        "applied": False,
    }
    if not apply:
        return plan
    safety = db.parent / SAFETY_DIR / f"{db.stem}-{datetime.now():%Y%m%d-%H%M%S}.sqlite"
    safety.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as src, closing(sqlite3.connect(safety)) as dst:
        src.backup(dst)
    if not db_backup.integrity_ok(safety):
        raise RollbackError(f"Önceki durumun kopyası doğrulanamadı; geri alma yapılmadı: {safety}")
    for suffix in ("-wal", "-shm"):  # eski WAL yeni dosyaya karışmasın
        Path(str(db) + suffix).unlink(missing_ok=True)
    db_backup.geri_yukle(backup, db, uzerine_yaz=True)
    return plan | {"applied": True, "safety_copy": str(safety)}


# --- kod / world / prompt -------------------------------------------------------------


def extract_tree(ref: str, dest: Path, repo: Path = ROOT) -> Path:
    """``ref``'teki depoyu ``dest``'e çıkarır (çalışma ağacına ve dala dokunmaz)."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise RollbackError(f"Klasör boş değil: {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    data = git("archive", "--format=tar", ref, cwd=repo, binary=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(dest, filter="data")
    return dest


def restore_paths(ref: str, paths: tuple[str, ...], *, apply: bool) -> dict:
    """Yalnız ``paths`` dosyalarını ``ref``'teki hâline getirir; geri kalan çalışma ağacına dokunmaz."""
    git("rev-parse", "--verify", f"{ref}^{{commit}}")
    changed = git("diff", "--stat", ref, "--", *paths)
    result = {"ref": ref, "paths": list(paths), "diff": changed, "applied": False}
    if apply and changed:
        git("checkout", ref, "--", *paths)
        result["applied"] = True
    return result


# --- prova ----------------------------------------------------------------------------


def probe(tree: Path, command: str, db: Path, *extra: str) -> dict:
    env = dict(
        os.environ, PYTHONPATH=str(Path(tree) / "PROJECT"), PYTHONDONTWRITEBYTECODE="1", VAELTHAR_BLOCK_NETWORK="1"
    )
    result = subprocess.run(
        [sys.executable, "-P", str(PROBE), command, "--db", str(db), *extra],
        cwd=Path(tree) / "PROJECT",
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
    if not lines:
        raise RollbackError(f"probe çıktı vermedi ({command}): {result.stderr.strip()[-500:]}")
    return json.loads(lines[-1])


def _same_tables(left: dict, right: dict, names: set[str]) -> bool:
    return bool(names) and all(left["tables"].get(n) == right["tables"].get(n) for n in names)


def rehearse(old_tree: Path, new_tree: Path, work: Path) -> dict:
    """Tam geri alma provası: eski kodla oyna → yeni koda geç → geri al → tekrar ileri al.

    Her adım ``{"step", "ok", "detail"}`` döner; ``ok`` hepsi geçtiyse doğrudur.
    """
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    db = work / "kampanya.sqlite"
    steps: list[dict] = []

    def record(name: str, ok: bool, detail: str) -> bool:
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        return bool(ok)

    def failed() -> dict:
        return {"ok": False, "steps": steps}

    d0 = probe(old_tree, "play", db, "--n", "3", "--prefix", "eski")
    if not record(
        "1. Eski kodla oyun verisi yazıldı",
        d0.get("ok") and d0["user_version"] >= 1,
        f"şema v{d0.get('user_version')}, {len(d0.get('tables', {}))} tablo ({d0.get('error', 'hatasız')})",
    ):
        return failed()

    d1 = probe(new_tree, "play", db, "--n", "2", "--prefix", "yeni")
    backups = migration_backups(db)
    new_schema = d1.get("user_version", 0)
    if not record(
        "2. Yeni koda geçildi: otomatik göç, göç öncesi yedek, oyun sürdü",
        d1.get("ok") and new_schema > d0["user_version"] and backups,
        f"şema v{d0['user_version']} → v{new_schema}, göç yedeği: {backups[0].name if backups else 'YOK'}",
    ):
        return failed()

    refused = probe(old_tree, "open", db)
    record(
        "3. Eski kod yeni dosyayı AÇMAZ (veri bozulmasın diye)",
        refused.get("error") == "SchemaTooNew",
        refused.get("error") or "açıldı (beklenmiyordu)",
    )

    plan = restore_db(db, apply=True)
    back = probe(old_tree, "open", db)
    record(
        "4. Geri alma: göç öncesi yedek yüklendi, eski kod açtı, eski oyun verisi aynı",
        back.get("ok") and back["user_version"] == d0["user_version"] and _same_tables(back, d0, set(d0["tables"])),
        f"şema v{back.get('user_version')}, güvenlik kopyası: {Path(plan['safety_copy']).name}",
    )

    forward = probe(new_tree, "open", db)
    record(
        "5. Yeniden ileri: yeni kod eski veriyi göç ettirdi, hiçbir eski tablo değişmedi",
        forward.get("ok") and forward["user_version"] == new_schema and _same_tables(forward, d0, set(d0["tables"])),
        f"şema v{forward.get('user_version')}",
    )

    restored = work / "ileri-alinan.sqlite"
    shutil.copy2(plan["safety_copy"], restored)
    final = probe(new_tree, "open", restored)
    record(
        "6. Geri almadan önceki oyun (yeni + eski hamleler) güvenlik kopyasından aynen döndü",
        final.get("ok") and _same_tables(final, d1, set(d1["tables"])),
        f"{sum(t['rows'] for t in final.get('tables', {}).values())} satır, geri alma öncesiyle aynı",
    )
    return {"ok": all(step["ok"] for step in steps), "steps": steps}


def render(report: dict, old: str, new: str) -> str:
    lines = [
        f"# Geri alma provası: {new} → {old} → {new}",
        "",
        f"Tarih: {datetime.now():%Y-%m-%d %H:%M}  ·  Sonuç: **{'GEÇTİ' if report['ok'] else 'KALDI'}**",
        "",
    ]
    lines += [f"- {'✅' if s['ok'] else '❌'} {s['step']}: {s['detail']}" for s in report["steps"]]
    return "\n".join(lines) + "\n"


# --- CLI ------------------------------------------------------------------------------


def status() -> dict:
    import schema
    import versions

    info = {"code_schema": schema.SCHEMA_VERSION, **versions.stamp()}
    try:
        info["git"] = git("describe", "--tags", "--always", "--dirty")
        info["tags"] = git("tag", "--list", "v*", "--sort=-v:refname").splitlines()
    except RollbackError as error:
        info["git"] = f"yok ({error})"
    return info


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    p = sub.add_parser("db")
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--backup", type=Path)
    p.add_argument("--apply", action="store_true")
    p = sub.add_parser("code")
    p.add_argument("--ref", required=True)
    p.add_argument("--dir", type=Path, required=True)
    for name in ("world", "prompt"):
        p = sub.add_parser(name)
        p.add_argument("--ref", required=True)
        p.add_argument("--apply", action="store_true")
    p = sub.add_parser("rehearse")
    p.add_argument("--old", required=True)
    p.add_argument("--new", default="HEAD")
    p.add_argument("--report", type=Path, help="Sonucu bu markdown dosyasına da yaz")
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            result = status()
        elif args.command == "db":
            result = restore_db(args.db, args.backup, apply=args.apply)
        elif args.command == "code":
            extract_tree(args.ref, args.dir)
            result = {
                "ref": args.ref,
                "dir": str(args.dir),
                "next": "Bu klasörden başlat; veritabanını önce `db` komutuyla geri al.",
            }
        elif args.command in ("world", "prompt"):
            paths = WORLD_PATHS if args.command == "world" else PROMPT_PATHS
            result = restore_paths(args.ref, paths, apply=args.apply)
        else:
            with tempfile.TemporaryDirectory(prefix="vaelthar-prova-") as tmp:
                tmp = Path(tmp)
                old = extract_tree(args.old, tmp / "eski")
                new = extract_tree(args.new, tmp / "yeni")
                report = rehearse(old, new, tmp / "calisma")
            text = render(report, args.old, args.new)
            print(text)
            if args.report:
                args.report.write_text(text, encoding="utf-8")
            return 0 if report["ok"] else 1
    except (RollbackError, db_backup.BackupError) as error:
        print(f"HATA: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
