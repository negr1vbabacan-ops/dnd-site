"""Campaign clock and a small durable causal agenda."""

import json
from contextlib import nullcontext

from memory_store import EntityRef

SCHEMA = """
CREATE TABLE IF NOT EXISTS world_clock (
    world TEXT NOT NULL, campaign TEXT NOT NULL, minute INTEGER NOT NULL,
    PRIMARY KEY(world,campaign)
);
CREATE TABLE IF NOT EXISTS world_advances (
    world TEXT NOT NULL, campaign TEXT NOT NULL, request_key TEXT NOT NULL,
    increment INTEGER NOT NULL, minute INTEGER NOT NULL,
    PRIMARY KEY(world,campaign,request_key)
);
CREATE TABLE IF NOT EXISTS world_events (
    id INTEGER PRIMARY KEY, world TEXT NOT NULL, campaign TEXT NOT NULL,
    due INTEGER NOT NULL, scope TEXT NOT NULL, event_key TEXT NOT NULL,
    cause_id INTEGER REFERENCES world_events(id), phase TEXT NOT NULL,
    ending TEXT NOT NULL, result TEXT, audience TEXT NOT NULL,
    UNIQUE(world,campaign,event_key)
);
CREATE INDEX IF NOT EXISTS world_due ON world_events(world,campaign,due,id) WHERE result IS NULL;
"""


class WorldClock:
    def __init__(self, transaction, memory):
        self.transaction = transaction
        self.memory = memory

    @staticmethod
    def _identity(scene):
        return scene.world_id, scene.campaign_id

    def minute(self, scene, database=None):
        with nullcontext(database) if database is not None else self.transaction() as db:
            row = db.execute(
                "SELECT minute FROM world_clock WHERE world=? AND campaign=?", self._identity(scene)
            ).fetchone()
            return row["minute"] if row else 0

    def advance(self, scene, key, increment, database=None):
        if not 1 <= increment <= 120:
            raise ValueError("Invalid world time increment")
        world = self._identity(scene)
        with nullcontext(database) if database is not None else self.transaction(write=True) as db:
            previous = db.execute(
                """
                SELECT increment,minute FROM world_advances WHERE world=? AND campaign=? AND request_key=?
            """,
                (*world, key),
            ).fetchone()
            if previous is not None:
                if previous["increment"] != increment:
                    raise ValueError("Time advance request differs")
                return previous["minute"]
            minute = self.minute(scene, db) + increment
            db.execute(
                """
                INSERT INTO world_clock VALUES (?,?,?)
                ON CONFLICT(world,campaign) DO UPDATE SET minute=excluded.minute
            """,
                (*world, minute),
            )
            db.execute("INSERT INTO world_advances VALUES (?,?,?,?,?)", (*world, key, increment, minute))
            while True:
                row = db.execute(
                    """
                    SELECT * FROM world_events WHERE world=? AND campaign=? AND result IS NULL AND due<=?
                    ORDER BY due,id LIMIT 1
                """,
                    (*world, minute),
                ).fetchone()
                if row is None:
                    break
                self._run_due(db, type(scene)(*json.loads(row["scope"])), row)
            return minute

    def _event(self, db, scene, key, phase, ending, due, audience, *, cause=None, result=None):
        cursor = db.execute(
            """
            INSERT INTO world_events(world,campaign,due,scope,event_key,cause_id,phase,ending,result,audience)
            VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(world,campaign,event_key) DO NOTHING
        """,
            (*self._identity(scene), due, json.dumps(scene), key, cause, phase, ending, result, audience),
        )
        return cursor.lastrowid if cursor.rowcount else None

    def closed_adventure(self, db, scene, ending, *, alerted=False):
        # This authored agenda is the first client of the clock, not a universal world simulation.
        source = json.dumps(scene)
        key = source + ":ending"
        minute = self.minute(scene, db)
        audience = db.execute("SELECT visible_to FROM scenes WHERE scope=?", (source,)).fetchone()["visible_to"]
        parent = self._event(db, scene, key, "closing", ending, minute, audience, result=ending)
        if parent:
            self._event(
                db,
                scene,
                key + ":dispatch",
                "dispatch",
                ending,
                minute + (10 if alerted else 20),
                audience,
                cause=parent,
            )

    def _alive(self, db, scene, npc):
        return (
            db.execute(
                """
            SELECT 1 FROM campaign_deaths WHERE world_id=? AND campaign_id=? AND target_id=?
        """,
                (*self._identity(scene), npc),
            ).fetchone()
            is None
        )

    def _run_due(self, db, scene, row):
        phase = row["phase"]
        next_phase = None
        if phase == "dispatch":
            if self._alive(db, scene, "worker_mill"):
                result = "worker_departed"
                next_phase = ("arrival", 15)
            else:
                result = "no_courier"
        elif phase == "arrival":
            if self._alive(db, scene, "worker_mill"):
                result = "news_delivered"
                self._deliver(db, scene, row)
                if row["ending"] != "rescued":
                    next_phase = ("search", 20)
            else:
                result = "courier_unavailable"
        else:
            result = "search_started"
            self._remember(
                db,
                scene,
                row,
                "search",
                "fact",
                "Karanlık Geçit için işçinin çağırdığı ekip, yolcuyu aramak üzere yüksek bakım yoluna ulaştı. Yolcunun çıkarıldığı henüz doğrulanmadı.",
                ("worker_mill",),
            )
        db.execute("UPDATE world_events SET result=? WHERE id=?", (result, row["id"]))
        if next_phase is not None:
            name, delay = next_phase
            self._event(
                db,
                scene,
                row["event_key"] + ":" + name,
                name,
                row["ending"],
                row["due"] + delay,
                row["audience"],
                cause=row["id"],
            )

    def _deliver(self, db, scene, row):
        if row["ending"] == "rescued":
            self._remember(
                db,
                scene,
                row,
                "report",
                "fact",
                "İşçi yüksek yola ulaşıp Karanlık Geçit'teki yolcunun sağ çıktığını haber verdi.",
                ("worker_mill", "companion_darius"),
            )
        else:
            self._remember(
                db,
                scene,
                row,
                "report",
                "fact",
                "İşçi yüksek yola ulaşıp Karanlık Geçit'te bir yolcunun içeride kaldığını haber verdi.",
                ("worker_mill", "companion_darius"),
            )
            self._remember(
                db,
                scene,
                row,
                "rumor",
                "rumor",
                "Karanlık Geçit hakkında yüksek yolda kapağın parçalandığı söylentisi dolaşıyor. Bunu gören bir tanık yok.",
                ("worker_mill", "companion_darius"),
            )

    def _remember(self, db, scene, row, suffix, kind, content, listeners):
        alive = tuple(npc for npc in listeners if self._alive(db, scene, npc))
        self.memory.remember(
            scene,
            f"internal-world:{row['id']}:{suffix}",
            level=3,
            kind=kind,
            content=content,
            subjects=(EntityRef("event", f"world:{row['id']}"), EntityRef("location", "karanlik_gecit")),
            audience=tuple(json.loads(row["audience"])),
            known_by=alive,
            database=db,
        )
