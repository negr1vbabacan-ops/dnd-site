"""Hazır yolun dışına çıkan oyuncunun ekranına gelen resim: DM'in anlattığı yere en yakın Accio karesi.

Karar yalnız sözden çıkar: oyuncunun nereye gittiği ("dama çıkıyorum") ağır basar, yoksa DM'in ilk anlattığına
bakılır. Emin olunamazsa resim seçilmez ve ekran eskisi gibi karanlığa çekilir; yanlış resim karanlıktan kötüdür.
"""

import re
from dataclasses import dataclass, field

from reflex import words


@dataclass(frozen=True)
class Terrain:
    name: str
    stems: str
    art: str
    #: Bölgesine ya da açılışına göre başka kare (açılış önce gelir). None: iklimi, saati ya da yapısı uymuyor;
    #: resim seçilmez.
    lands: dict = field(default_factory=dict)


TERRAINS = (
    Terrain(
        "Damların üstü",
        r"dam|dama|damd\w*|damin|damlar\w*|cati\w*|kiremi\w*|baca\w*",
        "dis-dam",
        {
            "Skarvheim": "dis-kiyi",
            "karanlik-gecit": None,  # resim büyük bir kent; değirmen kent dışında
            **dict.fromkeys(("Mirzahar", "Drael", "Caerwen", "Asterion")),
        },
    ),
    Terrain(
        "Orman içi",
        r"orman\w*|agac\w*|agaclik\w*|cali(?:ya|yi|nin|lar\w*|li[kg]\w*)?|dallar\w*|yaprak\w*|kokler\w*|yosun\w*",
        "lethariel",
        {"Skarvheim": "dis-kis-orman", "Mirzahar": None, "Drael": None},
    ),
    Terrain(
        "Sokak arası",
        r"soka[kg]\w*|kaldirim\w*|meydan\w*|avlu\w*|ara yol\w*",
        "dis-sokak",
        {"Mirzahar": "dis-avlu", "Skarvheim": "dis-kiyi", "Drael": None, "Caerwen": None, "karanlik-gecit": None},
    ),
    Terrain("Mağara ağzı", r"magara\w*|kovu[kg]\w*|kaya yari[kg]\w*", "dis-magara", {"Mirzahar": None, "Drael": None}),
    Terrain("Dehliz", r"tunel\w*|dehliz\w*|sarnic\w*|lagim\w*|gizli gecit\w*|gizli gecid\w*|yeralti\w*", "dis-dehliz"),
    Terrain("Mahzen", r"mahzen\w*|bodrum\w*|kiler\w*|fici\w*", "dis-mahzen"),
    Terrain("Mezarlık", r"mezar\w*", "dis-mezarlik", {"Mirzahar": None, "Skarvheim": None}),
    Terrain("Bir hanın içi", r"han|hana|hanin|handa|meyhane\w*|taverna\w*", "dis-han"),
    Terrain(
        "Samanlık",
        r"samanli[kg]\w*|ahir\w*|saman|samanin|samanlar\w*",
        "dis-samanlik",
        {"Mirzahar": None, "Skarvheim": None, "Drael": None},
    ),
    Terrain(
        "Su kıyısı",
        r"liman\w*|rihtim\w*|iskele\w*|kiyi\w*|sahil\w*|deniz\w*|fiyor[td]\w*|tekne\w*|kayi[kg]\w*",
        "dis-kiyi",
        {"Mirzahar": "dis-yangin-liman", **dict.fromkeys(("Veradan", "Asterion", "Drael", "Caerwen"))},
    ),
    Terrain(
        "Dağ yolu",
        r"dag|daga|dagin|daglar\w*|yamac\w*|ucurum\w*|patika\w*",
        "dis-kar",
        {"Mirzahar": None, "Drael": "hollowspire", "Caerwen": "lethariel", "Veradan": None, "Asterion": None},
    ),
    Terrain(
        "Açık arazi",
        r"tarla\w*|kir|kira|kirlar\w*|ova|ovaya|ovada|ovanin|bozkir\w*|kul tepe\w*|col|cole|colde",
        "dis-kir",
        {"Drael": "hollowspire", "Mirzahar": None, "Skarvheim": "dis-kar"},
    ),
    Terrain(
        "Kulenin dibi",
        r"kule\w*",
        "hollowspire",
        dict.fromkeys(("Veradan", "Skarvheim", "Caerwen", "Asterion", "Mirzahar")),
    ),
)
ARTS = tuple(sorted({art for t in TERRAINS for art in (t.art, *t.lands.values()) if art}))
#: DM'in sözünde bir yerin seçilmesi için gereken en az iz; "aşağıda bir sokak" tek başına sokak değildir.
ENOUGH = 2


def _target(terrain, phrase) -> bool:
    """Oyuncu oraya mı gidiyor? "Ormandan çıkıyorum" oraya gitmek değildir."""
    return any(not re.search(r"[dt][ae]n$", m.group()) for m in re.finditer(rf"\b(?:{terrain.stems})\b", phrase))


def going(phrase: str) -> Terrain | None:
    """Oyuncunun gittiğini söylediği yer. Son söylenen varılan yerdir: "sokaktan geçip mahzene iniyorum"."""
    named = [terrain for terrain in TERRAINS if _target(terrain, phrase)]
    return max(named, key=lambda t: max(m.start() for m in re.finditer(rf"\b(?:{t.stems})\b", phrase)), default=None)


def picture(said: str, told: str, region: str) -> dict | None:
    """``said``: oyuncunun yola çıkış sözü, ``told``: DM'in ilk cevabı. Dönen: {"name", "art"} ya da None."""
    phrase, story = words(said), words(told)
    best = going(phrase)
    if best is None:
        counts = [(len(re.findall(rf"\b(?:{t.stems})\b", story)), t) for t in TERRAINS]
        most = max(count for count, _ in counts)
        first = [terrain for count, terrain in counts if count == most]
        if most < ENOUGH or len(first) > 1:
            return None
        best = first[0]
    art = best.lands.get(region, best.art)
    return {"name": best.name, "art": art} if art else None
