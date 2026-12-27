"""Türkçe STT ölçümü: korumalar (çevrimdışı) ve sağlayıcı kıyası (anahtarlı, isteğe bağlı).

Çevrimdışı (varsayılan, ağ ve anahtar gerekmez):
    python tools/stt_benchmark.py
  Gerçek oturumda görülen bozuk çıktıları (insajt zaratmak, uydurma "izlediğiniz için
  teşekkürler", sessizlikte "Altyazı M.K.") korumadan geçirir ve ne kadarının düzeldiğini yazar.

Sağlayıcı kıyası (kendi makinende, ücretsiz anahtarlarla):
    python tools/stt_benchmark.py --audio-dir ses_ornekleri --env PROJECT/.env
  Klasör boşsa klipleri kendi hazırlar: oyunda yanlış yazılan cümleleri Fish'in ücretsiz sesleri okur, yanına
  FLEURS'ten gerçek konuşmacılar eklenir. Her motor aynı klipleri yazar; yaklaşık 28 klip ve motor başına bir
  istek (whisper-large-v3'te iki) gider. Kendi kaydını denemek için klasöre `insan99.wav` + `insan99.txt` koy.
  Ses kaydı commit edilmez.
"""

import argparse
import io
import json
import os
import random
import statistics
import subprocess
import sys
import tarfile
import threading
import time
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "PROJECT"))
import gemini_stt  # noqa: E402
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


#: (oyuncunun sözü, DM'in ondan önceki sözü). İlk beşi 27 Aralık 2026'daki gerçek oyunda yanlış yazılanlardır.
GAME_LINES = [
    ("Efendim mi?", "Efendim kâşif, buyur dinliyorum seni. Hangi konuyu merak etmiştin?"),
    ("Şu an neredeyiz DM?", 'Selma manivelayı rayın paslı dişlisine dayayıp sıkarak "Selma benim," der.'),
    (
        "Eski bakım geçidinden değil.",
        "Korvath'ın yokuş dibindeki eski bakım geçidindeyiz, su da kapıya dayanmak üzere.",
    ),
    (
        "Merdivenlerden inmiyorum, çalılıkların arasına gitmek istiyorum.",
        "Eski geçit değilse bile su kapıya dayanıyor.",
    ),
    ("Tekneden iniyorum.", "Orlim iskeleye doğru bir adım atıp halatı bağlıyor."),
    ("DM kardeşim.", "Kapının yanında bir çan ve bir fener var."),
    ("Korsana yaklaşıyorum.", "Silahlı korsan elini demir kilitli kapağa bastırıyor."),
    ("Selma, sen kimsin?", "İyiyim dostum, sen nasılsın? Oyuna devam edelim."),
    ("Perception zarı atabilir miyim?", "Karanlık gölgeler ve dal hışırtıları var."),
    ("Kim o?", "Çalıların arkasından bir ses geliyor."),
    ("Hayır.", "Kapağı açmamı ister misin?"),
    ("DM, kardeşimin adı neydi?", "Nesvar baltasını iskeleye dayıyor."),
    ("Darius'a halatı uzat diyorum.", "Darius halatı topluyor."),
    ("Ne dedin, anlamadım.", "Halka sağlam. Sen suya bak."),
    ("Nesvar'a güvenmiyorum.", "Nesvar baltasını indirip sana bakıyor."),
    ("Bekle, önce feneri alayım.", "Su basamakları yalıyor."),
]
NAMES = ["Darius", "Selma", "Korvath", "Karanlık Geçit", "Nesvar", "Orlim", "Mira", "Dorvan"]
#: Oyunun Fish sesleri; her cümle sırayla birine okutulur.
READERS = (
    "256661d57dac41e49d2e2e584f0532b4",
    "8257f4d6d6334d9bb1603bfcd815e707",
    "cbf6149e0ebd409bb021c05e68e4f089",
    "8ee27f84226c4a15881fa68e7b9a2b2a",
)
#: FLEURS (Google, CC BY 4.0): Türkçe konuşan gerçek insanların okuduğu cümleler. Arşivin yalnız başı okunur.
FLEURS = "https://storage.googleapis.com/xtreme_translations/FLEURS102/tr_tr.tar.gz"
HUMANS = 12


def quiet_mic(raw: bytes) -> bytes:
    """Temiz sesi kısık bir oda mikrofonuna benzetir: düşük seviye, arka uğultu, başta ve sonda sessizlik."""
    from fish_voice import normalized_wav

    with wave.open(io.BytesIO(normalized_wav(raw))) as wav:
        rate, frames = wav.getframerate(), array("h", wav.readframes(wav.getnframes()))
    loudest = max(map(abs, frames), default=1) or 1
    noise, low, out = random.Random(1), 0.0, array("h")
    for sample in [0] * int(rate * 0.25) + list(frames) + [0] * int(rate * 0.5):
        low = low * 0.9 + noise.gauss(0, 60)
        out.append(int(sample * 9000 / loudest + low))
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes(out.tobytes())
    return data.getvalue()


def pcm16(raw: bytes) -> bytes:
    """FLEURS dosyaları 32 bit kayan noktalıdır; servisler 16 bit bekler."""
    place = raw.index(b"data")
    floats = array("f", raw[place + 8 : place + 8 + (len(raw) - place - 8) // 4 * 4])
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        wav.writeframes(array("h", (int(max(-1, min(1, x)) * 32767) for x in floats)).tobytes())
    return data.getvalue()


def prepare(folder: Path):
    """Ölçüm kliplerini bir kez hazırlar: ``ad.wav``, ``ad.txt`` ve oyun cümlelerinde ``ad.dm`` (DM'in son sözü)."""
    folder.mkdir(parents=True, exist_ok=True)

    def save(name, audio, said, before=""):
        (folder / f"{name}.wav").write_bytes(audio)
        (folder / f"{name}.txt").write_text(said, encoding="utf-8")
        (folder / f"{name}.dm").write_text(before, encoding="utf-8")

    for index, (said, before) in enumerate(GAME_LINES):
        if (folder / f"oyun{index:02}.wav").exists():
            continue
        for _ in range(4):
            answer = httpx.post(
                "https://api.fish.audio/v1/tts",
                timeout=30,
                headers={"Authorization": f"Bearer {os.environ['FISH_AUDIO_API_KEY']}", "model": "s3-pro-free"},
                json={"text": said, "language": "tr", "format": "wav", "reference_id": READERS[index % len(READERS)]},
            )
            if answer.status_code == 200:
                save(f"oyun{index:02}", quiet_mic(answer.content), said, before)
                break
            print("Fish", index, answer.status_code)
            time.sleep(15)
    if len(list(folder.glob("insan*.wav"))) >= HUMANS:
        return
    sentences, count = {}, 0
    with httpx.stream("GET", FLEURS, timeout=60) as source:
        with tarfile.open(fileobj=Pipe(source.iter_bytes()), mode="r|gz") as archive:
            for member in archive:
                if member.name.endswith("dev.tsv"):
                    for line in archive.extractfile(member).read().decode("utf-8").splitlines():
                        row = line.split("\t")
                        if int(row[5]) < 16000 * 7:
                            sentences[row[1]] = row[2]
                elif (said := sentences.get(member.name.rsplit("/", 1)[-1])) and member.isfile():
                    save(f"insan{count:02}", pcm16(archive.extractfile(member).read()), said)
                    count += 1
                    if count == HUMANS:
                        return


class Pipe:
    """Ağdan gelen parçaları ``tarfile``ın okuyabileceği tek yönlü dosyaya çevirir."""

    def __init__(self, chunks):
        self.chunks, self.rest = chunks, b""

    def read(self, size):
        while len(self.rest) < size and (chunk := next(self.chunks, b"")):
            self.rest += chunk
        out, self.rest = self.rest[:size], self.rest[size:]
        return out


RECORDER_PAGE = """<script>(async () => {
  const audio = new AudioContext();
  const clip = await audio.decodeAudioData(await (await fetch("/clip")).arrayBuffer());
  const out = audio.createMediaStreamDestination(), player = audio.createBufferSource();
  player.buffer = clip; player.connect(out);
  const recorder = new MediaRecorder(out.stream, {mimeType: "audio/webm;codecs=opus", audioBitsPerSecond: 32000});
  const parts = [];
  recorder.ondataavailable = event => parts.push(event.data);
  recorder.onstop = () => fetch("/webm", {method: "POST", body: new Blob(parts)});
  player.onended = () => setTimeout(() => recorder.stop(), 300);
  recorder.start(250); player.start();
})()</script>"""


def record_in_browser(folder: Path, browser: str, name: str):
    """Oyunun gönderdiği biçimi üretir: klibi gerçek Chrome'un MediaRecorder'ı webm/opus olarak kaydeder."""
    source, done = folder / f"{name}.wav", threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            page = self.path != "/clip"
            self.send_response(200)
            self.send_header("Content-Type", "text/html" if page else "audio/wav")
            self.end_headers()
            self.wfile.write(RECORDER_PAGE.encode() if page else source.read_bytes())

        def do_POST(self):
            audio = self.rfile.read(int(self.headers["Content-Length"]))
            (folder / f"tarayici-{name}.webm").write_bytes(audio)
            (folder / f"tarayici-{name}.txt").write_text(source.with_suffix(".txt").read_text("utf-8"), "utf-8")
            self.send_response(200)
            self.end_headers()
            done.set()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        flags = ["--headless=new", "--autoplay-policy=no-user-gesture-required", "--no-first-run"]
        flags += ["--no-sandbox"] if sys.platform.startswith("linux") else []
        window = subprocess.Popen(
            [browser, *flags, f"--user-data-dir={profile}", f"http://127.0.0.1:{server.server_port}/"]
        )
        print("tarayıcı kaydı:", "tamam" if done.wait(40) else "OLMADI")
        window.terminate()
        window.wait(10)
    server.shutdown()


def ask_whisper(clip, model, prompt):
    answer = stt.http_client().post(
        stt.ENDPOINT,
        headers={"Authorization": f"Bearer {stt.api_key()}"},
        files={"file": (clip.name, clip.read_bytes(), "audio/wav")},
        data={
            "model": model,
            "language": "tr",
            "response_format": "verbose_json",
            "temperature": "0",
            "prompt": prompt,
        },
    )
    left = answer.headers.get("x-ratelimit-remaining-requests"), answer.headers.get("x-ratelimit-limit-requests")
    if answer.status_code != 200:
        return {"error": f"{answer.status_code} {answer.text[:300]}"}
    body = answer.json()
    segments = [
        {key: part.get(key) for key in ("text", "avg_logprob", "no_speech_prob", "compression_ratio")}
        for part in body.get("segments") or []
    ]
    return {"text": body.get("text", "").strip(), "segments": segments, "quota_left": left}


def ask_gemini(clip):
    kind = "audio/webm" if clip.suffix == ".webm" else "audio/wav"
    answer = gemini_stt.request(stt.http_client(), clip.read_bytes(), kind, stt.vocabulary(NAMES), 30)
    if answer.status_code != 200:
        return {"error": f"{answer.status_code} {answer.text[:400]}"}
    text = gemini_stt.text_of(answer.json())
    return {"text": text} if text else {"text": "", "raw": answer.text[:600]}


def online(folder: Path, engine: str = "", only: str = ""):
    """Her motoru aynı kliplerle dener; ayrıntıyı ``sonuc.json`` dosyasına, özeti ekrana yazar."""
    prepare(folder)
    clips = sorted([*folder.glob("*.wav"), *folder.glob("*.webm")])
    if only:
        clips = [clip for clip in clips if clip.stem in only.split(",")]
    plain = stt.build_prompt(NAMES)

    def before(clip):
        note = clip.with_suffix(".dm")
        return note.read_text(encoding="utf-8").strip() if note.exists() else ""

    # Aynı modelin iki denemesi aynı dakikalık hakkı paylaşır, bu yüzden arka arkaya koşar.
    lanes = [
        [
            ("whisper", lambda clip: ask_whisper(clip, stt.MODEL, plain)),
            ("whisper + DM'in son sözü", lambda clip: ask_whisper(clip, stt.MODEL, f"{plain} {before(clip)}".strip())),
        ],
        [("whisper turbo", lambda clip: ask_whisper(clip, stt.FALLBACK_MODEL, plain))],
        [("gemini transcribe", ask_gemini)],
    ]
    lanes = [chosen for lane in lanes if (chosen := [item for item in lane if engine in item[0]])]
    rows = []

    def run(lane):
        for name, ask in lane:
            for clip in clips:
                started = time.perf_counter()
                try:
                    row = ask(clip)
                except Exception as error:  # ölçüm aracı: hatayı yazıp sürdür
                    row = {"error": type(error).__name__}
                said = clip.with_suffix(".txt").read_text(encoding="utf-8").strip()
                row |= {"engine": name, "clip": clip.stem, "said": said}
                row["ms"] = round((time.perf_counter() - started) * 1000)
                rows.append(row)
                pause = (
                    60 / gemini_stt.PER_MINUTE if name.startswith("gemini") else 6
                )  # ücretsiz planın dakikalık hakkı
                time.sleep(max(0, pause + 0.5 - row["ms"] / 1000))

    with ThreadPoolExecutor(len(lanes)) as pool:
        list(pool.map(run, lanes))
    (folder / f"sonuc{'-' + engine if engine else ''}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"{'motor':26} {'klip':6} {'WER':>7} {'tam doğru':>10} {'medyan ms':>10} {'hata':>5}")
    for name in dict.fromkeys(row["engine"] for row in rows):
        for kind in ("oyun", "insan", "tarayici"):
            mine = [row for row in rows if row["engine"] == name and row["clip"].startswith(kind)]
            heard = [row for row in mine if "error" not in row]
            if heard:
                scores = [wer(row["said"], stt.repair_terms(row["text"])) for row in heard]
                print(
                    f"{name:26} {kind:6} {statistics.mean(scores):7.1%} {scores.count(0):>6}/{len(heard):<3} "
                    f"{statistics.median(row['ms'] for row in heard):10.0f} {len(mine) - len(heard):5}"
                )
            elif mine:
                print(f"{name:26} {kind:6} yanıt yok: {mine[0]['error'][:160]}")
    return 0


def load_keys(path: Path):
    """Anahtarları oyunun ``.env`` dosyasından ortama alır; hiçbirini yazdırmaz."""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.partition("=")
        if sep and name.strip() in {"GROQ_API_KEY", "GEMINI_API_KEY", "FISH_AUDIO_API_KEY", "VAELTHAR_FREE_TIER"}:
            os.environ.setdefault(name.strip(), value.strip().strip('"'))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audio-dir", type=Path)
    parser.add_argument("--env", type=Path, help="anahtarların olduğu .env dosyası")
    parser.add_argument("--browser", help="Chrome/Edge yolu: --record klibini oyunun ses biçiminde de kaydeder")
    parser.add_argument("--record", default="oyun00", help="--browser ile kaydedilecek klip")
    parser.add_argument("--engine", default="", help="yalnız adında bu geçen motor (whisper, turbo, gemini)")
    parser.add_argument("--clips", default="", help="yalnız bu klipler, virgülle: oyun03,oyun07")
    args = parser.parse_args()
    if args.env:
        load_keys(args.env)
    if args.browser and args.audio_dir:
        prepare(args.audio_dir)
        record_in_browser(args.audio_dir, args.browser, args.record)
    sys.exit(online(args.audio_dir, args.engine, args.clips) if args.audio_dir else offline())
