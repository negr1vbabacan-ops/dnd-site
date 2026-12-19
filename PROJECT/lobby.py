"""Lobby of one table: who sits where, who is ready, and what only they may see.

The lobby is the waiting room in front of the shared scene (DX09): up to
:data:`seats.MAX_SEATS` players gather, each marks themself ready, and the host
(Öncü) opens the table once at least :data:`seats.MIN_SEATS` seated players are
all ready. Players who arrive later still join while the table is playing
(drop-in), as long as a seat is free.

Session 0 happens here too, in two kinds of data with one owner each:

* **Character package** (hook, secret, NPC bond, player bonds, personal clock) has a
  single source of truth: :class:`character_memory.CharacterMemory`. The lobby only
  validates the seat and forwards; it stores no copy, so the DM context, the decision
  ledger and the lobby all read the same row (DX10).
* **Table safety** (lines and veils, DX16) is about the *player*, not the character,
  and lives in ``table_lobby`` next to the ready flag.

:meth:`Lobby.view` hands a seat its *own* hook, secret and notes only, the DM
observer gets all of them, and nothing private ever travels in a broadcast frame
(the websocket only says "lobby changed"; every client re-reads its own view).
Player bonds are table knowledge (P3) and every seat sees them.
"""

import time

import seats as seat_model
from character_memory import BOND_QUESTIONS, NPC_BOND_KINDS

# No secret column: the character's secret belongs to character_memory alone.
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS table_lobby (
        room_key TEXT NOT NULL, seat TEXT NOT NULL,
        ready INTEGER NOT NULL DEFAULT 0,
        lines TEXT NOT NULL DEFAULT '', veils TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (room_key, seat)
    )""",
    """CREATE TABLE IF NOT EXISTS table_lobby_phase (
        room_key TEXT PRIMARY KEY, phase TEXT NOT NULL, started_by TEXT, started_at INTEGER
    )""",
)

#: Private table-safety fields (DX16) and their length limits.
PRIVATE_FIELDS = {"lines": 300, "veils": 300}

#: Session 0's first line (DX07).
SESSION_ZERO_LINE = "Dünyayı ayakta tutan şey, kimsenin bilmediği bir bedel."

#: Public people of Korvath a character may be bound to (KN11, KN21). Only what a
#: player may know: name and the role the city knows them by. "korvath" lets the
#: player name somebody else of the city in the bond sentence itself.
BOND_NPCS = (
    {"id": "severin_vask", "name": "Severin Vask", "role": "Tuz Ortaklığı'nın defter ustası, Korvath Crest"},
    {"id": "orrin_pike", "name": "Orrin Pike", "role": "Korvath kapı çancısı"},
    {"id": "orrell", "name": "Orrell", "role": "Tuz Ortaklığı delegesi"},
    {"id": "kelm_borric", "name": "Kelm Borric", "role": "Saltholm borçlu kampının kâhyası"},
    {"id": "korvath", "name": "Korvath'tan başka biri", "role": "Kim olduğunu cümlende söyle"},
)
BOND_NPC_IDS = frozenset(item["id"] for item in BOND_NPCS)

NPC_BOND_LABELS = {"borçlu": "Ona borçluyum", "korkuyor": "Ondan korkuyorum", "seviyor": "Onu seviyorum",
                   "yalan_söylüyor": "Ona yalan söylüyorum", "bağlı": "Ona bir sözle bağlıyım"}
assert set(NPC_BOND_LABELS) == set(NPC_BOND_KINDS)

#: DENEYIM-TASARIMI §4.2: every local background offers three public hooks. The
#: player picks one, edits it or writes their own (RC18, RC19).
HOOK_SUGGESTIONS = {
    "Bedel Taşıyıcısı": ("Taşıdığım bedelin sahibi Korvath'a döndü.", "Sump'taki ustam kayboldu.",
                         "Bir bedeli hiç teslim etmedim."),
    "Adı Silinen": ("Eski adımı bağıran biri iskelede görüldü.", "Borcum silindi ama alacaklı yaşıyor.",
                    "Marrowfen sığınağı kapanıyor."),
    "Gözsüz Kaçağı": ("Kaçtığım evin mührü Korvath'ta dolaşıyor.", "Beni saklayan kişi borç istiyor.",
                      "Ardımda birini bıraktım."),
    "Ölü Taşıyıcısı Çırağı": ("Hafif tabutun alıcısı beni arıyor.", "Ustam beni Threnn'e çağırıyor.",
                              "Bir ölüyü teslim etmedim."),
    "Tasdikhan Kâtibi": ("Tahrif ettiğim kayıt Sealfast'ta yenilenecek.", "Bir aile benden belge istiyor.",
                         "Amirim beni Aurelion'a gönderiyor."),
}

#: Field limits of the character package; character_memory enforces the same.
HOOK_LIMIT = SECRET_LIMIT = BOND_LIMIT = 240

LOBBY, PLAYING = "lobby", "playing"


def one_line(value):
    """Textareas send newlines; the character package stores one sentence."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Metin geçersiz.")
    text = " ".join(value.split())
    return text or None


def clean(value, limit):
    if not isinstance(value, str):
        raise ValueError("Not metni geçersiz.")
    text = value.strip()
    if len(text) > limit or not text.replace("\n", " ").isprintable():
        raise ValueError("Not metni geçersiz.")
    return text


class Lobby:
    def __init__(self, transaction, room_key, roster, *, characters=None, scene=None):
        """``characters`` is the store's :class:`CharacterMemory`; ``scene`` the table's
        campaign scope (the shared scene). Both are required for Session 0 data."""
        self.transaction = transaction
        self.room_key = room_key
        self.roster = seat_model.roster(roster)
        self.characters = characters
        self.scene = scene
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

    # ------------------------------------------------------------ Session 0
    def save_character(self, seat, *, hook=None, secret=None, npc_bond=None):
        """The seat writes its own character package. Empty fields clear.

        ``npc_bond`` = ``{"npc", "kind", "text"}`` or None. The NPC must be one of the
        public people of :data:`BOND_NPCS`; nobody can bind a character to a DM-only name.
        """
        self._seat(seat)
        hook, secret = one_line(hook), one_line(secret)
        bond = None
        if npc_bond:
            npc, kind, text = (npc_bond.get(key) for key in ("npc", "kind", "text"))
            if npc not in BOND_NPC_IDS or kind not in NPC_BOND_KINDS:
                raise ValueError("Geçersiz NPC bağı.")
            text = one_line(text)
            if not text:
                raise ValueError("NPC bağını tek cümleyle anlat.")
            bond = (npc, kind, text)
        self.characters.save_backstory(self.scene, seat, hook=hook, secret=secret, npc_bond=bond)

    def add_bond(self, seat, asker, question, answer):
        """Session 0 bond round: ``asker`` asked ``seat`` the question; ``seat`` answers."""
        self._seat(seat)
        if asker not in self.roster:
            raise ValueError("Bağ bu masadaki bir karakterle kurulur.")
        answer = one_line(answer)
        if not answer:
            raise ValueError("Bağ cevabı boş olamaz.")
        self.characters.add_player_bond(self.scene, asker, seat, question, answer)

    def forget(self, seat):
        """The seat was handed back: its next holder must not inherit a stranger's
        secret, hook or safety notes. Bonds involving the seat go with it."""
        if seat not in self.roster:
            return
        with self.transaction(write=True) as db:
            db.execute("DELETE FROM table_lobby WHERE room_key=? AND seat=?", (self.room_key, seat))
        if self.characters is not None:
            self.characters.forget_backstory(self.scene, seat)

    def ring(self, taken):
        """Who asks whom in the bond round: each seated player asks the next one."""
        seated = [seat for seat in self.roster if seat in taken]
        if len(seated) < 2:
            return {}
        return {seated[(index + 1) % len(seated)]: seated[index] for index in range(len(seated))}

    def safety(self, seats=None):
        """DX16: every seat's lines and veils for the DM turn, merged and without names.

        The narration reaches the whole table, so the rules hold for everybody; who
        wrote which line stays private (the X-card tradition: no explanation needed).
        """
        seats = set(self.roster if seats is None else seats) & set(self.roster)
        with self.transaction() as db:
            rows = [row for row in db.execute("SELECT seat, lines, veils FROM table_lobby WHERE room_key=? "
                                              "ORDER BY seat", (self.room_key,)) if row["seat"] in seats]
        merged = {key: sorted({row[key] for row in rows if row[key]}) for key in PRIVATE_FIELDS}
        return {key: value for key, value in merged.items() if value} or None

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

    def view(self, viewer, *, taken, present, connected, names=None):
        """What ``viewer`` may see of the lobby.

        ``taken``: seats somebody holds; ``present``: seats at the table;
        ``connected``: seats with a live socket right now; ``names``: character
        names known to the table (seat label otherwise).
        """
        names = names or {}
        dm_view = self.characters.projection(self.scene, "dm")
        packages = dm_view["characters"]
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
                "name": names.get(seat) or seat_model.label(seat),
                # The mechanical sheet (name, species, class) is step 1 of Session 0;
                # a seat still shows its label until the character has a name.
                "has_sheet": bool(names.get(seat)) and names[seat] != seat_model.label(seat),
                # Only *whether* a hook or secret exists is table knowledge (it tells
                # the host who still has Session 0 homework), never its text.
                "has_hook": bool(packages.get(seat, {}).get("hook")),
                "has_secret": bool(packages.get(seat, {}).get("secret")),
            })
        label = {seat["id"]: seat["name"] for seat in seats}
        # Player bonds are open to the table (P3); only this table's seats.
        bonds = [dict(bond, names=[label[side] for side in bond["between"]])
                 for bond in dm_view["bonds"] if all(side in label for side in bond["between"])]
        result = {
            "phase": phase,
            "seats": seats,
            "max": seat_model.MAX_SEATS,
            "min": seat_model.MIN_SEATS,
            "free": sum(1 for seat in seats if not seat["taken"]),
            "session_zero": {
                "first_line": SESSION_ZERO_LINE,
                "bond_questions": list(BOND_QUESTIONS),
                "npcs": [dict(item) for item in BOND_NPCS],
                "npc_bond_kinds": [{"id": kind, "label": NPC_BOND_LABELS[kind]} for kind in NPC_BOND_KINDS],
                "hook_suggestions": {key: list(value) for key, value in HOOK_SUGGESTIONS.items()},
                "limits": {"hook": HOOK_LIMIT, "secret": SECRET_LIMIT, "bond": BOND_LIMIT},
            },
            "bonds": bonds,
        }
        if viewer == "dm":
            result["private"] = {seat: {key: rows[seat][key] for key in PRIVATE_FIELDS}
                                 for seat in self.roster if seat in rows}
            result["characters"] = {seat: package for seat, package in packages.items() if seat in self.roster}
        elif viewer in self.roster:
            row = rows.get(viewer)
            result["mine"] = {key: (row[key] if row else "") for key in PRIVATE_FIELDS}
            result["mine"]["ready"] = bool(row and row["ready"])
            # The seat's own package from the single source; the clock shows only
            # its name and filled slices (DENEYIM §4.5), never the DM's reason.
            result["mine"]["character"] = self.characters.projection(self.scene, viewer)["own"]
            result["mine"]["asked_by"] = self.ring(taken | present).get(viewer)
        if viewer == seat_model.HOST and phase == LOBBY:
            result["start_blocker"] = self.blocker(present)
            result["can_start"] = result["start_blocker"] is None
        return result
