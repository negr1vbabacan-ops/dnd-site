"""Seat roster for a Vaelthar table.

The room used to be two hard-coded seats ("onur" = host, "guest" = one friend).
Everything that needs to know *who may sit where* now reads it from here, so the
same code serves a legacy two-player table and a four-player one:

* :func:`roster` turns the invite codes handed to :func:`room_app.create_app` into
  an ordered, validated seat tuple (host included, never more than
  :data:`MAX_SEATS`).
* :func:`audience` answers "which seats may see this scene", which is the single
  authorization rule the HTTP routes, the websocket fan-out and the rules engine
  all share.

Seat ids are stable strings, never indexes: an existing two-player room keeps the
ids "onur" and "guest", so old rows, old cookies and old tests stay valid.
"""

from threading import Lock
from time import monotonic

#: Canonical display/turn order. The host is always first.
SEAT_ORDER = ("onur", "guest", "p3", "p4")

#: Hard ceiling for one table. A fifth identity is refused instead of queued.
MAX_SEATS = 4

#: A table is built with at least two seats (the second one stays open for a friend).
MIN_SEATS = 2

#: Seated players needed to open the table. One player may play alone; the
#: other seats stay free and can still be taken while the table plays (drop-in).
MIN_PLAYERS_TO_START = 1

#: Seconds of silence after which the table goes on without waiting for a seat's player.
GONE_AFTER = 60

#: Two seats are what every existing room was built with; a room that has no
#: seat rows of its own (created before seats were explicit) still gets this.
LEGACY_SEATS = ("onur", "guest")

#: The seat that opens the table and owns the private scene.
HOST = "onur"

LABELS = {
    "onur": "Öncü",
    "guest": "Yol arkadaşı",
    "p3": "Maceracı 3",
    "p4": "Maceracı 4",
    "dm": "DM",
}

#: V9 portrait classes already present in room.css ("mira"/"thorne" were added
#: for the two seats that were never filled). No new artwork is introduced.
ART = {"onur": "onur", "guest": "guest", "p3": "mira", "p4": "thorne"}

#: Scene ids the room knows. "alley" is the shared table; "secret" is the
#: host's private scene ("ÖZEL SAHNE · YALNIZ SEN").
SHARED_SCENES = ("alley",)
PRIVATE_SCENES = {"secret": HOST}
SCENE_TITLES = {"alley": "Karanlık geçit", "secret": "Özel görüşme"}


def label(seat: str) -> str:
    return LABELS.get(seat, seat)


def art(seat: str) -> str:
    return ART.get(seat, seat)


def roster(seats) -> tuple[str, ...]:
    """Return ``seats`` as a validated, canonically ordered tuple.

    Raises :class:`ValueError` for an unknown seat, a duplicate, a missing host or
    a table wider than :data:`MAX_SEATS` so a caller can never build a room it
    cannot authorize.
    """
    requested = tuple(seats)
    if len(set(requested)) != len(requested):
        raise ValueError("Each seat may be listed once")
    unknown = [seat for seat in requested if seat not in SEAT_ORDER]
    if unknown:
        raise ValueError(f"Unknown seat: {unknown[0]}")
    if HOST not in requested:
        raise ValueError("The table needs its host seat")
    if len(requested) < MIN_SEATS:
        raise ValueError(f"A table holds at least {MIN_SEATS} seats")
    if len(requested) > MAX_SEATS:
        raise ValueError(f"A table holds at most {MAX_SEATS} seats")
    return tuple(seat for seat in SEAT_ORDER if seat in requested)


def audience(scene_id: str, seats) -> tuple[str, ...]:
    """Seats authorized to read a scene. Empty tuple means "nobody".

    This is the one place the privacy rule lives: adding a seat to the table adds
    it to the shared scene only, never to somebody else's private scene.
    """
    table = roster(seats)
    if scene_id.startswith("secret") or scene_id in PRIVATE_SCENES:
        # "secret" is the host's; "secret-<seat>" belongs to that seat alone. An
        # unrecognized suffix belongs to nobody rather than falling back to the host.
        owner = PRIVATE_SCENES.get(scene_id) or (scene_id[len("secret-") :] if scene_id.startswith("secret-") else None)
        return (owner,) if owner in table else ()
    if scene_id in SHARED_SCENES or scene_id.startswith("alley"):
        return table
    return ()


def known(scene_id: str, seats) -> bool:
    table = roster(seats)
    if scene_id in SCENE_TITLES:
        return bool(audience(scene_id, table))
    return False


#: Live sockets per (room key, seat). A self-service room is served by its own
#: app instance, so the join form and the sockets that belong to that room live
#: in different closures; this registry is the one place both can see whether a
#: chair is actually occupied right now. Counts, not flags: two races cannot
#: leave a seat stuck as "occupied" after both sockets are gone.
_LIVE: dict[tuple[str, str], int] = {}
_LIVE_LOCK = Lock()
#: Last sign of life per (room key, seat): a request, or the moment a socket closed.
#: A chair with no record yet (server just restarted) counts from process start, so
#: nobody is called absent before they had time to reconnect.
_SEEN: dict[tuple[str, str], float] = {}
_STARTED = monotonic()


def occupy(room_key: str, seat: str) -> None:
    with _LIVE_LOCK:
        _LIVE[(room_key, seat)] = _LIVE.get((room_key, seat), 0) + 1


def release(room_key: str, seat: str) -> None:
    with _LIVE_LOCK:
        left = _LIVE.get((room_key, seat), 0) - 1
        if left > 0:
            _LIVE[(room_key, seat)] = left
        else:
            _LIVE.pop((room_key, seat), None)
        _SEEN[(room_key, seat)] = monotonic()


def touch(room_key: str, seat: str) -> None:
    """The seat's own browser just asked for something: it is here, socket or not."""
    with _LIVE_LOCK:
        _SEEN[(room_key, seat)] = monotonic()


def away_seconds(room_key: str, seat: str) -> float | None:
    """How long the seat has been silent; None while it holds a live socket."""
    with _LIVE_LOCK:
        if _LIVE.get((room_key, seat), 0) > 0:
            return None
        return monotonic() - _SEEN.get((room_key, seat), _STARTED)


def occupied(room_key: str, seat: str) -> bool:
    with _LIVE_LOCK:
        return _LIVE.get((room_key, seat), 0) > 0


def live_rooms() -> dict[tuple[str, str], int]:
    """Snapshot for diagnostics and tests; never used to authorize a request."""
    with _LIVE_LOCK:
        return dict(_LIVE)


def turn_owner(seats) -> str:
    """Who the bare "attack" gate belongs to.

    A two-seat demo table keeps its single active seat (that is the behaviour the
    shipped tests pin). From three seats on, the turn belongs to the table and the
    encounter's own initiative decides; ``"*"`` is ``GameStore``'s marker for it.
    """
    return next(iter(roster(seats))) if len(roster(seats)) <= 2 else "*"
