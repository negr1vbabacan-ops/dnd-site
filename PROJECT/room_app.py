"""Launch a private Vaelthar table on the loopback interface."""

import argparse
import json
import logging
import os
import re
import secrets
import sqlite3
import subprocess
import wave
from asyncio import CancelledError, Task, create_task, gather, get_running_loop, shield, wait_for
from asyncio import Event as AsyncEvent
from asyncio import Lock as AsyncLock
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
from math import ceil
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Annotated, Literal, NamedTuple
from urllib.parse import parse_qs, unquote, urlencode, urlparse

import addressing
import class_powers
import combat_prose
import downtime as downtime_rules
import elsewhere
import gathering
import interludes
import intro
import joint_turn
import journey_map
import meeting
import moves
import own_past
import player_data
import plot
import recap
import scene_shots
import selves
import speaking_faces
import srd_reference
import story_ideas
import web_assets
import whispers
import worlds
from bargain import true_prices
from chapter_book import all_books
from chapters import ABSENT
from character_memory import INTRODUCTION_LIMIT
from combat_intent import (
    ROLLS,
    STRIKING,
    attack_kind,
    busy_move,
    combat_order,
    fight_target,
    healed,
    heard_once,
    hits_and_leaves,
    offers_mercy,
    power_said,
    status_asked,
    strikes_a_pose,
    wants_blood,
)
from dm_nods import NODS, DmNods
from dm_queue import DMQueue, Line
from dm_turn import (
    Decision,
    build_turn,
    fight_opening,
    local_adventure_dm,
    local_dm,
    local_moves,
    public_outcome,
    validate_turn,
)
from dm_turn_log import DEFAULT_PATH as DM_TURN_LOG_PATH
from dm_turn_log import METRICS_SINK, TurnLog, record_turns
from eval_adapter import check_player_text
from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fish_voice import FishVoice, load_fish_env
from gemini_voice import GeminiVoice
from lobby import Lobby
from local_fallback import fallback_decision, gives_up
from local_rooms import ROOM_COOKIE, LocalRooms, RoomDispatch, TableFull
from memory_store import REFERENCE, EntityRef
from npc_profiles import OPEN_MOODS, allowed_shift, can_shift
from ollama_dm import (
    INJECTION_HINT,
    PROVIDER_RETRY_LISTENER,
    PROVIDER_USED_LISTENER,
    InvalidDMResponse,
    ModelUnavailable,
    make_dm,
)
from openings import (
    DEFAULT_OPENING,
    PREVIEW,
    load_openings,
    opening_for,
    opening_id,
    public_opening,
)
from player_intent import (
    DEFAULT_TARGET,
    OOC,
    VISITORS,
    Entity,
    combat_targets,
    entity_mentions,
    possible_guests,
    recent_target,
    resolve,
    scene_entities,
)
from portraits import PORTRAITS, art_file
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from reflex import CANCEL, QUIET, SHORT_ANSWERS, classify, is_hallucination, words
from roll_intent import DIFFICULTY, PLAYER_DC, bare_skill, only_roll
from roll_intent import detect as detect_roll
from roll_intent import searches as searches_hidden
from room_models import (
    AdventureCheck,
    Attack,
    CheckOffer,
    CombatInput,
    Confirmation,
    DmClock,
    Downtime,
    EncounterStart,
    Join,
    JournalCommand,
    LobbyBond,
    LobbyCharacter,
    LobbyIdeas,
    LobbyPrivate,
    LobbyReady,
    MemoryInput,
    SavedWorld,
    SavedWorlds,
    SurveyAnswer,
    TableMessage,
    TurnSkip,
    Utterance,
    WorldAdvance,
)
from rules_room import CANTRIPS, CASTS, DECLARED, foe_stats
from server_stt import LANES as STT_LANES
from server_stt import LANGUAGE as STT_LANGUAGE
from server_stt import MAX_AUDIO_BYTES as STT_MAX_AUDIO_BYTES
from server_stt import MODEL as STT_MODEL
from server_stt import STTNoSpeech, STTQuota, STTUnavailable
from server_stt import available as stt_available
from server_stt import base_type as stt_base_type
from server_stt import hear as hear_clip
from session_survey import DEFAULT_PATH as SURVEY_LOG_PATH
from session_survey import RETURN_CHOICES as SURVEY_RETURN_CHOICES
from session_survey import SurveyLog
from session_survey import public_questions as survey_questions
from session_survey import summarize as summarize_survey
from session_transcript import DEFAULT_PATH as TRANSCRIPT_PATH
from session_transcript import Recorder, TranscriptLog
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection
from supertonic_voice import SupertonicVoice
from turkish_speech import MINE
from turn_notes import BODY, stranded_for
from v4_campaign import Campaign
from v4_campaign import public_context as v4_public_context
from v4_turn import mentions
from vision import load_visions, vision_of
from voice_output import (
    gemini_voice_name,
    join_wavs,
    npc_voice,
    playable_wav,
    speak_turkish,
    split_voice_chunks,
    trim_silence,
    voice_runs,
    voice_segments,
)
from voice_stream import LiveClip
from whispers import heard_by

import seats as seat_model
from game_store import ApprovalRequired, GameStore, Scene

ROOT = Path(__file__).resolve().parent
#: Elle artırılan işaret: sunucu hangi kodla çalışıyor, ekrandan ve başlangıç satırından okunur.
#: Git yoksa (zip kopyası) bile eski/yeni klasör ayırt edilir.
BUILD_MARK = "masa-v3-2026-12-21"


def build_info() -> dict:
    """Çalışan kodun kimliği: klasör adı, dal, commit. Eski bir klasörden açılma kazasını görünür kılar."""

    def git(*args):
        try:
            done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=3)
            return done.stdout.strip() if done.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    return {
        "mark": BUILD_MARK,
        "folder": ROOT.parent.name,
        "branch": git("rev-parse", "--abbrev-ref", "HEAD") or "?",
        "commit": git("rev-parse", "--short", "HEAD") or "?",
    }


def room_page() -> str:
    """Oyun sayfası; prova başlatıcısı buraya kendi ölçüm betiğini ekler."""
    return web_assets.versioned((ROOT / "room.html").read_text(encoding="utf-8-sig"))


#: Oyuncuya açık vitrin: statik site + wiki (yalnız `gorunurluk: player` sayfaların üretilmiş HTML'i).
SITE_DIR = ROOT / "site"
#: 3B dünya haritası (betikli olduğu için /dunya vitrininden ayrı; verisi tools/build_world_map.py çıktısı).
MAP_DIR = ROOT / "harita"
# Stitch V7+ artwork for the V9 main screen: the tavern backdrop first, then the
# party portraits, then the DM medallion. The first two also back the legacy
# /karanlik-gecit.png and /oyuncu-portreleri.png aliases.
ART_FILES = ("img-13.jpg", "img-11.jpg", "img-06.jpg", "img-04.jpg", "img-09.jpg", "img-16.jpg")
#: Per-scene art (GD15). Optional: until a file exists the stylesheet falls back to the tavern.
SCENE_ART_FILES = (
    "world-map.jpg",
    "ink-map.jpg",
    *(
        f"{chart}-map-{land}.jpg"
        for chart in ("world", "ink")
        for land in ("veradan", "skarvheim", "caerwen", "asterion", "mirzahar", "drael")
    ),
    "scene-alley.jpg",
    "scene-giris.jpg",
    "scene-secret.jpg",
    "scene-korvath.jpg",
    "scene-saltholm.jpg",
    "scene-hallwyn.jpg",
    "scene-kirilma.jpg",
    *(
        f"scene-{item['art']}.jpg"
        for book in load_visions().values()
        for item in (*book["places"].values(), *book["meet"])
    ),
    *(f"scene-{book['scene']['art']}.jpg" for book in all_books().values() if "scene" in book),
    *(f"scene-{art}.jpg" for art in elsewhere.ARTS),
    *gathering.art_files(),
    *(
        f"scene-{opening['art']}.jpg"
        for key, opening in load_openings().items()
        if opening["art"] != "alley" and key not in load_visions()
    ),
)
#: Konuşma sütununda repliğin yanında duran NPC yüzleri; dosyası olmayan kişi yalnız adıyla görünür.
NPC_ART_FILES = tuple(sorted(path.name for path in (ROOT / "art").glob("npc-*.jpg")))
PORTRAIT_FILES = tuple(name for name in map(art_file, PORTRAITS) if name not in ART_FILES)
#: Envanter resimleri (tools/render_item_art.py) ve savaşta sahnenin yerini alan rakip sahneleri.
ITEM_ART_FILES = tuple(sorted(path.name for path in (ROOT / "art").glob("item-*.jpg")))
FOE_ART_FILES = tuple(sorted(path.name for path in (ROOT / "art").glob("foe-*.jpg")))

#: Saydam zeminli olduğu için yalnız WebP (tools/render_candelabrum.py).
LOBBY_ART_FILES = ("candelabrum.webp",)  # giriş ekranının odası SCENE_ART_FILES içinde


def foe_art(scene, foe) -> dict | None:
    """Rakibin sahnesi ve yüzü; resmi olmayan rakip yalnız adıyla görünür."""
    if not foe:
        return None
    face = f"npc-{foe}.jpg"
    if foe != DEFAULT_TARGET:
        return {"scene": None, "face": face if face in NPC_ART_FILES else None}
    names = {"scene": f"foe-{opening_id(scene)}.jpg", "face": f"foe-{opening_id(scene)}-face.jpg"}
    return {key: name if name in FOE_ART_FILES else None for key, name in names.items()}


#: Self-hosted web fonts (SIL OFL 1.1, licences beside them in fonts/). Nothing loads from a font CDN.
FONT_FILES = tuple(sorted(path.name for path in (ROOT / "fonts").glob("*.woff2")))
COOKIE = "vaelthar_session"
#: Room key for a table that is not a self-service room (the fixed-code table).
FIXED_ROOM_KEY = "fixed"
#: A dropped player's turn: the table is told after a short blip has passed, and the
#: host may skip it only after a silence no reconnect or throttled tab explains.
STALL_NOTICE = 5
SKIP_GRACE = seat_model.GONE_AFTER
#: Seat id -> label. The extra seats exist so a message author can always be named;
#: which seats a *room* has is decided per app in :func:`create_app` (``roster``).
PLAYERS = dict(seat_model.LABELS)
#: Scene id -> title. Which seats may read a scene is decided per room by
#: :func:`seats.audience`; the module map carries no audience of its own.
SCENES = dict(seat_model.SCENE_TITLES)


STALL_PHRASES = {"ne yapacagimi bilmiyorum", "karar veremedim"}
# The composer used to prepend "OOC " to typed off-table lines. The channel field is
# now authoritative; the prefix is stripped from older clients so the OOC panel shows
# the sentence the player actually wrote.
OOC_PREFIX = re.compile(r"^\s*(?:\(?ooc\)?\s*[::\-]?|oyun dışı\s*[::\-]?|masa dışı\s*[::\-]?)", re.IGNORECASE)


def pacing_hint(scene, story=None):
    """Masa uzun süre sessiz kalınca sahneden gelen küçük işaret."""
    source = gathering.brief(scene, story) or opening_for(scene)
    return {"kind": "initiative", "speaker": "Anlatıcı", "message": source["hint"]}


LOG = logging.getLogger("vaelthar.room")
# Seconds the client waits before re-sending a turn the provider dropped (HTTP 503).
PROVIDER_RETRY_AFTER_SECONDS = 5

DIALOGUE = (
    ("dm", "Anlatıcı", "vaelthar.dm", "Mağaranın ağzından soğuk bir hava geliyor. Darius girişte durup sana bakıyor."),
    (
        "darius",
        "Darius",
        "vaelthar.darius",
        "Önceki mağaradan sonra üç gün zırhımdan örümcek çıkardım. İçeri gireceksen yavaş gidelim.",
    ),
)


def has_darius_dialogue(scene, events):
    return (
        scene.scene_id == "alley"
        and opening_id(scene) == DEFAULT_OPENING
        and not any(event.get("target_id") == "companion_darius" for event in events)
    )


def dialogue():
    return {
        "kind": "dialogue",
        "lines": [
            {
                "speaker_id": speaker,
                "speaker": name,
                "voice_profile_id": profile,
                "text": line,
                "audio_url": f"/api/scenes/alley/voice/{speaker}.wav",
            }
            for speaker, name, profile, line in DIALOGUE
        ],
    }


def describe_message(message: dict) -> dict:
    author = message["author"]
    return {**message, "speaker": PLAYERS[author], "kind": "narration" if author == "dm" else "action"}


class Said(TableMessage):
    """``dm_only``: "Yalnız DM" düğmesi. Yalnız true ya da false; başka her değer 422 alır (``GameStore.dm_only``)."""

    dm_only: StrictBool = None


def told_as(entry: dict, dm_only: bool) -> dict:
    """Yazılan söz; ``dm_only``: kayıt gerçekten yalnız DM'e açık. Ekran düğmeye değil buna bakar."""
    return {**describe_message(entry), **({"dm_only": True} if dm_only else {})}


class Proposal(NamedTuple):
    key: str
    token: str
    expires_at: float
    completed: bool = False


DEMO_HP = 8


def same_origin(request: HTTPConnection) -> bool:
    """True only for a browser request this host served.

    Browsers always send Origin on a cross-site or same-site form POST; a non-browser
    client may send neither, which must not be treated as trusted (the old default
    filled in base_url and let every cookie-bearing request through).
    """
    expected = str(request.base_url).rstrip("/")
    origin = request.headers.get("origin")
    if origin is not None:
        return origin.rstrip("/") == expected
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        return bool(parsed.scheme and parsed.netloc) and f"{parsed.scheme}://{parsed.netloc}" == expected
    return False


def load_local_env(path: Path) -> list[str]:
    """Apply KEY=VALUE pairs from a local, git-ignored `.env` file.

    Names already present in the process environment are left alone, so an explicit
    shell export always wins. Returns the names that were applied — never values,
    because the caller prints them.
    """
    applied = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return applied
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        name, _, value = text.partition("=")
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if not name or not value or not name.replace("_", "").isalnum() or name in os.environ:
            continue
        os.environ[name] = value
        applied.append(name)
    return applied


def scene_for(scene_id: str) -> Scene:
    return Scene("vaelthar", "kullerin-mirasi", "masa-denemesi", scene_id)


DEAD_NOTE = "Karakterin öldü; bu söz hikâyeye girmedi. Yeni karakterini yaratabilir ya da masa dışından konuşabilirsin."


def create_app(
    store: GameStore,
    join_codes: dict[str, str],
    *,
    decide=None,
    room_scope: Scene | None = None,
    adventure: bool = False,
    lan_ip: str | None = None,
    remote_ip: str | None = None,
    self_service: bool = True,
    room_key: str | None = None,
    seat_registry: LocalRooms | None = None,
    survey_log: SurveyLog | None = None,
    transcript: TranscriptLog | None = None,
    tell=None,
) -> FastAPI:
    #: ``tell``: DM'in açılış konuşmasını yazan model (``intro.Writer``); yoksa konuşma kuralla yazılır.
    #: Zar sonrası DM anlatısı zar başına bir ek model çağrısıdır; kota darsa 0 ile kapatılır.
    narrate_rolls = os.environ.get("VAELTHAR_ROLL_NARRATION", "1") != "0"

    def scoped_scene(scene_id):
        return room_scope._replace(scene_id=scene_id) if room_scope is not None else scene_for(scene_id)

    #: Seats at this table, canonically ordered. Two is the legacy table, four the
    #: widest one; every audience and every fan-out below is derived from it.
    #: A "dm" code is an observer credential, not a seat: it is never part of a
    #: party, an audience or the seat list, so a DM can watch without playing.
    roster = seat_model.roster(tuple(seat for seat in join_codes if seat != "dm"))
    if len(set(join_codes.values())) != len(join_codes):
        raise ValueError("Each player needs a distinct invite code")
    invite_players = {code: player for player, code in join_codes.items()}
    tokens = {player: secrets.token_urlsafe(24) for player in join_codes}
    session_players = {token: player for player, token in tokens.items()}
    #: Seats that have joined at least once and have not left (the HUD's "present").
    joined: set[str] = set()

    def scene_audience(scene_id):
        return seat_model.audience(scene_id, roster)

    def known_scene(scene_id):
        return seat_model.known(scene_id, roster)

    campaign = Campaign(store, scoped_scene("alley"), roster)
    #: Waiting room, ready flags and each seat's private Session 0 notes.
    lobby = Lobby(
        store._transaction,
        room_key or FIXED_ROOM_KEY,
        roster,
        characters=store.characters,
        scene=scoped_scene("alley"),
        memory=store.memory,
    )
    #: Oturum kaydı (K95): açılış anlatımından önce kurulur ki ilk satır da kayda girsin.
    recorder = Recorder(
        transcript,
        store,
        scoped_scene("alley"),
        room_key or FIXED_ROOM_KEY,
        roster=roster,
        names=lambda: table_names(),
        safety=lobby.safety,
    )
    #: An AI DM table has no human DM to tick personal clocks: the server applies
    #: the session-end rule there (LB24). A DM desk keeps the clocks in human hands.
    ai_clocks = decide is not None and "dm" not in join_codes

    def settle_session_clocks(request, actor):
        if not ai_clocks:
            return
        story, _ = store.adventure.snapshot(scoped_scene("alley"))
        if story is None or not story.ending:
            return
        # LB26: only seats connected right now tick. A dropped connection keeps the
        # chair (LB06) but not the pressure: the actor plus every live socket.
        room = getattr(request.state, "local_room", None)
        room_key = (room or {}).get("id") or FIXED_ROOM_KEY
        connected = (
            {seat for seat in roster if seat_model.occupied(room_key, seat)} | set(ws_clients.values()) | {actor}
        )
        if lobby.session_end(connected):
            notify_ws({"type": "lobby", "scene_id": "alley"})

    def stalled_turn(request, viewer, rules):
        """The running fight waits for a player who is not here: who, and when the host may skip."""
        seat = rules["turn"]
        if seat not in roster or (silent := seat_model.away_seconds(data_room(request), seat)) is None:
            return None
        if silent < STALL_NOTICE:
            return None
        host_silent = host_silence(request, viewer)
        can_skip = host_silent >= STALL_NOTICE
        return {
            "player": seat,
            "round": rules["round"],
            "wait": max(0, ceil(SKIP_GRACE - (min(silent, host_silent) if can_skip else silent))),
            "can_skip": can_skip,
        }

    def host_silence(request, viewer):
        """Seconds without a host, as far as this viewer's right to skip a turn goes. The host
        and a DM desk always may; anyone else only once the host has been gone just as long,
        otherwise nobody could pass the host's own turn. 0 while the host is here."""
        if viewer in ("dm", seat_model.HOST):
            return SKIP_GRACE
        return seat_model.away_seconds(data_room(request), seat_model.HOST) or 0

    def gone_seats(request):
        """Seats whose player has been silent long enough that the table goes on without them."""
        room = data_room(request)
        return {seat for seat in roster if (seat_model.away_seconds(room, seat) or 0) >= SKIP_GRACE}

    def held_seats(request):
        """Seats somebody holds. A dropped connection keeps its chair (LB06)."""
        room = getattr(request.state, "local_room", None)
        members = seat_registry.members(room["id"]) if room and seat_registry is not None else set()
        return members | joined | set(ws_clients.values())

    proposals: dict[tuple[str, str], Proposal] = {}
    proposal_lock = Lock()
    turn_lock = Lock()
    dm_queue = DMQueue()  # model çağrısı kilitsizdir; aynı yerdeki sözler burada sıralanır
    #: Sağlayıcı yüzünden bir kez 503 dönen hamleler; aynı hamle ikinci kez bekletilmez.
    stalled_turns: set[int] = set()
    voice_lock = AsyncLock()
    voice_cache = {}
    voice_inflight: dict[tuple, tuple[Task, LiveClip]] = {}
    fish_voice = FishVoice()
    home_voice = SupertonicVoice()
    gemini_voice = GeminiVoice()
    dm_nods = DmNods(gemini_voice.synthesize)

    async def fish_nod(segments, _voice):
        return await fish_voice.synthesize(segments)

    original_nods = DmNods(fish_nod)

    def active_narrator() -> str:
        """Fixed for the table; only the operator's environment can change it."""
        return gemini_voice_name(os.environ.get("VAELTHAR_GEMINI_VOICE"))

    voice_floor = {}
    voice_waiters = {}
    ws_clients: dict[WebSocket, str] = {}
    ws_narration_demand: dict[WebSocket, bool] = {}
    ws_tabs: dict[WebSocket, str] = {}  # aynı sekme geri dönünce ölü bağlantısının yerini alır
    ws_loop = None
    bg_tasks: set[Task] = set()
    prewarm_tasks: dict[str, Task] = {}
    stalls: dict[tuple[str, str], dict] = {}
    pacing_progress = 0

    turn_owner = seat_model.turn_owner(roster)
    for scene_id in SCENES:
        audience = scene_audience(scene_id)
        if not audience:
            continue
        scene = scoped_scene(scene_id)
        try:
            store.create_scene(
                scene,
                visible_to=audience,
                active_player=turn_owner if scene_id == "alley" else audience[0],
                hp=DEMO_HP,
                armor_class=15,
                attack_modifier=3,
                damage_on_hit=4,
            )
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                raise
            # A room that already exists keeps its rows; a table that grew from two
            # seats to more only widens the shared scene's audience (never narrows).
            store.extend_scene_audience(scene, audience, table_turn=turn_owner if scene_id == "alley" else None)

    targets = combat_targets(scoped_scene("alley"))
    if not adventure:  # yolcu yalnız hikâyesi olan masada bekler
        targets = {npc: stats for npc, stats in targets.items() if npc not in {person.id for person in VISITORS}}
    store.register_combat_targets(scoped_scene("alley"), targets)
    if adventure:
        store.adventure.start(scoped_scene("alley"))

    def index_memory():
        while store.memory.index_pending():
            pass

    @asynccontextmanager
    async def lifespan(_app):
        nonlocal ws_loop
        ws_loop = get_running_loop()
        pending = create_task(run_in_threadpool(index_memory))
        try:
            yield
        finally:
            for task in list(bg_tasks):
                task.cancel()
            if bg_tasks:
                await gather(*bg_tasks, return_exceptions=True)
            bg_tasks.clear()
            for client in list(ws_clients):
                try:
                    await client.close()
                except Exception:
                    pass
                forget_socket(client)
            await pending

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    rooms = LocalRooms(store._transaction) if self_service else None
    if rooms:

        def local_table(room_id, table_seats=seat_model.LEGACY_SEATS):
            # A new adventure uses its own campaign so characters and world outcomes stay isolated.
            # The room's own seats decide how wide this table is: a room created before
            # seats were explicit reports two and behaves exactly as it always did.
            # Where its story opens is the session id (``openings.opening_for``).
            scope = Scene("vaelthar", "masa-" + room_id, rooms.world(room_id)[0], "alley")
            return create_app(
                store,
                {seat: secrets.token_urlsafe(24) for seat in table_seats},
                decide=local_adventure_dm if decide is None or decide is local_dm else decide,
                room_scope=scope,
                adventure=True,
                lan_ip=lan_ip,
                remote_ip=remote_ip,
                self_service=False,
                room_key=room_id,
                seat_registry=rooms,
                survey_log=survey_log,
                transcript=transcript,
                tell=tell,
            )

        app.add_middleware(RoomDispatch, rooms=rooms, factory=local_table)
    if room_scope is None:  # masalar bu uygulamanın içinden servis edilir; iki kez sıkıştırılmaz
        app.add_middleware(web_assets.TextGZip)
    hosts = [address for address in (lan_ip, remote_ip) if address] or ["127.0.0.1", "localhost"]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def protect_private_responses(request: Request, call_next):
        nonlocal ws_loop
        if ws_loop is None:
            ws_loop = get_running_loop()
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path == "/dunya" or request.url.path.startswith("/dunya/"):
            # Vitrin salt okunur ve betiksizdir; sayfalar yalnız kendi kaynaklarını yükler.
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; img-src 'self'; font-src 'self'; style-src 'self' 'unsafe-inline'; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            )
        elif request.url.path.startswith("/harita/"):
            # Harita yalnız kendi betiğini ve verisini yükler; oyun API'sine ya da dışarıya bağlanmaz.
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; font-src 'self'; "
                "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse({"detail": "Geçersiz istek."}, status_code=422)

    def current_seat(request: HTTPConnection) -> str | None:
        """The seat this request already belongs to, or None. Never invents one."""
        room = getattr(request.state, "local_room", None)
        return room["seat"] if room else session_players.get(request.cookies.get(COOKIE))

    def busy_seat(seat: str, request: HTTPConnection | None = None, room_id: str | None = None) -> bool:
        """True while another session is live on this seat.

        A seat is occupied by its *live* sockets only: a phone that dropped has no
        socket, so its owner can come straight back, while a second person holding
        a leaked code is refused instead of quietly sharing the chair.

        The socket map below belongs to *this* app. A self-service room is served by
        its own app instance (see ``LocalRooms``/``RoomDispatch``), so the join form
        runs in the outer app and would never see the room's sockets; the shared
        registry in :mod:`seats` is what makes the check hold there too.
        """
        if request is not None and current_seat(request) == seat:
            return False
        if seat in ws_clients.values():
            return True
        room = getattr(request.state, "local_room", None) if request is not None else None
        key = room_id or (room or {}).get("id") or FIXED_ROOM_KEY
        return seat_model.occupied(key, seat)

    def player_for(request: HTTPConnection) -> str:
        player = current_seat(request)
        if player is None:
            raise HTTPException(401, "Masaya katılman gerekiyor.")
        # Optional consistency check only. Permissions still come from the cookie and store.
        room = getattr(request.state, "local_room", None)
        expected = request.headers.get("x-vaelthar-seat")
        if expected is not None and expected != (room["id"] if room else "fixed") + "/" + player:
            raise HTTPException(409, "Oturum değişti. Masayı kontrol edip yeniden dene.")
        seat_model.touch(data_room(request), player)
        return player

    def track_task(coro) -> Task:
        task = create_task(coro)
        bg_tasks.add(task)
        task.add_done_callback(bg_tasks.discard)
        return task

    def cancel_prewarm(scene_id: str | None = None):
        if scene_id is None:
            for task in list(prewarm_tasks.values()):
                if not task.done():
                    task.cancel()
            prewarm_tasks.clear()
            return
        task = prewarm_tasks.pop(scene_id, None)
        if task is not None and not task.done():
            task.cancel()

    def narration_active(scene_id: str) -> bool:
        audience = scene_audience(scene_id)
        return any(
            ws_narration_demand.get(ws) and (seat == "dm" or seat in audience) for ws, seat in ws_clients.items()
        )

    def forget_socket(client: WebSocket):
        """Frees the chair this socket held, once: it may be replaced, cut off or closed."""
        seat = ws_clients.pop(client, None)
        ws_narration_demand.pop(client, None)
        ws_tabs.pop(client, None)
        if seat is not None:
            seat_model.release(room_key or FIXED_ROOM_KEY, seat)

    async def broadcast_ws(payload: dict):
        scene_id = payload.get("scene_id")
        # An unknown scene id fans out to the whole table; a known one only to the
        # seats its audience names, so a private scene's frames never reach others.
        audience = scene_audience(scene_id) if known_scene(scene_id) else None
        # "seats" daraltır: sözü yalnız konuşanın yanındakiler keser.
        if "seats" in payload:
            payload, audience = {k: v for k, v in payload.items() if k != "seats"}, payload["seats"]
        targets = [
            client for client, seat in list(ws_clients.items()) if audience is None or seat == "dm" or seat in audience
        ]
        if not targets:
            return

        async def send_one(client: WebSocket):
            try:
                await wait_for(client.send_json(payload), 1.5)
            except Exception:
                try:
                    await wait_for(client.close(code=1013), 0.5)
                except Exception:
                    pass
                return client
            return None

        results = await gather(*(send_one(c) for c in targets), return_exceptions=True)
        for item in results:
            if isinstance(item, WebSocket):
                forget_socket(item)

    def notify_ws(payload: dict):
        recorder.capture()  # masada bir şey değişti; yeni sözler ve zarlar kayda geçer
        if ws_loop is not None and ws_clients:
            try:
                ws_loop.call_soon_threadsafe(lambda: track_task(broadcast_ws(payload)))
            except RuntimeError:
                pass

    async def speak_run(segments, narrator) -> tuple[bytes, str]:
        """At most two speakers with the same preferred provider, then local fallbacks."""
        voices = {actor: narrator if actor == "dm" else npc_voice(actor) for actor, *_ in segments}
        original = voices.keys() <= fish_voice.preferred_actors()
        if original:
            audio = await fish_voice.synthesize(segments)
            if audio is not None:
                return audio, "fish"
        provider = "charon"
        audio = await gemini_voice.synthesize(segments, voices)
        if audio is None and not original:
            provider = "fish"
            audio = await fish_voice.synthesize(segments)
        if audio is None:
            provider = "supertonic"
            audio = await home_voice.synthesize(segments)
        if audio is None:
            provider = "local"
            audio = await wait_for(speak_turkish(" ".join(item[1] for item in segments), segments), 4)
            if not playable_wav(audio):
                raise RuntimeError("Invalid local speech audio")
        return audio, provider

    async def speak_runs(segments, narrator) -> tuple[bytes, str]:
        """Each speaker keeps their own voice; a run that fails falls back on its own.

        A run never waits for quota: a cooldown or a 429 sends that run straight to the
        next provider and the scene keeps playing.
        """
        runs = voice_runs(segments, fish_voice.preferred_actors())
        clips = [await speak_run(run, narrator) for run in runs]
        clips = [(trim_silence(audio), provider) for audio, provider in clips]
        if len(clips) == 1:
            return clips[0]
        try:
            return join_wavs([audio for audio, _ in clips]), "+".join(dict.fromkeys(p for _, p in clips))
        except (ValueError, OSError, EOFError, wave.Error):
            # Unjoinable audio (an unexpected sample format): let one provider speak
            # the whole clip instead of dropping the scene.
            audio = await fish_voice.synthesize(segments)
            if audio is not None:
                return audio, "fish"
            return await wait_for(speak_turkish(" ".join(item[1] for item in segments), segments), 4), "local"

    async def speak_live(segments, narrator, clip: LiveClip) -> bool:
        """Tek istekte söylenebilen sözü geldikçe ``clip``e verir; ``False``: ses akmadı, bütün hâlde istenir."""
        preferred = fish_voice.preferred_actors()
        if len(voice_runs(segments, preferred)) != 1:
            return False
        voices = {actor: narrator if actor == "dm" else npc_voice(actor) for actor, *_ in segments}
        if voices.keys() <= preferred:
            clip.whole = await fish_voice.stream(segments, partial(clip.feed, "fish"))
            # A partial stream must never be followed by a second reading.
            if clip.started or voices.keys() <= fish_voice.preferred_actors():
                return clip.started
        clip.whole = await gemini_voice.stream(segments, voices, partial(clip.feed, "charon"))
        if not clip.started:
            if gemini_voice.can_speak(segments, voices):
                return False  # yalnız akış olmadı: söz asıl sesiyle, bütün hâlde istenir
            clip.whole = await fish_voice.stream(segments, partial(clip.feed, "fish"))
        if not clip.started:
            clip.whole = await home_voice.stream(segments, partial(clip.feed, "supertonic"))
        return clip.started

    def start_clip(scene_id: str, text: str, segments: tuple | None = None):
        """Önbellekteki ses ya da ``(iş, yayın)``: aynı sözü isteyen herkes aynı isteği paylaşır."""
        resolved_segments = (
            segments if segments is not None else voice_segments(text, scoped_scene(scene_id), directed=True)
        )
        # The narrator is part of the identity of a clip: switching voice must not
        # return audio already cached for the previous one.
        narrator = active_narrator()
        cache_key = (scene_id, text, resolved_segments, narrator, fish_voice.preferred_actors())
        if cache_key in voice_cache:
            return voice_cache[cache_key], None
        inflight = voice_inflight.get(cache_key)
        if inflight is None:
            clip = LiveClip()

            async def _run():
                try:
                    # Each clip runs on its own: the lock below never covers a TTS
                    # network call, so a speculative prewarm clip cannot queue a
                    # live/urgent scene clip behind it. voice_inflight already
                    # deduplicates the same clip.
                    cached = voice_cache.get(cache_key)
                    if cached is not None:
                        return cached
                    whole = True
                    if await speak_live(resolved_segments, narrator, clip):
                        audio, provider, whole = clip.wav(), clip.provider, clip.whole
                    else:
                        audio, provider = await speak_runs(resolved_segments, narrator)
                    if not whole:
                        return audio, provider  # yarıda kesilen ses saklanmaz, tekrar dinlenince baştan istenir
                    async with voice_lock:
                        while len(voice_cache) >= 24:
                            voice_cache.pop(next(iter(voice_cache)))
                        voice_cache[cache_key] = (audio, provider)
                        return voice_cache[cache_key]
                finally:
                    clip.close()
                    voice_inflight.pop(cache_key, None)

            # Dinleyen vazgeçse de ses üretilip saklanır; hatası istenmemişse burada görülmüş sayılır.
            task = track_task(_run())
            task.add_done_callback(lambda done: done.cancelled() or done.exception())
            inflight = voice_inflight[cache_key] = (task, clip)
        return None, inflight

    async def synthesize_clip(scene_id: str, text: str, segments: tuple | None = None) -> tuple[bytes, str]:
        ready, inflight = start_clip(scene_id, text, segments)
        return ready or await shield(inflight[0])

    async def prewarm_narration(scene_id: str, text: str):
        chunks = split_voice_chunks(text, scoped_scene(scene_id), directed=True)
        if len(chunks) <= 1:
            return
        for chunk_text, chunk_segments in chunks[:2]:
            try:
                await synthesize_clip(scene_id, chunk_text, chunk_segments)
            except CancelledError:
                return
            except (ImportError, OSError, RuntimeError, TimeoutError):
                break

    def schedule_prewarm(scene_id: str, text: str):
        if ws_loop is not None and text.strip() and narration_active(scene_id):

            def _start():
                cancel_prewarm(scene_id)
                prewarm_tasks[scene_id] = track_task(prewarm_narration(scene_id, text))

            try:
                ws_loop.call_soon_threadsafe(_start)
            except RuntimeError:
                pass

    @app.get("/")
    def index(request: Request):
        host = request.headers.get("host", "")
        ws_sources = f" ws://{host} wss://{host}" if host else ""
        return HTMLResponse(
            room_page(),
            headers={
                "Permissions-Policy": "microphone=(self), on-device-speech-recognition=(self)",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
                f"connect-src 'self'{ws_sources}; media-src 'self' data: blob:; "
                # The microphone's VAD timer runs in a blob worker so a
                # hidden tab cannot throttle it to one tick a second.
                "worker-src 'self' blob:; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            },
        )

    def remember_worlds(response, codes):
        response.set_cookie(
            worlds.WORLDS_COOKIE,
            worlds.join_codes(codes),
            httponly=True,
            samesite="strict",
            secure=lan_ip is not None,
            max_age=31_536_000,
        )

    def own_codes(request: Request) -> list[str]:
        """Seat codes this browser holds; the table it sits at comes first."""
        current = request.cookies.get(ROOM_COOKIE)
        return ([current] if current else []) + worlds.split_codes(request.cookies.get(worlds.WORLDS_COOKIE))

    def seat_browser(request: Request, response, code: str):
        """This browser now sits at that table; the tables it already knew stay on its list."""
        response.set_cookie(
            ROOM_COOKIE, code, httponly=True, samesite="strict", secure=lan_ip is not None, max_age=31_536_000
        )
        remember_worlds(response, [code, *own_codes(request)])
        response.delete_cookie(COOKIE)

    if rooms:

        @app.post("/api/worlds")
        def list_worlds(command: SavedWorlds, request: Request, response: Response):
            """The tables this browser holds a seat at. Codes come in, never out."""
            if not same_origin(request):
                raise HTTPException(403, "Bir şey ters gitti. Sayfayı yenileyip yeniden dene.")
            current = request.cookies.get(ROOM_COOKIE)
            cards, codes = worlds.saved_worlds(rooms, [*own_codes(request), *command.codes], current)
            remember_worlds(response, codes)
            return {"worlds": cards}

        @app.post("/api/worlds/return-code")
        def return_code(command: SavedWorld, request: Request, response: Response):
            """This browser's own seat code, on request: the cookie is bound to the address, the code is not.

            Only a table whose code the browser already holds answers, and only with that same code.
            """
            if not same_origin(request):
                raise HTTPException(403, "Bir şey ters gitti. Sayfayı yenileyip yeniden dene.")
            code, _ = worlds.resolve_codes(rooms, own_codes(request)).get(command.world, (None, None))
            if code is None:
                raise HTTPException(404, "Bu dünyaya bu tarayıcıdan dönülemiyor.")
            response.headers["Cache-Control"] = "no-store"
            return {"code": code}

    @app.post("/")
    async def submit_room_form(request: Request):
        menu = request.query_params.get("menu")
        player = None if rooms and menu in {"start", "join", "resume"} else player_for(request)
        if player == "dm":
            raise HTTPException(403, "Karakteri kendi oyuncu koltuğunda oluştur.")
        if not same_origin(request):
            raise HTTPException(403, "Bir şey ters gitti. Sayfayı yenileyip yeniden dene.")
        content_type = request.headers.get("content-type", "").split(";")[0]
        if content_type != "application/x-www-form-urlencoded" and not (rooms and menu == "start" and not content_type):
            raise HTTPException(415, "Karakter formu bekleniyor.")
        payload = bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload) > 6144:
                raise HTTPException(413, "Karakter formu çok uzun.")
        try:
            fields = parse_qs(payload.decode("utf-8"), max_num_fields=60, errors="strict")
            form = {key: values[0] for key, values in fields.items()}
        except ValueError:
            raise HTTPException(422, "Geçersiz karakter formu.") from None
        if rooms and menu == "resume":
            held = await run_in_threadpool(worlds.resolve_codes, rooms, own_codes(request))
            code, seat = held.get(form.get("world", ""), (None, None))
            if code is None:
                return RedirectResponse("/?menu=invalid-world", status_code=303)
            if code != request.cookies.get(ROOM_COOKIE) and busy_seat(seat, request, form["world"]):
                return RedirectResponse("/?menu=full", status_code=303)
            await run_in_threadpool(rooms.mark_member, form["world"], seat)
            response = RedirectResponse("/?play=1", status_code=303)
            seat_browser(request, response, code)
            return response
        if rooms and menu in {"start", "join"}:
            if menu == "start":
                # A room opens with two seats unless the host asked for three or
                # four: the existing two-player table stays exactly what it was.
                # The menu form posts the width; a plain link may also name it.
                wanted = form.get("seats") or request.query_params.get("seats", "2")
                if wanted not in {str(count) for count in range(1, seat_model.MAX_SEATS + 1)}:
                    return RedirectResponse("/?menu=invalid-seats", status_code=303)
                # A game for one keeps a second, empty chair: a friend may still join later.
                table = seat_model.SEAT_ORDER[: max(2, int(wanted))]
                chosen = form.get("opening") if form.get("opening") in PREVIEW else None
                code = await run_in_threadpool(partial(rooms.start, table, party=int(wanted), opening=chosen))
            else:
                code = form.get("code", "").strip()
            access = await run_in_threadpool(rooms.lookup, code)
            same_browser = False
            if not access and menu == "join":
                # The one room code friends share: it hands out the first free seat.
                lobby_room = await run_in_threadpool(rooms.lobby_room, code)
                if lobby_room is not None:
                    held = request.cookies.get(ROOM_COOKIE)
                    mine = await run_in_threadpool(rooms.lookup, held) if held else None
                    if mine and mine[0] == lobby_room:
                        # This browser already sits at that table: back to its own
                        # chair, never a second one.
                        code, access = held, mine
                        same_browser = True
                    else:
                        try:
                            claimed = await run_in_threadpool(rooms.claim, code)
                        except TableFull:
                            return RedirectResponse("/?menu=room-full", status_code=303)
                        if claimed:
                            code = claimed[0]
                            access = await run_in_threadpool(rooms.lookup, code)
            legacy_player = invite_players.get(code) if not access else None
            if not access and legacy_player is None:
                # Not a seat of any room, not a legacy seat: nothing is granted.
                return RedirectResponse("/?menu=invalid", status_code=303)
            seat = access[1] if access else legacy_player
            if access and seat not in access[2]:
                # The code resolves to a seat the room itself does not have.
                return RedirectResponse("/?menu=invalid", status_code=303)
            if access and busy_seat(seat, request, access[0]):
                # Same browser, same cookie: a friend cannot be seated from here. Say
                # so instead of the puzzling "seat is connected" (one cookie, one seat).
                return RedirectResponse("/?menu=same-browser" if same_browser else "/?menu=full", status_code=303)
            joined.add(seat)
            if access:
                await run_in_threadpool(rooms.mark_member, access[0], seat)
            # A joining player is handed the table's first-play setup; the host and any
            # other seat that already has a character land straight on the table.
            setup = menu == "start" or seat != seat_model.HOST
            response = RedirectResponse("/?play=1&setup=1" if setup else "/?play=1", status_code=303)
            if access:
                seat_browser(request, response, code)
            else:
                response.set_cookie(
                    COOKIE, tokens[legacy_player], httponly=True, samesite="strict", secure=lan_ip is not None
                )
                response.delete_cookie(ROOM_COOKIE)
            return response
        try:
            await run_in_threadpool(store.rules.create_character, scoped_scene("alley"), player, form)
        except ValueError as error:
            return RedirectResponse("/?" + urlencode({"character": "invalid", "reason": str(error)}), status_code=303)
        return RedirectResponse("/?character=saved", status_code=303)

    if SITE_DIR.is_dir():
        app.mount("/dunya", web_assets.SitePages(directory=SITE_DIR, html=True), name="dunya")
    if MAP_DIR.is_dir():
        app.mount("/harita", web_assets.SitePages(directory=MAP_DIR, html=True), name="harita")

    @app.get("/room.css")
    def stylesheet(request: Request):
        return web_assets.text_response(request, ROOT / "room.css", "text/css")

    @app.get("/room-stage.css")
    def stage_stylesheet(request: Request):
        return web_assets.text_response(request, ROOT / "room-stage.css", "text/css")

    @app.get("/room-stage.js")
    def stage_code(request: Request):
        return web_assets.text_response(request, ROOT / "room-stage.js", "text/javascript")

    @app.get("/room-atmosphere.js")
    def atmosphere_code(request: Request):
        return web_assets.text_response(request, ROOT / "room-atmosphere.js", "text/javascript")

    @app.get("/room.js")
    def browser_code(request: Request):
        return web_assets.text_response(request, ROOT / "room.js", "text/javascript")

    @app.get("/room-mic.js")
    def microphone_code(request: Request):
        return web_assets.text_response(request, ROOT / "room-mic.js", "text/javascript")

    @app.get("/room-voice.js")
    def voice_code(request: Request):
        return web_assets.text_response(request, ROOT / "room-voice.js", "text/javascript")

    @app.get("/api/voice/narrator")
    def narrator_status(request: Request):
        """Read only: voices are assigned by character, the table just sees the engine state."""
        player_for(request)
        if "dm" in fish_voice.preferred_actors():
            return {"name": "Charon", "engine": {"available": True, "reason": "", "last_failure": None}}
        return {"name": active_narrator(), "engine": gemini_voice.status()}

    @app.get("/api/voice/nod/{index}")
    async def dm_nod(index: int, request: Request):
        """DM'in dinlerken çıkardığı kısa ses. Hazır değilse 204 döner ve arkada bir kez üretilir."""
        player_for(request)
        if not 0 <= index < len(NODS):
            raise HTTPException(404, "Ses bulunamadı.")
        original = "dm" in fish_voice.preferred_actors()
        narrator = "FishCharon" if original else active_narrator()
        nods = original_nods if original else dm_nods
        audio = await run_in_threadpool(nods.ready, index, narrator)
        if audio is None:
            if nods.due():
                track_task(nods.make(index, narrator))
            return Response(status_code=204)
        return Response(audio, media_type="audio/wav")

    build = build_info()

    @app.get("/api/build")
    def build_status():
        """Herkese açık, sırsız: hangi klasör/commit çalışıyor (ekranın köşesinde gösterilir)."""
        return build

    @app.get("/api/stt")
    def stt_status(request: Request):
        """Tell the client which microphone engine to use before it opens a device."""
        player_for(request)
        return {"available": stt_available(), "model": STT_MODEL, "language": STT_LANGUAGE, "usage": STT_LANES.usage()}

    def names_near(scene_id: str, player: str) -> list[str]:
        """Bu oyuncunun ağzından çıkabilecek özel adlar: yanındakiler, masadaki karakterler, bulunduğu yer.

        Yalnız oyuncunun zaten gördüğü adlar verilir; henüz tanışılmayan kişi sözlükten de sızmaz."""
        scene = scoped_scene(scene_id)
        opening = opening_for(scene)
        company = roster if player == "dm" else store.vision.company(scene, player)
        people = [entity.name for entity in store.chapters.entities(scene, company, player)]
        heroes = [name for name in table_names().values() if name not in PLAYERS.values()]
        return [*people, *heroes, opening["place"], opening["region"]]

    @app.post("/api/stt")
    async def stt_clip(request: Request):
        """Transcribe one short recorded clip. Browser STT is only the fallback.

        ``sure`` false: the page asks the player before the sentence reaches the game."""
        player = player_for(request)
        if not same_origin(request):
            raise HTTPException(403, "Bir şey ters gitti. Sayfayı yenileyip yeniden dene.")
        content_type = request.headers.get("content-type", "")
        if not (
            stt_base_type(content_type).startswith("audio/")
            or stt_base_type(content_type) == "application/octet-stream"
        ):
            raise HTTPException(415, "Ses kaydı bekleniyor.")
        payload = bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload) > STT_MAX_AUDIO_BYTES:
                raise HTTPException(413, "Ses kaydı çok uzun.")
        scene_id = unquote(request.headers.get("x-vaelthar-scene", ""))
        if not known_scene(scene_id) or player != "dm" and player not in scene_audience(scene_id):
            scene_id = "alley"
        second = unquote(request.headers.get("x-vaelthar-heard", ""))[:200]
        try:
            names = await run_in_threadpool(names_near, scene_id, player)
        except (LookupError, PermissionError, ValueError):
            names = []  # sahne henüz kurulmadı; söz adlar olmadan da yazılır
        started = monotonic()
        try:
            heard = await run_in_threadpool(
                partial(hear_clip, names=names, second=second), bytes(payload), content_type
            )
        except STTNoSpeech as error:
            # 422, not 503: an empty clip is a normal outcome, not a service failure.
            raise HTTPException(422, str(error)) from error
        except STTQuota as error:
            # 429: the client drops to the browser engine for the rest of the page load.
            raise HTTPException(429, str(error)) from error
        except STTUnavailable as error:
            raise HTTPException(503, str(error)) from error
        await run_in_threadpool(recorder.hear, player, heard)
        return {
            "text": heard.text,
            "sure": heard.sure,
            "options": list(heard.options),
            "model": heard.model,
            "seconds": round(monotonic() - started, 3),
        }

    #: Sekme ikonu: amber elmas içinde "V" (masa ekranındaki işaretle aynı dil). Dosya gerekmez.
    favicon_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="10" fill="#14110F"/>'
        '<path d="M32 6 58 32 32 58 6 32Z" fill="none" stroke="#D9A441" stroke-width="3"/>'
        '<path d="M21 23l11 20 11-20" fill="none" stroke="#D9A441" stroke-width="4" stroke-linecap="round" '
        'stroke-linejoin="round"/></svg>'
    )

    # CSP "data:" görsellerine izin vermez; portredeki kuru kafa bu yüzden ayrı adrestir.
    skull_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#E9E4DA" fill-rule="evenodd">'
        '<path d="M12 2C6.8 2 3 5.7 3 10.5c0 2.9 1.4 5 3.5 6.3V20c0 1 .8 2 2 2h7c1.2 0 2-1 2-2v-3.2'
        "c2.1-1.3 3.5-3.4 3.5-6.3C21 5.7 17.2 2 12 2ZM8.5 9a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6Z"
        'm7 0a2.3 2.3 0 1 1 0 4.6 2.3 2.3 0 0 1 0-4.6ZM12 13.5l1.5 3h-3Z"/></svg>'
    )

    @app.get("/skull.svg")
    def skull():
        return Response(skull_svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/favicon.svg")
    @app.get("/favicon.ico")
    def favicon():
        return Response(favicon_svg, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/scene-art.jpg")
    def scene_art():
        return FileResponse(ROOT / "REFERENCES" / "2026-12-08" / "V05.jpg")

    @app.get("/art/{name}")
    def artwork(name: str, request: Request):
        served = (
            ART_FILES
            + SCENE_ART_FILES
            + NPC_ART_FILES
            + PORTRAIT_FILES
            + ITEM_ART_FILES
            + FOE_ART_FILES
            + LOBBY_ART_FILES
        )
        if name not in served or not (ROOT / "art" / name).is_file():
            raise HTTPException(404, "Görsel bulunamadı.")
        return web_assets.art_response(request, ROOT / "art" / name)

    @app.get("/fonts/{name}")
    def web_font(name: str, request: Request):
        if name not in FONT_FILES:
            raise HTTPException(404, "Yazı tipi bulunamadı.")
        return web_assets.font_response(request, ROOT / "fonts" / name)

    @app.get("/karanlik-gecit.png")
    def passage_art():
        return FileResponse(ROOT / "art" / ART_FILES[0], media_type="image/jpeg")

    @app.get("/oyuncu-portreleri.png")
    def portraits():
        return FileResponse(ROOT / "art" / ART_FILES[1], media_type="image/jpeg")

    @app.get("/room-journal.js")
    def journal_code(request: Request):
        return web_assets.text_response(request, ROOT / "room-journal.js", "text/javascript")

    @app.get("/room-map.js")
    def map_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-map.js", "text/javascript")

    @app.get("/room-minimap.js")
    def minimap_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-minimap.js", "text/javascript")

    @app.get("/room-minimap.css")
    def minimap_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-minimap.css", "text/css")

    @app.get("/room-faces.js")
    def faces_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-faces.js", "text/javascript")

    @app.get("/room-faces.css")
    def faces_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-faces.css", "text/css")

    @app.get("/room-intro.js")
    def intro_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-intro.js", "text/javascript")

    @app.get("/room-intro.css")
    def intro_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-intro.css", "text/css")

    @app.get("/room-lore.js")
    def lore_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-lore.js", "text/javascript")

    @app.get("/room-lore.css")
    def lore_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-lore.css", "text/css")

    @app.get("/room-selves.js")
    def selves_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-selves.js", "text/javascript")

    @app.get("/room-candle.js")
    def candle_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-candle.js", "text/javascript")

    @app.get("/room-candle.css")
    def candle_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-candle.css", "text/css")

    @app.get("/room-theme.js")
    def theme_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-theme.js", "text/javascript")

    @app.get("/room-theme.css")
    def theme_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-theme.css", "text/css")

    @app.get("/room-ambience.js")
    def ambience_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-ambience.js", "text/javascript")

    @app.get("/room-worlds.js")
    def worlds_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-worlds.js", "text/javascript")

    @app.get("/room-foe.js")
    def foe_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-foe.js", "text/javascript")

    @app.get("/room-ash.js")
    def room_ash_script(request: Request):
        return web_assets.text_response(request, ROOT / "room-ash.js", "text/javascript")

    @app.get("/room-page.css")
    def room_page_style(request: Request):
        return web_assets.text_response(request, ROOT / "room-page.css", "text/css")

    @app.get("/room-shots.js")
    def shots_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-shots.js", "text/javascript")

    @app.get("/room-shots.css")
    def shots_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-shots.css", "text/css")

    @app.get("/room-vision.js")
    def vision_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-vision.js", "text/javascript")

    @app.get("/room-vision.css")
    def vision_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-vision.css", "text/css")

    @app.get("/room-glossary.js")
    def glossary_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-glossary.js", "text/javascript")

    @app.get("/room-tips.js")
    def tips_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-tips.js", "text/javascript")

    @app.get("/room-tips.css")
    def tips_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-tips.css", "text/css")

    @app.get("/room-pack.js")
    def pack_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-pack.js", "text/javascript")

    @app.get("/room-pack.css")
    def pack_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-pack.css", "text/css")

    @app.get("/room-sheet.js")
    def sheet_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-sheet.js", "text/javascript")

    @app.get("/room-sheet.css")
    def sheet_css(request: Request):
        return web_assets.text_response(request, ROOT / "room-sheet.css", "text/css")

    @app.get("/room-lobby.js")
    def lobby_code_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-lobby.js", "text/javascript")

    @app.get("/room-creator.js")
    def creator_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-creator.js", "text/javascript")

    @app.get("/room-creator-data.js")
    def creator_data_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-creator-data.js", "text/javascript")

    @app.get("/room-data.js")
    def data_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-data.js", "text/javascript")

    @app.get("/room-survey.js")
    def survey_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-survey.js", "text/javascript")

    @app.get("/room-record.js")
    def record_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-record.js", "text/javascript")

    @app.get("/room-dice.js")
    def dice_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-dice.js", "text/javascript")

    @app.get("/room-prose.js")
    def prose_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-prose.js", "text/javascript")

    @app.get("/room-reference.js")
    def dm_reference_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-reference.js", "text/javascript")

    @app.get("/room-dm.js")
    def dm_board_js(request: Request):
        return web_assets.text_response(request, ROOT / "room-dm.js", "text/javascript")

    def lobby_actor(request: Request) -> str:
        actor = player_for(request)
        if not same_origin(request) or not request.headers.get("x-vaelthar-seat"):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        if actor == "dm":
            raise HTTPException(403, "DM lobide koltuk tutmaz.")
        return actor

    @app.post("/api/lobby/ready")
    def lobby_ready(command: LobbyReady, request: Request):
        actor = lobby_actor(request)
        lobby.set_ready(actor, command.ready)
        presence = joined | set(ws_clients.values())
        if command.ready and lobby.phase() == "lobby" and not lobby.blocker(presence):
            cast = intro_cast(presence)  # herkes hazır: konuşma arkada yazılmaya başlar
            intro_writer.prepare(cast)
            how_they_met.prepare(opening_for(scoped_scene("alley")), cast, table_bonds(cast))
        # The frame says only that the lobby changed; each seat re-reads its own view.
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return {"ready": command.ready}

    @app.post("/api/lobby/private")
    def lobby_private(command: LobbyPrivate, request: Request):
        actor = lobby_actor(request)
        fields = command.model_dump(exclude_none=True)
        try:
            lobby.set_private(actor, fields)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return {"saved": sorted(fields)}

    @app.post("/api/lobby/character")
    def lobby_character(command: LobbyCharacter, request: Request):
        actor = lobby_actor(request)
        bond = command.npc_bond.model_dump() if command.npc_bond else None
        if bond and bond["npc"].startswith("seat:"):
            # The other character's name comes from the table, not from the request.
            bond["name"] = table_names().get(bond["npc"][5:]) or bond.get("name")
        traits = command.traits.model_dump() if command.traits else None
        try:
            lobby.save_character(
                actor, hook=command.hook, secret=command.secret, npc_bond=bond, story=command.story, traits=traits
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return {"saved": True}

    def breathing(scene, player):
        return scene.scene_id != "alley" or store.rules.condition(scene, player) != "dead"

    @app.post("/api/lobby/next-character")
    def next_character(request: Request):
        """Karakteri ölen oyuncu, koltuğundan kalkmadan yeni karakterine yer açar (öncü dahil).

        Ölen karakter hikâyede kalır: kâğıdı, kararları ve onu hatırlayan NPC'ler emekli kimliğe geçer."""
        actor = lobby_actor(request)
        scene = scoped_scene("alley")
        with turn_lock:
            if breathing(scene, actor):
                raise HTTPException(409, "Karakterin hâlâ hayatta.")
            name = table_names().get(actor)
            name = None if name == PLAYERS.get(actor) else name
            alias = lobby.next_character(actor, name=name)
            store.vision.retire(scene, actor, alias)
            store.rules.retire_character(scene, actor, alias, name=name, died=True)
        notify_ws({"type": "refresh", "scene_id": "alley"})
        return {"ready": True}

    @app.post("/api/lobby/bond")
    def lobby_bond(command: LobbyBond, request: Request):
        actor = lobby_actor(request)
        try:
            lobby.add_bond(actor, command.asker, command.question, command.answer)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return {"saved": True}

    idea_writer = story_ideas.Ideas(tell)

    @app.post("/api/lobby/ideas")
    def lobby_ideas(command: LobbyIdeas, request: Request):
        """LB48: hook, secret, kişilik ve bond önerileri; oyuncunun kendi hikâyesinden, yalnız kendi ekranına."""
        actor = lobby_actor(request)
        return {"ideas": idea_writer.suggest(actor, command.story, command.about, command.field, command.seen)}

    intro_writer = intro.Writer(tell)
    how_they_met = meeting.Meeting(tell)

    def table_bonds(cast) -> list[str]:
        """Oyuncuların masaya açık yazdığı ortak geçmiş; DM karşılaşmayı buna uydurur."""
        names = {person["seat"]: person["name"] for person in cast}
        return [
            f"{names[bond['between'][1]]}, {names[bond['between'][0]]} hakkında: {bond['question']} {bond['answer']}"
            for bond in store.characters.projection(scoped_scene("alley"), "dm")["bonds"]
            if all(seat in names for seat in bond["between"])
        ]

    def intro_cast(presence) -> list[dict]:
        """DM'in açılışta tanıtacağı karakterler; hazır karakterle oturan koltuk burada yoktur."""
        present = [seat for seat in roster if seat in presence]
        return intro.people(store.rules, store.characters, scoped_scene("alley"), present)

    class LobbyStart(BaseModel):
        model_config = ConfigDict(extra="forbid")
        map: Literal["found", "open", "off"] = "found"

    @app.post("/api/lobby/start")
    def lobby_start(request: Request, body: LobbyStart | None = None):
        actor = lobby_actor(request)
        presence = joined | set(ws_clients.values())
        scene = scoped_scene("alley")
        # Konuşma masa açılmadan yazılır: ekranlar açıldığı anda DM'in sözü hazırdır.
        if actor == seat_model.HOST and lobby.phase() == "lobby" and not lobby.blocker(presence):
            if store.adventure.snapshot(scene)[0] is not None:
                seated = [seat for seat in roster if seat in presence]
                opening, cast = opening_for(scene), intro_cast(presence)
                # İki metin aynı anda yazılır ve aynı süreyi paylaşır: "Başla"da en çok bir bekleme olur.
                began, bonds = monotonic(), table_bonds(cast)
                how_they_met.prepare(opening, cast, bonds)
                words, marks = intro_writer.text(opening, cast, seated=len(seated))
                left = max(0.0, intro.WAIT_SECONDS - (monotonic() - began))
                met = how_they_met.text(opening, cast, bonds, wait=min(meeting.WAIT_SECONDS, left))
                # Tek kişilikte DM'in paragrafı nedeni zaten anlatır; aynı şey bir de özetin sonunda söylenmez.
                seeking = "" if met and len(cast) == 1 else intro.seeking(cast)
                if intro.save(store, scene, words, gathering.first_text(opening, seeking, met)):
                    store.adventure.gather(scene)
                    selves.begin(store, scene, seated, marks)
        try:
            lobby.start(actor, presence)
        except PermissionError as error:
            raise HTTPException(403, str(error)) from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        journey_map.choose(store, scoped_scene("alley"), (body or LobbyStart()).map)
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return {"phase": "playing"}

    class Introduction(BaseModel):
        """``text`` boşsa sözü geçilir. ``seat``: bağlantısı kopan arkadaşın sözü de geçilebilir."""

        model_config = ConfigDict(extra="forbid")
        text: str = Field(default="", max_length=INTRODUCTION_LIMIT)
        seat: str | None = None

    @app.post("/api/introduction")
    def introduce(command: Introduction, request: Request):
        actor = lobby_actor(request)
        seat = command.seat or actor
        if seat != actor and (command.text or seat in set(ws_clients.values())):
            raise HTTPException(403, "Bu söz onun; masadayken yalnız kendisi geçebilir.")
        try:
            selves.tell(store, scoped_scene("alley"), seat, command.text)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": "alley"})
        return {"told": bool(command.text.strip())}

    # ------------------------------------------------------------ DM screen
    def dm_actor(request: Request, *, write=False) -> str:
        """Only the DM desk credential opens the DM screen; a seat never does (DX09)."""
        actor = player_for(request)
        if actor != "dm":
            raise HTTPException(403, "Bu ekran yalnız DM'e açık.")
        if write and (not same_origin(request) or not request.headers.get("x-vaelthar-seat")):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        return actor

    def table_names():
        try:
            party = store.rules.projection(scoped_scene("alley"), "dm")["party"]
        except (KeyError, LookupError):
            party = []
        return PLAYERS | {member["id"]: member["name"] for member in party}

    # ------------------------------------------------------------ Oturum sonu anketi
    surveys = survey_log if survey_log is not None else SurveyLog(None)
    survey_run = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    def survey_scope(request):
        room = getattr(request.state, "local_room", None)
        return (room or {}).get("id") or FIXED_ROOM_KEY, scoped_scene("alley").session_id

    def story_ended():
        story, _ = store.adventure.snapshot(scoped_scene("alley"))
        return bool(story is not None and story.ending)

    @app.get("/api/survey")
    def survey_view(request: Request):
        player = player_for(request)
        room, session = survey_scope(request)
        own = None if player == "dm" else surveys.own(run=survey_run, room=room, session=session, seat=player)
        return JSONResponse(
            {
                "questions": survey_questions(),
                "come_back": SURVEY_RETURN_CHOICES,
                "ending": story_ended(),
                "can_answer": player != "dm",
                "seat": room + "/" + player,
                "answer": None
                if own is None
                else {key: own.get(key) for key in ("scores", "come_back", "favorite_moment", "note")},
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/survey")
    def survey_submit(command: SurveyAnswer, request: Request):
        player = player_for(request)
        if not same_origin(request) or not request.headers.get("x-vaelthar-seat"):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        if player == "dm":
            raise HTTPException(403, "Anketi oyuncular doldurur.")
        room, session = survey_scope(request)
        try:
            surveys.submit(
                run=survey_run,
                room=room,
                session=session,
                seat=player,
                name=table_names().get(player),
                answer=command.model_dump(),
                ending=story_ended(),
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        except OSError:
            LOG.exception("survey: kayıt yazılamadı")
            raise HTTPException(503, "Anket kaydedilemedi. Birazdan yeniden dene.") from None
        return {"saved": True}

    # ------------------------------------------------------------ Oturum kaydı
    class RecordingChoice(BaseModel):
        model_config = ConfigDict(extra="forbid")
        on: bool

    @app.get("/api/recording")
    def recording_view(request: Request):
        return JSONResponse(recorder.view(player_for(request)), headers={"Cache-Control": "no-store"})

    @app.post("/api/recording")
    def recording_choose(command: RecordingChoice, request: Request):
        player = player_for(request)
        if not same_origin(request) or not request.headers.get("x-vaelthar-seat"):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        if player == "dm":
            raise HTTPException(403, "Kaydı oyuncular açıp kapatır.")
        try:
            recorder.choose(player, command.on)
        except OSError:
            LOG.exception("transcript: seçim yazılamadı")
            raise HTTPException(503, "Seçimin kaydedilemedi. Birazdan yeniden dene.") from None
        return recorder.view(player)

    @app.get("/api/recording/mine")
    def recording_mine(request: Request):
        return JSONResponse({"story": recorder.story(player_for(request))}, headers={"Cache-Control": "no-store"})

    @app.post("/api/recording/forget")
    def recording_forget(request: Request):
        player = player_for(request)
        if player == "dm" or not same_origin(request) or not request.headers.get("x-vaelthar-seat"):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        try:
            recorder.forget(player)
        except OSError:
            LOG.exception("transcript: kayıt silinemedi")
            raise HTTPException(503, "Kayıt silinemedi. Birazdan yeniden dene.") from None
        return {"story": recorder.story(player)}

    # ------------------------------------------------------------ Oyuncu verisi: dışa aktar / sil
    class DeleteData(BaseModel):
        model_config = ConfigDict(extra="forbid")
        confirm: str = Field(max_length=60)

    def data_actor(request: Request, *, write=False) -> str:
        actor = player_for(request)
        if actor == "dm":
            raise HTTPException(403, "Bu işlem oyuncuların kendi verisi içindir.")
        if write and (not same_origin(request) or not request.headers.get("x-vaelthar-seat")):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        return actor

    def data_room(request):
        room = getattr(request.state, "local_room", None)
        return (room or {}).get("id") or FIXED_ROOM_KEY

    def data_response(data: dict, fmt: str, name: str):
        if fmt == "md":
            body, media, ext = player_data.render_markdown(data), "text/markdown; charset=utf-8", "md"
        elif fmt == "json":
            body, media, ext = json.dumps(data, ensure_ascii=False, indent=2), "application/json", "json"
        else:
            raise HTTPException(422, "Biçim json ya da md olmalı.")
        return Response(
            body,
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"', "Cache-Control": "no-store"},
        )

    @app.get("/api/me/data")
    def my_data_info(request: Request):
        actor = data_actor(request)
        room = getattr(request.state, "local_room", None)
        return JSONResponse(
            {
                "seat": actor,
                "seat_key": data_room(request) + "/" + actor,
                "label": table_names().get(actor) or PLAYERS[actor],
                "owner": actor == seat_model.HOST and room is not None and seat_registry is not None,
                "seat_phrase": player_data.SEAT_PHRASE,
                "campaign_phrase": player_data.CAMPAIGN_PHRASE,
                "out_of_scope": player_data.OUT_OF_SCOPE,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/me/export")
    def my_export(request: Request, format: str = "json"):
        actor = data_actor(request)
        data = player_data.export_seat(
            store,
            scoped_scene("alley"),
            actor,
            surveys=surveys,
            transcript=transcript,
            room=data_room(request),
            names=table_names(),
            campaign=campaign,
        )
        return data_response(data, format, f"vaelthar-{actor}-verim")

    @app.post("/api/me/delete")
    def my_delete(command: DeleteData, request: Request):
        actor = data_actor(request, write=True)
        if not player_data.phrase_ok(command.confirm, player_data.SEAT_PHRASE):
            raise HTTPException(422, f"Onay için “{player_data.SEAT_PHRASE}” yaz.")
        try:
            result = player_data.delete_seat(
                store,
                scoped_scene("alley"),
                actor,
                lobby=lobby,
                surveys=surveys,
                transcript=transcript,
                room=data_room(request),
                campaign=campaign,
            )
        except player_data.DeleteRefused as error:
            raise HTTPException(error.status, str(error)) from None
        notify_ws({"type": "lobby", "scene_id": "alley"})
        notify_ws({"type": "refresh", "scene_id": "alley"})
        return result

    def owner_actor(request: Request, *, write=False) -> str:
        actor = data_actor(request, write=write)
        if actor != seat_model.HOST:
            raise HTTPException(403, "Kampanyayı yalnız masa sahibi dışa aktarır ve siler.")
        return actor

    @app.get("/api/campaign/export")
    def campaign_export(request: Request, format: str = "json"):
        actor = owner_actor(request)
        data = player_data.export_campaign(
            store,
            scoped_scene("alley"),
            actor,
            room=data_room(request),
            names=table_names(),
            campaign=campaign,
            surveys=surveys,
            transcript=transcript,
        )
        return data_response(data, format, "vaelthar-kampanya")

    @app.post("/api/campaign/delete")
    def campaign_delete(command: DeleteData, request: Request):
        owner_actor(request, write=True)
        room = getattr(request.state, "local_room", None)
        if room is None or seat_registry is None:
            raise HTTPException(409, "Sabit masanın kampanyası bu ekrandan silinmez; veritabanı dosyası sahibindedir.")
        if not player_data.phrase_ok(command.confirm, player_data.CAMPAIGN_PHRASE):
            raise HTTPException(422, f"Onay için “{player_data.CAMPAIGN_PHRASE}” yaz.")
        try:
            result = player_data.delete_campaign(
                store,
                scoped_scene("alley"),
                room_key=room["id"],
                rooms=seat_registry,
                room_id=room["id"],
                surveys=surveys,
                transcript=transcript,
            )
        except player_data.DeleteRefused as error:
            raise HTTPException(error.status, str(error)) from None
        notify_ws({"type": "campaign_deleted", "scene_id": "alley"})
        return result

    @app.get("/api/dm/survey")
    def dm_survey(request: Request):
        dm_actor(request)
        room, session = survey_scope(request)
        # Yalnız özet: kim ne puan verdi DM ekranına gelmez.
        return JSONResponse(
            summarize_survey(surveys.latest(run=survey_run, room=room, session=session)),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/dm/session-zero")
    def dm_session_zero(request: Request):
        dm_actor(request)
        room = getattr(request.state, "local_room", None)
        presence = joined | set(ws_clients.values())
        taken = seat_registry.members(room["id"]) if room and seat_registry is not None else set(joined)
        return JSONResponse(
            lobby.dm_board(taken=taken, present=presence, names=table_names()), headers={"Cache-Control": "no-store"}
        )

    @app.get("/api/dm/reference")
    def dm_reference(request: Request):
        """DM kural başvurusu (SRD 5.2.1 özeti). Yalnız DM kimliği; oyuncu görünümüne hiçbir şey girmez."""
        dm_actor(request)
        return JSONResponse(srd_reference.reference(), headers={"Cache-Control": "no-store"})

    @app.post("/api/dm/clock")
    def dm_clock(command: DmClock, request: Request):
        dm_actor(request, write=True)
        try:
            filled = lobby.set_clock(command.seat, command.op, name=command.name, detail=command.detail)
        except PermissionError:
            raise HTTPException(422, "Bu masada böyle bir koltuk yok.") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        # Content-free frame: the seat re-reads its own view (name + slices only).
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return {"seat": command.seat, "op": command.op, "filled": filled}

    def session_closed():
        story, _ = store.adventure.snapshot(scoped_scene("alley"))
        return story is not None and bool(story.ending)

    @app.post("/api/downtime")
    def downtime(command: Downtime, request: Request):
        actor = lobby_actor(request)
        if not breathing(scoped_scene("alley"), actor):
            raise HTTPException(409, DEAD_NOTE)
        if not session_closed():
            raise HTTPException(409, "Oturum arası etkinliği macera bitince açılır.")
        try:
            # K31: fixed difficulty, never shown; only the outcome reaches the player.
            result = downtime_rules.resolve(
                store,
                scoped_scene("alley"),
                actor,
                command.activity,
                store._roll_d20(),
                npc=command.npc,
                campaign=campaign,
            )
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        notify_ws({"type": "lobby", "scene_id": "alley"})
        return result

    @app.get("/api/seat-live")
    def seat_live(request: Request):
        # A refused upgrade may reach a browser as 1006. Reveal only its own seat.
        player = player_for(request)
        room = getattr(request.state, "local_room", None)
        return {"occupied": seat_model.occupied(room["id"] if room else FIXED_ROOM_KEY, player)}

    @app.post("/api/journal")
    def journal(request: Request, command: JournalCommand):
        actor = player_for(request)
        if not same_origin(request) or not request.headers.get("x-vaelthar-seat"):
            raise HTTPException(403, "Bu masada oturum açmalısın.")
        if (actor == "dm") != (command.panel == "dm"):
            raise HTTPException(403, "Bu deftere erişimin yok.")
        try:
            if command.op == "create":
                campaign.create(actor, command.fields)
            elif command.op != "read":
                campaign.manage(actor, command.version, command.op, command.key, command.value)
            return campaign.projection(actor)
        except PermissionError:
            raise HTTPException(403, "Yetkin yok.") from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None

    @app.post("/api/join")
    def join(command: Join, request: Request, response: Response):
        player = invite_players.get(command.code)
        if player is None:
            # A code that is not one of *this table's* seats resolves to nothing at
            # all: another room's code, a fifth seat, a guess.
            raise HTTPException(401, "Oda kodu geçersiz.")
        if busy_seat(player, request):
            raise HTTPException(409, "Bu koltuk şu anda bağlı. Önce o cihazdan ayrıl.")
        joined.add(player)
        response.set_cookie(COOKIE, tokens[player], httponly=True, samesite="strict", secure=lan_ip is not None)
        response.delete_cookie(ROOM_COOKIE)
        return {"player": player, "label": PLAYERS[player]}

    @app.post("/api/leave")
    def leave(request: Request, response: Response):
        """Release this seat: no presence, no live socket, no repeated greeting.

        The room code stays valid for a later re-join (that is what makes a dropped
        phone recoverable), but the seat is marked empty again so the table sees
        who is actually sitting there.
        """
        player = player_for(request)
        joined.discard(player)
        lobby.leave(player)
        room = getattr(request.state, "local_room", None)
        if player != "dm":
            # LB30: whoever leaves also leaves the running fight, or their turn never ends.
            freed = room is not None and seat_registry is not None and player != seat_model.HOST
            store.rules.withdraw(
                scoped_scene("alley"), {player: table_names().get(player, PLAYERS[player])}, keep_last=not freed
            )
        if room and seat_registry is not None:
            # An explicit leave frees the chair for the next person with the room code,
            # who must not find the previous holder's secret or notes in it.
            if player != seat_model.HOST:
                recorder.leave(player)
                # LB29: memory follows the character. Before play the sheet goes with
                # the player; after it the sheet stays in the story under the departed
                # character's retired id, and the next holder creates their own.
                playing = lobby.phase() != "lobby"
                # The departed character's name, so NPCs remember them by it (LB30).
                name = table_names().get(player)
                alias = lobby.forget(player, name=None if name == PLAYERS.get(player) else name)
                if alias:
                    store.vision.retire(scoped_scene("alley"), player, alias)
                if not playing:
                    store.rules.forget_character(scoped_scene("alley"), player)
                elif alias:
                    store.rules.retire_character(
                        scoped_scene("alley"), player, alias, name=None if name == PLAYERS.get(player) else name
                    )
            seat_registry.release(room["id"], player)
        notify_ws({"type": "seats", "scene_id": "alley"})
        response.delete_cookie(COOKIE)
        response.delete_cookie(ROOM_COOKIE)
        return {"left": player, "label": PLAYERS[player]}

    @app.get("/api/state")
    def state(request: Request, background: BackgroundTasks):
        """The table as this seat may see it; an unchanged table answers with an empty 304."""
        with store.snapshot():
            body = json.dumps(
                jsonable_encoder(table_state(request, background)), ensure_ascii=False, separators=(",", ":")
            ).encode()
        tag = f'"{sha256(body).hexdigest()[:24]}"'
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers={"ETag": tag})
        return Response(body, media_type="application/json", headers={"ETag": tag})

    def table_state(request: Request, background: BackgroundTasks) -> dict:
        player = player_for(request)
        # Loading the table is what "sitting at it" means: the seat is present from
        # the first state read until it explicitly leaves.
        joined.add(player)
        if getattr(request.state, "local_room", None) and seat_registry is not None:
            # Repairs fights saved with an empty chair in the order. Only here: a room's
            # members survive a restart, a fixed table's ``joined`` does not.
            alley = scoped_scene("alley")
            if empty := store.rules.empty_fighters(alley, held_seats(request)):
                store.rules.withdraw(alley, {seat: PLAYERS[seat] for seat in empty})
                notify_ws({"type": "refresh", "scene_id": "alley"})
        if player != "dm":
            background.add_task(retell, scoped_scene("alley"), player)
        scenes = []
        presence = joined | set(ws_clients.values())
        for scene_id, title in SCENES.items():
            if not scene_audience(scene_id) or (player != "dm" and player not in scene_audience(scene_id)):
                continue
            try:
                scene = scoped_scene(scene_id)
                view = {"hp": None, "events": [], "can_attack": False} if player == "dm" else store.view(scene, player)
                stored = [describe_message(message) for message in store.table_messages(scene, player)]
                # Two streams, two surfaces: the story box only ever sees in-fiction
                # messages, and off-table lines go to their own panel.
                view["messages"] = [message for message in stored if message.get("channel") != "table"]
                spoken_intro = intro.told(store, scene) if scene_id == "alley" else None
                view["ooc"] = [
                    message
                    for message in stored
                    if message.get("channel") == "table" and message["id"] != (spoken_intro or {}).get("id")
                ]
            except PermissionError:
                continue
            projection = {
                "id": scene_id,
                "title": opening_for(scene)["title"] if scene_id == "alley" else title,
                "has_dialogue": can_use_darius_dialogue(scene, view["events"]),
                **view,
            }
            narration = next((message for message in reversed(view["messages"]) if message["author"] == "dm"), None)
            if narration:
                names = {
                    entity.card or entity.id: entity.name
                    for entity in scene_entities(scene, False, visitors=possible_guests(scene))
                }
                projection["narration_speakers"] = list(
                    dict.fromkeys(names.get(actor, "DM") for actor, *_ in voice_segments(narration["text"], scene))
                )
                # Mahsur kişinin ses kartı yoktur; adı metinde geçince ekranda o da adıyla durur.
                trapped = Entity("stranded", stranded_for(scene)["name"], (), "", "") if scene_id == "alley" else None
                if trapped:
                    names[trapped.id] = trapped.name
                # Konuşma sütununda repliğin üstünde duran isimler: son DM satırları, yalnız kişilerin sözleri.
                projection["voices"] = {
                    message["id"]: [
                        {
                            "name": names[actor],
                            "text": line,
                            "art": f"npc-{actor}.jpg" if f"npc-{actor}.jpg" in NPC_ART_FILES else None,
                        }
                        for actor, line, *_ in voice_segments(
                            message["text"], scene, others=(trapped,) if trapped else ()
                        )
                        if actor in names
                    ]
                    for message in [message for message in view["messages"] if message["author"] == "dm"][-8:]
                }
                # Cevabın ardından gelen gelişme ayrı satırdır; ekran da ses de ikisini art arda verir.
                projection["narration_parts"] = {
                    message["id"]: len(voice_parts(scene, message["id"], message["text"]))
                    for message in [message for message in view["messages"] if message["author"] == "dm"][-3:]
                }
            projection["voice_floor"] = voice_floor.get((scene_id, player))
            if decide is not None:
                projection["can_attack"] = player != "dm" and store.attack_approved(scene, player)
            chapter = store.chapters.status(scene)
            projection["target_fallen"] = projection.pop("hp") == 0 and not chapter
            projection["events"] = [public_outcome(event) for event in projection["events"]]
            story, pending = store.adventure.snapshot(scene, player)
            if story is not None:
                projection["adventure"] = story.public(opening_for(scene))
                if chapter:
                    projection.update({key: chapter[key] for key in ("title", "place", "land", "art")})
                    projection["adventure"]["message"] = chapter["message"]
                projection["adventure"]["world_minute"] = store.world.minute(scene)
                if waiting := gathering.view(scene, story):
                    projection.update(waiting)
                if pending:
                    projection["adventure"]["check_action"] = pending["action_id"]
                    projection["adventure"]["confirm"] = pending.get("confirm", False)
                if story.ending:
                    projection["can_attack"] = False
            if scene_id == "alley":
                told = [message["text"] for message in view["messages"] if message["author"] == "dm"]
                own_lines = store.vision.own_lines(scene, player)
                for message in view["messages"]:
                    if message["id"] in own_lines:
                        message["own"] = True
                projection["vision"] = store.vision.screen(scene, player, told)
                # Resmi olan yere geçildiyse sahnenin resmi onunla değişir; hayal gücü ekranı kendi resmini taşır.
                projection["shot"] = (
                    None
                    if projection["vision"]
                    else scene_shots.shot(
                        view["messages"],
                        (chapter or {}).get("land") or opening_for(scene)["region"],
                        scene_shots.arrivals(store, scene),
                        "" if chapter else opening_id(scene),
                    )
                )
                journey = store.chapters.state(scene)
                # Açılış konuşmasında anılan yer de duyulmuş sayılır; konuşma sohbet kanalında durur.
                told = [message["text"] for message in stored if message["id"] == (spoken_intro or {}).get("id")] + told
                projection["map"] = journey_map.projection(
                    scene,
                    journey,
                    store.goods.map_carried(scene),
                    told,
                    store.interludes.trail(scene, player),
                )
                projection["known"] = journey_map.known(scene, journey, told)
                # Haritası olmayan masada düğmesi de yok: bütün kıta, gidilmemiş yerleri de anlatırdı.
                projection["map_off"] = projection["map"] is None
                projection["faces"] = speaking_faces.projection(
                    store, scene, player, view["messages"], NPC_ART_FILES.__contains__
                )
                projection["rules"] = store.rules.projection(scene, player)
                projection["rolls"] = roll_keys(scene, player, projection)
                if story is not None and (story.waiting or story.gathered):
                    first = next((message for message in view["messages"] if message["author"] == "dm"), None)
                    projection["gathering"] = gathering.projection(scene, first, live=story.waiting)
                if spoken_intro:
                    projection["intro"] = intro.projection(spoken_intro, projection["rules"]["party"])
                    projection["selves"] = selves.projection(
                        store, scene, projection["rules"]["party"], set(ws_clients.values()), PLAYERS, player
                    )
                projection["rules"]["foe_art"] = foe_art(scene, projection["rules"]["foe"])
                if player != "dm":
                    projection["goods"] = store.goods.projection(scene, player)
                    # İç ses yalnız sahibinin yanıtına girer; öteki koltuğa varlığı bile gitmez.
                    projection["whispers"] = heard_by(store, scene, player, view["messages"])
                projection["rules"]["stalled"] = stalled_turn(request, player, projection["rules"])
            scenes.append(projection)
        with proposal_lock:
            if len(stalls) == 3:
                for view in scenes:
                    if view["id"] == "alley":
                        view["initiative"] = pacing_hint(
                            scoped_scene("alley"), store.adventure.snapshot(scoped_scene("alley"))[0]
                        )
        shared = next((view["rules"]["party"] for view in scenes if view["id"] == "alley"), ())
        names = PLAYERS | {member["id"]: member["name"] for member in shared}
        for member in shared:
            # The HUD draws one card per seat: which portrait it uses and whether
            # anybody is sitting there yet is server data, not a client guess.
            member["art"] = seat_model.art(member["id"])
            member["present"] = member["id"] in presence
        faces = {member["id"]: member["portrait"] for member in shared}
        for view in scenes:
            for message in view["messages"]:
                message["speaker"] = names[message["author"]]
            for message in view["ooc"]:
                message["speaker"] = names[message["author"]]
        room = getattr(request.state, "local_room", None)
        room_key = (room or {}).get("id") or FIXED_ROOM_KEY
        live = {seat for seat in roster if seat_model.occupied(room_key, seat)} | set(ws_clients.values())
        taken = seat_registry.members(room["id"]) if room and seat_registry is not None else set(joined)
        result = {
            "player": player,
            "label": names[player],
            "scenes": scenes,
            "ai_dm": decide is not None,
            "state_version": store.state_version(),
            "opening": public_opening(scoped_scene("alley")),
            "lobby": lobby.view(
                player, taken=taken, present=presence, connected=live, names=names, downtime_open=session_closed()
            ),
            "seats": [
                {
                    "id": seat,
                    "label": PLAYERS[seat],
                    "art": seat_model.art(seat),
                    "present": seat in presence,
                    "connected": seat in live,
                    "you": seat == player,
                }
                for seat in roster
            ],
            "capacity": {"seats": len(roster), "max": seat_model.MAX_SEATS, "joined": len(presence)},
        }
        for seat in result["lobby"]["seats"]:
            seat["portrait"] = faces.get(seat["id"])
        if room:
            result["local_room"] = room
            # Tek kişilik masada da boş bir ikinci koltuk durur; arkadaş oturunca masa artık tek kişilik değildir.
            result["solo"] = seat_registry is not None and len(taken) < 2 and seat_registry.world(room["id"])[1] == 1
            # Hayal gücü ekranında hazır hamle listesi görev listesine dönerdi: oyuncu kendi sözüyle oynar.
            alley = scoped_scene("alley")
            waiting = gathering.view(alley, store.adventure.snapshot(alley)[0])
            result["local_moves"] = [] if vision_of(alley) or waiting else list(local_moves(alley))
        return result

    def skill_reasons(faces):
        # Yalnız görülen kişiler ve duyulan konuşma. Tuzak, yalan, NPC sırrı okunmaz.
        if not any(not person["down"] for person in faces["people"]):
            return dict.fromkeys(moves.FACING, "Şu an karşında konuşabileceğin biri yok.")
        if faces["lines"]:
            return {"stealth": "Konuşma sürüyor. Gizlenmek için nasıl uzaklaştığını anlat."}
        return {}

    def roll_keys(scene, player, view) -> list[dict]:
        """Oyuncunun şimdi isteyebileceği zarlar (moves.rolls); bekleyen zar ya da başkasının sırası varsa boş."""
        rollable = view["rules"].pop("rollable")
        story, pending = store.adventure.snapshot(scene, player)
        if player == "dm" or rollable is None or story is None or pending or decide is None:
            return []
        bonuses, tired = rollable
        # Yeni girilen yeri taramak yeni bir denemedir.
        tired = {key for key in tired if store.vision.frame(scene, player, key) is None}
        facing = any(not person["down"] for person in view["faces"]["people"])
        if view["rules"]["combat"]:
            return moves.rolls(bonuses, tired, facing=facing)
        view["rules"]["skill_reasons"] = skill_reasons(view["faces"])
        return moves.rolls(bonuses, tired, facing=True)

    def can_use_darius_dialogue(scene, events):
        return (
            has_darius_dialogue(scene, events)
            and store.npc_can_speak(scene, "companion_darius")
            and campaign.can_speak(scene, "companion_darius")
        )

    def visible_scene(scene_id: str, player: str) -> tuple[Scene, dict]:
        scene = scoped_scene(scene_id)
        try:
            return scene, store.view(scene, player)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None

    def roll(scene: Scene, player: str, key: str):
        try:
            said = [line["text"] for line in store.table_messages(scene, player) if line["author"] == player]
            spare = not (said and wants_blood(said[-1]))
            return store.attack(scene, player, key, require_approval=decide is not None, spare=spare)
        except ApprovalRequired:
            raise HTTPException(409, "Önce hamleni masaya bildir ve DM’nin yanıtını bekle.") from None
        except PermissionError:
            raise HTTPException(403, "Zarı yalnız sırası gelen oyuncu atabilir.") from None
        except ValueError:
            raise HTTPException(409, "Bu sahnede saldırı artık geçerli değil.") from None

    def roll_from_speech(scene: Scene, player: str, key: str):
        return {"kind": "rolled", "event": public_outcome(roll(scene, player, key))}

    @app.post("/api/scenes/{scene_id}/memory")
    def remember(scene_id: str, command: MemoryInput, request: Request, background: BackgroundTasks):
        if player_for(request) != "dm":
            raise HTTPException(403, "Bu kayıt DM yetkisi gerektiriyor.")
        if command.request_key.startswith(
            ("internal-adventure:", "internal-relation:", "internal-world:", "internal-chapter:", "internal-captive:")
        ):
            raise HTTPException(422, "Bu kayıt anahtarı maceraya ayrılmış.")
        if not known_scene(scene_id):
            raise HTTPException(404, "Sahne bulunamadı.")
        if command.audience is not None and not set(command.audience) <= set(roster):
            raise HTTPException(422, "Geçersiz kayıt kapsamı.")
        try:
            campaign.check_public(command.content)
            if relation := command.relationship:
                scene = scoped_scene(scene_id)
                if (
                    command.kind != "fact"
                    or command.level != 3
                    or command.world_shared
                    or not command.audience
                    or relation.npc_id
                    not in store.combat_status(scene, relation.player_id, audience=(relation.player_id,))
                ):
                    raise ValueError("Invalid relationship scope")
                record_id = store.memory.relationship(
                    scene,
                    command.request_key,
                    relation.npc_id,
                    relation.player_id,
                    relation.change,
                    command.content,
                    audience=tuple(command.audience),
                )
                background.add_task(index_memory)
                return {"id": record_id}
            record_id = store.memory.remember(
                scoped_scene(scene_id),
                command.request_key,
                level=command.level,
                kind=command.kind,
                content=command.content,
                subjects=tuple(EntityRef(ref.kind, ref.id) for ref in command.subjects),
                audience=None if command.audience is None else tuple(command.audience),
                known_by=None if command.known_by is None else tuple(command.known_by),
                canon_key=command.canon_key,
                event_key=command.event_key,
                world_shared=command.world_shared,
            )
        except (PermissionError, ValueError):
            raise HTTPException(422, "Bu hafıza kaydı geçersiz veya mevcut kanonla çakışıyor.") from None
        background.add_task(index_memory)
        return {"id": record_id}

    @app.get("/api/scenes/{scene_id}/memory")
    def recall(scene_id: str, request: Request, q: Annotated[str, Field(max_length=300)] = ""):
        player = player_for(request)
        if not known_scene(scene_id):
            raise HTTPException(404, "Sahne bulunamadı.")
        scene = scoped_scene(scene_id)
        if player != "dm":
            visible_scene(scene_id, player)
        records = store.memory.retrieve(scene, q, viewers=(player,), local_dm=player == "dm")
        return [
            {
                "id": record.id,
                "session_id": record.session_id,
                "scene_id": record.scene_id,
                "recorded_ns": record.recorded_ns,
                **record.context(),
            }
            for record in records
        ]

    @app.post("/api/scenes/{scene_id}/table")
    def table_message(scene_id: str, command: Said, request: Request, background: BackgroundTasks):
        player = player_for(request)
        text = command.text.strip()
        if not text:
            raise HTTPException(422, "Masa mesajı boş olamaz.")
        if joint_turn.stops_dm(text) and scene_id in SCENES:
            dm_queue.heard(player)
            visible_scene(scene_id, player)
            hush(scene_id, player, alone=bool(command.dm_only))
            return {"kind": "stopped", "message": "DM sustu."}
        floor, covered = None, False
        try:
            scene = scoped_scene(scene_id)
            try:
                campaign.check_public(text, *command.alternatives)
            except ValueError:
                raise HTTPException(409, "Bu anlatım masaya açık değil.") from None
            if command.request_key.startswith(
                (
                    "internal-turn:",
                    "internal-adventure:",
                    "internal-rules:",
                    "internal-ooc:",
                    "internal-chapter:",
                    "internal-recap:",
                )
            ):
                raise HTTPException(422, "Bir şey ters gitti. Sayfayı yenileyip yeniden dene.")
            managed = getattr(request.state, "local_room", None) is not None
            if command.local and (
                not managed or scene_id != "alley" or command.spoken or text not in local_moves(scoped_scene(scene_id))
            ):
                raise HTTPException(422, "Bu girdi yerel macera hamlesi olarak kullanılamaz.")
            in_game = player != "dm" and scene_id == "alley" and command.channel == "character" and not OOC.search(text)
            dm_only = player != "dm" and store.dm_only(scene, player, command.request_key, command.dm_only)

            # Masaya yazılmayan söz de aynı anahtarla sonradan teyide dönüşemez.
            def ignore(reason):
                with turn_lock:
                    return store.ignored_message(scene, player, command.request_key, reason)

            with turn_lock:
                if previous := store.ignored_message(scene, player, command.request_key):
                    return previous
            short_answer = False
            if command.spoken and in_game and words(text).removesuffix(" simdi") in SHORT_ANSWERS:
                story = store.adventure.snapshot(scene)[0]
                short_answer = (
                    story is not None
                    and (player in story.pending_vows or store.chapters.invited(scene, player))
                    or just_asked(scene, player)
                )
            if (
                command.spoken
                and not short_answer
                and (
                    words(text) in QUIET
                    or is_hallucination(text)
                    or words(text).replace(" ", "") in {"haha", "hahaha", "hehe", "hehehe"}
                )
            ):
                return ignore("Konuşma algılanmadı; bu söz masaya gönderilmedi.")
            chatting, to_dm = False, False
            if in_game:
                # Ekranda duyulan söz aynen kalır; DM ve kurallar toparlanmış hâline bakar.
                around = store.chapters.entities(scene, player=player)
                heard = addressing.cleaned(text, around) or text if command.spoken else text
                if command.spoken and not short_answer:
                    if addressing.filler(text) or asked_again(scene, player) and addressing.garbled(text, around):
                        # Oyuncu daha düşünüyor ya da DM az önce sordu: sıra harcanmaz.
                        return ignore("Dinliyorum, devam et.")
                    room = getattr(request.state, "local_room", None)
                    seats = seat_registry.members(room["id"]) if room and seat_registry is not None else set()
                    chatting = addressing.whom(text, seats=seats - {player}, entities=around) == addressing.TABLE
                mine = own_past.record((store.characters.projection(scene, player) or {}).get("own"))
                if command.spoken and not chatting:
                    chatting = beside(scene, player, text, around, (mine or {}).get("lines", ()))
                to_dm = own_past.asks(heard, mine) or addressing.to_dm(heard) and not MINE.search(words(heard))
            else:
                heard = text
            attempt = requested = None
            supplied = command.roll_target is not None or command.roll_goal is not None
            table_roll = command.channel == "table" and player != "dm" and scene_id == "alley"
            roll_text = (OOC_PREFIX.sub("", text).strip() or text) if table_roll else heard
            if supplied or (in_game or table_roll) and (only_roll(roll_text) or bare_skill(roll_text)):
                wanted = detect_roll(roll_text)
                if supplied and (not in_game or not only_roll(heard) or not wanted or not wanted.skill):
                    return ignore("Zar için bir beceri, hedef ve amaç gerekli.")
                if wanted and wanted.skill and not store.rules.fight_running(scene, player):
                    target = " ".join((command.roll_target or "").split())
                    goal = " ".join((command.roll_goal or "").split())
                    if not words(target) or not words(goal):
                        return ignore("Kime ya da neye, ne yapmak için zar atmak istiyorsun?")
                    campaign.check_public(target, goal)
                    requested = wanted
                    messages = [m for m in store.table_messages(scene, player) if m["channel"] == "character"]
                    faces = speaking_faces.projection(store, scene, player, messages, NPC_ART_FILES.__contains__)
                    if reason := skill_reasons(faces).get(wanted.skill):
                        return ignore(reason)
                    if wanted.skill in moves.FACING:
                        members = store.rules.projection(scene, player)["party"]
                        if any(words(target) in (words(m["name"]), m["id"]) for m in members):
                            return ignore("Diğer oyuncunun kararını zar vermez. Ona doğrudan sorabilirsin.")
                    if store.rules.pending_check(scene, player):
                        return ignore("Önce bekleyen zarını sonuçlandır.")
                    attempt = sha256(f"{words(target)}|{words(goal)}".encode()).hexdigest()
                    if store.rules.failed_attempt(scene, player, attempt):
                        return ignore("Bunu zaten denedin. Yeni bir gerekçe, teklif ya da kanıt anlat.")
                    heard = text = f"{target} — {goal} ({moves.SKILLS[wanted.skill][0]})"
                    chatting = False
            # Düğmeyle yalnız DM'e söylenen söz, arkadaşla sohbet sayılmaz.
            chatting = chatting and not dm_only
            private = (
                dm_only
                or player != "dm"
                and store.is_private(
                    scene, player, command.request_key, text, heard, *(command.alternatives if command.spoken else ())
                )
            )
            if command.channel == "table" or chatting:
                # Off-table lines (spoken or typed) are their own channel: stored with
                # channel="table", never fed to the DM as an in-fiction instruction and
                # never written into the story narration box. The old code only caught
                # the *spoken* case and relied on a client-side "OOC " text prefix for
                # typed lines, so a spoken off-table remark became ordinary table talk
                # and the DM answered it in character.
                said = OOC_PREFIX.sub("", text).strip() or text
                with turn_lock:
                    entry = store.post_table_message(
                        scene,
                        player,
                        command.request_key,
                        said,
                        channel="table",
                        private=private,
                        dm_only=dm_only,
                    )
                    if player != "dm" and scene_id == "alley":
                        store.chapters.reconsider(scene, player, entry["id"], text)
                payload = {**told_as(entry, dm_only), "outside": True}
                if player != "dm" and scene_id == "alley" and not chatting:
                    with store.answering(scene, player, entry["id"]):
                        roll_note = player_roll(scene, player, entry["id"], said, command)
                    if roll_note:
                        payload["roll_note"] = roll_note
                    elif detect_roll(said) is None or not detect_roll(said).explicit:
                        reply = ooc_reply(scene, scene_id, player, entry, said, command, request, private=private)
                        if reply:
                            payload["dm_note"] = reply
                notify_ws({"type": "refresh", "scene_id": scene_id})
                return payload
            if player != "dm" and not OOC.search(text) and not breathing(scene, player):
                return ignore(DEAD_NOTE)
            # The turn lock only guards short state reads and atomic writes. The DM
            # decision is a blocking model call (12-35 s); holding the lock across it
            # stalled every other turn, roll and combat request in the room.
            with turn_lock:
                entry = store.post_table_message(
                    scene,
                    player,
                    command.request_key,
                    text,
                    private=private,
                    dm_only=dm_only,
                    manual=campaign.manual if player == "dm" else None,
                    revoke_attack=decide is not None and player != "dm" and not OOC.search(text),
                )
                answered = (
                    decide is None or player == "dm" or bool(OOC.search(text)) or store.answered(scene, entry["id"])
                )
                if player != "dm" and scene_id == "alley":
                    store.chapters.reconsider(scene, player, entry["id"], text)
            roll_note, ruling, hunted = None, False, False
            if player != "dm" and scene_id == "alley":
                recap.touch(store, scene)
                held = False
                if not (requested or answered or to_dm or OOC.search(text)):
                    with store.answering(scene, player, entry["id"]):
                        held = hall_moment(scene, player, entry["id"], heard)
                if held:
                    notify_ws({"type": "refresh", "scene_id": scene_id})
                    return told_as(entry, dm_only)
                # Kural katmanı: oyuncu zarı açıkça istediyse kontrol DM'i beklemeden açılır,
                # pencere hemen belirir. Sonucu yine yalnız motor belirler (resolve_check).
                # Eşya kaydı zardan önce: kontrolün hangi mala ya da kişiye bakacağını o belirler.
                with turn_lock:
                    if not OOC.search(text) and not to_dm:
                        store.deeds.turn(scene, player, entry["id"], heard)
                    goods = store.goods.turn(scene, player, entry["id"], heard)
                with store.answering(scene, player, entry["id"]):
                    asked = None if requested else player_roll(scene, player, entry["id"], heard, command)
                roll_note = None if requested else asked or goods.note
                ruling = bool(requested or roll_note or goods.check)
                if not (answered or roll_note) and only_roll(heard) and narrates(scene):
                    # Yalnız zar istendi: zar hemen önüne gelir, DM sonucu zardan sonra anlatır.
                    answered = (store.rules.pending_check(scene, player) or {}).get("auto") == "player"
                wanted = detect_roll(heard)
                if not requested and goods.check and not to_dm and not (wanted and wanted.explicit):
                    with store.answering(scene, player, entry["id"]):
                        asked = auto_offer(scene, player, goods.check, entry["id"], dc=PLAYER_DC, origin="player")
                    roll_note = asked or roll_note
                if not requested and not OOC.search(text) and not to_dm and not answered:
                    with store.answering(scene, player, entry["id"]):
                        story_note, handled = story_flow(scene, scene_id, player, entry, heard, request, background)
                    roll_note = story_note or roll_note
                    answered = answered or handled
                # Savaş hamlesi de DM'i beklemez: inisiyatif ve zar hemen gelir, DM sonucu sonra anlatır.
                if not requested and not OOC.search(text) and not to_dm and not answered:
                    with store.answering(scene, player, entry["id"]):
                        combat_note, handled = combat_flow(
                            scene, scene_id, player, entry["id"], heard, command, request, background
                        )
                    roll_note = combat_note or roll_note
                    answered = answered or handled
                # "Etrafımızda canavar var mı?": belirsiz bir şey aranıyor, zar oyuncunun önüne gelir.
                if not (requested or answered or to_dm or roll_note or OOC.search(text)) and hunts(
                    scene, player, heard
                ):
                    with store.answering(scene, player, entry["id"]):
                        roll_note = auto_offer(scene, player, "perception", entry["id"], dc=PLAYER_DC, origin="player")
                    ruling, hunted = True, roll_note is None
            note = None
            if not answered:
                # Fısıltı sırayı bekler ama başka bir sözle aynı yanıtta birleşmez.
                group = (
                    {}
                    if private
                    else said_together(scene, player, entry["id"], heard, command, ruling or to_dm or bool(roll_note))
                )
                floor = dm_queue.take(
                    speaking_near(scene, player),
                    entry["id"],
                    on_wait=lambda: notify_ws({"type": "dm_queue", "scene_id": scene_id, "player": player}),
                    on_hold=lambda: notify_ws({"type": "dm_listens", "scene_id": scene_id, "player": player}),
                    **group,
                )
                # Aynı söz yeniden gönderildiyse cevabı biz beklerken yazılmış olabilir.
                answered = store.answered(scene, entry["id"])
            if not answered:
                if player != "dm" and scene_id == "alley" and not (command.local or to_dm or hunted or requested):
                    with turn_lock:  # DM'in araya giren zarı, modelden önce atılır ve saklanır
                        store.interludes.prepare(scene, player, entry["id"], heard)
                try:
                    turn = build_turn(
                        store,
                        scene,
                        player,
                        heard,
                        spoken=command.spoken,
                        alternatives=tuple(command.alternatives),
                        current_message_id=entry["id"],
                        v4_public_context=v4_public_context(store, scene),
                        table_safety=lobby.safety(),
                        together=floor.joined,
                        private=private,
                    )
                    if requested:
                        turn = replace(turn, roll_request=replace(requested, explicit=False))
                    intent = turn.intent
                    alternates = (resolve(option, turn.entities()) for option in command.alternatives)
                    unclear_attack = (
                        command.spoken
                        and not turn.combat  # sıra başladıysa hedefi savaş paneli belirler
                        and intent.attack
                        and any(
                            option.attack != intent.attack or option.target_id != intent.target_id
                            for option in alternates
                        )
                    )
                    if unclear_attack:
                        decision = Decision("Saldırmak istediğini duydum. Kimi hedefliyorsun?")
                    elif campaign.reserved(turn):
                        decision = Decision("Bu hamle için açık bir beyan gerekiyor.")
                    elif requested and decide in (local_dm, local_adventure_dm):
                        decision = Decision(
                            plot.roll_line(turn.recent_dialogue, entry["id"]), check=(requested.skill, "medium")
                        )
                    elif hunted:
                        # Cevabı zar verecek: model çağrılmaz, oyuncu beklemez ve sonuç zardan önce sezilmez.
                        decision = Decision(plot.roll_line(turn.recent_dialogue, entry["id"]))
                    else:

                        def provider_retry(attempt, attempts, delay, status):
                            # Only the speaker's screen shows it; the rest of the table
                            # just sees the turn arrive a few seconds later.
                            notify_ws(
                                {
                                    "type": "dm_retry",
                                    "scene_id": scene_id,
                                    "player": player,
                                    "attempt": attempt,
                                    "attempts": attempts,
                                    "delay": round(delay, 1),
                                    "status": status,
                                }
                            )

                        def provider_used(provider, model, skipped):
                            # Which free provider wrote this turn goes to the event log
                            # (PLAYTEST_LOGS) only; the table never sees it.
                            LOG.info(
                                "dm_provider: %s model=%s skipped=%s scene=%s message=%s",
                                provider,
                                model,
                                ",".join(skipped) or "-",
                                scene_id,
                                entry["id"],
                            )
                            if hasattr(request.state, "playtest"):
                                request.state.playtest.update(
                                    dm_provider=provider, dm_model=model, dm_skipped=list(skipped)
                                )

                        listening = PROVIDER_RETRY_LISTENER.set(provider_retry)
                        used = PROVIDER_USED_LISTENER.set(provider_used)
                        asked = monotonic()
                        try:
                            decision = (local_adventure_dm if command.local else decide)(turn)
                        except ModelUnavailable:
                            raise
                        except Exception as error:
                            # Koddaki beklenmedik hata masayı durdurmaz: sağlayıcı susmuş gibi sürer, izi kayda düşer.
                            LOG.exception("dm_turn_crashed: scene=%s message=%s", scene_id, entry["id"])
                            raise ModelUnavailable("DM turn crashed") from error
                        finally:
                            PROVIDER_USED_LISTENER.reset(used)
                            PROVIDER_RETRY_LISTENER.reset(listening)
                except InvalidDMResponse:
                    if not managed:
                        raise HTTPException(
                            503, "DM geçerli bir yanıt veremedi. Aynı hamleyi yeniden gönderebilirsin."
                        ) from None
                    decision = Decision("DM'in cevabı anlaşılmadı. Aynı şeyi başka sözlerle yeniden söyler misin?")
                except ModelUnavailable as error:
                    # Every attempt was discarded as an invalid turn; the player's own
                    # line is stored, so re-sending the same request_key resumes it.
                    status = getattr(error, "status", None)
                    attempts = getattr(error, "attempts", 1)
                    LOG.warning(
                        "dm_provider_error: sağlayıcı hatası status=%s attempts=%s scene=%s message=%s",
                        status,
                        attempts,
                        scene_id,
                        entry["id"],
                    )
                    if hasattr(request.state, "playtest"):
                        request.state.playtest.update(
                            provider_error=f"sağlayıcı hatası ({status})",
                            provider_attempts=attempts,
                            turn="invalid",
                            entry_id=entry["id"],
                        )
                    if gives_up(error, monotonic() - asked, entry["id"] in stalled_turns):
                        # Ücretsiz sağlayıcıların hepsi sustu: masa durmaz, yerel anlatıcı sürdürür.
                        stalled_turns.discard(entry["id"])
                        decision = fallback_decision(turn)
                        if hasattr(request.state, "playtest"):
                            request.state.playtest.update(turn="local")
                    else:
                        stalled_turns.add(entry["id"])
                        detail = (
                            "DM'in cevabı gecikti. Yazdığın kayıtlı; "
                            "birkaç saniye içinde kendiliğinden yeniden denenecek."
                        )
                        if roll_note:  # alışveriş gibi motorun bitirdiği iş, DM sussa da oyuncuya söylenir
                            detail = f"{roll_note} {detail}"
                        raise HTTPException(
                            503, detail, headers={"Retry-After": str(PROVIDER_RETRY_AFTER_SECONDS)}
                        ) from None
                decision = validate_turn(turn, decision)
                if scene_id == "alley":
                    decision = replace(decision, narration=store.goods.finish(scene, entry["id"], decision.narration))
                broke_in = None
                if turn.interlude and not decision.adventure_move and not campaign.reserved(turn):
                    canned = decision.fallback or decide in (local_dm, local_adventure_dm)
                    if canned or decision.interlude is not None:
                        broke_in = interludes.stage(
                            turn.interlude, decision.narration, decision.interlude, local=canned
                        )
                if broke_in:
                    # Tek hamlede tek zar: DM araya girdiyse oyuncudan ayrıca zar istenmez.
                    plain_narration = decision.narration
                    decision = replace(decision, narration=broke_in[0], check=None)
                permitted = (
                    not (turn.adventure and turn.adventure.ending)
                    and decision.allow_attack
                    and turn.attack_odds is not None
                    and turn.intent.attack
                    and turn.intent.target_id == decision.target_id
                )
                move = decision.adventure_move
                if command.spoken and move is not None:
                    step, risk, _ = move
                    # Bütün duyuşlar kesin bir eylemse söz nettir; onay yalnız kuşkulu duyuşta istenir.
                    heard = (resolve(option, turn.entities()).kind for option in command.alternatives)
                    if step != "withdraw" and any(kind != "action" for kind in heard):
                        move = (step, risk, True)
                # A canned fallback and a verbatim repeat both look like "the DM ignored
                # me" on screen, so the table is told which one happened.
                if getattr(decision, "fallback", False):
                    note = "Yerel DM yedeği: bu yanıt modelden gelmedi."
                if note is None and not campaign.reserved(turn):
                    previous = [
                        message["text"] for message in store.table_messages(scene, player) if message["author"] == "dm"
                    ]
                    if previous and previous[-1] == decision.narration:
                        note = "DM önceki cümlesini aynen tekrarladı; model yanıtı gelmedi."
                # Hazır ya da yerel cevap öbür sözleri görmeden yazılır; onlar kendi turunu alır.
                covered = decision.covers and not campaign.reserved(turn)
                with turn_lock:
                    # record_dm_decision re-checks internal-turn:<id> itself, so a
                    # duplicate retry cannot double-apply an approval.
                    result = store.record_dm_decision(
                        scene,
                        player,
                        entry["id"],
                        decision.narration,
                        decision.target_id if permitted else None,
                        move,
                        adjudicate=lambda db, line: campaign.adjudicate(db, turn, line),
                        private=private,
                        joined=[line.id for line in floor.joined] if covered else (),
                    )
                if result and move is None and not (turn.combat or turn.to_table or intent.attack):
                    # Hamlesiz geçen söz de zamandır: sahne kendi kendine ilerler.
                    with turn_lock:
                        store.adventure.drift(
                            scene,
                            player,
                            entry["id"],
                            hold=bool(decision.check or broke_in or store.rules.pending_check(scene)),
                        )
                        if not (decision.check or broke_in):
                            store.chapters.drift(scene, player, entry["id"])
                if result:
                    schedule_prewarm(scene_id, result)
                    if broke_in and result == decision.narration:
                        store.interludes.finish(scene, player, turn.interlude, broke_in[1], plain_narration)
                        if hasattr(request.state, "playtest"):
                            request.state.playtest.update(
                                interlude=turn.interlude["kind"], interlude_roll=turn.interlude["roll"]
                            )
                    # NP04: oyuncunun bıraktığı iz kaydolur; figüran böylece Tanıdık olur.
                    shift = turn.npc_shift
                    proposed = decision.npc_shift
                    if not shift and proposed and turn.npc_context and can_shift(text, intent):
                        known = intent.target_id in turn.npc_context["profiles"]
                        if turn.extra_target or known and allowed_shift(proposed, extra=False):
                            shift = (intent.target_id, proposed)
                    if not shift and broke_in and interludes.soured(turn.interlude) and intent.target_id:
                        if turn.npc_context and intent.target_id in turn.npc_context["profiles"]:
                            shift = (intent.target_id, "yanlis_anlama")
                    if shift and result == decision.narration:
                        store.memory.npc_shift(
                            scene,
                            entry["id"],
                            shift[0],
                            player,
                            shift[1],
                            audience=(player,) if private else store.vision.company(scene, player),
                            said=None if INJECTION_HINT.search(text) or check_player_text(text) else text,
                        )
                    if (
                        decision.check
                        and scene_id == "alley"
                        and not move
                        and not permitted
                        and not campaign.reserved(turn)
                    ):
                        skill, difficulty = decision.check
                        with store.answering(scene, player, entry["id"]):
                            asked = auto_offer(
                                scene,
                                player,
                                skill,
                                entry["id"],
                                dc=DIFFICULTY.get(difficulty, 15),
                                origin="dm",
                                attempt=attempt,
                            )
                        roll_note = asked or roll_note
                    if turn.combat and player != "dm" and not permitted and not getattr(decision, "fallback", False):
                        heard = (text, *(command.alternatives if command.spoken else ()))
                        with store.answering(scene, player, entry["id"]):
                            roll_note = spend_turn(scene, player, entry["id"], heard) or roll_note
                settle_session_clocks(request, player)
                if scene_id == "alley" and turn.adventure is not None:
                    ended, _ = store.adventure.snapshot(scene)
                    if ended and ended.ending and not turn.adventure.ending:  # zarsız biten macera da anlatılır
                        narrate_later(background, scene_id, scene, player, "closing", ended.ending_text)
            notify_ws({"type": "refresh", "scene_id": scene_id})
            if hasattr(request.state, "playtest"):
                request.state.playtest.update(entry_id=entry["id"])
            payload = told_as(entry, dm_only)
            if note:
                payload["dm_note"] = note
            if roll_note:
                payload["roll_note"] = roll_note
            return payload
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None
        except ValueError:
            raise HTTPException(409, "Bu istek başka bir mesaj için kullanıldı.") from None
        finally:
            if floor is None:
                dm_queue.heard(player)
            else:
                dm_queue.give_back(floor, answered=covered)

    def said_together(scene, player, message_id, heard, command, ruling) -> dict:
        """Söz toplamaya katılacaksa ``DMQueue.take`` için kaydı. Savaşta ve hazır hamlede herkes sırasını oynar."""
        if player == "dm" or scene.scene_id != "alley" or command.local or store.rules.fight_running(scene, player):
            return {}
        near = store.vision.company(scene, player)
        intent = resolve(heard, scene_entities(scene, False))
        ruling = ruling or bool(store.rules.pending_check(scene, player))
        alone = ruling or joint_turn.needs_own_turn(heard, intent)
        return {
            "line": Line(message_id, player, heard, alone),
            "live": set(near) & set(ws_clients.values()),
        }

    def hush(scene_id, player, *, alone=False):
        """ "DM dur": yanındakilerin de duyduğu anlatım kesilir; model çağrılmaz. ``alone``: yalnız söyleyenin sesi."""
        messages = store.table_messages(scoped_scene(scene_id), player)
        beside = {player} if alone else {player, *store.vision.company(scoped_scene(scene_id), player)}
        latest = messages[-1]["id"] if messages else 0

        def cut():
            if not alone:
                cancel_prewarm(scene_id)
            raise_floor(scene_id, player, latest, beside)

        if ws_loop is None or ws_loop.is_closed():
            cut()
        else:
            ws_loop.call_soon_threadsafe(cut)

    def raise_floor(scene_id, player, after, beside):
        floor = {"token": secrets.token_urlsafe(9), "after": after, "seat": player, "label": PLAYERS[player]}
        for seat in beside:
            voice_floor[scene_id, seat] = floor
            if signal := voice_waiters.pop((scene_id, seat), None):
                signal.set()
        notify_ws({"type": "voice_floor", "scene_id": scene_id, "floor": floor, "seats": beside})

    def beside(scene, player, text, around, past) -> bool:
        """Mikrofonun duyduğu söz masadaki gerçek hayata mı ait? Aynı sözü yineleyen oyuncu oyuna söylüyordur."""
        lines = store.table_messages(scene, player)
        own = [line for line in lines if line["author"] == player][-1:]
        chat = bool(own) and own[0]["channel"] == "table"
        if chat and words(own[0]["text"]) == words(text):
            return False
        recent = [line["text"] for line in lines if line["channel"] != "table"][-8:]
        return addressing.beside(text, recent=(*recent, *past), entities=around, after_chat=chat)

    def just_asked(scene, player) -> bool:
        """Arkadaşı az önce soru mu sordu? Öyleyse sesli "evet" gürültü değil, cevaptır; DM araya bir cümle koyabilir.

        DM'in sorusuna sesli onayı yalnız bekleyen karar açar."""
        heard = [line for line in store.table_messages(scene, player) if line["channel"] == "character"][-2:]
        if len(heard) == 2 and heard[1]["author"] == "dm" and "?" not in heard[1]["text"]:
            heard.pop()
        if not heard or heard[-1]["author"] in (player, "dm"):
            return False
        # Mikrofon soru işaretini yazmayabilir.
        return "?" in heard[-1]["text"] or bool(
            re.search(r"\bm[iu](?:s[iu]n\w*|y[iu][mz])?$", words(heard[-1]["text"]))
        )

    def asked_again(scene, player):
        """DM'in son sözü "bir daha söyler misin" miydi? Öyleyse ikinci bozuk ses yeniden sorulmaz."""
        said = [line["text"] for line in store.table_messages(scene, player) if line["author"] == "dm"]
        return bool(said) and addressing.is_ask_again(said[-1])

    def speaking_near(scene, player):
        """Bu oyuncunun sözünü duyanlar: DM'in cevabı da onların yanında yazılır."""
        return {(scene.scene_id, seat) for seat in {player, *store.vision.company(scene, player)}}

    OOC_TO_DM = re.compile(
        r"\b(?:dm|dem|anlatici|master|duyuyor|duydun|anladin|anlamadi\w*|tekrar|kisa|uzun|yanlis|hata\w*|"
        r"duzelt\w*|kural\w*|zar\w*|neden|niye|lutfen|yapma|dur|geri|hatirl\w*|unut\w*|sence|olur mu)\b|\?"
    )

    def ooc_reply(scene, scene_id, player, entry, said, command, request, *, private):
        """Masa dışı satır DM'e yönelikse (soru, düzeltme, talimat) kısa, oyun dışı yanıt.

        Yanıt masa dışı kanala yazılır; hikâye kutusuna ve sese karışmaz. Model yoksa ya da
        satır oyuncular arası sohbetse hiçbir şey yazılmaz; not yine de sonraki turun bağlamına girer."""
        if (
            decide is None
            or decide in (local_dm, local_adventure_dm)
            or not OOC_TO_DM.search(words(said) + ("?" if "?" in said else ""))
        ):
            return None
        try:
            # Ayrı grupların geçmişi farklıdır. Yanıtın kitlesini model çağrısından
            # önce bağlamla aynı anda sabitle, sonradan yaklaşan biri de duymasın.
            with store.snapshot():
                private = private or set(store.vision.company(scene, player)) != set(
                    store.scene_audience(scene, player)
                )
                turn = build_turn(
                    store,
                    scene,
                    player,
                    said,
                    current_message_id=entry["id"],
                    private=private,
                    v4_public_context=v4_public_context(store, scene),
                    table_safety=lobby.safety(),
                )
            decision = decide(replace(turn, ooc_reply=True))
        except (ModelUnavailable, InvalidDMResponse, ValueError, KeyError) as error:
            LOG.info("ooc_reply_skipped: %s scene=%s", type(error).__name__, scene_id)
            return None
        if getattr(decision, "fallback", False) or not decision.narration:
            return None
        with turn_lock:
            store.post_table_message(
                scene,
                "dm",
                f"internal-ooc:{entry['id']}",
                decision.narration,
                channel="table",
                near=player,
                private=private,
            )
        return None

    def hunts(scene, player, text) -> bool:
        """Oyuncu kimseye sormadan, göremediği bir tehlikeyi mi arıyor? Dövüşte ve macera dışında zar açılmaz."""
        if not searches_hidden(text) or store.adventure.snapshot(scene)[0] is None:
            return False
        target = resolve(text, store.chapters.entities(scene, player=player)).target_id
        return target is None and not store.rules.fight_running(scene, player)

    def auto_offer(scene, player, key, message_id, *, dc, origin, frame=None, attempt=None):
        """Bekleyen başka zar yoksa kontrolü açar; açamazsa oyuncuya gösterilecek nedeni döner."""
        _, pending_move = store.adventure.snapshot(scene, player)
        if pending_move:
            return "Önce bekleyen riskli hamlenin zarı atılmalı."
        try:
            with turn_lock:
                frame = (
                    frame or store.vision.frame(scene, player, key) or store.goods.frame(scene, player, key, message_id)
                )
                store.rules.offer_auto(
                    scene,
                    player,
                    key,
                    f"auto-check:{message_id}",
                    dc=dc,
                    origin=origin,
                    frame=frame,
                    # Yeni bir bedensel hamle yeni bir denemedir; "aynı zar atılmaz" yalnız bilgi zarlarını ve
                    # oyuncunun kendi istediği zarı tutar.
                    again=bool(attempt) or origin == "dm" and key in BODY,
                    attempt=attempt,
                )
        except ValueError as error:
            return str(error)
        return None

    def player_roll(scene, player, message_id, text, command):
        if CANCEL.search(words(text)):
            try:
                with turn_lock, store.answering(scene, player, store.roll_source(scene, player)):
                    store.rules.cancel_check(scene, player)
            except ValueError:
                pass
            return None
        wanted = detect_roll(text)
        if wanted is None or not wanted.explicit or wanted.key is None:
            return None
        if command.spoken:
            # Mikrofon farklı bir beceri de duymuş olabilir: yanlış zarı açmaktansa DM sorsun.
            # Yalnız açık zar isteği taşıyan alternatifler sayılır; ana metin (en iyi tahmin) bir
            # oy taşır. Alternatiflerin çoğunluğu başka beceri diyorsa DM sorsun.
            votes = [
                getattr(found, "key", None)
                for found in map(detect_roll, command.alternatives)
                if found is not None and found.explicit
            ]
            against = sum(1 for vote in votes if vote not in (None, wanted.key))
            if against and against >= sum(1 for vote in votes if vote == wanted.key):
                return None
        return auto_offer(scene, player, wanted.key, message_id, dc=PLAYER_DC, origin="player")

    def combat_flow(scene, scene_id, player, message_id, text, command, request, background):
        """Söylenen savaş hamlesini motora verir: (ekran notu, DM'in yerine cevap verildi mi).

        Saldırı zarı hemen önüne gelir, model beklenmez; DM sonucu zardan sonra tek seferde anlatır (KR18)."""
        rules = store.rules
        if rules.said(scene, player, message_id):
            return None, True
        entities = tuple(e for e in store.chapters.entities(scene, player=player) if e.state != ABSENT)
        stage = store.chapters.stage(scene, player=player)
        if back := stage.back:
            # Adı söylenmeyen saldırı, masadan yana duran eski rakibe gitmez.
            entities = tuple(e for e in entities if e.id != back["id"] or entity_mentions(text, (e,)))
        heard = (text, *(command.alternatives if command.spoken else ()))
        intents = [resolve(option, entities).kind for option in heard]
        if mentions(text, campaign.canon.names):
            return None, False
        now = rules.projection(scene, player)
        if not now["combat"]:
            foe = heard_once([fight_target(option, entities, stage.enemy) for option in heard], intents)
            lethal = wants_blood(text)
            opener = power_said(words(text), can_strike(now)) or attack_kind(text)
            return open_fight(scene, scene_id, player, message_id, opener, foe, now, request, lethal)
        if intents[0] == "correction":
            rules.withdraw_declaration(scene, player)
            return None, False
        if player in now["order"] and (asked := status_asked(text, now["foe_name"])):
            return tell_status(scene, scene_id, player, message_id, now, asked), True
        if (
            player in now["order"]
            and not now["own_hp"]
            and "?" not in text
            and intents[0] in ("action", "open", "npc_speech")
        ):
            # Baygın karakter hamle yapamaz; söylenen her iş ölüm zarını hatırlatır.
            if now["dying"]:
                rules.redeclare(scene, player)
                return "Baygınsın. Ölüm zarını at.", True
            return f"Baygınsın; sıran gelince ölüm zarı atarsın. {turn_note(now)}", True
        if "?" not in text and ROLLS.search(words(text)) and now["turn"] == player and not now["check"]:
            if now["strike"]:
                rules.redeclare(scene, player)
                return "Zarını at.", True
            if not detect_roll(text) and combat_order(text, entities, now["foe"], set()) is None:
                return "Önce hamleni söyle; zar ona göre önüne gelir.", True
        if offers_mercy(text, entities) and now["turn"]:
            try:
                return grant_mercy(scene, scene_id, player, message_id, now, background)
            except ValueError as error:
                return str(error), False
        known = {*(own["id"] for own in now["powers"]), *now["spells"], "potion", "shove"}
        if (now["sheet"] or {}).get("breath"):
            known.add("breath_weapon")
        if any(one["hp"] for one in now["party"] if one["id"] in {*now["order"]} - {player}):
            known.add("help")
        if now["prone"]:
            known.add("stand")
        known.add("disengage")
        if now["turn"] == player and strikes_a_pose(text):
            return (
                "Duruşunu aldın; sıran harcanmadı. Bu turu korunarak geçirmek istersen "
                "“savunma duruşuna geçiyorum” de.",
                True,
            )
        order = heard_once([combat_order(option, entities, now["foe"], known) for option in heard], intents)
        if order is None and in_the_way(now, player, heard, entities):
            if now["turn"] != player:
                return f"Bunu kendi sıranda yapabilirsin. {turn_note(now)}", True
            if now["acted"]:
                return "Bu sıradaki eylemini kullandın. Sıranı bitirince savaş ilerler.", True
        if order is None or (order in {"dodge", "retreat", "end"} and now["turn"] != player):
            return None, False
        if order == "spell":
            return "Hangi büyü? " + (known_spells(now) or "Şu an kullanabileceğin bir büyün yok."), True
        power = order in class_powers.POWERS or order in SPOKEN_MOVES
        if power and now["turn"] != player and order not in DECLARED:
            return f"Bunu kendi sıranda yapabilirsin. {turn_note(now)}", True
        # "Öfkelenip saldırıyorum": güç hemen işler, saldırının zarı ardından önüne gelir.
        follow = power and order not in DECLARED and not now["acted"] and power_free(order)
        follow = follow and heard_once(
            [combat_order(option, entities, now["foe"], known & STRIKING) for option in heard], intents
        )
        target = None
        if order in ("cure_wounds", "cure_wounds_2", "lay_on_hands", "potion", "bardic_inspiration", "help"):
            others = {one["id"]: one["name"] for one in now["party"] if one["id"] in {*now["order"]} - {player}}
            target, clear = healed(text, others)
            if order in ("bardic_inspiration", "help") and target is None:  # kendine verilmez
                clear = len(others) == 1
                target = next(iter(others)) if clear else None
            if not clear:
                names = ", ".join(others.values())
                return (
                    f"Bunu kime yapıyorsun? Yanındakiler: {names}." if names else "Yanında dövüşen başka kimse yok.",
                    True,
                )
        try:
            with turn_lock:
                if order in DECLARED or order == "again":
                    rules.declare(scene, player, order, lethal=wants_blood(text), away=hits_and_leaves(text))
                    result = None
                else:
                    quiet = narrates(scene) and follow not in DECLARED
                    if power:
                        result = rules.act(
                            scene, player, f"said:{message_id}:{order}", order, target=target, quiet=quiet
                        )
                        if follow in DECLARED and rules.fight_running(scene, player):
                            rules.declare(scene, player, follow, lethal=wants_blood(text))
                            result = None
                        elif follow not in DECLARED and not power_free(
                            order
                        ):  # eylem bitti: sıra geçer, rakip karşılık verir
                            result = passed_on(rules, scene, player, message_id, result, quiet)
                    elif order == "dodge":
                        rules.act(scene, player, f"said:{message_id}:dodge", "dodge", quiet=quiet)
                    if not power:
                        last = "retreat" if order == "retreat" else "end"
                        result = rules.act(scene, player, f"said:{message_id}:{last}", last, quiet=quiet)
                rules.said(scene, player, message_id, mark=True)
        except ValueError as error:
            return str(error), True
        notify_ws({"type": "refresh", "scene_id": scene_id})
        if result:
            key = f"said-{message_id}"
            facts, prose = result["facts"], result["text"]
            narrate_later(background, scene_id, scene, player, key, facts, now["foe"], prose, source=message_id)
            return None, True
        return ("Zarını at." if now["turn"] == player else f"Saldırın sıranı bekliyor. {turn_note(now)}"), True

    #: Büyü sayılan güçler; ötekiler class yeteneğidir.
    CAST_POWERS = CASTS & {*class_powers.POWERS}

    def known_spells(now):
        names = [own["label"] for own in now["powers"] if own["id"] in CAST_POWERS and own["left"] != 0]
        names += [CANTRIPS[spell] for spell in now["spells"] if spell in CANTRIPS]
        names += ["Cure Wounds"] * ("cure_wounds" in now["spells"] and bool(now["slots"]))
        return "Kullanabildiklerin: " + ", ".join(names) + "." if names else ""

    def tell_status(scene, scene_id, player, message_id, now, asked):
        """Dövüşteki durum sorusunu motor yanıtlar, model beklenmez. Hangi hamlenin iyi olduğu söylenmez (D03)."""
        if asked == "health" or asked == "moves" and not now["own_hp"]:
            hp, top = now["own_hp"], now["sheet"]["max_hp"]
            if hp:
                told = f"Canın {hp}, tamken {top}."
            elif now["death_saves"]:
                told = "Baygınsın. Ölüm zarlarında {} başarın, {} başarısızlığın var; üçü bulan kazanır.".format(
                    *now["death_saves"]
                )
            else:
                told = "Baygınsın ama durumun dengede."
        elif asked == "turn":
            told = "Sıra sende." if now["turn"] == player else turn_note(now)
        elif asked == "foe":
            step = (now["foe_health"] or {}).get("step", 0)
            state = ("yerde", "ayakta zor duruyor", "ağır yaralı", "yaralı", "hafif yaralı", "daha yara almadı")[step]
            told = f"{now['foe_name']} {state}."
        else:
            others = any(one["hp"] for one in now["party"] if one["id"] in {*now["order"]} - {player})
            moves = [f"{now['foe_name']} ile silahınla dövüşebilir", "kendini savunabilir", "geri çekilebilir"]
            if now["potions"]:
                moves.insert(1, "iksir içebilir")
            if others:
                moves.insert(1, "arkadaşına fırsat açmak için rakibi oyalayabilir")
            ready = [own["label"] for own in now["powers"] if own["left"] != 0]
            ready += [CANTRIPS[spell] for spell in now["spells"] if spell in CANTRIPS and CANTRIPS[spell] not in ready]
            told = ", ".join(moves) + "sin." + (f" Güçlerin: {', '.join(ready)}." if ready else "")
            told += " Bunlardan biri olmak zorunda değil: aklına geleni söyle, zarı gerekiyorsa önüne gelir."
        with turn_lock:
            store.post_table_message(scene, "dm", f"internal-turn:{message_id}", told, near=player)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return None

    #: Eylem bitse de sırayı kapatmayan yer değiştirme hamleleri.
    LOOSE_MOVES = {"stand", "disengage"}
    #: Class gücü olmayan, sözle yapılan hamleler.
    SPOKEN_MOVES = {"cure_wounds", "potion", "shove", "breath_weapon", "help", *LOOSE_MOVES}

    def can_strike(rules):
        """Hakkı kalmış, rakibe yönelen güçler ve saldırı büyüleri."""
        ready = {own["id"] for own in rules["powers"] if own["left"] != 0}
        return {*ready, *rules["spells"]} & STRIKING

    def power_free(order):
        """Eylemi yemeyen güç: aynı sözde bir de saldırı olabilir."""
        return (
            order == "potion"
            or order in LOOSE_MOVES
            or order not in SPOKEN_MOVES
            and class_powers.POWERS[order]["slot"] != "action"
        )

    def passed_on(rules, scene, player, message_id, result, quiet):
        now = rules.projection(scene, player)
        if now["turn"] != player or not now["acted"]:
            return result
        then = rules.act(scene, player, f"said:{message_id}:end", "end", quiet=quiet)
        return {key: f"{result[key]} {then[key]}" for key in ("text", "facts")}

    def in_the_way(now, player, heard, entities):
        """Sıradaki oyuncunun dövüş dışı bir işi mi? Çekilen, düşen ya da zar isteyen oyuncunun sözü sayılmaz."""
        return bool(
            player in now["order"]
            and player not in now["withdrawn"]
            and now["own_hp"]
            and not any((wanted := detect_roll(option)) and wanted.explicit for option in heard)
            and all(busy_move(option, entities) for option in heard)
        )

    def spend_turn(scene, player, message_id, heard):
        """DM'in zar istemeden anlattığı hamle de sırayı doldurur; rakibin karşılığı ardından yazılır."""
        rules, now = store.rules, store.rules.projection(scene, player)
        entities = store.chapters.entities(scene, player=player)
        if now["turn"] != player or now["acted"] or not in_the_way(now, player, heard, entities):
            return None
        if rules.pending_check(scene, player) or store.adventure.snapshot(scene, player)[1]:
            return None
        with turn_lock:
            try:
                reply = rules.occupy(scene, player, f"said:{message_id}:busy")["text"]
            except ValueError:
                return None
            if reply:
                store.post_table_message(scene, "dm", f"internal-rules:reply:{message_id}", reply, near=player)
        after = rules.projection(scene, player)
        return f"Hamlen sıranı aldı. {turn_note(after)}" if after["combat"] else None

    def grant_mercy(scene, scene_id, player, message_id, now, background):
        """Dövüşte bağışlanan rakip durur; henüz gücü yerindeyse söz havada kalır ve cevabı DM verir."""
        if not store.rules.shaken(scene):
            return f"{now['foe_name']} henüz dövüşü bırakacak hâlde değil.", False
        with turn_lock:
            result = store.rules.spare(scene, player, f"said:{message_id}:spare")
            store.deeds.mercy(scene, player, now["foe"], message_id, text=None)
            store.rules.said(scene, player, message_id, mark=True)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        background.add_task(index_memory)
        if not result["told"]:  # bölümün rakibinin çekilişi yazılıdır
            key, facts, prose = f"said-{message_id}", result["facts"], result["text"]
            if narrates(scene):
                narrate_later(background, scene_id, scene, player, key, facts, now["foe"], prose, source=message_id)
            else:
                store.post_table_message(scene, "dm", f"internal-rules:{key}", prose, near=player)
        return None, True

    def turn_note(rules):
        turn = rules["turn"]
        return f"Sıra: {table_names().get(turn, PLAYERS.get(turn, rules['foe_name']))}."

    def open_fight(scene, scene_id, player, message_id, attack, foe, now, request, lethal=False):
        """Savaşı oyuncunun kesin sözüyle, saldırdığı kişiye karşı başlatır."""
        if foe is None:
            return None, False
        story, _ = store.adventure.snapshot(scene)
        if story is None or not store.combat_status(scene, player).get(foe):
            return None, False
        stage = store.chapters.stage(scene, player=player)
        if store.rules.fight_running(scene) and not store.rules.fight_running(scene, player):
            return "Kalenin başka bir yerinde kılıçlar çekilmiş. Senin dövüşün o bitince başlayabilir.", False
        if (
            foe == now["foe"] == DEFAULT_TARGET
            and not now["retreated"]
            and foe not in (stage.captives or {})
            and not (stage.back and stage.back["id"] == foe)
        ):
            return None, False  # haydutla savaş bu sahnede bitti
        if attack and attack not in {*now["spells"], *can_strike(now)}:
            attack = "attack"
        try:
            with turn_lock:
                store.rules.start(
                    scene,
                    f"auto-fight:{message_id}",
                    EncounterStart.model_fields["distance"].default,
                    seated=held_seats(request) | {player},
                    foe=foe,
                    declared={player: attack} if attack else {},
                    opening=fight_opening(scene, foe),
                    lethal=(player,) if lethal else (),
                    gone=gone_seats(request),
                    starter=player,
                )
                store.rules.said(scene, player, message_id, mark=True)
        except ValueError as error:
            return f"Savaş başlamadı. {error}", False
        # Sıra paneli ve zar, DM'in yanıtını beklemeden açılır.
        notify_ws({"type": "refresh", "scene_id": scene_id})
        rules = store.rules.projection(scene, player)
        if rules["turn"] == player:
            return "Savaş başladı. Sıra sende.", True
        return f"Savaş başladı. {turn_note(rules)}", True

    @app.post("/api/scenes/{scene_id}/attack")
    def attack(scene_id: str, command: Attack, request: Request, background: BackgroundTasks):
        player = player_for(request)
        scene, _ = visible_scene(scene_id, player)
        if not breathing(scene, player):
            raise HTTPException(409, DEAD_NOTE)
        with proposal_lock:
            proposals.pop((scene_id, player), None)
            if command.request_key.startswith(("speech:", "internal-rules:")):
                raise HTTPException(422, "Geçersiz zar isteği.")
            outcome = public_outcome(roll(scene, player, command.request_key))
            notify_ws({"type": "refresh", "scene_id": scene_id})
            narrate_later(background, scene_id, scene, player, "attack-" + command.request_key, outcome["text"])
            return outcome

    @app.post("/api/scenes/{scene_id}/adventure-check")
    def adventure_check(scene_id: str, command: AdventureCheck, request: Request, background: BackgroundTasks):
        player = player_for(request)
        scene, _ = visible_scene(scene_id, player)
        if not breathing(scene, player):
            raise HTTPException(409, DEAD_NOTE)
        with turn_lock:
            try:
                result = store.adventure.resolve(scene, player, command.request_key, command.action_id)
            except ValueError:
                raise HTTPException(409, "Bu zar artık beklemiyor veya başka oyuncuya ait.") from None
            told = store.adventure.told(scene, command.action_id)
            settle_session_clocks(request, player)
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        if "roll" in result:
            key = f"move-{command.action_id}"
            narrate_later(background, scene_id, scene, player, key, told, source=command.action_id)
        return result

    def mechanics_scene(scene_id, request, *, dm_only=False):
        player = player_for(request)
        if scene_id != "alley":
            raise HTTPException(404, "Bu sahnede masa kuralları etkin değil.")
        host = getattr(request.state, "local_room", {}).get("seat") == "onur"
        if (dm_only and player != "dm" and not host) or (not dm_only and player == "dm"):
            raise HTTPException(403, "Bu hamle bu koltuğa ait değil.")
        if player != "dm":
            visible_scene(scene_id, player)
        return scoped_scene(scene_id), player

    @app.post("/api/scenes/{scene_id}/rules/start")
    def start_combat(scene_id: str, command: EncounterStart, request: Request):
        scene, _ = mechanics_scene(scene_id, request, dm_only=True)
        with turn_lock:
            try:
                result = store.rules.start(
                    scene,
                    command.request_key,
                    command.distance,
                    seated=held_seats(request),
                    gone=gone_seats(request),
                )
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/action")
    def combat_action(scene_id: str, command: CombatInput, request: Request, background: BackgroundTasks):
        scene, player = mechanics_scene(scene_id, request)
        with turn_lock:
            try:
                result = store.rules.act(
                    scene, player, command.request_key, command.action, command.target, command.feet
                )
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        result.pop("facts", None)  # kuru kayıt yalnız DM modeli içindir
        return result

    @app.post("/api/scenes/{scene_id}/rules/strike")
    def strike(scene_id: str, command: Attack, request: Request, background: BackgroundTasks):
        """Sözle ilan edilen saldırının zarı: hamle, karşılık ve sıra tek akışta çözülür."""
        scene, player = mechanics_scene(scene_id, request)
        with turn_lock:
            foe = store.rules.projection(scene, player)["foe"]
            source = store.strike_source(scene, player)
            try:
                # Ölüm zarını motor söyler: model beklenmez, sonuç hemen duyulur.
                quiet = narrates(scene) and not store.rules.projection(scene, player)["dying"]
                result = store.rules.strike(scene, player, command.request_key, quiet=quiet)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        # Eski kayıtların sonucunda "facts" yoktur.
        facts = result.pop("facts", result["text"])
        if result.pop("death_save", False):
            return result
        key = "strike-" + command.request_key
        narrate_later(background, scene_id, scene, player, key, facts, foe, result["text"], source=source)
        return result

    @app.post("/api/scenes/{scene_id}/rules/skip")
    def skip_turn(scene_id: str, command: TurnSkip, request: Request, background: BackgroundTasks):
        viewer = player_for(request)
        scene, _ = mechanics_scene(scene_id, request, dm_only=viewer == "dm")
        if host_silence(request, viewer) < SKIP_GRACE:
            raise HTTPException(403, "Öncü masadayken sırayı yalnız o geçebilir.")
        with turn_lock:
            silent = seat_model.away_seconds(data_room(request), command.player)
            try:
                result = store.rules.skip_turn(
                    scene,
                    command.request_key,
                    command.player,
                    command.round,
                    away=silent is not None and silent >= SKIP_GRACE,
                )
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/roll-scores")
    def roll_ability_scores(scene_id: str, request: Request):
        """4d6 ability scores, rolled once by the server for this seat (KR09)."""
        scene, player = mechanics_scene(scene_id, request)
        with turn_lock:
            try:
                scores = store.rules.roll_scores(scene, player)
            except (ValueError, PermissionError) as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return {"scores": scores}

    @app.post("/api/scenes/{scene_id}/rules/rest")
    def long_rest(scene_id: str, command: Attack, request: Request):
        scene, _ = mechanics_scene(scene_id, request, dm_only=True)
        with turn_lock:
            try:
                result = store.rules.long_rest(scene, command.request_key)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/offer")
    def offer_check(scene_id: str, command: CheckOffer, request: Request):
        scene, _ = mechanics_scene(scene_id, request, dm_only=True)
        with turn_lock:
            try:
                campaign.check_public(command.stakes, command.success, command.failure)
                result = store.rules.offer(scene, command.request_key, command.model_dump(exclude={"request_key"}))
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/check")
    def resolve_check(scene_id: str, command: Attack, request: Request, background: BackgroundTasks):
        scene, player = mechanics_scene(scene_id, request)
        if not breathing(scene, player):
            raise HTTPException(409, DEAD_NOTE)
        with turn_lock:
            pending = store.rules.pending_check(scene, player)
            # Sonucu DM anlatacaksa "kontrolü başarısız" satırı hikâyeye girmez; DM susarsa sonradan yazılır.
            narrated = bool(
                pending
                and pending.get("auto")
                and pending["player"] == player
                and narrate_rolls
                and decide not in (None, local_dm, local_adventure_dm)
            )
            looked = bool(pending) and (pending.get("topic") or "").startswith(
                ("look:", gathering.MOMENT)
            )  # sonucu görülenler söyler
            source = store.roll_source(scene, player) if pending and pending.get("auto") else None
            with store.answering(scene, player, source):
                try:
                    apart = source is not None and store.said_to_dm_only(scene, source)
                    result = store.rules.resolve_check(
                        scene, player, command.request_key, quiet=narrated or looked, apart=apart
                    )
                except ValueError as error:
                    raise HTTPException(409, str(error)) from None
                learned = {}
                if pending and pending.get("auto") and pending["player"] == player:
                    learned = settle_check(scene, player, pending, result)
                    # Yeniden gönderilen eski zar, bekleyen yeni zarın sonucu sayılmaz.
                    if store.rules.pending_check(scene, player) is None:
                        won = bool(result["success"])
                        told = store.deeds.rolled(scene, player, source, pending, won, private=apart)
                        learned = told | learned
        reply = result.pop("reply", None)  # sırası biten oyuncuya rakibin karşılığı
        notify_ws({"type": "refresh", "scene_id": scene_id})
        # İpucunun yazılı metni masaya işlendiyse DM ayrıca anlatmaz.
        if narrated and not learned.get("told"):
            # Zar sonucu hemen döner; DM'in sonucu anlatan cümlesi arkadan gelir (tek ek çağrı).
            background.add_task(
                narrate_roll, scene_id, scene, player, pending, result, command.request_key, learned, source
            )
        if reply:
            background.add_task(foe_reply, scene_id, scene, player, command.request_key, reply)
        return result

    def foe_reply(scene_id, scene, player, request_key, reply):
        with turn_lock:
            key = f"internal-rules:reply:{player}:{request_key}"
            store.post_table_message(scene, "dm", key, reply, near=player)
        notify_ws({"type": "refresh", "scene_id": scene_id})

    @app.post("/api/scenes/{scene_id}/rules/check/cancel")
    def cancel_check(scene_id: str, request: Request):
        scene, player = mechanics_scene(scene_id, request)
        with turn_lock, store.answering(scene, player, store.roll_source(scene, player)):
            try:
                result = store.rules.cancel_check(scene, player)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    def narrate_roll(scene_id, scene, player, check, result, request_key, learned, source=None):
        name = check.get("label") or check["ability"]
        must, price = learned.pop("zorunlu", None), learned.pop("fiyat", None)
        die = (result.get("roll") or {}).get("die")
        resolved = {
            "label": name,
            "success": bool(result.get("success")),
            "natural": "20" if die == 20 else "1" if die == 1 else None,
            **learned,
        }
        said = f"{name} kontrolümün sonucu."
        private = source is not None and store.said_to_dm_only(scene, source)
        if not narrate_result(
            scene_id,
            scene,
            player,
            request_key,
            said,
            check,
            must=must,
            price=price,
            source=source,
            resolved_check=resolved,
        ):
            # Model yoksa sonuç yine sahne diliyle söylenir; yanlış inanış doğrusuyla aynı kalıptadır, ele vermez.
            plain = "İstediğin gibi oluyor." if resolved["success"] else "Olmuyor; bu kez eline bir şey geçmiyor."
            told = learned.get("gercek") or learned.get("sonuc") or learned.get("inanc") or plain
            with turn_lock, store.answering(scene, player, source):
                key = "internal-rules:narrate:" + player + ":" + request_key
                store.post_table_message(scene, "dm", key, told, near=player)
                if not resolved["success"] and not private:
                    store.goods.believe(scene, player, check, told)
            notify_ws({"type": "refresh", "scene_id": scene_id})

    def narrates(scene):
        """Çözülen hamleyi DM modeli mi anlatacak? Öyleyse motorun cümlesi yalnız yedektir."""
        return (
            scene.scene_id == "alley"
            and narrate_rolls
            and decide not in (None, local_dm, local_adventure_dm)
            and store.adventure.snapshot(scene)[0] is not None
        )

    def narrate_later(background, scene_id, scene, player, request_key, told, foe=None, fallback=None, source=None):
        """Motorun çözdüğü hamleyi DM arkadan sahneye çevirir; zar ve sıra onu beklemez (tek model çağrısı).

        ``foe``: karşı taraftaki kişi. ``fallback``: DM susarsa masaya yazılacak cümle. ``source``: hamleyi açan söz;
        yalnız DM'e söylendiyse anlatımı da yalnız sahibi okur, dövüşte yanındakiler ``fallback`` cümlesini görür."""
        if not told or not narrates(scene):
            return
        story, _ = store.adventure.snapshot(scene)
        closing = bool(story.ending) and not closing_told(scene)
        apart = source is not None and store.said_to_dm_only(scene, source)
        if apart and foe and fallback:
            with turn_lock:
                store.tell_others(scene, player, f"internal-rules:reply:{player}:{request_key}", fallback)
        if closing:
            if apart:
                with turn_lock, store.answering(scene, player, source):
                    key = f"internal-rules:told:{player}:{request_key}"
                    store.post_table_message(scene, "dm", key, fallback or told, near=player)
                told = story.ending_text
            request_key, source = "closing", None  # bölüm sonu bütün masanındır
            told = told if story.ending_text in told else f"{told} {story.ending_text}"
        name = foe and foe_stats(scene, foe)["name"]
        standing = name and f"{name} yere düştü" not in told
        said = f"{name} ile dövüşteki hamlemin sonucu." if standing else "Hamlemin sonucu."
        note = foe_state(scene, foe, name) if foe else None

        def narrate():
            done = narrate_result(
                scene_id,
                scene,
                player,
                request_key,
                said,
                source=source,
                resolved_action=told,
                closing=closing,
                foe_note=note,
            )
            if not done and fallback:
                with turn_lock, store.answering(scene, player, source):
                    key = "internal-rules:narrate:" + player + ":" + request_key
                    store.post_table_message(scene, "dm", key, fallback, near=None if closing else player)
                notify_ws({"type": "refresh", "scene_id": scene_id})

        background.add_task(narrate)

    def foe_state(scene, foe, name):
        with store._transaction() as db:
            row = store._load_scene(db, json.dumps(scene))
            target = store._load_combat_target(db, scene, row, foe)
            spared = foe in store.captives.down(db, scene)
        return combat_prose.foe_note(scene, foe, name, target["hp"], target["checkpoint_hp"], spared=spared)

    def settle_check(scene, player, check, result):
        """Çözülen kontrolün konusuna düşen sonuç: ipucu, esir, pazarlık ya da eşya."""
        success, topic = bool(result.get("success")), check.get("topic") or ""
        if topic == gathering.MOMENT:
            die = (result.get("roll") or {}).get("die")
            return {"told": store.adventure.moment(scene, player, success, die)}
        if topic.startswith("look:"):
            return store.vision.settle(scene, player, topic, result)
        if topic.startswith("clue:"):
            return store.chapters.settle(scene, topic, success)
        if topic.startswith("foe:"):
            return store.chapters.answer(scene, topic, success)
        if topic.startswith("back:"):
            return store.chapters.reconciled(scene, topic, success)
        if topic.startswith(("wake:", "captive:")):
            name = foe_stats(scene, topic.partition(":")[2])["name"]
            return store.captives.settle(scene, topic, success, name)
        found = store.goods.settle(scene, player, check, success, (result.get("roll") or {}).get("die"))
        skill = check.get("skill")
        if skill == "perception" and not topic and not found:
            lines = store.table_messages(scene, player)
            asked = [line["text"] for line in lines if line["author"] == player and line["channel"] != "table"]
            if asked and searches_hidden(asked[-1]):
                story, _ = store.adventure.snapshot(scene)
                told = [line["text"] for line in lines if line["author"] == "dm"]
                return plot.search_result(
                    scene, success, opening=bool(story) and not (story.ending or story.waiting), told=told
                )
        if success and not topic and not found and skill in whispers.LABELS:
            # İç ses kendiliğinden en çok bir kez gelir; ötekileri oyuncu sorup zarı tutunca öğrenir.
            if noticed := whispers.unheard(store, scene, player, store.table_messages(scene, player), skill):
                return {"gercek": noticed}
        return found

    def hall_moment(scene, player, message_id, text) -> bool:
        """Bekleyişteki ana karışan ilk söz modele gitmez: masa nefesini tutar, zar o oyuncunun önüne gelir."""
        story, _ = store.adventure.snapshot(scene)
        book = gathering.gathering_for(scene)
        if story is None or not story.waiting or not gathering.moment_open(story, book):
            return False
        if store.has_table_reply(scene, f"internal-adventure:hall:held:{message_id}"):
            return True  # aynı söz yeniden gönderildi
        if store.rules.pending_check(scene) or not gathering.steps_in(text):
            return False
        if resolve(text, scene_entities(scene, False)).attack:
            return False
        wanted = detect_roll(text)
        skill = wanted.key if wanted and wanted.key else book["moment"]["skill"]
        frame = {"topic": gathering.MOMENT, "dc": gathering.MOMENT_DC}
        if auto_offer(scene, player, skill, message_id, dc=gathering.MOMENT_DC, origin="dm", frame=frame):
            return False
        with turn_lock:
            store.adventure.hold_breath(scene, message_id)
        return True

    def story_flow(scene, scene_id, player, entry, text, request, background):
        """Esirler ve açılıştan sonraki bölüm: (ekran notu, DM'in yerine cevap verildi mi)."""
        message_id = entry["id"]
        if store.adventure.snapshot(scene)[0] is None or store.rules.fight_running(scene, player):
            return None, False
        if mentions(text, campaign.canon.names):
            return None, False
        with turn_lock:
            handled = store.vision.turn(scene, player, message_id, text)
            store.cover_way(scene)
            look = store.vision.search(scene, player, text) if handled else None
        if look:
            return auto_offer(scene, player, look, message_id, dc=PLAYER_DC, origin="player"), True
        if handled:
            # Arkadaşına seslenen söze DM karışmaz; ama yalnız DM'e söylendiyse cevabı DM verir.
            return None, not store.said_to_dm_only(scene, message_id) or store.replied(scene, message_id)
        stage = store.chapters.stage(scene, store.vision.company(scene, player), player)
        held = {npc: row for npc, row in (stage.captives or {}).items() if npc not in stage.absent}
        if held:
            entities = stage.place(scene_entities(scene, False, visitors=stage.guests))
            own = [
                line["text"]
                for line in store.table_messages(scene, player)
                if line["author"] == player and line["id"] < message_id and line["channel"] != "table"
            ]
            order = store.captives.order(text, entities, held, recent_target(own[-2:], entities))
            if order:
                return captive_order(scene, scene_id, player, message_id, text, order, background)
        with turn_lock:
            # Ses temizliği ilk cümledeki reddi veya soruyu atabilir. Kararı sözün tamamıyla değerlendir.
            people = stage.place(scene_entities(scene, False))
            chosen = store.adventure.decide(scene, player, message_id, entry["text"], people)
            step = None if chosen else store.chapters.turn(scene, player, message_id, text)
        if chosen:
            background.add_task(index_memory)
            return None, True
        if step is None:
            return None, False
        if step.get("check"):
            skill, frame = step["check"]
            return auto_offer(scene, player, skill, message_id, dc=PLAYER_DC, origin="player", frame=frame), False
        if step.get("fight"):
            now = store.rules.projection(scene, player)
            return open_fight(scene, scene_id, player, message_id, None, step["fight"], now, request)
        background.add_task(index_memory)
        return None, True

    def captive_order(scene, scene_id, player, message_id, text, order, background):
        what, npc = order
        person = foe_stats(scene, npc)
        name = person["name"]
        if what in {"wake", "press"}:
            friendly = store.memory.relationship_states(scene, player, (player,)).get(npc) in OPEN_MOODS
            skill, frame = store.captives.frame(scene, npc, what, text, friendly=friendly)
            return auto_offer(scene, player, skill, message_id, dc=PLAYER_DC, origin="player", frame=frame), False
        with turn_lock:
            if what == "kill":
                store.finish_off(scene, player, f"internal-rules:finish:{message_id}", npc)
                facts = f"{name} savunmasızdı; oyuncu işini bitirdi. {name} öldü."
                prose = f"Karşı koyacak kimse yok. {name} son bir nefes veriyor ve kıpırdamaz oluyor."
            elif what == "bind":
                store.captives.tie(scene, npc, True)
                facts = f"Oyuncu {person['object']} bağladı; düğüm sağlam."
                prose = f"Düğüm sıkışıyor. {name} artık ellerini kullanamıyor."
            elif what == "spare":
                store.deeds.mercy(scene, player, npc, message_id, text=text)
                down = store.captives.visible(scene, (player,))[npc]["down"]
                facts = f"Oyuncu yenilmiş {person['object']} öldürmedi, canını bağışladı." + (
                    f" {name} baygın, bunu duymadı; ama çevredekiler gördü." if down else f" {name} bunu duydu."
                )
                prose = (
                    f"{name} seni duymuyor; göğsü yavaşça inip kalkıyor. Ama o darbenin inmediğini uyanınca bilecek."
                    if down
                    else f"{name} uzun uzun yüzüne bakıyor. Söyleyecek söz arıyor, bulamıyor; başını eğmekle yetiniyor."
                )
            else:
                store.captives.tie(scene, npc, False)
                leaves = npc in store.chapters.stage(scene).absent
                facts = f"Oyuncu {person['object']} çözdü" + (
                    "; o da çekip gitti." if leaves else "; o yerinde bekliyor."
                )
                prose = f"İp yere düşüyor. {name} " + (
                    "bileklerini ovuşturup arkasına bakmadan uzaklaşıyor." if leaves else "olduğu yerde bekliyor."
                )
        if narrates(scene):
            key = f"captive-{message_id}"
            narrate_later(background, scene_id, scene, player, key, facts, fallback=prose, source=message_id)
        else:
            store.post_table_message(scene, "dm", f"internal-rules:captive:{message_id}", prose, near=player)
        background.add_task(index_memory)
        return None, True

    def retell(scene, player):
        """Uzun aradan sonra açılan masaya "geçen bölümde" özeti; bir oturumda bir kez."""
        last = recap.claim(store, scene)
        # Özeti bütün masa okur: yalnız herkesin birlikte yaşadıkları anlatılır.
        lived = [recap.facts(store, scene, seat) for seat in store.scene_seats(scene)] if last else []
        told = [line for line in lived[0] if all(line in own for own in lived)] if lived else []
        if not told:
            return
        text = recap.plain(told)
        if narrates(scene):
            try:
                turn = replace(build_turn(store, scene, player, "Geçen bölümü özetle."), recap=tuple(told))
                text = decide(turn).narration
            except (ModelUnavailable, ValueError, KeyError) as error:
                LOG.info("recap_plain: %s", type(error).__name__)
        with turn_lock:
            store.post_table_message(scene, "dm", f"internal-recap:{last}", text)
        notify_ws({"type": "refresh", "scene_id": "alley"})

    def closing_told(scene):
        story, _ = store.adventure.snapshot(scene)
        if story and story.ending and story.vow:
            return True  # asıl kararın sonucu yazılı metniyle anlatıldı
        return any(store.has_table_reply(scene, f"internal-rules:narrate:{seat}:closing") for seat in roster)

    def narrate_result(
        scene_id, scene, player, request_key, said, check=None, must=None, price=None, source=None, **resolved
    ) -> bool:
        """DM sonucu anlattıysa (ya da daha önce anlatmışsa) True.

        ``must``: [cümle, kalıp]; anlatıda kalıp geçmiyorsa cümle sonuna eklenir.
        ``price``: [gerçek fiyat, geçebilecek tutarlar]; başka tutar gerçek fiyatla değişir.
        ``source``: zarı açan söz; yalnız DM'e söylendiyse sonucunu da yalnız sahibi okur."""
        if store.has_table_reply(scene, "internal-rules:narrate:" + player + ":" + request_key):
            return True
        floor = dm_queue.take(speaking_near(scene, player))
        try:
            if source is None or not store.said_to_dm_only(scene, source):
                source = None
            return _narrate_result(scene_id, scene, player, request_key, said, check, must, price, source, resolved)
        finally:
            dm_queue.give_back(floor)

    def _narrate_result(scene_id, scene, player, request_key, said, check, must, price, source, resolved) -> bool:
        try:
            turn = build_turn(
                store,
                scene,
                player,
                said,
                private=source is not None,
                v4_public_context=v4_public_context(store, scene),
                table_safety=lobby.safety(),
            )
            turn = replace(turn, pending_check=None, roll_request=None, **resolved)
            if "gercek" in resolved.get("resolved_check", {}) and turn.goods and (check or {}).get("topic"):
                turn = replace(turn, goods={**turn.goods, "acildi": True})
            decision = validate_turn(turn, decide(turn))
        except (ModelUnavailable, ValueError, KeyError) as error:
            LOG.info("roll_narration_skipped: %s scene=%s", type(error).__name__, scene_id)
            return False
        if getattr(decision, "fallback", False) or not decision.narration:
            return False
        if price:
            decision = replace(decision, narration=true_prices(decision.narration, *price))
        if must and not re.search(rf"\b(?:{must[1]})", words(decision.narration)):
            decision = replace(decision, narration=f"{decision.narration.rstrip()} {must[0]}")
        with turn_lock, store.answering(scene, player, source):
            store.post_table_message(
                scene,
                "dm",
                "internal-rules:narrate:" + player + ":" + request_key,
                decision.narration,
                near=None if request_key == "closing" else player,
            )
            if check and source is None and not resolved["resolved_check"]["success"]:
                store.goods.believe(scene, player, check, decision.narration)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return True

    @app.post("/api/world/advance")
    def advance_world(command: WorldAdvance, request: Request, background: BackgroundTasks):
        player = player_for(request)
        host = getattr(request.state, "local_room", {}).get("seat") == "onur"
        if player != "dm" and not host:
            raise HTTPException(403, "Dünya saatini masa DM'i veya ev sahibi ilerletir.")
        scene = scoped_scene("alley")
        story, _ = store.adventure.snapshot(scene)
        if story is None:
            raise HTTPException(404, "Bu masada dünya saati etkin değil.")
        if not story.ending:
            raise HTTPException(409, "Açık macerada zaman sonuçlanan hamlelerle ilerler.")
        with turn_lock:
            try:
                minute = store.world.advance(scene, "dm:" + command.request_key, command.minutes)
            except ValueError:
                raise HTTPException(409, "Aynı istek başka bir süreyle kaydedildi.") from None
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": "alley"})
        return {"world_minute": minute}

    @app.get("/api/scenes/{scene_id}/dialogue")
    def scene_dialogue(scene_id: str, request: Request):
        player = player_for(request)
        scene, view = visible_scene(scene_id, player)
        if not can_use_darius_dialogue(scene, view["events"]):
            raise HTTPException(404, "Bu sahnede diyalog yok.")
        return dialogue()

    @app.get("/api/scenes/{scene_id}/voice/{clip}.wav")
    def dialogue_audio(scene_id: str, clip: str, request: Request):
        player = player_for(request)
        scene, view = visible_scene(scene_id, player)
        if clip not in {"dm", "darius"} or not can_use_darius_dialogue(scene, view["events"]):
            raise HTTPException(404, "Bu sahnede ses bulunamadı.")
        return FileResponse(ROOT / "audio" / (clip + ".wav"), media_type="audio/wav")

    def voice_parts(scene, message_id, text):
        """DM satırının ses parçaları. Buluşmanın anlatımı paragraf paragraf okunur: her paragrafın resmi ayrıdır."""
        if message_id == store.adventure.gathered_in(scene):
            return gathering.chunks(text, scene)
        return split_voice_chunks(text, scene, directed=True)

    @app.get("/api/scenes/{scene_id}/narration/{message_id}.wav")
    async def spoken_narration(
        scene_id: str, message_id: int, request: Request, part: int | None = None, live: bool = False
    ):
        player = player_for(request)
        if not known_scene(scene_id):
            raise HTTPException(404, "Ses bulunamadı.")
        text = await run_in_threadpool(store.narration_text, scoped_scene(scene_id), player, message_id)
        if text is None:
            raise HTTPException(404, "Ses bulunamadı.")
        try:
            await run_in_threadpool(campaign.check_public, text)
        except ValueError:
            raise HTTPException(404, "Ses bulunamadı.") from None
        segments = None
        if part is not None:
            opening_speech = await run_in_threadpool(intro.told, store, scoped_scene(scene_id))
            chunks = (
                intro.chunks(text)
                if opening_speech and opening_speech["id"] == message_id
                else await run_in_threadpool(voice_parts, scoped_scene(scene_id), message_id, text)
            )
            if part < 0 or part >= len(chunks):
                raise HTTPException(404, "Ses parçası bulunamadı.")
            text, segments = chunks[part]
        try:
            if live:
                # Ses daha üretilirken çalmaya başlar; hazırsa ya da akmıyorsa aşağıdaki bütün ses gider.
                _, inflight = start_clip(scene_id, text, segments)
                if inflight and await inflight[1].ready():
                    clip = inflight[1]
                    if hasattr(request.state, "playtest"):
                        request.state.playtest.update(provider=clip.provider, part=part, live=True)
                    return StreamingResponse(
                        clip.listen(), media_type="audio/flac", headers={"X-Voice-Provider": clip.provider}
                    )
            audio, provider = await synthesize_clip(scene_id, text, segments)
            if hasattr(request.state, "playtest"):
                request.state.playtest.update(provider=provider, part=part)
        except (ImportError, OSError, RuntimeError, TimeoutError):
            if hasattr(request.state, "playtest"):
                request.state.playtest.update(provider="unavailable", part=part)
            raise HTTPException(503, "Yerel Türkçe ses açılamadı. Anlatımı yazıdan okuyabilirsin.") from None
        return Response(audio, media_type="audio/wav", headers={"X-Voice-Provider": provider})

    @app.post("/api/scenes/{scene_id}/voice-floor")
    async def take_voice_floor(
        scene_id: str, request: Request, through: Annotated[int | None, Query(ge=0)] = None, dm_only: bool = False
    ):
        """``dm_only``: "Yalnız DM" açıkken söylenen "DM dur" yalnız söyleyenin cihazlarını susturur."""
        nonlocal ws_loop
        if ws_loop is None:
            ws_loop = get_running_loop()
        player = player_for(request)
        dm_queue.heard(player)  # mikrofona söylenen "DM dur" masaya söz olarak gelmez, beklenmez
        try:
            messages = await run_in_threadpool(store.table_messages, scoped_scene(scene_id), player)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None
        # A slow microphone request can arrive after the next DM reply.
        # Bound it by both the caller's observed turn and the authorized scene.
        latest = messages[-1]["id"] if messages else 0
        after = latest if through is None else min(through, latest)
        if after < voice_floor.get((scene_id, player), {}).get("after", 0):
            return {"ok": True}
        if after == latest and not dm_only:
            cancel_prewarm(scene_id)
        # The floor belongs to whoever stands together: one person speaks at a time
        # there. The holder is recorded so the HUD can name them; players in another
        # part of the castle neither hear nor lose their own narration.
        beside = {player} if dm_only else {player, *store.vision.company(scoped_scene(scene_id), player)}
        raise_floor(scene_id, player, after, beside)
        return {"ok": True}

    async def close_quietly(client: WebSocket, code: int):
        try:
            await wait_for(client.close(code=code), 1.5)
        except Exception:  # karşı uç çoktan gitmiş olabilir
            pass

    @app.websocket("/api/ws")
    async def room_ws(websocket: WebSocket):
        nonlocal ws_loop
        if ws_loop is None:
            ws_loop = get_running_loop()
        origin = websocket.headers.get("origin")
        host = websocket.headers.get("host")
        if not origin or not host:
            await websocket.close(code=4403)
            return
        parsed = urlparse(origin)
        if parsed.scheme not in {"http", "https"} or parsed.netloc != host:
            await websocket.close(code=4403)
            return
        try:
            player = player_for(websocket)
        except HTTPException:
            await websocket.close(code=4401)
            return
        # One chair, one live socket. A second connection holding the same seat code
        # is refused (4409) instead of quietly sharing the seat: it would receive that
        # seat's frames and could speak for it. A phone that dropped has no socket any
        # more, so its owner reconnects normally.
        # A pulled cable or a sleeping laptop leaves its old socket open here until the
        # keepalive notices (~40 s): the same browser tab takes its own chair back at once.
        tab = websocket.query_params.get("tab", "")[:64]
        for old in [client for client, seat in ws_clients.items() if seat == player and tab]:
            if ws_tabs.get(old) == tab:
                forget_socket(old)
                track_task(close_quietly(old, 4409))
        if seat_model.occupied(room_key or FIXED_ROOM_KEY, player):
            await websocket.close(code=4409)
            return
        # Taken before the first await, so two sockets cannot both find the chair empty.
        seat_model.occupy(room_key or FIXED_ROOM_KEY, player)
        try:
            await websocket.accept()
        except BaseException:
            seat_model.release(room_key or FIXED_ROOM_KEY, player)
            raise
        ws_clients[websocket] = player
        ws_narration_demand[websocket] = False
        ws_tabs[websocket] = tab
        joined.add(player)
        try:
            while True:
                frame = await websocket.receive()
                if frame.get("type") == "websocket.disconnect":
                    break
                raw = frame.get("text")
                if not isinstance(raw, str):
                    continue
                try:
                    data = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if isinstance(data, dict) and data.get("type") == "narration":
                    ws_narration_demand[websocket] = bool(data.get("enabled"))
                elif isinstance(data, dict) and data.get("type") == "speaking":
                    dm_queue.speaking(player, data.get("on") is True)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            forget_socket(websocket)
            dm_queue.heard(player)  # bağlantısı kopanın sözü beklenmez
            # A closed socket is not a sign-out: the seat keeps its "present" flag
            # (that is what makes a reconnect land in the same chair), but every
            # HUD hears that the live connection count changed.
            notify_ws({"type": "seats", "scene_id": "alley"})

    @app.get("/api/scenes/{scene_id}/voice-floor")
    async def hear_voice_floor(scene_id: str, request: Request, after: str = ""):
        player = player_for(request)
        try:
            await run_in_threadpool(store.table_messages, scoped_scene(scene_id), player)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None
        key = (scene_id, player)
        if voice_floor.get(key, {}).get("token", "") == after:
            signal = voice_waiters.setdefault(key, AsyncEvent())
            try:
                await wait_for(signal.wait(), 8)
            except TimeoutError:
                pass
            finally:
                # A timed-out waiter must not leave its (possibly already set) event
                # behind, or the next long poll returns at once on a stale signal.
                if voice_waiters.get(key) is signal:
                    voice_waiters.pop(key, None)
        return {"floor": voice_floor.get(key)}

    @app.post("/api/scenes/{scene_id}/utterance")
    def utterance(scene_id: str, command: Utterance, request: Request):
        nonlocal pacing_progress
        player = player_for(request)
        scene, view = visible_scene(scene_id, player)
        result = classify(
            command.text, command.alternatives, in_character=command.channel == "character", final=command.final
        )
        if (
            result == "ignored"
            and command.channel == "character"
            and command.final
            and can_use_darius_dialogue(scene, view["events"])
            and not command.text.rstrip().endswith(("...", "…"))
            and words(command.text) in {"su magaraya girsek mi", "magaraya girsek mi"}
        ):
            return dialogue()
        if result == "ignored" and command.channel == "character" and command.final:
            intent = words(command.text)
            if not command.text.rstrip().endswith(("...", "…", "?")) and all(
                words(variant) == intent for variant in command.alternatives
            ):
                # The demo character's expertise and each scene's risk are server-authored.
                if player == "onur" and scene_id == "alley" and intent == "kapiya yaklasiyorum":
                    return {
                        "kind": "observation",
                        "message": "Kilit ustalığın sayesinde menteşelerin yeni yağlandığını fark ediyorsun.",
                    }
                if player == "onur" and intent == "ipi bagliyorum":
                    if scene_id == "secret":
                        return {"kind": "success", "message": "Bildiğin düğümü atıyorsun. Zar gerekmiyor."}
                    return {
                        "kind": "risk",
                        "message": "Geçitte tehdit var. Düğümü güvenli saymadan önce riski çözmek gerekiyor.",
                    }
        if decide is not None and result in {"attack", "confirm"}:
            return {"kind": "redirect", "message": "Hamleni ve kimi hedeflediğini masa akışına yaz."}
        slot = (scene_id, player)
        with proposal_lock:
            if result == "cancelled":
                proposals.pop(slot, None)
                if decide is not None:
                    with turn_lock:
                        store.revoke_attack_approval(scene, player)
                notify_ws({"type": "refresh", "scene_id": scene_id})
                return {"kind": "cancelled", "message": "Tamam, saldırı beklemiyor."}
            if result == "confirm":
                if not view["can_attack"]:
                    raise HTTPException(403, "Şu anda saldırı yapamazsın.")
                proposal = proposals.get(slot)
                key = "speech:" + command.request_key
                if proposal is None or proposal.key != key or proposal.expires_at <= monotonic():
                    proposal = Proposal(key, secrets.token_urlsafe(24), monotonic() + 60)
                    proposals[slot] = proposal
                return {"kind": "confirm", "token": proposal.token, "message": "Hedefe saldırmak mı istiyorsun?"}
            if result == "attack":
                proposals.pop(slot, None)
                outcome = roll_from_speech(scene, player, "speech:" + command.request_key)
                notify_ws({"type": "refresh", "scene_id": scene_id})
                return outcome
            if (
                result == "ignored"
                and scene_id == "alley"
                and command.channel == "character"
                and words(command.text) in STALL_PHRASES
                and all(words(option) in STALL_PHRASES for option in command.alternatives)
                and not any(
                    key[0] == scene_id and not pending.completed and pending.expires_at > monotonic()
                    for key, pending in proposals.items()
                )
            ):
                key = (player, command.request_key)
                if key in stalls:
                    return stalls[key]
                if len(stalls) < 3:
                    _, current = visible_scene(scene_id, player)
                    events = current["events"]
                    progress = events[-1]["sequence"] if events else 0
                    if progress != pacing_progress:
                        stalls.clear()
                        pacing_progress = progress
                    spot = scoped_scene(scene_id)
                    cue = {"kind": "ignored"}
                    if len(stalls) == 2:
                        cue = pacing_hint(spot, store.adventure.snapshot(spot)[0])
                    stalls[key] = cue
                    return cue
            return {"kind": result}

    @app.post("/api/scenes/{scene_id}/confirm")
    def confirm(scene_id: str, command: Confirmation, request: Request):
        player = player_for(request)
        scene, _ = visible_scene(scene_id, player)
        with proposal_lock:
            proposal = proposals.get((scene_id, player))
            if proposal is None or proposal.token != command.token or proposal.expires_at <= monotonic():
                raise HTTPException(409, "Bu teyit artık geçerli değil.")
            result = roll_from_speech(scene, player, proposal.key)
            proposals[(scene_id, player)] = proposal._replace(completed=True)
            return result

    return app


def main(*, load_env: bool = True):
    import uvicorn

    applied = load_local_env(ROOT / ".env") if load_env else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("local-room.sqlite"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--lan-ip", type=IPv4Address, help="Private IPv4 address for the two-device HTTPS rehearsal")
    parser.add_argument("--remote-ip", type=IPv4Address, help="This computer's Tailscale IPv4 address (100.64.0.0/10)")
    parser.add_argument("--tls-cert", type=Path, help="Certificate trusted by both rehearsal devices")
    parser.add_argument("--tls-key", type=Path, help="Local TLS private key")
    default = scene_for("alley")
    parser.add_argument("--world-id", default=default.world_id)
    parser.add_argument("--campaign-id", default=default.campaign_id)
    parser.add_argument("--session-id", default=default.session_id)
    parser.add_argument("--table-seats", type=int, choices=(2, 3, 4), default=2, help="Fixed table size")
    parser.add_argument("--dm-desk", action="store_true", help="Enable a separate DM invite for the fixed table")
    parser.add_argument("--adventure", action="store_true", help="Play the Karanlik Gecit mini-adventure")
    model_options = parser.add_mutually_exclusive_group()
    model_options.add_argument("--ollama-model", help="Installed model on local Ollama")
    model_options.add_argument(
        "--cloud-dm",
        choices=["gemini", "groq", "openrouter", "chain"],
        help="Confirmed free cloud account; chain = free fallback chain",
    )
    model_options.add_argument("--local-model", type=Path, help="Existing local Transformers model directory")
    parser.add_argument(
        "--gemini-model",
        choices=["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"],
        help="Select a verified Gemini model on a confirmed free account",
    )
    parser.add_argument(
        "--dm-turn-log",
        type=Path,
        default=DM_TURN_LOG_PATH,
        help="DM tur kaydı (JSONL; model, süre, token, yedek, hata)",
    )
    parser.add_argument("--no-dm-turn-log", action="store_true", help="DM tur kaydını kapat")
    parser.add_argument("--survey-log", type=Path, default=SURVEY_LOG_PATH, help="Oturum sonu anketi kaydı (JSONL)")
    parser.add_argument("--transcript", type=Path, default=TRANSCRIPT_PATH, help="Oturum kaydı (JSONL; söz ve zar)")
    parser.add_argument("--no-transcript", action="store_true", help="Oturum kaydını kapat")
    parser.add_argument("--fish-env", type=Path, help="Local file with optional Fish Free settings")
    args = parser.parse_args()
    if args.lan_ip is not None:
        networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        if not any(args.lan_ip in IPv4Network(network) for network in networks):
            parser.error("--lan-ip must be a private Wi-Fi/LAN address")
        if not (args.tls_cert and args.tls_cert.is_file() and args.tls_key and args.tls_key.is_file()):
            parser.error("--lan-ip requires a TLS certificate and key")
    elif args.tls_cert or args.tls_key:
        parser.error("--tls-cert and --tls-key require --lan-ip")
    # Uzak arkadaş yalnız özel ağdan (Tailscale) gelir; internete açık adres dinlenmez.
    if args.remote_ip is not None and (args.lan_ip is None or args.remote_ip not in IPv4Network("100.64.0.0/10")):
        parser.error("--remote-ip must be a Tailscale address (100.64.0.0/10) and requires --lan-ip")
    if args.gemini_model and args.cloud_dm != "gemini":
        parser.error("--gemini-model requires --cloud-dm gemini")
    if args.fish_env is not None:
        try:
            load_fish_env(args.fish_env)
        except (OSError, UnicodeError):
            parser.error("Could not read local Fish Audio settings")
    scope_ids = (args.world_id, args.campaign_id, args.session_id)
    if not all(REFERENCE.fullmatch(value) for value in scope_ids):
        parser.error("World, campaign and session identifiers must be lowercase local IDs")
    room_scope = Scene(*scope_ids, "alley")
    # Legacy default, optional fixed table with a separate non-player desk.
    codes = {player: secrets.token_urlsafe(18) for player in seat_model.SEAT_ORDER[: args.table_seats]}
    if args.dm_desk:
        from getpass import getpass

        code = getpass("Özel DM daveti (16–128 karakter, oyuncularla paylaşma): ").strip()
        if not 16 <= len(code) <= 128 or code in codes.values():
            parser.error("Geçersiz DM daveti.")
        codes["dm"] = code
    decide, tell = local_dm, None
    configured = "local"
    if not (args.cloud_dm or args.local_model or args.ollama_model):
        # A plain `python room_app.py` used to ignore the keys in PROJECT/.env and seat
        # the table with the canned local narrator, which looks like "the DM does not
        # answer". With a confirmed free key the free chain is the default now.
        from cloud_dm import chain_plan

        if chain_plan():
            args.cloud_dm = "chain"
            print("DM: .env içindeki ücretsiz anahtarlarla DM zinciri açıldı (--cloud-dm chain).", flush=True)
        else:
            print(
                "UYARI: ücretsiz DM anahtarı yok (GEMINI_API_KEY + VAELTHAR_FREE_TIER). "
                "DM yalnız hazır yerel cümlelerle cevap verir.",
                flush=True,
            )
    if args.cloud_dm:
        from cloud_dm import cloud_chat

        try:
            # METRICS_SINK: taşıyıcı ölçümleri (token, deneme) yalnız o turun kaydına düşer.
            model, chat = cloud_chat(args.cloud_dm, metrics=METRICS_SINK, gemini_model=args.gemini_model)
        except ModelUnavailable as error:
            parser.error(str(error))
        decide, tell = make_dm(model, chat), chat
        configured = f"cloud:{args.cloud_dm}"
    elif args.local_model:
        from local_model import transformers_chat

        decide = make_dm(args.local_model.name, transformers_chat(args.local_model.resolve()))
        configured = f"local-model:{args.local_model.name}"
    elif args.ollama_model:
        decide = make_dm(args.ollama_model)
        configured = f"ollama:{args.ollama_model}"
    if args.adventure and decide is local_dm:
        parser.error("Macera için --cloud-dm gemini veya yapılandırılmış bir yerel üretim modeli seç.")
    # Her DM turu PLAYTEST_LOGS/dm_turns.jsonl'a bir satır yazar (sunucuda kalır).
    if not args.no_dm_turn_log:
        decide = record_turns(decide, TurnLog(args.dm_turn_log), configured=configured)
    lan_ip = str(args.lan_ip) if args.lan_ip else None
    remote_ip = str(args.remote_ip) if args.remote_ip else None
    app = create_app(
        GameStore(args.db),
        codes,
        decide=decide,
        room_scope=room_scope,
        adventure=args.adventure,
        lan_ip=lan_ip,
        remote_ip=remote_ip,
        survey_log=SurveyLog(args.survey_log),
        transcript=None if args.no_transcript else TranscriptLog(args.transcript),
        tell=tell,
    )
    host, scheme = (lan_ip, "https") if lan_ip else ("127.0.0.1", "http")
    print(f"Vaelthar {scheme}://{host}:{args.port}", flush=True)
    info = build_info()
    print(f"Sürüm: {info['mark']} · {info['branch']}@{info['commit']} · klasör: {ROOT.parent}", flush=True)
    if applied:
        # Names only: a value must never reach a terminal or a log file.
        print("Yerel .env: " + ", ".join(sorted(applied)), flush=True)
    for player, code in codes.items():
        if player != "dm":
            print(f"{PLAYERS[player]}: {code}", flush=True)
    # İki adres ayrı ayrı dinlenir; 0.0.0.0 kullanılmaz, başka ağ kartı açılmaz.
    listen = [host, remote_ip] if remote_ip else host
    uvicorn.run(app, host=listen, port=args.port, ssl_certfile=args.tls_cert, ssl_keyfile=args.tls_key)


if __name__ == "__main__":
    main()
