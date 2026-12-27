"""Mikrofondan gelen söz kime söylendi, içinde ne kadarı gerçekten söz?

Masada insanlar oyuna, DM'e ve birbirine konuşur. Ayrımı kod yapar, model çağrısı yoktur; kuşkuda söz oyunundur.
Kalıplar ``reflex.words`` çıktısına bakar (küçük harf, aksansız, noktalamasız).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from reflex import words
from turkish_speech import ASKING, MINE, TO_YOU

GAME, DM, TABLE = "oyun", "dm", "masa"

_LEAD = r"(?:(?:hey|ya|peki|tamam|bak|sey|pardon|eee?|bir dakika|bi dakika|bir saniye|bi saniye|dur|evet|hayir|yok) )*"
_NAME = r"(?:dm|d m|de em|di em|dungeon master|anlatici|oyun yoneticisi)"
_TO_DM = re.compile(rf"^{_LEAD}{_NAME}\b(?! (?:in|nin|un)\b)|\b{_NAME}$|\b{_NAME} (?:e|ye|a|ya) (?:sor|soyl|di)\w*")

#: Bu evrende olmayan şeyler: söz masadaki gerçek hayata aittir.
_REAL_LIFE = re.compile(
    r"\b(?:telefon|wifi|internet|mikrofon|kulaklig|kulaklik|hoparlor|bilgisayar|laptop|klavye|sarj|youtube|spotify|discord|"
    r"whatsapp|instagram|tarayici|sekme|ekran|pizza|kola|cips|doner|lahmacun|otobus|metro|televizyon|kombi|sigara|"
    r"yarin (?:is|okul|sinav)|kargo|kurye geldi)\w*\b"
)
_TABLE_BREAK = re.compile(
    r"\b(?:tuvalet|lavabo)\w*|\b(?:annem|babam|ablam|abim|kardesim|esim) (?:cagiriyor|ariyor|geldi|seslendi)\b|"
    r"\bses(?:im|in|iniz)? (?:gelmiyor|gidiyor|kesiliyor|kesildi|gitti|geliyor mu)\b|\b(?:sesini|mikrofonu) (?:ac|kapat|kis)\w*|"
    r"\b(?:oyun|site|sayfa)\w* (?:\w+ )?(?:dondu|donuyor|acilmiyor|cok iyi|cok guzel|bayagi iyi|super|efsane)\b|"
    r"\b(?:mola|ara) (?:ver|yap)(?:elim|alim|sek|sak)\w*|\bbenim siram mi\b|\bsira (?:kimde|sende|bende)\b|"
    r"\b(?:cay|kahve|su|yemek) (?:ister misin|icer misin|yer misin|koyayim mi|alayim mi|geldi|soguyor)\b"
)
_HEARING = re.compile(r"\bses\w* (?:geliyor|gidiyor) m[iu]\w*|\bsira (?:kimde|bende mi)|\bbenim siram mi")
_BUDDY = re.compile(r"\b(?:kanka|kanki|knk|moruk|lan oglum|abi ya|oglum ya)\b")


#: Günlük hayat: ders, sınav, trafik. Aynı söz sahnede de geçiyorsa oyunundur.
_DAILY = re.compile(
    r"\b(?:(?:sinav|ehliyet|parkur|direksiyon|trafi[kg]|otopark|vites|universite|minibus|okul servis|maas[ia])\w*|"
    r"(?:normal|gercek) (?:bir )?araba\w*|araba\w* (?:kullan|sur)\w*|saat (?:\d+|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on)"
    r"(?:[td][ae]n?|[ae]|y[ae]|bucuk)? (?:once|sonra|gibi|bucuk\w*|[td][ae]n? (?:once|sonra)))\b"
)
#: Yanındakine konuşurken ağızdan çıkan sözler ve rakam; tek başına yetmez.
_CHATTY = re.compile(r"\b(?:abi|abla|be|lan|ya|falan|filan|vallaha?|hani|kanka|oglum|aynen|\d+)\b")
#: Masa dışı sayılması için gereken en az sözcük: kısa söz her zaman oyunundur.
LONG_CHAT = 9
FOLLOW_CHAT = 5


def _stems(text: str) -> set[str]:
    return {word[:5] for word in words(text).split() if len(word) > 4 and word not in _GRAMMAR}


def beside(text: str, *, recent=(), entities=(), after_chat=False) -> bool:
    """Oyuncu yanındaki gerçek insanla mı konuşuyor? Tek kişilik masada da olur: "saat 5'ten önce sınav yerine gidelim".

    ``recent``: sahnede son söylenenler ve karakterin geçmişi; ``after_chat``: bir önceki sözü de masa dışıydı."""
    from player_intent import entity_mentions

    phrase = words(text)
    if to_dm(text) or entities and entity_mentions(text, tuple(entities)):
        return False
    told = {stem for line in recent for stem in _stems(line)}
    if daily := _DAILY.search(phrase):
        return not (_stems(daily.group()) - {"norma", "gerce"}) & told
    if MINE.search(phrase) or _stems(text) & told:
        return False
    size = len(phrase.split())
    if after_chat and size >= FOLLOW_CHAT and not ASKING.search(phrase):
        return True
    return size >= LONG_CHAT and bool(_CHATTY.search(phrase))


def to_dm(text: str) -> bool:
    """Oyuncu masadaki DM'e adıyla mı sesleniyor: "DM, ...", "... neydi DM?"."""
    return bool(_TO_DM.search(words(text)))


def whom(text: str, *, seats=(), entities=()) -> str:
    """``GAME``, ``DM`` ya da ``TABLE``. ``seats``: masadaki öbür oyuncular; tek kişide arkadaş ağzı aranmaz."""
    from player_intent import entity_mentions

    phrase = words(text)
    if to_dm(text):
        return DM
    if entities and entity_mentions(text, tuple(entities)):
        return GAME
    if _REAL_LIFE.search(phrase) or _TABLE_BREAK.search(phrase):
        # "Sesim geliyor mu", "sıra kimde": cevabı masada DM verir; tek başına oynayanın her sorusu da ona.
        return DM if (not seats or _HEARING.search(phrase)) and ("?" in text or ASKING.search(phrase)) else TABLE
    if seats and _BUDDY.search(phrase) and not MINE.search(phrase):
        return TABLE
    return GAME


# ------------------------------------------------------------------ duyulan sözü toparlamak

#: "Tekneden iniyorum" -> "tekne deniyorum": ek, fiilin başına yapışıyor.
_GLUED = re.compile(
    r"\b(tekne|gemi|iskele|merdiven|kule|köprü|güverte|at|araba|kayık|bot|ağaç|duvar|çatı|sandal|kaya|sahne)"
    r" den(iyorum|iyoruz|dim|dik|eyim|elim)\b",
    re.IGNORECASE,
)
_OPENER = re.compile(r"^(?:biliyor mu(?:sun|sunuz)|bak(?: simdi)?|dinle|sey|yani|eee?|iii|hmm?|peki|tamam)$")
_TRAILING_SAY = re.compile(r"[,\s]*\b(?:ve\s+)?(?:diyorum|söylüyorum|dedim)\s+ki\s*[,:….]*\s*$", re.IGNORECASE)
_MINE_TOO = re.compile(r"\b(?:benim|ben|bana|beni|bizim|\w{3,}[iu]m(?:iz)?(?:[iu]n|[iuae]|[dt][ae]n?)?)\b")


def _unglued(match) -> str:
    place, tail = match.groups()
    vowel = next(char for char in reversed(place.lower()) if char in "aeıioöuü")
    joint = "t" if place.lower()[-1] in "çfhkpsşt" else "d"
    ending = "an" if vowel in "aıou" else "en"
    return f"{place}{joint}{ending} in{tail}"


def cleaned(text: str, entities=()) -> str:
    """Mikrofon sözünün anlam taşıyan hâli; ekrandaki söz değişmez, oyun bunu okur.

    Yinelenen cümle, "biliyor musun?" gibi giriş sözü ve ardından açık bir hamle gelen kopuk ilk parça atılır."""
    from player_intent import entity_mentions

    said = _GLUED.sub(_unglued, text)
    if cut := _TRAILING_SAY.sub("", said).strip(" ,"):
        said = cut if MINE.search(words(cut)) else said
    parts = [part.strip() for part in re.split(r"(?<=[.!?…])\s+", said) if part.strip()]
    if len(parts) < 2:
        return said
    kept, seen = [], set()
    for part in parts:
        if words(part) not in seen:
            seen.add(words(part))
            kept.append(part)
    while len(kept) > 1 and _OPENER.match(words(kept[0])):
        kept.pop(0)
    if len(kept) > 1:
        first, rest = words(kept[0]), words(" ".join(kept[1:]))
        loose = not (
            "?" in kept[0]
            or MINE.search(first)
            or ASKING.search(first)
            or TO_YOU.search(first)
            or _MINE_TOO.search(first)
            or entity_mentions(kept[0], tuple(entities))
            or re.search(r"(?<!^)\b[A-ZÇĞİÖŞÜ]", kept[0])
        )
        if loose and len(first.split()) <= 5 and MINE.search(rest):
            kept.pop(0)
    return " ".join(kept)


# ------------------------------------------------------------------ söz olmayan ses

_FILLER = frozenset(
    "sey ee eee eeee ii iii hi hmm hm mm mmm yani iste ya ha he ah oh of off aa aaa sonra once ama ve veya bi bir de da su bu o an "
    "simdi peki diye ki ile icin gibi".split()
)
_GRAMMAR = frozenset("olarak aslinda bile kadar daha cok az en hem ne mi mu evet hayir tamam".split()) | _FILLER
_CUT = frozenset("aslinda olarak gibi ile ve ama icin diye ki da de".split())


@lru_cache(maxsize=1)
def _known() -> frozenset[str]:
    """Oyunun kendi metinlerinde geçen sözcüklerin ilk harfleri: küçük, ücretsiz bir Türkçe sözlük."""
    here = Path(__file__).parent
    found = set()
    for path in (*(here / "WORLDS" / "vaelthar").glob("*.json"), *(here / "WORLDS" / "vaelthar").glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        if path.suffix == ".json":
            raw = json.dumps(json.loads(raw), ensure_ascii=False)
        found |= set(re.findall(r"[a-z]{3,}", words(raw)))
    return frozenset(word[:5] for word in found) | frozenset(word for word in found if len(word) < 5)


def filler(text: str) -> bool:
    """Yalnız "eee", "önce", "yani": oyuncu daha düşünüyor, sıra harcanmaz."""
    tokens = words(text).split()
    return bool(tokens) and all(token in _FILLER for token in tokens)


def garbled(text: str, entities=(), known=()) -> str | None:
    """Tanınmayan sözcüklerden ibaret kısa söz ("Yerthar.", "Dövling, Nesvar, Eksij"): duyulan parça; değilse None.

    ``known``: bu masada daha önce söylenmiş sözler; oyuncunun koyduğu ad bozuk sayılmaz."""
    phrase = words(text)
    tokens = phrase.split()
    if not tokens or len(tokens) > 6 or "?" in text or MINE.search(phrase) or TO_YOU.search(phrase):
        return None
    names = {part for entity in entities for name in (entity.name, *entity.aliases) for part in words(name).split()}
    mine = {word for line in known for word in words(line).split()}
    if ASKING.search(phrase):
        return None
    odd = []
    # "İstanyalı olarak da aslında": yüklemi hiç gelmeyen, ortasından kesilmiş söz.
    broken = len(tokens) > 1 and tokens[-1] in _CUT and sum(token not in _GRAMMAR for token in tokens) == 1
    for token in tokens:
        if token in _GRAMMAR or any(len(name) > 3 and token.startswith(name[:5]) for name in names):
            continue
        # Çekimli fiil ("yanıyor", "kaçtılar") sözlükte olmasa da sözdür.
        if re.search(r"(?:yor\w*|mis\w*|acak\w*|ecek\w*|[dt][iu](?:ler|lar)?)$", token):
            return None
        if not broken and (token[:5] in _known() or token in mine):
            return None
        odd.append(token)
    if not odd:
        return None
    raw = [word for word in re.findall(r"[^\W\d_]+", text) if words(word) in odd]
    return " ".join(raw[:3])


#: DM'in masadan sorduğu kısa sorular; hiçbir kişi konuşmaz, sahne ilerlemez.
ASK_AGAIN = (
    "Bir saniye, “{}” diye duydum, oturtamadım. Ne yapıyorsun?",
    "“{}” mı dedin? Orayı kaçırdım, bir daha söyler misin?",
    "Dur, sesin karıştı; “{}” gibi geldi. Ne diyordun?",
)


def ask_again(heard: str, count: int = 0) -> str:
    return ASK_AGAIN[count % len(ASK_AGAIN)].format(heard)


def is_ask_again(text: str) -> bool:
    return any(line.partition("{}")[2] in (text or "") for line in ASK_AGAIN)
