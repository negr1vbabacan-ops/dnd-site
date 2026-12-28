"""Oyuncu verisini dışa aktarma ve silme (yol haritası: oyuncunun verisi oyuncuya aittir).

İki kapsam vardır:

* **Koltuk (oyuncu)**: kendi karakteri, hook/secret/bond'ları, kendi mesajları, kendi
  anketi. ``export_seat`` / ``delete_seat``.
* **Kampanya (masa sahibi)**: masanın ortak hikâyesi, *sahibin görebildiği kadarıyla*.
  ``export_campaign`` / ``delete_campaign``. Silme odanın kendisini de kapatır.

Gizlilik kuralı: dışa aktarım yalnız o oyuncunun zaten ekranda görebildiği veriyi içerir.
DM'e özel kararlar, DM'in kişisel saat ayrıntısı, başka koltuğun hook/secret/lines/veils
alanları ve yalnız başka koltuğa görünür hafıza kayıtları **hiçbir** dışa aktarıma girmez
(``test_player_data.py`` bunu tohumlanmış sırlarla sınar).

Silme geri alınamaz. Bu yüzden:

1. dosya tabanlı veritabanında önce ``db_backup.yedek_al`` ile doğrulanmış yedek alınır;
   yedek alınamazsa **hiçbir şey silinmez**;
2. silme tek işlemde yapılır, yarım kalırsa geri sarılır;
3. kampanya silmede işlem sonunda kampanyaya ait satır kalmadığı doğrulanır.

Kapsam dışı (``kapsam_disi`` alanında ve ``PROJECT/PLAYER_DATA.md``'de belgeli):
``PLAYTEST_LOGS/dm_turns.jsonl`` oyuncu metni, koltuk kimliği ya da ad taşımaz (yalnız model,
süre, token); bu yüzden oyuncuya bağlanamaz ve dışa aktarıma/silmeye girmez.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import db_backup
import gathering
from bargain import TABLES as BARGAIN_TABLES
from captives import TABLES as CAPTIVE_TABLES
from goods import TABLES as GOODS_TABLES
from intro import KEY as INTRO_KEY
from npc_profiles import SAID
from openings import opening_for, opening_text

FORMAT = 1
SEAT_PHRASE = "SİL"
CAMPAIGN_PHRASE = "KAMPANYAYI SİL"
REMOVED_TEXT = "[Oyuncu bu mesajı sildi]"

OUT_OF_SCOPE = [
    "DM'e özel kararlar, DM'in kişisel saat ayrıntısı ve DM notları (oyuncuya hiç açılmaz).",
    "Başka koltukların hook, secret, lines/veils ve kişisel hafıza kayıtları.",
    "PLAYTEST_LOGS/dm_turns.jsonl: oyuncu metni ya da koltuk kimliği içermez (yalnız model/süre/token).",
    "Ham ses kayıtları: sunucu mikrofon kaydı saklamaz.",
]


class DeleteRefused(Exception):
    """Silme şu an yapılamaz (savaş sürüyor, yedek alınamadı, yetki yok...)."""

    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def normalize_phrase(value) -> str:
    """ "sil", "SIL" ve "SİL" aynı onay sayılır (Türkçe İ/ı tuzağı)."""
    text = str(value or "").strip().replace("İ", "I").replace("ı", "I").replace("i", "I")
    return " ".join(text.upper().split())


def phrase_ok(value, phrase) -> bool:
    return normalize_phrase(value) == normalize_phrase(phrase)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _campaign_scopes(db, scene):
    rows = db.execute(
        "SELECT scope, visible_to FROM scenes WHERE json_extract(scope,'$[0]')=? "
        "AND json_extract(scope,'$[1]')=? ORDER BY scope",
        (scene.world_id, scene.campaign_id),
    )
    return [(row["scope"], json.loads(row["visible_to"])) for row in rows]


# --------------------------------------------------------------------------- koltuk dışa aktarımı
def export_seat(store, scene, seat, *, surveys=None, transcript=None, room=None, names=None, campaign=None) -> dict:
    """Bir oyuncunun kendi verisi. ``seat`` gerçek bir oyuncu koltuğu olmalı ("dm" değil)."""
    if seat == "dm":
        raise PermissionError("DM oyuncu verisi dışa aktaramaz.")
    names = names or {}
    own = store.characters.projection(scene, seat)
    ledger = [entry for entry in store.characters.ledger(scene, seat) if seat in entry.get("actors", ())]
    with store._transaction() as db:
        sheet = db.execute(
            "SELECT data FROM rules_characters WHERE world=? AND campaign=? AND player=?",
            (scene.world_id, scene.campaign_id, seat),
        ).fetchone()
        rolled = db.execute(
            "SELECT data FROM rules_score_rolls WHERE world=? AND campaign=? AND player=?",
            (scene.world_id, scene.campaign_id, seat),
        ).fetchone()
        downtime = [
            dict(row)
            for row in db.execute(
                "SELECT session_id, activity, roll, success, filled, detail FROM downtime_choices "
                "WHERE world_id=? AND campaign_id=? AND seat=? ORDER BY created_ns",
                (scene.world_id, scene.campaign_id, seat),
            )
        ]
        messages = []
        for scope, audience in _campaign_scopes(db, scene):
            if seat not in audience:
                continue
            scene_id = json.loads(scope)[3]
            messages += [
                {"scene": scene_id, "channel": row["channel"], "text": row["text"]}
                for row in db.execute(
                    "SELECT channel, text FROM table_messages WHERE scope=? AND author=? ORDER BY id", (scope, seat)
                )
            ]
        lobby_row = (
            db.execute(
                "SELECT lines, veils FROM table_lobby WHERE seat=? AND room_key=?", (seat, room or "")
            ).fetchone()
            if room
            else None
        )
        private_memory = [
            dict(row)
            for row in db.execute(
                "SELECT kind, level, content FROM memory_records WHERE world_id=? AND campaign_id=? "
                "AND audience=? ORDER BY id",
                (scene.world_id, scene.campaign_id, json.dumps([seat])),
            )
        ]
    card = None
    economy = []
    if campaign is not None:
        try:
            profile = campaign.projection(seat)
            card = profile.get("card")
            economy = profile.get("recent_economy", [])
        except (PermissionError, KeyError):
            card = None
    survey = (
        []
        if surveys is None or room is None
        else [
            {key: value for key, value in row.items() if key not in ("seat", "room", "run")}
            for row in surveys.rows()
            if row.get("room") == room and row.get("seat") == seat
        ]
    )
    return {
        "format": FORMAT,
        "tur": "vaelthar-oyuncu-verisi",
        "olusturuldu": _now(),
        "koltuk": seat,
        "ad": names.get(seat),
        "karakter_kagidi": json.loads(sheet["data"]) if sheet else None,
        "atilan_ability_zarlari": json.loads(rolled["data"]) if rolled else None,
        "karakter_karti": card,
        "ekonomi_gunlugu": economy,
        "esyalar": store.goods.projection(scene, seat),
        "background": {
            "hook": (own["own"] or {}).get("hook") if own["own"] else None,
            "secret": (own["own"] or {}).get("secret") if own["own"] else None,
            "npc_bond": (own["own"] or {}).get("npc_bond") if own["own"] else None,
            "story": (own["own"] or {}).get("story") if own["own"] else None,
            "traits": (own["own"] or {}).get("traits") if own["own"] else None,
            "kisisel_saat": (own["own"] or {}).get("clock") if own["own"] else None,
        },
        "bondlar": [bond for bond in own["bonds"] if seat in bond["between"]],
        "kararlar": ledger,
        "sozler_ve_izler": store.deeds.own(scene, seat),
        "araya_giren_zarlar": store.interludes.own(scene, seat),
        "oturum_arasi": downtime,
        "mesajlarim": messages,
        "kisisel_hafiza": private_memory,
        "session_0_notlari": dict(lobby_row) if lobby_row else None,
        "anket_yanitlari": survey,
        "oturum_kaydi": transcript.own(room=room, seat=seat) if transcript is not None and room is not None else [],
        "kapsam_disi": OUT_OF_SCOPE,
    }


# --------------------------------------------------------------------------- kampanya dışa aktarımı
def export_campaign(
    store, scene, owner, *, room=None, names=None, campaign=None, surveys=None, transcript=None
) -> dict:
    """Masa sahibinin *görebildiği* kampanya: ortak hikâye + sahibin kendi verisi."""
    names = names or {}
    with store._transaction() as db:
        scopes = _campaign_scopes(db, scene)
    story = []
    for scope, audience in scopes:
        if owner not in audience:
            continue
        scene_id = json.loads(scope)[3]
        view = scene._replace(session_id=json.loads(scope)[2], scene_id=scene_id)
        for message in store.table_messages(view, owner):
            story.append(
                {
                    "scene": scene_id,
                    "yazar": names.get(message["author"], message["author"]),
                    "kanal": message["channel"],
                    "metin": message["text"],
                }
            )
    party = store.rules.projection(scene, owner)["party"]
    bonds = store.characters.projection(scene, owner)["bonds"]
    return {
        "format": FORMAT,
        "tur": "vaelthar-kampanya",
        "olusturuldu": _now(),
        "kampanya": scene.campaign_id,
        "sahip": owner,
        "parti": [{"koltuk": member["id"], "ad": member["name"]} for member in party],
        "bondlar": bonds,
        "karar_defteri": [
            {k: v for k, v in entry.items() if k != "known_as"} for entry in store.characters.ledger(scene, owner)
        ],
        "hikaye": story,
        "benim_verim": export_seat(
            store, scene, owner, surveys=surveys, transcript=transcript, room=room, names=names, campaign=campaign
        ),
        "kapsam_disi": OUT_OF_SCOPE + ["Diğer oyuncuların kişisel verisi (her oyuncu kendi verisini kendi indirir)."],
    }


# --------------------------------------------------------------------------- okunabilir özet
def _bullets(rows):
    return "\n".join(f"- {row}" for row in rows) if rows else "_Kayıt yok._"


def render_markdown(data: dict) -> str:
    """JSON'daki aynı veriden okunabilir Markdown özet (yeni bilgi eklemez)."""
    if data["tur"] == "vaelthar-kampanya":
        lines = [
            f"# Kampanya dışa aktarımı · {data['kampanya']}",
            f"_Oluşturuldu: {data['olusturuldu']}_",
            "",
            "## Parti",
            _bullets([f"{m['ad']} ({m['koltuk']})" for m in data["parti"]]),
            "",
            "## Bond'lar",
            _bullets([f"{' ↔ '.join(b['between'])}: {b['question']} — {b['answer']}" for b in data["bondlar"]]),
            "",
            "## Karar defteri",
            _bullets([f"[S{d['session']}] {d['summary']}" for d in data["karar_defteri"]]),
            "",
            "## Hikâye",
            _bullets([f"**{m['yazar']}**: {m['metin']}" for m in data["hikaye"]]),
            "",
            "---",
            "",
            render_markdown(data["benim_verim"]).replace("# ", "## ", 1),
        ]
        return "\n".join(lines) + "\n"
    bg = data["background"]
    card = data.get("karakter_karti") or {}
    sheet = data.get("karakter_kagidi") or {}
    build = sheet.get("build") or {}
    name = build.get("name") or card.get("name") or data.get("ad") or data["koltuk"]
    npc = bg.get("npc_bond")
    lines = [
        f"# Oyuncu verisi · {name}",
        f"_Koltuk: {data['koltuk']} · Oluşturuldu: {data['olusturuldu']}_",
        "",
        "## Karakter",
        f"- Ad: {name}",
    ]
    if build:
        lines += [
            f"- Sınıf / background: {build.get('archetype', '?')} / {build.get('background', '?')}",
            f"- HP: {sheet.get('hp')}/{sheet.get('max_hp')}",
        ]
    lines += [
        "",
        "## Background (Session 0)",
        f"- Hook: {bg.get('hook') or '—'}",
        f"- Secret: {bg.get('secret') or '—'}",
        f"- Hikâye: {bg.get('story') or '—'}",
        f"- NPC bond: {npc['text'] + ' (' + npc['kind'] + ')' if npc else '—'}",
        "",
        "## Bond'lar",
        _bullets([f"{' ↔ '.join(b['between'])}: {b['question']} — {b['answer']}" for b in data["bondlar"]]),
        "",
        "## Verdiğin kararlar",
        _bullets([f"[S{d['session']}] {d['summary']}" for d in data["kararlar"]]),
        "",
        "## Oturum arası seçimler",
        _bullets(
            [
                f"{d['activity']} (zar {d['roll']}, {'başarı' if d['success'] else 'başarısız'})"
                for d in data["oturum_arasi"]
            ]
        ),
        "",
        "## Mesajların",
        _bullets([f"({m['scene']}/{m['channel']}) {m['text']}" for m in data["mesajlarim"]]),
        "",
        "## Anket yanıtların",
        _bullets(
            [
                json.dumps({k: v for k, v in row.items() if k != "name"}, ensure_ascii=False)
                for row in data["anket_yanitlari"]
            ]
        ),
        "",
        "## Bu dosyada olmayanlar",
        _bullets(data["kapsam_disi"]),
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- yedek
def make_backup(store, backup_dir=None):
    """Silmeden önce doğrulanmış yedek. Bellek-içi veritabanında yedek yoktur (None)."""
    if not store._file_backed:
        return None
    try:
        return db_backup.yedek_al(store._path, backup_dir)
    except db_backup.BackupError as error:
        raise DeleteRefused(
            "Silmeden önce yedek alınamadı; hiçbir şey silinmedi. Birazdan yeniden dene.", 503
        ) from error


# --------------------------------------------------------------------------- koltuk silme
def delete_seat(
    store, scene, seat, *, lobby, surveys=None, transcript=None, room=None, campaign=None, backup_dir=None
) -> dict:
    """Oyuncunun kendi verisini siler. Karar defteri ortak hikâyedir: kimlik emekli takma
    ada çevrilir (bkz. ``CharacterMemory.retire_seat``), kayıt silinmez."""
    if seat == "dm":
        raise DeleteRefused("DM oyuncu verisi silemez.", 403)
    if store.rules.fight_running(scene, seat):
        raise DeleteRefused("Savaş sürerken verin silinemez. Savaş bitince yeniden dene.")
    backup = make_backup(store, backup_dir)
    # Yalnız bu koltuğa görünen hafıza, takma ada taşınmadan önce silinir.
    with store._transaction(write=True) as db:
        db.execute(
            "DELETE FROM memory_records WHERE world_id=? AND campaign_id=? AND audience=?",
            (scene.world_id, scene.campaign_id, json.dumps([seat])),
        )
        # Buluşmanın yazılı satırlarında karakterin adı geçer.
        store.adventure.unname(db, scene, seat)
        # NPC'nin ortak anısı kalır, oyuncunun içindeki kendi sözü silinir (mesaj metinleri gibi).
        db.execute(
            "UPDATE memory_records SET content=substr(content, 1, instr(content, ?) - 1), terms=NULL, excerpt=NULL "
            "WHERE world_id=? AND campaign_id=? AND instr(content, ?) > 1 "
            "AND request_key LIKE 'internal-relation:turn:%' AND instr(subjects, ?)",
            (SAID, scene.world_id, scene.campaign_id, SAID, f":{seat}:"),
        )
        key = (scene.world_id, scene.campaign_id, seat)
        for table in ("downtime_choices", "clock_session_ticks"):
            db.execute(f"DELETE FROM {table} WHERE world_id=? AND campaign_id=? AND seat=?", key)
        for scope, _ in _campaign_scopes(db, scene):
            db.execute("DELETE FROM attack_permissions WHERE scope=? AND player=?", (scope, seat))
            db.execute("DELETE FROM adventure_rolls WHERE scope=? AND player=?", (scope, seat))
            db.execute("UPDATE table_messages SET text=? WHERE scope=? AND author=?", (REMOVED_TEXT, scope, seat))
            # DM'in açılış konuşması oyuncunun hikâyesinden yazıldı.
            db.execute("DELETE FROM table_messages WHERE scope=? AND request_key=?", (scope, INTRO_KEY))
        # İlk sahnenin özeti de karakterlerin amacını anıyordu; düz hâline döner.
        story, opening = store.adventure._row(db, scene), opening_for(scene)
        story = story and store.adventure.read(story)
        met = story is not None and (story.waiting or story.gathered)
        first = gathering.first_text(opening) if met else opening_text(opening)
        db.execute(
            "UPDATE table_messages SET text=? WHERE scope=? AND author='dm' AND request_key='internal-adventure:opening'",
            (first, json.dumps(scene)),
        )
    store.rules.forget_character(scene, seat)
    alias = lobby.forget(seat)  # hook/secret/bond/lines/veils silinir; kararlar ve hafıza takma ada taşınır
    if alias is not None:
        store.vision.retire(scene, seat, alias, erase=True)
    if campaign is not None:
        campaign.forget_player(seat)
    removed_surveys = surveys.forget(room=room, seat=seat) if surveys is not None and room is not None else 0
    if transcript is not None and room is not None:
        transcript.forget(room=room, seat=seat)
    return {"deleted": True, "backup": backup is not None, "alias": alias, "surveys_removed": removed_surveys}


# --------------------------------------------------------------------------- kampanya silme
_SCOPE_TABLES = (
    "adventure_rolls",
    "adventure_runs",
    "attack_permissions",
    "chapter_runs",
    "combat_targets",
    "mutations",
    "rules_auto_checks",
    "rules_checks",
    "rules_commands",
    "rules_encounters",
    "table_messages",
    "campaign_deaths",
    "scenes",
)
_WORLD_CAMPAIGN = (
    "campaign_sessions",
    "character_backstories",
    "character_retirements",
    "clock_session_ticks",
    "decision_callbacks",
    "downtime_choices",
    "memory_records",
    "player_bonds",
    "decisions",
    "campaign_version_stamps",
)
_WORLD_CAMPAIGN_SHORT = (
    "rules_characters",
    "rules_score_rolls",
    "world_advances",
    "world_clock",
    "world_events",
    *GOODS_TABLES,
    *BARGAIN_TABLES,
    *CAPTIVE_TABLES,
    "session_recaps",
)


def delete_campaign(store, scene, *, room_key, rooms, room_id, surveys=None, transcript=None, backup_dir=None) -> dict:
    """Kampanyayı ve odayı kapatır: kampanya satırları, oda kimlikleri, lobi, anketler."""
    if store.rules.fight_running(scene):
        raise DeleteRefused("Savaş sürerken kampanya silinemez.")
    backup = make_backup(store, backup_dir)
    key = (scene.world_id, scene.campaign_id)
    with store._transaction(write=True) as db:
        db.execute("PRAGMA defer_foreign_keys = ON")
        scopes = [scope for scope, _ in _campaign_scopes(db, scene)]
        db.execute(
            "DELETE FROM decision_hearsay WHERE decision_id IN "
            "(SELECT id FROM decisions WHERE world_id=? AND campaign_id=?)",
            key,
        )
        for table in _WORLD_CAMPAIGN:
            if table != "decisions":
                db.execute(f"DELETE FROM {table} WHERE world_id=? AND campaign_id=?", key)
        db.execute("DELETE FROM decisions WHERE world_id=? AND campaign_id=?", key)
        for table in _WORLD_CAMPAIGN_SHORT:
            db.execute(f"DELETE FROM {table} WHERE world=? AND campaign=?", key)
        for table in _SCOPE_TABLES:
            for scope in scopes:
                db.execute(f"DELETE FROM {table} WHERE scope=?", (scope,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='v4_campaign'").fetchone():
            db.execute("DELETE FROM v4_campaign WHERE scope=?", (json.dumps([scene.world_id, scene.campaign_id]),))
        db.execute("DELETE FROM table_lobby WHERE room_key=?", (room_key,))
        db.execute("DELETE FROM table_lobby_phase WHERE room_key=?", (room_key,))
        if room_id:
            for table in ("local_room_members", "local_room_seats", "local_room_lobby", "local_room_worlds"):
                db.execute(f"DELETE FROM {table} WHERE room_id=?", (room_id,))
            db.execute("DELETE FROM local_rooms WHERE id=?", (room_id,))
        left = leftovers(db, scene, room_id)
        if left:
            raise DeleteRefused("Silme tamamlanamadı, geri alındı: " + ", ".join(left), 500)
    removed_surveys = surveys.forget(room=room_key) if surveys is not None else 0
    if transcript is not None:
        transcript.forget(room=room_key)
    return {"deleted": True, "backup": backup is not None, "surveys_removed": removed_surveys}


def leftovers(db, scene, room_id=None) -> list[str]:
    """Kampanya kimliğini hâlâ taşıyan tablolar (silme doğrulaması ve test için)."""
    found = []
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        columns = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
        if "campaign_id" in columns:
            where, args = "campaign_id=?", (scene.campaign_id,)
        elif "campaign" in columns:
            where, args = "campaign=?", (scene.campaign_id,)
        elif "scope" in columns:
            where, args = "instr(scope, ?)", (scene.campaign_id,)
        else:
            continue
        if db.execute(f"SELECT 1 FROM {table} WHERE {where} LIMIT 1", args).fetchone():
            found.append(table)
    if room_id and db.execute("SELECT 1 FROM local_rooms WHERE id=?", (room_id,)).fetchone():
        found.append("local_rooms")
    return found
