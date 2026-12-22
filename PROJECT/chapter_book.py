"""Bölüm metinleri: açılıştan sonra gidilen yer ve oranın insanları (``WORLDS/vaelthar/CHAPTERS.json``).

Metinler herkese açıktır; DM sırrı yazılmaz. Oyunun hangi aşamada olduğunu ``chapters.py`` tutar."""

import json
from functools import lru_cache
from pathlib import Path

from openings import opening_id


@lru_cache(maxsize=1)
def load_chapters() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "CHAPTERS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def book_for(scene) -> dict:
    return load_chapters()[opening_id(scene)]


def chapter_cards() -> dict[str, dict]:
    """Yöre insanlarının kişi kartları; ``name`` kişinin kaydından gelir."""
    return {
        person["id"]: {"name": person["name"], **person["card"]}
        for book in load_chapters().values()
        for person in book["people"]
    }


def with_hook(scene, ending: str, text: str) -> str:
    """Açılışın son cümlesinin ardına, sonraki yere götüren iz."""
    return f"{text} {book_for(scene)['hook'][ending]}"
