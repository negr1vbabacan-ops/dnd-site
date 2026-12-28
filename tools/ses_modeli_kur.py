"""Bilgisayarda çalışan yedek DM sesini (Supertonic 3) kurar: kütüphaneyi yükler, modeli bir kez indirir.

    python tools/ses_modeli_kur.py                    # eksikse kur (yaklaşık 150 MB iner)
    python tools/ses_modeli_kur.py --dene ornek.wav   # kurulu sesle bir cümle okut, süresini yaz

Ücretsizdir, hesap ya da anahtar istemez. Oyun bu ses olmadan da açılır."""

import argparse
import hashlib
import http.client
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "PROJECT" / "audio" / "voices" / "supertonic-3"
LIBRARY = "sherpa-onnx==2.0.4"
#: Kütüphanenin Windows paketleri (PyPI'deki yol, SHA-256): önce Python sürümüne bağlı olan, sonra ortak olan.
CORE = (
    "17/1c/c257f40d17c228c627961f7d65fbb2aa4397c7393cb6779b99eeb32f9947/sherpa_onnx_core-2.0.4-py3-none-win_amd64.whl",
    "c4ae7a06bedc35b52f1278c2dbddd5d33758ae0573a11357bcf87577c8502574",
)
WHEELS = {
    (3, 12): (
        "3a/a0/496e2d83b04c884fe992bcccce93fc586b11769de85df724111fac96cfec/"
        "sherpa_onnx-2.0.4-cp312-cp312-win_amd64.whl",
        "ede4c032ce527c953138c226e91228ed987c790987b7ac8c11b37da37ef66779",
    ),
    (3, 13): (
        "2a/75/c07ceae87b318f2dd462fb43914a4311ec2b050897a3708b603a390b724e/"
        "sherpa_onnx-2.0.4-cp313-cp313-win_amd64.whl",
        "b2ebde323122c5fc999fc12c86c928366345821b919055b6b46e5d172fea17c8",
    ),
}
#: PyPI ve aynaları. 28.12'de oyunun PC'sinde PyPI ile GitHub'ın indirme sunucuları kesiliyordu; özet denetimi
#: aynadan başka bir dosya gelmesini engeller.
PACKAGE_HOSTS = (
    "https://files.pythonhosted.org/packages/",
    "https://pypi.tuna.tsinghua.edu.cn/packages/",
    "https://mirrors.cloud.tencent.com/pypi/packages/",
)
NAME = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
MODEL_PAGE = f"https://huggingface.co/csukuangfj2/{NAME}/resolve/main/"
MODEL_FILES = {
    "LICENSE": "0dfe0d0ba84416fe3879d9a34f4909d8d0137c78d1e95834177b0414ac096fa2",
    "duration_predictor.int8.onnx": "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db",
    "text_encoder.int8.onnx": "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff",
    "tts.json": "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09",
    "unicode_indexer.bin": "8402ca48e5189a8950138580b0fff64db6f072f24ac07cd54ba8b2fbb9883b30",
    "vector_estimator.int8.onnx": "20cd86fa5c6effedfda0e7cffe5b0569ca401c440a0c3a1d72bf39286c0db3fd",
    "vocoder.int8.onnx": "e923d60f53f95eb1ce235f1dc33ec56d9c057823c96fa6f8acf98f32b0da6152",
    "voice.bin": "67d5209b0ee8ce6c74105ffbe12fe6a7628aea3b4ba2fcb308a4a67938a93ce8",
}
#: Aynı model tek dosyada; Hugging Face'e ulaşılamazsa.
ARCHIVE = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{NAME}.tar.bz2"
ARCHIVE_SHA256 = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
LOG = ROOT / "PLAYTEST_LOGS" / "ses-modeli.log"
LINE = "Yağmur dinmeden yola çıkmayalım. Köprünün orada bizi bekliyorlar."


def fetch(urls, path, sha256):
    """Dosyayı adreslerden sırayla dener; yalnız özeti tutan dosyayı kabul eder."""
    problem = None
    for url in urls:
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=30) as source, open(path, "wb") as out:
                while block := source.read(1 << 20):
                    digest.update(block)
                    out.write(block)
        except (OSError, http.client.HTTPException) as error:
            problem = error
            continue
        if digest.hexdigest() == sha256:
            return
        problem = ValueError("inen dosya beklenen dosya değil")
    raise problem


def install_model(target=TARGET, page=MODEL_PAGE, files=MODEL_FILES, archive=ARCHIVE, archive_sha256=ARCHIVE_SHA256):
    """Modeli indirir, özetlerini denetler ve ancak eksiksizse yerine koyar."""
    if target.is_dir():
        return
    part = target.with_name(target.name + ".indiriliyor")
    shutil.rmtree(part, ignore_errors=True)
    model = part / "model"
    model.mkdir(parents=True)
    try:
        try:
            for name, sha256 in files.items():
                fetch([page + name], model / name, sha256)
        except (OSError, ValueError, http.client.HTTPException):
            fetch([archive], part / "model.tar.bz2", archive_sha256)
            with tarfile.open(part / "model.tar.bz2") as bundle:
                bundle.extractall(part / "acilan", filter="data")
            model = next((part / "acilan").iterdir())
        model.rename(target)
    finally:
        shutil.rmtree(part, ignore_errors=True)


def install_library():
    """``sherpa_onnx`` yüklü değilse bu Python'a kurar."""
    if subprocess.run([sys.executable, "-c", "import sherpa_onnx"], capture_output=True).returncode == 0:
        return
    pip = [sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check"]
    wheel = WHEELS.get(sys.version_info[:2]) if platform.machine() == "AMD64" else None
    if not wheel:
        subprocess.run([*pip, "--only-binary=:all:", LIBRARY], check=True)
        return
    with tempfile.TemporaryDirectory() as folder:
        paths = []
        for address, sha256 in (CORE, wheel):
            paths.append(Path(folder) / address.rsplit("/", 1)[-1])
            fetch([host + address for host in PACKAGE_HOSTS], paths[-1], sha256)
        subprocess.run([*pip, "--no-index", "--no-deps", *map(str, paths)], check=True)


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
    except (
        OSError,
        ValueError,
        StopIteration,
        http.client.HTTPException,
        tarfile.TarError,
        subprocess.CalledProcessError,
    ) as error:
        report(f"UYARI: yedek ses modeli kurulamadı ({type(error).__name__}: {error}). Oyun yine açılır.")
        return 1
    report("Yedek ses modeli hazır.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
