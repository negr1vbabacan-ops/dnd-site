"""Lobby of one table: who sits where, who is ready, and what only they may see.

The lobby is the waiting room in front of the shared scene (DX09): up to
:data:`seats.MAX_SEATS` players gather, each marks themself ready, and the host
(Öncü) opens the table once at least :data:`seats.MIN_PLAYERS_TO_START` seated player is
ready (one player may play alone; the rest are all ready). Players who arrive later still join while the table is playing
(drop-in), as long as a seat is free.

Session 0 happens here too, in two kinds of data with one owner each:

* **Character package** (hook, secret, NPC bond, player bonds, personal clock) has a
  single source of truth: :class:`character_memory.CharacterMemory`. The lobby only
  validates the seat and forwards; it stores no copy, so the DM context, the decision
  ledger and the lobby all read the same row (DX10).
* **Table safety** (lines and veils, DX16) is about the *player*, not the character,
  and lives in ``table_lobby`` next to the ready flag.

:meth:`Lobby.view` hands a seat its *own* hook, secret and notes only, the DM
observer gets every package and the lines/veils merged without names, and nothing private ever travels in a broadcast frame
(the websocket only says "lobby changed"; every client re-reads its own view).
Player bonds are table knowledge (P3) and every seat sees them.
"""

import json
import time

from character_memory import BOND_QUESTIONS, CLOCK_SIZE, NPC_BOND_KINDS
from openings import DEFAULT_OPENING, load_openings, opening_for, opening_id

import seats as seat_model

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
CITY_NPCS = (
    {
        "id": "severin_vask",
        "name": "Severin Vask",
        "role": "Tuz Ortaklığı'nın defter ustası, Korvath Crest",
        "about": "Korvath'ın borç defterlerini tutan, herkesin adını bildiği güçlü bir sivil.",
    },
    {
        "id": "orrin_pike",
        "name": "Orrin Pike",
        "role": "Korvath kapı çancısı",
        "about": "Kapının çanını çalar; kimin girip çıktığını herkesten önce o bilir.",
    },
    {
        "id": "orrell",
        "name": "Orrell",
        "role": "Tuz Ortaklığı delegesi",
        "about": "Ortaklığın pazarlıklarını yürüten, sözü senet sayılan temsilci.",
    },
    {
        "id": "kelm_borric",
        "name": "Kelm Borric",
        "role": "Saltholm borçlu kampının kâhyası",
        "about": "Borçluların kampında yemek, iş ve izin dağıtan kâhya.",
    },
)
#: Every person a bond may name: the people of Korvath and those met in each opening.
BOND_NPCS = CITY_NPCS + tuple(person for opening in load_openings().values() for person in opening["bonds"])


def bond_npcs(scene):
    """The people this table may know: the city's, and the ones where its story opens."""
    here = tuple(opening_for(scene)["bonds"])
    return CITY_NPCS + here if opening_id(scene) == DEFAULT_OPENING else here + CITY_NPCS


#: "custom": a person the player names themself (LB34); "korvath" is the old id of
#: the same choice and stays valid for saved packages.
CUSTOM_BOND = "custom"
BOND_NPC_IDS = frozenset(item["id"] for item in BOND_NPCS) | {CUSTOM_BOND, "korvath"}

#: Suggested relations. The relation is free text (LB34); these only start the sentence.
NPC_BOND_LABELS = {
    "borçlu": "Ona borçluyum",
    "korkuyor": "Ondan korkuyorum",
    "seviyor": "Onu seviyorum",
    "yalan_söylüyor": "Ona yalan söylüyorum",
    "bağlı": "Ona bir sözle bağlıyım",
}
assert set(NPC_BOND_LABELS) == set(NPC_BOND_KINDS)
BOND_RELATION_IDEAS = (
    "Ona borçluyum",
    "Bana borçlu",
    "Hayatımı kurtardı",
    "Hayatını kurtardım",
    "Eski ortağım",
    "Eski rakibim",
    "Akrabam",
    "Sırrını biliyorum",
    "Sırrımı biliyor",
    "Ona yalan söyledim",
    "Ondan korkuyorum",
    "Onu koruyorum",
    "Bir sözle bağlıyız",
    "Onu seviyorum",
    "Ona ihanet ettim",
    "Beni yetiştirdi",
    "Onu arıyorum",
    "Beni arıyor",
)
BOND_NAME_LIMIT = 40

#: DENEYIM-TASARIMI §4.2: every local background offers three public hooks. The
#: player picks one, edits it or writes their own (RC18, RC19).
HOOK_SUGGESTIONS = {
    "Bedel Taşıyıcısı": (
        "Taşıdığım bedelin sahibi Korvath'a döndü.",
        "Sump'taki ustam kayboldu.",
        "Bir bedeli hiç teslim etmedim.",
    ),
    "Adı Silinen": (
        "Eski adımı bağıran biri iskelede görüldü.",
        "Borcum silindi ama alacaklı yaşıyor.",
        "Marrowfen sığınağı kapanıyor.",
    ),
    "Gözsüz Kaçağı": (
        "Kaçtığım evin mührü Korvath'ta dolaşıyor.",
        "Beni saklayan kişi borç istiyor.",
        "Ardımda birini bıraktım.",
    ),
    "Ölü Taşıyıcısı Çırağı": (
        "Hafif tabutun alıcısı beni arıyor.",
        "Ustam beni Threnn'e çağırıyor.",
        "Bir ölüyü teslim etmedim.",
    ),
    "Tasdikhan Kâtibi": (
        "Tahrif ettiğim kayıt Sealfast'ta yenilenecek.",
        "Bir aile benden belge istiyor.",
        "Amirim beni Aurelion'a gönderiyor.",
    ),
}

#: DENEYIM-TASARIMI §4.5: the personal clock is derived from the hook. For the
#: suggested hooks the DM screen offers an authored clock name; any other hook gets
#: its own sentence, shortened. The *name* is what the player sees, so it names the
#: pressure, never its cause; the cause (detail) is typed by the DM and stays with them.
CLOCK_SUGGESTIONS = {
    "Taşıdığım bedelin sahibi Korvath'a döndü.": "Bedelin sahibi yaklaşıyor",
    "Sump'taki ustam kayboldu.": "Ustanın izi soğuyor",
    "Bir bedeli hiç teslim etmedim.": "Teslim edilmeyen bedel aranıyor",
    "Eski adımı bağıran biri iskelede görüldü.": "Eski adın peşinde biri var",
    "Borcum silindi ama alacaklı yaşıyor.": "Alacaklı hesabı hatırlıyor",
    "Marrowfen sığınağı kapanıyor.": "Marrowfen sığınağının son günleri",
    "Kaçtığım evin mührü Korvath'ta dolaşıyor.": "Mühür sahibine dönüyor",
    "Beni saklayan kişi borç istiyor.": "Saklayanın sabrı tükeniyor",
    "Ardımda birini bıraktım.": "Geride kalan seni arıyor",
    "Hafif tabutun alıcısı beni arıyor.": "Tabutun alıcısı yaklaşıyor",
    "Ustam beni Threnn'e çağırıyor.": "Threnn'in çağrısı sertleşiyor",
    "Bir ölüyü teslim etmedim.": "Teslim edilmeyen ölü huzursuz",
    "Tahrif ettiğim kayıt Sealfast'ta yenilenecek.": "Sealfast'ta sahte kayıt açılıyor",
    "Bir aile benden belge istiyor.": "Ailenin talebi büyüyor",
    "Amirim beni Aurelion'a gönderiyor.": "Aurelion'a gidiş günü yaklaşıyor",
}
assert set(CLOCK_SUGGESTIONS) == {hook for hooks in HOOK_SUGGESTIONS.values() for hook in hooks}
CLOCK_NAME_LIMIT, CLOCK_DETAIL_LIMIT = 60, 240
#: LB27: the session-end line when clocks tick. Names no one, reveals no hook or
#: secret; each player sees their own clock move in the Karakter panel.
CLOCK_OMEN = "Macera kapanırken uzaktaki sisin içinde başka bir şey kıpırdıyor. Geride bıraktığınız bir şey bir adım daha yaklaştı."
CLOCK_OMEN_FULL = "Biriniz için bekleme bitti: geçmişi bir sonraki oturumda kapıyı çalacak."
CLOCK_OPS = ("set", "tick", "intervene", "clear")


def clock_suggestion(hook):
    """A starting clock name for this hook; the DM edits it before setting."""
    if not hook:
        return None
    if hook in CLOCK_SUGGESTIONS:
        return CLOCK_SUGGESTIONS[hook]
    text = hook.rstrip(" .!?…")
    if len(text) <= CLOCK_NAME_LIMIT:
        return text
    cut = text[: CLOCK_NAME_LIMIT - 1].rsplit(" ", 1)[0]
    return cut + "…"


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
    def __init__(self, transaction, room_key, roster, *, characters=None, scene=None, memory=None):
        """``characters`` is the store's :class:`CharacterMemory`; ``scene`` the table's
        campaign scope (the shared scene). Both are required for Session 0 data."""
        self.transaction = transaction
        self.room_key = room_key
        self.roster = seat_model.roster(roster)
        self.characters = characters
        self.scene = scene
        #: The store's MemoryStore: a handed-back seat's private memories go DM-only.
        self.memory = memory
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
            db.execute(
                "UPDATE table_lobby SET ready=? WHERE room_key=? AND seat=?", (1 if ready else 0, self.room_key, seat)
            )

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
                db.execute(f"UPDATE table_lobby SET {key}=? WHERE room_key=? AND seat=?", (value, self.room_key, seat))

    # ------------------------------------------------------------ Session 0
    def save_character(self, seat, *, hook=None, secret=None, npc_bond=None, story=None, traits=None):
        """The seat writes its own character package. Empty fields clear.

        ``npc_bond`` = ``{"npc", "kind", "text", "name"?, "quest"?}`` or None (LB34):

        * ``npc`` one of the public people of :data:`BOND_NPCS` (nobody can bind a
          character to a DM-only name), ``seat:<id>`` for another character at this
          table, or ``custom`` for a person the player names in ``name``;
        * ``kind`` the relation in the player's own words (1–40 characters);
        * ``text`` one sentence, ``quest`` what the character owes or must do.

        ``story`` (long, multi-line) and ``traits`` are kept when None (LB33).
        """
        self._seat(seat)
        hook, secret = one_line(hook), one_line(secret)
        bond = None
        if npc_bond:
            npc, kind, text, name, quest = (npc_bond.get(key) for key in ("npc", "kind", "text", "name", "quest"))
            if isinstance(npc, str) and npc.startswith("seat:"):
                other = npc[5:]
                if other not in self.roster or other == seat:
                    raise ValueError("Bağ bu masadaki başka bir karakterle kurulur.")
            elif npc not in BOND_NPC_IDS:
                raise ValueError("Geçersiz NPC bağı.")
            kind, text, name, quest = one_line(kind), one_line(text), one_line(name), one_line(quest)
            if not kind:
                raise ValueError("Bağın türünü kendi sözlerinle yaz.")
            if len(kind) > 40:
                raise ValueError("Bağın türü en çok 40 karakter olabilir.")
            if not text:
                raise ValueError("Bağı tek cümleyle anlat.")
            if npc == CUSTOM_BOND and not name:
                raise ValueError("Bağ kurduğun kişinin adını yaz.")
            if name and len(name) > BOND_NAME_LIMIT:
                raise ValueError("Kişinin adı en çok 40 karakter olabilir.")
            bond = (npc, kind, text, name, quest)
        self.characters.save_backstory(
            self.scene, seat, hook=hook, secret=secret, npc_bond=bond, story=story, traits=traits
        )

    def add_bond(self, seat, asker, question, answer):
        """Session 0 bond round: ``asker`` asked ``seat`` the question; ``seat`` answers."""
        self._seat(seat)
        if asker not in self.roster:
            raise ValueError("Bağ bu masadaki bir karakterle kurulur.")
        answer = one_line(answer)
        if not answer:
            raise ValueError("Bağ cevabı boş olamaz.")
        self.characters.add_player_bond(self.scene, asker, seat, question, answer)

    def forget(self, seat, *, name=None):
        """The seat was handed back: its next holder must not inherit a stranger's
        secret, hook, safety notes, decisions or memories. Bonds involving the seat
        go with it. Decisions and memories are not deleted: they move to the departed
        character's retired id (LB29), so NPCs remember *that character*, never the
        chair. Returns the retired id (None when there is nothing to retire)."""
        if seat not in self.roster:
            return None
        with self.transaction(write=True) as db:
            db.execute("DELETE FROM table_lobby WHERE room_key=? AND seat=?", (self.room_key, seat))
        if self.characters is None:
            return None
        self.characters.forget_backstory(self.scene, seat)
        alias = self.characters.retire_seat(self.scene, seat, name=name)
        if self.memory is not None:
            self.memory.retire_seat(self.scene, seat, alias)
        return alias

    def next_character(self, seat, *, name=None):
        """Karakteri ölen oyuncu yenisine geçer: koltuk ve kişi aynı, bu yüzden ``forget``ten farklı
        olarak lines ve veils yerinde kalır. Ölen karakterin emekli kimliği döner."""
        self._seat(seat)
        with self.transaction(write=True) as db:
            row = self._row(db, seat)
            kept = {key: row[key] for key in PRIVATE_FIELDS}
        alias = self.forget(seat, name=name)
        self.set_private(seat, kept)
        self.set_ready(seat, True)
        return alias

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
            rows = [
                row
                for row in db.execute(
                    "SELECT seat, lines, veils FROM table_lobby WHERE room_key=? ORDER BY seat", (self.room_key,)
                )
                if row["seat"] in seats
            ]
        merged = {key: sorted({row[key] for row in rows if row[key]}) for key in PRIVATE_FIELDS}
        return {key: value for key, value in merged.items() if value} or None

    # ------------------------------------------------------------ DM screen
    def set_clock(self, seat, op, *, name=None, detail=None):
        """DM sets, ticks, rolls back or clears a seat's 4-slice personal clock.

        The HTTP layer checks that the caller is the DM; the domain checks it again
        (``character_memory.manage_clock`` refuses anyone but ``"dm"``).
        """
        self._seat(seat)
        if op not in CLOCK_OPS:
            raise ValueError("Bilinmeyen clock işlemi.")
        if op == "set":
            name = one_line(name)
            detail = one_line(detail)
            if not name or len(name) > CLOCK_NAME_LIMIT:
                raise ValueError(f"Clock adı 1–{CLOCK_NAME_LIMIT} karakter olmalı.")
            if detail and len(detail) > CLOCK_DETAIL_LIMIT:
                raise ValueError("Clock nedeni çok uzun.")
            package = self.characters.projection(self.scene, "dm")["characters"].get(seat)
            if not (package or {}).get("hook"):
                # DENEYIM §4.5: the personal clock is derived from the hook.
                raise ValueError("Clock hook'tan kurulur; önce oyuncu hook'unu yazmalı.")
        return self.characters.manage_clock(self.scene, "dm", seat, op, name=name, detail=detail)

    def session_end(self, connected):
        """The table's session closed (the adventure reached an ending): on an AI DM
        table every connected character's clock ticks once (LB24, LB26) and the DM
        says one line that something is coming (LB27). Idempotent per session.

        The line names nobody and no clock: a clock's name is its owner's alone,
        and the table hears the narration together."""
        if self.characters is None:
            return {}
        ticked = self.characters.session_end_tick(self.scene, [seat for seat in self.roster if seat in connected])
        if ticked:
            text = CLOCK_OMEN
            if any(filled >= CLOCK_SIZE for filled in ticked.values()):
                text += " " + CLOCK_OMEN_FULL
            with self.transaction(write=True) as db:
                db.execute(
                    "INSERT OR IGNORE INTO table_messages(scope, author, request_key, text) VALUES (?, 'dm', ?, ?)",
                    (json.dumps(self.scene), f"internal-clock:{self.scene.session_id}", text),
                )
        return ticked

    def dm_board(self, *, taken, present, names=None):
        """Everything the DM needs from Session 0 on one screen. DM-only by contract.

        Per seat: the full character package (hook, secret, NPC bond, clock with its
        reason), the clock name suggested from the hook and what is still missing.
        Bonds are table knowledge. Lines and veils come merged and unattributed
        (LB14): the DM honours them without knowing who wrote which.
        """
        names = names or {}
        dm_view = self.characters.projection(self.scene, "dm")
        packages = dm_view["characters"]
        npc_names = {item["id"]: item["name"] for item in BOND_NPCS}
        with self.transaction() as db:
            ready = {
                row["seat"]
                for row in db.execute("SELECT seat FROM table_lobby WHERE room_key=? AND ready=1", (self.room_key,))
            }
        seats = []
        for seat in self.roster:
            package = packages.get(seat)
            hook = (package or {}).get("hook")
            bond = (package or {}).get("npc_bond")
            if bond:
                person = bond.get("name") or npc_names.get(bond["npc"])
                if not person and bond["npc"].startswith("seat:"):
                    person = names.get(bond["npc"][5:]) or seat_model.label(bond["npc"][5:])
                bond = dict(
                    bond, npc_name=person or bond["npc"], kind_label=NPC_BOND_LABELS.get(bond["kind"], bond["kind"])
                )
            entry = {
                "id": seat,
                "label": seat_model.label(seat),
                "art": seat_model.art(seat),
                "name": names.get(seat) or seat_model.label(seat),
                "taken": seat in taken or seat in present,
                "present": seat in present,
                "ready": seat in ready,
                "hook": hook,
                "secret": (package or {}).get("secret"),
                "secret_revealed": bool((package or {}).get("secret_revealed")),
                "secret_pressure_left": (package or {}).get("secret_pressure_left"),
                "npc_bond": bond,
                "clock": (package or {}).get("clock"),
                "clock_suggestion": clock_suggestion(hook),
                "can_set_clock": package is not None,
            }
            entry["missing"] = [key for key in ("hook", "secret", "npc_bond", "clock") if not entry[key]]
            seats.append(entry)
        label = {seat["id"]: seat["name"] for seat in seats}
        bonds = [
            dict(bond, names=[label[side] for side in bond["between"]])
            for bond in dm_view["bonds"]
            if all(side in label for side in bond["between"])
        ]
        return {
            "phase": self.phase(),
            "seats": seats,
            "bonds": bonds,
            "safety": self.safety(seat for seat in self.roster if seat in taken or seat in present),
            "clock_size": CLOCK_SIZE,
            "limits": {"name": CLOCK_NAME_LIMIT, "detail": CLOCK_DETAIL_LIMIT},
        }

    def leave(self, seat):
        """A seat that left is no longer ready (its private notes stay its own)."""
        if seat in self.roster:
            with self.transaction(write=True) as db:
                db.execute("UPDATE table_lobby SET ready=0 WHERE room_key=? AND seat=?", (self.room_key, seat))

    def blocker(self, present):
        """Why the table cannot open yet, or None when it can."""
        seated = [seat for seat in self.roster if seat in present]
        if len(seated) < seat_model.MIN_PLAYERS_TO_START:
            return "Masayı açmak için en az bir oyuncu gerekiyor."
        with self.transaction() as db:
            ready = {
                row["seat"]
                for row in db.execute("SELECT seat FROM table_lobby WHERE room_key=? AND ready=1", (self.room_key,))
            }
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
            db.execute(
                """INSERT INTO table_lobby_phase VALUES (?, ?, ?, ?)
                ON CONFLICT(room_key) DO UPDATE SET phase=excluded.phase, started_by=excluded.started_by,
                started_at=excluded.started_at""",
                (self.room_key, PLAYING, seat, int(time.time())),
            )
        self.seed_clocks(present)

    def seed_clocks(self, seats):
        """At table opening every seated character with a hook and no clock gets one,
        named from the hook (LB23). The AI DM has no screen of its own (DX09), so
        without this an AI table would never have personal clocks. A clock the
        human DM already set is never touched. Returns the seats that got one."""
        if self.characters is None:
            return []
        packages = self.characters.projection(self.scene, "dm")["characters"]
        seeded = []
        for seat in self.roster:
            package = packages.get(seat)
            if seat not in seats or not package or not package.get("hook") or package.get("clock"):
                continue
            self.characters.manage_clock(self.scene, "dm", seat, "set", name=clock_suggestion(package["hook"]))
            seeded.append(seat)
        return seeded

    def view(self, viewer, *, taken, present, connected, names=None, downtime_open=False):
        """What ``viewer`` may see of the lobby.

        ``taken``: seats somebody holds; ``present``: seats at the table;
        ``connected``: seats with a live socket right now; ``names``: character
        names known to the table (seat label otherwise).
        """
        names = names or {}
        dm_view = self.characters.projection(self.scene, "dm")
        packages = dm_view["characters"]
        with self.transaction() as db:
            rows = {
                row["seat"]: row for row in db.execute("SELECT * FROM table_lobby WHERE room_key=?", (self.room_key,))
            }
            phase_row = db.execute("SELECT phase FROM table_lobby_phase WHERE room_key=?", (self.room_key,)).fetchone()
        phase = phase_row["phase"] if phase_row else LOBBY
        seats = []
        for seat in self.roster:
            row = rows.get(seat)
            seats.append(
                {
                    "id": seat,
                    "label": seat_model.label(seat),
                    "art": seat_model.art(seat),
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
                }
            )
        label = {seat["id"]: seat["name"] for seat in seats}
        # Player bonds are open to the table (P3); only this table's seats.
        bonds = [
            dict(bond, names=[label[side] for side in bond["between"]])
            for bond in dm_view["bonds"]
            if all(side in label for side in bond["between"])
        ]
        result = {
            "phase": phase,
            "seats": seats,
            # The table's own width (2–4), not the widest possible table: a two-seat
            # room used to say "Masa dolu (4/4)".
            "max": len(self.roster),
            "min": seat_model.MIN_PLAYERS_TO_START,
            "free": sum(1 for seat in seats if not seat["taken"]),
            "session_zero": {
                "first_line": SESSION_ZERO_LINE,
                "bond_questions": list(BOND_QUESTIONS),
                "npcs": [dict(item) for item in bond_npcs(self.scene)],
                "npc_bond_kinds": [{"id": kind, "label": NPC_BOND_LABELS[kind]} for kind in NPC_BOND_KINDS],
                "relation_ideas": list(BOND_RELATION_IDEAS),
                "hook_suggestions": {key: list(value) for key, value in HOOK_SUGGESTIONS.items()},
                "limits": {"hook": HOOK_LIMIT, "secret": SECRET_LIMIT, "bond": BOND_LIMIT},
            },
            "bonds": bonds,
        }
        if viewer == "dm":
            # LB19/LB25: the DM gets the table's lines and veils merged and without
            # names, never seat by seat (X-card tradition: nobody has to explain).
            result["safety"] = self.safety()
            result["characters"] = {seat: package for seat, package in packages.items() if seat in self.roster}
        elif viewer in self.roster:
            row = rows.get(viewer)
            result["mine"] = {key: (row[key] if row else "") for key in PRIVATE_FIELDS}
            result["mine"]["ready"] = bool(row and row["ready"])
            # The seat's own package from the single source; the clock shows only
            # its name and filled slices (DENEYIM §4.5), never the DM's reason.
            result["mine"]["character"] = self.characters.projection(self.scene, viewer)["own"]
            # DX15/LB31: between sessions the seat may pursue its hook. Only whether it
            # worked and the new slice count reach the seat, never the roll or the DC.
            result["mine"]["downtime"] = {
                "open": bool(downtime_open),
                "choice": self.characters.downtime(self.scene, viewer),
            }
            if downtime_open:
                from downtime import options  # downtime imports lobby; import here, not at top

                result["mine"]["downtime"]["options"] = options(self.scene)
            result["mine"]["asked_by"] = self.ring(taken | present).get(viewer)
        if viewer == seat_model.HOST and phase == LOBBY:
            result["start_blocker"] = self.blocker(present)
            result["can_start"] = result["start_blocker"] is None
        return result
