"""Kayıtlı dünyalar: bu tarayıcının koltuk tuttuğu masaların listesi.

Yetki koltuk kodudur (``LocalRooms.lookup``): kodu olmayan bir masa listeye giremez, kodlar da yanıtta geri
dönmez. Liste yalnız masadaki herkesin zaten gördüğünü taşır; hook, secret veya DM notu içermez.
"""

import json

from lobby import LOBBY
from openings import land, load_openings

from seats import SEAT_ORDER

#: Tarayıcının koltuk kodları. HttpOnly: sayfa betiği okuyamaz.
WORLDS_COOKIE = "vaelthar_worlds"
WORLDS_LIMIT = 20
STATUS = {"lobby": "Hazırlanıyor", "playing": "Sürüyor", "ended": "Tamamlandı"}


def split_codes(cookie: str | None) -> list[str]:
    return [code for code in (cookie or "").split(".") if code][:WORLDS_LIMIT]


def join_codes(codes) -> str:
    """Kodlar URL güvenli base64 ya da hex'tir; nokta içermezler."""
    return ".".join(list(dict.fromkeys(codes))[:WORLDS_LIMIT])


def party_label(players: int) -> str:
    return "Tek kişilik oyun" if players == 1 else f"{players} kişilik oyun"


def resolve_codes(rooms, codes) -> dict[str, tuple[str, str]]:
    """Geçerli kodlar: ``{masa: (kod, koltuk)}``, verilen sırayla; masa başına ilk kod kalır."""
    held = {}
    for code in dict.fromkeys(codes):
        access = rooms.lookup(code)
        if access and access[1] in access[2] and len(held) < WORLDS_LIMIT:
            held.setdefault(access[0], (code, access[1]))
    return held


def world_card(rooms, room_id: str, seat: str) -> dict:
    opening_key, expected = rooms.world(room_id)
    opening = load_openings()[opening_key]
    campaign = "masa-" + room_id
    members = rooms.members(room_id) | {seat}
    with rooms.transaction() as db:
        phase = db.execute("SELECT phase FROM table_lobby_phase WHERE room_key=?", (room_id,)).fetchone()
        story = db.execute(
            "SELECT state FROM adventure_runs WHERE scope=?",
            (json.dumps(["vaelthar", campaign, opening_key, "alley"]),),
        ).fetchone()
        sheets = {
            row["player"]: json.loads(row["data"]).get("build", {}).get("name")
            for row in db.execute(
                "SELECT player, data FROM rules_characters WHERE world='vaelthar' AND campaign=?", (campaign,)
            )
        }
    lobby = phase is None or phase["phase"] == LOBBY
    status = "lobby" if lobby else "ended" if story and json.loads(story["state"])["ending"] else "playing"
    # Masa kurulurken istenen sayı, oyun açılınca gerçekten oturanların sayısı.
    players = max(expected, len(members)) if lobby else len(members)
    return {
        "id": room_id,
        "seat": seat,
        "players": players,
        "party": party_label(players),
        "land": land(opening),
        "title": opening["title"],
        "place": opening["place"],
        "art": opening["art"],
        "characters": [sheets[member] for member in SEAT_ORDER if member in members and sheets.get(member)],
        "status": status,
        "status_label": STATUS[status],
    }


def saved_worlds(rooms, codes, current: str | None = None) -> tuple[list[dict], list[str]]:
    """``(liste, saklanacak kodlar)``. ``current``: tarayıcının şu an oturduğu masanın kodu."""
    held = resolve_codes(rooms, ([current] if current else []) + list(codes))
    cards = [{**world_card(rooms, room_id, seat), "current": code == current} for room_id, (code, seat) in held.items()]
    return cards, [code for code, _ in held.values()]
