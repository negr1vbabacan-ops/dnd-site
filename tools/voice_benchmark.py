"""Isolated, reproducible Turkish TTS benchmark harness & blind listening pack."""

import argparse
import asyncio
import json
import os
import random
import sys
import time
import tracemalloc
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "PROJECT"
OUT_DIR = ROOT / "work" / "voice_benchmark"
sys.path.insert(0, str(PROJECT))

SENTENCES = [
    ("narration", "Geçidin demir kapağına yağmur vuruyor; aşağıdan soğuk bir hava yükseliyor."),
    ("narration", "Meşalenin titrek ışığı taş duvarlardaki eski oyma izlerini aydınlatıyor."),
    ("narration", "Vadinin ötesinde çan kulesi sisin içinde zar zor seçiliyor."),
    ("dialogue", "Selma başını kaldırıp sana baktı: \"Bu kapak açık kalırsa dere evlere dolacak.\""),
    ("dialogue", "Darius elini kılıcının kabzasına koydu: \"İçeri gireceksek yavaş gidelim.\""),
    ("dialogue", "Hancı tezgâhı silerken homurdandı: \"Bu saatte gelen yolcu hayra alamet değildir.\""),
    ("fear", "Titreyerek geri çekildi: \"Aşağıda bir şey hareket ediyor, zincir sesi duyuyorum!\""),
    ("fear", "Karanlıktan gelen hırıltı yaklaştıkça dizlerinin bağı çözüldü."),
    ("fear", "Nefesi kesildi, feneri tutan eli zangır zangır titriyordu."),
    ("anger", "Öfkeyle bağırdı: \"Bizi burada ölüme mi terk edeceksiniz?!\""),
    ("anger", "Kızgın bir sesle masaya vurdu: \"O altını çalan her kimse bedelini ödeyecek!\""),
    ("anger", "Yüzü kıpkırmızı kesilmişti: \"Bir adım daha atarsan seni buraya gömerim!\""),
    ("sadness", "Başını öne eğdi: \"Kardeşim o geçitten bir daha hiç geri dönmedi.\""),
    ("sadness", "Sesi kısıldı, yağmurun altında taşlara bakarak sustu."),
    ("sadness", "Eski madalyonu avucunda sıktı: \"Artık çok geç, kimseyi kurtaramadık.\""),
    ("humor", "Darius sırıttı: \"Önceki mağaradan sonra üç gün zırhımdan örümcek çıkardım.\""),
    ("humor", "Ozan kaşını kaldırdı: \"Ejderhaya karşı planımız gerçekten bir parça peynir mi?\""),
    ("humor", "Cüce baltasını omzuna attı: \"Ben buna tuzak değil, ücretsiz egzersiz derim.\""),
    ("whispering", "Selma fısıldayarak yaklaştı: \"Sessiz ol, muhafızlar hemen köşenin arkasında.\""),
    ("whispering", "Usulca kulağına eğildi: \"Kapının kilidi zaten kırık, sadece itmen yeter.\""),
    ("whispering", "Nefes almadan fısıldadı: \"Işığı söndür, gölgeler bizi fark etmesin.\""),
    ("combat", "Kalkanını kaldır! Taşların arasından iki goblin fırladı!"),
    ("combat", "Çift elli kılıcını savuruyor, kıvılcımlar karanlığı yarıyor!"),
    ("combat", "Ok kıl payı omzunu sıyırdı; şimdi senin sıran, ne yapıyorsun?"),
]


def wav_duration_sec(data: bytes) -> tuple[bool, float]:
    if not (len(data) > 44 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"):
        return False, 0.0
    import io

    with wave.open(io.BytesIO(data), "rb") as w:
        frames = w.getnframes()
        rate = w.getframerate()
        return True, (frames / rate if rate else 0.0)


async def bench_winrt(items):
    from voice_output import speak_turkish

    results = []
    for idx, (cat, text) in items:
        tracemalloc.start()
        t0 = time.perf_counter()
        try:
            audio = await speak_turkish(text)
            elapsed = time.perf_counter() - t0
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            valid, dur = wav_duration_sec(audio)
            results.append(
                {
                    "idx": idx,
                    "category": cat,
                    "ok": valid,
                    "ttfb_s": round(elapsed, 3),
                    "total_s": round(elapsed, 3),
                    "audio_s": round(dur, 3),
                    "rtf": round(elapsed / dur, 3) if dur else None,
                    "bytes": len(audio),
                    "peak_kb": round(peak / 1024, 1),
                }
            )
            if valid:
                (OUT_DIR / "samples" / f"tolga_{idx:02d}_{cat}.wav").write_bytes(audio)
        except Exception as exc:
            tracemalloc.stop()
            results.append({"idx": idx, "category": cat, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return results


async def bench_edge_tts(items):
    import edge_tts

    results = []
    for idx, (cat, text) in items:
        t0 = time.perf_counter()
        ttfb = None
        chunks = bytearray()
        try:
            comm = edge_tts.Communicate(text, "tr-TR-AhmetNeural")
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    if ttfb is None:
                        ttfb = time.perf_counter() - t0
                    chunks.extend(chunk["data"])
            elapsed = time.perf_counter() - t0
            out = bytes(chunks)
            (OUT_DIR / "samples" / f"edge_ahmet_{idx:02d}_{cat}.mp3").write_bytes(out)
            results.append(
                {
                    "idx": idx,
                    "category": cat,
                    "ok": len(out) > 1000,
                    "ttfb_s": round(ttfb or elapsed, 3),
                    "total_s": round(elapsed, 3),
                    "bytes": len(out),
                    "format": "mp3",
                }
            )
        except Exception as exc:
            results.append({"idx": idx, "category": cat, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return results


async def bench_gemini_charon(items):
    from gemini_voice import GeminiVoice

    env_path = (
        Path.home()
        / "Documents"
        / "Codex"
        / "2026-12-08"
        / "referenced-chatgpt-conversation-this-is-an"
        / "work"
        / "private"
        / ".env"
    )
    if not os.environ.get("GEMINI_API_KEY") and env_path.is_file():
        for line in env_path.read_text(encoding="utf-8-sig").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() == "GEMINI_API_KEY" and v.strip():
                os.environ["GEMINI_API_KEY"] = v.strip().strip("\"'")
    if not os.environ.get("GEMINI_API_KEY"):
        return [{"ok": False, "error": "BLOCKED: GEMINI_API_KEY missing"}]
    os.environ.update(VAELTHAR_FREE_TIER="gemini", VAELTHAR_CHARON="yes")
    gv = GeminiVoice()
    results = []
    for idx, (cat, text) in items:
        t0 = time.perf_counter()
        audio = await gv.synthesize((("dm", text),))
        elapsed = time.perf_counter() - t0
        if audio:
            valid, dur = wav_duration_sec(audio)
            (OUT_DIR / "samples" / f"charon_{idx:02d}_{cat}.wav").write_bytes(audio)
            results.append(
                {
                    "idx": idx,
                    "category": cat,
                    "ok": valid,
                    "ttfb_s": round(elapsed, 3),
                    "total_s": round(elapsed, 3),
                    "audio_s": round(dur, 3),
                    "rtf": round(elapsed / dur, 3) if dur else None,
                    "bytes": len(audio),
                }
            )
        else:
            results.append(
                {
                    "idx": idx,
                    "category": cat,
                    "ok": False,
                    "total_s": round(elapsed, 3),
                    "error": "No audio / 503 / timeout",
                }
            )
    return results


def build_blind_pack():
    blind_dir = OUT_DIR / "blind_listening"
    blind_dir.mkdir(parents=True, exist_ok=True)
    samples_dir = OUT_DIR / "samples"
    providers = {}
    for p in sorted(samples_dir.iterdir()):
        prefix = p.name.split("_")[0]
        providers.setdefault(prefix, []).append(p)
    labels = ["Voice_A", "Voice_B", "Voice_C", "Voice_D"]
    keys = list(providers.keys())
    random.Random(42).shuffle(keys)
    mapping = {}
    for label, prov in zip(labels, keys):
        mapping[label] = prov
        for f in providers[prov]:
            suffix = "_".join(f.name.split("_")[1:])
            (blind_dir / f"{label}_{suffix}").write_bytes(f.read_bytes())
    (blind_dir / "BLIND_KEY.json").write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    (blind_dir / "EVALUATION_SHEET.md").write_text(
        "# Kor Dinleme Degerlendirme Formu\n\n"
        "Her ses etiketi (`Voice_A`, `Voice_B`, `Voice_C`) icin 1-5 arasi puanlayin:\n"
        "- Turkce telaffuz\n- Dogallik\n- Karizma\n- Duygusal inandiricilik\n"
        "- Anlatici uygunlugu\n- Dinleme yorgunlugu (5 = hic yormuyor)\n- Ses tutarliligi\n",
        encoding="utf-8",
    )
    return mapping


async def main(smoke: bool):
    (OUT_DIR / "samples").mkdir(parents=True, exist_ok=True)
    winrt_items = list(enumerate(SENTENCES, 1)) if not smoke else list(enumerate(SENTENCES[:8], 1))
    edge_items = [(1, SENTENCES[0]), (7, SENTENCES[6]), (19, SENTENCES[18]), (22, SENTENCES[21])]
    gemini_items = [(1, SENTENCES[0]), (19, SENTENCES[18]), (22, SENTENCES[21])]

    report = {
        "microsoft_tolga_winrt": await bench_winrt(winrt_items),
        "edge_tts_ahmet": await bench_edge_tts(edge_items),
        "gemini_charon": await bench_gemini_charon(gemini_items),
        "elevenlabs_brian": {"status": "BLOCKED", "reason": "ELEVENLABS_API_KEY missing"},
        "piper_fallback": {"status": "BLOCKED", "reason": "piper package/model not installed"},
        "ema_lightning": {"status": "BLOCKED", "reason": "no local model or authorized endpoint"},
    }
    mapping = build_blind_pack()
    report["blind_mapping_keys"] = list(mapping.keys())
    (OUT_DIR / "benchmark_results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in report.items()}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true", default=True)
    args = parser.parse_args()
    asyncio.run(main(smoke=args.smoke))
