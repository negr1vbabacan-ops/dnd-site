"""Bilgisayarda çalışan yedek DM sesini (Supertonic 3) kurar: kütüphaneyi yükler, modeli bir kez indirir.

    python tools/ses_modeli_kur.py                    # eksikse kur (yaklaşık 150 MB iner)
    python tools/ses_modeli_kur.py --dene ornek.wav   # kurulu sesle bir cümle okut, süresini yaz

Ücretsizdir, hesap ya da anahtar istemez. Oyun bu ses olmadan da açılır."""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "PROJECT" / "audio" / "voices" / "supertonic-3"
LIBRARY = "sherpa-onnx==2.0.4"
NAME = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{NAME}.tar.bz2"
SHA256 = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
LOG = ROOT / "PLAYTEST_LOGS" / "ses-modeli.log"
LINE = "Yağmur dinmeden yola çıkmayalım. Köprünün orada bizi bekliyorlar."


def fetch(url, path):
    """Dosyayı indirir ve SHA-256 özetini döner."""
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=30) as source, open(path, "wb") as out:
        while block := source.read(1 << 20):
            digest.update(block)
            out.write(block)
    return digest.hexdigest()


def install_model(target=TARGET, url=URL, sha256=SHA256):
    """Modeli indirir, özetini denetler ve ancak eksiksizse yerine koyar."""
    if target.is_dir():
        return
    part = target.with_name(target.name + ".indiriliyor")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    try:
        archive = part / "model.tar.bz2"
        if fetch(url, archive) != sha256:
            raise ValueError("inen dosya beklenen dosya değil")
        with tarfile.open(archive) as bundle:
            bundle.extractall(part, filter="data")
        next(path for path in part.iterdir() if path.is_dir()).rename(target)
    finally:
        shutil.rmtree(part, ignore_errors=True)


def install_library():
    """``sherpa_onnx`` yüklü değilse bu Python'a kurar."""
    if subprocess.run([sys.executable, "-c", "import sherpa_onnx"], capture_output=True).returncode == 0:
        return
    command = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--only-binary=:all:"]
    subprocess.run([*command, LIBRARY], check=True)


def report(line):
    """Pencereye ve kayda yazar: sonuç sonradan da görülebilsin."""
    print(f"  {line}", flush=True)
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")


def sample(path):
    sys.path.insert(0, str(ROOT / "PROJECT"))
    import asyncio

    from supertonic_voice import SupertonicVoice

    voice = SupertonicVoice()
    for label in ("ilk söz (model yüklenir)", "sonraki söz"):
        start = time.monotonic()
        audio = asyncio.run(voice.synthesize((("dm", LINE),)))
        if audio is None:
            print("Ses üretilemedi.")
            return 1
        print(f"{label}: {time.monotonic() - start:.1f} sn")
    path.write_bytes(audio)
    print(f"Yazıldı: {path}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dene", type=Path, metavar="WAV", help="kurulu sesle bir cümle okut")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if args.dene:
        return sample(args.dene)
    try:
        if not TARGET.is_dir():
            report("Yedek ses modeli arkada bir kez indiriliyor (yaklaşık 150 MB); oyun beklemez.")
        install_library()
        install_model()
    except (OSError, ValueError, StopIteration, tarfile.TarError, subprocess.CalledProcessError) as error:
        report(f"UYARI: yedek ses modeli kurulamadı ({type(error).__name__}: {error}). Oyun yine açılır.")
        return 1
    report("Yedek ses modeli hazır.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
