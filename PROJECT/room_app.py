"""Launch a private Vaelthar table on the loopback interface."""

import argparse
from asyncio import CancelledError, Event as AsyncEvent, Lock as AsyncLock, Task, create_task, gather, get_running_loop, shield, wait_for
from contextlib import asynccontextmanager
from ipaddress import IPv4Address, IPv4Network
import json
from pathlib import Path
import secrets
import sqlite3
from threading import Lock
from time import monotonic
from typing import Annotated, Literal, NamedTuple
from urllib.parse import parse_qs, urlencode, urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
import re
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection
from starlette.concurrency import run_in_threadpool

from game_store import ApprovalRequired, GameStore, Scene
from memory_store import EntityRef, REFERENCE
from dm_turn import Decision, LOCAL_ADVENTURE_ACTIONS, build_turn, local_adventure_dm, local_dm, public_outcome
from local_rooms import LocalRooms, ROOM_COOKIE, RoomDispatch
from player_intent import NPC_TARGETS, OOC, resolve, scene_entities
from ollama_dm import InvalidDMResponse, ModelUnavailable, make_dm
from reflex import QUIET, classify, words
from fish_voice import FishVoice, load_fish_env
from gemini_voice import GeminiVoice
from voice_output import playable_wav, speak_turkish, split_voice_chunks, voice_segments

ROOT = Path(__file__).resolve().parent
COOKIE = "vaelthar_session"
PLAYERS = {"onur": "Öncü", "guest": "Yol arkadaşı", "dm": "DM"}
SCENES = {"alley": ("Karanlık geçit", ("onur", "guest")), "secret": ("Özel görüşme", ("onur",))}


STALL_PHRASES = {"ne yapacagimi bilmiyorum", "karar veremedim"}
PACING_HINT = {"kind": "initiative", "speaker": "Anlatıcı",
               "message": "Mağaranın solundan titrek bir ışık sızıyor. "
                          "İçeriden sürüklenen bir zincirin sesi geliyor."}

DIALOGUE = (
    ("dm", "Anlatıcı", "vaelthar.dm",
     "Mağaranın ağzından soğuk bir hava geliyor. Darius girişte durup sana bakıyor."),
    ("darius", "Darius", "vaelthar.darius",
     "Önceki mağaradan sonra üç gün zırhımdan örümcek çıkardım. İçeri gireceksen yavaş gidelim."),
)


SENTENCE_BREAK = re.compile(r'(?<=[.!?…]["”’)])\s+|(?<=[.!?…])\s+')


def split_narration_sentences(text: str) -> list[str]:
    cleaned = text.strip()
    if not cleaned:
        return []
    raw = [part.strip() for part in SENTENCE_BREAK.split(cleaned) if part.strip()]
    if len(raw) <= 1:
        return [cleaned]
    merged = []
    for chunk in raw:
        starts_quote = chunk[0] in ('“', '"', '«')
        if merged and (starts_quote or len(merged[-1]) < 24):
            merged[-1] = merged[-1] + " " + chunk
        elif len(merged) >= 3:
            merged[-1] = merged[-1] + " " + chunk
        else:
            merged.append(chunk)
    return merged


def has_darius_dialogue(scene_id, events):
    return scene_id == "alley" and not any(event.get("target_id") == "companion_darius" for event in events)


def dialogue():
    return {"kind": "dialogue", "lines": [
        {"speaker_id": speaker, "speaker": name, "voice_profile_id": profile, "text": line,
         "audio_url": f"/api/scenes/alley/voice/{speaker}.wav"}
        for speaker, name, profile, line in DIALOGUE
    ]}


class Join(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=128)


class Attack(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_key: str = Field(min_length=1, max_length=80)


class AdventureCheck(Attack):
    action_id: int = Field(gt=0)


class EncounterStart(Attack):
    distance: int = Field(default=5, ge=5, le=120)


class CombatInput(Attack):
    action: Literal["attack", "fire_bolt", "cure_wounds", "potion", "dodge", "shove",
                    "stand", "move", "death_save", "end"]
    target: Literal["onur", "guest"] | None = None
    feet: int | None = Field(default=None, ge=-30, le=30)


class CheckOffer(Attack):
    player: Literal["onur", "guest"]
    ability: Literal["str", "dex", "con", "int", "wis", "cha"]
    dc: int = Field(ge=5, le=30)
    proficient: bool = False
    advantage: bool = False
    disadvantage: bool = False
    stakes: str = Field(min_length=1, max_length=240)
    success: str = Field(min_length=1, max_length=240)
    failure: str = Field(min_length=1, max_length=240)


class WorldAdvance(Attack):
    minutes: int = Field(ge=1, le=120)


class Utterance(Attack):
    text: str = Field(min_length=1, max_length=400)
    alternatives: list[Annotated[str, Field(max_length=400)]] = Field(default_factory=list, max_length=3)
    channel: Literal["character", "table"] = "character"
    final: bool = True


class TableMessage(Attack):
    local: bool = False
    text: str = Field(min_length=1, max_length=600)
    spoken: bool = False
    channel: Literal["character", "table"] = "character"
    alternatives: list[Annotated[str, Field(min_length=1, max_length=400)]] = Field(default_factory=list, max_length=3)


def describe_message(message: dict) -> dict:
    author = message["author"]
    return {**message, "speaker": PLAYERS[author], "kind": "narration" if author == "dm" else "action"}


class MemorySubject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["player", "npc", "location", "event", "relationship"]
    id: str = Field(min_length=1, max_length=96)


class RelationshipInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    npc_id: str = Field(min_length=1, max_length=64)
    player_id: Literal["onur", "guest"]
    change: Literal["trust", "strain", "boundary", "repair"]


class MemoryInput(Attack):
    level: int = Field(ge=0, le=5)
    kind: Literal["fact", "rumor", "belief", "false"]
    content: str = Field(min_length=1, max_length=1000)
    subjects: list[MemorySubject] = Field(default_factory=list, max_length=20)
    audience: list[str] | None = Field(default_factory=list, max_length=20)
    known_by: list[str] | None = Field(default_factory=list, max_length=20)
    canon_key: str | None = Field(default=None, max_length=96)
    event_key: str | None = Field(default=None, max_length=96)
    world_shared: bool = False
    relationship: RelationshipInput | None = None


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=80)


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


def scene_for(scene_id: str) -> Scene:
    return Scene("vaelthar", "kullerin-mirasi", "masa-denemesi", scene_id)


def create_app(store: GameStore, join_codes: dict[str, str], *, decide=None,
               room_scope: Scene | None = None, adventure: bool = False, lan_ip: str | None = None,
               self_service: bool = True) -> FastAPI:
    def scoped_scene(scene_id):
        return room_scope._replace(scene_id=scene_id) if room_scope is not None else scene_for(scene_id)

    if set(join_codes) not in (set(PLAYERS), {"onur", "guest"}) or len(set(join_codes.values())) != len(join_codes):
        raise ValueError("Each player needs a distinct invite code")
    invite_players = {code: player for player, code in join_codes.items()}
    tokens = {player: secrets.token_urlsafe(24) for player in join_codes}
    session_players = {token: player for player, token in tokens.items()}

    proposals: dict[tuple[str, str], Proposal] = {}
    proposal_lock = Lock()
    turn_lock = Lock()
    voice_lock = AsyncLock()
    voice_cache = {}
    voice_inflight: dict[tuple, Task] = {}
    fish_voice = FishVoice()
    gemini_voice = GeminiVoice()
    voice_floor = {}
    voice_waiters = {}
    ws_clients: dict[WebSocket, str] = {}
    ws_narration_demand: dict[WebSocket, bool] = {}
    ws_loop = None
    bg_tasks: set[Task] = set()
    prewarm_tasks: dict[str, Task] = {}
    stalls: dict[tuple[str, str], dict] = {}
    pacing_progress = 0

    for scene_id, (_, audience) in SCENES.items():
        scene = scoped_scene(scene_id)
        try:
            store.create_scene(scene, visible_to=audience, active_player="onur",
                               hp=DEMO_HP, armor_class=15, attack_modifier=3, damage_on_hit=4)
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY:
                raise

    store.register_combat_targets(scoped_scene("alley"), NPC_TARGETS)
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
            ws_clients.clear()
            ws_narration_demand.clear()
            await pending

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    rooms = LocalRooms(store._transaction) if self_service else None
    if rooms:
        def local_table(room_id):
            # A new adventure uses its own campaign so characters and world outcomes stay isolated.
            scope = Scene("vaelthar", "masa-" + room_id, "karanlik-gecit", "alley")
            return create_app(store, {"onur": secrets.token_urlsafe(24), "guest": secrets.token_urlsafe(24)},
                              decide=local_adventure_dm if decide is None or decide is local_dm else decide,
                              room_scope=scope, adventure=True,
                              lan_ip=lan_ip, self_service=False)
        app.add_middleware(RoomDispatch, rooms=rooms, factory=local_table)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[lan_ip] if lan_ip else ["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def protect_private_responses(request: Request, call_next):
        nonlocal ws_loop
        if ws_loop is None:
            ws_loop = get_running_loop()
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path in {
            "/", "/room.js", "/room-mic.js", "/room-voice.js", "/room.css"
        }:
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _error):
        return JSONResponse({"detail": "Geçersiz istek."}, status_code=422)

    def player_for(request: HTTPConnection) -> str:
        room = getattr(request.state, "local_room", None)
        if room is not None:
            return room["seat"]
        player = session_players.get(request.cookies.get(COOKIE))
        if player is None:
            raise HTTPException(401, "Masaya katılman gerekiyor.")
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
        audience = SCENES[scene_id][1] if scene_id in SCENES else ()
        return any(
            ws_narration_demand.get(ws) and (seat == "dm" or seat in audience)
            for ws, seat in ws_clients.items()
        )

    async def broadcast_ws(payload: dict):
        scene_id = payload.get("scene_id")
        audience = SCENES[scene_id][1] if scene_id in SCENES else None
        targets = [
            client for client, seat in list(ws_clients.items())
            if audience is None or seat == "dm" or seat in audience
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
                ws_clients.pop(item, None)
                ws_narration_demand.pop(item, None)

    def notify_ws(payload: dict):
        if ws_loop is not None and ws_clients:
            try:
                ws_loop.call_soon_threadsafe(lambda: track_task(broadcast_ws(payload)))
            except RuntimeError:
                pass

    async def synthesize_clip(scene_id: str, text: str, segments: tuple | None = None) -> tuple[bytes, str]:
        resolved_segments = segments if segments is not None else voice_segments(text, scene_id, directed=True)
        cache_key = (scene_id, text, resolved_segments)
        if cache_key in voice_cache:
            return voice_cache[cache_key]
        inflight = voice_inflight.get(cache_key)
        if inflight is None:
            async def _run():
                try:
                    # Each clip runs on its own: the lock below never covers a TTS
                    # network call, so a speculative prewarm clip cannot queue a
                    # live/urgent scene clip behind it. voice_inflight already
                    # deduplicates the same clip.
                    cached = voice_cache.get(cache_key)
                    if cached is not None:
                        return cached
                    provider = "charon"
                    audio = await gemini_voice.synthesize(resolved_segments) if scene_id == "alley" else None
                    if audio is None and scene_id == "alley":
                        provider = "fish"
                        audio = await fish_voice.synthesize(resolved_segments)
                    if audio is None:
                        provider = "local"
                        audio = await wait_for(speak_turkish(text, resolved_segments), 4)
                        if not playable_wav(audio):
                            raise RuntimeError("Invalid local speech audio")
                    async with voice_lock:
                        while len(voice_cache) >= 24:
                            voice_cache.pop(next(iter(voice_cache)))
                        voice_cache[cache_key] = (audio, provider)
                        return voice_cache[cache_key]
                finally:
                    voice_inflight.pop(cache_key, None)
            inflight = create_task(_run())
            voice_inflight[cache_key] = inflight
        return await shield(inflight)

    async def prewarm_narration(scene_id: str, text: str):
        chunks = split_voice_chunks(text, scene_id, directed=True)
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
        return FileResponse(ROOT / "room.html", headers={
            "Permissions-Policy": "microphone=(self), on-device-speech-recognition=(self)",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
                                       f"connect-src 'self'{ws_sources}; media-src 'self' data: blob:; "
                                       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        })

    @app.post("/")
    async def submit_room_form(request: Request):
        menu = request.query_params.get("menu")
        player = None if rooms and menu in {"start", "join"} else player_for(request)
        if player == "dm":
            raise HTTPException(403, "Karakteri kendi oyuncu koltuğunda oluştur.")
        if not same_origin(request):
            raise HTTPException(403, "İstek bu masadan gelmedi.")
        content_type = request.headers.get("content-type", "").split(";")[0]
        if content_type != "application/x-www-form-urlencoded" and not (rooms and menu == "start" and not content_type):
            raise HTTPException(415, "Karakter formu bekleniyor.")
        payload = bytearray()
        async for chunk in request.stream():
            payload.extend(chunk)
            if len(payload) > 2048:
                raise HTTPException(413, "Karakter formu çok uzun.")
        try:
            fields = parse_qs(payload.decode("utf-8"), max_num_fields=16, errors="strict")
            form = {key: values[0] for key, values in fields.items()}
        except ValueError:
            raise HTTPException(422, "Geçersiz karakter formu.") from None
        if rooms and menu in {"start", "join"}:
            code = await run_in_threadpool(rooms.start) if menu == "start" else form.get("code", "").strip()
            access = await run_in_threadpool(rooms.lookup, code)
            legacy_player = invite_players.get(code) if not access else None
            if not access and legacy_player is None:
                return RedirectResponse("/?menu=invalid", status_code=303)
            setup = menu == "start" or bool(access and access[1] == "guest")
            response = RedirectResponse("/?play=1&setup=1" if setup else "/?play=1", status_code=303)
            if access:
                response.set_cookie(ROOM_COOKIE, code, httponly=True, samesite="strict",
                                    secure=lan_ip is not None, max_age=31_536_000)
                response.delete_cookie(COOKIE)
            else:
                response.set_cookie(COOKIE, tokens[legacy_player], httponly=True,
                                    samesite="strict", secure=lan_ip is not None)
                response.delete_cookie(ROOM_COOKIE)
            return response
        try:
            await run_in_threadpool(store.rules.create_character, scoped_scene("alley"), player, form)
        except ValueError as error:
            return RedirectResponse("/?" + urlencode({"character": "invalid", "reason": str(error)}), status_code=303)
        return RedirectResponse("/?character=saved", status_code=303)

    @app.get("/room.css")
    def stylesheet():
        return FileResponse(ROOT / "room.css", media_type="text/css")

    @app.get("/room.js")
    def browser_code():
        return FileResponse(ROOT / "room.js", media_type="text/javascript")

    @app.get("/room-mic.js")
    def microphone_code():
        return FileResponse(ROOT / "room-mic.js", media_type="text/javascript")

    @app.get("/room-voice.js")
    def voice_code():
        return FileResponse(ROOT / "room-voice.js", media_type="text/javascript")

    @app.get("/scene-art.jpg")
    def scene_art():
        return FileResponse(ROOT / "REFERENCES" / "2026-12-08" / "V05.jpg")

    @app.get("/karanlik-gecit.png")
    def passage_art():
        return FileResponse(ROOT / "art" / "karanlik-gecit.png")

    @app.get("/oyuncu-portreleri.png")
    def portraits():
        return FileResponse(ROOT / "art" / "oyuncu-portreleri.png")

    @app.post("/api/join")
    def join(command: Join, response: Response):
        player = invite_players.get(command.code)
        if player is None:
            raise HTTPException(401, "Oda kodu geçersiz.")
        response.set_cookie(COOKIE, tokens[player], httponly=True, samesite="strict", secure=lan_ip is not None)
        response.delete_cookie(ROOM_COOKIE)
        return {"player": player, "label": PLAYERS[player]}

    @app.get("/api/state")
    def state(request: Request):
        player = player_for(request)
        scenes = []
        for scene_id, (title, _) in SCENES.items():
            try:
                scene = scoped_scene(scene_id)
                view = {"hp": None, "events": [], "can_attack": False} if player == "dm" else store.view(scene, player)
                view["messages"] = [describe_message(message) for message in store.table_messages(scene, player)]
            except PermissionError:
                continue
            projection = {"id": scene_id, "title": title,
                          "has_dialogue": can_use_darius_dialogue(scene, view["events"]), **view}
            narration = next((message for message in reversed(view["messages"])
                              if message["author"] == "dm"), None)
            if narration:
                names = {entity.id: entity.name for entity in scene_entities(scene_id, False)}
                projection["narration_speakers"] = list(dict.fromkeys(
                    names.get(actor, "DM") for actor, *_ in voice_segments(narration["text"], scene_id)
                ))
                projection["narration_parts"] = len(split_voice_chunks(narration["text"], scene_id, directed=True))
            projection["voice_floor"] = voice_floor.get(scene_id)
            if decide is not None:
                projection["can_attack"] = player != "dm" and store.attack_approved(scene, player)
            projection["target_fallen"] = projection.pop("hp") == 0
            projection["events"] = [public_outcome(event) for event in projection["events"]]
            story, pending = store.adventure.snapshot(scene)
            if story is not None:
                projection["adventure"] = story.public()
                projection["adventure"]["world_minute"] = store.world.minute(scene)
                if pending and pending["player"] == player:
                    projection["adventure"]["check_action"] = pending["action_id"]
                    projection["adventure"]["confirm"] = pending.get("confirm", False)
                if story.ending:
                    projection["can_attack"] = False
            if scene_id == "alley":
                projection["rules"] = store.rules.projection(scene, player)
            scenes.append(projection)
        with proposal_lock:
            if len(stalls) == 3:
                for view in scenes:
                    if view["id"] == "alley":
                        view["initiative"] = PACING_HINT
        shared = next((view["rules"]["party"] for view in scenes if view["id"] == "alley"), ())
        names = PLAYERS | {member["id"]: member["name"] for member in shared}
        for view in scenes:
            for message in view["messages"]:
                message["speaker"] = names[message["author"]]
        result = {"player": player, "label": names[player], "scenes": scenes, "ai_dm": decide is not None}
        room = getattr(request.state, "local_room", None)
        if room:
            result["local_room"] = room
            result["local_moves"] = list(LOCAL_ADVENTURE_ACTIONS)
        return result

    def can_use_darius_dialogue(scene, events):
        return has_darius_dialogue(scene.scene_id, events) and store.npc_can_speak(scene, "companion_darius")

    def visible_scene(scene_id: str, player: str) -> tuple[Scene, dict]:
        scene = scoped_scene(scene_id)
        try:
            return scene, store.view(scene, player)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None

    def roll(scene: Scene, player: str, key: str):
        try:
            return store.attack(scene, player, key, require_approval=decide is not None)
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
        if command.request_key.startswith(("internal-adventure:", "internal-relation:", "internal-world:")):
            raise HTTPException(422, "Bu kayıt anahtarı maceraya ayrılmış.")
        if scene_id not in SCENES:
            raise HTTPException(404, "Sahne bulunamadı.")
        if command.audience is not None and not set(command.audience) <= (set(PLAYERS) - {"dm"}):
            raise HTTPException(422, "Geçersiz kayıt kapsamı.")
        try:
            if relation := command.relationship:
                scene = scoped_scene(scene_id)
                if (command.kind != "fact" or command.level != 3 or command.world_shared
                        or not command.audience
                    or relation.npc_id not in store.combat_status(scene, relation.player_id,
                                                                   audience=(relation.player_id,))):
                    raise ValueError("Invalid relationship scope")
                record_id = store.memory.relationship(
                    scene, command.request_key, relation.npc_id, relation.player_id, relation.change,
                    command.content, audience=tuple(command.audience),
                )
                background.add_task(index_memory)
                return {"id": record_id}
            record_id = store.memory.remember(
                scoped_scene(scene_id), command.request_key, level=command.level, kind=command.kind,
                content=command.content, subjects=tuple(EntityRef(ref.kind, ref.id) for ref in command.subjects),
                audience=None if command.audience is None else tuple(command.audience),
                known_by=None if command.known_by is None else tuple(command.known_by),
                canon_key=command.canon_key, event_key=command.event_key, world_shared=command.world_shared,
            )
        except (PermissionError, ValueError):
            raise HTTPException(422, "Bu hafıza kaydı geçersiz veya mevcut kanonla çakışıyor.") from None
        background.add_task(index_memory)
        return {"id": record_id}

    @app.get("/api/scenes/{scene_id}/memory")
    def recall(scene_id: str, request: Request, q: Annotated[str, Field(max_length=300)] = ""):
        player = player_for(request)
        if scene_id not in SCENES:
            raise HTTPException(404, "Sahne bulunamadı.")
        scene = scoped_scene(scene_id)
        if player != "dm":
            visible_scene(scene_id, player)
        records = store.memory.retrieve(scene, q, viewers=(player,), local_dm=player == "dm")
        return [{"id": record.id, "session_id": record.session_id, "scene_id": record.scene_id,
                 "recorded_ns": record.recorded_ns,
                 **record.context()} for record in records]

    @app.post("/api/scenes/{scene_id}/table")
    def table_message(scene_id: str, command: TableMessage, request: Request):
        player = player_for(request)
        text = command.text.strip()
        if not text:
            raise HTTPException(422, "Masa mesajı boş olamaz.")
        try:
            scene = scoped_scene(scene_id)
            if command.request_key.startswith(("internal-turn:", "internal-adventure:", "internal-rules:")):
                raise HTTPException(422, "Geçersiz istek anahtarı.")
            managed = getattr(request.state, "local_room", None) is not None
            if command.local and (not managed or scene_id != "alley" or command.spoken
                                  or text not in LOCAL_ADVENTURE_ACTIONS):
                raise HTTPException(422, "Bu girdi yerel macera hamlesi olarak kullanılamaz.")
            if command.spoken and (command.channel == "table"
                                   or words(text) in QUIET
                                   or words(text).replace(" ", "") in {"haha", "hahaha", "hehe", "hehehe"}):
                store.table_messages(scene, player)
                return {"kind": "ignored"}
            # The turn lock only guards short state reads and atomic writes. The DM
            # decision is a blocking model call (12-35 s); holding the lock across it
            # stalled every other turn, roll and combat request in the room.
            with turn_lock:
                entry = store.post_table_message(scene, player, command.request_key, text,
                                                 revoke_attack=decide is not None and player != "dm" and not OOC.search(text))
                answered = (decide is None or player == "dm" or bool(OOC.search(text))
                            or store.has_table_reply(scene, f"internal-turn:{entry['id']}"))
            if not answered:
                try:
                    turn = build_turn(store, scene, player, text,
                                      spoken=command.spoken, alternatives=tuple(command.alternatives),
                                      current_message_id=entry["id"])
                    if (turn.adventure and turn.adventure.ending
                            and turn.intent.kind not in {"npc_speech", "question"}):
                        raise HTTPException(409, "Macera sona erdi. Sonrasını NPC'lerle konuşabilirsin.")
                    intent = turn.intent
                    alternates = (resolve(option, turn.entities()) for option in command.alternatives)
                    unclear_attack = command.spoken and intent.attack and any(
                        option.attack != intent.attack or option.target_id != intent.target_id
                        for option in alternates
                    )
                    decision = (Decision("Saldırmak istediğini duydum. Kimi hedefliyorsun?")
                                if unclear_attack else (local_adventure_dm if command.local else decide)(turn))
                except InvalidDMResponse:
                    if not managed:
                        raise HTTPException(503, "DM geçerli bir yanıt veremedi. Aynı hamleyi yeniden gönderebilirsin.") from None
                    decision = Decision("DM'nin yanıtı doğrulanamadı. Soruyu yeniden sorabilir veya Yerel hamleler ile devam edebilirsin.")
                except ModelUnavailable:
                    detail = "DM henüz yanıt veremedi. Hamlen bekliyor. Aynı hamleyi yeniden gönderebilirsin."
                    if managed:
                        detail += " İstersen Yerel hamleler ile devam edebilirsin."
                    raise HTTPException(503, detail) from None
                permitted = (not (turn.adventure and turn.adventure.ending)
                             and decision.allow_attack and turn.attack_odds is not None
                             and turn.intent.attack and turn.intent.target_id == decision.target_id)
                move = decision.adventure_move
                if command.spoken and move is not None:
                    step, risk, _ = move
                    if step != "withdraw":
                        move = (step, risk, True)
                with turn_lock:
                    # record_dm_decision re-checks internal-turn:<id> itself, so a
                    # duplicate retry cannot double-apply an approval.
                    store.record_dm_decision(scene, player, entry["id"], decision.narration,
                                             decision.target_id if permitted else None, move)
                schedule_prewarm(scene_id, decision.narration)
            notify_ws({"type": "refresh", "scene_id": scene_id})
            if hasattr(request.state, "playtest"):
                request.state.playtest.update(entry_id=entry["id"])
            return describe_message(entry)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None
        except ValueError:
            raise HTTPException(409, "Bu istek başka bir mesaj için kullanıldı.") from None

    @app.post("/api/scenes/{scene_id}/attack")
    def attack(scene_id: str, command: Attack, request: Request):
        player = player_for(request)
        scene, _ = visible_scene(scene_id, player)
        with proposal_lock:
            proposals.pop((scene_id, player), None)
            if command.request_key.startswith(("speech:", "internal-rules:")):
                raise HTTPException(422, "Geçersiz zar isteği.")
            outcome = public_outcome(roll(scene, player, command.request_key))
            notify_ws({"type": "refresh", "scene_id": scene_id})
            return outcome

    @app.post("/api/scenes/{scene_id}/adventure-check")
    def adventure_check(scene_id: str, command: AdventureCheck, request: Request, background: BackgroundTasks):
        player = player_for(request)
        scene, _ = visible_scene(scene_id, player)
        with turn_lock:
            try:
                result = store.adventure.resolve(scene, player, command.request_key, command.action_id)
            except ValueError:
                raise HTTPException(409, "Bu zar artık beklemiyor veya başka oyuncuya ait.") from None
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": scene_id})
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
                result = store.rules.start(scene, command.request_key, command.distance)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/action")
    def combat_action(scene_id: str, command: CombatInput, request: Request, background: BackgroundTasks):
        scene, player = mechanics_scene(scene_id, request)
        with turn_lock:
            try:
                result = store.rules.act(scene, player, command.request_key, command.action, command.target, command.feet)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        background.add_task(index_memory)
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/offer")
    def offer_check(scene_id: str, command: CheckOffer, request: Request):
        scene, _ = mechanics_scene(scene_id, request, dm_only=True)
        with turn_lock:
            try:
                result = store.rules.offer(scene, command.request_key, command.model_dump(exclude={"request_key"}))
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

    @app.post("/api/scenes/{scene_id}/rules/check")
    def resolve_check(scene_id: str, command: Attack, request: Request):
        scene, player = mechanics_scene(scene_id, request)
        with turn_lock:
            try:
                result = store.rules.resolve_check(scene, player, command.request_key)
            except ValueError as error:
                raise HTTPException(409, str(error)) from None
        notify_ws({"type": "refresh", "scene_id": scene_id})
        return result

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

    @app.get("/api/scenes/{scene_id}/narration/{message_id}.wav")
    async def spoken_narration(scene_id: str, message_id: int, request: Request, part: int | None = None):
        player = player_for(request)
        if scene_id not in SCENES:
            raise HTTPException(404, "Ses bulunamadı.")
        text = await run_in_threadpool(store.narration_text, scoped_scene(scene_id), player, message_id)
        if text is None:
            raise HTTPException(404, "Ses bulunamadı.")
        segments = None
        if part is not None:
            chunks = split_voice_chunks(text, scene_id, directed=True)
            if part < 0 or part >= len(chunks):
                raise HTTPException(404, "Ses parçası bulunamadı.")
            text, segments = chunks[part]
        try:
            audio, provider = await synthesize_clip(scene_id, text, segments)
            if hasattr(request.state, "playtest"):
                request.state.playtest.update(provider=provider, part=part)
        except (ImportError, OSError, RuntimeError, TimeoutError):
            if hasattr(request.state, "playtest"):
                request.state.playtest.update(provider="unavailable", part=part)
            raise HTTPException(503, "Yerel Türkçe ses açılamadı. Anlatımı yazıdan okuyabilirsin.") from None
        return Response(audio, media_type="audio/wav", headers={"X-Voice-Provider": provider})

    @app.post("/api/scenes/{scene_id}/voice-floor")
    async def take_voice_floor(scene_id: str, request: Request):
        nonlocal ws_loop
        if ws_loop is None:
            ws_loop = get_running_loop()
        player = player_for(request)
        try:
            messages = await run_in_threadpool(store.table_messages, scoped_scene(scene_id), player)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None
        cancel_prewarm(scene_id)
        voice_floor[scene_id] = {"token": secrets.token_urlsafe(9),
                                 "after": messages[-1]["id"] if messages else 0}
        signal = voice_waiters.pop(scene_id, None)
        if signal:
            signal.set()
        notify_ws({"type": "voice_floor", "scene_id": scene_id, "floor": voice_floor[scene_id]})
        return {"ok": True}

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
        await websocket.accept()
        ws_clients[websocket] = player
        ws_narration_demand[websocket] = False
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
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            ws_clients.pop(websocket, None)
            ws_narration_demand.pop(websocket, None)

    @app.get("/api/scenes/{scene_id}/voice-floor")
    async def hear_voice_floor(scene_id: str, request: Request, after: str = ""):
        player = player_for(request)
        try:
            await run_in_threadpool(store.table_messages, scoped_scene(scene_id), player)
        except PermissionError:
            raise HTTPException(404, "Sahne bulunamadı.") from None
        if voice_floor.get(scene_id, {}).get("token", "") == after:
            signal = voice_waiters.setdefault(scene_id, AsyncEvent())
            try:
                await wait_for(signal.wait(), 8)
            except TimeoutError:
                pass
            finally:
                # A timed-out waiter must not leave its (possibly already set) event
                # behind, or the next long poll returns at once on a stale signal.
                if voice_waiters.get(scene_id) is signal:
                    voice_waiters.pop(scene_id, None)
        return {"floor": voice_floor.get(scene_id)}

    @app.post("/api/scenes/{scene_id}/utterance")
    def utterance(scene_id: str, command: Utterance, request: Request):
        nonlocal pacing_progress
        player = player_for(request)
        scene, view = visible_scene(scene_id, player)
        result = classify(command.text, command.alternatives,
                          in_character=command.channel == "character", final=command.final)
        if (result == "ignored" and command.channel == "character" and command.final
                and can_use_darius_dialogue(scene, view["events"])
                and not command.text.rstrip().endswith(("...", "…"))
                and words(command.text) in {"su magaraya girsek mi", "magaraya girsek mi"}):
            return dialogue()
        if result == "ignored" and command.channel == "character" and command.final:
            intent = words(command.text)
            if not command.text.rstrip().endswith(("...", "…", "?")) and all(
                words(variant) == intent for variant in command.alternatives
            ):
                # The demo character's expertise and each scene's risk are server-authored.
                if player == "onur" and scene_id == "alley" and intent == "kapiya yaklasiyorum":
                    return {"kind": "observation", "message": "Kilit ustalığın sayesinde menteşelerin yeni yağlandığını fark ediyorsun."}
                if player == "onur" and intent == "ipi bagliyorum":
                    if scene_id == "secret":
                        return {"kind": "success", "message": "Bildiğin düğümü atıyorsun. Zar gerekmiyor."}
                    return {"kind": "risk", "message": "Geçitte tehdit var. Düğümü güvenli saymadan önce riski çözmek gerekiyor."}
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
                return {"kind": "confirm", "token": proposal.token,
                        "message": "Hedefe saldırmak mı istiyorsun?"}
            if result == "attack":
                proposals.pop(slot, None)
                outcome = roll_from_speech(scene, player, "speech:" + command.request_key)
                notify_ws({"type": "refresh", "scene_id": scene_id})
                return outcome
            if (result == "ignored" and scene_id == "alley" and command.channel == "character"
                    and words(command.text) in STALL_PHRASES
                    and all(words(option) in STALL_PHRASES for option in command.alternatives)
                    and not any(key[0] == scene_id and not pending.completed and pending.expires_at > monotonic()
                                for key, pending in proposals.items())):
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
                    cue = PACING_HINT if len(stalls) == 2 else {"kind": "ignored"}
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


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("local-room.sqlite"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--lan-ip", type=IPv4Address, help="Private IPv4 address for the two-device HTTPS rehearsal")
    parser.add_argument("--tls-cert", type=Path, help="Certificate trusted by both rehearsal devices")
    parser.add_argument("--tls-key", type=Path, help="Local TLS private key")
    default = scene_for("alley")
    parser.add_argument("--world-id", default=default.world_id)
    parser.add_argument("--campaign-id", default=default.campaign_id)
    parser.add_argument("--session-id", default=default.session_id)
    parser.add_argument("--adventure", action="store_true", help="Play the Karanlik Gecit mini-adventure")
    model_options = parser.add_mutually_exclusive_group()
    model_options.add_argument("--ollama-model", help="Installed model on local Ollama")
    model_options.add_argument("--cloud-dm", choices=["gemini", "groq"], help="Use a confirmed free cloud account")
    model_options.add_argument("--local-model", type=Path, help="Existing local Transformers model directory")
    parser.add_argument("--gemini-model", choices=["gemini-3.5-flash-lite", "gemini-3.8-flash"],
                        help="Select a verified Gemini model on a confirmed free account")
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
    codes = {player: secrets.token_urlsafe(18) for player in PLAYERS}
    decide = local_dm
    if args.cloud_dm:
        from cloud_dm import cloud_chat
        try:
            model, chat = cloud_chat(args.cloud_dm, gemini_model=args.gemini_model)
        except ModelUnavailable as error:
            parser.error(str(error))
        decide = make_dm(model, chat)
    elif args.local_model:
        from local_model import transformers_chat
        decide = make_dm(args.local_model.name, transformers_chat(args.local_model.resolve()))
    elif args.ollama_model:
        decide = make_dm(args.ollama_model)
    if args.adventure and decide is local_dm:
        parser.error("Macera için --cloud-dm gemini veya yapılandırılmış bir yerel üretim modeli seç.")
    lan_ip = str(args.lan_ip) if args.lan_ip else None
    app = create_app(GameStore(args.db), codes, decide=decide, room_scope=room_scope, adventure=args.adventure,
                     lan_ip=lan_ip)
    host, scheme = (lan_ip, "https") if lan_ip else ("127.0.0.1", "http")
    print(f"Vaelthar {scheme}://{host}:{args.port}", flush=True)
    for player, code in codes.items():
        print(f"{PLAYERS[player]}: {code}", flush=True)
    uvicorn.run(app, host=host, port=args.port, ssl_certfile=args.tls_cert, ssl_keyfile=args.tls_key)


if __name__ == "__main__":
    main()
