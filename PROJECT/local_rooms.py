"""Persistent credentials and dispatch for self-service local tables."""

from functools import lru_cache
from hashlib import sha256
import secrets
from threading import Lock

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection

ROOM_COOKIE = "vaelthar_local_room"


def digest(code):
    return sha256(code.encode("utf-8")).hexdigest()


def guest_code(host_code):
    return digest("guest:" + host_code)[:24]


class LocalRooms:
    def __init__(self, transaction):
        self.transaction = transaction
        with transaction(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS local_rooms (
                id TEXT PRIMARY KEY, host_hash TEXT NOT NULL UNIQUE, guest_hash TEXT NOT NULL UNIQUE
            )""")

    def start(self):
        code = secrets.token_urlsafe(18)
        with self.transaction(write=True) as db:
            db.execute("INSERT INTO local_rooms VALUES (?, ?, ?)",
                       (secrets.token_hex(12), digest(code), digest(guest_code(code))))
        return code

    def lookup(self, code):
        if not code or len(code) > 128:
            return None
        key = digest(code)
        with self.transaction() as db:
            row = db.execute("SELECT id, host_hash FROM local_rooms WHERE host_hash=? OR guest_hash=?",
                             (key, key)).fetchone()
        if row:
            return row["id"], "onur" if row["host_hash"] == key else "guest"


class RoomDispatch:
    def __init__(self, app, rooms, factory):
        self.app = app
        self.rooms = rooms
        self.table = lru_cache(maxsize=24)(factory)
        self.lock = Lock()

    def load_table(self, room_id):
        with self.lock:
            return self.table(room_id)

    async def __call__(self, scope, receive, send):
        if scope["type"] in {"http", "websocket"}:
            request = HTTPConnection(scope)
            path = scope["path"]
            game_request = (
                (scope["type"] == "websocket" and path == "/api/ws")
                or (scope["type"] == "http" and (
                    (path.startswith("/api/") and path != "/api/join")
                    or (path == "/" and scope.get("method") == "POST" and "menu" not in request.query_params)
                ))
            )
            code = request.cookies.get(ROOM_COOKIE) if game_request else None
            access = await run_in_threadpool(self.rooms.lookup, code) if code else None
            if access:
                room_id, seat = access
                table = await run_in_threadpool(self.load_table, room_id)
                room = {"id": room_id, "seat": seat}
                if seat == "onur":
                    room.update(host_code=code, guest_code=guest_code(code))
                state = {**scope.get("state", {}), "local_room": room}
                await table({**scope, "state": state}, receive, send)
                return
        await self.app(scope, receive, send)
