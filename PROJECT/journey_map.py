"""Masanın haritası. Sis dört kademede açılır (DX81):

* haritadaki toprağın dağları ve yolları incelmiş sisin altından seçilir, üstünde ad yoktur;
* adı duyulan yer (``HEARD``) yalnız adıyla durur;
* hakkında bir şeyler anlatılan yerin (``TOLD``) çevresindeki sis incelir;
* gidilen yerin (``SEEN``) çevresi bütünüyle açılır.

Ayrı bir kayıt tutulmaz: gidilen yerler bölüm kaydından, duyulanlar DM'in bu oyuncuya söylediklerinden okunur.
Arkadaşının uzakta duyduğu ad bu yüzden senin haritanda çıkmaz; oyuncunun kendi ağzından çıkan ad da yer açmaz.

Bir yere tıklayınca açıklaması haritanın altında açılır. Açıklama yalnız gidilen yer için gönderilir; adı duyulan yer
için tarayıcıya giden tek şey, DM'in o yer için söylediği cümlelerdir (DX68).

Haritanın kendisi bir eşyadır (``WARES.json`` ``road_map``): kurtarılan kişi verir, rakibin üstünden çıkar, satıcıdan
alınır ya da yol bilen karakter onunla başlar. Grupta biri taşıyorsa masa birlikte bakar (DX52).
"""

import json
import re
from functools import lru_cache
from math import hypot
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
    "kalloros": "kalloros",
    "ilaurea": "ilaurea",
}


#: Masayı açanın seçimi. Bu seçimden önce açılmış masada kayıt yoktur; onların haritası baştan açıktır.
FOUND, OPEN, OFF = "found", "open", "off"
#: Haritanın eşya kimliği ve karakteri onunla başlatan background aletleri.
MAP = "road_map"
MAP_TOOLS = {"Cartographer's Tools", "Navigator's Tools"}
#: Bir yeri ne kadar biliyorsun: adını duydun, anlatıldı, gittin.
HEARD, TOLD, SEEN = 1, 2, 3
#: Adı duyulan yerin altında okunan cümlenin en uzun hâli ve cümle sayısı.
SAID_MOST = 220
LINES_MOST = 4
#: Bir yeri "anlatılmış" sayan cümle sayısı; soru ve birkaç sözcüklük cümle bilgi vermez.
TOLD_LINES, TOLD_WORDS = 2, 5
#: Adı yeni anılan yeri anlatmayı sürdüren cümle: "Orada…", "Orası…", "Şehrin…".
GOES_ON = re.compile(r"(ora(da|si|nin|ya|dan|lar)|sehir|sehr|kent|liman|koy|manastir|bura(da|si|nin))")
#: Küçük yer, gidilen yere bu kadar yakınsa haritada görünür (harita birimi; sis bundan biraz geniş açılır).
NEAR = 105
#: Bir yerin kartında yazan yol olayı sayısı.
TRAIL_MOST = 3


@lru_cache(maxsize=1)
def places() -> dict[str, dict]:
    path = Path(__file__).parent / "harita" / "veri" / "yerler.json"
    return {place["id"]: place for place in json.loads(path.read_text(encoding="utf-8"))["yerler"]}


@lru_cache(maxsize=1)
def landmarks() -> dict[str, dict]:
    """Köprü, iskele, kule gibi küçük yerler: hikâyesi yoktur, haritayı ve gezintiyi doldurur."""
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "LANDMARKS.json"
    return {spot["id"]: spot for spot in json.loads(path.read_text(encoding="utf-8"))}


def _around(spot: str) -> list[dict]:
    """Yerin çevresindeki küçük yerler, yakından uzağa."""
    x, y = places()[spot]["x"], places()[spot]["y"]
    far = {key: hypot(mark["x"] - x, mark["y"] - y) for key, mark in landmarks().items()}
    return [landmarks()[key] for key in sorted(far, key=far.get) if far[key] <= NEAR]


def nearby(scene, state) -> list[str]:
    """Bulunulan yerin çevresindeki küçük yerlerin adları."""
    return [mark["ad"] for spot in visited(scene, state)[-1:] for mark in _around(spot)]


def said_landmarks(scene, state, text: str) -> tuple[dict, ...]:
    """Oyuncunun andığı, haritasında gördüğü küçük yerler; DM onları bilir."""
    spoken = words(text)
    near = (mark for spot in visited(scene, state)[-1:] for mark in _around(spot))
    # Son harf yumuşayabilir: "Sıra Taşlar'a", "Kızıl Yarığa".
    return tuple({"ad": m["ad"], "bilgi": m["metin"]} for m in near if re.search(rf"\b{words(m['ad'])[:-1]}", spoken))


@lru_cache(maxsize=1)
def _sheets() -> dict[str, dict]:
    """Toprakların yakından çizilmiş, daha ayrıntılı resimleri ve haritadaki yerleri."""
    path = Path(__file__).parent / "harita" / "veri" / "yerler.json"
    world = json.loads(path.read_text(encoding="utf-8"))
    data, edges = world["cizim"], {land["ad"]: land["sinir"] for land in world["topraklar"]}
    names = data["butun"]["topraklar"]
    return {
        land: {
            "land": land,
            "at": names[land],
            "art": f"ink-map-{land.lower()}.jpg",
            "box": data[land.lower()]["kutu"],
            "edge": edges[land][::4],
        }
        for land in names
    }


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


@lru_cache(maxsize=1024)
def _lines(text: str) -> tuple[tuple[str, str], ...]:
    """Metinde yerleri anlatan cümleler: (yer, cümle). Uzun cümle sözcük sınırında kesilir."""
    lines, last = [], frozenset()
    for part in filter(None, map(str.strip, re.split(r"(?<=[.!?…])\s+|\n+", text))):
        last = _heard(part) or (last if GOES_ON.match(words(part)) else frozenset())
        said = part if len(part) <= SAID_MOST else part[:SAID_MOST].rsplit(" ", 1)[0] + "…"
        lines += [(spot, said) for spot in sorted(last)]
    return tuple(lines)


def _said(told) -> dict[str, list[str]]:
    """DM'in bu oyuncuya andığı yerler ve onlar için söyledikleri, söylenme sırasıyla."""
    said = {}
    for spot, line in (pair for text in told for pair in _lines(text)):
        if line not in said.setdefault(spot, []):
            said[spot].append(line)
    return said


def _level(lines) -> int:
    telling = [line for line in lines if not line.rstrip("\"”»'").endswith("?") and len(line.split()) >= TOLD_WORDS]
    return TOLD if len(telling) >= TOLD_LINES else HEARD


def known(scene, state, told) -> list[dict] | None:
    """Oyuncunun bildiği yerler; ekran yeni açılanı buradan haber verir. Harita bulunmadan da birikir."""
    spots = visited(scene, state)
    if not spots or mode(state) == OFF:
        return None
    fresh = [{"id": spot, "ad": places()[spot]["ad"], "level": SEEN, "near": len(_around(spot))} for spot in spots]
    return fresh + [
        {"id": spot, "ad": places()[spot]["ad"], "level": _level(lines), "said": lines[-1]}
        for spot, lines in _said(told).items()
        if spot not in spots
    ]


def _about(spot: str) -> dict:
    """Gidilen yere tıklanınca okunan açıklama."""
    place = places()[spot]
    picture = f"scene-{place.get('resim', spot)}.jpg"
    return {
        "land": place["toprak"],
        "about": place["metin"],
        "art": picture if (Path(__file__).parent / "art" / picture).is_file() else None,
        "kind": place["tur"],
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


def projection(scene, state, carried=False, told=(), trail=()) -> dict | None:
    """Ekrana giden harita: bulunulan yer ve bilinen yerler.

    ``carried``: gruptan biri haritayı taşıyor. ``told``: DM'in bu oyuncuya söyledikleri. ``trail``: yolda başına
    gelenler (``Interludes.trail``)."""
    spots = visited(scene, state)
    if not spots or mode(state) == OFF or (mode(state) == FOUND and not carried):
        return None
    said = _said(told)
    shown = []
    for place in known(scene, state, told):
        spot, level = place["id"], place["level"]
        shown.append({**{key: places()[spot][key] for key in ("id", "ad", "x", "y")}, "level": level})
        if level == SEEN:
            shown[-1] |= _about(spot)
            shown[-1]["trail"] = [step["said"] for step in trail if step["spot"] == spot][-TRAIL_MOST:]
        else:
            shown[-1]["heard"] = said[spot][:LINES_MOST]
    marks = {mark["id"]: {**mark, "near": places()[spot]["ad"]} for spot in reversed(spots) for mark in _around(spot)}
    lands = dict.fromkeys(places()[spot]["toprak"] for spot in spots)
    return {
        "here": spots[-1],
        "way": spots,
        "places": shown,
        "marks": [
            {key: mark[key] for key in ("id", "ad", "tur", "x", "y", "metin", "near")} for mark in marks.values()
        ],
        "sheets": [_sheets()[land] for land in lands],
    }
