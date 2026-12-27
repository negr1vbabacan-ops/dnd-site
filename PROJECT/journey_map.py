"""Masanın haritası: gidilen yerin çevresi açılır, yalnız adı duyulan yer sisin üstünde ad olarak durur.

Ayrı bir kayıt tutulmaz: gidilen yerler bölüm kaydından, duyulan adlar oyuncunun gördüğü mesajlardan okunur.
Arkadaşının fısıldadığı ya da uzakta duyduğu ad bu yüzden senin haritanda çıkmaz.

Bir yere tıklayınca açıklaması haritanın altında açılır. Açıklama yalnız gidilen yer için gönderilir; adı duyulan yer
için tarayıcıya giden tek şey, DM'in o adı andığı cümledir (DX68).

Haritanın kendisi bir eşyadır (``WARES.json`` ``road_map``): kurtarılan kişi verir, rakibin üstünden çıkar, satıcıdan
alınır ya da yol bilen karakter onunla başlar. Grupta biri taşıyorsa masa birlikte bakar (DX52).
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from chapter_book import book_keys
from openings import opening_id
from reflex import words
from v4_world_lore import PUBLIC_LOCATIONS

#: Açılışın ve bölümlerin haritadaki yeri (``harita/veri/yerler.json`` kimliği). Listede olmayanın haritası açılmaz.
OPENING_SPOTS = {
    "karanlik-gecit": "karanlik-gecit",
    "buz-iskelesi": "hrafnvik",
    "kok-kapisi": "lethariel",
    "kirik-mercek": "astravel",
    "yanan-rihtim": "marhaal",
    "kul-firtinasi": "hollowspire",
}
BOOK_SPOTS = {
    **OPENING_SPOTS,
    "karanlik-gecit": "korvath",
    "saltholm": "saltholm",
    "hallwyn": "hallwyn-manastiri",
    "aurelion": "aurelion",
    "kalloros": "kalloros",
    "ilaurea": "ilaurea",
}


#: Masayı açanın seçimi. Bu seçimden önce açılmış masada kayıt yoktur; onların haritası baştan açıktır.
FOUND, OPEN, OFF = "found", "open", "off"
#: Haritanın eşya kimliği ve karakteri onunla başlatan background aletleri.
MAP = "road_map"
MAP_TOOLS = {"Cartographer's Tools", "Navigator's Tools"}
#: Adı duyulan yerin altında okunan cümlenin en uzun hâli.
SAID_MOST = 220


@lru_cache(maxsize=1)
def places() -> dict[str, dict]:
    path = Path(__file__).parent / "harita" / "veri" / "yerler.json"
    return {place["id"]: place for place in json.loads(path.read_text(encoding="utf-8"))["yerler"]}


@lru_cache(maxsize=1)
def _names() -> dict[str, re.Pattern]:
    """Yerin adı, ekleriyle: "Korvath'a", "Hallwyn'de". Çok sözcüklü adın ilk sözcüğü ortaksa adın tamamı aranır."""
    names = {key: words(place["ad"]) for key, place in places().items()}
    firsts = [name.split()[0] for name in names.values()]
    patterns = {}
    for key, name in names.items():
        first = name.split()[0]
        # "Karanlık Geçit", "Dev Kaburgaları": gündelik sözcükle başlayan ad tek sözcükten tanınmaz.
        lone = firsts.count(first) == 1 and first not in {"karanlik", "dev"}
        patterns[key] = re.compile(rf"\b{re.escape(first if lone else name)}(?!hane)")  # "rasathane" bir yer adı değil
    return patterns


@lru_cache(maxsize=4096)
def _heard(text: str) -> frozenset:
    spoken = words(text)
    return frozenset(key for key, pattern in _names().items() if pattern.search(spoken))


@lru_cache(maxsize=1)
def _guide() -> dict[str, str]:
    return {item["name"].split(" · ")[0]: item["summary"] for item in PUBLIC_LOCATIONS}


@lru_cache(maxsize=1024)
def _sentence(text: str, spot: str) -> str:
    """Metnin bu yeri anan ilk cümlesi; çok uzunsa sözcük sınırında kesilir."""
    said = next((part for part in re.split(r"(?<=[.!?…])\s+|\n+", text) if spot in _heard(part)), "").strip()
    return said if len(said) <= SAID_MOST else said[:SAID_MOST].rsplit(" ", 1)[0] + "…"


def _about(spot: str, seen: bool, told) -> dict:
    """Tıklanınca okunan: gidilen yerin açıklaması ya da adı duyulan yer için DM'in söylediği söz."""
    if not seen:
        return {"heard": next((_sentence(text, spot) for text in told if spot in _heard(text)), "")}
    place = places()[spot]
    picture = f"scene-{place.get('resim', spot)}.jpg"
    return {
        "land": place["toprak"],
        "about": _guide().get(place["ad"], place["metin"]),
        "art": picture if (Path(__file__).parent / "art" / picture).is_file() else None,
    }


def visited(scene, state) -> list[str]:
    """Masanın bastığı yerler, sırasıyla; sonuncusu şimdi bulunduğu yerdir."""
    opening = opening_id(scene)
    if opening not in OPENING_SPOTS:
        return []
    spots = [OPENING_SPOTS[opening]]
    if state.get("there"):
        keys = book_keys(opening)
        spots += [BOOK_SPOTS[key] for key in keys[: keys.index(state.get("book") or opening) + 1]]
    return list(dict.fromkeys(spots))


def mode(state) -> str:
    return state.get("map") or (OFF if state.get("nomap") else OPEN)


def findable(scene, state) -> bool:
    """Harita bu masada bulunacak bir eşya mı?"""
    return mode(state) == FOUND and opening_id(scene) in OPENING_SPOTS


def choose(store, scene, wanted: str):
    """Masayı açanın harita seçimi; bölüm kaydında durur."""
    with store._transaction(write=True) as db:
        store.chapters._save(db, scene, {**store.chapters._load(db, scene), "map": wanted})
        for seat, pc in store.rules._party(db, scene).items():
            start_with(store, db, scene, seat, pc.get("build"))


def start_with(store, db, scene, seat, build):
    """Yol bilen karakter haritasıyla gelir; masada zaten harita varsa ikincisi çıkmaz."""
    if (build or {}).get("tool") in MAP_TOOLS:
        store.goods.find_map(db, scene, seat)


def projection(scene, state, texts, carried=False, told=()) -> dict | None:
    """Ekrana giden harita: bulunulan yer ve bilinen yerler. ``seen``: çevresi açık; değilse yalnız adı biliniyor.

    ``carried``: gruptan biri haritayı taşıyor. ``told``: DM'in bu oyuncuya söyledikleri."""
    spots = visited(scene, state)
    if not spots or mode(state) == OFF or (mode(state) == FOUND and not carried):
        return None
    heard = frozenset().union(*map(_heard, texts)) - set(spots)
    known = [(key, True) for key in spots] + [(key, False) for key in sorted(heard)]
    return {
        "here": spots[-1],
        "places": [
            {**{key: places()[spot][key] for key in ("id", "ad", "x", "y")}, "seen": seen, **_about(spot, seen, told)}
            for spot, seen in known
        ],
    }
