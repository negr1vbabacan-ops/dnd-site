"""Masanın haritası: gidilen yerin çevresi açılır, yalnız adı duyulan yer sisin üstünde ad olarak durur.

Ayrı bir kayıt tutulmaz: gidilen yerler bölüm kaydından, duyulan adlar oyuncunun gördüğü mesajlardan okunur.
Arkadaşının fısıldadığı ya da uzakta duyduğu ad bu yüzden senin haritanda çıkmaz.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from chapter_book import book_keys
from openings import opening_id
from reflex import words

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
}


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


def choose(store, scene, wanted: bool):
    """Masayı açanın "köşede harita olsun" seçimi; bölüm kaydında durur."""
    with store._transaction(write=True) as db:
        state = store.chapters._load(db, scene)
        if bool(state.get("nomap")) == wanted:
            store.chapters._save(db, scene, {**state, "nomap": not wanted})


def projection(scene, state, texts) -> dict | None:
    """Ekrana giden harita: bulunulan yer ve bilinen yerler. ``seen``: çevresi açık; değilse yalnız adı biliniyor."""
    spots = visited(scene, state)
    if not spots or state.get("nomap"):
        return None
    heard = frozenset().union(*map(_heard, texts)) - set(spots)
    known = [(key, True) for key in spots] + [(key, False) for key in sorted(heard)]
    return {
        "here": spots[-1],
        "places": [
            {**{key: places()[spot][key] for key in ("id", "ad", "x", "y")}, "seen": seen} for spot, seen in known
        ],
    }
