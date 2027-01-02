"""Local, target-bound combat recording with scoped views and SQLite recovery."""

import json
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from threading import local
from typing import NamedTuple
from uuid import uuid4

import schema as schema_versions
import versions
from adventure import SCHEMA as ADVENTURE_SCHEMA
from adventure import Adventure
from captives import Captives
from chapters import Chapters
from character_memory import CharacterMemory
from character_memory import migrate as migrate_character_memory
from d20_odds import AttackOdds, attack_hits, attack_odds
from deeds import Deeds
from dice import crypto, seeded
from goods import Goods
from interludes import Interludes
from memory_store import SCHEMA as MEMORY_SCHEMA
from memory_store import MemoryStore
from npc_profiles import ATTACK_LINE
from rules_room import SCHEMA as RULES_SCHEMA
from rules_room import RulesRoom
from secrecy import BUTTON, grants_privacy, is_hushed
from vision import Vision
from world_clock import SCHEMA as WORLD_SCHEMA
from world_clock import WorldClock


class Scene(NamedTuple):
    world_id: str
    campaign_id: str
    session_id: str
    scene_id: str


class ApprovalRequired(Exception):
    pass


#: ``scenes.active_player`` value for a table whose turn belongs to every
#: authorized seat instead of one fixed player (three or four seats).
TABLE_TURN = "*"
#: Cevabı yazılan "Yalnız DM" sözü: (sahne, oyuncu, söz). ``GameStore.answering`` açar.
_ASIDE: ContextVar[tuple | None] = ContextVar("aside", default=None)
_TOLD = ("table_messages", "memory_records")
#: Özel sözün ardından yazılsa da masanın ortak olayı olan satırlar: varış, sahnenin ilerleyişi, bölüm sonu, dövüşün
#: motordan çıkan sonucu. Oyuncunun sözünü taşımazlar. Burada olmayan her satır yalnız sahibine gider.
_SHARED = re.compile(
    r"internal-chapter:(?!.*\b(?:clue|leaving|ready):)|internal-recap:|"
    r"internal-adventure:(?!choice:|hall:held:|walk:|word:)|"
    r"internal-rules:(?:dm:auto-fight:|reply:|said-|[^:]+:said:)"
)
#: Yalnız DM'e söylenen kendi yolunun ortak bağlama giden hâli; numara, aynı yolda olanları bir arada tutar.
OWN_WAY = "grubun kendi seçtiği yol, no {}"


class GameStore:
    def __init__(self, path: str | Path, roll_d20: Callable[[], int] | None = None, *, roll_die=None, seed=None):
        self._track_version = False
        self._path = path
        self._shared = local()
        # WAL is a file property; an in-memory database cannot use it.
        self._file_backed = str(path) != ":memory:"
        self.memory = MemoryStore(self._transaction)
        self.characters = CharacterMemory(self._transaction)
        # An explicit roller wins. Otherwise the seed decides between a replayable
        # stream and cryptographic randomness -- never both, and never by accident.
        self.seed = seed
        self.dice = seeded(seed) if seed is not None else crypto()
        self._roll_d20 = roll_d20 if roll_d20 is not None else self.dice.d20
        self.rules = RulesRoom(self, self._roll_d20, roll_die)
        self.world = WorldClock(self._transaction, self.memory)
        self.adventure = Adventure(
            self._transaction, self.memory, self._roll_d20, self.world, self.rules.adventure_modifier
        )
        self.goods = Goods(self)
        self.captives = Captives(self)
        self.chapters = Chapters(self)
        self.vision = Vision(self)
        self.deeds = Deeds(self)
        self.interludes = Interludes(self)
        self.adventure.vision, self.adventure.deeds, self.adventure.goods = self.vision, self.deeds, self.goods
        self.adventure.called = self.rules.called
        self.adventure.downed = self.world.downed = self.captives.down
        with closing(self._connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS scenes (
                    scope TEXT PRIMARY KEY,
                    visible_to TEXT NOT NULL,
                    active_player TEXT NOT NULL,
                    hp INTEGER NOT NULL CHECK (hp >= 0),
                    armor_class INTEGER NOT NULL,
                    attack_modifier INTEGER NOT NULL,
                    damage_on_hit INTEGER NOT NULL CHECK (damage_on_hit >= 0),
                    last_sequence INTEGER NOT NULL DEFAULT 0,
                    checkpoint_sequence INTEGER NOT NULL DEFAULT 0,
                    checkpoint_hp INTEGER NOT NULL CHECK (checkpoint_hp >= 0)
                );
                CREATE TABLE IF NOT EXISTS table_messages (
                    id INTEGER PRIMARY KEY,
                    scope TEXT NOT NULL REFERENCES scenes(scope),
                    author TEXT NOT NULL,
                    request_key TEXT NOT NULL,
                    text TEXT NOT NULL,
                    channel TEXT NOT NULL DEFAULT 'character',
                    UNIQUE(scope, author, request_key)
                );
                CREATE TABLE IF NOT EXISTS attack_permissions (
                    scope TEXT NOT NULL REFERENCES scenes(scope),
                    player TEXT NOT NULL,
                    PRIMARY KEY(scope, player)
                );
                CREATE TABLE IF NOT EXISTS combat_targets (
                    scope TEXT NOT NULL REFERENCES scenes(scope),
                    target_id TEXT NOT NULL,
                    hp INTEGER NOT NULL CHECK (hp >= 0),
                    armor_class INTEGER NOT NULL,
                    checkpoint_hp INTEGER NOT NULL CHECK (checkpoint_hp >= 0),
                    PRIMARY KEY(scope, target_id)
                );
                CREATE TABLE IF NOT EXISTS mutations (
                    scope TEXT NOT NULL REFERENCES scenes(scope),
                    sequence INTEGER NOT NULL,
                    actor TEXT NOT NULL,
                    request_key TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (scope, sequence),
                    UNIQUE (scope, actor, request_key)
                );
                CREATE TABLE IF NOT EXISTS state_meta (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    state_version INTEGER NOT NULL DEFAULT 0
                );
                INSERT OR IGNORE INTO state_meta(id, state_version) VALUES (1, 0);
            """)
            db.executescript(MEMORY_SCHEMA)
            db.executescript(ADVENTURE_SCHEMA)
            db.executescript(WORLD_SCHEMA)
            db.executescript(RULES_SCHEMA)
            # DX10/DX11: karakter geçmişi ve karar kaydı. Eski veritabanında idempotent göç.
            migrate_character_memory(db)

        with self._transaction(write=True) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='campaign_deaths'").fetchone():
                db.execute("""
                    CREATE TABLE campaign_deaths (
                        world_id TEXT NOT NULL, campaign_id TEXT NOT NULL, target_id TEXT NOT NULL,
                        scope TEXT NOT NULL REFERENCES scenes(scope), event_id TEXT NOT NULL,
                        PRIMARY KEY(world_id, campaign_id, target_id)
                    )
                """)
                # Existing combat logs are authoritative, including older primary-target events.
                db.execute("""
                    INSERT OR IGNORE INTO campaign_deaths
                    SELECT json_extract(scope,'$[0]'), json_extract(scope,'$[1]'),
                           COALESCE(json_extract(payload,'$.target_id'), 'opponent_bandit'),
                           scope, json_extract(payload,'$.event_id')
                    FROM mutations
                    WHERE json_extract(payload,'$.hp')=0 AND
                        (json_extract(payload,'$.target_id') IS NOT NULL OR json_extract(scope,'$[3]')='alley')
                    ORDER BY rowid
                """)
            columns = {column["name"] for column in db.execute("PRAGMA table_info(attack_permissions)")}
            if "target_id" not in columns:
                # Previously issued permissions always referred to the scene's original target.
                db.execute("ALTER TABLE attack_permissions ADD COLUMN target_id TEXT")
            # Off-table ("masa dışı") lines are a separate channel. Before this column the
            # only marker was a client-side text prefix, so a *spoken* off-table line was
            # stored as an ordinary action and the DM answered it in character.
            message_columns = {column["name"] for column in db.execute("PRAGMA table_info(table_messages)")}
            if "channel" not in message_columns:
                db.execute("ALTER TABLE table_messages ADD COLUMN channel TEXT NOT NULL DEFAULT 'character'")
            # Rows written before the channel existed carried the off-table marker in the
            # text ("OOC ..." was the composer prefix). Reclassify only that explicit
            # prefix; a spoken off-table line is indistinguishable from an action in old
            # rows and is left alone. Both statements are idempotent: the second one
            # strips the prefix, so a re-run finds nothing to move.
            db.execute("""
                UPDATE table_messages SET channel = 'table'
                WHERE channel = 'character' AND (lower(text) GLOB 'ooc *' OR lower(text) GLOB 'ooc:*')
            """)
            db.execute("""
                UPDATE table_messages SET text = ltrim(substr(text, 4), ' :')
                WHERE channel = 'table' AND (lower(text) GLOB 'ooc *' OR lower(text) GLOB 'ooc:*')
            """)
        # 3.4: şema sürümü (PRAGMA user_version) ve sıralı göçler. Kodun bildiğinden
        # yeni bir dosyada SchemaTooNew yükselir ve hiçbir şey yazılmaz.
        with closing(self._connect()) as db:
            self.schema_versions = schema_versions.migrate(db, path=path if self._file_backed else None)
        self._track_version = True

    @staticmethod
    def _primary_target(scene: Scene) -> str | None:
        return "opponent_bandit" if scene.scene_id == "alley" else None

    def register_combat_targets(self, scene: Scene, targets: dict[str, tuple[int, int]]):
        with self._transaction(write=True) as db:
            db.executemany(
                """
                INSERT INTO combat_targets(scope, target_id, hp, armor_class, checkpoint_hp)
                VALUES (?, ?, ?, ?, ?) ON CONFLICT(scope, target_id) DO NOTHING
            """,
                [(json.dumps(scene), target, hp, armor, hp) for target, (hp, armor) in targets.items()],
            )

    @staticmethod
    def _death_rows(db, scene):
        return db.execute(
            """
            SELECT death.target_id, scenes.visible_to FROM campaign_deaths death JOIN scenes USING(scope)
            WHERE world_id=? AND campaign_id=?
        """,
            (scene.world_id, scene.campaign_id),
        ).fetchall()

    def scene_audience(self, scene: Scene, player: str) -> tuple[str, ...]:
        with self._transaction() as db:
            return tuple(json.loads(self._load_scene(db, json.dumps(scene), player)["visible_to"]))

    def known_deaths(self, scene: Scene, audience: tuple[str, ...]) -> set[str]:
        with self._transaction() as db:
            return {
                death["target_id"]
                for death in self._death_rows(db, scene)
                if set(audience) <= set(json.loads(death["visible_to"]))
            }

    def _visible_deaths(self, db, scene, audience=None) -> set[str]:
        """Deaths this audience may see: same rule as known_deaths, never wider.

        audience=None means the caller has no viewer identity (DM mechanics): the
        whole campaign is canon, as before the visibility fix.
        """
        return {
            death["target_id"]
            for death in self._death_rows(db, scene)
            if audience is None or set(audience) <= set(json.loads(death["visible_to"]))
        }

    def _out(self, db, scene, audience=None, player=None) -> set[str]:
        """Who cannot act here and now: the dead, the unconscious and whoever stayed behind.
        ``player``: here is where this player stands; without one, wherever any player stands."""
        return (
            self._visible_deaths(db, scene, audience)
            | self.captives.down(db, scene, audience)
            | self.chapters.absent(db, scene, player)
        )

    def _gone(self, db, scene, target_id) -> bool:
        return target_id in self._out(db, scene)

    def heal_foe(self, db, scene, target_id):
        """Bayıltılıp bırakılan rakip iyileşti: canı dövüşe girdiği hâline döner."""
        scope = json.dumps(scene)
        if target_id == self._primary_target(scene):
            db.execute("UPDATE scenes SET hp=checkpoint_hp WHERE scope=?", (scope,))
        else:
            db.execute("UPDATE combat_targets SET hp=checkpoint_hp WHERE scope=? AND target_id=?", (scope, target_id))

    def _load_combat_target(self, db, scene, scene_row, target_id, audience=None):
        # A death recorded in a private scene must not zero the target for a viewer
        # who never saw that scene's outcome.
        player = audience[0] if audience and len(audience) == 1 else None
        dead = target_id in self._out(db, scene, audience, player)
        target = self._combat_profile(db, scene, scene_row, target_id)
        return dict(target) | {"hp": 0} if dead else target

    def _combat_profile(self, db, scene, scene_row, target_id):
        if target_id == self._primary_target(scene):
            return scene_row
        row = db.execute(
            "SELECT * FROM combat_targets WHERE scope = ? AND target_id = ?", (json.dumps(scene), target_id)
        ).fetchone()
        if row is None:
            raise ValueError("Unknown combat target")
        return row

    def _connect(self) -> sqlite3.Connection:
        # Concurrent room requests plus the memory indexer write the same file; a 30 s
        # busy timeout waits out the writer instead of raising "database is locked".
        db = sqlite3.connect(self._path, isolation_level=None, timeout=30.0)
        db.row_factory = sqlite3.Row
        db.create_function("is_hushed", 1, is_hushed, deterministic=True)
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA synchronous = FULL")
        db.execute("PRAGMA busy_timeout = 30000")
        if self._file_backed:
            # Readers never block the writer (and vice versa) under WAL.
            db.execute("PRAGMA journal_mode = WAL")
        return db

    @contextmanager
    def snapshot(self):
        """Reads of this thread share one connection until the block ends.

        ``/api/state`` runs about forty small reads; opening the file for each of them cost
        more than the queries. A write inside the block ends the shared read first and the
        next read starts a new one, so nobody sees data older than their own write.
        """
        if getattr(self._shared, "db", None) is not None:
            yield
            return
        with closing(self._connect()) as db:
            self._shared.db = db
            try:
                yield
            finally:
                self._shared.db = None

    @contextmanager
    def _transaction(self, *, write: bool = False):
        shared = getattr(self._shared, "db", None)
        if shared is not None:
            if not write:
                if not shared.in_transaction:
                    shared.execute("BEGIN")
                yield shared
                return
            if shared.in_transaction:
                shared.rollback()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            before_changes = db.total_changes
            aside = _ASIDE.get() if write else None
            since = [db.execute(f"SELECT COALESCE(MAX(id), 0) FROM {table}").fetchone()[0] for table in _TOLD if aside]
            yield db
            if write:
                if aside:
                    self._keep_aside(db, *aside, *since)
                if getattr(self, "_track_version", False) and db.total_changes > before_changes:
                    db.execute("UPDATE state_meta SET state_version = state_version + 1 WHERE id = 1")
                db.commit()

    def state_version(self) -> int:
        with self._transaction() as db:
            row = db.execute("SELECT state_version FROM state_meta WHERE id = 1").fetchone()
            return int(row["state_version"]) if row is not None else 0

    @staticmethod
    def _holds_turn(row, player: str) -> bool:
        """True when ``player`` may use this scene's plain roll/attack gate.

        A two-seat scene names one active seat; a three- or four-seat scene stores
        :data:`TABLE_TURN`, because the encounter's initiative order (not a fixed
        seat) decides whose turn it is.
        """
        return row["active_player"] in (TABLE_TURN, player)

    @staticmethod
    def _load_scene(db: sqlite3.Connection, scope: str, player: str | None = None):
        row = db.execute("SELECT * FROM scenes WHERE scope = ?", (scope,)).fetchone()
        if row is None or (player is not None and player not in json.loads(row["visible_to"])):
            raise PermissionError("Scene is unavailable")
        return row

    def create_scene(
        self,
        scene: Scene,
        *,
        visible_to: tuple[str, ...],
        active_player: str,
        hp: int,
        armor_class: int,
        attack_modifier: int,
        damage_on_hit: int,
    ) -> None:
        # "*" is the table-wide turn owned by every authorized seat (a 3-4 player
        # room); a single seat id keeps the original two-seat behaviour.
        table_turn = active_player == TABLE_TURN
        if not all(scene) or not all(visible_to) or (not table_turn and active_player not in visible_to):
            raise ValueError("Scene identifiers, audience, and authorized actor are required")
        with self._transaction(write=True) as db:
            db.execute(
                """
                INSERT INTO scenes (
                    scope, visible_to, active_player, hp, armor_class,
                    attack_modifier, damage_on_hit, checkpoint_hp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    json.dumps(scene),
                    json.dumps(sorted(set(visible_to))),
                    active_player,
                    hp,
                    armor_class,
                    attack_modifier,
                    damage_on_hit,
                    hp,
                ),
            )
            self._stamp_versions(db, scene)

    def _stamp_versions(self, db, scene: Scene) -> None:
        """Kampanya, bu kural/dünya/prompt sürümüyle de oynandı (YH09/YH14).

        Damga yazılamazsa oyun işlemi düşmez; kayıt yalnız bir ölçümdür.
        """
        try:
            stamp = versions.stamp()
            now = datetime.now(UTC).isoformat(timespec="seconds")
            db.execute(
                """
                INSERT INTO campaign_version_stamps(world_id, campaign_id, ruleset_version, world_version,
                                                    prompt_version, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT DO UPDATE SET last_seen = excluded.last_seen
            """,
                (
                    scene.world_id,
                    scene.campaign_id,
                    stamp["ruleset_version"],
                    stamp["world_version"] or "",
                    stamp["prompt_version"] or "",
                    now,
                    now,
                ),
            )
        except sqlite3.Error:
            pass

    def version_stamps(self, scene: Scene) -> list[dict]:
        """Kampanyanın bugüne kadar kullandığı sürüm damgaları, eskiden yeniye."""
        with self._transaction() as db:
            rows = db.execute(
                """
                SELECT ruleset_version, world_version, prompt_version, first_seen, last_seen
                FROM campaign_version_stamps WHERE world_id = ? AND campaign_id = ?
                ORDER BY first_seen, rowid
            """,
                (scene.world_id, scene.campaign_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def scene_seats(self, scene: Scene) -> tuple[str, ...]:
        """Seats authorized to read ``scene``, as stored. Does not check access.

        ``scene_audience`` is the access-checked twin used by the DM turn; this one
        is for callers that already hold a trusted identity (scene setup, audience
        widening) and only need the stored list.
        """
        with self._transaction() as db:
            row = db.execute("SELECT visible_to FROM scenes WHERE scope = ?", (json.dumps(scene),)).fetchone()
        return tuple(json.loads(row["visible_to"])) if row is not None else ()

    def extend_scene_audience(self, scene: Scene, seats: tuple[str, ...], *, table_turn: str | None = None) -> bool:
        """Add seats to a scene's audience without ever removing one.

        A table that grows from two seats to four keeps its existing rows, messages
        and character sheets; only ``visible_to`` gains the new seat ids (and, when
        asked, the scene's turn marker widens to :data:`TABLE_TURN`). Running it
        twice is a no-op, and the previous value is returned by the caller's own
        backup — nothing is deleted, so rolling back is restoring ``visible_to``.
        """
        if not all(seats):
            raise ValueError("Seat identifiers are required")
        scope = json.dumps(scene)
        with self._transaction(write=True) as db:
            row = self._load_scene(db, scope)
            current = json.loads(row["visible_to"])
            widened = sorted(set(current) | set(seats))
            turn = row["active_player"]
            if table_turn is not None and turn != table_turn:
                turn = table_turn
            if widened == current and turn == row["active_player"]:
                return False
            db.execute(
                "UPDATE scenes SET visible_to = ?, active_player = ? WHERE scope = ?",
                (json.dumps(widened), turn, scope),
            )
        return True

    def attack(
        self, scene: Scene, player: str, request_key: str, *, require_approval: bool = False, spare: bool = False
    ) -> dict:
        """Accept a trusted player identity from the eventual authenticated gateway."""
        if not player or not request_key:
            raise ValueError("Player and request key are required")
        scope = json.dumps(scene)
        with self._transaction(write=True) as db:
            row = self._load_scene(db, scope, player)
            previous = db.execute(
                """
                SELECT payload FROM mutations WHERE scope = ? AND actor = ? AND request_key = ?
            """,
                (scope, player, request_key),
            ).fetchone()
            if previous is not None:
                return json.loads(previous["payload"])
            story = self.adventure._row(db, scene)
            if story is not None and json.loads(story["state"])["ending"]:
                raise ValueError("Adventure has ended")
            combat = self.rules._load(db, scene)
            if combat and not combat["ended"]:
                raise ValueError("Savaş sürüyor: hamleni savaş düğmelerinden seç.")
            if not self._holds_turn(row, player) and (story is None or not require_approval):
                raise PermissionError("Only an authorized player may roll")
            target_id = self._primary_target(scene)
            if require_approval:
                approved = db.execute(
                    "SELECT target_id FROM attack_permissions WHERE scope = ? AND player = ?", (scope, player)
                ).fetchone()
                if approved is None:
                    raise ApprovalRequired("An unspent DM approval is required")
                target_id = approved["target_id"] or target_id
            target = self._load_combat_target(db, scene, row, target_id, (player,))
            if target["hp"] == 0:
                raise ValueError("The target is already dead")
            if require_approval:
                db.execute("DELETE FROM attack_permissions WHERE scope = ? AND player = ?", (scope, player))
            roll = self._roll_d20()
            if type(roll) is not int or not 1 <= roll <= 20:
                raise ValueError("Invalid d20 roll")
            hit = attack_hits(roll, target["armor_class"], row["attack_modifier"])
            damage = row["damage_on_hit"] if hit else 0
            return self._commit_npc_strike(
                db, scene, player, request_key, row, target_id, target, roll, hit, damage, spare=spare
            )

    def finish_off(self, scene: Scene, player: str, request_key: str, target_id: str) -> dict:
        """The player chose to kill somebody unconscious or tied up: no roll, it simply happens."""
        with self._transaction(write=True) as db:
            row = self._load_scene(db, json.dumps(scene), player)
            previous = db.execute(
                "SELECT payload FROM mutations WHERE scope=? AND actor=? AND request_key=?",
                (json.dumps(scene), player, request_key),
            ).fetchone()
            if previous is not None:
                return json.loads(previous["payload"])
            held = self.captives.rows(db, scene).get(target_id)
            if not held or not (held["down"] or held["bound"]) or target_id in self.chapters.absent(db, scene, player):
                raise ValueError("Bu kişi savunmasız değil.")
            target = self._combat_profile(db, scene, row, target_id)
            return self._commit_npc_strike(
                db, scene, player, request_key, row, target_id, target, None, True, target["hp"]
            )

    def _commit_npc_strike(
        self, db, scene, player, request_key, row, target_id, target, roll, hit, damage, *, spare=False
    ):
        """``spare``: a melee blow that would kill leaves the target at 1 HP and unconscious (SRD 5.2.1)."""
        scope = json.dumps(scene)
        story = self.adventure._row(db, scene)
        hp = max(0, target["hp"] - damage)
        knocked_out = spare and hit and hp == 0 and target_id is not None
        if knocked_out:
            hp, damage = 1, target["hp"] - 1
        sequence = row["last_sequence"] + 1
        event = {
            **scene._asdict(),
            "event_id": uuid4().hex,
            "schema_version": 1,
            "sequence": sequence,
            "actor": player,
            "target_id": target_id,
            "visible_to_players": sorted(self.vision.near(db, scene, player)),
            "roll": roll,
            "hit": hit,
            "critical": roll == 20,
            "damage": damage,
            "hp_before": target["hp"],
            "hp": hp,
            "reaction": "fallen" if hp == 0 or knocked_out else ("wounded" if hit else "defensive"),
        }
        if knocked_out:
            event["knocked_out"] = True
        db.execute(
            "INSERT INTO mutations VALUES (?, ?, ?, ?, ?)", (scope, sequence, player, request_key, json.dumps(event))
        )
        if knocked_out:
            self.captives.knock_out(db, scene, target_id)
        if hp == 0 and target_id is not None:
            self.captives.dead(db, scene, target_id)
            db.execute(
                "INSERT INTO campaign_deaths VALUES (?,?,?,?,?)",
                (scene.world_id, scene.campaign_id, target_id, scope, event["event_id"]),
            )
        if target_id == self._primary_target(scene):
            db.execute("UPDATE scenes SET hp = ?, last_sequence = ? WHERE scope = ?", (hp, sequence, scope))
        else:
            db.execute("UPDATE combat_targets SET hp = ? WHERE scope = ? AND target_id = ?", (hp, scope, target_id))
            db.execute("UPDATE scenes SET last_sequence = ? WHERE scope = ?", (sequence, scope))
        if story is not None and target_id is not None:
            self.memory.relationship(
                scene,
                "internal-relation:" + event["event_id"],
                target_id,
                player,
                "strain",
                ATTACK_LINE,
                audience=tuple(event["visible_to_players"]),
                database=db,
            )
            self.deeds.harmed(db, scene, player, target_id, event["event_id"])
        self.adventure.combat(db, scene, event["event_id"])
        return event

    def view(self, scene: Scene, player: str) -> dict:
        if not player:
            raise PermissionError("Player identity is required")
        scope = json.dumps(scene)
        with self._transaction() as db:
            row = self._load_scene(db, scope, player)
            rows = db.execute("SELECT payload FROM mutations WHERE scope = ? ORDER BY sequence", (scope,))
            events = [json.loads(event["payload"]) for event in rows]
            hp = 0 if self._primary_target(scene) in self.captives.down(db, scene, (player,)) else row["hp"]
            return {
                "hp": hp,
                "can_attack": self._holds_turn(row, player) and hp > 0,
                # A blow struck in another part of the castle is not on this player's screen.
                "events": [event for event in events if player in event.get("visible_to_players", (player,))],
            }

    def combat_status(self, scene: Scene, player: str, *, audience=None) -> dict[str, int]:
        """Target HP as the DM mechanics see it. audience=... narrows the death mask
        to what that viewer may know, for player-facing callers."""
        scope = json.dumps(scene)
        with self._transaction() as db:
            row = self._load_scene(db, scope, player)
            health = {
                target["target_id"]: target["hp"]
                for target in db.execute("SELECT target_id, hp FROM combat_targets WHERE scope = ?", (scope,))
            }
            primary = self._primary_target(scene)
            if primary is not None:
                health[primary] = row["hp"]
            # Canon by default; a caller passing an audience only sees its own deaths.
            for target_id in self._out(db, scene, audience, player):
                if target_id in health:
                    health[target_id] = 0
            return health

    def ignored_message(self, scene, player, key, reason=None):
        """Yok sayılan isteğin metnini tutmadan ilk yanıtı yeniden başlatmada da koru."""
        identity = (json.dumps(scene), player, "internal-ignored:" + key)
        with self._transaction(write=reason is not None) as db:
            if reason is not None:
                self._load_scene(db, identity[0], None if player == "dm" else player)
                result = {"kind": "ignored", "message": reason}
                db.execute(
                    "INSERT OR IGNORE INTO rules_commands VALUES (?,?,?,?,?)",
                    (*identity, "{}", json.dumps(result)),
                )
            row = db.execute(
                "SELECT result FROM rules_commands WHERE scope=? AND actor=? AND key=?", identity
            ).fetchone()
            return json.loads(row["result"]) if row else None

    def post_table_message(
        self,
        scene: Scene,
        author: str,
        key: str,
        text: str,
        *,
        revoke_attack: bool = False,
        channel: str = "character",
        manual=None,
        near: str | None = None,
        private: bool = False,
        dm_only: bool = False,
    ) -> dict:
        """``near``: DM yanıtını bu oyuncunun yanındakiler duyar. ``private``: yalnız oyuncu duyar.
        ``dm_only``: oyuncunun sözünü "Yalnız DM" düğmesi işaretledi; sözcüklerine bakılmaz."""
        private = private or dm_only
        if channel not in {"character", "table"}:
            raise ValueError("Unknown table channel")
        scope = json.dumps(scene)
        with self._transaction(write=True) as db:
            self._load_scene(db, scope, None if author == "dm" else author)
            inserted = db.execute(
                """
                INSERT INTO table_messages(scope, author, request_key, text, channel) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(scope, author, request_key) DO NOTHING
            """,
                (scope, author, key, text, channel),
            )
            row = db.execute(
                """
                SELECT id, author, text, channel FROM table_messages
                WHERE scope = ? AND author = ? AND request_key = ?
            """,
                (scope, author, key),
            ).fetchone()
            if row["text"] != text:
                raise ValueError("Request key already used for a different message")
            speaker = near if author == "dm" else author
            if inserted.rowcount == 1 and private and author != "dm" and (dm_only or not is_hushed(text)):
                self._mark_whisper(db, scene, row["id"], dm_only=dm_only)
            if inserted.rowcount == 1 and speaker and (channel == "character" or private):
                self._heard(db, scene, row["id"], speaker, private=private)
            if manual and inserted.rowcount == 1 and author == "dm" and channel == "character":
                manual(db, scene, text)
            if revoke_attack and inserted.rowcount == 1:
                db.execute("DELETE FROM attack_permissions WHERE scope = ? AND player = ?", (scope, author))
                self.adventure.cancel_pending(db, scene, author)
            message = dict(row)
        return message

    def _mark_whisper(self, db, scene, message_id, *, dm_only=False):
        """Kendi sözcüklerinden anlaşılmayan özel satır (düğmeyle ya da özel bir sözün ardından gelen) işaretlenir."""
        whole = self.chapters._load(db, scene)
        whole.setdefault("whispers", []).append(message_id)
        if dm_only:
            whole.setdefault("dm_only", []).append(message_id)
        self.chapters._save(db, scene, whole)

    def dm_only(self, scene, player, key, flag: bool | None) -> bool:
        """Bu sözü "Yalnız DM" düğmesi mi işaretliyor? ``flag``: sayfanın gönderdiği işaret, None ise hiç gelmedi.

        Yeniden gönderilen söz ilk işaretini korur. İşaret gelmediyse oyuncunun son sözüne bakılır: o özelse bu da özel."""
        with self._transaction() as db:
            marked = self.chapters._load(db, scene).get("dm_only", ())
            where = (json.dumps(scene), player)
            sent = db.execute(
                "SELECT id FROM table_messages WHERE scope=? AND author=? AND request_key=?", (*where, key)
            ).fetchone()
            if sent:
                return sent["id"] in marked
            if flag is not None:
                return flag
            last = db.execute("SELECT MAX(id) FROM table_messages WHERE scope=? AND author=?", where).fetchone()[0]
            return last in marked

    def said_to_dm_only(self, scene, message_id) -> bool:
        with self._transaction() as db:
            return message_id in self.chapters._load(db, scene).get("dm_only", ())

    def replied(self, scene, message_id) -> bool:
        """Yalnız DM'e söylenen bu söze cevap yazıldı mı?"""
        with self._transaction() as db:
            aside = self.chapters._load(db, scene).get("aside", {})
        return message_id in aside.values() or self.answered(scene, message_id)

    def roll_source(self, scene, player) -> int | None:
        """Oyuncunun bekleyen ya da az önce attığı zarı hangi sözü açtı?"""
        with self._transaction() as db:
            return self._roll_source(db, scene, player)

    @staticmethod
    def _roll_source(db, scene, player) -> int | None:
        row = db.execute(
            "SELECT key FROM rules_commands WHERE scope=? AND actor='dm' AND key LIKE 'auto-check:%' "
            "AND input ->> '$.player'=? ORDER BY rowid DESC LIMIT 1",
            (json.dumps(scene), player),
        ).fetchone()
        number = row["key"].partition(":")[2] if row else ""
        return int(number) if number.isdigit() else None

    def own_check(self, db, scene, player, check) -> bool:
        """Bekleyen zarı oyuncunun yalnız DM'e söylediği söz mü açtı? Öyleyse arkadaşı varlığını da bilmez."""
        marked = self.chapters._load(db, scene).get("dm_only", ())
        return bool(check.get("auto") and marked) and self._roll_source(db, scene, player) in marked

    def strike_source(self, scene, player) -> int | None:
        """Oyuncunun bekleyen saldırısını hangi sözü ilan etti (``RulesRoom.said``)? Ondan sonra yalnız DM'e konuştuysa
        zarı da o özel sözün devamıdır."""
        with self._transaction() as db:
            last = db.execute(
                "SELECT MAX(id) FROM table_messages WHERE scope=? AND author=?", (json.dumps(scene), player)
            ).fetchone()[0]
            if last in self.chapters._load(db, scene).get("dm_only", ()):
                return last
            rows = db.execute(
                "SELECT key FROM rules_commands WHERE scope=? AND actor=? AND key LIKE 'said:%' ORDER BY rowid DESC",
                (json.dumps(scene), player),
            ).fetchall()
        numbers = (row["key"].partition(":")[2] for row in rows)
        return next((int(number) for number in numbers if number.isdigit()), None)

    def tell_others(self, scene, player, key, text):
        """Sonucu DM yalnız ``player``e anlatacak; yanındakiler motorun sade cümlesini okur."""
        if len(self.vision.company(scene, player)) < 2:
            return
        row = self.post_table_message(scene, "dm", key, text, near=player)
        with self._transaction(write=True) as db:
            whole = self.chapters._load(db, scene)
            whole.setdefault("others", {})[str(row["id"])] = player
            self.chapters._save(db, scene, whole)

    @contextmanager
    def answering(self, scene, player, message_id: int | None):
        """Düğmeyle özel söylenen ``message_id`` sözüne blok içinde yazılan her DM cevabı yalnız ``player``e görünür."""
        if message_id is None or not self.said_to_dm_only(scene, message_id):
            yield
            return
        token = _ASIDE.set((scene, player, message_id))
        try:
            yield
        finally:
            _ASIDE.reset(token)

    def _keep_aside(self, db, scene, player, message_id, line, memory):
        """Cevap satırlarını ve hafızasını yazıldıkları işlemde kapatır. Masanın ortak olayı (``_SHARED``) açık kalır."""
        scope = json.dumps(scene)
        rows = db.execute(
            "SELECT id, request_key FROM table_messages WHERE scope=? AND author='dm' AND id>?", (scope, line)
        ).fetchall()
        story = self.adventure._row(db, scene) if rows else None
        ended = bool(story and self.adventure.read(story).ending)
        for row in rows:
            key = row["request_key"]
            if _SHARED.match(key) or key.startswith("internal-adventure:choice:") and ended:
                continue
            self.vision.overhear(db, scene, row["id"], (player,), own=len(self.vision.near(db, scene, player)) > 1)
            whole = self.chapters._load(db, scene)
            whole.setdefault("aside", {})[str(row["id"])] = message_id
            self.chapters._save(db, scene, whole)
            db.execute(
                "UPDATE memory_records SET audience=? WHERE id>? AND request_key=? AND world_id=? AND campaign_id=?",
                (json.dumps([player]), memory, key, *scene[:2]),
            )

    def cover_way(self, scene):
        """Yalnız DM'e söylenen kendi yolu, arkadaşı peşinden gelince ortak bağlama sözüyle geçmez."""

        def shared(whole):
            owns = [own for own in whole.get("vision", {}).get("where", {}).values() if own.get("off")]
            marked = [own for own in owns if own.get("off_at") in whole.get("dm_only", ())]
            return [
                own
                for own in marked
                if own["off"] != OWN_WAY.format(own["off_at"])
                and sum(one["off_at"] == own["off_at"] for one in marked) > 1
            ]

        with self._transaction() as db:
            if not shared(self.chapters._load(db, scene)):
                return
        with self._transaction(write=True) as db:
            whole = self.chapters._load(db, scene)
            for own in shared(whole):
                own["off"] = OWN_WAY.format(own["off_at"])
            self.chapters._save(db, scene, whole)

    def whispered(self, db, scene, message_id) -> bool:
        """Kayıtlı satır özel mi: kendi sözcükleriyle ya da işaretiyle."""
        row = db.execute("SELECT text FROM table_messages WHERE id=?", (message_id,)).fetchone()
        return bool(row and is_hushed(row["text"])) or message_id in self.chapters._load(db, scene).get("whispers", ())

    def is_private(self, scene: Scene, player: str, key: str, *versions: str) -> bool:
        """Yazılacak söz yalnız DM'e mi? ``versions``: aynı sözün duyulan hâlleri; biri özelse söz özeldir."""
        if any(map(is_hushed, versions)):
            return True
        with self._transaction() as db:
            where = (json.dumps(scene), player)
            sent = db.execute(
                "SELECT id FROM table_messages WHERE scope=? AND author=? AND request_key=?", (*where, key)
            ).fetchone()
            if sent:  # aynı söz yeniden gönderildi
                return self.whispered(db, scene, sent["id"])
            said = db.execute(
                "SELECT id, text FROM table_messages WHERE scope=? AND author=? ORDER BY id DESC LIMIT 12", where
            ).fetchall()
            whole = self.chapters._load(db, scene)
        marked = dict.fromkeys(whole.get("whispers", ()), True) | dict.fromkeys(whole.get("dm_only", ()), BUTTON)
        return grants_privacy(*((row["text"], marked.get(row["id"], False)) for row in said))

    def _heard(self, db, scene, message_id, player, *, private=False):
        """Records who was close enough to hear a line; nothing is written while the table is together."""
        near = self.vision.near(db, scene, player)
        self.vision.overhear(db, scene, message_id, (player,) if private else near, own=private and len(near) > 1)

    def _lines(self, db, scene, viewer) -> list[dict]:
        unheard = self.vision.unheard(db, scene, viewer)
        # Eski kayıtta fısıltı ve ona verilen yanıt için dinleyici listesi yazılmamış olabilir.
        hushed = {d["key"] for d in self.deeds._load(db, scene) if d.get("hushed") and d["seat"] != viewer}
        whole = self.chapters._load(db, scene)
        hushed |= {f"say:{line}" for line in whole.get("whispers", ())}
        aside, others = whole.get("aside", {}), whole.get("others", {})
        rows = db.execute(
            "SELECT id, author, text, channel, request_key FROM table_messages WHERE scope = ? ORDER BY id",
            (json.dumps(scene),),
        )
        lines, hidden = [], {str(message_id) for message_id in unheard}
        for row in rows:
            if viewer != "dm" and row["author"] not in ("dm", viewer):
                if f"say:{row['id']}" in hushed or is_hushed(row["text"]):
                    hidden.add(str(row["id"]))
                    continue
            if row["id"] in unheard:
                continue
            if viewer and others.get(str(row["id"])) == viewer:
                continue
            if row["author"] == "dm" and str(aside.get(str(row["id"]))) in hidden:
                continue
            if hidden and row["author"] == "dm":
                kind, _, ids = row["request_key"].partition(":")
                if kind in {"internal-turn", "internal-ooc"} and hidden.intersection(ids.split("+")):
                    continue
            lines.append({key: row[key] for key in ("id", "author", "text", "channel")})
        return lines

    def table_messages(self, scene: Scene, viewer: str) -> list[dict]:
        """What this viewer heard: lines spoken elsewhere in the castle are not in the list."""
        with self._transaction() as db:
            self._load_scene(db, json.dumps(scene), None if viewer == "dm" else viewer)
            return self._lines(db, scene, viewer)

    def narration_text(self, scene: Scene, viewer: str, message_id: int) -> str | None:
        # Eski kayıtlarda da yalnız oyuncunun görebildiği DM yanıtı seslendirilebilir.
        try:
            lines = self.table_messages(scene, viewer)
        except PermissionError:
            return None
        return next((m["text"] for m in lines if m["id"] == message_id and m["author"] == "dm"), None)

    def attack_approved(self, scene: Scene, player: str) -> bool:
        with self._transaction() as db:
            try:
                row = self._load_scene(db, json.dumps(scene), player)
            except PermissionError:
                return False
            approval = db.execute(
                "SELECT target_id FROM attack_permissions WHERE scope = ? AND player = ?", (json.dumps(scene), player)
            ).fetchone()
            if approval is None or (not self._holds_turn(row, player) and self.adventure._row(db, scene) is None):
                return False
            target_id = approval["target_id"] or self._primary_target(scene)
            return self._load_combat_target(db, scene, row, target_id)["hp"] > 0

    def revoke_attack_approval(self, scene: Scene, player: str):
        with self._transaction(write=True) as db:
            db.execute("DELETE FROM attack_permissions WHERE scope = ? AND player = ?", (json.dumps(scene), player))

    def record_dm_decision(
        self,
        scene: Scene,
        player: str,
        action_id: int,
        text: str,
        approved_target: str | None,
        adventure_move=None,
        *,
        adjudicate=None,
        private=False,
        joined=(),
    ):
        """``private``: only the acting player hears the answer (what they alone saw or listened to).
        ``joined``: ids of the other players' lines this one answer also covers."""
        scope = json.dumps(scene)
        with self._transaction(write=True) as db:
            row = self._load_scene(db, scope, player)
            self._stamp_versions(db, scene)
            if self.turn_reply(db, scene, action_id):
                return
            key = "internal-turn:" + "+".join(map(str, (action_id, *joined)))
            entry = db.execute(
                """
                INSERT INTO table_messages(scope, author, request_key, text) VALUES (?, 'dm', ?, ?)
                ON CONFLICT(scope, author, request_key) DO NOTHING
            """,
                (scope, key, text),
            )
            if entry.rowcount != 1:
                return
            # DM düşünürken geri dönen oyuncu, duymadığı sorunun yanıtını da duyamaz.
            near = self.vision.near(db, scene, player)
            heard = self.chapters._load(db, scene).get("heard", {})
            listeners = {player} if private else set(near)
            for message_id in (action_id, *joined):
                listeners.intersection_update(heard.get(str(message_id), near))
            # Masa dışı bir söz ("çay alıp geliyorum") bekleyen hikâye cevabını geçersiz kılmaz.
            latest = db.execute(
                "SELECT MAX(id) FROM table_messages WHERE scope = ? AND author = ? AND (channel <> 'table' OR id = ?)",
                (scope, player, action_id),
            ).fetchone()[0]
            if latest != action_id:
                if adjudicate:
                    db.execute(
                        "UPDATE table_messages SET text=? WHERE id=?",
                        ("Daha yeni bir hamle geldi. Önceki yanıt uygulanmadı.", entry.lastrowid),
                    )
            elif adjudicate:
                safe = adjudicate(db, text)
                if safe != text:
                    db.execute("UPDATE table_messages SET text=? WHERE id=?", (safe, entry.lastrowid))
                    text, approved_target, adventure_move = safe, None, None
            # Karar bölüm kaydını yeniden yazabilir. Dinleyicileri son duruma işle.
            self.vision.overhear(db, scene, entry.lastrowid, listeners, own=private and len(near) > 1)
            if latest != action_id:
                return
            db.execute("DELETE FROM attack_permissions WHERE scope = ? AND player = ?", (scope, player))
            combat = self.rules._load(db, scene)
            if combat and not combat["ended"]:
                return text
            if approved_target is not None and (
                self._holds_turn(row, player) or self.adventure._row(db, scene) is not None
            ):
                target = self._load_combat_target(db, scene, row, approved_target, (player,))
                if target["hp"] > 0:
                    db.execute(
                        "INSERT INTO attack_permissions(scope, player, target_id) VALUES (?, ?, ?)",
                        (scope, player, approved_target),
                    )

            self.adventure.propose(db, scene, player, action_id, adventure_move)
            return text

    @staticmethod
    def turn_reply(db, scene: Scene, message_id):
        """The DM line that answered this message, alone or together with others ("internal-turn:12+13")."""
        return db.execute(
            """SELECT id, text FROM table_messages WHERE scope = ? AND author = 'dm' AND request_key LIKE 'internal-turn:%'
            AND instr('+' || substr(request_key, 15) || '+', '+' || ? || '+')""",
            (json.dumps(scene), str(message_id)),
        ).fetchone()

    def answered(self, scene: Scene, message_id: int) -> bool:
        with self._transaction() as db:
            return self.turn_reply(db, scene, message_id) is not None

    def answered_together(self, scene: Scene) -> frozenset[int]:
        """Lines that were answered inside somebody else's turn."""
        with self._transaction() as db:
            keys = db.execute(
                "SELECT request_key FROM table_messages WHERE scope = ? AND author = 'dm' AND request_key LIKE 'internal-turn:%+%'",
                (json.dumps(scene),),
            ).fetchall()
        return frozenset(int(part) for row in keys for part in row[0].partition(":")[2].split("+")[1:])

    def has_table_reply(self, scene: Scene, key: str) -> bool:
        with self._transaction() as db:
            return (
                db.execute(
                    "SELECT 1 FROM table_messages WHERE scope = ? AND author = 'dm' AND request_key = ?",
                    (json.dumps(scene), key),
                ).fetchone()
                is not None
            )

    def dm_attack_odds(
        self, scene: Scene, target_id: str | None = None, *, player: str | None = None
    ) -> AttackOdds | None:
        """Internal query for one defender. The player projection never exposes these odds."""
        with self._transaction() as db:
            row = self._load_scene(db, json.dumps(scene), player)
            target = self._load_combat_target(
                db, scene, row, target_id or self._primary_target(scene), (player,) if player is not None else None
            )
            combat = self.rules._load(db, scene)
            if player is not None and combat and not combat["ended"]:
                return None
            if player is not None and (
                target["hp"] == 0 or (not self._holds_turn(row, player) and self.adventure._row(db, scene) is None)
            ):
                return None
            return attack_odds(armor_class=target["armor_class"], modifier=row["attack_modifier"])

    def npc_can_speak(self, scene: Scene, target_id: str | None = None) -> bool:
        with self._transaction() as db:
            row = self._load_scene(db, json.dumps(scene))
            return self._load_combat_target(db, scene, row, target_id or self._primary_target(scene))["hp"] > 0

    def checkpoint(self, scene: Scene) -> None:
        scope = json.dumps(scene)
        with self._transaction(write=True) as db:
            self._load_scene(db, scope)
            db.execute(
                """
                UPDATE scenes SET checkpoint_hp = hp, checkpoint_sequence = last_sequence WHERE scope = ?
            """,
                (scope,),
            )
            db.execute("UPDATE combat_targets SET checkpoint_hp = hp WHERE scope = ?", (scope,))

    def recover(self, scene: Scene) -> int:
        scope = json.dumps(scene)
        with self._transaction(write=True) as db:
            row = self._load_scene(db, scope)
            primary = self._primary_target(scene)
            health = {
                target["target_id"]: target["checkpoint_hp"]
                for target in db.execute(
                    "SELECT target_id, checkpoint_hp FROM combat_targets WHERE scope = ?", (scope,)
                )
            }
            health[primary] = row["checkpoint_hp"]
            sequence = row["checkpoint_sequence"]
            events = db.execute(
                """
                SELECT sequence, payload FROM mutations WHERE scope = ? AND sequence > ? ORDER BY sequence
            """,
                (scope, sequence),
            )
            for event in events:
                mutation = json.loads(event["payload"])
                target_id = mutation.get("target_id") or primary
                if target_id not in health:
                    raise ValueError("Unknown target in mutation chain")
                hp = health[target_id]
                if (
                    event["sequence"] != sequence + 1
                    or mutation["hp_before"] != hp
                    or mutation["hp"] != max(0, hp - mutation["damage"])
                ):
                    raise ValueError("Invalid mutation chain")
                health[target_id] = mutation["hp"]
                sequence = event["sequence"]
            if sequence != row["last_sequence"]:
                raise ValueError("Incomplete mutation chain")
            hp = health.pop(primary)
            db.execute("UPDATE scenes SET hp = ? WHERE scope = ?", (hp, scope))
            db.executemany(
                "UPDATE combat_targets SET hp = ? WHERE scope = ? AND target_id = ?",
                [(target_hp, scope, target_id) for target_id, target_hp in health.items()],
            )
        return hp
