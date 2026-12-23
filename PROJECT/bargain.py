"""Pazarlık: tezgâhtaki fiyatı sunucu değiştirir, DM modeli yalnız rolünü oynar.

* İndirim isteyen söz bir Persuasion (tehditle Intimidation) kontrolü açar: DC 13. Tutarsa mal istenenin yüzde
  yetmişine iner, doğal yirmide yarısına. Tutmazsa satıcının sabrı azalır; ikinci tutmayışta o mal için pazarlık biter.
* Oyuncu rakam söylerse ("on beş chime", "iki mark") teklif tartılır: isteneni karşılayan ya da çok yaklaşan teklif
  zarsız kabul edilir, yarının altı gülünüp geçilir, arası zara kalır.
* Taban fiyat malın gerçek ya da sahte olmasından bağımsızdır; indirim hiçbir şeyi ele vermez.
"""

import re

from reflex import words

SCHEMA = """
CREATE TABLE IF NOT EXISTS goods_deals (
    world TEXT NOT NULL, campaign TEXT NOT NULL, player TEXT NOT NULL, ware TEXT NOT NULL,
    price INTEGER, tries INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0, offer INTEGER,
    PRIMARY KEY(world, campaign, player, ware)
);
"""
TABLES = ("goods_deals",)

DC = 13
PATIENCE = 2
#: İstenen fiyata oranla: zarsız kabul, konuşulmaya değer en düşük teklif, zar tutunca inen fiyat.
CLOSE, FLOOR, WON, BEST = 0.85, 0.5, 0.7, 0.5

HAGGLE = re.compile(
    r"\b(?:pazarli\w*|indirim\w*|indir(?:ir misin|sene|elim|iver|in)?|ucuz\w*|pahali\w*|fiyat\w* (?:dus|kir|in)\w*|"
    r"son fiyat\w*|yari fiyat\w*|yarisi\w*|yari para\w*|guzellik yap\w*|hatirim icin|anlasalim|cok para|"
    r"fazla (?:istiyo\w*|geldi)|asagi (?:in|olur|yap)\w*)\b"
)
THREAT = re.compile(r"\b(?:yoksa|tehdit\w*|korkut\w*|kirarim|dagitirim|kilic\w*|bagir(?:iyorum|arak))\b")
OFFERING = re.compile(
    r"\b(?:ver(?:eyim|irim|iyorum|ecegim|sem|elim)|olsun|olur mu|birak\w*|teklif\w*|oneri\w*|yeter|kabul|al\b|"
    r"alirim|alayim|indir\w*|say(?:iyorum|arim)|son|fazla|cikmam|desek|diyelim|kapatalim|anlasalim)\b"
)
_UNITS = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "dord": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_TENS = {"on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60}
_NUMBER = rf"(?:\d+|(?:{'|'.join(_TENS)})(?: (?:{'|'.join(_UNITS)}))?|{'|'.join(_UNITS)})"
_MARK = re.compile(rf"\b({_NUMBER})(?: (bucuk))? mark\w*")
_CHIME = re.compile(rf"\b({_NUMBER}) (?:chime|caym|cayim|kurus)\w*")
#: "Üçe bırak", "yirmi beşe": yalın sayı yönelme eki de alır.
_BARE = re.compile(rf"\b({_NUMBER})(?:y?[ae])?\b")
#: Anlatıda geçen fiyat: "iki mark beş chime".
SPOKEN_PRICE = re.compile(
    r"\b(?:(?:bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on)(?: buçuk)? mark(?: (?:bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz) chime)?|"
    r"(?:(?:on|yirmi|otuz|kırk|elli) )?(?:bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|kırk|elli) chime)"
    r"(?:['’]?(?P<ek>tan|dan|den|ta|da|de|a|e|ı|i|lık|lik))?\b",
    re.IGNORECASE,
)
_AFTER_CHIME = {"t": "dan", "d": "dan", "a": "a", "e": "a", "ı": "ı", "i": "ı", "l": "lık"}


def true_prices(narration: str, asking: str, known) -> str:
    """Kayıtta olmayan her tutarın yerine gerçek fiyat (``asking``, sözle) yazılır; hâl eki korunur."""

    def right(match):
        suffix = (match["ek"] or "").lower()
        bare = match.group()[: match.start("ek") - match.start()] if suffix else match.group()
        if offered(words(bare), 0) in known:
            return match.group()
        if not suffix:
            return asking
        if asking.endswith("mark"):
            back = {"dan": "tan", "den": "tan", "da": "ta", "de": "ta", "e": "a", "i": "ı", "lik": "lık"}
            return asking + back.get(suffix, suffix)
        return f"{asking}'{'da' if suffix in {'ta', 'da', 'de'} else _AFTER_CHIME[suffix[0]]}"

    return SPOKEN_PRICE.sub(right, narration)


def _value(word):
    if word.isdigit():
        return int(word)
    return sum(_TENS.get(part, 0) + _UNITS.get(part, 0) for part in word.split())


def offered(phrase: str, asking: int) -> int | None:
    """Sözdeki teklif, chime olarak. ``phrase``: reflex.words çıktısı."""
    if re.search(r"\b(?:yari fiyat\w*|yarisi\w*|yari para\w*)\b", phrase):
        return asking // 2
    mark, chime = _MARK.search(phrase), _CHIME.search(phrase)
    if mark or chime:
        total = 0
        if mark:
            total += _value(mark.group(1)) * 10 + (5 if mark.group(2) else 0)
        if chime:
            total += _value(chime.group(1))
        return total
    if OFFERING.search(phrase) and not re.search(r"\b(?:bir sey|bir tane|bir daha|bir bak\w*)\b", phrase):
        bare = [_value(match.group(1)) for match in _BARE.finditer(phrase)]
        # "Bir" çoğu kez belgisiz sözcüktür; tek başına fiyat sayılmaz.
        found = next((value for value in bare if value > 1), None)
        if found is not None:
            # "Üçe bırak": satıcının dili mark, küçük sayı mark demektir.
            return found * 10 if found * 10 <= asking else found
    return None


def judge(offer: int, asking: int) -> str:
    """accept, laugh ya da roll."""
    if offer >= asking * CLOSE:
        return "accept"
    return "laugh" if offer < asking * FLOOR else "roll"


def won(asking: int, offer: int | None, natural: bool) -> int:
    """Zar tutunca anlaşılan fiyat; teklif varsa satıcı en çok onu, yoksa kendi son sözünü verir."""
    if offer is not None:
        return offer
    return max(1, round(asking * (BEST if natural else WON)))
