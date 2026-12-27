"""Yedek ses servisindeki (Fish) seslerin çalıştığını ve cinsiyetini ölçer: her sese bir cümle okutur, perdesini yazar.

    python tools/fish_voice_check.py --env PROJECT/.env [--out klasor]

Ücretsiz modeli kullanır, ses başına bir istek gider. Ortanca perde (F0) erkekte çoğu kez 165 Hz'in altında,
kadında üstündedir; bu yalnız kaba bir denetimdir, sesi beğenmek için dinlemek gerekir.
"""

import argparse
import io
import os
import statistics
import sys
import time
import wave
from array import array
from pathlib import Path

import httpx
from stt_benchmark import load_keys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "PROJECT"))
from fish_voice import ENDPOINT, FREE_MODEL, normalized_wav  # noqa: E402
from voice_output import fish_library  # noqa: E402

LINE = "Yağmur dinmeden yola çıkmayalım. Köprünün orada bizi bekliyorlar."


def pitch(raw: bytes) -> float:
    """Median F0 in Hz over the voiced 40 ms frames; 0 when nothing is voiced."""
    with wave.open(io.BytesIO(raw)) as wav:
        rate, frames = wav.getframerate(), array("h", wav.readframes(wav.getnframes()))
    step = max(1, rate // 8000)
    samples = [sum(frames[i : i + step]) / step for i in range(0, len(frames) - step, step)]
    rate //= step
    size, found = rate // 25, []
    loud = max(map(abs, samples), default=0) * 0.15
    for start in range(0, len(samples) - 2 * size, size * 2):
        part = samples[start : start + 2 * size]
        if max(map(abs, part)) < loud:
            continue
        energy = sum(x * x for x in part[:size]) or 1
        scores = {}
        for lag in range(rate // 350, rate // 70):
            other = part[lag : lag + size]
            power = sum(x * x for x in other) or 1
            scores[lag] = sum(a * b for a, b in zip(part, other)) / (energy * power) ** 0.5
        best = max(scores.values())
        if best > 0.7:
            # Katları da aynı puanı alır; en kısa gecikme asıl perdedir.
            found.append(rate / next(lag for lag, score in scores.items() if score > best * 0.93))
    return statistics.median(found) if found else 0.0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    load_keys(args.env)
    for gender, voices in fish_library().items():
        for voice in voices:
            for _ in range(3):
                answer = httpx.post(
                    ENDPOINT,
                    timeout=30,
                    headers={"Authorization": f"Bearer {os.environ['FISH_AUDIO_API_KEY']}", "model": FREE_MODEL},
                    json={"text": LINE, "language": "tr", "format": "wav", "reference_id": voice["id"]},
                )
                if answer.status_code != 429:
                    break
                time.sleep(15)
            if answer.status_code != 200:
                print(f"{gender:6} {voice['title']:28} {voice['id'][:8]} HATA {answer.status_code}")
                continue
            audio = normalized_wav(answer.content)
            if args.out:
                args.out.mkdir(parents=True, exist_ok=True)
                (args.out / f"{gender}-{voice['title']}.wav").write_bytes(audio)
            print(f"{gender:6} {voice['title']:28} {voice['id'][:8]} {pitch(audio):5.0f} Hz", flush=True)


if __name__ == "__main__":
    main()
