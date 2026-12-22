"""Persistent credentials and dispatch for self-service local tables.

A room used to be exactly two credentials: the host code and one derived guest
code. A table now has up to :data:`seats.MAX_SEATS` seats and every seat gets its
own derived code, so four different people can join with four different codes and
one seat's code never resolves to another seat.

A room created before seats were explicit (a *legacy* room) keeps the two
credentials it always had: its rows in ``local_rooms`` are still read first.

Codes stay derived from the host code and are never stored in clear text: the host
already holds its own code, so it can always recompute and share the other seats'
codes, and the database keeps containing only SHA-256 hashes.
"""

import secrets
from functools import lru_cache
from hashlib import sha256
from threading import Lock

from openings import DEFAULT_OPENING, pick_opening
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection

import seats as seat_model

ROOM_COOKIE = "vaelthar_local_room"


def digest(code):
    return sha256(code.encode("utf-8")).hexdigest()


def seat_code(host_code, seat):
    """Code for one seat. "guest" keeps the exact value the two-seat room used."""
    if seat == seat_model.HOST:
        return host_code
    return digest(f"{seat}:" + host_code)[:24]


#: Unambiguous characters for the spoken/typed room code (no 0/O, 1/I/L).
LOBBY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LOBBY_LENGTH = 6


def lobby_code(host_code):
    """The one room code friends type in. Derived like the seat codes, never stored.

    Six characters from :data:`LOBBY_ALPHABET`, shown as ``ABC-DEF``. It only ever
    *assigns* a free seat; the credential the player keeps is a separate random
    token, so knowing the room code never lets anyone into a seat already taken.
    """
    value = int(digest("lobby:" + host_code), 16)
    chars = []
    for _ in range(LOBBY_LENGTH):
        value, index = divmod(value, len(LOBBY_ALPHABET))
        chars.append(LOBBY_ALPHABET[index])
    raw = "".join(chars)
    return raw[:3] + "-" + raw[3:]


def normalize_lobby(code):
    """``abc def``, ``ABC-DEF`` and ``abcdef`` all mean the same room code."""
    raw = "".join(ch for ch in (code or "").upper() if ch not in " -_")
    if len(raw) != LOBBY_LENGTH or any(ch not in LOBBY_ALPHABET for ch in raw):
        return None
    return raw


class TableFull(Exception):
    """Every seat of the table already belongs to somebody."""


def guest_code(host_code):
    return seat_code(host_code, "guest")


def codes_for(host_code, seats=None):
    """Every shareable code of a table, keyed by seat."""
    table = seat_model.roster(seats or seat_model.SEAT_ORDER)
    return {seat: seat_code(host_code, seat) for seat in table}


#: Room and seat credentials. ``schema.py`` creates these too, so a campaign file
#: is complete at its version even before a self-service room is opened.
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS local_rooms (
        id TEXT PRIMARY KEY, host_hash TEXT NOT NULL UNIQUE, guest_hash TEXT NOT NULL UNIQUE
    )""",
    # Additive: a room's seats and their code hashes. Legacy rooms have no
    # row here and are read through local_rooms exactly as before.
    """CREATE TABLE IF NOT EXISTS local_room_seats (
        room_id TEXT NOT NULL, seat TEXT NOT NULL, code_hash TEXT NOT NULL UNIQUE,
        PRIMARY KEY (room_id, seat)
    )""",
    # The room code (hashed, normalized) that hands out free seats.
    """CREATE TABLE IF NOT EXISTS local_room_lobby (
        room_id TEXT PRIMARY KEY, lobby_hash TEXT NOT NULL UNIQUE
    )""",
    # Who holds which seat. A row with a code_hash was claimed through the
    # room code and that hash is the holder's own credential; a row without
    # one was entered with a host-shared seat code. No row: the seat is free.
    """CREATE TABLE IF NOT EXISTS local_room_members (
        room_id TEXT NOT NULL, seat TEXT NOT NULL, code_hash TEXT UNIQUE,
        PRIMARY KEY (room_id, seat)
    )""",
)
#: Where a table's campaign opens (``openings.py``) and how many players the host asked
#: for. Rooms created before openings existed have no row: they opened in Karanlık Geçit.
WORLD_SCHEMA = """CREATE TABLE IF NOT EXISTS local_room_worlds (
    room_id TEXT PRIMARY KEY, opening TEXT NOT NULL, party INTEGER NOT NULL
)"""


class LocalRooms:
    def __init__(self, transaction):
        self.transaction = transaction
        with transaction(write=True) as db:
            for statement in (*SCHEMA, WORLD_SCHEMA):
                db.execute(statement)

    def start(self, table=seat_model.SEAT_ORDER, *, party=None, opening=None):
        """Create a table and return its host code. Its campaign opens in a corner of the
        world the latest table did not use. ``party``: players the host expects (default: every seat).
        ``opening``: a corner chosen by name (a preview scene) instead of the rotation.

        Raises ``ValueError`` when the seats are unknown, duplicated, lack the host,
        or exceed :data:`seats.MAX_SEATS`: a fifth seat cannot be created, so a
        fifth player has nothing to join with.
        """
        roster = seat_model.roster(table)
        code = secrets.token_urlsafe(18)
        room_id = secrets.token_hex(12)
        with self.transaction(write=True) as db:
            db.execute(
                "INSERT INTO local_rooms VALUES (?, ?, ?)", (room_id, digest(code), digest(seat_code(code, "guest")))
            )
            for seat in roster:
                db.execute(
                    "INSERT INTO local_room_seats VALUES (?, ?, ?)", (room_id, seat, digest(seat_code(code, seat)))
                )
            db.execute(
                "INSERT INTO local_room_lobby VALUES (?, ?)", (room_id, digest(normalize_lobby(lobby_code(code))))
            )
            db.execute("INSERT INTO local_room_members VALUES (?, ?, NULL)", (room_id, seat_model.HOST))
            played = [
                row["opening"] or DEFAULT_OPENING
                for row in db.execute(
                    """SELECT opening FROM local_rooms LEFT JOIN local_room_worlds ON room_id=id
                    WHERE id<>? ORDER BY local_rooms.rowid""",
                    (room_id,),
                )
            ]
            db.execute(
                "INSERT INTO local_room_worlds VALUES (?, ?, ?)",
                (room_id, opening or pick_opening(played), party or len(roster)),
            )
        return code

    def world(self, room_id):
        """``(opening id, expected players)`` of a room."""
        with self.transaction() as db:
            row = db.execute("SELECT opening, party FROM local_room_worlds WHERE room_id=?", (room_id,)).fetchone()
        return (row["opening"], row["party"]) if row else (DEFAULT_OPENING, len(self.seats(room_id)))

    def ensure_lobby(self, room_id, host_code):
        """Give a room created before room codes existed its room code (idempotent)."""
        with self.transaction(write=True) as db:
            db.execute(
                "INSERT OR IGNORE INTO local_room_lobby VALUES (?, ?)",
                (room_id, digest(normalize_lobby(lobby_code(host_code)))),
            )
            db.execute("INSERT OR IGNORE INTO local_room_members VALUES (?, ?, NULL)", (room_id, seat_model.HOST))

    def lobby_room(self, code):
        """Room id behind a room code, or None."""
        raw = normalize_lobby(code)
        if raw is None:
            return None
        with self.transaction() as db:
            row = db.execute("SELECT room_id FROM local_room_lobby WHERE lobby_hash=?", (digest(raw),)).fetchone()
        return row["room_id"] if row else None

    def claim(self, code):
        """Seat the bearer of a room code in the first free seat.

        Returns ``(credential, room_id, seat)``; the credential is new, random and
        only its hash is stored, so it is what the player's cookie keeps and what
        brings them back to *this* seat after a dropped connection. Returns None for
        a code that is not a room code. Raises :class:`TableFull` when every seat is
        taken: a fifth player is refused, never queued and never seated on top of
        somebody else.
        """
        raw = normalize_lobby(code)
        if raw is None:
            return None
        credential = secrets.token_urlsafe(18)
        # BEGIN IMMEDIATE: two friends typing the code at the same moment are
        # serialized here and cannot both land in the same chair.
        with self.transaction(write=True) as db:
            row = db.execute("SELECT room_id FROM local_room_lobby WHERE lobby_hash=?", (digest(raw),)).fetchone()
            if row is None:
                return None
            room_id = row["room_id"]
            table = (
                self._order(
                    {
                        item["seat"]
                        for item in db.execute("SELECT seat FROM local_room_seats WHERE room_id=?", (room_id,))
                    }
                )
                or seat_model.LEGACY_SEATS
            )
            taken = {
                item["seat"] for item in db.execute("SELECT seat FROM local_room_members WHERE room_id=?", (room_id,))
            }
            free = [seat for seat in table if seat != seat_model.HOST and seat not in taken]
            if not free:
                raise TableFull(room_id)
            db.execute("INSERT INTO local_room_members VALUES (?, ?, ?)", (room_id, free[0], digest(credential)))
        return credential, room_id, free[0]

    def mark_member(self, room_id, seat):
        """A seat entered with its host-shared code is taken from now on."""
        with self.transaction(write=True) as db:
            db.execute("INSERT OR IGNORE INTO local_room_members VALUES (?, ?, NULL)", (room_id, seat))

    def release(self, room_id, seat):
        """Free a seat that its holder explicitly left. The host's chair is never freed.

        A claimed credential stops working; a host-shared seat code keeps working
        (the host can always re-seat a friend who lost their device).
        """
        if seat == seat_model.HOST:
            return
        with self.transaction(write=True) as db:
            db.execute("DELETE FROM local_room_members WHERE room_id=? AND seat=?", (room_id, seat))

    def members(self, room_id):
        with self.transaction() as db:
            return {
                row["seat"] for row in db.execute("SELECT seat FROM local_room_members WHERE room_id=?", (room_id,))
            }

    def lookup(self, code):
        """Resolve a code to ``(room_id, seat, seats)``; None when it matches nothing."""
        if not code or len(code) > 128:
            return None
        key = digest(code)
        with self.transaction() as db:
            row = db.execute(
                "SELECT id, host_hash FROM local_rooms WHERE host_hash=? OR guest_hash=?", (key, key)
            ).fetchone()
            if row:
                seat = seat_model.HOST if row["host_hash"] == key else "guest"
                found = {
                    item["seat"]
                    for item in db.execute("SELECT seat FROM local_room_seats WHERE room_id=?", (row["id"],))
                }
                return row["id"], seat, self._order(found) if found else seat_model.LEGACY_SEATS
            row = db.execute("SELECT room_id, seat FROM local_room_seats WHERE code_hash=?", (key,)).fetchone()
            if row is None:
                row = db.execute("SELECT room_id, seat FROM local_room_members WHERE code_hash=?", (key,)).fetchone()
            if row is None:
                return None
            found = {
                item["seat"]
                for item in db.execute("SELECT seat FROM local_room_seats WHERE room_id=?", (row["room_id"],))
            }
        return row["room_id"], row["seat"], self._order(found)

    @staticmethod
    def _order(found):
        return tuple(seat for seat in seat_model.SEAT_ORDER if seat in found)

    def seats(self, room_id):
        """Seats of a room, canonically ordered; a legacy room reports its two."""
        with self.transaction() as db:
            rows = db.execute("SELECT seat FROM local_room_seats WHERE room_id=?", (room_id,)).fetchall()
        found = {row["seat"] for row in rows}
        return self._order(found) if found else seat_model.LEGACY_SEATS


class RoomDispatch:
    def __init__(self, app, rooms, factory):
        self.app = app
        self.rooms = rooms
        self.table = lru_cache(maxsize=24)(factory)
        self.lock = Lock()
        #: Rooms whose room code row is known to exist (saves a write per request).
        self.lobbies = set()

    def load_table(self, room_id, seats):
        with self.lock:
            return self.table(room_id, seats)

    async def __call__(self, scope, receive, send):
        if scope["type"] in {"http", "websocket"}:
            request = HTTPConnection(scope)
            path = scope["path"]
            game_request = (scope["type"] == "websocket" and path == "/api/ws") or (
                scope["type"] == "http"
                and (
                    (path.startswith("/api/") and path not in {"/api/join", "/api/worlds", "/api/worlds/return-code"})
                    or (path == "/" and scope.get("method") == "POST" and "menu" not in request.query_params)
                )
            )
            code = request.cookies.get(ROOM_COOKIE) if game_request else None
            access = await run_in_threadpool(self.rooms.lookup, code) if code else None
            if access:
                room_id, seat, seats = access
                table = await run_in_threadpool(self.load_table, room_id, seats)
                # Only the keys a seat may know: the room id and its own seat. The
                # table's width arrives in the state payload, not here, and the other
                # seats' codes belong to the host alone.
                room = {"id": room_id, "seat": seat}
                if seat == seat_model.HOST:
                    # Only the host holds the room code, so only the host can derive
                    # (and therefore share) the other seats' codes.
                    room.update(
                        host_code=code,
                        seat_codes=codes_for(code, seats),
                        guest_code=guest_code(code),
                        room_code=lobby_code(code),
                    )
                    if room_id not in self.lobbies:
                        await run_in_threadpool(self.rooms.ensure_lobby, room_id, code)
                        self.lobbies.add(room_id)
                state = {**scope.get("state", {}), "local_room": room}
                await table({**scope, "state": state}, receive, send)
                return
        await self.app(scope, receive, send)
