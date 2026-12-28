"""Bölüm metinleri: açılıştan sonra gidilen yer ve oranın insanları (``WORLDS/vaelthar/CHAPTERS.json``,
sonrası ``JOURNEY.json``).

Metinler herkese açıktır; DM sırrı yazılmaz. Oyunun hangi aşamada olduğunu ``chapters.py`` tutar."""

import json
from functools import cache, lru_cache
from pathlib import Path

from openings import opening_id


@lru_cache(maxsize=1)
def load_chapters() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "CHAPTERS.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_journey() -> dict[str, dict]:
    """Altı açılışın yollarının birleştiği yerler. ``from``: oraya hangi izle gelindiği (açılış ve karar başına)."""
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "JOURNEY.json"
    return json.loads(path.read_text(encoding="utf-8"))


def all_books() -> dict[str, dict]:
    return load_chapters() | load_journey()


def book_for(scene) -> dict | None:
    """Açılıştan sonraki bölüm; henüz yazılmamışsa None."""
    return load_chapters().get(opening_id(scene))


def next_book(opening: str, current: str | None) -> str | None:
    """``current`` (None: açılışın kendi bölümü) kapanınca gidilen yerin anahtarı; yol orada bitiyorsa None."""
    roads = [key for key, book in load_journey().items() if opening in book["from"]]
    left = roads if current is None else roads[roads.index(current) + 1 :]
    return left[0] if left else None


def road_ahead(opening: str, current: str | None = None) -> str | None:
    """Sonraki yerin adı. ``current``: şu an bulunulan bölüm; None ise masa daha açılıştadır."""
    if current is None:
        return (load_chapters().get(opening) or {}).get("place")
    key = next_book(opening, None if current == opening else current)
    return all_books()[key]["place"] if key else None


def trace(key: str, opening: str) -> dict:
    """``key`` yerine getiren izler: her masaya aynı olanlar (``*``) ve bu açılışa özel olanlar."""
    ways = load_journey()[key]["from"]
    return ways.get("*", {}) | ways[opening]


def guest_back(key: str, opening: str, grudge: bool = False) -> dict | None:
    """``key`` yerinde yeniden karşılaşılabilecek eski rakip (``returns``): canı bağışlandıysa gelir.

    ``lean``: geçmişinin zara kattığı (artı iyiye, eksi kötüye). ``grudge``: zar kötü geldiyse ``bad`` kaydı geçer."""
    ways = load_journey().get(key, {}).get("returns", {})
    guest = ways.get("*") or ways.get(opening)
    if not guest or not grudge:
        return guest
    return guest | guest["bad"] | {"after": dict.fromkeys(guest["after"], guest["bad"]["after"])}


def book_keys(opening: str) -> tuple[str, ...]:
    """Bu masanın gidebileceği bütün yerler, sırasıyla."""
    return (opening, *(key for key, book in load_journey().items() if opening in book["from"]))


@lru_cache(maxsize=1)
def rivals() -> dict[str, dict]:
    """Sonraki bölümlerin silahlı rakipleri (``foe`` kaydı), kişi kimliğiyle. Açılışınki ``openings.py``'dedir.

    Düğüm çözülünce gelir. ``against``: karşı çıktığı kararlar. Karar önce yolunu keser (``bars``), yinelenirse
    dövüş açar; inandırılırsa çekilir (``yields``)."""
    return {book["foe"]["id"]: book["foe"] for book in all_books().values() if "foe" in book}


@cache
def nook_for(key: str) -> dict | None:
    """Bölümün küçük yeri: tek resim, kısa bilgi ve beş ayrıntı (``scene`` kaydı). Yazılmamışsa None.

    ``vision.Vision`` bunu tek odalı bir kitap gibi okur; oda dışını DM kurar. Kapı, hazır hamle ve hazır
    replik yoktur. Ortak cümleler kaleninkilerdir."""
    chapter = all_books().get(key) or {}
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
        for book in all_books().values()
        for person in book["people"]
    }


def with_hook(scene, ending: str, text: str) -> str:
    """Açılışın son cümlesinin ardına, sonraki yere götüren iz."""
    book = book_for(scene)
    return f"{text} {book['hook'][ending]}" if book else text
