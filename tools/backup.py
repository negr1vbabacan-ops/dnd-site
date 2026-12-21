"""Create and verify a portable Vaelthar backup using the Python standard library."""

import argparse
import hashlib
import msvcrt
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
BACKUPS = ROOT / "BACKUPS"
HISTORY = BACKUPS / "HISTORY"
ARCHIVE = BACKUPS / "MASTER_ARCHIVE.zip"
MAX_HISTORY = 3
MANIFEST = "MANIFEST.sha256"
DATABASES = {".sqlite", ".sqlite3", ".db"}
EXCLUDED_DIRS = {"backups", "private", ".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}
SECRET_NAME = re.compile(r"(?:api.?key|access.?token|secret|password|passphrase)", re.I)
SECRET_VALUE = re.compile(
    rb"(?<![\w-])(?:AIza[\w-]{35}|(?:gsk_|sk-(?:proj-|ant-)?|hf_|gh[pousr]_)[\w-]{24,512})(?![\w-])"
    rb"|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----",
)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def excluded(relative):
    name = relative.name.lower()
    return (
        any(part.lower() in EXCLUDED_DIRS for part in relative.parts)
        or name == MANIFEST.lower()
        or name.startswith((".env", "dnd_ai_dm_phase_0", "credentials.", "secrets."))
        or name.endswith((".env", ".pem", ".key", ".pfx", ".p12", ".pyc", "-wal", "-shm", "-journal"))
        or name in {"session.json", "master_archive.zip"}
    )


def linked(path):
    return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def sqlite_check(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"SQLite integrity check failed: {path.name}")


def sqlite_copy(source, destination):
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(destination)) as copy:
            db.backup(copy, pages=256)
            copy.execute("PRAGMA journal_mode=DELETE")
    sqlite_check(destination)


def known_secrets(secret_files):
    values = [value for name, value in os.environ.items() if SECRET_NAME.search(name)]
    for path in secret_files:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition("=")
            if separator and SECRET_NAME.search(name):
                values.append(value.strip().strip("'\""))
    return {value.encode() for value in values if len(value) >= 12}


def check_content(path, relative, secrets):
    data = path.read_bytes()
    if SECRET_VALUE.search(data) or any(value in data for value in secrets):
        raise ValueError(f"Possible secret; review this file locally: {relative}")
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as images:
            for item in images.infolist():
                if item.is_dir():
                    continue
                if PurePosixPath(item.filename).suffix.lower() not in {".jpeg", ".jpg", ".webp", ".png"}:
                    raise ValueError(f"Unexpected entry in source ZIP: {relative}")
                content = images.read(item)
                if not (
                    content.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
                    or (content.startswith(b"RIFF") and content[8:12] == b"WEBP")
                ):
                    raise ValueError(f"Unexpected image format in source ZIP: {relative}")
                if SECRET_VALUE.search(content) or any(value in content for value in secrets):
                    raise ValueError(f"Possible secret in source ZIP: {relative}")


def stage_snapshot(destination, secrets):
    records = []
    for directory, dirs, files in os.walk(ROOT):
        base = Path(directory)
        dirs[:] = sorted(
            name for name in dirs if not excluded((base / name).relative_to(ROOT)) and not linked(base / name)
        )
        for name in sorted(files):
            source = base / name
            relative = source.relative_to(ROOT)
            if excluded(relative) or linked(source):
                continue
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.suffix.lower() in DATABASES:
                sqlite_copy(source, target)
            else:
                before = source.stat()
                shutil.copyfile(source, target)
                after = source.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError(f"File changed during backup: {relative}")
            check_content(target, relative, secrets)
            records.append((relative.as_posix(), sha256(target)))
    return sorted(records)


def verify_restore(archive):
    with tempfile.TemporaryDirectory(prefix="vaelthar-restore-") as temp:
        root = Path(temp)
        with zipfile.ZipFile(archive) as zipped:
            names = zipped.namelist()
            if len({name.casefold() for name in names}) != len(names):
                raise ValueError("Duplicate names in ZIP")
            for name in names:
                relative = PurePosixPath(name)
                if (
                    relative.is_absolute()
                    or ".." in relative.parts
                    or "\\" in name
                    or ":" in name
                    or name != relative.as_posix()
                    or (name != MANIFEST and excluded(relative))
                ):
                    raise ValueError(f"Unexpected ZIP path: {name}")
            zipped.extractall(root)
        manifest_bytes = (root / MANIFEST).read_bytes()
        records = {}
        for line in manifest_bytes.decode("utf-8").splitlines():
            digest, name = line.split("  ", 1)
            if name in records or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Invalid SHA-256 manifest")
            records[name] = digest
        if set(records) != set(names) - {MANIFEST}:
            raise ValueError("ZIP files and manifest differ")
        databases = 0
        for name, digest in records.items():
            restored = root / name
            if sha256(restored) != digest:
                raise ValueError(f"SHA-256 mismatch: {name}")
            if restored.suffix.lower() in DATABASES:
                sqlite_check(restored)
                databases += 1
        print(f"Restore verified in a temporary directory: {len(records)} files, {databases} SQLite databases")
        return manifest_bytes


def archive_previous(keep):
    if not ARCHIVE.is_file() or keep <= 0:
        return None
    HISTORY.mkdir(exist_ok=True)
    stamp = datetime.fromtimestamp(ARCHIVE.stat().st_mtime).strftime("%Y-%m-%d_%H%M%S")
    snapshot = HISTORY / f"MASTER_ARCHIVE_{stamp}.zip"
    if snapshot.exists():
        snapshot = HISTORY / f"MASTER_ARCHIVE_{datetime.now().strftime('%Y-%m-%d_%H%M%S_%f')}.zip"
    ARCHIVE.replace(snapshot)
    snapshots = sorted(HISTORY.glob("MASTER_ARCHIVE_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in snapshots[keep:]:
        old.unlink(missing_ok=True)
    return snapshot


def update(secret_files, keep=MAX_HISTORY):
    BACKUPS.mkdir(exist_ok=True)
    with (BACKUPS / ".backup.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        with tempfile.TemporaryDirectory(prefix="stage-", dir=BACKUPS) as temp:
            stage = Path(temp)
            contents = stage / "files"
            records = stage_snapshot(contents, known_secrets(secret_files))
            manifest = stage / MANIFEST
            manifest.write_text(
                "".join(f"{digest}  {name}\n" for name, digest in records), encoding="utf-8", newline="\n"
            )
            candidate = stage / ARCHIVE.name
            with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as zipped:
                for name, _ in records:
                    zipped.write(contents / name, name)
                zipped.write(manifest, MANIFEST)
            verify_restore(candidate)
            previous = archive_previous(keep)
            candidate.replace(ARCHIVE)
            manifest.replace(ROOT / MANIFEST)
    if previous:
        print(f"Previous backup preserved: {previous}")
    print(ARCHIVE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Restore and check the published ZIP")
    parser.add_argument(
        "--secret-file",
        type=Path,
        action="append",
        default=[],
        help="Look for values from this local .env without copying the file",
    )
    parser.add_argument(
        "--keep",
        type=int,
        default=MAX_HISTORY,
        help="Number of timestamped previous backups to keep in BACKUPS/HISTORY",
    )
    args = parser.parse_args()
    if args.verify:
        if verify_restore(ARCHIVE) != (ROOT / MANIFEST).read_bytes():
            raise SystemExit("Published ZIP and root SHA-256 manifests differ")
    else:
        local_envs = [
            path
            for folder in (ROOT, ROOT / "PROJECT")
            for path in folder.glob(".env*")
            if path.is_file() and not linked(path)
        ]
        update([*args.secret_file, *local_envs], keep=args.keep)
