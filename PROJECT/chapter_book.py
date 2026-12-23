"""Bölüm metinleri: açılıştan sonra gidilen yer ve oranın insanları (``WORLDS/vaelthar/CHAPTERS.json``).

Metinler herkese açıktır; DM sırrı yazılmaz. Oyunun hangi aşamada olduğunu ``chapters.py`` tutar."""

import json
from functools import cache, lru_cache
from pathlib import Path

from openings import opening_id


@lru_cache(maxsize=1)
def load_chapters() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "CHAPTERS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def book_for(scene) -> dict | None:
    """Açılıştan sonraki bölüm; henüz yazılmamışsa None."""
    return load_chapters().get(opening_id(scene))


@cache
def nook_for(opening: str) -> dict | None:
    """Bölümün küçük yeri: tek resim, kısa bilgi ve beş ayrıntı (``scene`` kaydı). Yazılmamışsa None.

    ``vision.Vision`` bunu tek odalı bir kitap gibi okur; oda dışını DM kurar. Kapı, hazır hamle ve hazır
    replik yoktur. Ortak cümleler kaleninkilerdir."""
    chapter = load_chapters().get(opening) or {}
    if "scene" not in chapter:
        return None
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "VISIONS.json"
    shared = json.loads(path.read_text(encoding="utf-8"))["varnesk"]
    place = {"name": chapter["place"], "ways": [], "sees": [], "things": [], "again_more": [], **chapter["scene"]}
    return {
        "small": True,
        "start": place["id"],
        "places": {place["id"]: place},
        "off": place["off"],
        **{key: shared[key] for key in ("missing", "nothing", "reunion")},
        **{key: {} for key in ("acts", "needs", "elsewhere", "deeds", "endings", "ripples")},
        "meet": [],
    }


def chapter_cards() -> dict[str, dict]:
    """Yöre insanlarının kişi kartları; ``name`` kişinin kaydından gelir."""
    return {
        person["id"]: {"name": person["name"], **person["card"]}
        for book in load_chapters().values()
        for person in book["people"]
    }


def with_hook(scene, ending: str, text: str) -> str:
    """Açılışın son cümlesinin ardına, sonraki yere götüren iz."""
    book = book_for(scene)
    return f"{text} {book['hook'][ending]}" if book else text
