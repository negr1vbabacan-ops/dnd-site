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


def opening_text(opening: dict) -> str:
    """Oyunun ilk DM mesajı: evrene giriş, sonra oyuncuların önündeki sahne."""
    return "\n\n".join((*opening["prologue"], opening["scene"]))


def person_name(opening: dict, npc: str) -> str:
    return next(item["name"] for item in opening["entities"] if item["id"] == npc)


def land(opening: dict) -> str:
    return f"{opening['region']} toprakları"


def public_opening(scene) -> dict:
    """Oyuncunun ekranına giden kısım."""
    opening = opening_for(scene)
    return {
        "id": opening_id(scene),
        **{key: opening[key] for key in ("title", "place", "region", "art", "teaser", "destination", "prologue")},
        "land": land(opening),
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
