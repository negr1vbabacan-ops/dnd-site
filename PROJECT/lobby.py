"""Lobby of one table: who sits where, who is ready, and what only they may see.

The lobby is the waiting room in front of the shared scene (DX09): up to
:data:`seats.MAX_SEATS` players gather, each marks themself ready, and the host
(Öncü) opens the table once at least :data:`seats.MIN_SEATS` seated players are
all ready. Players who arrive later still join while the table is playing
(drop-in), as long as a seat is free.

Every seat also keeps private Session 0 notes here: the character's secret and the
player's lines and veils (DX10, DX16). They are the reason this module exists as a
separate surface: :meth:`Lobby.view` hands a seat its *own* notes only, the DM
observer gets all of them, and nothing private ever travels in a broadcast frame
(the websocket only says "lobby changed"; every client re-reads its own view).
"""

import time

import seats as seat_model

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS table_lobby (
        room_key TEXT NOT NULL, seat TEXT NOT NULL,
        ready INTEGER NOT NULL DEFAULT 0,
        secret TEXT NOT NULL DEFAULT '', lines TEXT NOT NULL DEFAULT '', veils TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (room_key, seat)
    )""",
    """CREATE TABLE IF NOT EXISTS table_lobby_phase (
        room_key TEXT PRIMARY KEY, phase TEXT NOT NULL, started_by TEXT, started_at INTEGER
    )""",
)

#: Private note fields and their length limits.
PRIVATE_FIELDS = {"secret": 500, "lines": 300, "veils": 300}

LOBBY, PLAYING = "lobby", "playing"


def clean(value, limit):
    if not isinstance(value, str):
        raise ValueError("Not metni geçersiz.")
    text = value.strip()
    if len(text) > limit or not text.replace("\n", " ").isprintable():
        raise ValueError("Not metni geçersiz.")
    return text


class Lobby:
    def __init__(self, transaction, room_key, roster):
        self.transaction = transaction
        self.room_key = room_key
        self.roster = seat_model.roster(roster)
        with transaction(write=True) as db:
            for statement in SCHEMA:
                db.execute(statement)

    def _row(self, db, seat):
        db.execute("INSERT OR IGNORE INTO table_lobby (room_key, seat) VALUES (?, ?)", (self.room_key, seat))
        return db.execute("SELECT * FROM table_lobby WHERE room_key=? AND seat=?", (self.room_key, seat)).fetchone()

    def _seat(self, seat):
        if seat not in self.roster:
            raise PermissionError(seat)

    def phase(self):
        with self.transaction() as db:
            row = db.execute("SELECT phase FROM table_lobby_phase WHERE room_key=?", (self.room_key,)).fetchone()
        return row["phase"] if row else LOBBY

    def set_ready(self, seat, ready):
        self._seat(seat)
        with self.transaction(write=True) as db:
            self._row(db, seat)
            db.execute("UPDATE table_lobby SET ready=? WHERE room_key=? AND seat=?",
                       (1 if ready else 0, self.room_key, seat))

    def set_private(self, seat, fields):
        self._seat(seat)
        unknown = set(fields) - set(PRIVATE_FIELDS)
        if unknown or not fields:
            raise ValueError("Bilinmeyen not alanı.")
        values = {key: clean(value, PRIVATE_FIELDS[key]) for key, value in fields.items()}
        with self.transaction(write=True) as db:
            self._row(db, seat)
            for key, value in values.items():
                # Column names come from PRIVATE_FIELDS only, never from the request.
                db.execute(f"UPDATE table_lobby SET {key}=? WHERE room_key=? AND seat=?",
                           (value, self.room_key, seat))

    def leave(self, seat):
        """A seat that left is no longer ready (its private notes stay its own)."""
        if seat in self.roster:
            with self.transaction(write=True) as db:
                db.execute("UPDATE table_lobby SET ready=0 WHERE room_key=? AND seat=?", (self.room_key, seat))

    def blocker(self, present):
        """Why the table cannot open yet, or None when it can."""
        seated = [seat for seat in self.roster if seat in present]
        if len(seated) < seat_model.MIN_SEATS:
            return f"Masayı açmak için en az {seat_model.MIN_SEATS} oyuncu gerekiyor."
        with self.transaction() as db:
            ready = {row["seat"] for row in db.execute(
                "SELECT seat FROM table_lobby WHERE room_key=? AND ready=1", (self.room_key,))}
        waiting = [seat_model.label(seat) for seat in seated if seat not in ready]
        if waiting:
            return "Hazır olmayan: " + ", ".join(waiting) + "."
        return None

    def start(self, seat, present):
        if seat != seat_model.HOST:
            raise PermissionError("Masayı yalnız Öncü açar.")
        reason = self.blocker(present)
        if reason:
            raise ValueError(reason)
        with self.transaction(write=True) as db:
            db.execute("""INSERT INTO table_lobby_phase VALUES (?, ?, ?, ?)
                ON CONFLICT(room_key) DO UPDATE SET phase=excluded.phase, started_by=excluded.started_by,
                started_at=excluded.started_at""", (self.room_key, PLAYING, seat, int(time.time())))

    def view(self, viewer, *, taken, present, connected):
        """What ``viewer`` may see of the lobby.

        ``taken``: seats somebody holds; ``present``: seats at the table;
        ``connected``: seats with a live socket right now.
        """
        with self.transaction() as db:
            rows = {row["seat"]: row for row in db.execute(
                "SELECT * FROM table_lobby WHERE room_key=?", (self.room_key,))}
            phase_row = db.execute("SELECT phase FROM table_lobby_phase WHERE room_key=?",
                                   (self.room_key,)).fetchone()
        phase = phase_row["phase"] if phase_row else LOBBY
        seats = []
        for seat in self.roster:
            row = rows.get(seat)
            seats.append({
                "id": seat, "label": seat_model.label(seat), "art": seat_model.art(seat),
                "host": seat == seat_model.HOST,
                "taken": seat in taken or seat in present,
                "present": seat in present,
                "connected": seat in connected,
                "ready": bool(row and row["ready"]),
                "you": seat == viewer,
                # Only *whether* a secret exists is table knowledge (it tells the
                # host who still has Session 0 homework), never its text.
                "has_secret": bool(row and row["secret"]),
            })
        result = {
            "phase": phase,
            "seats": seats,
            "max": seat_model.MAX_SEATS,
            "min": seat_model.MIN_SEATS,
            "free": sum(1 for seat in seats if not seat["taken"]),
        }
        if viewer == "dm":
            result["private"] = {seat: {key: rows[seat][key] for key in PRIVATE_FIELDS}
                                 for seat in self.roster if seat in rows}
        elif viewer in self.roster:
            row = rows.get(viewer)
            result["mine"] = {key: (row[key] if row else "") for key in PRIVATE_FIELDS}
            result["mine"]["ready"] = bool(row and row["ready"])
        if viewer == seat_model.HOST and phase == LOBBY:
            result["start_blocker"] = self.blocker(present)
            result["can_start"] = result["start_blocker"] is None
        return result
