"""Türkçe STT ölçümü: korumalar (çevrimdışı) ve sağlayıcı kıyası (anahtarlı, isteğe bağlı).

Çevrimdışı (varsayılan, ağ ve anahtar gerekmez):
    python tools/stt_benchmark.py
  Gerçek oturumda görülen bozuk çıktıları (insajt zaratmak, uydurma "izlediğiniz için
  teşekkürler", sessizlikte "Altyazı M.K.") korumadan geçirir ve ne kadarının düzeldiğini yazar.

Sağlayıcı kıyası (kendi makinende, ücretsiz Groq anahtarınla; günlük 100 istek kotasını harcar):
    python tools/stt_benchmark.py --audio-dir ses_ornekleri
  Klasörde `ad.wav` + `ad.txt` (beklenen cümle) çiftleri olmalı. Her model (large-v3, turbo)
  ve prompt açık/kapalı için WER ve gecikme (ms) tablosu çıkar. Ses kaydı commit edilmez.
"""

import argparse
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "PROJECT"))
import server_stt as stt  # noqa: E402

# (Whisper'ın döndürdüğü metin + segmentler, oyuncunun gerçekte söylediği)
CASES = [
    (
        "insajt zaratmak istiyorum",
        [{"text": "insajt zaratmak istiyorum", "no_speech_prob": 0.05, "avg_logprob": -0.5}],
        "Insight zar atmak istiyorum",
    ),
    (
        "pörsepşın zarı atayım",
        [{"text": "pörsepşın zarı atayım", "no_speech_prob": 0.05, "avg_logprob": -0.6}],
        "Perception zarı atayım",
    ),
    ("d yirmi atıyorum", [{"text": "d yirmi atıyorum", "no_speech_prob": 0.02, "avg_logprob": -0.3}], "d20 atıyorum"),
    (
        "Kapıyı açıyorum. İzlediğiniz için teşekkürler.",
        [
            {"text": "Kapıyı açıyorum.", "no_speech_prob": 0.02, "avg_logprob": -0.3},
            {"text": "İzlediğiniz için teşekkürler.", "no_speech_prob": 0.35, "avg_logprob": -0.6},
        ],
        "Kapıyı açıyorum.",
    ),
    (
        "İzlediğiniz için teşekkür ederim.",
        [{"text": "İzlediğiniz için teşekkür ederim.", "no_speech_prob": 0.1, "avg_logprob": -0.4}],
        "",
    ),
    ("Altyazı M.K.", [{"text": "Altyazı M.K.", "no_speech_prob": 0.0, "avg_logprob": -0.4}], ""),
    (
        "evet evet evet evet evet evet",
        [
            {
                "text": "evet evet evet evet evet evet",
                "no_speech_prob": 0.3,
                "avg_logprob": -0.4,
                "compression_ratio": 3.1,
            }
        ],
        "",
    ),
    ("alo diyem kardeşim", [{"text": "alo diyem kardeşim", "no_speech_prob": 0.5, "avg_logprob": -1.3}], ""),
    (
        "Selma kapıyı yavaşça itiyor.",
        [{"text": "Selma kapıyı yavaşça itiyor.", "no_speech_prob": 0.01, "avg_logprob": -0.2}],
        "Selma kapıyı yavaşça itiyor.",
    ),
]


def guard(text, segments):
    try:
        kept = stt.trusted_text(text, segments, stt.build_prompt())
    except stt.STTUnavailable:
        kept = ""
    return stt.repair_terms(kept) if kept else ""


def offline():
    good = 0
    print(f"{'ham Whisper çıktısı':45} | {'korumadan sonra':32} | beklenen")
    for raw, segments, expected in CASES:
        out = guard(raw, segments)
        ok = out == expected
        good += ok
        print(f"{raw[:45]:45} | {out[:32]:32} | {expected[:30] or '(boş = reddet)'} {'✓' if ok else '✗'}")
    raw_ok = sum(raw == expected for raw, _, expected in CASES)
    print(f"\nHam çıktı doğru: {raw_ok}/{len(CASES)}  ·  koruma sonrası doğru: {good}/{len(CASES)}")
    print("\nPrompt (", len(stt.build_prompt()), "karakter ):", stt.build_prompt())
    return 0 if good == len(CASES) else 1


def wer(reference, hypothesis):
    r, h = stt.fold(reference).split(), stt.fold(hypothesis).split()
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return d[-1] / max(1, len(r))


def online(folder):
    if not stt.available():
        print("GROQ_API_KEY yok; sağlayıcı kıyası çalıştırılamadı.")
        return 2
    clips = sorted(Path(folder).glob("*.wav"))
    if not clips:
        print("Klasörde .wav yok.")
        return 2
    print(f"{'model':28} {'prompt':7} {'WER':>6} {'medyan ms':>10} {'p95 ms':>8}")
    for model in (stt.MODEL, stt.FALLBACK_MODEL):
        for use_prompt in (True, False):
            scores, times = [], []
            for clip in clips:
                expected = clip.with_suffix(".txt").read_text(encoding="utf-8").strip()
                started = time.perf_counter()
                try:
                    response = stt.http_client().post(
                        stt.ENDPOINT,
                        headers={"Authorization": f"Bearer {stt.api_key()}"},
                        files={"file": (clip.name, clip.read_bytes(), "audio/wav")},
                        data={
                            "model": model,
                            "language": "tr",
                            "response_format": "verbose_json",
                            "temperature": "0",
                            **({"prompt": stt.build_prompt()} if use_prompt else {}),
                        },
                    )
                    body = response.json()
                except Exception as error:  # ölçüm aracı: hatayı yazıp sürdür
                    print("hata:", clip.name, type(error).__name__)
                    continue
                times.append((time.perf_counter() - started) * 1000)
                text = guard(body.get("text", ""), body.get("segments") or []) if use_prompt else body.get("text", "")
                scores.append(wer(expected, text))
                time.sleep(6.5)  # ücretsiz plan: dakikada 10 istek
            if scores:
                times.sort()
                print(
                    f"{model:28} {'evet' if use_prompt else 'hayır':7} {statistics.mean(scores):6.2%} "
                    f"{statistics.median(times):10.0f} {times[int(len(times) * 0.95) - 1]:8.0f}"
                )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audio-dir")
    args = parser.parse_args()
    sys.exit(online(args.audio_dir) if args.audio_dir else offline())
