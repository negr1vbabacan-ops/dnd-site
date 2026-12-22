""" "Geçen bölümde": kayıtlı masa uzun aradan sonra açılınca oyunun başında bir kez söylenen özet.

Ne olduğunu yalnız kesinleşmiş kayıtlar söyler (``facts``): macera, dövüş, esirler, bölüm ipuçları, alınan eşya. DM
modeli bu olguları kendi sesiyle anlatır; model susarsa aynı olgular düz cümleyle okunur. Özel sahnede geçen,
tek oyuncunun bildiği ya da açılmamış hiçbir şey özete girmez.
"""

import json
import time
from contextlib import closing

from goods import wares
from openings import opening_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS session_recaps (
    world TEXT NOT NULL, campaign TEXT NOT NULL,
    seen REAL NOT NULL, told INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(world, campaign)
);
"""

#: Bu kadar aradan sonra gelen masa yeni bir oturumdur.
AWAY_SECONDS = 2 * 60 * 60
#: Özetlenecek kadar oynanmış sayılması için gereken oyuncu sözü.
ENOUGH_LINES = 4
LEAD = "Geçen bölümde"
#: Uzun kaydı kısaltırken satırın ne olduğunu söyleyen başlangıçlar.
NEXT_PLACE, GOT = "Sonra", "Yeni bir eşya el değiştirdi"


def touch(store, scene, *, now=None):
    """Oyuncu konuştu: oturum sürüyor. Masanın hâli değişmez, bu yüzden ``state_version`` artmaz."""
    with closing(store._connect()) as db:
        db.execute(
            "INSERT INTO session_recaps(world,campaign,seen) VALUES (?,?,?) "
            "ON CONFLICT(world,campaign) DO UPDATE SET seen=excluded.seen",
            (scene.world_id, scene.campaign_id, time.time() if now is None else now),
        )


def claim(store, scene, *, now=None) -> int | None:
    """Özet zamanı geldiyse son satırın kimliğini döner ve hakkı bu çağrıya verir; ikinci çağrı None alır."""
    now = time.time() if now is None else now
    scope, key = json.dumps(scene), (scene.world_id, scene.campaign_id)
    with store._transaction() as db:
        due = _due(db, scope, key, now)
    if due is None:
        return None
    with store._transaction(write=True) as db:
        last = _due(db, scope, key, now)
        if last is not None:
            db.execute(
                "INSERT INTO session_recaps VALUES (?,?,?,?) ON CONFLICT(world,campaign) "
                "DO UPDATE SET seen=excluded.seen, told=excluded.told",
                (*key, now, last),
            )
        return last


def _due(db, scope, key, now):
    row = db.execute("SELECT seen, told FROM session_recaps WHERE world=? AND campaign=?", key).fetchone()
    if row and now - row["seen"] < AWAY_SECONDS:
        return None
    lines, last = db.execute(
        "SELECT COUNT(*), MAX(id) FROM table_messages WHERE scope=? AND author!='dm' AND channel='character'", (scope,)
    ).fetchone()
    if lines < ENOUGH_LINES or row and row["told"] == last:
        return None
    return last


def facts(store, scene) -> list[str]:
    """Masanın hep birlikte yaşadıkları, oluş sırasıyla; her biri kendi başına okunabilen bir cümle."""
    story, _ = store.adventure.snapshot(scene)
    if story is None:
        return []
    opening, audience = opening_for(scene), store.scene_seats(scene)
    told = [opening["summary"]]
    if story.ending:
        told.append(story.ending_text)
    else:
        told += [opening["results"][step] for step in ("signal", "open_route", "secure") if getattr(story, step)]
        told.append(story.public(opening)["message"])
    stage = store.chapters.stage(scene, audience)
    names = {entity.id: entity.name for entity in store.chapters.entities(scene, audience)}
    dead = store.known_deaths(scene, audience)
    told += [f"{names[npc]} dövüşte öldü." for npc in sorted(dead) if npc in names]
    for npc, held in sorted((stage.captives or {}).items()):
        if npc in names:
            told.append(
                f"{names[npc]} dövüşte yenildi, öldürülmedi; "
                + ("elleri bağlı, elinizde." if held["bound"] else "canı bağışlandı.")
            )
    if stage.chapter:
        chapter = stage.chapter
        told.append(f"{NEXT_PLACE} {chapter['place']} yolu tutuldu. {chapter['problem']}")
        told += chapter["found"]
        told += [part for part in (chapter["turn"], chapter["ending"]) if part]
    told += _bought(store, scene)
    return told


def _bought(store, scene) -> list[str]:
    from rules_room import character_name

    with store._transaction() as db:
        party = store.rules._party(db, scene)
        rows = db.execute(
            "SELECT ware, owner FROM goods_wares WHERE world=? AND campaign=? AND owner IS NOT NULL ORDER BY ware",
            (scene.world_id, scene.campaign_id),
        ).fetchall()
    return [
        f"{GOT}: {wares()[row['ware']]['plain']}. Taşıyan: {character_name(party, row['owner'])}."
        for row in rows
        if row["owner"] in party and row["ware"] in wares()
    ]


def plain(told: list[str]) -> str:
    """Model susarsa okunan özet: kısa kayıt aynen; uzunsa açılışın sonucu, yeni yer ve son varılan nokta."""
    kept = told
    if len(told) > 4:
        story = [line for line in told[1:] if not line.startswith(GOT)]
        road = [line for line in story[1:-1] if line.startswith(NEXT_PLACE)]
        kept = [story[0], *road, story[-1], *[line for line in told if line.startswith(GOT)][-1:]]
    return f"{LEAD}: " + " ".join(kept)
