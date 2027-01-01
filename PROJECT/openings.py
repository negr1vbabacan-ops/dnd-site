"""Kampanya açılışları: her yeni masa Vaelthar'ın başka bir köşesinde başlar.

Kurallar her açılışta aynıdır (``adventure.py``); değişen yer, kişiler ve metindir. Açılışın kimliği sahnenin
``session_id`` alanıdır, bu yüzden ayrıca taşınması gerekmez. Bilinmeyen ya da eski bir oturum kimliği
Karanlık Geçit sayılır: açılışlardan önce kurulan masalar olduğu gibi sürer.
Metinler ``WORLDS/vaelthar/OPENINGS.json`` içindedir ve oyuncuya açıktır; DM sırrı yazılmaz.
"""

import json
import os
import secrets
from functools import lru_cache
from pathlib import Path

DEFAULT_OPENING = "karanlik-gecit"
#: Belirli bir açılışı zorlar (test ve prova araçları için).
OPENING_ENV = "VAELTHAR_OPENING"
#: Her açılışta silahlı rakibin mekanik kimliği; görünen adı açılıştan gelir.
ENEMY_ID = "opponent_bandit"
#: Beğenilmeyi bekleyen açılışlar: sırayla gelmez, yalnız menüden adıyla açılır.
PREVIEW = ("varnesk",)


@lru_cache(maxsize=1)
def load_openings() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "OPENINGS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def opening_id(scene) -> str:
    """Açılış kimliği; ``scene`` bir ``Scene`` ya da yalnız sahne adı olabilir."""
    found = getattr(scene, "session_id", None)
    return found if found in load_openings() else DEFAULT_OPENING


def opening_for(scene) -> dict:
    return load_openings()[opening_id(scene)]


def recap(opening: dict, seeking: str = "", meeting: str = "") -> tuple[str, ...]:
    """Hikâyeden önceki özet: neredesiniz, burası nasıl bir yer, yanınızdakiler kim, neden buradasınız.

    ``seeking``: karakterlerin üstü kapalı amacı (``intro.seeking``); ``meeting``: yollarının nasıl kesiştiği
    (``meeting.py``). İkisi de masa açılınca belli olur."""
    start = opening["start"]
    return (
        f"{start['where']} {start['culture']}",
        *([meeting] if meeting else []),
        f"{start['companion']} {start['guard']}",
        " ".join(filter(None, (start["aim"], seeking))),
    )


def opening_text(opening: dict, seeking: str = "", meeting: str = "") -> str:
    """Oyunun ilk DM mesajı: özet, evrene giriş, sonra oyuncuların önündeki sahne."""
    return "\n\n".join((*recap(opening, seeking, meeting), *opening["prologue"], opening["scene"]))


def alone(opening: dict, text: str) -> str:
    """Metnin tek oyunculu hâli. Türkçe ek kodla çevrilmez: iki biçim de verinin ``solo`` alanında yazılıdır."""
    for many, one in opening["solo"].items():
        text = text.replace(many, one)
    return text


def person_name(opening: dict, npc: str) -> str:
    return next(item["name"] for item in opening["entities"] if item["id"] == npc)


def met(opening: dict, npc: str | None) -> str:
    """Bu kişinin oyuncularla nasıl tanıştığı; özette söylenen, kişinin de bildiği."""
    role = (npc or "").split("_")[0]
    return opening["start"][role] if any(person["id"] == npc for person in opening["bonds"]) else ""


def land(opening: dict) -> str:
    return f"{opening['region']} toprakları"


def public_opening(scene) -> dict:
    """Oyuncunun ekranına giden kısım."""
    opening = opening_for(scene)
    first = {key: opening["start"][key] for key in ("where", "culture", "aim")}
    return {
        "id": opening_id(scene),
        **{key: opening[key] for key in ("title", "place", "region", "art", "teaser", "destination")},
        "land": land(opening),
        **first,
        "solo": {key: alone(opening, text) for key, text in first.items()},
        "spot": opening["start"]["spot"],
        "people": [
            {"id": person["id"], **{key: person[key] for key in ("name", "role", "about")}}
            for person in opening["bonds"]
        ],
        "enemy": opening["enemy"]["name"],
    }


def pick_opening(played: list[str], choose=secrets.choice) -> str:
    """Yeni masanın köşesi. ``played``: bu bilgisayardaki masaların açılışları, eskiden yeniye.

    En az oynanmış köşelerden biri seçilir; son oynanan köşe hemen tekrar gelmez."""
    forced = os.environ.get(OPENING_ENV)
    if forced in load_openings():
        return forced
    rotation = [key for key in load_openings() if key not in PREVIEW]
    fresh = [key for key in rotation if not played or key != played[-1]]
    fewest = min(played.count(key) for key in fresh)
    return choose([key for key in fresh if played.count(key) == fewest])
