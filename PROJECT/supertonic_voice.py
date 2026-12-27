"""Bu bilgisayarda üretilen yedek ses: Supertonic 3 (Türkçe, internetsiz, ücretsiz).

Gemini ve Fish cevap vermeyince konuşur; Windows'un tek Türkçe sesinden önce gelir. Model depoda değildir:
``tools/ses_modeli_kur.py`` indirir, oyunu başlatan dosya da onu çağırır. Model ya da ``sherpa_onnx`` yoksa bu
servis sessizce atlanır. Model OpenRAIL-M lisanslıdır (kötüye kullanım yasağı); çalıştıran kütüphane Apache-2.0."""

import logging
import os
import re
import struct
from array import array
from asyncio import get_running_loop, wait_for
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import monotonic

from voice_output import delivery, supertonic_library, supertonic_voice, trim_silence
from voice_stream import pcm_wav

MODEL_DIR = Path(__file__).parent / "audio" / "voices" / "supertonic-3"
MODEL_FILES = (
    "duration_predictor.int8.onnx",
    "text_encoder.int8.onnx",
    "vector_estimator.int8.onnx",
    "vocoder.int8.onnx",
    "tts.json",
    "unicode_indexer.bin",
    "voice.bin",
)
STEPS = 8  # modelin önerdiği değer; 4 adım iki kat hızlı ama daha pürüzlü
SPEED = 1.1
PAUSE_MS = 180
SENTENCE_TIMEOUT = 12.0
COOLDOWN = 60

LOG = logging.getLogger("vaelthar.voice")


def installed() -> bool:
    return all((MODEL_DIR / name).is_file() for name in MODEL_FILES)


def catalog() -> dict[str, int]:
    """Ses adı -> karışım dosyasındaki sıra."""
    library = supertonic_library()
    return {voice["id"]: n for n, voice in enumerate(library["female"] + library["male"])}


def mixed_voices(raw: bytes) -> bytes:
    """Hazır seslerin dosyasından bütün karışımları taşıyan aynı biçimde dosya.

    Başlık altı tam sayıdır (iki tablonun ölçüleri; ilki ses sayısı), ardından iki tablo float32 olarak gelir."""
    dims = struct.unpack_from("<6q", raw)
    count, sizes = dims[0], (dims[1] * dims[2], dims[4] * dims[5])
    if dims[3] != count or len(raw) != 48 + 4 * count * sum(sizes):
        raise ValueError("unexpected voice file")
    library, at, tables = supertonic_library(), 48, []
    voices = library["female"] + library["male"]
    for size in sizes:
        rows = [struct.unpack_from(f"<{size}f", raw, at + 4 * size * n) for n in range(count)]
        at += 4 * size * count
        for voice in voices:
            parts = [rows[sid] for sid in voice["sids"]]
            tables.append(struct.pack(f"<{size}f", *(sum(column) / len(parts) for column in zip(*parts))))
    head = struct.pack("<6q", len(voices), dims[1], dims[2], len(voices), dims[4], dims[5])
    return head + b"".join(tables)


def load_engine():
    import sherpa_onnx

    mixed = MODEL_DIR / "voice-vaelthar.bin"
    mixed.write_bytes(mixed_voices((MODEL_DIR / "voice.bin").read_bytes()))
    paths = [str(MODEL_DIR / name) for name in MODEL_FILES[:-1]] + [str(mixed)]
    model = sherpa_onnx.OfflineTtsModelConfig(
        supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(*paths),
        num_threads=max(1, min(4, (os.cpu_count() or 2) - 1)),  # oyun sunucusuna çekirdek kalsın
    )
    tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=model))

    def speak(text: str, voice: int, speed: float) -> tuple[int, bytes]:
        config = sherpa_onnx.GenerationConfig()
        config.sid, config.num_steps, config.speed, config.extra = voice, STEPS, speed, {"lang": "tr"}
        audio = tts.generate(text, config)
        return audio.sample_rate, array("h", (int(max(-1, min(1, x)) * 32767) for x in audio.samples)).tobytes()

    return speak


def spoken_parts(segments) -> list[tuple[str, int, float]]:
    """(cümle, ses, hız) listesi: ses ilk cümle biter bitmez başlasın diye söz cümle cümle üretilir."""
    voices, parts = catalog(), []
    for actor, line, *mood in segments:
        # Model <laugh> gibi etiketleri ses olarak çalar; sahne metni bunu yapamasın.
        text = line.translate(str.maketrans({c: " " for c in "<>[]"}))
        speed = SPEED * (1 + delivery(actor, *mood).get("rate", 0) / 100)
        for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
            if re.search(r"\w", sentence):
                parts.append((sentence, voices[supertonic_voice(actor)], speed))
    return parts


class SupertonicVoice:
    def __init__(self, load=load_engine):
        self._load, self._speak = load, None
        self._worker = ThreadPoolExecutor(1, thread_name_prefix="supertonic")
        self.retry_after = 0

    def _say(self, part) -> tuple[int, bytes]:
        if self._speak is None:
            self._speak = self._load()
        rate, pcm = self._speak(*part)
        return rate, trim_silence(pcm_wav(rate, pcm))[44:] + bytes(2 * (rate * PAUSE_MS // 1000))

    async def stream(self, segments, feed) -> bool:
        """Cümleler üretildikçe ``feed(hız, pcm)`` ile verilir. ``False``: ses hiç gelmedi ya da yarıda kesildi."""
        parts = spoken_parts(segments) if installed() and monotonic() >= self.retry_after else []
        try:
            for part in parts:
                job = get_running_loop().run_in_executor(self._worker, self._say, part)
                feed(*await wait_for(job, SENTENCE_TIMEOUT))
        except (ImportError, OSError, RuntimeError, ValueError, TimeoutError) as error:
            LOG.warning("supertonic_failed: %s", type(error).__name__)
            self.retry_after = monotonic() + COOLDOWN
            return False
        return bool(parts)

    async def synthesize(self, segments) -> bytes | None:
        heard, rates = bytearray(), []

        def feed(rate, pcm):
            rates.append(rate)
            heard.extend(pcm)

        return pcm_wav(rates[0], bytes(heard)) if await self.stream(segments, feed) else None
