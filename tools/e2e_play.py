"""Otomatik uçtan uca oyun testi: gerçek Chromium'da iki sanal oyuncu masaya girer ve oynar.

    python tools/e2e_play.py                 # hızlı mod: sahte/kayıtlı DM, sahte TTS ve STT (kotasız)
    python tools/e2e_play.py --live          # yavaş mod: gerçek DM sağlayıcısı (yalnız elle; kota harcar)
    python tools/e2e_play.py --only layout,dice   # örn. --only solo: tek oyunculu masa
    python tools/e2e_play.py --headed        # tarayıcıyı göster

Ne yapar:
  * Sunucuyu geçici bir SQLite ile 127.0.0.1'de açar (gerçek veri, gerçek oda kodu, ağ yok).
  * İki ayrı tarayıcı bağlamı (host + yol arkadaşı) lobiye girer, hazır olur, masayı açar.
  * Senaryolar: yazılı tur, sesli girdi (sahte mikrofon + sahte STT), bozuk STT yazımı, zar,
    masa dışı (OOC), saldırı, DM sesi oynat/duraklat/devam/tekrar, metin atlama (Space/Esc),
    söz kesme, birkaç çözünürlükte ekran sığma, konsol/ağ hataları, DM sırrı sızıntısı.
  * Her adım için geçti/kaldı/uyarı/ölçülemedi, süre ve ekran görüntüsü; sürüm bilgisiyle
    (klasör, dal@commit) HTML + Markdown + JSON rapor: PLAYTEST_LOGS/e2e/<zaman>-<mod>/.

Hızlı mod DM'i, TTS'i ve STT'yi taklit eder; yani gerçek model kalitesini, gerçek ses
kalitesini ve gerçek Türkçe tanımayı ÖLÇMEZ. Bunlar raporda "kullanıcı oynayarak bakacak"
listesindedir. Çıkış kodu: kaldı varsa 1, yoksa 0 (uyarı ve ölçülemedi çıkışı bozmaz).
"""

from __future__ import annotations

import argparse
import contextlib
import html
import io
import json
import math
import os
import queue
import random
import socket
import struct
import sys
import threading
import time
import wave
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "PROJECT"
sys.path.insert(0, str(PROJECT))

#: Oturumsuz ana menü bu adresleri yoklar ve 401 alır: tasarım gereği, hata değil.
BENIGN_401 = {"/api/state", "/api/survey", "/api/recording"}
PASS, FAIL, WARN, SKIP = "geçti", "kaldı", "uyarı", "ölçülemedi"

#: Sürüm bu dosyayla birlikte artar; rapor başlığında görünür.
RUNNER_VERSION = "e2e-1"

VIEWPORTS = [(1920, 1080), (1366, 768), (1280, 720), (1024, 768), (768, 1024), (390, 844)]

#: Kullanıcının oynayarak bakması gerekenler: otomasyon bunları ölçemez.
HUMAN_ONLY = [
    "DM sesinin kalitesi, doğallığı, tonu ve hızı (hızlı mod sahte bir ton çalar).",
    "Gerçek Türkçe konuşma tanıma: aksan, gürültü, hızlı konuşma, gerçek mikrofon (hızlı mod STT'yi taklit eder).",
    "DM anlatısının edebi kalitesi, tutarlılığı, sürükleyiciliği ve oyun hissi (hızlı mod kayıtlı yanıt döndürür).",
    "Gerçek iki cihaz ve Wi-Fi/LAN HTTPS; telefonda zar ve dokunmatik his (öncelik PC; telefon yalnız oturumu başlatıp hazır olmalı, mobil optimizasyon en son).",
    "Zar fırlatma animasyonunun hissi, ses efektleri, atmosfer, görsel zevk ve genel profesyonellik izlenimi.",
    "Söz kesmenin kulakla algılanan gecikmesi (burada yalnız mantık doğrulanır, süre ms olarak raporlanır).",
    "Gerçek 2-3 saatlik oturum: soak senaryosu yalnız kısa ardışık turları (varsayılan 30) ölçer; saatler süren bellek/his ve kararların hatırlanması hissi elle denenmeli.",
]


# --------------------------------------------------------------------------- ses
def tone_wav(
    seconds: float,
    rate: int = 16000,
    *,
    speech_from: float = 0.0,
    speech_to: float | None = None,
    breath: tuple[float, float] = (0.0, 0.0),
) -> bytes:
    """Konuşma benzeri sentetik ses: hece hızında zarflanmış harmonikler. Gerçek Türkçe DEĞİLDİR;
    mikrofon -> VAD -> MediaRecorder -> /api/stt hattını gerçek ses verisiyle sürmeye yarar."""
    speech_to = seconds if speech_to is None else speech_to
    frames = bytearray()
    noise = random.Random(7)
    for i in range(int(seconds * rate)):
        t = i / rate
        if speech_from <= t < speech_to:
            env = 0.5 * (1 + math.sin(2 * math.pi * 4 * (t - speech_from)))
            v = (
                0.3
                * env
                * (
                    math.sin(2 * math.pi * 140 * t)
                    + 0.5 * math.sin(2 * math.pi * 700 * t)
                    + 0.3 * math.sin(2 * math.pi * 1200 * t)
                )
            )
        elif breath[0] <= t < breath[1]:  # konuşma kadar yüksek ama perdesiz: oyuncunun nefesi
            v = 0.3 * noise.uniform(-1, 1) * math.sin(math.pi * (t - breath[0]) / (breath[1] - breath[0]))
        else:
            v = 0.0
        frames += struct.pack("<h", int(v * 20000))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()


# --------------------------------------------------------------------------- sahte DM / STT
def load_recordings() -> dict[str, str]:
    """eval_scenarios içindeki player_prompt -> public_output çiftleri: kayıtlı DM yanıtları."""
    out: dict[str, str] = {}
    for path in sorted((PROJECT / "eval_scenarios").glob("DM-*.json")):
        try:
            sc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if sc.get("player_prompt") and sc.get("public_output"):
            out[sc["player_prompt"].strip().lower()] = sc["public_output"]
    return out


DEFAULT_REPLIES = [
    "Hancı bardağı silerken başını kuzeye çeviriyor: 'Kapı gün batımından sonra kilitlenir.' Kalabalık sessizce size bakıyor.",
    "Yağmur çatıdan akıyor; köşedeki yabancı kaşlarını kaldırıp seni tartıyor, sonra bakışlarını kaçırıyor.",
    "Lamba titreyip söner; karanlıkta bir kapı menteşesinin gıcırtısı duyulur ve ayak sesleri uzaklaşır.",
    "Rıhtımda halat gerilir, bir çığlık sisin içinde boğulur. Herkes aynı anda kuzeye bakıyor.",
]


def make_fake_dm(recordings: dict[str, str]):
    from dm_turn import Decision

    counter = {"n": 0}

    def decide(turn):
        text = str(getattr(turn, "question", "") or getattr(turn, "action", "") or "").strip().lower()
        reply = recordings.get(text)
        if reply is None:
            reply = DEFAULT_REPLIES[counter["n"] % len(DEFAULT_REPLIES)]
        counter["n"] += 1
        # Beceri tuşu hedef ve amacı DM'e taşır. Yalnız bu provadaki hamleye zar iste.
        request = getattr(turn, "roll_request", None)
        if (
            request
            and request.skill == "perception"
            and not request.explicit
            and "Geçidin girişi" in turn.action
            and "Yaklaşan ayak seslerini duymaya çalışıyorum" in turn.action
        ):
            return Decision("Geçitteki sesleri ayırt etmek için bir zar atalım.", check=("perception", "medium"))
        return Decision(reply)

    return decide


class FakeStt:
    """Sahte STT: istemcinin gerçekten kaydedip gönderdiği ses yükünü sayar, metni senaryo verir."""

    def __init__(self):
        self.texts: queue.Queue[str] = queue.Queue()
        self.clips: list[int] = []

    def push(self, text):
        self.texts.put(text)

    def hear(self, audio, content_type, **_):
        from server_stt import Heard, STTNoSpeech, STTUnavailable

        self.clips.append(len(audio))
        if len(audio) < 400:
            raise STTUnavailable("Ses kaydı çok kısa; cümleyi tekrar söyle.")
        try:
            said = self.texts.get_nowait()
            return said if isinstance(said, Heard) else Heard(said)
        except queue.Empty:
            raise STTNoSpeech("Konuşma algılanmadı.") from None


# --------------------------------------------------------------------------- rapor modeli
class Step:
    def __init__(self, scenario: str, name: str, category: str):
        self.scenario, self.name, self.category = scenario, name, category
        self.status = PASS
        self.detail: list[str] = []
        self.metrics: dict[str, object] = {}
        self.seconds = 0.0
        self.shot: str | None = None

    def note(self, text: str):
        self.detail.append(text)

    def warn(self, text: str):
        if self.status == PASS:
            self.status = WARN
        self.detail.append(text)

    def skip(self, text: str):
        self.status = SKIP
        self.detail.append(text)

    def check(self, ok: bool, message: str):
        if not ok:
            raise AssertionError(message)


class Run:
    def __init__(self, out: Path, mode: str):
        self.out, self.mode = out, mode
        self.steps: list[Step] = []
        self.shots = out / "shots"
        self.shots.mkdir(parents=True, exist_ok=True)
        self.page = None  # ekran görüntüsü alınacak sayfa
        self.started = time.time()
        self.console: list[str] = []
        self.finished = False
        self.flush = None  # her adımdan sonra rapor dosyalarını yeniden yazar

    @contextmanager
    def step(self, scenario: str, name: str, category: str, page=None):
        s = Step(scenario, name, category)
        t0 = time.perf_counter()
        try:
            yield s
        except AssertionError as error:
            s.status = FAIL
            s.detail.append(str(error))
        except Exception as error:  # Playwright zaman aşımı vb.
            s.status = FAIL
            s.detail.append(f"{type(error).__name__}: {str(error).splitlines()[0][:300]}")
        if s.status == FAIL and (page or self.page) is not None:
            # CI'da ekran görüntüsüne bakılamayınca da nedeni günlükten okunur.
            try:
                s.detail[-1] += " · ekran: " + json.dumps(
                    (page or self.page).evaluate(SCREEN_STATE), ensure_ascii=False
                )
            except Exception:
                pass
        s.seconds = round(time.perf_counter() - t0, 2)
        target = page or self.page
        if target is not None:
            try:
                path = self.shots / f"{len(self.steps) + 1:02d}-{scenario}.jpg"
                target.screenshot(path=str(path), type="jpeg", quality=70)
                s.shot = f"shots/{path.name}"
            except Exception:
                pass
        self.steps.append(s)
        if self.flush:
            try:
                self.flush()
            except Exception:
                pass
        print(
            f"{ {PASS: 'PASS', FAIL: 'FAIL', WARN: 'WARN', SKIP: 'SKIP'}[s.status] }  [{scenario}] {name}"
            f" ({s.seconds}s)" + (f" — {s.detail[-1]}" if s.status != PASS and s.detail else ""),
            flush=True,
        )


#: Düşen adımda sayfanın hâli: konuş düğmesini ne örtüyor, hangi katman açık, sıra kimde.
SCREEN_STATE = """async () => {
  const id = name => document.getElementById(name);
  const box = id('speak')?.getBoundingClientRect();
  const top = box && document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
  const frame = await Promise.race([new Promise(done => requestAnimationFrame(() => done(true))),
                                    new Promise(done => setTimeout(() => done(false), 1000))]);
  const read = await fetch('/api/state').then(r => r.json()).catch(() => null);
  const rules = read?.scenes?.find(scene => scene.id === 'alley')?.rules;
  return {
    konus: box && [Math.round(box.x), Math.round(box.y), id('speak').disabled], ustte: top && (top.id || top.className || top.tagName),
    kare: frame, kilitli: id('table')?.inert, zar: id('dice-stage')?.dataset.phase, koltuk: id('seat-conflict')?.hidden === false,
    acik: [...document.querySelectorAll('#intro:not([hidden]), .creator:not([hidden]), dialog[open]')].map(node => node.id || node.className),
    durum: id('turn-status')?.textContent, ekranda: id('rules-state')?.textContent,
    sunucuda: rules && [rules.combat, rules.turn, rules.round, rules.strike, rules.own_hp],
  };
}"""

CATEGORIES = [
    "Dayanıklılık",
    "Sığma",
    "Gecikme",
    "Zar/Ses akışı",
    "DM tekrarı",
    "Kural tutarlılığı",
    "Görsel kontrol",
    "Hata/sızıntı",
    "Golden konuşmalar",
    "Metrikler",
]


def score_card(steps: list[Step]) -> list[dict]:
    """Nesnel puan: kategorideki ölçülebilir adımların geçme oranı. Ölçülemedi paydaya girmez;
    uyarı yarım puandır. Kendi kendine verilen öznel not YOK."""
    card = []
    for cat in CATEGORIES:
        rows = [s for s in steps if s.category == cat]
        measured = [s for s in rows if s.status != SKIP]
        if not rows:
            continue
        points = sum(1.0 if s.status == PASS else 0.5 if s.status == WARN else 0.0 for s in measured)
        card.append(
            {
                "kategori": cat,
                "adım": len(rows),
                "ölçülen": len(measured),
                "puan": round(100 * points / len(measured)) if measured else None,
            }
        )
    return card


def version_info() -> dict:
    import room_app

    info = room_app.build_info()
    return {
        "klasör": str(ROOT),
        "mark": info.get("mark"),
        "dal": info.get("branch"),
        "commit": info.get("commit"),
        "runner": RUNNER_VERSION,
    }


def render_md(run: Run, ver: dict, notes: list[str]) -> str:
    counts = {k: sum(1 for s in run.steps if s.status == k) for k in (PASS, FAIL, WARN, SKIP)}
    lines = [
        f"# Vaelthar otomatik oyun testi — {run.mode} mod",
        "",
        *([] if run.finished else ["> **KOŞU TAMAMLANMADI**: bu rapor yarım; koşu sürüyor ya da yarıda kesildi.", ""]),
        f"- Sürüm: `{ver['mark']}` · `{ver['dal']}@{ver['commit']}` · klasör: `{ver['klasör']}`",
        f"- Tarih: {datetime.fromtimestamp(run.started):%Y-%m-%d %H:%M:%S} · süre {round(time.time() - run.started)} sn",
        f"- Sonuç: {counts[PASS]} geçti · {counts[FAIL]} kaldı · {counts[WARN]} uyarı · {counts[SKIP]} ölçülemedi",
        "",
    ]
    lines += [
        "## Puan kartı (nesnel, adım geçme oranı)",
        "",
        "| Kategori | Adım | Ölçülen | Puan |",
        "|---|---|---|---|",
    ]
    for row in score_card(run.steps):
        lines.append(
            f"| {row['kategori']} | {row['adım']} | {row['ölçülen']} | {row['puan'] if row['puan'] is not None else 'ölçülemedi'} |"
        )
    lines += ["", "## Adımlar", "", "| Durum | Senaryo | Adım | Süre | Not |", "|---|---|---|---|---|"]
    for s in run.steps:
        det = "; ".join(s.detail + [f"{k}={v}" for k, v in s.metrics.items()]).replace("|", "/")
        lines.append(f"| {s.status} | {s.scenario} | {s.name} | {s.seconds}s | {det} |")
    lines += ["", "## Kullanıcı oynayarak bakacak", ""] + [f"- {x}" for x in HUMAN_ONLY]
    if notes:
        lines += ["", "## Notlar", ""] + [f"- {x}" for x in notes]
    return "\n".join(lines) + "\n"


def render_html(run: Run, ver: dict, notes: list[str]) -> str:
    esc = html.escape
    color = {PASS: "#2e7d4f", FAIL: "#b3261e", WARN: "#b7791f", SKIP: "#5f6b7a"}
    counts = {k: sum(1 for s in run.steps if s.status == k) for k in (PASS, FAIL, WARN, SKIP)}
    rows = []
    for s in run.steps:
        det = "<br>".join(esc(x) for x in s.detail + [f"{k} = {v}" for k, v in s.metrics.items()])
        shot = f'<a href="{esc(s.shot)}"><img src="{esc(s.shot)}" loading="lazy" width="160"></a>' if s.shot else ""
        rows.append(
            f'<tr><td><b style="color:{color[s.status]}">{s.status}</b></td><td>{esc(s.scenario)}</td>'
            f'<td>{esc(s.name)}</td><td>{s.seconds} sn</td><td>{det}</td><td>{shot}</td></tr>'
        )
    card = "".join(
        f"<tr><td>{esc(r['kategori'])}</td><td>{r['ölçülen']}/{r['adım']}</td>"
        f"<td><b>{r['puan'] if r['puan'] is not None else 'ölçülemedi'}</b></td></tr>"
        for r in score_card(run.steps)
    )
    human = "".join(f"<li>{esc(x)}</li>" for x in HUMAN_ONLY)
    extra = "".join(f"<li>{esc(x)}</li>" for x in notes)
    return f"""<!doctype html><html lang="tr"><meta charset="utf-8"><title>Vaelthar oyun testi</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1200px;margin:24px auto;padding:0 16px;color:#1d1b16;background:#fbf8f1}}
table{{border-collapse:collapse;width:100%;margin:12px 0}}td,th{{border:1px solid #d9d2c2;padding:6px 8px;vertical-align:top;text-align:left}}
th{{background:#efe8d6}}h1,h2{{font-family:Georgia,serif}}.sum span{{display:inline-block;margin-right:18px;font-weight:700}}</style>
<h1>Vaelthar otomatik oyun testi — {esc(run.mode)} mod</h1>
{'' if run.finished else '<p><b style="color:#b3261e">KOŞU TAMAMLANMADI: bu rapor yarım; koşu sürüyor ya da yarıda kesildi.</b></p>'}
<p>Sürüm <code>{esc(str(ver['mark']))}</code> · <code>{esc(str(ver['dal']))}@{esc(str(ver['commit']))}</code> · klasör <code>{esc(ver['klasör'])}</code><br>
{datetime.fromtimestamp(run.started):%Y-%m-%d %H:%M:%S} · süre {round(time.time() - run.started)} sn · koşucu {esc(ver['runner'])}</p>
<p class="sum"><span style="color:{color[PASS]}">{counts[PASS]} geçti</span><span style="color:{color[FAIL]}">{counts[FAIL]} kaldı</span>
<span style="color:{color[WARN]}">{counts[WARN]} uyarı</span><span style="color:{color[SKIP]}">{counts[SKIP]} ölçülemedi</span></p>
<h2>Puan kartı</h2><p>Nesnel: kategorideki ölçülen adımların geçme oranı (uyarı yarım). Öznel not yok.</p>
<table><tr><th>Kategori</th><th>Ölçülen/adım</th><th>Puan</th></tr>{card}</table>
<h2>Adımlar</h2><table><tr><th>Durum</th><th>Senaryo</th><th>Adım</th><th>Süre</th><th>Ayrıntı</th><th>Ekran</th></tr>{''.join(rows)}</table>
<h2>Kullanıcı oynayarak bakacak</h2><ul>{human}</ul>
{('<h2>Notlar</h2><ul>' + extra + '</ul>') if extra else ''}</html>"""


# --------------------------------------------------------------------------- sunucu
def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def isolate_providers(keep_env: bool = False):
    """Hızlı mod HİÇBİR gerçek sağlayıcıya (Gemini/Fish TTS, Groq STT, bulut DM) gitmez.

    Anahtarlar ortamdan silinir ve ses sağlayıcı sınıfları taklit edilir: yerel makinedeki
    .env/ortam anahtarı olsa bile kota harcanmaz (kullanıcı koşusunda gemini_tts 429 çıkmıştı).
    """
    for name in [] if keep_env else list(os.environ):  # canlı modda DM anahtarı kalır
        if name.endswith("_API_KEY") or name.startswith(("VAELTHAR_", "FISH_AUDIO_")):
            if name != "VAELTHAR_BLOCK_NETWORK" and not name.startswith("VAELTHAR_E2E_"):
                os.environ.pop(name, None)
    import fish_voice
    import gemini_voice
    import supertonic_voice

    async def no_provider(self, *args, **kwargs):
        return None

    gemini_voice.GeminiVoice.synthesize = no_provider
    fish_voice.FishVoice.synthesize = no_provider
    gemini_voice.GeminiVoice.stream = no_provider
    fish_voice.FishVoice.stream = no_provider
    supertonic_voice.SupertonicVoice.synthesize = no_provider
    supertonic_voice.SupertonicVoice.stream = no_provider


class Wire:
    """Tarayıcı ile sunucu arasındaki kablo. ``cut``: tarayıcı koptuğunu anlar, sunucu eski bağlantıyı açık sanır."""

    def __init__(self, port: int):
        self.port, self.open, self.dead = port, [], []
        self.door = socket.create_server(("127.0.0.1", 0))
        self.base = f"http://127.0.0.1:{self.door.getsockname()[1]}"
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                near, _ = self.door.accept()
                far = socket.create_connection(("127.0.0.1", self.port))
            except OSError:
                return
            pair = {"near": near, "far": far, "cut": False}
            self.open.append(pair)
            for source, target in ((near, far), (far, near)):
                threading.Thread(target=self._carry, args=(pair, source, target), daemon=True).start()

    @staticmethod
    def _carry(pair, source, target):
        try:
            while data := source.recv(65536):
                if pair["cut"]:
                    return
                target.sendall(data)
        except OSError:
            pass
        if not pair["cut"]:
            for end in (source, target):
                with contextlib.suppress(OSError):
                    end.shutdown(socket.SHUT_RDWR)

    def cut(self):
        self.dead, self.open = self.dead + self.open, []
        for pair in self.dead:
            pair["cut"] = True
            with contextlib.suppress(OSError):
                pair["near"].shutdown(socket.SHUT_RDWR)

    def close(self):
        for end in (self.door, *(pair[side] for pair in self.dead + self.open for side in ("near", "far"))):
            with contextlib.suppress(OSError):
                end.close()


class Server:
    def __init__(
        self, decide, stt: FakeStt | None, fake_voice: bool, keep_env: bool = False, dice=None, gathering=False
    ):
        import room_app

        if fake_voice:
            isolate_providers(keep_env)
        import uvicorn

        from game_store import GameStore

        self.dir = TemporaryDirectory()
        # Silme öncesi otomatik yedek geçici klasöre gider (gerçek ~/Vaelthar-Backups'a değil).
        # Senaryolar Karanlık Geçit'in kişileriyle yazıldı; öbür köşeleri test_openings.py oynar.
        os.environ["VAELTHAR_OPENING"] = "karanlik-gecit"
        # Buluşmayı "hall" senaryosu oynar; ötekiler doğrudan olayla açılır.
        os.environ["VAELTHAR_GATHERING"] = "on" if gathering else "off"
        os.environ["VAELTHAR_BACKUP_DIR"] = str(Path(self.dir.name) / "yedekler")
        if fake_voice:

            async def fake_tts(text, segments=()):
                return tone_wav(6.0, 22050, speech_from=0.2)

            room_app.speak_turkish = fake_tts
        if stt is not None:
            room_app.stt_available = lambda: True
            room_app.hear_clip = stt.hear
        self.port = free_port()
        rolls = {"roll_d20": dice, "roll_die": lambda sides: sides} if dice else {}
        self.store = GameStore(Path(self.dir.name) / "e2e.sqlite", **rolls)
        app = room_app.create_app(self.store, {"onur": "lead", "guest": "peer"}, decide=decide)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("Sunucu açılmadı")
            time.sleep(0.05)
        self.base = f"http://127.0.0.1:{self.port}"

    def close(self):
        self.server.should_exit = True
        self.thread.join(timeout=5)
        self.dir.cleanup()


# --------------------------------------------------------------------------- tarayıcı yardımcıları
class Table:
    """Bir oyun masası: host + yol arkadaşı, kendi bağlamlarında."""

    def __init__(self, browser, base, run: Run, viewport=(1366, 768), audio_path: Path | None = None, players: int = 2):
        self.run, self.base, self.players = run, base, players
        self.ctxs = []
        self.pages = []
        for _ in range(players):
            ctx = browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]}, locale="tr-TR", permissions=["microphone"]
            )
            # Playwright'in headless kabuğunda konuşma servisi yoktur; dil paketi sorulunca sayfa çöker.
            # Gerçek Chrome cevap verir. Burada paket yok denir, oyunun geri kalanı aynen koşar.
            ctx.add_init_script(
                "if (window.webkitSpeechRecognition) webkitSpeechRecognition.available = async () => 'unavailable';"
            )
            page = ctx.new_page()
            # "Failed to load resource" satırları URL taşımaz; URL'li karşılığı aşağıdaki response dinleyicisinde.
            page.on(
                "console",
                lambda m, p=page: (
                    run.console.append(f"{m.type}: {m.text}")
                    if m.type == "error" and "Failed to load resource" not in m.text
                    else None
                ),
            )
            page.on("pageerror", lambda e: run.console.append(f"pageerror: {e}"))
            page.on(
                "response",
                lambda r: (
                    run.console.append(f"HTTP {r.status} {r.url.replace(base, '')}")
                    if r.status >= 400
                    and not (r.status == 401 and urlparse(r.url).path in BENIGN_401)
                    # Açık mikrofonda sözsüz ses: /api/stt "konuşma yok" der (422), hata değildir.
                    and not (r.status == 422 and r.url.endswith("/api/stt"))
                    else None
                ),
            )
            self.ctxs.append(ctx)
            self.pages.append(page)
        self.h = self.pages[0]
        self.g = self.pages[1] if players > 1 else None

    def open(self, guest_base=None, start_story=True, prepare=None):
        """``start_story``: DM'in açılış konuşmasını geç. ``prepare``: hazır demeden önce her sayfada çalışır."""
        h, g = self.h, self.g
        h.goto(self.base)
        if g is None:  # tek kişilik masa lobide "Tek" seçilerek kurulur
            h.click("label:has(input[name=seats][value='1'])")
        h.click("text=Yeni macera başlat")
        h.wait_for_selector("#lobby-code", state="visible" if g else "attached")
        code = h.input_value("#lobby-code")
        if g is not None:
            g.goto(guest_base or self.base)
            g.fill("#code", code)
            g.click("#join-button")
        for page in self.pages:
            page.click("#lore-go")
            page.click("#creator-close")  # tanıtımdan doğruca hikâye yazmaya geçilir
            page.wait_for_selector("#lobby-ready", state="visible" if g else "attached")
            if prepare:
                prepare(page)
        if g is not None:
            g.click("#lobby-ready")
            h.click("#lobby-ready")
        h.wait_for_selector("#lobby-start:not([disabled])")
        h.click("#lobby-start")
        for page in self.pages:
            page.wait_for_selector("#utterance-text", state="attached")
            page.wait_for_selector("#intro:not([hidden])")
            if start_story:
                page.click("#intro-go")
        if start_story:
            for page in self.pages:
                page.click("#selves-skip")
            for page in self.pages:
                page.wait_for_selector("#selves", state="hidden")
                page.wait_for_timeout(300)
                page.keyboard.press("Shift")  # haritadan sahneye iniş ilk dokunuşta geçilir
                page.wait_for_function("() => !document.querySelector('#ash.is-diving')")
                if page.is_visible("#gathering"):  # buluşma anlatımı "shots" senaryosunda denenir
                    page.click("#gathering-skip")
        return code

    def close(self):
        for ctx in self.ctxs:
            try:
                ctx.close()
            except Exception:
                pass


def open_writing(page):
    page.evaluate("document.getElementById('writing').open = true")


def say(page, text: str, channel: str = "character"):
    open_writing(page)
    page.select_option("#channel", channel)
    page.fill("#utterance-text", text)
    page.click("#speak")


def narration(page) -> str:
    # innerText paragraf aralarını ekran görünürken ve gizliyken farklı verir; textContent değişmez.
    return page.text_content("#scene-narration").strip()


def wait_narration_change(page, before: str, timeout=15000):
    page.wait_for_function(
        "([b]) => { const t = document.getElementById('scene-narration').textContent.trim(); return t && t !== b; }",
        arg=[before],
        timeout=timeout,
    )


def audio_state(page) -> dict:
    return page.evaluate(
        "(() => { const a = document.getElementById('narration-player');"
        " return {src: a.currentSrc || a.src, paused: a.paused, t: a.currentTime, d: a.duration || 0, ended: a.ended}; })()"
    )


def wait_audio_playing(page, timeout=15000):
    page.wait_for_function(
        "() => { const a = document.getElementById('narration-player'); return a && !a.paused && a.currentTime > 0.1; }",
        timeout=timeout,
    )


# --------------------------------------------------------------------------- senaryolar
def sc_lobby(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    with run.step("lobby", "Hazır veren şamdanlı odada bekler, isterse döner", "Zar/Ses akışı", page=table.h) as s:

        def wait_and_return(page):
            page.click("#lobby-ready")
            page.wait_for_selector("body.at-gate #lobby-gate-back")
            s.check(page is not table.h or page.is_visible("#lobby-code"), "bekleme odasında oda kodu yok")
            page.click("#lobby-gate-back")
            page.wait_for_selector("body:not(.at-gate) #lobby-ready")

        table.open(prepare=wait_and_return)
    table.close()
    table = Table(browser, server.base, run)
    with run.step("lobby", "İki oyuncu odaya girer, hazır olur, masa açılır", "Zar/Ses akışı", page=table.h) as s:
        table.open()
        s.check(
            table.h.is_visible("#utterance-text") or table.h.locator("#utterance-text").count() == 1,
            "masa ekranı açılmadı",
        )
        s.check(table.g.locator("#utterance-text").count() == 1, "yol arkadaşı masaya geçmedi")
    table.close()


READ_FACE = "Hancının yalan söyleyip söylemediğini anlamak için yüzüne bakıyorum, Insight zarı atmak istiyorum."


def sc_solo(ctx):
    """Tek oyunculu masa: yalnız host hazır olur, masa açılır; yazılı tur, zar ve OOC çalışır."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run, players=1)
    h = table.h
    with run.step("solo", "Tek oyuncu hazır olunca masa açılır", "Zar/Ses akışı", page=h) as s:
        table.open()
        s.check(h.locator("#utterance-text").count() == 1, "masa ekranı açılmadı")
        h.wait_for_selector("#party .party-member")
        s.check(h.locator("#party .party-member").count() == 1, "boş arkadaş yeri görünüyor")
    with run.step("solo", "Tek oyunculu masada yazılı tur DM yanıtı alır", "Gecikme", page=h) as s:
        before = narration(h)
        say(h, "Hancıya kuzey kapısını soruyorum.")
        wait_narration_change(h, before)
        s.check(narration(h) != before, "DM yanıtı gelmedi")
    with run.step("solo", "Tek oyunculu masada zar atılır", "Zar/Ses akışı", page=h) as s:
        say(h, READ_FACE)
        h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
        h.click("#dice-throw")
        h.wait_for_function(
            "() => /Zar \\d+ [+−] bonus \\d+ = \\d+/.test(document.getElementById('dice-result').innerText)",
            timeout=15000,
        )
        h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
    with run.step("solo", "Tek oyunculu masada masa dışı (OOC) mesaj çalışır", "Kural tutarlılığı", page=h) as s:
        open_writing(h)
        before = narration(h)
        say(h, "Pizza söyleyelim mi, acıktım.", channel="table")
        h.wait_for_function(
            "() => document.getElementById('ooc-lines').textContent.toLowerCase().includes('pizza')", timeout=8000
        )
        s.check(narration(h) == before, "masa dışı mesaj hikâye anlatısını değiştirdi")
    table.close()


INTRO_SHEET = {
    **{"species": "dwarf", "archetype": "fighter", "background": "soldier", "equipment": "heavy"},
    **{"method": "point_buy", "bonus_mode": "2-1", "boost": "str", "minor": "con", "str": "15", "dex": "14"},
    **{"con": "13", "int": "10", "wis": "12", "cha": "8", "class_skill_1": "perception", "class_skill_2": "survival"},
}


def sc_hall(ctx):
    """Hikâyeli giriş: buluşma yeri, defterinde herkesi geçmiş yazan memur, itiraz ve zar, sonra olay."""
    from dm_turn import Decision

    def seen(text):
        h.wait_for_function(
            "([t]) => document.getElementById('scene-narration').textContent.includes(t)", arg=[text], timeout=20000
        )

    run, browser = ctx["run"], ctx["browser"]
    backups = os.environ["VAELTHAR_BACKUP_DIR"]  # ikinci sunucu bunu değiştirir; sonraki senaryolar asıl klasöre bakar
    server = Server(lambda turn: Decision("Yağmur sürüyor."), None, True, dice=lambda: 20, gathering=True)
    table = Table(browser, server.base, run, players=1)
    h = table.h
    with run.step("hall", "Masa olayla değil buluşma yeriyle açılır", "Hikâye anlatımı", page=h) as s:
        table.open()
        s.check("Halkalı Değirmen" in h.inner_text("#scene-title"), "sahnenin adı buluşma yeri değil")
        s.check("Yolcu içeride" not in h.text_content("body"), "olay bekleyişte ele veriliyor")
    with run.step(
        "hall", "Bekleyiş oyuncu isteyince ilerler, itiraz edilince zar gelir", "Hikâye anlatımı", page=h
    ) as s:
        for text, wanted in (
            ("Etrafıma bakıyorum.", "Yağmur sürüyor"),
            ("Bekliyorum.", "Korvath kapısının geçiş memuruyum"),
            ("Yakamı kaldırıyorum.", "Yağmur sürüyor"),
            ("Bekliyorum.", "Elinize mi basayım"),
        ):
            say(h, text)
            seen(wanted)
            h.wait_for_timeout(300)
        s.check(not h.is_visible("#dice-throw"), "oyuncu karışmadan zar geldi")
        say(h, "Ben dün gece Korvath'a hiç varmadım.")
        seen("Memurun damgası havada")
        h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
        h.click("#dice-throw")
        h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
        seen("Bu benim adım")
    with run.step("hall", "Bekleyiş olaya bağlanır", "Hikâye anlatımı", page=h) as s:
        say(h, "Yaşlı kadına yer açıyorum.")
        seen("Yağmur sürüyor")
        h.wait_for_timeout(300)
        say(h, "Bekliyorum.")
        seen("O daha gelmedi bile")
        s.check("Karanlık Geçit" in h.inner_text("#scene-title"), "olay başladı ama sahne değişmedi")
    table.close()
    server.close()
    os.environ["VAELTHAR_BACKUP_DIR"] = backups
    os.environ["VAELTHAR_GATHERING"] = "off"


def sc_intro(ctx):
    """DM'in açılış konuşması: karakterleri tanıtır, sır söylemez, sonra ilk sahne sesli gelir; bir kez görünür."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    h, g = table.h, table.g
    people = {
        h: ("Ysra", "skarvheim", "Eski hayatımdan kaçıp yeni bir sayfa açmak istiyorum.", "Lenos'u ben ittim."),
        g: ("Doran", "mirzahar", "Daha çok güç istiyorum.", ""),
    }

    def prepare(page):
        name, homeland, hook, secret = people[page]
        page.evaluate(
            """async ([sheet, pack]) => {
                await fetch("/", {method: "POST", body: new URLSearchParams(sheet)});
                const room = (await (await fetch("/api/state")).json()).local_room;
                await fetch("/api/lobby/character", {method: "POST", body: JSON.stringify(pack),
                  headers: {"content-type": "application/json", "x-vaelthar-seat": room.id + "/" + room.seat}});
            }""",
            [{**INTRO_SHEET, "name": name, "homeland": homeland}, {"hook": hook, "secret": secret}],
        )

    with run.step("intro", "Masa açılınca DM karakterleri sesli tanıtır", "Hikâye anlatımı", page=h) as s:
        table.open(start_story=False, prepare=prepare)
        text = h.text_content("#intro-text")
        s.check(
            all(word in text for word in ("Ysra", "Doran", "Daha çok güç istiyorum", "yeni bir sayfa")), "konuşma eksik"
        )
        s.check("Lenos" not in text + g.text_content("#intro-text"), "sır konuşmaya sızdı")
        wait_audio_playing(h)
        s.check("/narration/" in audio_state(h)["src"], "konuşma seslendirilmedi")
    with run.step("intro", "Karakterler aynı anda kendini tanıtır, biri geçer", "Hikâye anlatımı", page=h) as s:
        h.wait_for_selector("#intro", state="hidden", timeout=40000)
        h.wait_for_selector("#selves:not([hidden])")
        s.check(not h.evaluate("roomVoice.playing"), "tanıtım sırasında ilk sahne okunuyor")
        g.wait_for_selector("#selves:not([hidden])", timeout=10000)
        s.check("Lenos" in h.text_content("#selves-keep-list"), "söyleme listesinde secret yok")
        s.check("Lenos" not in g.content(), "sır arkadaşın sayfasında")
        g.fill("#selves-text", "Ben Doran. Kervan korurdum.")  # sıra Ysra'da; Doran beklemeden bitirir
        g.click("#selves-done")
        h.wait_for_selector("#selves-faces q:has-text('Kervan korurdum')")
        s.check(h.is_visible("#selves-form"), "arkadaşın sözü benimkini kapattı")
        h.click("#selves-skip")
        h.wait_for_selector("#selves", state="hidden", timeout=15000)
    with run.step("intro", "Tanıtım bitince özet ve ilk sahne sesli başlar", "Hikâye anlatımı", page=h) as s:
        wait_audio_playing(h)
        s.check(h.is_visible("#scene-narration"), "ilk sahne görünmedi")
        s.check("Amacınız" in h.text_content("#scene-narration"), "özet yok")
    with run.step("intro", "Konuşma yenilemede geri gelmez, arkadaşta sürer", "Hikâye anlatımı", page=h) as s:
        h.reload()
        h.wait_for_selector("#utterance-text", state="attached")
        h.wait_for_timeout(800)
        s.check(h.is_hidden("#intro"), "konuşma yenilemede yeniden açıldı")
        s.check(h.is_hidden("#selves"), "tanıtım yenilemede yeniden açıldı")
    table.close()
    table = Table(browser, server.base, run)
    people = {table.h: people[h], table.g: people[g]}  # iki paragraf: söz bitmeden konuşma bitmesin
    h, g = table.h, table.g
    with run.step(
        "intro", "Açılışta konuşunca DM kısılır; \"DM dur\" ikinizde de susturur", "Zar/Ses akışı", page=h
    ) as s:
        ctx["stt"].clips.clear()
        ctx["stt"].push("DM dur.")
        table.open(start_story=False, prepare=prepare)
        for page in (h, g):
            wait_audio_playing(page)
        h.evaluate("""() => { document.getElementById('mic-mode').value = 'live'; window.__low = null;
            setInterval(() => { const p = document.getElementById('narration-player');
              if (roomMic.speaking && roomVoice.playing) __low = {volume: Math.min(__low?.volume ?? 1, p.volume),
                paused: (__low?.paused ?? false) || p.paused}; }, 40);
            document.getElementById('mic-start').click(); }""")
        for page in (h, g):
            page.wait_for_selector("#intro-go:text-is('Hikâyeye başla')", timeout=30000)
        low = h.evaluate("__low")
        s.metrics["en düşük ses"] = json.dumps(low)
        s.check(low and low["volume"] <= 0.3, "konuşunca açılış kısılmadı")
        s.check(h.is_visible("#intro") and g.is_visible("#intro"), "susturunca açılış metni kapandı")
        s.check(not g.evaluate("roomVoice.playing"), "arkadaşta DM susmadı")
    table.close()


TIEFLING_SHEET = {
    **{"species": "tiefling", "lineage": "infernal", "size": "Medium", "archetype": "warlock"},
    **{"background": "muhur_sahtecisi", "equipment": "warlock_leather", "method": "standard_array"},
    **{"bonus_mode": "2-1", "boost": "cha", "minor": "dex", "cha": "15", "con": "14", "dex": "13"},
    **{"wis": "12", "int": "10", "str": "8", "class_skill_1": "arcana", "class_skill_2": "intimidation"},
}


def sc_shots(ctx):
    """Buluşma kare kare, sesle birlikte gösterilir; masa başka yere geçince sahnenin resmi değişir."""
    from dm_turn import Decision

    run, browser = ctx["run"], ctx["browser"]
    replies = {
        "mahzene": "Mahzenin havası ağır. Fıçılar duvar boyunca dizili.",
        "kuleye": "Kapı kilitli; Selma başını iki yana sallıyor.",
        "geri": "Selma seni kapağın yanında bekliyor.",
    }

    def decide(turn):
        return Decision(next((text for key, text in replies.items() if key in turn.action.lower()), "Yağmur sürüyor."))

    backups = os.environ["VAELTHAR_BACKUP_DIR"]  # ikinci sunucu bunu değiştirir; sonraki senaryolar asıl klasöre bakar
    server = Server(decide, None, fake_voice=True)
    table = Table(browser, server.base, run, players=1)
    h = table.h
    frames = ["alley", "hallwyn", "korvath"]

    def inject(route):
        """Sunucu buluşmayı kendisi göndermiyorsa eldeki resimlerle kurulur; ekranın kendisi denenir."""
        answer = route.fetch()
        if answer.status != 200:
            return route.fulfill(response=answer)
        state = answer.json()
        for scene in state.get("scenes", ()):
            lines = [m for m in scene.get("messages", ()) if m["author"] == "dm"]
            if scene["id"] == "alley" and lines and not scene.get("gathering"):
                shots = [{"art": art, "text": f"{n}. kare. Yağmurda bekliyorsunuz."} for n, art in enumerate(frames, 1)]
                scene["gathering"] = {"id": lines[0]["id"], "shots": shots, "live": False}
        route.fulfill(response=answer, json=state)

    def picture(selector):
        return h.evaluate("s => [...document.querySelectorAll(s)].at(-1)?.style.backgroundImage || ''", selector)

    def wait_picture(selector, name):
        h.wait_for_function(
            "([s, name]) => [...document.querySelectorAll(s)].at(-1)?.style.backgroundImage.includes(name)",
            arg=[selector, name],
            timeout=25000,
        )

    h.route("**/api/state*", inject)
    with run.step("shots", "Buluşmanın karesi DM'in sesiyle birlikte değişir", "Hikâye anlatımı", page=h) as s:
        table.open(start_story=False)
        h.click("#intro-go")
        h.click("#selves-skip")
        h.wait_for_selector("#gathering:not([hidden])")
        first = h.evaluate("roomShots.telling")
        wait_picture("#gathering-art .shot", first)
        wait_audio_playing(h)
        s.check(h.is_hidden("#gathering-next"), "ses çalarken kare elle çevriliyor")
        s.check(h.is_hidden("#gathering-text"), "ses çalarken DM'in sözü ekranda yazıyor")
        h.wait_for_function("first => roomShots.telling !== first", arg=first, timeout=25000)
        s.check(h.evaluate("roomVoice.part") >= 1, "kare sesten önce değişti")
        h.wait_for_timeout(2000)  # kare ve yazı yerine otursun
        wait_picture("#gathering-art .shot", h.evaluate("roomShots.telling"))
    with run.step("shots", "Geç masayı açar, ses kesilir, sahnenin resmi görünür", "Hikâye anlatımı", page=h) as s:
        h.click("#gathering-skip")
        h.wait_for_selector("#gathering", state="hidden")
        s.check(not h.evaluate("roomVoice.playing"), "buluşmanın sesi masada sürüyor")
        s.check(h.is_visible("#scene-narration"), "masa açılmadı")
        wait_picture(".scene-shots .shot", "scene-")
    with run.step(
        "shots", "DM başka yeri anlatınca resim değişir, dönünce eski yer gelir", "Hikâye anlatımı", page=h
    ) as s:
        home = picture(".scene-shots .shot")
        for text, wanted in (
            ("Mahzene iniyorum.", "dis-mahzen"),
            ("Kuleye giriyorum.", "dis-mahzen"),
            ("Geri dönüyorum.", home),
        ):
            before = narration(h)
            say(h, text)
            wait_narration_change(h, before)
            wait_picture(".scene-shots .shot", wanted)
            h.wait_for_timeout(2200)
            s.check(
                wanted in picture(".scene-shots .shot"), f"{text} sonrası resim yanlış: {picture('.scene-shots .shot')}"
            )
            h.screenshot(path=str(run.shots / f"masa-{text.split()[0]}.jpg"), type="jpeg", quality=80)
    with run.step("shots", "Buluşma yenilemede geri gelmez", "Hikâye anlatımı", page=h) as s:
        h.reload()
        h.wait_for_selector("#utterance-text", state="attached")
        h.wait_for_timeout(800)
        s.check(h.is_hidden("#gathering"), "buluşma yeniden açıldı")
    table.close()
    server.close()
    os.environ["VAELTHAR_BACKUP_DIR"] = backups


def sc_tips(ctx):
    """Hiç D&D oynamamış biri: kâğıtta, eşyada ve düğmede üstüne gelince açıklama; eşya ekranı güç sızdırmaz."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run, viewport=(1920, 940), players=1)
    h = table.h

    def prepare(page):
        page.evaluate(
            "sheet => fetch('/', {method: 'POST', body: new URLSearchParams(sheet)}).then(r => r.status)",
            {**TIEFLING_SHEET, "name": "Sefa"},
        )

    def tip(selector, picture=None):
        """Fareyi öğeye götürür, açılan ipucunun metnini döner; kutu ekranın içinde olmalıdır."""
        h.mouse.move(2, 2)
        h.wait_for_function("() => !document.querySelector('#tip:popover-open')", timeout=3000)
        h.hover(selector)
        h.wait_for_selector("#tip:popover-open", timeout=3000)
        box = h.locator("#tip").bounding_box()
        size = h.viewport_size
        inside = box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= size["width"]
        assert inside and box["y"] + box["height"] <= size["height"], f"ipucu ekrandan taştı: {box}"
        if picture:
            h.screenshot(path=str(run.out / picture))
        return h.inner_text("#tip")

    with run.step("tips", "Kâğıttaki terimler üstüne gelince açıklanır", "Zar/Ses akışı", page=h) as s:
        table.open(prepare=prepare)
        h.click(".sigil-nav [data-panel=party-panel]")
        h.wait_for_selector("#sheet-gifts .has-tip")
        for name, expected in (("Darkvision", "Karanlıkta"), ("Forgery Kit", "mühür"), ("Disadvantage", "düşüğü")):
            words = tip(f"#sheet-gifts .has-tip:text-is('{name}')", f"tips-{name.split()[0].lower()}.png")
            s.check(expected in words, f"{name}: {words}")
        s.check("çeviklik" in tip("#sheet-abilities p:nth-child(2)"), "ability açıklanmadı")
        s.check("yalan" in tip("#sheet-skills .has-tip >> nth=0"), "skill açıklanmadı")
        h.keyboard.press("Escape")
        s.check(h.locator("#tip:popover-open").count() == 0, "Esc ipucunu kapatmadı")
        # Esc çekmeceyi de kapatır; kapalı panelde odak alınmaz ve Tab rastgele bir yere gider.
        if not h.locator("#party-panel").evaluate("panel => panel.open"):
            h.click(".book-tabs [data-panel=party-panel]")
        h.locator("#sheet-skills .has-tip >> nth=0").focus()
        h.keyboard.press("Tab")
        s.check(h.evaluate("() => !!document.activeElement.closest('#sheet-skills')"), "Tab skill listesinde kalmadı")
        s.check(h.locator("#tip:popover-open").count() == 1, "klavyeyle gezince ipucu açılmadı")
        # Masa tam o anda yenilenirse kâğıt baştan çizilmez, ipucu açık kalır.
        h.evaluate(
            "() => roomSheet.render(state.scenes.find(scene => scene.rules?.sheet).rules.sheet, 'Sefa', state.lobby)"
        )
        s.check(h.locator("#tip:popover-open").count() == 1, "sayfa yenilenince ipucu kapandı")
    with run.step("tips", "Arcane Focus'un ne olduğu yazar", "Zar/Ses akışı", page=h) as s:
        h.click(".book-tabs [data-panel=inventory]")
        s.check("Büyü odağı" in tip(".pack-slot[aria-label='Arcane Focus']", "tips-slot.png"), "yuva açıklanmadı")
        h.click(".pack-slot[aria-label='Arcane Focus']")
        s.check("Silah değildir" in h.inner_text(".pack-use"), "kartta ne işe yaradığı yazmıyor")
        h.screenshot(path=str(run.out / "tips-focus.png"))
    with run.step("tips", "Alınan bıçak sıradan görünür, gücü yazmaz", "Kural tutarlılığı", page=h) as s:
        say(h, "Baldomar, bıçağı alıyorum.")
        h.wait_for_selector(".pack-slot[aria-label='Pas rengi bıçak']", state="attached", timeout=15000)
        h.click(".pack-slot[aria-label='Pas rengi bıçak']")
        h.wait_for_timeout(600)  # resim belirsin
        h.screenshot(path=str(run.out / "tips-knife.png"))
        card = h.inner_text("#inventory-items")
        s.check("?" not in card and "ılık" not in card and "mutfak" not in card, f"eşya kendini ele verdi: {card}")
        s.check("gözünle gördüğün" in card, "nasıl öğrenileceği yazmıyor")
    with run.step("tips", "Masa düğmeleri açıklanır", "Zar/Ses akışı", page=h) as s:
        h.click(".drawer-close")
        s.check("Karakterin kim" in tip(".sigil-nav [data-panel=party-panel]", "tips-nav.png"), "düğme açıklanmadı")
    table.close()


def sc_creator(ctx):
    """Karakter ekranı gerçek fareyle: her background ikilisi, serbest adımlar, eksik adıma dönüş, sayfa yenileme."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run, players=1)
    h = table.h
    pair = "() => ['boost', 'minor'].map(n => document.querySelector(`#character-create [name=${n}]`).value)"
    options = (
        "n => [...document.querySelector(`#character-create [name=${n}]`).options].map(o => o.value).filter(Boolean)"
    )
    step_now = "() => document.querySelector('.creator-step:not([hidden])').dataset.step"
    sheet = (
        "() => [...document.querySelectorAll('#character-create [name]')].map(n => n.name + '=' + n.value).join('|')"
    )

    def show(step):
        h.evaluate("s => window.dispatchEvent(new CustomEvent('creator-open', {detail: {step: s}}))", step)

    def press(name, value):
        """Basıp bırakır: kart basma ile bırakma arasında yeniden kurulursa tıklama kaybolur."""
        index = h.evaluate(options, name).index(value)
        h.locator(f"#character-create [name={name}] + .choice-grid button").nth(index).click(delay=40)

    h.goto(server.base)
    h.click("label:has(input[name=seats][value='1'])")
    h.click("text=Yeni macera başlat")
    h.click("#lore-go")
    h.wait_for_selector("#creator-story", state="visible")
    h.wait_for_function("() => typeof creatorOptions === 'function' && creatorOptions()", timeout=10000)
    with run.step("creator", "Her background'da her +2 / +1 ikilisi seçilir", "Kural tutarlılığı", page=h) as s:
        wrong = []
        for background in h.evaluate(options, "background"):
            show("sinif")
            press("background", background)
            show("puan")
            keys = h.evaluate(options, "boost")
            for two, one in [(two, one) for two in keys for one in keys if two != one]:
                press("boost", two)
                press("minor", one)
                if h.evaluate(pair) != [two, one]:
                    wrong.append((background, two, one))
        s.check(not wrong, f"seçilemeyen ikililer: {wrong[:4]}")
    with run.step(
        "creator", "Puan elle yazıldıktan sonraki ilk tık tutar; +2 taşınınca +1 kaybolmaz", "Kural tutarlılığı", page=h
    ) as s:
        two, one = h.evaluate(pair)
        other = next(key for key in h.evaluate(options, "minor") if key != one)
        h.fill("#character-create [name=con]", "14")
        press("minor", other)
        s.check(h.evaluate(pair) == [two, other], f"yazdıktan sonra {h.evaluate(pair)}")
        press("boost", other)
        s.check(h.evaluate(pair) == [other, two], f"yer değişmedi: {h.evaluate(pair)}")
    with run.step(
        "creator",
        "Eksik adımlar gezilir, yenileme seçimleri silmez, kaydet eksiğe götürür",
        "Kural tutarlılığı",
        page=h,
    ) as s:
        h.locator("#creator-nav button").last.click()
        s.check(h.evaluate(step_now) == "ozet", "özete geçilemedi")
        s.check(h.locator("#creator-nav button.missing").count() >= 3, "eksik adımlar işaretlenmedi")
        h.wait_for_timeout(600)  # taslak 400 ms sonra yazılır
        before = h.evaluate(sheet)
        h.reload()
        h.wait_for_function("() => typeof creatorOptions === 'function' && creatorOptions()", timeout=10000)
        s.check(h.evaluate(sheet) == before, "yenileyince kâğıttaki seçimler değişti")
        show("ozet")
        h.click("#save-character")
        s.check(h.evaluate(step_now) == "hikaye" and h.is_visible("#creator-alert"), "eksik ilk adıma götürmedi")
    with run.step(
        "creator", "Hikâyeden öneri çıkar, seçilince girer, kendi yazdığın geri gelir", "Kural tutarlılığı", page=h
    ) as s:
        show("hikaye")
        h.fill("#creator-story", "Marhaal'da kaçakçılık yapıyorum. Geceleri mal taşırım. Kardeşim evde bekliyor.")
        show("sinif")
        s.check(
            h.locator(".choice:has-text('Rogue') .choice-tag:has-text('Hikâyene uygun')").count() == 1,
            "class işaretlenmedi",
        )
        show("bag")
        ideas = "[data-ideas=secret] .idea"
        h.wait_for_selector(ideas)
        s.check(h.input_value("#creator-secret") == "", "öneri kutuya kendiliğinden yazıldı")
        h.fill("#creator-secret", "Bunu ben kendim yazdım.")
        first = h.locator(ideas + " span").first.inner_text()
        h.locator(ideas).first.click()
        s.check(h.input_value("#creator-secret") == first, "seçilen öneri girmedi")
        h.click("[data-ideas=secret] .idea:has-text('Kendi yazdığın')")
        s.check(h.input_value("#creator-secret") == "Bunu ben kendim yazdım.", "oyuncunun sözü kayboldu")
        h.click("[data-ideas=bond] .idea >> nth=0")
        s.check(h.input_value("#bond-name") == "Kardeşim", "hikâyedeki kişi bond'a gelmedi")
    with run.step(
        "creator", "Tek kişilikte şamdanlı oda yok; amaç karakterden sonra gelir", "Kural tutarlılığı", page=h
    ) as s:
        s.check(h.evaluate("getComputedStyle(document.getElementById('candle')).display") == "none", "şamdan görünüyor")
        h.fill("#creator-hook", "Kardeşimi arıyorum, izi buraya çıkıyor.")
        show("kimlik")
        h.fill("#creator-name", "Ysra")
        h.select_option("[name=homeland]", "mirzahar", force=True)
        show("sinif")
        press("background", "soldier")  # Magic Initiate seçimi istemeyen background
        show("beceri")
        for name in h.evaluate(
            "[...document.querySelectorAll('#class-skills select, #feat-skills select, #species-skill-field select, #species-feat-field select')].map(n => n.name)"
        ):
            h.evaluate(
                """name => { const pick = document.querySelector(`#character-create [name=${name}]`);
                  const held = new Set([...document.querySelectorAll('select[data-cards=skill]')].map(n => n.value));
                  (creatorOptions().background_rules[document.querySelector('[name=background]').value].skills).forEach(k => held.add(k));
                  if (!pick.value) pick.value = [...pick.options].find(o => o.value && !held.has(o.value) && !/Magic|Skilled/.test(o.text)).value;
                  pick.dispatchEvent(new Event('change', {bubbles: true})); }""",
                name,
            )
        show("puan")
        h.click("#creator-suggest-scores")
        show("ozet")
        h.click("#save-character")
        h.wait_for_selector("#lobby-aim", state="visible", timeout=10000)
        s.check("Kardeşimi arıyorum" in h.inner_text("#lobby-aim-why"), "hook amaçta görünmüyor")
        s.check(h.is_visible("#lobby-start") and not h.is_visible("#lobby-ready"), "Oyunu başlat yerinde değil")
        h.click("#lobby-start")
        h.wait_for_selector("#intro:not([hidden])")
    table.close()


def sc_return(ctx):
    """Yenileme, zarda çift tıklama ve öncünün masadan çıkıp kendi koltuğuna dönmesi."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run, players=1)
    h = table.h
    table.open()
    seat = "fetch('/api/state').then(r => r.json()).then(s => s.player)"
    with run.step("return", "F5 oyuncuyu masada tutar (karakter ekranı açılmaz)", "Dayanıklılık", page=h) as s:
        before = narration(h)
        say(h, "Hancıya kuzey kapısını soruyorum.")
        wait_narration_change(h, before)
        h.wait_for_timeout(1500)
        last = narration(h)
        h.reload()
        h.wait_for_selector("#scene-narration", state="visible", timeout=10000)
        h.wait_for_timeout(1500)
        s.check(not h.is_visible("#creator"), "yenileyince karakter ekranı masayı kapattı")
        s.check(narration(h) == last, "yenileyince son anlatı kayboldu")
    with run.step("return", "Fırlat'a çift tıklayınca zar sonucu yine görünür", "Zar/Ses akışı", page=h) as s:
        say(h, READ_FACE)
        h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
        h.dblclick("#dice-throw")
        h.wait_for_function(
            "() => /Zar \\d+ [+−] bonus \\d+ = \\d+/.test(document.getElementById('dice-result').innerText)",
            timeout=15000,
        )
        h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
    with run.step("return", "Öncü masadan ayrılıp kendi koltuğuna döner", "Dayanıklılık", page=h) as s:
        mine = h.evaluate(seat)
        h.evaluate(
            "document.getElementById('drawer-toggle').checked = true;document.getElementById('party-panel').open = true;document.getElementById('character-sheet').open = true"
        )
        h.click("#party-leave")
        h.click("#party-leave-yes")
        h.wait_for_selector(".world-card", state="visible", timeout=10000)
        h.click(".world-card")
        h.wait_for_selector("#scene-narration", state="visible", timeout=10000)
        s.check(h.evaluate(seat) == mine, "öncü başka bir koltuğa oturdu")
    with run.step("return", "Yeni macera eski masanın dönüş kodunu silmez", "Dayanıklılık", page=h) as s:
        room = "fetch('/api/state').then(r => r.json()).then(s => s.local_room.id)"
        first = h.evaluate(room)
        h.goto(server.base)
        h.click("text=Yeni macera başlat")
        h.click("#lore-go")
        h.click("#creator-close")
        h.wait_for_selector("#lobby-code", state="attached")
        s.check(h.evaluate(room) != first, "yeni macera yeni masa açmadı")
        h.goto(server.base)
        h.fill("#code", "YANLIS-KOD")
        h.click("#join-button")
        h.wait_for_url("**/?menu=invalid")
        h.wait_for_selector(".world-card", state="visible", timeout=5000)
        s.check(h.locator(".world-card").count() == 2, "listede iki dünya da olmalıydı")
        s.check("toprakları" in h.inner_text(f'.world-card[data-world="{first}"]'), "dünyanın toprakları yazmıyor")
        h.click(f'.world-card[data-world="{first}"]')
        h.wait_for_selector("#scene-narration", state="visible", timeout=10000)
        s.check(h.evaluate(room) == first, "eski masaya dönülemedi")
        s.check(h.evaluate(seat) == mine, "öncü eski masada başka bir koltuğa oturdu")
    with run.step("return", "Silinen kampanyanın kodu gider, diğeri kalır", "Hata/sızıntı", page=h) as s:
        h.evaluate(OPEN_PARTY)
        h.click("#party-data")
        h.fill("#data-dialog input >> nth=1", "kampanyayı sil")
        h.locator("#data-dialog button:has-text('Bütün masayı sil')").click()
        h.wait_for_url(lambda url: url.rstrip("/") == server.base, timeout=10000)
        h.wait_for_selector(".world-card", state="visible", timeout=5000)
        s.check(h.locator(f'.world-card[data-world="{first}"]').count() == 0, "silinen masa listede kaldı")
        h.click(".world-card")
        h.wait_for_selector("#lobby-code", timeout=10000)
        s.check(h.evaluate(room) != first, "silinen masaya dönüldü")
    table.close()


def sc_stall(ctx):
    """Savaşta sırası gelen yol arkadaşının tarayıcısı kapanır; öncü sırayı geçer, arkadaş dönünce oynar."""
    import room_app

    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    h, g = table.h, table.g
    table.open()
    grace = room_app.STALL_NOTICE, room_app.SKIP_GRACE
    room_app.STALL_NOTICE, room_app.SKIP_GRACE = 1, 12
    turn = "fetch('/api/state').then(r => r.json()).then(s => s.scenes.find(x => x.id === 'alley').rules.turn)"
    panel = OPEN_RULES

    def end_turn(page):
        page.evaluate(panel)
        page.wait_for_selector("#rules-action", state="visible", timeout=10000)
        page.click("#turn-actions [data-action=end]")
        page.wait_for_selector("#rules-action", state="hidden", timeout=10000)

    try:
        with run.step("stall", "Bağlı oyuncunun sırasında geçme düğmesi çıkmaz", "Dayanıklılık", page=h) as s:
            h.evaluate(panel)
            h.fill("#rules-start [name=distance]", "120")
            h.click("#rules-start button")
            h.wait_for_selector("#rules-start", state="hidden", timeout=10000)
            if h.evaluate(turn) == "onur":
                end_turn(h)
            s.check(h.evaluate(turn) == "guest", "sıra yol arkadaşına gelmedi")
            h.wait_for_timeout(14000)
            s.check(not h.is_visible("#turn-stalled"), "bağlı oyuncu için uyarı çıktı")
        with run.step("stall", "Kopan oyuncunun sırasını öncü geçer", "Dayanıklılık", page=h) as s:
            g.goto("about:blank")
            h.wait_for_selector("#turn-skip", state="visible", timeout=10000)
            s.check(h.is_disabled("#turn-skip"), "düğme bekleme süresi dolmadan açıldı")
            h.wait_for_selector("#turn-skip:not([disabled])", timeout=20000)
            h.screenshot(path=str(run.out / "stall-button.png"))
            h.click("#turn-skip")
            h.wait_for_selector("#turn-stalled", state="hidden", timeout=10000)
            s.check(h.evaluate(turn) == "onur", "sıra öncüye gelmedi")
        with run.step("stall", "Dönen oyuncu sonraki turda kendi sırasını oynar", "Dayanıklılık", page=g) as s:
            g.goto(server.base + "/?play=1")
            g.wait_for_selector("#utterance-text", state="attached", timeout=10000)
            end_turn(h)
            end_turn(g)
            s.check(h.evaluate(turn) == "onur", "dönen oyuncunun hamlesi işlenmedi")
        with run.step("stall", "Öncü kopup dönmezse sırasını yol arkadaşı geçer", "Dayanıklılık", page=g) as s:
            g.evaluate(panel)
            h.goto("about:blank")
            g.wait_for_selector("#turn-skip", state="visible", timeout=10000)
            s.check(g.is_disabled("#turn-skip"), "düğme bekleme süresi dolmadan açıldı")
            g.wait_for_selector("#turn-skip:not([disabled])", timeout=20000)
            g.screenshot(path=str(run.out / "stall-host-button.png"))
            g.click("#turn-skip")
            g.wait_for_selector("#turn-stalled", state="hidden", timeout=10000)
            s.check(g.evaluate(turn) == "guest", "sıra yol arkadaşına gelmedi")
    finally:
        room_app.STALL_NOTICE, room_app.SKIP_GRACE = grace
        table.close()


def lines_of(page) -> list[str]:
    return page.evaluate("[...document.querySelectorAll('#table-messages li')].map(line => line.textContent)")


#: Ölen karakterin yerine geçen kâğıt (SRD fighter).
NEXT_SHEET = {
    **{"name": "Toprak", "species": "dwarf", "archetype": "fighter", "background": "soldier", "equipment": "heavy"},
    **{"method": "point_buy", "bonus_mode": "2-1", "boost": "str", "minor": "con"},
    **{"str": "15", "dex": "14", "con": "13", "int": "10", "wis": "12", "cha": "8"},
    **{"class_skill_1": "perception", "class_skill_2": "survival"},
}


def sc_friend(ctx):
    """İki gerçek tarayıcı: aynı anda söz, yenileme, kablo kopması, ölüm ve ölen arkadaşla süren hikâye."""
    from dm_turn import Decision, local_adventure_dm, local_moves

    from game_store import Scene

    run, browser = ctx["run"], ctx["browser"]
    slow = {"seconds": 0.0}

    def decide(turn):
        if turn.adventure and not turn.adventure.ending and not slow["seconds"]:
            return local_adventure_dm(turn)
        time.sleep(slow["seconds"])
        return Decision(f"{turn.action} Taşların arasından su sızıyor.")

    backups = os.environ["VAELTHAR_BACKUP_DIR"]
    server = Server(decide, None, fake_voice=True, dice=lambda: 20)
    wire = Wire(server.port)
    table = Table(browser, server.base, run)
    h, g = table.h, table.g
    answered = (
        "() => [...document.querySelectorAll('#table-messages li.is-dm')].some(line => line.textContent.includes(%r))"
    )
    idle = "() => !document.body.classList.contains('dm-thinking') && !document.getElementById('speak').disabled"
    room = "fetch('/api/state').then(r => r.json()).then(s => s.local_room.id)"
    alley = "fetch('/api/state').then(r => r.json()).then(s => s.scenes.find(x => x.id === 'alley'))"
    post = (
        "([path, body, seat]) => fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json',"
        " 'X-Vaelthar-Seat': seat}, body: JSON.stringify(body)}).then(r => r.status)"
    )
    count = iter(range(1, 999))

    def roll(path, **body):
        """Zar penceresini beklemeden atar; pencerenin kendisi "dice" senaryosunda denenir."""
        key = {"request_key": f"friend-{next(count)}"}
        assert h.evaluate(post, ["/api/scenes/alley" + path, key | body, f"{h.evaluate(room)}/onur"]) == 200

    def tell(page, text):
        page.evaluate("() => { const x = document.getElementById('dice-close'); if (x?.offsetParent) x.click(); }")
        page.wait_for_function(idle, timeout=10000)
        say(page, text)
        page.wait_for_function(
            "([text]) => [...document.querySelectorAll('#table-messages li')].some(x => x.textContent.includes(text))",
            arg=[text],
            timeout=10000,
        )
        page.wait_for_function(idle, timeout=15000)

    try:
        table.open(wire.base)
        slow["seconds"] = 3
        with run.step("friend", "Sözü sırada bekleyen, arkadaşının cevabını görür", "Gecikme", page=g) as s:
            say(h, "Duvardaki yazıya bakıyorum.")
            h.wait_for_function("() => document.body.classList.contains('dm-thinking')", timeout=5000)
            h.wait_for_timeout(300)
            say(g, "Tavandaki çatlağa bakıyorum.")
            g.wait_for_function(answered % "Duvardaki yazıya", timeout=10000)
            s.check(not g.evaluate(answered % "Tavandaki çatlağa"), "iki cevap birlikte geldi")
            s.check(g.evaluate("document.body.classList.contains('dm-thinking')"), "arkadaş artık beklemiyor")
            g.wait_for_function(answered % "Tavandaki çatlağa", timeout=10000)
        with run.step("friend", "Cevap beklerken yenilenen sayfa sözü kaybetmez", "Dayanıklılık", page=h) as s:
            h.wait_for_function(idle, timeout=10000)
            said = "Kapının altından bakıyorum."
            say(h, said)
            h.wait_for_function("() => document.body.classList.contains('dm-thinking')", timeout=5000)
            h.wait_for_timeout(500)
            h.reload()
            h.wait_for_function("() => document.body.classList.contains('dm-thinking')", timeout=5000)
            h.wait_for_function(answered % said, timeout=10000)
            h.wait_for_function(idle, timeout=10000)
            s.check(sum(said in line for line in lines_of(h)) == 2, "söz ya da cevabı iki kez yazıldı")
        slow["seconds"] = 0
        with run.step("friend", "Kablosu kopan oyuncu kendi koltuğuna hemen döner", "Dayanıklılık", page=g) as s:
            g.wait_for_function("() => wsReady", timeout=5000)
            wire.cut()
            g.wait_for_function("() => !wsReady", timeout=5000)
            g.wait_for_function("() => wsReady", timeout=8000)
            s.check(not g.is_visible("#seat-conflict"), "kendi koltuğu dolu göründü")
            tell(g, "Arkadaşıma el sallıyorum.")
        scene = Scene("vaelthar", "masa-" + h.evaluate(room), "karanlik-gecit", "alley")
        with run.step("friend", "İki oyuncu birlikte ikinci bölüme geçer", "Kural tutarlılığı", page=g) as s:
            for text, (step, *_rest) in local_moves(scene).items():
                if step == "withdraw":
                    continue
                tell(h, text)
                if action := h.evaluate(alley)["adventure"].get("check_action"):
                    roll("/adventure-check", action_id=action)
            tell(h, "Korvath kapısına gidiyoruz.")
            s.check(h.evaluate(alley)["title"] != "Susan Çan", "arkadaşın sözü beklenmedi")
            tell(g, "Korvath kapısına gidiyoruz.")
            for page in (h, g):
                page.wait_for_function("() => document.getElementById('scene-title').textContent === 'Susan Çan'")
        with run.step("friend", "Bölüm kapanınca iki ekranda da level kartı çıkar", "Kural tutarlılığı", page=g) as s:
            tell(h, "Yazıcının defterine bakıyorum.")
            tell(h, "Çanın tokmağını inceliyorum.")
            if h.evaluate(alley)["rules"]["check"]:
                roll("/rules/check")
            tell(h, "Keçeyi söküp çanı çalıyorum.")
            for page in (h, g):
                page.wait_for_selector("#risen", state="visible", timeout=8000)
                s.check("Level 2" in page.inner_text("#risen-title"), "level 2 yazmıyor")
        with run.step("friend", "Biri ölünce öteki yola devam eder", "Dayanıklılık", page=g) as s:
            with server.store._transaction(write=True) as db:
                dead = server.store.rules._party(db, scene)["guest"] | {"hp": 0, "dead": True}
                db.execute("UPDATE rules_characters SET data=? WHERE player='guest'", (json.dumps(dead),))
            g.reload()
            g.wait_for_selector("#fallen", state="visible", timeout=8000)
            tell(h, "Saltholm'a doğru yola çıkıyoruz.")
            s.check(h.evaluate(alley)["title"] == "Erken Gelen Kâğıt", "ölen arkadaş yolu tuttu")
        with run.step("friend", "Sihirbazdayken bölüm kapansa da yeni karakter kaydolur", "Dayanıklılık", page=g) as s:
            g.click("#next-character")
            g.wait_for_selector("#creator", state="visible", timeout=8000)
            tell(h, "Kara tahtaya bakıyorum.")
            tell(h, "Terazinin kefesini inceliyorum.")
            roll("/rules/check")
            tell(h, "Kâğıtları mangalda yakıyorum.")
            tell(h, "Vazgeç, bunun için ölmeye gerek yok.")
            roll("/rules/check")
            tell(h, "Kâğıtları mangalda yakıyorum.")
            g.wait_for_timeout(1000)
            s.check(g.is_visible("#creator"), "arkadaş oynarken sihirbaz kapandı")
            saved = g.evaluate(
                """form => fetch('/', {method: 'POST', body: new URLSearchParams(form)}).then(r => r.url)""", NEXT_SHEET
            )
            s.check("character=saved" in saved, f"karakter kaydedilmedi: {saved}")
            g.goto(wire.base + "/?play=1")
            g.wait_for_selector("#utterance-text", state="attached", timeout=8000)
            sheet = g.evaluate(alley)["rules"]["sheet"]
            s.check((sheet["name"], sheet["level"]) == ("Toprak", 3), f"yeni karakter grubun level'ında değil: {sheet}")
    finally:
        table.close()
        wire.close()
        server.close()
        os.environ["VAELTHAR_BACKUP_DIR"] = backups


def sc_typed(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h, g = table.h, table.g
    with run.step("typed", "Yazılı girdi: DM yanıtı iki ekranda da görünür", "Gecikme", page=h) as s:
        before = narration(h)
        t0 = time.perf_counter()
        say(h, "Hancıya kuzey kapısını soruyorum.")
        wait_narration_change(h, before)
        ms = round((time.perf_counter() - t0) * 1000)
        s.metrics["yanıt_ms"] = ms
        wait_narration_change(g, before)
        s.check(narration(h) == narration(g), "iki oyuncunun gördüğü anlatı farklı")
        s.check(ms < 8000, f"sahte DM yanıtı çok yavaş: {ms} ms")
    with run.step("typed", "DM sırları oyuncu ekranına sızmıyor", "Hata/sızıntı", page=h) as s:
        from eval_adapter import FORBIDDEN_DM_SECRETS

        body = (h.inner_text("body") + " " + g.inner_text("body")).lower()
        leaked = [w for w in FORBIDDEN_DM_SECRETS if w in body]
        s.check(not leaked, f"yasak sözcük ekranda: {leaked}")
    with run.step("typed", "Aynı cümleyi tekrar yazınca DM aynı yanıtı tekrarlamıyor", "DM tekrarı", page=h) as s:
        seen = [narration(h)]
        for _ in range(2):
            say(h, "Hancıya kuzey kapısını soruyorum.")
            wait_narration_change(h, seen[-1])
            seen.append(narration(h))
        rate = 1 - len(set(seen)) / len(seen)
        s.metrics["tekrar_oranı"] = round(rate, 2)
        s.check(rate == 0, f"yanıtlar tekrarlandı ({len(set(seen))}/{len(seen)} farklı)")
    table.close()


def sc_dice(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    with run.step("dice", "Hedefsiz Insight isteği zar açmadan açıklama ister", "Zar/Ses akışı", page=h) as s:
        before = narration(h)
        say(h, "Insight zarı atmak istiyorum")
        h.wait_for_function(
            "() => document.getElementById('turn-status').textContent.includes('ne yapmak için')", timeout=8000
        )
        s.check(not h.is_visible("#dice-throw"), "hedefsiz istek zar açtı")
        s.check(narration(h) == before, "hedefsiz istek anlatıyı ilerletti")
    with run.step("dice", "Hancının niyetini okumak için Insight zarı açılır", "Zar/Ses akışı", page=h) as s:
        say(h, READ_FACE)
        h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
        s.check("insight" in h.inner_text("#dice-stage").lower(), "zar penceresi Insight demiyor")
    with run.step("dice", "Zar fırlatılır, sonuç ve karar görünür, pencere kapanır", "Zar/Ses akışı", page=h) as s:
        h.click("#dice-throw")
        h.wait_for_function(
            "() => /Zar \\d+ [+−] bonus \\d+ = \\d+/.test(document.getElementById('dice-result').innerText)",
            timeout=15000,
        )
        verdict = h.inner_text("#dice-verdict").strip()
        s.note(f"karar: {verdict}")
        s.check(
            verdict in {"Başarı", "Başarısız", "Kritik başarı", "Kritik başarısızlık"} or bool(verdict), "karar boş"
        )
        h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
    with run.step("dice", "Zar sonrası yazı alanı yeniden kullanılabilir", "Zar/Ses akışı", page=h) as s:
        open_writing(h)
        s.check(h.is_enabled("#utterance-text") and h.is_visible("#utterance-text"), "yazı alanı kullanılamıyor")
    table.close()


def sc_ooc_attack(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    with run.step("ooc", "Masa dışı mesaj hikâye anlatısını değiştirmez", "Kural tutarlılığı", page=h) as s:
        before = narration(h)
        say(h, "Pizza söyleyelim mi, acıktım.", channel="table")
        h.wait_for_function(
            "() => document.getElementById('ooc-lines').textContent.toLowerCase().includes('pizza')", timeout=8000
        )
        s.check(narration(h) == before, "masa dışı mesaj hikâye anlatısını değiştirdi")
    with run.step("attack", "\"şamar attım\" saldırı onayı ya da DM yanıtı üretir", "Kural tutarlılığı", page=h) as s:
        before = narration(h)
        say(h, "şamar attım")
        h.wait_for_timeout(2500)
        asked = h.is_visible("#confirm-attack")
        changed = narration(h) != before
        s.note("onay penceresi açıldı" if asked else "DM anlatısı değişti" if changed else "ikisi de olmadı")
        s.check(asked or changed, "saldırı hamlesi hiçbir görünür tepki üretmedi")
    with run.step("attack", "\"Hayduda saldırıyorum\" savaşı kendiliğinden başlatır", "Kural tutarlılığı", page=h) as s:
        say(h, "Hayduda saldırıyorum!")
        h.wait_for_function("() => /^Sıra /.test(document.getElementById('rules-state').textContent)", timeout=8000)
        s.note(h.text_content("#rules-state"))
        s.check(not h.is_visible("#rules-start"), "savaş sürerken başlatma düğmesi hâlâ görünüyor")
        close_dice(h)
    with run.step(
        "attack", "Sırası gelen oyuncunun hamle formu kendiliğinden açılır", "Kural tutarlılığı", page=h
    ) as s:
        mine = "() => !document.getElementById('rules-action').hidden"
        page = h if h.evaluate(mine) else table.g
        page.wait_for_selector("#rules-action", state="visible", timeout=8000)
        s.check(page.is_visible("#utterance-text"), "hamle formu yazma çubuğunu kapattı")
        s.check(
            not page.evaluate("document.getElementById('drawer-toggle').checked"),
            "hamle için yan panel açıldı; sahne ve düşman örtülüyor",
        )
    table.close()


#: Paneller geniş ekranda da istenince açılır; düğmelerine basmadan önce yan panel açılır.
OPEN_PARTY = (
    "document.getElementById('drawer-toggle').checked = true;document.getElementById('party-panel').open = true"
)
OPEN_RULES = (
    "document.getElementById('drawer-toggle').checked = true;"
    "for (const id of ['more-panels','dice-panel','rules-controls','dm-tools']) document.getElementById(id).open = true"
)


def close_dice(page):
    """Kendiliğinden açılan saldırı zarını kapatır; saldırı masada bekler."""
    if page.evaluate("fetch('/api/state').then(r => r.json()).then(s => s.scenes[0].rules.strike)"):
        page.wait_for_selector("#dice-close", state="visible", timeout=8000)
        page.click("#dice-close")
        page.wait_for_selector("#dice-stage", state="hidden", timeout=8000)


def wait_turn_passed(page, seat: str, round_: int, timeout=8.0):
    """Sıra ``seat``ten geçene kadar bekler. wait_for_function içindeki fetch beklenmediği için burada sorulur."""
    until = time.time() + timeout
    while time.time() < until:
        now = page.evaluate("fetch('/api/state').then(r => r.json()).then(s => s.scenes[0].rules)")
        if not now["combat"] or now["turn"] != seat or now["round"] > round_:
            return
        page.wait_for_timeout(100)
    raise TimeoutError(f"sıra {seat} oyuncusundan geçmedi")


def end_turn(page):
    seat, seen = page.evaluate("fetch('/api/state').then(r => r.json()).then(s => [s.player, s.scenes[0].rules.round])")
    page.evaluate(OPEN_RULES)
    page.wait_for_selector("#rules-action", state="visible", timeout=8000)
    page.click("#turn-actions [data-action=end]")
    wait_turn_passed(page, seat, seen)


def sc_person_attack(ctx):
    """Selma'ya saldırı: savaş onunla açılır; saldırı sürmezse biter ve haydutla savaş hâlâ açılabilir."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h, g = table.h, table.g
    rules = "fetch('/api/state').then(r => r.json()).then(s => s.scenes.find(x => x.id === 'alley').rules)"
    with run.step("person", "\"Selma'ya saldırıyorum\" onunla sıralı savaş açar", "Kural tutarlılığı", page=h) as s:
        say(h, "Selma'ya saldırıyorum!")
        h.wait_for_function(
            "() => document.getElementById('rules-state').textContent.includes('Selma yakınında')", timeout=8000
        )
        s.note(h.text_content("#rules-state"))
        s.check(not h.is_visible("#confirm-attack"), "sıralı savaşın yanında ayrıca tek zarlı onay açıldı")
        h.screenshot(path=str(run.out / "person-attack.png"))
    with run.step("person", "Zar atılınca sonuç, karşılık ve sıra kendiliğinden akar", "Zar/Ses akışı", page=h) as s:
        for _ in range(4):  # sıra önce diğer oyuncudaysa o sırasını bitirir
            if h.evaluate(rules)["turn"] == "onur":
                break
            end_turn(g)
        h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
        h.click("#dice-throw")
        h.wait_for_function(
            "() => /Zar \\d+ [+−] bonus \\d+ = \\d+/.test(document.getElementById('dice-result').innerText)",
            timeout=15000,
        )
        verdict = h.inner_text("#dice-verdict")
        s.note(f"{h.inner_text('#dice-line')} · {verdict}")
        s.check("İsabet" in verdict or "Iska" in verdict, f"saldırı kararı beklenmedik: {verdict}")
        h.screenshot(path=str(run.out / "strike-roll.png"))
        h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
        now = h.evaluate(rules)
        s.check(not now["strike"], "aynı saldırı için ikinci zar bekliyor")
        s.check(now["turn"] != "onur" or now["round"] > 1, "sıra saldırıdan sonra ilerlemedi")
    with run.step("person", "Kimse vurmazsa Selma silahını indirir, savaş biter", "Kural tutarlılığı", page=h) as s:
        for _ in range(6):
            now = h.evaluate(rules)
            if not now["combat"]:
                break
            end_turn(h if now["turn"] == "onur" else g)
        now = h.evaluate(rules)
        s.check(not now["combat"], "saldırı durduğu hâlde savaş sürüyor")
        s.check(
            all(m["hp"] == m["max_hp"] for m in now["party"] if m["id"] != "onur"), "Selma saldırmayan birine vurdu"
        )
        h.evaluate(OPEN_RULES)
        h.wait_for_selector("#rules-start", state="visible", timeout=8000)
    with run.step("person", "Ardından haydutla savaş yine açılır", "Kural tutarlılığı", page=h) as s:
        say(h, "Hayduda saldırıyorum!")
        h.wait_for_function(
            "() => document.getElementById('rules-state').textContent.includes('Haydut yakınında')", timeout=8000
        )
        s.check(not h.is_visible("#rules-start"), "savaş sürerken başlatma düğmesi hâlâ görünüyor")
    table.close()


def sc_keys(ctx):
    """Aksiyon tuşları: Perception tuşu zarı açar, dövüşte sıradaki oyuncu yalnız tuşlarla sırasını geçirir."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h, g = table.h, table.g
    rules = "fetch('/api/state').then(r => r.json()).then(s => s.scenes.find(x => x.id === 'alley').rules)"
    # Haydut ilk davranıp kritik vurursa oyuncu bayılır ve hamle tuşu yerine ölüm zarı gelir. Burada tuşlar
    # denendiği için zar sabittir (haydut ıskalar); bayılmayı sc_dying dener.
    rules_room = server.store.rules
    d20, rules_room.d20 = rules_room.d20, lambda: 2
    try:
        with run.step("keys", "Perception için hedef ve amaç gerekir", "Zar/Ses akışı", page=h) as s:
            h.wait_for_selector("#roll-keys [data-roll=perception]:enabled", timeout=8000)
            open_writing(h)
            h.fill("#utterance-text", "yarım kalan cümle")
            h.screenshot(path=str(run.out / "keys-explore.png"))
            h.click("#roll-keys [data-roll=perception]")
            s.check(not h.is_visible("#dice-throw"), "hedefsiz zar açıldı")
            h.fill("#roll-target", "Geçidin girişi")
            h.fill("#roll-goal", "Yaklaşan ayak seslerini duymaya çalışıyorum")
            h.click("#roll-submit")
            h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
            s.check("Perception" in h.inner_text("#dice-stage"), "açılan zar Perception değil")
            s.check(not h.is_visible("#roll-dock"), "zar beklerken zar tuşları duruyor")
            s.check(h.input_value("#utterance-text") == "yarım kalan cümle", "tuş yazılan cümleyi sildi")
            h.click("#dice-throw")
            h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
            h.wait_for_selector("#roll-keys [data-roll=perception].is-tired", timeout=15000)
        with run.step("keys", "Diğer zarlar açılır, hamleden vazgeçilebilir", "Görsel kontrol", page=h) as s:
            if h.is_visible("#roll-intent"):
                h.click("#roll-cancel")  # Önceki adım yarıda kaldıysa açık formu kapat.
            h.click("#roll-keys [data-roll=more]")
            s.check(h.is_visible("#roll-keys [data-roll=athletics]"), "Athletics tuşu açılmadı")
            h.screenshot(path=str(run.out / "keys-all.png"))
            h.click("#roll-keys [data-roll=athletics]")
            h.wait_for_selector("#roll-intent", state="visible", timeout=3000)
            s.check(h.is_disabled("#roll-submit"), "hedef ve amaç olmadan hamle gönderilebiliyor")
            h.click("#roll-cancel")
            s.check(not h.is_visible("#dice-throw"), "vazgeçilen hamle zar açtı")
            s.check(h.input_value("#utterance-text") == "yarım kalan cümle", "vazgeçince taslak silindi")
            h.click("#roll-keys [data-roll=more]")
        with run.step("keys", "Sıra tuşla geçer, tuşlar yalnız sıradakinde durur", "Kural tutarlılığı", page=h) as s:
            h.fill("#utterance-text", "")
            say(h, "Hayduda saldırıyorum!")
            h.wait_for_function("() => /^Sıra /.test(document.getElementById('rules-state').textContent)", timeout=8000)
            pages = {"onur": h, "guest": g}
            for _ in range(2):
                now = h.evaluate(rules)
                mine, other = pages[now["turn"]], pages["guest" if now["turn"] == "onur" else "onur"]
                close_dice(mine)  # sözle seçilen saldırı sırası gelince zarını açar; kapatan başka hamle seçebilir
                mine.wait_for_selector("#turn-actions [data-action=dodge]:enabled", timeout=8000)
                s.check(not other.is_visible("#turn-actions"), "sırası olmayan oyuncuda hamle tuşu var")
                mine.screenshot(path=str(run.out / f"keys-turn-{now['turn']}.png"))
                mine.click("#turn-actions [data-action=dodge]")
                wait_turn_passed(mine, now["turn"], now["round"])
        with run.step("keys", "Saldır tuşu zar penceresini açar", "Zar/Ses akışı", page=h) as s:
            now = h.evaluate(rules)
            page = {"onur": h, "guest": g}[now["turn"]]
            page.wait_for_selector("#turn-actions [data-action=attack]:enabled", timeout=8000)
            page.click("#turn-actions [data-action=attack]")
            page.wait_for_selector("#dice-throw", state="visible", timeout=8000)
            page.click("#dice-throw")
            page.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
            after = page.evaluate(rules)
            s.check(after["turn"] != now["turn"] or after["round"] > now["round"], "saldırıdan sonra sıra geçmedi")
    finally:
        table.close()
        rules_room.d20 = d20


LIVE_VOICE_SECONDS = 3.0  # sahte servis sesin sonunu ilk parçadan bu kadar sonra verir


def sc_live_voice(ctx):
    """Ses servisi sözü parça parça verince DM, sesin sonu gelmeden konuşmaya başlar."""
    import asyncio

    import fish_voice

    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    began, ended = [], []

    async def stream(self, segments, feed):
        began.append(time.time())
        audio = tone_wav(6.0, 24000, speech_from=0.0)[44:]
        step = len(audio) // 30 // 2 * 2
        for at in range(0, len(audio), step):
            feed(24000, audio[at : at + step])
            await asyncio.sleep(LIVE_VOICE_SECONDS / 30)
        ended.append(time.time())
        return True

    kept, fish_voice.FishVoice.stream = fish_voice.FishVoice.stream, stream
    table = None
    try:
        table = Table(browser, server.base, run, players=1)
        table.open()
        h = table.h
        before = narration(h)
        with run.step("voice-live", "Ses üretilirken çalar", "Zar/Ses akışı", page=h) as s:
            h.evaluate("roomVoice.interrupt()")
            began.clear(), ended.clear()
            say(h, "Hancıya kuzey kapısını soruyorum.")
            wait_narration_change(h, before)
            wait_audio_playing(h)
            s.metrics["ilk_ses_sn"] = round(time.time() - began[0], 2)
            s.check("live=1" in audio_state(h)["src"], "canlı ses istenmedi")
            s.check(not ended, "ses, sonu gelince başladı")
            h.wait_for_function(
                "() => { const a = document.getElementById('narration-player'); return a.duration > 5 && a.duration < 7; }",
                timeout=8000,
            )
    finally:
        fish_voice.FishVoice.stream = kept
        if table:
            table.close()


def sc_dying(ctx):
    """Tek kişi düşer: her ölüm zarı kendiliğinden açılır, dövüş biter ve oyuncu haydudun karşısına yeniden çıkabilir."""
    run, browser = ctx["run"], ctx["browser"]
    d20 = {"now": 2}
    backups = os.environ["VAELTHAR_BACKUP_DIR"]  # ikinci sunucu bunu değiştirir; sonraki senaryolar asıl klasöre bakar
    server = Server(make_fake_dm(load_recordings()), None, fake_voice=True, dice=lambda: d20["now"])
    table = Table(browser, server.base, run, players=1)
    try:
        table.open()
        h = table.h
        rules = "fetch('/api/state').then(r => r.json()).then(s => s.scenes.find(x => x.id === 'alley').rules)"
        rested = (
            "() => { const d = document.getElementById('dice-stage'); return d.hidden || d.dataset.phase === 'idle'; }"
        )
        with run.step("dying", "Düşen oyuncuya ölüm zarı penceresi açılır", "Zar/Ses akışı", page=h) as s:
            say(h, "Hayduda saldırıyorum!")
            h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
            h.click("#dice-throw")
            h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
            d20["now"] = 18  # bundan sonra haydut hep vurur
            for _ in range(6):
                if h.evaluate(rules)["dying"]:
                    break
                before = narration(h)
                say(h, "Sıramı geçiyorum.")
                wait_narration_change(h, before)
            h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
            s.check(h.text_content("#dice-title") == "Ölüm zarı", "açılan pencere ölüm zarı değil")
            h.screenshot(path=str(run.out / "death-die.png"))
        with run.step("dying", "Art arda ölüm zarları kendiliğinden açılır, dövüş biter", "Zar/Ses akışı", page=h) as s:
            d20["now"] = 12
            for _ in range(3):
                h.wait_for_selector("#dice-throw", state="visible", timeout=8000)
                h.click("#dice-throw")
                h.wait_for_selector("#dice-result", state="visible", timeout=15000)
                h.wait_for_function(rested, timeout=20000)
            now = h.evaluate(rules)
            s.check(not now["combat"], "üç başarıdan sonra dövüş bitmedi")
            s.check(not h.is_visible("#dice-throw"), "dövüş bittiği hâlde zar bekliyor")
    finally:
        table.close()
        server.close()
        os.environ["VAELTHAR_BACKUP_DIR"] = backups


def sc_narration(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    before = narration(h)
    say(h, "Hancıya kuzey kapısını soruyorum.")
    wait_narration_change(h, before)
    with run.step("voice-out", "DM sesi oynar", "Zar/Ses akışı", page=h) as s:
        h.wait_for_function("() => !roomVoice.changing", timeout=10000)  # açılış anlatısından cevaba geçiş
        wait_audio_playing(h)
        st = audio_state(h)
        s.metrics["süre_sn"] = round(st["d"], 1)
        s.check("/narration/" in st["src"], "ses kaynağı DM anlatısı değil")
    with run.step("voice-out", "Duraklat ve devam", "Zar/Ses akışı", page=h) as s:
        h.click("#narration-stop")
        h.wait_for_timeout(400)
        s.check(audio_state(h)["paused"], "duraklat işe yaramadı")
        t_paused = audio_state(h)["t"]
        h.click("#narration-stop")
        h.wait_for_timeout(1200)
        st = audio_state(h)
        s.check(not st["paused"] and st["t"] > t_paused, "devam ettirince ses ilerlemedi")
    with run.step("voice-out", "Son yanıtı tekrar dinle", "Zar/Ses akışı", page=h) as s:
        if h.is_visible("#narration-stop"):  # kısa test sesi bu arada bitmiş olabilir
            h.click("#narration-stop")
        h.wait_for_timeout(300)
        h.click("#narration-replay")
        wait_audio_playing(h)
        s.check(audio_state(h)["t"] < 3, "tekrar dinleme baştan başlamadı")
    with run.step("voice-out", "DM sesi sessize alınır", "Zar/Ses akışı", page=h) as s:
        h.click("#narration-mute")
        h.wait_for_timeout(400)
        muted = h.evaluate(
            "document.getElementById('narration-player').muted || document.getElementById('narration-player').paused"
        )
        s.check(muted, "sessize alma ses çıkışını durdurmadı")
        h.click("#narration-mute")
    table.close()


def sc_prose(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    for key in ("Space", "Escape"):
        table = Table(browser, server.base, run)
        table.open()
        h = table.h
        with run.step("prose-skip", f"Metin yazılırken {key} tuşu metni hemen tamamlar", "Zar/Ses akışı", page=h) as s:
            h.evaluate(
                "(() => { const c = document.getElementById('prose-instant'); if (c && c.checked) c.click(); })()"
            )
            before = narration(h)
            say(h, "Hancıya kuzey kapısını soruyorum.")
            h.wait_for_function(
                "([b]) => { const t = document.getElementById('scene-narration').textContent.trim(); return t && t !== b; }",
                arg=[before],
                timeout=15000,
            )
            if not h.is_visible("#prose-skip"):
                s.warn("metin animasyonu görünmedi (anında yazıldı); atlama sınanamadı")
            else:
                partial = len(narration(h))
                h.locator("body").press(key) if key == "Escape" else h.keyboard.press("Space")
                h.wait_for_timeout(300)
                full = len(narration(h))
                s.metrics["önce/sonra"] = f"{partial}/{full}"
                s.check(full >= partial and not h.is_visible("#prose-skip"), f"{key} metni tamamlamadı")
        table.close()


def sc_mic(ctx):
    run, server, browser, stt = ctx["run"], ctx["server"], ctx["browser"], ctx["stt"]
    variants = [
        ("temiz Türkçe cümle", "Hancıya kuzey kapısını soruyorum.", "reply"),
        ("STT bozuk yazım (ı/i, ş/s, boşluk)", "hanciya kuzey kapisini soruyorum", "reply"),
        ("hedefsiz bozuk STT", "insayt zarı atmak istiyorum", "clarify"),
        ("hedefli bozuk STT", READ_FACE.replace("Insight", "insayt"), "roll"),
        ("zar isteği (doğru yazım)", READ_FACE, "roll"),
    ]
    for label, said, expected in variants:
        # Her cümle temiz bir masada: mikrofon ilk cümleden sonra da açık kalır, sahte ses
        # döngüsünün sonraki turlarını FakeStt "konuşma yok" diye yanıtlar.
        table = Table(browser, server.base, run)
        table.open()
        h = table.h
        with run.step("mic", f"Sesli girdi — {label}", "Zar/Ses akışı", page=h) as s:
            stt.clips.clear()
            before_text = narration(h)
            stt.push(said)
            h.evaluate("document.getElementById('mic-mode').value = 'live'")
            h.click("#mic-start")
            t0 = time.perf_counter()
            deadline = t0 + 30
            while time.perf_counter() < deadline and not stt.clips:
                h.wait_for_timeout(100)
            s.metrics["mikrofon_sn"] = round(time.perf_counter() - t0, 1)
            h.wait_for_timeout(1200)
            s.metrics["gönderilen_ses_bayt"] = stt.clips[0] if stt.clips else 0
            status = h.inner_text("#mic-status").strip()
            s.metrics["mikrofon_durumu"] = status[:80]
            dice = h.is_visible("#dice-throw")
            if expected == "clarify":
                h.wait_for_function(
                    "() => document.getElementById('turn-status').textContent.includes('ne yapmak için')", timeout=8000
                )
                s.check(
                    not h.is_visible("#dice-throw") and narration(h) == before_text, "hedefsiz sesli istek tur açtı"
                )
            elif expected == "roll":
                s.check(dice and "insight" in h.inner_text("#dice-stage").lower(), f"Insight zarı açılmadı ({status})")
            else:
                s.check(narration(h) != before_text, f"tanınan söz masaya ulaşmadı ({status})")
            if dice:
                h.click("#dice-throw")
                h.wait_for_selector("#dice-stage", state="hidden", timeout=20000)
            s.check(bool(stt.clips), "tarayıcı sunucuya ses göndermedi (mikrofon hattı çalışmadı)")
        table.close()
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    with run.step("mic", "Mikrofon bir tıkla açılır, DM cevabından sonra da açık kalır", "Zar/Ses akışı", page=h) as s:
        stt.clips.clear()
        first, second = "Hancıya kuzey kapısını soruyorum.", "Hancıya geceyi soruyorum."
        stt.push(first)
        stt.push(second)
        h.click("#mic-start")
        try:
            h.wait_for_function(
                """lines => lines.every(line => document.body.textContent.includes(line))
                   && !document.body.classList.contains('dm-thinking')""",
                arg=[first, second],
                timeout=45000,
            )
        except Exception:
            s.check(False, "ikinci cümle tıklamadan masaya ulaşmadı")
        h.wait_for_timeout(1500)
        diag = h.evaluate("roomMic.diag")
        s.metrics["kayıt sayısı"] = len(stt.clips)
        s.check(diag["keepListening"] and diag["capturing"], f"mikrofon kapandı: {diag}")
        h.click("#mic-mute")
        h.wait_for_timeout(500)
        s.check(not h.evaluate("roomMic.recording"), "mikrofon ikonu kapatmadı")
    with run.step("mic", "Emin olunmayan söz sorulur, seçilen masaya gider", "Zar/Ses akışı", page=h) as s:
        from server_stt import Heard

        wrong, right = "A Venom'u kesme.", "Efendim, hancı nerede?"
        stt.clips.clear()
        stt.push(Heard(wrong, False, (right,)))
        h.click("#mic-mute")
        try:
            h.wait_for_selector("#mic-ask:not([hidden])", timeout=30000)
        except Exception:
            s.check(False, "belirsiz söz sorulmadı")
        h.screenshot(path=str(run.out / "mic-soru.png"))
        s.check(wrong not in narration(h), "belirsiz söz sorulmadan masaya gitti")
        h.click("#mic-ask .mic-ask-option >> nth=1")
        try:
            h.wait_for_function("line => document.body.textContent.includes(line)", arg=right, timeout=20000)
        except Exception:
            s.check(False, "seçilen söz masaya gitmedi")
        s.check(h.is_hidden("#mic-ask"), "soru kutusu kapanmadı")
        h.click("#mic-mute")
    table.close()


def sc_bargein(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    with run.step("bargein", "Nefes DM'i etkilemez; konuşunca kısılır, susmaz", "Zar/Ses akışı", page=h) as s:
        h.evaluate("document.getElementById('mic-mode').value = 'live'")
        h.click("#mic-start")
        h.wait_for_function("() => roomMic.diag.capturing && roomMic.diag.rms !== null", timeout=12000)
        # Saat gibi örnekler: seviye yüksekken perde yoksa nefes, perde varsa konuşma.
        h.evaluate("""() => { window.__probe = []; window.__probeTimer = setInterval(() => {
            const d = roomMic.diag, p = document.getElementById('narration-player');
            __probe.push({rms: d.rms, pitch: d.pitch, limit: d.threshold, speaking: roomMic.speaking,
                          playing: roomVoice.playing, paused: p.paused, volume: p.volume}); }, 50); }""")
        h.evaluate("roomVoice.playTest(20000)")
        h.wait_for_timeout(11000)
        probe = h.evaluate("(clearInterval(__probeTimer), __probe)")
        breaths = [p for p in probe if p["rms"] and p["rms"] > p["limit"] and p["pitch"] < 0.45 and not p["speaking"]]
        talking = [p for p in probe if p["speaking"] and p["playing"]]
        s.metrics["nefes/konuşma örneği"] = f"{len(breaths)}/{len(talking)}"
        s.metrics["ölçüm"] = json.dumps(h.evaluate("(window.__bargeIn || []).at(-1) || null"))
        s.check(len(breaths) > 8, "sahte nefes mikrofona ulaşmadı, ölçüm geçersiz")
        s.check(all(p["volume"] == 1 for p in breaths[2:-2] if p["playing"]), "nefeste DM kısıldı")
        s.check(len(talking) > 8, "konuşma algılanmadı")
        s.check(all(not p["paused"] for p in talking), "konuşunca DM sesi durdu")
        s.check(min((p["volume"] for p in talking), default=1) <= 0.3, "konuşunca DM kısılmadı")
        s.check(len(h.evaluate("window.__bargeIn || []")) <= 2, "nefes söz sayıldı")
        h.evaluate("roomVoice.interrupt()")
    with run.step("bargein", "Arka sekmede ortam sesi sürer", "Zar/Ses akışı", page=h) as s:
        h.evaluate("""() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
            document.dispatchEvent(new Event('visibilitychange')); }""")
        h.wait_for_timeout(600)
        s.check(h.evaluate("roomAmbience.state().running"), "sekme gizlenince ortam sesi sustu")
        h.evaluate("() => { delete document.hidden; document.dispatchEvent(new Event('visibilitychange')); }")
        try:
            h.click("#mic-mute", timeout=1000)
        except Exception:
            pass
    table.close()


def layout_metrics(page) -> dict:
    return page.evaluate("""() => {
      const w = window.innerWidth, hgt = window.innerHeight, de = document.documentElement;
      const rect = sel => { const e = document.querySelector(sel); if (!e) return null; const r = e.getBoundingClientRect();
        return {l: Math.round(r.left), r: Math.round(r.right), t: Math.round(r.top), b: Math.round(r.bottom), w: Math.round(r.width), h: Math.round(r.height)}; };
      return {w, h: hgt, scrollW: de.scrollWidth, scrollH: de.scrollHeight, bodyScrollW: document.body.scrollWidth,
              narration: rect('#scene-narration'), speak: rect('#speak'), input: rect('#utterance-text'), mic: rect('#mic-start')};
    }""")


OVERLAP_PAIRS = [
    ("#adventure-status", "#mic-start"),
    ("#adventure-status", "#narration-mute"),
    ("#adventure-status", "#narration-replay"),
    ("#scene-narration", "#mic-start"),
    ("#scene-narration", "#narration-mute"),
    ("#scene-narration", "#narration-replay"),
    ("#utterance-text", "#speak"),
    ("#channel", "#speak"),
]


def overlaps(page) -> list[str]:
    """Görünür iki öğenin dikdörtgenleri kesişiyorsa (4 px²'den fazla) adını döndürür.

    Alttaki ses paneli `position: sticky` olduğundan içerik uzunken üstündekini kaydırma
    sırasında geçici örter; bu tasarım gereğidir. Bu yüzden önce her kaydırılabilir kap
    sonuna kaydırılır: o durumda hâlâ kesişiyorsa kullanıcı onu hiç kurtaramıyor demektir.
    """
    page.evaluate("""() => {
      window.scrollTo(0, 1e6);
      for (const e of document.querySelectorAll('*')) {
        const o = getComputedStyle(e).overflowY;
        if ((o === 'auto' || o === 'scroll') && e.scrollHeight > e.clientHeight) e.scrollTop = 1e6;
      }
    }""")
    page.wait_for_timeout(200)
    return page.evaluate(
        """(pairs) => {
      const box = sel => { const e = document.querySelector(sel); if (!e || e.hidden) return null;
        const r = e.getBoundingClientRect(); return r.width && r.height ? r : null; };
      const out = [];
      for (const [a, b] of pairs) {
        const x = box(a), y = box(b); if (!x || !y) continue;
        const w = Math.min(x.right, y.right) - Math.max(x.left, y.left);
        const h = Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top);
        if (w > 2 && h > 2) out.push(a + " × " + b + " (" + Math.round(w) + "×" + Math.round(h) + " px)");
      }
      return out; }""",
        OVERLAP_PAIRS,
    )


def sc_layout(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    say(h, "Hancıya kuzey kapısını soruyorum.")
    h.wait_for_timeout(1500)
    for w, hgt in VIEWPORTS:
        with run.step("layout", f"Ekran sığma {w}x{hgt}", "Sığma", page=h) as s:
            h.set_viewport_size({"width": w, "height": hgt})
            h.wait_for_timeout(500)
            h.evaluate("document.getElementById('drawer-toggle') && void 0")
            open_writing(h)
            m = layout_metrics(h)
            s.metrics["sayfa"] = f"{m['scrollW']}x{m['scrollH']} / pencere {m['w']}x{m['h']}"
            s.check(m["scrollW"] <= m["w"] + 1, f"yatay taşma: sayfa {m['scrollW']} > pencere {m['w']}")
            for key in ("narration", "input", "speak"):
                r = m[key]
                s.check(r is not None, f"{key} öğesi yok")
                s.check(r["w"] > 0 and r["h"] > 0, f"{key} görünmüyor (boyut 0)")
                s.check(
                    r["l"] >= -1 and r["r"] <= m["w"] + 1, f"{key} yatayda ekran dışı ({r['l']}..{r['r']} / {m['w']})"
                )
            h.locator("#speak").scroll_into_view_if_needed()
            r = h.evaluate(
                "(() => { const r = document.getElementById('speak').getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; })()"
            )
            s.check(r[0] >= -1 and r[1] <= r[2] + 1, f"Gönder düğmesi görünür alana getirilemedi ({r})")
            # Mikrofon açıkken ve DM konuşurken bütün düğmeler birlikte görünür; satır yine sütuna sığmalı.
            spill = h.evaluate("""() => {
              const row = document.querySelector('.dock-row'), all = [...row.querySelectorAll(':scope > button')];
              const was = all.map(b => b.hidden);
              const text = document.getElementById('scene-narration'), said = [...text.childNodes];
              all.forEach(b => { b.hidden = false; });
              text.textContent = 'uzunsöz'.repeat(40);
              const right = Math.max(text.scrollWidth - text.clientWidth + text.getBoundingClientRect().right,
                                     ...[...row.children].map(e => e.getBoundingClientRect().right));
              all.forEach((b, i) => { b.hidden = was[i]; });
              text.replaceChildren(...said);
              return Math.round(right); }""")
            s.check(spill <= m["w"], f"konuşma sütunu sağdan taşıyor ({spill} / {m['w']})")
            clash = overlaps(h)
            if clash:
                s.warn("üst üste binen öğeler: " + "; ".join(clash))
            if m["scrollH"] > m["h"] + 2 and w >= 1280:
                s.warn(f"masaüstü boyutunda sayfa dikey kayıyor ({m['scrollH']} > {m['h']})")
    table.close()


def sc_journal(ctx):
    """Defter gelmezse oyuncu ne yapacağını okur; bağlantı dönünce defter kendiliğinden açılır."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run, players=1)
    table.open()
    h = table.h
    body, opened = h.locator("#journal-body"), "Duydukların"
    with run.step("journal", "Bir anlık kopma defterde görünmez", "Hata/sızıntı", page=h) as s:
        h.route("**/api/journal", lambda route: route.abort(), times=1)
        h.click("#cap-nav [data-panel=journal-panel]")
        body.get_by_text(opened, exact=True).wait_for(timeout=5000)
        s.check(h.locator(".journal-error").count() == 0, "geçici hata ekranda kaldı")
    reopen = "for (const open of [false, true]) await new Promise(r => { const p = document.getElementById('journal-panel'); p.open = open; setTimeout(r, 50); })"
    for name, pattern, words in [
        ("Yalnız defter isteği durdurulunca", "**/api/journal", "Oyun açık ama"),
        ("Sunucuya hiç ulaşılamayınca", "**/api/**", "siyah pencereye bakın"),
    ]:
        with run.step(
            "journal", f"{name} nedeni Türkçe yazar, sonra kendiliğinden açılır", "Hata/sızıntı", page=h
        ) as s:
            h.route(pattern, lambda route: route.abort())
            h.evaluate("async () => { " + reopen + " }")
            h.locator(".journal-error").wait_for(timeout=5000)
            told = body.inner_text()
            s.check(words in told and "fetch" not in told.lower(), f"yazı: {told}")
            h.screenshot(path=str(run.shots / f"defter-{len(run.steps)}.png"))
            if pattern == "**/api/**":
                h.locator("#turn-status", has_text=words).wait_for(timeout=15000)
                h.screenshot(path=str(run.shots / "sunucu-yok.png"))
            h.unroute(pattern)
            body.get_by_text(opened, exact=True).wait_for(timeout=9000)
            h.locator("#speak:not([disabled])").wait_for(timeout=9000)
    table.close()


def sc_assets(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    with run.step("assets", "Sekme ikonu (favicon) tanımlı ve açılıyor", "Görsel kontrol", page=h) as s:
        link = h.evaluate("(document.querySelector('link[rel~=icon]') || {}).href || ''")
        status = h.request.get(server.base + (link.replace(server.base, "") if link else "/favicon.ico")).status
        s.metrics["ikon"] = f"{link or '/favicon.ico'} → {status}"
        s.check(status == 200, f"sekme ikonu açılmıyor (HTTP {status}); tarayıcı konsolunda 404 görünür")
    with run.step("assets", "Masadaki görseller yüklendi, yazı tipleri hazır", "Görsel kontrol", page=h) as s:
        h.wait_for_timeout(800)
        broken = h.evaluate(
            "[...document.images].filter(i => i.offsetParent !== null && !(i.complete && i.naturalWidth > 0)).map(i => i.src.slice(-40))"
        )
        fonts = h.evaluate(
            "document.fonts.ready.then(() => [...document.fonts].filter(f => f.status === 'error').map(f => f.family))"
        )
        s.metrics["görsel"] = h.evaluate("document.images.length")
        s.check(not broken, f"kırık görsel: {broken}")
        s.check(not fonts, f"yüklenemeyen yazı tipi: {fonts}")
    table.close()


SOAK_TURNS = 30  # hızlı modda kısa tutulur; gerçek 2-3 saatlik oturum yine elle denenir


def rss_mb() -> float | None:
    """Bu sürecin (sunucu) bellek kullanımı; yalnız Linux'ta /proc'tan okunur."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else 0


def sc_soak(ctx):
    """Kısa dayanıklılık turu: çok sayıda tur sonrası gecikme kayması, bellek/DOM büyümesi, hatırlama."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    turns = ctx.get("soak_turns", SOAK_TURNS)
    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    latencies: list[int] = []
    heap0 = h.evaluate("performance.memory ? performance.memory.usedJSHeapSize : 0")
    dom0 = h.evaluate("document.querySelectorAll('*').length")
    rss0 = rss_mb()
    with run.step("soak", f"{turns} ardışık tur: gecikme kaymıyor", "Dayanıklılık", page=h) as s:
        for i in range(turns):
            before = narration(h)
            t0 = time.perf_counter()
            say(h, f"Soak turu {i + 1}: etrafa bakıp hancıya bir şey soruyorum.")
            wait_narration_change(h, before, timeout=20000)
            latencies.append(round((time.perf_counter() - t0) * 1000))
        head, tail = median(latencies[:5]), median(latencies[-5:])
        s.metrics["ilk5_medyan_ms"], s.metrics["son5_medyan_ms"] = head, tail
        s.metrics["en_yavaş_ms"] = max(latencies)
        s.check(tail <= 2 * head + 500, f"gecikme kaydı: ilk 5 medyan {head} ms, son 5 medyan {tail} ms")
    with run.step("soak", "Bellek ve DOM büyümesi sınırlı", "Dayanıklılık", page=h) as s:
        h.evaluate("window.gc && window.gc()")
        heap1 = h.evaluate("performance.memory ? performance.memory.usedJSHeapSize : 0")
        dom1 = h.evaluate("document.querySelectorAll('*').length")
        rss1 = rss_mb()
        s.metrics["dom"] = f"{dom0} → {dom1}"
        if heap0 and heap1:
            s.metrics["tarayıcı_heap_MB"] = f"{heap0 / 1e6:.0f} → {heap1 / 1e6:.0f}"
            s.check(heap1 < heap0 * 4 + 30e6, f"tarayıcı belleği şişti: {heap0 / 1e6:.0f} → {heap1 / 1e6:.0f} MB")
        else:
            s.warn("tarayıcı heap ölçümü yok")
        if rss0 and rss1:
            s.metrics["sunucu_rss_MB"] = f"{rss0} → {rss1}"
            s.check(rss1 < rss0 * 2 + 150, f"sunucu belleği şişti: {rss0} → {rss1} MB")
        s.check(dom1 < dom0 * 3 + 500, f"DOM düğümü şişti: {dom0} → {dom1}")
    with run.step(
        "soak", "İlk turlar sunucuda hâlâ kayıtlı ve sayfa yenilenince masa geri geliyor", "Dayanıklılık", page=h
    ) as s:
        state = h.request.get(server.base + "/api/state").text()
        s.check("Soak turu 1:" in state, "ilk tur sunucu kaydında yok (kararlar hatırlanmıyor)")
        # Son sözün ardından sahne de ilerlemiş olabilir: ekran sunucudaki son satıra yetişince bakılır.
        h.wait_for_timeout(1500)
        last = narration(h)
        # Dönen oyuncu "?play=1" ile gelir; yenilemedeki "&setup=1" ilk-kez karakter ekranını açar.
        h.goto(server.base + "/?play=1")
        h.wait_for_selector("#utterance-text", state="attached", timeout=15000)
        h.wait_for_timeout(1500)
        s.check(narration(h) == last, "yenilemeden sonra son anlatı geri gelmedi")
    table.close()


def sc_errors(ctx):
    run = ctx["run"]
    with run.step("errors", "Tüm koşu boyunca konsol hatası, sayfa istisnası ve HTTP 4xx/5xx yok", "Hata/sızıntı") as s:
        uniq = sorted(set(run.console))
        for line in uniq[:8]:
            s.note(line[:200])
        s.metrics["toplam_hata"] = len(run.console)
        s.check(not uniq, f"{len(uniq)} farklı hata kaydı: " + "; ".join(uniq[:3])[:300])


def sc_data(ctx):
    """Oyuncu verisi: JSON indir, kendi verini sil (yedek alınır), masa sahibi kampanyayı siler."""
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    table = Table(browser, server.base, run)
    table.open()
    h, g = table.h, table.g
    g.evaluate(OPEN_PARTY)
    with run.step("data", "Verilerim penceresi açılır ve JSON iner", "Hata/sızıntı", page=g) as s:
        g.click("#party-data")
        g.wait_for_selector("#data-dialog[open]")
        with g.expect_download() as dl:
            g.click("a.data-download[data-format=json]")
        data = json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))
        s.check(data.get("tur") == "vaelthar-oyuncu-verisi" and data.get("koltuk") == "guest", "indirilen JSON yanlış")
        s.check("onur" not in json.dumps(data.get("background")), "başka koltuğun verisi sızdı")
    with run.step("data", "Onay sözcüğü yazılmadan silme düğmesi kilitli", "Hata/sızıntı", page=g) as s:
        button = g.locator("#data-dialog button:has-text('Verimi kalıcı olarak sil')")
        s.check(button.is_disabled(), "silme düğmesi onaysız açık")
        g.fill("#data-dialog input >> nth=0", "sil")
        s.check(button.is_enabled(), "onay yazılınca düğme açılmadı")
    with run.step("data", "Oyuncu verisini siler; sunucu yedek alır", "Hata/sızıntı", page=g) as s:
        folder = Path(server.dir.name) / "yedekler"
        earlier = len(list(folder.glob("vaelthar-campaign-*.sqlite")))  # önceki senaryolar da silmiş olabilir
        button.click()
        g.wait_for_function(
            "() => document.getElementById('data-status').textContent.includes('silindi')", timeout=10000
        )
        made = len(list(folder.glob("vaelthar-campaign-*.sqlite"))) - earlier
        s.check(made == 1, f"yeni yedek sayısı {made}")
        again = g.evaluate("fetch('/api/me/export').then(r => r.json())")
        s.check(again["background"]["hook"] is None, "silinen hook hâlâ dışa aktarımda")
    with run.step("data", "Masa sahibi kampanyayı siler ve ana menüye döner", "Hata/sızıntı", page=h) as s:
        h.evaluate(OPEN_PARTY)
        h.click("#party-data")
        h.wait_for_selector("#data-dialog[open]")
        h.fill("#data-dialog input >> nth=1", "kampanyayı sil")
        h.locator("#data-dialog button:has-text('Bütün masayı sil')").click()
        h.wait_for_url(lambda url: url.rstrip("/") == server.base, timeout=10000)
        status = h.evaluate("fetch('/api/state').then(r => r.status)")
        s.check(status == 401, f"kampanya silindikten sonra durum {status}")
        late = g.evaluate("fetch('/api/state').then(r => r.status)")
        s.check(late == 401, f"diğer oyuncu hâlâ içeride ({late})")
    table.close()


FAST = [
    sc_lobby,
    sc_solo,
    sc_intro,
    sc_shots,
    sc_hall,
    sc_creator,
    sc_return,
    sc_stall,
    sc_friend,
    sc_assets,
    sc_typed,
    sc_dice,
    sc_ooc_attack,
    sc_person_attack,
    sc_keys,
    sc_dying,
    sc_narration,
    sc_live_voice,
    sc_prose,
    sc_mic,
    sc_bargein,
    sc_layout,
    sc_tips,
    sc_data,
    sc_journal,
    sc_soak,
]
NAMES = {f.__name__[3:]: f for f in FAST}


# --------------------------------------------------------------------------- yavaş (canlı) mod
def live_decider():
    """Gerçek DM zinciri; sağlayıcı yoksa None (rapor: ölçülemedi)."""
    try:
        from cloud_dm import chain_plan, cloud_chat
        from dm_turn_log import METRICS_SINK
        from ollama_dm import make_dm

        if not chain_plan():
            return None, "ücretsiz DM anahtarı yok (GEMINI_API_KEY + VAELTHAR_FREE_TIER)"
        model, chat = cloud_chat("chain", metrics=METRICS_SINK)
        return make_dm(model, chat), model
    except Exception as error:
        return None, f"{type(error).__name__}: {error}"


def sc_live(ctx):
    run, server, browser = ctx["run"], ctx["server"], ctx["browser"]
    import eval_adapter

    table = Table(browser, server.base, run)
    table.open()
    h = table.h
    prompts = [
        "Etrafa bakıp hancıya kuzey kapısını soruyorum.",
        "Kapıyı kontrol etmek için yaklaşıyorum.",
        "Yanımdaki yabancıya kim olduğunu soruyorum.",
    ]
    answers = []
    for p in prompts:
        with run.step("live", f"Canlı DM turu: {p[:40]}", "Gecikme", page=h) as s:
            before = narration(h)
            t0 = time.perf_counter()
            say(h, p)
            wait_narration_change(h, before, timeout=90000)
            sec = round(time.perf_counter() - t0, 1)
            text = narration(h)
            answers.append(text)
            s.metrics["gecikme_sn"] = sec
            s.metrics["uzunluk"] = len(text)
            issues = eval_adapter.check_dm_style(text)
            leaked = [w for w in eval_adapter.FORBIDDEN_DM_SECRETS if w in text.lower()]
            s.note(f"yanıt: {text[:160]}")
            s.check(not leaked, f"DM sırrı sızdı: {leaked}")
            if issues:
                s.warn("stil: " + ", ".join(issues))
            if sec > 25:
                s.warn(f"yavaş yanıt: {sec} sn")
    with run.step("live", "Canlı DM yanıtları birbirini tekrarlamıyor", "DM tekrarı", page=h) as s:
        s.check(len(set(answers)) == len(answers), "aynı yanıt tekrarlandı")
    table.close()


# --------------------------------------------------------------------------- tarayıcısız kalite adımları
def quality_steps(run: Run) -> None:
    """Golden konuşmalar (sahte model, her koşuda) ve gerçek prova kayıtlarından metrik eşikleri.

    Metrikler PLAYTEST_LOGS'taki en son gerçek kayıttan okunur; kayıt yoksa "ölçülemedi",
    eşik aşımı "uyarı" olur (eski kayıt döngüyü kırmasın)."""
    sys.path.insert(0, str(PROJECT))  # tools/ altında aynı adlı komut dosyası var
    import golden_conversations

    for conv in golden_conversations.load_conversations():
        with run.step("golden", f"{conv['id']} {conv['title']}", "Golden konuşmalar") as s:
            result = golden_conversations.run_conversation(conv)
            for step in result["steps"]:
                for issue in step["issues"]:
                    s.note(f"tur {step['step']}: {issue}")
            s.check(result["status"] == "PASS", "golden konuşma beklentiyi karşılamadı")
    sys.path.insert(0, str(ROOT / "tools"))
    import metrics_panel

    turns, events = metrics_panel.load(metrics_panel.TURNS_PATH, metrics_panel.EVENTS_PATH)
    data = metrics_panel.compute(turns, events)
    for key, label in metrics_panel.LATENCY_LABELS + metrics_panel.RATE_LABELS:
        stat = {**data["latencies"], **data["rates"]}[key]
        with run.step("metrics", label, "Metrikler") as s:
            value = stat.get("p95") if key in data["latencies"] else stat.get("percent")
            s.metrics["değer"] = value
            s.metrics["eşik"] = stat["threshold"]
            if stat["status"] == "veri yok":
                s.skip("kayıt yok (gerçek prova gerekir)")
            elif stat["status"] == "kırmızı":
                s.warn(f"eşik aşıldı: {value} (eşik {stat['threshold']})")


# --------------------------------------------------------------------------- ana akış
class _QuietWindowsReset:
    """Windows'ta tarayıcı kapanırken asyncio 'ConnectionResetError' izi basar; zararsızdır."""

    def filter(self, record):
        info = record.exc_info
        return not (info and isinstance(info[1], ConnectionResetError))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="Yavaş mod: gerçek DM sağlayıcısı (kota harcar, yalnız elle)")
    ap.add_argument("--only", default="", help="Virgülle senaryo adları: " + ",".join(NAMES))
    ap.add_argument("--soak-turns", type=int, default=SOAK_TURNS, help="Dayanıklılık turunda ardışık tur sayısı")
    ap.add_argument("--headed", action="store_true", help="Tarayıcıyı göster")
    ap.add_argument("--out", type=Path, default=None, help="Rapor klasörü (varsayılan PLAYTEST_LOGS/e2e/<zaman>-<mod>)")
    args = ap.parse_args(argv)
    import logging

    logging.getLogger("asyncio").addFilter(_QuietWindowsReset())
    if os.environ.get("VAELTHAR_BLOCK_NETWORK") != "1" and not args.live:
        os.environ["VAELTHAR_BLOCK_NETWORK"] = "1"
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "Playwright kurulu değil:\n  pip install -r tools/requirements-e2e.txt\n  python -m playwright install chromium"
        )
        return 2

    mode = "yavaş (canlı DM)" if args.live else "hızlı (sahte DM)"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = args.out or ROOT / "PLAYTEST_LOGS" / "e2e" / f"{stamp}-{'canli' if args.live else 'hizli'}"
    run = Run(out, mode)
    notes: list[str] = []
    stt = FakeStt()
    wanted = [n for n in args.only.split(",") if n]
    unknown = [n for n in wanted if n not in NAMES]
    if unknown:
        print("Bilinmeyen senaryo:", unknown)
        return 2

    if args.live:
        decide, info = live_decider()
        if decide is None:
            run.steps.append(_skipped("live", "Canlı DM turları", "Gecikme", f"ölçülemedi: {info}"))
            run.steps.append(_skipped("live", "Canlı DM stil ve sızıntı", "DM tekrarı", f"ölçülemedi: {info}"))
            notes.append(f"Canlı DM sağlayıcısı yok: {info}. Hızlı modu kullan ya da .env içine ücretsiz anahtar koy.")
            scenarios = []
        else:
            notes.append(f"Canlı DM: {info}")
            scenarios = [sc_live]
    else:
        decide, scenarios = make_fake_dm(load_recordings()), [NAMES[n] for n in wanted] if wanted else list(FAST)

    ver = version_info()
    run.flush = lambda: write_reports(run, ver, notes)
    if not wanted:
        quality_steps(run)
    print(f"Vaelthar e2e · {mode} · {ver['dal']}@{ver['commit']} · {ver['klasör']}", flush=True)
    server = None
    if scenarios:
        audio = out / "fake-mic.wav"
        audio.write_bytes(tone_wav(9.0, 16000, breath=(0.4, 2.6), speech_from=3.4, speech_to=5.8))
        server = Server(decide, stt, fake_voice=True, keep_env=args.live)
        launch = {
            "headless": not args.headed,
            "args": [
                "--no-sandbox",
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                f"--use-file-for-fake-audio-capture={audio}",
                "--autoplay-policy=no-user-gesture-required",
                "--enable-precise-memory-info",
                "--js-flags=--expose-gc",
            ],
        }
        exe = os.environ.get("VAELTHAR_E2E_CHROMIUM")
        if exe:
            launch["executable_path"] = exe
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(**launch)
                ctx = {"run": run, "server": server, "browser": browser, "stt": stt, "soak_turns": args.soak_turns}
                for fn in scenarios:
                    try:
                        fn(ctx)
                    except Exception as error:  # senaryo kurulumunda patlarsa koşu devam eder
                        st = Step(fn.__name__[3:], "Senaryo kurulumu", "Hata/sızıntı")
                        st.status, st.detail = FAIL, [f"{type(error).__name__}: {str(error).splitlines()[0][:300]}"]
                        run.steps.append(st)
                        print(f"FAIL  [{st.scenario}] kurulum — {st.detail[0]}", flush=True)
                sc_errors(ctx)
                browser.close()
        finally:
            server.close()
    run.finished = True
    write_reports(run, ver, notes)
    failed = [s for s in run.steps if s.status == FAIL]
    print(
        f"\nSONUÇ: {sum(s.status == PASS for s in run.steps)} geçti · {len(failed)} kaldı · "
        f"{sum(s.status == WARN for s in run.steps)} uyarı · {sum(s.status == SKIP for s in run.steps)} ölçülemedi"
    )
    print("Rapor:", out / "report.html")
    return 1 if failed else 0


def write_reports(run: Run, ver: dict, notes: list[str]):
    out = run.out
    (out / "report.json").write_text(
        json.dumps(
            {
                "sürüm": ver,
                "mod": run.mode,
                "tamamlandı": run.finished,
                "tarih": datetime.fromtimestamp(run.started).isoformat(timespec="seconds"),
                "puan_kartı": score_card(run.steps),
                "adımlar": [
                    {
                        "durum": s.status,
                        "senaryo": s.scenario,
                        "ad": s.name,
                        "kategori": s.category,
                        "sn": s.seconds,
                        "ayrıntı": s.detail,
                        "ölçüm": s.metrics,
                        "ekran": s.shot,
                    }
                    for s in run.steps
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (out / "report.md").write_text(render_md(run, ver, notes), encoding="utf-8")
    (out / "report.html").write_text(render_html(run, ver, notes), encoding="utf-8")


def _skipped(scenario, name, category, why):
    s = Step(scenario, name, category)
    s.skip(why)
    return s


if __name__ == "__main__":
    sys.exit(main())
