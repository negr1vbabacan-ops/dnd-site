"""One-click LAN HTTPS physical playtest launcher with lightweight voice diagnostics."""

import contextlib
import json
import math
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "PROJECT"
PRIVATE_ENV = (
    Path.home()
    / "Documents"
    / "Codex"
    / "2026-12-08"
    / "referenced-chatgpt-conversation-this-is-an"
    / "work"
    / "private"
    / ".env"
)
TLS_DIR = Path(tempfile.gettempdir()) / "vaelthar-playtest-tls"
PUBLIC_CA = TLS_DIR.parent / "Vaelthar-Playtest-CA.cer"
#: Olcum kaydi proje altinda kalir; her acilis ayni dosyaya oturum ayiraciyla eklenir.
LOG_DIR = ROOT / "PLAYTEST_LOGS"
LOG_NAME = "events.jsonl"
#: Oyun kaydi kalicidir: sunucu kapanip acilinca odalar ve kampanya kaldigi yerden surer.
#: Klasor git disidir; her acilista once dogrulanmis bir yedek alinir.
SAVE_DB = ROOT / "KAYITLAR" / "oyun.sqlite"
SAVE_BACKUPS = "yedekler"
PORT = 8765
CA_DAYS = 90
SERVER_DAYS = 30
CA_REUSE_DAYS = 45

PROBE = r"""(() => {
  const endpoint = '/__voice_probe';
  const clock = () => performance.timeOrigin + performance.now();
  let calibration;
  async function calibrate() {
    let best;
    for (let i = 0; i < 3; i++) {
      try {
        const start = clock();
        const response = await fetch(endpoint, {cache: 'no-store'});
        const received = clock();
        const server = Number(await response.text());
        if (!response.ok || !server) continue;
        const rtt = received - start;
        if (!best || rtt < best.rtt) best = {rtt, shift: server - (start + received) / 2};
      } catch {}
    }
    return best;
  }
  function event(name, id = null) {
    const at = clock();
    calibration.then(result => fetch(endpoint, {method: 'POST', keepalive: true,
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name, id, at, ...result})})).catch(() => {});
  }
  calibration = calibrate();
  const audio = document.getElementById('narration-player');
  let playingId;
  let mode = 'auto';
  document.addEventListener('click', e => {
    if (e.target.closest('#mic-start') && document.getElementById('mic-mode').value === 'live') event('mic-click');
    if (e.target.closest('#narration-replay')) mode = 'replay';
    if (e.target.closest('#narration-enabled')) mode = 'toggle';
    if (mode !== 'auto') setTimeout(() => { mode = 'auto'; }, 0);
  }, true);
  const play = audio.play;
  audio.play = function () {
    const id = Number(this.src.match(/\/narration\/(\d+)\.wav/)?.[1]);
    if (id) event('play-' + mode, id);
    // Subsequent prefetched parts use blob URLs belonging to the same narration.
    if (!this.src.startsWith('blob:')) playingId = id || null;
    const result = play.call(this);
    result?.catch(error => event(error.name === 'NotAllowedError' ? 'play-blocked' : 'play-rejected', id || null));
    return result;
  };
  audio.addEventListener('playing', () => { if (playingId) event('playing', playingId); });
  const pause = audio.pause;
  audio.pause = function () {
    if (!this.paused && playingId) event('pause-call', playingId);
    return pause.call(this);
  };
  audio.addEventListener('pause', () => {
    const remote = document.getElementById('narration-status').textContent === 'Oyuncu sözü aldı.';
    event(remote ? 'floor-pause' : 'paused', playingId);
  });
  audio.addEventListener('ended', () => event('ended', playingId));
  window.addEventListener('room-mic-final', () => event('mic-final'), true);
  const speech = (window.SpeechRecognition || window.webkitSpeechRecognition)?.prototype;
  const start = speech?.start;
  if (start) speech.start = function (...args) {
    this.addEventListener('start', () => event('listening'));
    this.addEventListener('speechstart', () => event('speech-start'));
    this.addEventListener('result', e => {
      if (e.results[e.results.length - 1]?.isFinal) event('stt-final');
    });
    this.addEventListener('speechend', () => event('speech-end'));
    return start.apply(this, args);
  };
  window.addEventListener('online', () => { calibration = calibrate(); event('online'); });
  const OrigWS = window.WebSocket;
  if (OrigWS) {
    let wsSeen = false;
    window.WebSocket = function (...args) {
      const sock = new OrigWS(...args);
      sock.addEventListener('open', () => { event(wsSeen ? 'ws-reconnect' : 'ws-open'); wsSeen = true; });
      sock.addEventListener('close', () => event('ws-close'));
      return sock;
    };
    window.WebSocket.prototype = OrigWS.prototype;
  }
  event('ready');
})();"""

EVENTS = set(
    "ready mic-click mic-final listening speech-start speech-end stt-final pause-call play-auto play-replay play-toggle "
    "online playing floor-pause paused ended play-blocked play-rejected ws-open ws-close ws-reconnect".split()
)
#: Sunucu katmani olcumu her sahne icin calisir; sahne kimligi kayda ayri alan olarak yazilir.
WATCHED = re.compile(r"^/api/scenes/(?P<scene>[A-Za-z0-9_-]+)/(?:table|voice-floor|narration/[0-9]+\.wav)$")


def watched_scene(path: str):
    """Olculen bir oda yoluysa sahne kimligini, degilse ``None`` dondurur."""
    match = WATCHED.fullmatch(path)
    return match["scene"] if match else None


@contextlib.contextmanager
def session_log(directory, **meta):
    """Kalici olay kaydini append modunda acar; oturumu baslangic/bitis satirlariyla ayirir.

    Her kayda ``session`` alani eklenir, boylece ayni dosyada birden cok acilis karismaz.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / LOG_NAME
    session = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + f"-{os.getpid()}-{uuid4().hex}"
    with path.open("a", encoding="utf-8", buffering=1) as log:
        lock = threading.Lock()

        def record(**data):
            line = json.dumps({"session": session, **data}, allow_nan=False)
            with lock:
                print(line, file=log, flush=True)

        record(layer="session", name="session-start", wall_ms=time.time() * 1000, **meta)
        try:
            yield path, session, record
        finally:
            record(layer="session", name="session-end", wall_ms=time.time() * 1000)


def read_session(path, session):
    """Kalici kayittan yalniz verilen oturumun satirlarini okur."""
    rows = []
    for line in Path(path).read_text("utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("session") == session:
            rows.append(row)
    return rows


def detect_lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.168.1.1", 80))
            return sock.getsockname()[0]
        except OSError:
            return socket.gethostbyname(socket.gethostname())


def detect_remote_ip() -> str | None:
    """Bu bilgisayarin Tailscale adresi; Tailscale kapaliysa None. Ag istegi gondermez, yalniz yonlendirmeye bakar."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("100.100.100.100", 80))
            found = sock.getsockname()[0]
        except OSError:
            return None
    return found if ip_address(found) in ip_network("100.64.0.0/10") else None


def open_save(path=None) -> Path:
    """Kalici oyun kaydinin yolu; kayit varsa once yedegi alinir. Bozuk kayitla oyun acilmaz."""
    path = Path(path or SAVE_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        from db_backup import BackupError, yedek_al

        try:
            yedek_al(path, path.parent / SAVE_BACKUPS)
        except BackupError as error:
            raise SystemExit(
                f"Oyun kaydi acilamadi, dosyaya dokunulmadi: {error}\nYedekler: {path.parent / SAVE_BACKUPS}"
            ) from error
    return path


def ensure_tls(host: str, directory=TLS_DIR, public_ca=PUBLIC_CA, remote: str | None = None) -> None:
    """Reuse the playtest CA and server certificate; regenerate only what expired or no longer matches ``host``."""
    from cryptography import x509
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    addresses = [x509.IPAddress(ip_address(item)) for item in (host, remote) if item]
    directory.mkdir(parents=True, exist_ok=True)
    ca_path = directory / "ca.pem"
    ca_key_path = directory / "ca-key.pem"
    server_path = directory / "server.pem"
    server_key_path = directory / "server-key.pem"
    root_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Vaelthar Playtest CA")])
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.now(UTC)

    def expires_at(cert):
        return getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after.replace(tzinfo=UTC)

    def load_cert(path, min_days):
        try:
            cert = x509.load_pem_x509_certificate(path.read_bytes())
        except (OSError, ValueError):
            return None
        return cert if expires_at(cert) >= now + timedelta(days=min_days) else None

    def load_key(path):
        try:
            return serialization.load_pem_private_key(path.read_bytes(), password=None)
        except (OSError, ValueError, TypeError):
            return None

    def cert(subject, public_key, days):
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(root_name)
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=days))
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), False)
        )

    root_key = load_key(ca_key_path)
    root = load_cert(ca_path, CA_REUSE_DAYS)
    try:
        root_is_ca = root is not None and root.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    except x509.ExtensionNotFound:
        root_is_ca = False
    if not (
        root_is_ca
        and root_key is not None
        and root.public_key().public_numbers() == root_key.public_key().public_numbers()
    ):
        root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        root = (
            cert(root_name, root_key.public_key(), CA_DAYS)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
            .sign(root_key, hashes.SHA256())
        )
        ca_path.write_bytes(root.public_bytes(serialization.Encoding.PEM))
        ca_key_path.write_bytes(
            root_key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
    public_ca.write_bytes(root.public_bytes(serialization.Encoding.DER))

    server_key = load_key(server_key_path)
    server = load_cert(server_path, 1)
    if server is not None and server_key is not None:
        try:
            names = server.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            same_host = all(address in names for address in addresses)
        except x509.ExtensionNotFound:
            same_host = False
        same_key = server.public_key().public_numbers() == server_key.public_key().public_numbers()
        if same_host and same_key:
            try:
                server.verify_directly_issued_by(root)
            except (ValueError, InvalidSignature):
                pass
            else:
                return

    server_key = server_key or rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server = (
        cert(server_name, server_key.public_key(), SERVER_DAYS)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(x509.KeyUsage(True, False, True, False, False, False, False, False, False), True)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(root.public_key()), False)
        .add_extension(x509.SubjectAlternativeName(addresses), False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(root_key, hashes.SHA256())
    )
    server_path.write_bytes(server.public_bytes(serialization.Encoding.PEM))
    server_key_path.write_bytes(
        server_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )


KEY_NAMES = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


def env_files() -> list[Path]:
    """Anahtar/onay dosyalari, oncelik sirasiyla. Ilk bulunan deger kazanir; ortam degiskeni hepsinden once gelir.

    PROJECT/.env (room_app.py'nin de okudugu yerel dosya) once gelir: kullanicinin elle ekledigi
    satir burada olur. Eski ozel dosya (PRIVATE_ENV) son yedek olarak kalir."""
    return [PROJECT / ".env", ROOT / ".env", PRIVATE_ENV]


def parse_env_line(line: str):
    """``KEY=value`` satiri -> (ad, deger) ya da None. ``export`` oneki, bosluk, tirnak ve ``# not`` desteklenir."""
    text = line.strip().lstrip("\ufeff")
    if not text or text.startswith("#") or "=" not in text:
        return None
    if text.lower().startswith("export "):
        text = text[7:].lstrip()
    key, _, value = text.partition("=")
    key, value = key.strip(), value.strip()
    if value[:1] and value[:1] in "\"'" and value.count(value[0]) >= 2:
        value = value[1 : value.index(value[0], 1)]
    else:
        value = re.split(r"\s+#", value, maxsplit=1)[0].strip().strip("\"'")
    return (key, value) if key else None


def _load_key(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name].strip()
    for path in env_files():
        try:
            if not path.is_file():
                continue
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError):
            continue
        for line in lines:
            parsed = parse_env_line(line)
            if parsed and parsed[0] == name and parsed[1]:
                return parsed[1]
    return ""


def load_gemini_key() -> str:
    return _load_key("GEMINI_API_KEY")


#: Non-secret chain settings that may also live in the private .env file.
CHAIN_SETTINGS = (
    "VAELTHAR_FREE_TIER",
    "VAELTHAR_DM_CHAIN",
    "VAELTHAR_GEMINI_MODELS",
    "VAELTHAR_GROQ_MODELS",
    "VAELTHAR_OPENROUTER_MODELS",
)


def load_provider_keys() -> dict:
    """Keys of the free DM chain found in the environment or the private .env."""
    for name in CHAIN_SETTINGS:
        if not os.environ.get(name):
            try:
                value = _load_key(name)
            except PermissionError:
                value = ""
            if value:
                os.environ[name] = value
    keys = {"gemini": load_gemini_key()}
    for provider in ("groq", "openrouter"):
        try:
            keys[provider] = _load_key(KEY_NAMES[provider])
        except PermissionError:
            keys[provider] = ""
    return {provider: value for provider, value in keys.items() if value}


def provider_status(present) -> str:
    """One line per launch: names and states only, never a key value."""
    sys.path.insert(0, str(PROJECT))
    from free_tier import confirmed

    parts = []
    for provider, name in KEY_NAMES.items():
        if provider not in present:
            state = "tanimsiz"
        elif confirmed(provider):
            state = "tanimli + ucretsiz onayli"
        else:
            state = "tanimli, VAELTHAR_FREE_TIER onayi yok (kullanilmaz)"
        parts.append(f"{name}: {state}")
    return "DM anahtarlari | " + " | ".join(parts)


def check_voice_transport(origin, trust):
    """Use two independent room cookies, exercising Uvicorn, TLS and room dispatch."""
    import httpx
    from websockets.sync.client import connect

    def client():
        return httpx.Client(base_url=origin, verify=trust, trust_env=False, timeout=5, headers={"Origin": origin})

    with client() as host, client() as guest:
        bad = {"name": "ready", "at": time.time() * 1000, "id": None, "shift": "bad", "rtt": 2}
        assert host.post("/__voice_probe", json=bad).status_code == 400
        assert host.post("/?menu=start").status_code == 303
        room = host.get("/api/state").raise_for_status().json()["local_room"]
        assert guest.post("/?menu=join", data={"code": room["guest_code"]}).status_code == 303
        other = guest.get("/api/state").raise_for_status().json()["local_room"]
        assert other["seat"] == "guest" and other["id"] == room["id"]
        cookie = guest.build_request("GET", "/api/ws").headers["cookie"]
        previous = None
        for _ in range(2):
            with connect(
                origin.replace("https:", "wss:") + "/api/ws",
                origin=origin,
                ssl=trust,
                proxy=None,
                additional_headers={"Cookie": cookie},
                open_timeout=4,
                close_timeout=2,
            ) as ws:
                ws.send(json.dumps({"type": "narration", "enabled": True}))
                host.post("/api/scenes/alley/voice-floor", json={}).raise_for_status()
                message = json.loads(ws.recv(timeout=4))
                assert message["type"] == "voice_floor" and message["scene_id"] == "alley"
                floor = message["floor"]
                assert floor["token"] and floor["token"] != previous
                previous = floor["token"]
                assert guest.get("/api/state").raise_for_status().json()["scenes"][0]["voice_floor"] == floor


def open_when_ready(server, address: str) -> None:
    """Sunucu dinlemeye baslayinca oyunu varsayilan tarayicida acar: LAN adresi gunden gune degisebilir."""
    while not server.started:
        if server.should_exit:
            return
        time.sleep(0.1)
    with contextlib.suppress(webbrowser.Error, OSError):
        webbrowser.open(address)


def configure_fish() -> None:
    """Yalnız açık ücretsiz onayıyla çalıştır. Model ve tarih sınırını FishVoice denetler."""
    confirmed = _load_key("FISH_AUDIO_FREE_CONFIRMED")
    if confirmed.lower() != "yes":
        # room_app yerel ayarları sonradan yüklerken anahtarı yeniden etkinleştirmesin.
        os.environ["FISH_AUDIO_API_KEY"] = ""
        return
    os.environ["FISH_AUDIO_FREE_CONFIRMED"] = confirmed
    for name in ("FISH_AUDIO_API_KEY", "FISH_AUDIO_VOICE_IDS", "FISH_AUDIO_ORIGINALS"):
        value = _load_key(name)
        if value:
            os.environ[name] = value


def serve(check: bool = False, browse: bool = False) -> None:
    if not check:
        return _serve(check, browse)
    # Kontrol, kabuktan miras kalan anahtarlarla bile dış sağlayıcılara erişemez.
    hidden = {name: os.environ.pop(name) for name in (*KEY_NAMES.values(), "FISH_AUDIO_API_KEY") if name in os.environ}
    try:
        _serve(check, browse)
    finally:
        os.environ.update(hidden)


def _serve(check: bool, browse: bool) -> None:
    import uvicorn
    from fastapi import Request
    from starlette.responses import PlainTextResponse, Response
    from uvicorn.protocols.websockets.auto import AutoWebSocketsProtocol

    if AutoWebSocketsProtocol is None:
        raise SystemExit("WebSocket eksik. .venv icinde PROJECT/requirements.txt bagimliliklarini kurun.")
    host = detect_lan_ip()
    remote = detect_remote_ip()
    origin = f"https://{host}:{PORT}"
    console = sys.stdout
    try:
        keys = {} if check else load_provider_keys()
    except PermissionError:
        keys = {}
    print(provider_status(keys), file=console, flush=True)
    if not check and not keys:
        raise SystemExit("Ucretsiz DM anahtari bulunamadi (GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY).")
    if not check:
        from free_tier import confirmed

        usable = {provider: value for provider, value in keys.items() if confirmed(provider)}
        if not usable:
            found = [str(path) for path in env_files() if path.is_file()]
            raise SystemExit(
                "BLOCKED: VAELTHAR_FREE_TIER onayi yok (or. gemini,groq,openrouter). "
                "Ucretli hesap kullanmayin.\n"
                f"Cozum: {PROJECT / '.env'} dosyasina su satiri ekle ve kaydet:\n"
                "VAELTHAR_FREE_TIER=gemini\n"
                "Okunan dosyalar: " + (", ".join(found) or "hicbiri (dosya yok)")
            )
        for provider, value in usable.items():
            os.environ[KEY_NAMES[provider]] = value
        if "gemini" in usable:
            os.environ["VAELTHAR_CHARON"] = "yes"
        keys = usable
        configure_fish()
    os.chdir(PROJECT)
    sys.path.insert(0, str(PROJECT))
    import room_app

    page = room_app.room_page

    def rehearsal_page():
        return re.sub(
            r'(<script defer src="/room-mic\.js)',
            r'<script defer src="/__voice_probe.js"></script>\n  \1',
            page(),
            count=1,
        )

    room_app.room_page = rehearsal_page
    peers = {}

    def seat(request):
        return peers.setdefault(request.client.host, len(peers) + 1)

    with tempfile.TemporaryDirectory(prefix="vaelthar-playtest-db-") as work:
        tls = Path(work) if check else TLS_DIR
        ensure_tls(host, tls, tls / "check.cer" if check else PUBLIC_CA, remote=remote)
        # --check yalitilmis kalir: kalici kayda deneme satiri yazmaz.
        log_dir = Path(work) if check else LOG_DIR
        save = Path(work) / "rehearsal.sqlite" if check else open_save()
        from cloud_dm import chain_plan

        plan = [f"{provider}:{model}" for provider, model in chain_plan()] if keys else []
        if plan:
            print("DM zinciri: " + " -> ".join(plan), file=console, flush=True)
        with session_log(log_dir, mode="check" if check else "playtest", origin=origin, dm_chain=plan) as (
            log_path,
            session,
            record,
        ):

            def run(app, **kwargs):
                @app.get("/__voice_probe.js")
                async def probe_script():
                    return Response(PROBE, media_type="text/javascript", headers={"Cache-Control": "no-store"})

                @app.get("/__voice_probe")
                async def probe_clock():
                    return PlainTextResponse(str(time.time() * 1000), headers={"Cache-Control": "no-store"})

                @app.post("/__voice_probe")
                async def probe_event(request: Request):
                    if request.headers.get("origin") not in (origin, f"https://{remote}:{PORT}"):
                        return Response(status_code=403)
                    body = await request.body()
                    if len(body) > 512:
                        return Response(status_code=413)
                    try:
                        data = json.loads(body)
                        name, at, ident = data["name"], data["at"], data["id"]
                        shift, rtt = data.get("shift"), data.get("rtt")
                        if name not in EVENTS or (ident is not None and (type(ident) is not int or ident <= 0)):
                            raise ValueError
                        if shift is not None and (
                            not math.isfinite(shift)
                            or not math.isfinite(rtt)
                            or rtt < 0
                            or not 1e12 < at + shift < 3e12
                        ):
                            raise ValueError
                        if not 1e12 < at < 3e12 or ((shift is None) != (rtt is None)):
                            raise ValueError
                    except (ValueError, KeyError, TypeError, UnicodeError, OverflowError):
                        return Response(status_code=400)
                    record(
                        layer="browser",
                        seat=seat(request),
                        name=name,
                        id=ident,
                        client_ms=at,
                        aligned_ms=at + shift if shift is not None else None,
                        calibration_rtt_ms=rtt,
                    )
                    return Response(status_code=204)

                @app.middleware("http")
                async def timing(request, call_next):
                    scene = watched_scene(request.url.path)
                    if scene is None:
                        return await call_next(request)
                    started = time.time() * 1000
                    elapsed = time.perf_counter()
                    details = request.state.playtest = {}
                    response = await call_next(request)
                    record(
                        layer="server",
                        seat=seat(request),
                        scene=scene,
                        path=request.url.path,
                        method=request.method,
                        status=response.status_code,
                        **details,
                        start_ms=started,
                        elapsed_ms=(time.perf_counter() - elapsed) * 1000,
                    )
                    return response

                server = uvicorn.Server(uvicorn.Config(app, **kwargs, access_log=False, timeout_graceful_shutdown=8))
                if check:
                    from ssl import create_default_context
                    from subprocess import run as subprocess_run
                    from urllib.request import Request as HTTPSRequest
                    from urllib.request import urlopen

                    worker = threading.Thread(target=server.run, daemon=True)
                    worker.start()
                    try:
                        for _ in range(40):
                            if server.started or not worker.is_alive():
                                break
                            time.sleep(0.1)
                        if not server.started:
                            raise RuntimeError("Local HTTPS did not start")
                        trust = create_default_context(cafile=str(tls / "ca.pem"))

                        def req(path, data=None):
                            r = HTTPSRequest(origin + path, data=data, headers={"Origin": origin})
                            with urlopen(r, context=trust, timeout=4) as resp:
                                return resp.status, resp.read()

                        st, page = req("/")
                        assert st == 200 and b"/__voice_probe.js" in page
                        st, js = req("/__voice_probe.js")
                        assert st == 200
                        subprocess_run(["node", "--check"], input=js, check=True)
                        st, now = req("/__voice_probe")
                        assert st == 200 and float(now) > 1e12
                        assert (
                            req("/__voice_probe", json.dumps({"name": "ready", "at": float(now), "id": None}).encode())[
                                0
                            ]
                            == 204
                        )
                        check_voice_transport(origin, trust)
                        rows = read_session(log_path, session)
                        assert any(row.get("name") == "ready" for row in rows)
                        assert (
                            sum(
                                row.get("method") == "POST"
                                and row.get("status") == 200
                                and row["path"].endswith("/voice-floor")
                                for row in rows
                            )
                            == 2
                        )
                        print(
                            f"CHECK OK: {origin} | isolated HTTPS + probe | WSS floor 2/2 + reconnect + log",
                            file=console,
                        )
                    finally:
                        server.should_exit = True
                        worker.join(10)
                    return

                print(
                    f"PC ve 2. cihaz: {origin}/\n"
                    "(Bu adres gunden gune degisebilir; eski sekme ya da yer imi calismayabilir.)\n"
                    + (f"Uzaktaki arkadas (Tailscale): https://{remote}:{PORT}/\n" if remote else "")
                    + f"CA: {PUBLIC_CA}\nOyun kaydi: {save}\nLog: {log_path}\nDurdurmak icin Ctrl+C basin.",
                    file=console,
                    flush=True,
                )
                if browse:
                    threading.Thread(target=open_when_ready, args=(server, origin + "/"), daemon=True).start()
                # Surec bir anda olurse session-end yazilamaz; son satir oyunun ne zaman durdugunu dakikasina gosterir.
                stopped = threading.Event()

                def pulse():
                    while not stopped.wait(60):
                        record(layer="session", name="session-alive", wall_ms=time.time() * 1000)

                threading.Thread(target=pulse, daemon=True).start()
                try:
                    server.run()
                finally:
                    stopped.set()
                    print(
                        f"Gecikme raporu: python -B tools\\voice_latency_report.py --session {session}",
                        file=console,
                        flush=True,
                    )

            uvicorn.run = run
            sys.argv = [
                "room_app.py",
                "--db",
                str(save),
                *(["--cloud-dm", "chain"] if plan else []),
                *(["--no-transcript"] if check else []),
                "--lan-ip",
                host,
                *(["--remote-ip", remote] if remote else []),
                "--port",
                str(PORT),
                "--tls-cert",
                str(tls / "server.pem"),
                "--tls-key",
                str(tls / "server-key.pem"),
            ]
            with open(os.devnull, "w") as quiet, contextlib.redirect_stdout(quiet):
                room_app.main(load_env=not check)


def start_voice_install() -> subprocess.Popen:
    """Yedek ses modelini oyun acikken arkada kurar; kuruluysa hemen biter, kurulamazsa oyun etkilenmez.

    Baslaticida degil burada durur: baslatici kodu gunceller ama kendisi bellekteki eski haliyle surer,
    bu dosya ise her acilista diskteki yeni haliyle calisir."""
    return subprocess.Popen([sys.executable, "-B", str(ROOT / "tools" / "ses_modeli_kur.py")])


if __name__ == "__main__":
    only_check = sys.argv[1:] == ["--check"]
    if not only_check:
        start_voice_install()
    serve(check=only_check, browse=not only_check and not os.environ.get("VAELTHAR_NO_BROWSER"))
