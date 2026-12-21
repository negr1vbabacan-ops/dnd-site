"""Kayıtsız varlık ya da lisanssız bağımlılık bulan kontrol (docs/asset-register.json).

Hatalar (çıkış kodu 1, CI'da uyarı): repoda izlenen font/görsel/ses dosyası kayıtta yok,
requirements/package.json'daki paket kayıtta yok, zorunlu alan eksik, lisans boş/belirsiz.
Bilgi: kayıtlı ama "sorunlu" (ticari kullanım açık değil/belirsiz) varlıklar listelenir, çıkış kodunu etkilemez.
Kullanım: python tools/check_asset_register.py [--tablo]
"""

import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "docs" / "asset-register.json"
ASSET_EXT = re.compile(
    r"\.(jpe?g|png|webp|gif|svg|ico|avif|woff2?|ttf|otf|eot|wav|mp3|ogg|opus|m4a|flac|webm|mp4)$", re.I
)
REQUIRED = (
    "id",
    "kategori",
    "ad",
    "kayit_tarihi",
    "kaynak_url",
    "yaratici",
    "lisans",
    "ticari_kullanim",
    "atif_gerekli",
    "dosyalar",
    "durum",
)
COMMERCIAL = {"evet", "hayir", "kosullu", "belirsiz"}
UNKNOWN_LICENSE = {"", "bilinmiyor", "belirsiz", "unknown"}
REQ_FILES = ("PROJECT/requirements.txt", "tools/requirements-e2e.txt")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def tracked_files(root=ROOT):
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout
    return out.splitlines()


def requirement_names(root=ROOT):
    names = {}
    for rel in REQ_FILES:
        path = Path(root) / rel
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)", line)
            if m and not line.startswith("-"):
                names[norm(m.group(1))] = rel
    for rel in tracked_files(root):
        if rel.endswith("package.json"):
            data = json.loads((Path(root) / rel).read_text(encoding="utf-8"))
            for key in ("dependencies", "devDependencies"):
                for n in data.get(key, {}):
                    names[norm(n)] = rel
    return names


def covered(path, entries):
    return any(fnmatch.fnmatchcase(path, g) for e in entries for g in e.get("dosyalar", []))


def check(register, files, packages):
    """(hatalar, sorunlular) döndürür."""
    entries = register.get("varliklar", [])
    errors = []
    ids = set()
    for e in entries:
        eid = e.get("id", "?")
        missing = [k for k in REQUIRED if k not in e]
        if missing:
            errors.append(f"{eid}: eksik alan {', '.join(missing)}")
            continue
        if eid in ids:
            errors.append(f"{eid}: yinelenen id")
        ids.add(eid)
        if e["ticari_kullanim"] not in COMMERCIAL:
            errors.append(f"{eid}: ticari_kullanim değeri geçersiz ({e['ticari_kullanim']})")
        if str(e["lisans"]).strip().lower() in UNKNOWN_LICENSE and e["durum"] != "sorunlu":
            errors.append(f"{eid}: lisans bilinmiyor ama durum 'sorunlu' değil")
        if (
            e["ticari_kullanim"] != "evet"
            and e["durum"] != "sorunlu"
            and e["kategori"] != "service"
            and e["id"] != "model-piper-tr"
        ):
            errors.append(f"{eid}: ticari kullanım açık değil ama durum 'sorunlu' işaretlenmemiş")
    for path in files:
        if ASSET_EXT.search(path) and not covered(path, entries):
            errors.append(f"KAYITSIZ VARLIK: {path}")
    registered = {norm(e["paket"]): e for e in entries if e.get("paket")}
    for name, src in sorted(packages.items()):
        e = registered.get(name)
        if e is None:
            errors.append(f"LİSANSSIZ BAĞIMLILIK: {name} ({src}) kayıtta yok")
        elif str(e["lisans"]).strip().lower() in UNKNOWN_LICENSE:
            errors.append(f"LİSANSSIZ BAĞIMLILIK: {name} lisansı belirsiz")
    for name in registered:
        if name not in packages:
            errors.append(f"bayat kayıt: paket {name} artık bağımlılıklarda yok")
    problems = [e for e in entries if e.get("durum") == "sorunlu" or e.get("ticari_kullanim") in ("hayir", "belirsiz")]
    return errors, problems


def table(problems):
    rows = ["| Varlık | Lisans | Ticari | Not | Alternatif |", "|---|---|---|---|---|"]
    for e in problems:
        cell = lambda s: str(s).replace("|", "/").replace("\n", " ")
        rows.append(
            f"| {cell(e['ad'])} | {cell(e['lisans'])} | {e['ticari_kullanim']} | {cell(e.get('not', ''))} | {cell(e.get('alternatif', ''))} |"
        )
    return "\n".join(rows)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    register = json.loads(REGISTER.read_text(encoding="utf-8"))
    errors, problems = check(register, tracked_files(), requirement_names())
    if "--tablo" in argv:
        print(table(problems))
        return 0
    gha = os.environ.get("GITHUB_ACTIONS") == "true"
    for err in errors:
        print(f"::warning title=Asset kaydı::{err}" if gha else f"HATA: {err}")
    for e in problems:
        print(f"sorunlu: {e['id']} (ticari: {e['ticari_kullanim']}, lisans: {e['lisans']})")
    print(f"{len(register['varliklar'])} kayıt, {len(errors)} hata, {len(problems)} sorunlu varlık.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
