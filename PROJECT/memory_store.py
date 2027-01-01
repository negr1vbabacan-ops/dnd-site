"""Persistent, scoped memory. Audience and learned knowledge are independent."""

import json
import re
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from time import time_ns

from npc_profiles import SAID, SHIFTS, resolve_shift
from reflex import words

KINDS = frozenset({"fact", "rumor", "belief", "false"})
ENTITY_TYPES = frozenset({"player", "npc", "location", "event", "relationship"})
#: NPC başına DM'e giden son olay sayısı ve kayıtta tutulan oyuncu sözünün uzunluğu.
RELATIONSHIP_EVENTS = 4
SAID_CHARS = 140
# Eski NPC anısının dinleyicileri geniş tutulmuş olabilir. Asıl oturumdaki işaret alıntıdan bağımsızdır.
VISIBLE_RELATION = """
    (record.request_key NOT LIKE 'internal-relation:turn:%' OR (
      NOT EXISTS (
        SELECT 1 FROM json_each(record.subjects) owner, json_each(:viewers) viewer
        WHERE owner.value ->> '$.kind' = 'player' AND viewer.value <> owner.value ->> '$.id'
          AND (is_hushed(record.content) OR EXISTS (
            SELECT 1 FROM table_messages line
            WHERE line.id=substr(record.request_key, length('internal-relation:turn:')+1)
              AND line.scope ->> '$[0]' = record.world_id AND line.scope ->> '$[1]' = record.campaign_id
              AND line.scope ->> '$[2]' = record.session_id AND line.scope ->> '$[3]' = record.scene_id
              AND is_hushed(line.text)
          ))
      ) AND NOT EXISTS (
        SELECT 1 FROM chapter_runs run, json_each(run.state, '$.deeds') deed
        WHERE run.scope ->> '$[0]' = record.world_id AND run.scope ->> '$[1]' = record.campaign_id
          AND run.scope ->> '$[2]' = record.session_id AND run.scope ->> '$[3]' = record.scene_id
          AND deed.value ->> '$.key' = 'say:' || substr(record.request_key, length('internal-relation:turn:')+1)
          AND (deed.value ->> '$.hushed' = 1 OR is_hushed(coalesce(deed.value ->> '$.said', '')))
          AND EXISTS (SELECT 1 FROM json_each(:viewers) WHERE value <> deed.value ->> '$.seat')
    )))
"""
REFERENCE = re.compile(r"[a-z0-9][a-z0-9_.:-]{0,95}\Z")
STOP = set(
    "acaba ama bana beni ben bir biz bu bunlar da de diye daha eski onceki oturum icin ise mi mu ne oldu olan onu su ve veya ya yani".split()
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_records (
    id INTEGER PRIMARY KEY,
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    scene_id TEXT NOT NULL,
    request_key TEXT NOT NULL,
    level INTEGER NOT NULL CHECK(level BETWEEN 0 AND 5),
    kind TEXT NOT NULL CHECK(kind IN ('fact', 'rumor', 'belief', 'false')),
    content TEXT NOT NULL,
    subjects TEXT NOT NULL,
    audience TEXT,
    known_by TEXT,
    canon_key TEXT,
    event_key TEXT,
    recorded_ns INTEGER NOT NULL,
    terms TEXT,
    excerpt TEXT,
    UNIQUE(world_id, campaign_id, session_id, scene_id, request_key)
);
CREATE UNIQUE INDEX IF NOT EXISTS memory_canon_key
    ON memory_records(world_id, campaign_id, canon_key)
    WHERE canon_key IS NOT NULL AND kind = 'fact';
CREATE UNIQUE INDEX IF NOT EXISTS memory_event_key
    ON memory_records(world_id, campaign_id, event_key) WHERE event_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS memory_scope
    ON memory_records(world_id, campaign_id, level, session_id, scene_id);
CREATE INDEX IF NOT EXISTS memory_pending ON memory_records(id) WHERE terms IS NULL;
"""


@dataclass(frozen=True)
class EntityRef:
    kind: str
    id: str

    def __post_init__(self):
        if self.kind not in ENTITY_TYPES or not REFERENCE.fullmatch(self.id):
            raise ValueError("Invalid memory entity reference")


@dataclass(frozen=True)
class MemoryRecord:
    id: int
    kind: str
    content: str
    level: int
    subjects: tuple[EntityRef, ...]
    session_id: str
    scene_id: str
    recorded_ns: int

    def context(self):
        return {
            "kind": self.kind,
            "content": self.content,
            "level": self.level,
            "subjects": [asdict(subject) for subject in self.subjects],
        }


def terms(text):
    return {token for token in words(text).split() if len(token) >= 3 and token not in STOP}


def akin(a, b):
    """Aynı kökün iki çekimi mi? "kılıcıma" ile "kılıcımın", "cebime" ile "cebimde" aynı şeyden söz eder."""
    if a == b:
        return True
    short = min(len(a), len(b))
    if short < 4:
        return False
    if a.startswith(b) or b.startswith(a):
        return True
    shared = next((i for i in range(short) if a[i] != b[i]), short)
    return shared >= 4 and 3 * shared >= 2 * short and max(len(a), len(b)) - shared <= 4


def matches(query, index):
    # Short Turkish inflections can share a root without a language-specific dependency.
    return sum(any(akin(a, b) for b in index) for a in query)


def estimated_tokens(records):
    # UTF-8 bytes provide a conservative budget approximation, not a provider token count.
    return (len(json.dumps(records, ensure_ascii=False).encode("utf-8")) + 2) // 3


class MemoryStore:
    def __init__(self, transaction):
        self._transaction = transaction

    def relationship(self, scene, request_key, npc, player, change, content, *, audience, database=None):
        if (
            change not in {"trust", "strain", "boundary", "repair"}
            or player not in audience
            or len(content.strip()) > 240
        ):
            raise ValueError("Invalid relationship event")
        return self.remember(
            scene,
            request_key,
            level=3,
            kind="fact",
            content=content,
            subjects=(
                EntityRef("npc", npc),
                EntityRef("player", player),
                EntityRef("relationship", f"{npc}:{player}:{change}"),
            ),
            audience=audience,
            known_by=(npc,),
            database=database,
        )

    def retire_seat(self, scene, seat, alias):
        """LB29: memory belongs to the character, not to the chair.

        When a seat is handed back, every record of this campaign that names the seat
        (audience, known_by, a ``player`` subject, an NPC relationship toward it) is
        moved to the departed character's retired id ``alias``. Nothing is deleted:
        the DM and the other seats who were there keep the memory, NPCs still
        remember the departed character, but the chair's next holder never matches
        it (an audience must contain every viewer). Returns how many records moved."""

        def swap(values):
            return sorted({alias if value == seat else value for value in values})

        def swap_ref(ref):
            if ref.get("kind") == "player" and ref.get("id") == seat:
                return dict(ref, id=alias)
            if ref.get("kind") == "relationship":
                parts = ref.get("id", "").split(":")
                if len(parts) == 3 and parts[1] == seat:
                    return dict(ref, id=f"{parts[0]}:{alias}:{parts[2]}")
            return ref

        moved = 0
        needle = json.dumps(seat)
        with self._transaction(write=True) as db:
            rows = db.execute(
                """SELECT id, audience, known_by, subjects FROM memory_records
                WHERE world_id=? AND campaign_id=? AND (instr(COALESCE(audience,''), ?) OR
                      instr(COALESCE(known_by,''), ?) OR instr(subjects, ?))""",
                (scene.world_id, scene.campaign_id, needle, needle, ":" + seat + ":"),
            ).fetchall()
            rows += db.execute(
                """SELECT id, audience, known_by, subjects FROM memory_records
                WHERE world_id=? AND campaign_id=? AND instr(subjects, ?)""",
                (scene.world_id, scene.campaign_id, needle),
            ).fetchall()
            seen = set()
            for row in rows:
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                audience = None if row["audience"] is None else json.dumps(swap(json.loads(row["audience"])))
                known_by = None if row["known_by"] is None else json.dumps(swap(json.loads(row["known_by"])))
                subjects = json.dumps([swap_ref(ref) for ref in json.loads(row["subjects"])])
                if (audience, known_by, subjects) != (row["audience"], row["known_by"], row["subjects"]):
                    db.execute(
                        "UPDATE memory_records SET audience=?, known_by=?, subjects=? WHERE id=?",
                        (audience, known_by, subjects, row["id"]),
                    )
                    moved += 1
        return moved

    def relationship_context(self, scene, npcs, player, viewers):
        if not npcs or not viewers:
            return {}
        with self._transaction() as db:
            rows = db.execute(
                f"""
                WITH visible AS (
                    SELECT npc.value AS npc, record.content, ref.value ->> '$.id' AS identity,
                           ROW_NUMBER() OVER (PARTITION BY npc.value ORDER BY record.id DESC) AS rank
                    FROM memory_records record, json_each(:npcs) npc, json_each(record.subjects) ref
                    WHERE record.world_id=:world AND record.campaign_id=:campaign
                      AND record.level=3 AND record.kind='fact' AND ref.value ->> '$.kind'='relationship'
                      AND substr(ref.value ->> '$.id', 1, length(npc.value || ':' || :player || ':'))
                          = npc.value || ':' || :player || ':'
                      AND npc.value IN (SELECT value FROM json_each(record.known_by))
                      AND {VISIBLE_RELATION}
                      AND (record.audience IS NULL OR NOT EXISTS (
                          SELECT 1 FROM json_each(:viewers) viewer WHERE viewer.value NOT IN
                          (SELECT value FROM json_each(record.audience))))
                )
                SELECT npc, content, identity FROM visible
                WHERE rank<=12 ORDER BY rank DESC
            """,
                {
                    "world": scene.world_id,
                    "campaign": scene.campaign_id,
                    "npcs": json.dumps(npcs),
                    "player": player,
                    "viewers": json.dumps(viewers),
                },
            ).fetchall()
        result = {}
        for row in rows:
            event = {"change": row["identity"].rsplit(":", 1)[-1], "event": row["content"]}
            events = result.setdefault(row["npc"], [])
            if not events or events[-1] != event:  # bir savaştaki her darbe ayrı anı değildir
                events.append(event)
        return {npc: events[-RELATIONSHIP_EVENTS:] for npc, events in result.items()}

    def relationship_states(self, scene, player, viewers, *, database=None):
        """Latest visible relationship change per NPC, as the raw change key.

        Read-only companion to relationship_context: it answers "how does this NPC
        currently stand with this player" without the caller having to know which
        NPCs exist. It applies the same audience/known_by filter, so a state only
        surfaces if this player could have witnessed the event behind it, and an
        NPC with no record is simply absent -- no default, no neutral guess.
        """
        if not player or not viewers:
            return {}
        with nullcontext(database) if database is not None else self._transaction() as db:
            rows = db.execute(
                f"""
                WITH seen AS (
                    SELECT npc.value ->> '$.id' AS npc, record.id AS rid,
                           rel.value ->> '$.id' AS identity
                    FROM memory_records record, json_each(record.subjects) npc,
                         json_each(record.subjects) rel
                    WHERE record.world_id=:world AND record.campaign_id=:campaign
                      AND record.level=3 AND record.kind='fact'
                      AND npc.value ->> '$.kind'='npc'
                      AND rel.value ->> '$.kind'='relationship'
                      AND substr(rel.value ->> '$.id', 1,
                                 length(npc.value ->> '$.id' || ':' || :player || ':'))
                          = npc.value ->> '$.id' || ':' || :player || ':'
                      AND npc.value ->> '$.id' IN (SELECT value FROM json_each(record.known_by))
                      AND {VISIBLE_RELATION}
                      AND (record.audience IS NULL OR NOT EXISTS (
                          SELECT 1 FROM json_each(:viewers) viewer WHERE viewer.value NOT IN
                          (SELECT value FROM json_each(record.audience))))
                ),
                latest AS (
                    SELECT npc, identity,
                           ROW_NUMBER() OVER (PARTITION BY npc ORDER BY rid DESC) AS rank
                    FROM seen
                )
                SELECT npc, identity FROM latest WHERE rank=1
            """,
                {
                    "world": scene.world_id,
                    "campaign": scene.campaign_id,
                    "player": player,
                    "viewers": json.dumps(list(viewers)),
                },
            ).fetchall()
        return {row["npc"]: row["identity"].rsplit(":", 1)[-1] for row in rows}

    def npcs_with_history(self, scene, audience):
        """NPCs that share a relationship event with someone here, as everyone present may know it."""
        return {npc for player in audience for npc in self.relationship_states(scene, player, audience)}

    def npc_shift(self, scene, action_id, npc, player, kind, *, audience, said=None):
        """Record what a player's committed line left on an NPC; an identical latest event is not repeated.

        ``said`` keeps the player's own words so the NPC remembers what was given or threatened."""
        content = SHIFTS[kind][1]
        events = self.relationship_context(scene, (npc,), player, audience).get(npc, [])
        change = resolve_shift(kind, events)
        quote = " ".join(re.sub(r'["“”«»]', "", said or "").split())
        if quote:
            content += f'{SAID}"{quote if len(quote) <= SAID_CHARS else quote[:SAID_CHARS].rsplit(" ", 1)[0] + "…"}"'
        if change is None or events and events[-1]["event"] == content:
            return None
        return self.relationship(
            scene, f"internal-relation:turn:{action_id}", npc, player, change, content, audience=audience
        )

    def remember(
        self,
        scene,
        request_key,
        *,
        level,
        kind,
        content,
        subjects=(),
        audience=(),
        known_by=(),
        canon_key=None,
        event_key=None,
        world_shared=False,
        database=None,
    ):
        if (
            not all(scene)
            or not 1 <= len(request_key) <= 80
            or type(level) is not int
            or not 0 <= level <= 5
            or kind not in KINDS
            or not 1 <= len(content.strip()) <= 1000
        ):
            raise ValueError("Invalid memory record")
        if canon_key is not None and (kind != "fact" or level < 3 or not REFERENCE.fullmatch(canon_key)):
            raise ValueError("Only persistent facts may claim a canon key")
        if event_key is not None and (level < 3 or not REFERENCE.fullmatch(event_key)):
            raise ValueError("Campaign event keys require persistent scope")
        if world_shared and (level != 4 or kind != "fact" or audience is not None):
            raise ValueError("World sharing requires an explicitly public world fact")
        if level == 5 and audience != ():
            raise ValueError("DM secrets must stay local")
        for principals in (audience, known_by):
            if principals is not None and any(not REFERENCE.fullmatch(name) for name in principals):
                raise ValueError("Invalid principal")

        scope = (
            scene.world_id,
            "" if world_shared else scene.campaign_id,
            scene.session_id,
            scene.scene_id,
            request_key,
        )
        allowed = None if audience is None else json.dumps(sorted(set(audience)))
        witnesses = None if known_by is None else json.dumps(sorted(set(known_by)))
        refs = json.dumps([asdict(ref) for ref in sorted(set(subjects), key=lambda ref: (ref.kind, ref.id))])
        values = (level, kind, content.strip(), refs, allowed, witnesses, canon_key, event_key)
        with nullcontext(database) if database is not None else self._transaction(write=True) as db:
            previous = db.execute(
                """
                SELECT id, level, kind, content, subjects, audience, known_by, canon_key, event_key
                FROM memory_records WHERE world_id=? AND campaign_id=? AND session_id=? AND scene_id=? AND request_key=?
            """,
                scope,
            ).fetchone()
            if previous:
                if tuple(previous)[1:] != values:
                    raise ValueError("Memory request key already used with different content")
                return previous["id"]
            if event_key is not None:
                replay = db.execute(
                    """
                    SELECT id, level, kind, content, subjects, audience, known_by, canon_key, event_key
                    FROM memory_records WHERE world_id=? AND campaign_id=? AND event_key=?
                """,
                    (scope[0], scope[1], event_key),
                ).fetchone()
                if replay:
                    if tuple(replay)[1:] != values:
                        raise ValueError("Event key conflicts with a recorded event")
                    return replay["id"]
            if (
                canon_key is not None
                and db.execute(
                    """
                SELECT 1 FROM memory_records WHERE world_id=? AND kind='fact' AND canon_key=?
                AND (campaign_id=? OR campaign_id='' OR ?='')
            """,
                    (scope[0], canon_key, scope[1], scope[1]),
                ).fetchone()
            ):
                raise ValueError("Canon fact already established")
            cursor = db.execute(
                """
                INSERT INTO memory_records(world_id,campaign_id,session_id,scene_id,request_key,
                    level,kind,content,subjects,audience,known_by,canon_key,event_key,recorded_ns)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
                (*scope, *values, time_ns()),
            )
            return cursor.lastrowid

    def index_pending(self, limit=64):
        """Durable secondary work. Missing excerpts never delay critical reads."""
        with self._transaction(write=True) as db:
            pending = db.execute(
                """
                SELECT id, content FROM memory_records WHERE terms IS NULL ORDER BY id LIMIT ?
            """,
                (limit,),
            ).fetchall()
            db.executemany(
                "UPDATE memory_records SET terms=?, excerpt=? WHERE id=?",
                [
                    (json.dumps(sorted(terms(row["content"]))), " ".join(row["content"].split())[:180], row["id"])
                    for row in pending
                ],
            )
            return len(pending)

    def retrieve(
        self,
        scene,
        query="",
        *,
        viewers=(),
        speakers=(),
        subjects=(),
        local_dm=False,
        budget=1050,
        exclude_relationships=False,
    ):
        if not local_dm and not viewers:
            raise ValueError("An audience is required")
        wanted = terms(query)
        subjects = {(ref.kind, ref.id) for ref in subjects}
        # Scope and visibility must pass before ranking or producing any snippets.
        with self._transaction() as db:

            def relevance(content, indexed, stored_subjects):
                refs = {(ref["kind"], ref["id"]) for ref in json.loads(stored_subjects)}
                overlap = matches(wanted, json.loads(indexed) if indexed else terms(content))
                return overlap + 4 * len(subjects & refs) if overlap else 0

            db.create_function("memory_relevance", 3, relevance, deterministic=True)
            rows = db.execute(
                f"""
                WITH permitted AS MATERIALIZED (
                    SELECT * FROM memory_records record WHERE world_id=:world AND
                      (campaign_id=:campaign OR (campaign_id='' AND level=4))
                      AND (level>=3 OR session_id=:session)
                      AND (level>=2 OR scene_id=:scene)
                      AND (NOT :exclude_relationships OR NOT EXISTS (
                          SELECT 1 FROM json_each(record.subjects) ref
                          WHERE ref.value ->> '$.kind'='relationship'))
                      AND (:local OR (level<>5 AND
                        {VISIBLE_RELATION} AND
                        (audience IS NULL OR NOT EXISTS (
                            SELECT 1 FROM json_each(:viewers) viewer WHERE viewer.value NOT IN
                            (SELECT value FROM json_each(record.audience))
                        ))
                        AND (known_by IS NULL OR NOT EXISTS (
                            SELECT 1 FROM json_each(:speakers) speaker WHERE speaker.value NOT IN
                            (SELECT value FROM json_each(record.known_by))
                        ))
                      ))
                )
                SELECT *, memory_relevance(content,terms,subjects) AS rank FROM permitted
                WHERE (:local AND :unfiltered) OR rank>0
                ORDER BY rank DESC, id DESC LIMIT 32
            """,
                {
                    "world": scene.world_id,
                    "campaign": scene.campaign_id,
                    "session": scene.session_id,
                    "scene": scene.scene_id,
                    "local": local_dm,
                    "unfiltered": not wanted and not subjects,
                    "viewers": json.dumps(viewers),
                    "speakers": json.dumps(speakers),
                    "exclude_relationships": exclude_relationships,
                },
            ).fetchall()
        records = []
        payload = []
        for row in rows:
            record = MemoryRecord(
                row["id"],
                row["kind"],
                row["content"],
                row["level"],
                tuple(EntityRef(**ref) for ref in json.loads(row["subjects"])),
                row["session_id"],
                row["scene_id"],
                row["recorded_ns"],
            )
            entry = record.context()
            if estimated_tokens([*payload, entry]) <= budget:
                records.append(record)
                payload.append(entry)
        return records
