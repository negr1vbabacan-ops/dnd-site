"""Oyuncunun sözünden zar niyeti: kural tabanlı, yerel, ücretsiz katman.

İki tür sonuç verir:

* ``explicit``: oyuncu zarı açıkça istiyor ("Insight zarı atmak istiyorum",
  "algı atayım", "perception check"). Sunucu bu durumda yetenek kontrolünü DM'i
  beklemeden hemen açar; zar penceresi oyuncunun ekranında anında belirir.
* ``hint``: oyuncu bir eylem beyan ediyor ve bu eylem çoğu masada bir beceri
  kontrolü ister ("etrafa bakıyorum", "kapıyı zorluyorum"). Bu yalnız DM'e ipucudur;
  zarı gerekip gerekmediğine aynı DM çağrısı (``check_skill``) karar verir.

Zarın sonucunu bu modül hiçbir zaman belirlemez; yalnız hangi kontrolün
istendiğini söyler. Sonuç, sunucudaki kural motorunun zarıdır.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from reflex import words
from srd52 import SKILLS

ABILITY_LABELS = {
    "str": "Strength",
    "dex": "Dexterity",
    "con": "Constitution",
    "int": "Intelligence",
    "wis": "Wisdom",
    "cha": "Charisma",
}
ABILITY_TR = {
    "str": "Güç",
    "dex": "Çeviklik",
    "con": "Dayanıklılık",
    "int": "Zekâ",
    "wis": "Bilgelik",
    "cha": "Karizma",
}

# Ad kalıpları ``words()`` ile normalleşmiş metne uygulanır (küçük harf, ı→i, aksansız).
# Kısa ve çok anlamlı köklerde (din, tip, guc) ek listesi kapalı tutulur: "dinliyorum"
# Religion, "güçlü" Strength sayılmasın.
SKILL_NAMES = {
    "acrobatics": r"acrobatics?|akrobasi\w*|akrobatik\w*",
    "animal_handling": r"animal handling|hayvan (?:idare\w*|terbiye\w*|egitim\w*)",
    "arcana": r"arcana|arkana|buyu bilgi\w*",
    "athletics": r"athletics?|atletizm\w*|atletik\w*",
    "deception": r"deception|aldatma\w*|kandirma\w*|blof\w*",
    "history": r"history|tarih(?:i|e|te|ten)?",
    "insight": r"insight|sezgi\w*|icgoru\w*",
    "intimidation": r"intimidation|intimidate|gozdagi\w*|yildirma\w*|korkutma\w*",
    "investigation": r"investigation|investigate|arastirma\w*|sorusturma\w*|inceleme\w*",
    "medicine": r"medicine|tip(?:bi)?|hekimlik\w*|ilk yardim\w*",
    "nature": r"nature|doga(?:si|yi|ya)?",
    "perception": r"perception|percept|algi\w*|farkindalik\w*",
    "performance": r"performance|performans\w*|gosteri\w*",
    "persuasion": r"persuasion|persuade|ikna\w*",
    "religion": r"religion|din(?:i|e)?(?= (?:zar|kontrol|check|roll|test|at))|din bilgi\w*",
    "sleight_of_hand": r"sleight of hand|sleight|el cabuklug\w*|el beceri\w*|yankesicilik\w*",
    "stealth": r"stealth|gizlilik\w*|gizlenme\w*|saklanma\w*",
    "survival": r"survival|hayatta kalma\w*|iz surme\w*",
}
ABILITY_NAMES = {
    "str": r"strength|str|guc(?= (?:zar|kontrol|check|roll|test|at))",
    "dex": r"dexterity|dex|ceviklik\w*",
    "con": r"constitution|con|dayaniklilik\w*|bunye\w*",
    "int": r"intelligence|int|zeka(?:si|yi)?",
    "wis": r"wisdom|wis|bilgelik\w*",
    "cha": r"charisma|cha|karizma\w*",
}
# Zarı açıkça isteyen sözler: "zarı", "kontrol", "check", "roll", "atıyorum", "atayım",
# "atabilir miyim", "atsam". "atmak istiyorum" da buraya girer.
CUE = re.compile(
    r"\b(?:zar\w*|kontrol\w*|check\w*|roll\w*|test\w*|"
    r"at(?:ayim|alim|iyorum|iyoruz|mak|mam|abilir\w*|sam|sak|acagim|ar|tim)\b|"
    r"den(?:emek|eyeyim|eyelim|iyorum|iyoruz|esem|emem)\b|tekrar (?:at|dene)\w*)"
)
#: Zarın kendisi anıldı; "atıyorum" ve "deniyorum" sıradan hamlede de geçer.
DICE = re.compile(r"\b(?:zar\w*|kontrol\w*|check\w*|roll\w*|test\w*)\b")
#: "Insightslarını": beceri adı ek almış ama aynen duruyor.
_GLUED_NAME = re.compile(r"\b(?:insight|insayt|perception|persepsiyon|stealth|persuasion|deception|investigation)")
#: Bundan sonrası bir kişiye söylenen sözdür: "diyorum ki, bir komutan arıyorum" aramak değildir.
QUOTING = re.compile(r"\b(?:diyorum|soyluyorum|sesleniyorum|dedim|soruyorum) ki\b.*$")
REFUSE = re.compile(
    r"\b(?:istemiyorum|atmiyorum|atmayacagim|atma|atmayalim|gerek yok|"
    r"vazgectim|iptal|atsaydim|atmasaydim|atmadim)\b"
)
# Kurala bakmak zar istemek değildir: "insight nedir", "algı nasıl çalışıyor".
ASK_RULE = re.compile(r"\b(?:nedir|ne demek|nasil calisir|nasil calisiyor|ne ise yarar)\b")
#: "Gizlenmek için hangi zarı atmam gerekir": cevap ister, zar istemez.
WHICH_ROLL = re.compile(
    r"\b(?:hangi|ne|neyin|kac) (?:\w+ )?(?:zar|zari|zarini|zarla|zarlari)\b|"
    r"\b(?:hangi|ne) (?:kontrol|check|beceri|yetenek|skill)\w* (?:\w+ ){0,3}(?:gerek\w*|lazim|at\w*|yap\w*|kullan\w*)\b|"
    r"\bzar(?:i)? (?:\w+ ){0,2}(?:gerek\w*|lazim|atmali) ?m[iu]\w*|\bzar(?:i)? atmam (?:\w+ )?(?:gerek\w*|lazim)"
)
#: Kural sorusunda beceri ekiyle değil işin kendisiyle anılır: "gizlenmek için", "kapıyı kırmak için".
_ASKED_WORK = (
    ("stealth", r"\b(?:gizlen|saklan|sessiz|sez(?:dir|il))\w*"),
    ("athletics", r"\b(?:kir|tirman|yuz|it|kaldir|zorla|atla|gures)(?:mak|mek|mam|mem|arak|erek)\b"),
    ("acrobatics", r"\b(?:denge|takla|suzul)\w*"),
    ("persuasion", r"\b(?:ikna|pazarlik|razi)\w*"),
    ("deception", r"\b(?:yalan soyle|kandir|blof)\w*"),
    ("intimidation", r"\b(?:korkut|tehdit|gozdagi)\w*"),
    ("insight", r"\b(?:niyet|yalan soyle\w* mi|dogru soyle)\w*"),
    ("investigation", r"\b(?:incele|arastir|ipucu)\w*"),
    ("perception", r"\b(?:dinle|fark et|gor|duy|bak)(?:mek|mak|mem|mam)\b"),
    ("sleight_of_hand", r"\b(?:kilit|kilid|cep|cebin|cal|yankesici)\w*"),
    ("survival", r"\b(?:iz sur|izleri|yon bul)\w*"),
    ("medicine", r"\b(?:yara|iyilestir|ilk yardim)\w*"),
)


#: Oyuncunun görmediği bir tehlikeyi araması: "etrafımızda canavar var mı", "izleniyor muyuz", "tuzak arıyorum".
_LURKS = (
    r"(?:canavar|yaratik|yaratig|dusman|tuzak|tuzag|pusu|tehlike|gozcu|casus|hayalet|kurt|hayvan|haydut|"
    r"sakli|gizli|saklanan|gizlenen|izleyen|takip eden|gozetleyen|dinleyen|pesimiz\w*)\w*"
)
_SEARCHES = re.compile(
    rf"\b{_LURKS}(?: \w+){{0,3}} (?:var|yok) m[iu]\b|\b(?:izlen|takip edil|gozetlen|dinlen)iyor mu(?:y[iu][mz])?\b|"
    rf"\b(?:bizi|beni) (?:\w+ )?(?:izliyor|takip ediyor|gozetliyor) mu\b|\b(?:tuzak|pusu|canavar|yaratik)\w* (?:ariyo|kontrol e)\w*"
)
#: "Bu dünyada canavar var mı": bilgi sorusudur, çevreyi aramak değil.
_WIDE = re.compile(r"\b(?:dunya|diyar|evren|sehir|sehr|kent|ulke|oyun)\w*\b")


def searches(text: str) -> bool:
    """Oyuncu belirsiz bir şeyin varlığını mı arıyor? O zaman Perception açılır; düz "ne görüyorum" bakışı sayılmaz."""
    phrase = words(text)
    return bool(_SEARCHES.search(phrase)) and not _WIDE.search(phrase)


def rule_question(text: str) -> str | None:
    """Oyuncu hangi zarın gerektiğini soruyorsa kısa cevap; zar açılmaz. Beceri anlaşılmazsa genel cevap."""
    phrase = words(text)
    if not WHICH_ROLL.search(phrase) or REFUSE.search(phrase):
        return None
    if "?" not in text and not re.search(r"\b(?:hangi|ne|neyin|gerek\w* m[iu]|lazim m[iu]|atmali m[iu])\b", phrase):
        return None
    key = _first(phrase, SKILL_NAMES) or next((k for k, pattern in _ASKED_WORK if re.search(pattern, phrase)), None)
    if key is None:
        return "Zar ancak sonucu belirsiz bir işte gerekir. Ne yapacağını söyle; gerekiyorsa doğru zar önüne gelir."
    return f"Bunun zarı {label(key)}. Nasıl yaptığını söylediğinde zar önüne gelir."


# Eylemden beceri ipucu. Sıra önemli: "yalan söylüyor mu" (Insight) "yalan
# söylüyorum"dan (Deception) önce gelir.
HINTS = (
    (
        "insight",
        r"\byalan (?:mi )?soyl\w* mu\b|\bniyetini (?:okumaya|anlamaya|sezmeye)\w*|"
        r"\bdogru(?:yu)? (?:mu )?soyluyor\w*|\bguvenil\w* mi\b|\byuzunu (?:okuyorum|inceliyorum)\b|"
        r"\bne hissettigini\b|\bsamimi mi\b",
    ),
    (
        "deception",
        r"\byalan soyluyorum\b|\bkandiriyorum\b|\bblof yapiyorum\b|\brol yapiyorum\b|"
        r"\bkendimi \w+ gibi gosteriyorum\b",
    ),
    ("arcana", r"\bbuyuyu (?:taniyor|anlamaya|cozmeye)\w*|\brunleri\b|\bmuhru (?:okuyorum|inceliyorum)\b"),
    ("religion", r"\bsembolu (?:taniyor|hatirliyor)\w*|\bayini (?:taniyor|hatirliyor)\w*"),
    ("history", r"\bhatirliyor muyum\b|\bdaha once duymus muyum\b"),
    (
        "perception",
        r"\betrafa bak\w*|\betrafi (?:kolac\w*|dinl\w*|tara\w*|gozl\w*)|\bkulak ver\w*|"
        r"\bdinliyorum\b|\bgozetliyorum\b|\bgoz gezdir\w*|\bfark etmeye\b|\bkoku alma\w*|"
        r"\bnobet tut\w*",
    ),
    (
        "investigation",
        r"\binceliyorum\b|\bariyorum\b|\barastiriyorum\b|\bkurcaliyorum\b|"
        r"\bipucu ari\w*|\bdikkatlice bakiyorum\b|\bdidikliyorum\b",
    ),
    (
        "stealth",
        r"\bsaklaniyorum\b|\bgizleniyorum\b|\bgizlice\b|\bsessizce\b|\bsezdirmeden\b|"
        r"\bsinsice\b|\bgolgelere\b",
    ),
    (
        "athletics",
        r"\bzorluyorum\b|\bkiriyorum\b|\btirmaniyorum\b|\byuzuyorum\b|\bitiyorum\b|"
        r"\bkaldiriyorum\b|\bguresiyorum\b|\bsuruklu\w*yorum\b|\bomuzla\w*yorum\b",
    ),
    ("acrobatics", r"\bdenge\w*|\btakla\w*|\bkayarak\b|\buzerinden atliyorum\b|\byuvarlaniyorum\b"),
    ("persuasion", r"\bikna ed\w*|\bikna etmeye\b|\brazi etmeye\b|\byalvariyorum\b|\bpazarlik\w*"),
    ("intimidation", r"\btehdit ed\w*|\bkorkutuyorum\b|\bgozdagi\w*|\bsindirmeye\b|\bustune yuruyorum\b"),
    (
        "survival",
        r"\biz suruyorum\b|\bizleri (?:takip|suruyorum)\w*|\biz ariyorum\b|\byon bul\w*|"
        r"\bav(?:liyorum|lanmaya)\b",
    ),
    ("medicine", r"\byarasini sar\w*|\byarasina bak\w*|\bilk yardim\w*|\bnabzin\w*|\bkanamayi durdur\w*"),
    (
        "sleight_of_hand",
        r"\bcebinden\b|\basiriyorum\b|\byurutuyorum\b|\bkilidi aciyorum\b|"
        r"\bcaktirmadan\b",
    ),
    ("animal_handling", r"\b(?:ati|kopegi|hayvani) sakinlestir\w*"),
)


# --------------------------------------------------------------------------- STT toleransı
# Türkçe tanıyıcı İngilizce ad söylenince bozuk yazım üretir: "insajt", "pörsepşın", "atletiks".
# Yazım iki yandan aynı fonetik anahtara indirilir, sonra bulanık karşılaştırılır. Yanlış zarı
# açmaktansa hiçbir şey açmamak tercih edilir: eşikler yüksek, kısa kelimeler katı.
FUZZY_ALIASES = {
    "acrobatics": ("acrobatics", "akrobasi", "akrobatik"),
    "animal_handling": ("handling", "terbiye"),
    "arcana": ("arcana", "arkana"),
    "athletics": ("athletics", "atletizm", "atletik"),
    "deception": ("deception", "aldatma", "kandirma"),
    "history": ("history",),
    "insight": ("insight", "sezgi", "icgoru"),
    "intimidation": ("intimidation", "intimidate", "gozdagi", "yildirma", "korkutma"),
    "investigation": ("investigation", "investigate", "arastirma", "sorusturma"),
    "medicine": ("medicine", "hekimlik"),
    "nature": ("nature", "doga"),
    "perception": ("perception", "percept", "algi", "farkindalik"),
    "performance": ("performance", "performans", "gosteri"),
    "persuasion": ("persuasion", "persuade", "ikna"),
    "religion": ("religion",),
    "sleight_of_hand": ("sleight", "yankesicilik"),
    "stealth": ("stealth", "gizlilik", "gizlenme", "saklanma"),
    "survival": ("survival",),
}
FUZZY_ABILITIES = {
    "str": ("strength",),
    "dex": ("dexterity", "ceviklik"),
    "con": ("constitution", "dayaniklilik"),
    "int": ("intelligence", "zeka"),
    "wis": ("wisdom", "bilgelik"),
    "cha": ("charisma", "karizma"),
}
# Gündelik sözler beceri sanılmasın: aşağıdakiler bulanık eşleşmeden her zaman çıkarılır.
FUZZY_STOP = frozenset(
    (
        "sonra",
        "sonday",
        "tamam",
        "evet",
        "hayir",
        "merhaba",
        "peki",
        "nedir",
        "dinle",
        "dinliyorum",
        "bakiyorum",
        "gidiyorum",
        "tarih",
        "nasil",
        "neden",
        "kardes",
        "duyuyor",
        "musun",
        "yukari",
        "asagi",
        "kapi",
        "kapiyi",
        "zorluyorum",
        "saldiriyorum",
        "konusuyorum",
        "soyluyorum",
    )
)


@lru_cache(maxsize=4096)
def phonetic(word: str) -> str:
    """İngilizce ve Türkçe yazımı ortak, kabaca fonetik bir anahtara indirger.

    Ünlüler korunur (hepsini tek sınıfa indirmek "istiyorum"u "history"ye yaklaştırır);
    yalnız STT'nin sık karıştırdığı çiftler birleştirilir: sesli/sessiz (g-k, d-t, b-p, z-s, v-w)."""
    w = re.sub(r"[^a-z]", "", word)
    w = re.sub(r"c(?=[eiy])", "s", w)  # perCeption, medICine
    for old, new in (
        ("tion", "sin"),
        ("sion", "sin"),
        ("ight", "ayt"),
        ("igh", "ay"),
        ("ph", "f"),
        ("ck", "k"),
        ("th", "t"),
        ("w", "v"),
        ("q", "k"),
        ("x", "ks"),
        ("j", "y"),
        ("c", "k"),
        ("y", "i"),
        ("g", "k"),
        ("d", "t"),
        ("b", "p"),
        ("z", "s"),
        ("v", "f"),
    ):
        w = w.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", w)  # çift harf tek


def _ratio(heard: str, target: str, need: float) -> float:
    """Benzerlik; eşiğe hiç ulaşamayacak çiftte (ucuz üst sınır) pahalı karşılaştırma yapılmaz."""
    pair = SequenceMatcher(None, heard, target)
    return pair.ratio() if pair.real_quick_ratio() >= need and pair.quick_ratio() >= need else 0.0


def _score(token: str, alias: str, strict: bool) -> float:
    """0 = eşleşmedi; aksi halde benzerlik (yüksek = iyi)."""
    if token in FUZZY_STOP or len(token) < 4 or re.search(r"[iu]yor(?:um|uz)?$", token):  # "çekiyorum" sezgi değil
        return 0.0
    target = phonetic(alias)
    need = 0.88 if (strict or len(alias) <= 5) else 0.8
    heard = {phonetic(token)}
    # Türkçe ek: "sezgiyi", "algiyi", "insightla" kök üzerinden karşılaştırılır.
    if len(token) > len(alias):
        heard |= {phonetic(token[: len(alias) + 1]), phonetic(token[: len(alias)])}
    best = max(_ratio(key, target, need) for key in heard)
    return best if best >= need else 0.0


def _fuzzy_first(phrase: str, table, strict: bool):
    tokens = phrase.split()
    # "in sight" gibi bölünmüş tanımayı da dene: ardışık iki sözcüğü birleştir.
    candidates = [(i, tok) for i, tok in enumerate(tokens)]
    candidates += [(i, tokens[i] + tokens[i + 1]) for i in range(len(tokens) - 1)]
    best = None  # (puan, -sıra, anahtar): en benzer, eşitse sözün başındaki
    for index, token in candidates:
        for key, aliases in table.items():
            score = max(_score(token, alias, strict) for alias in aliases)
            if score and (best is None or (score, -index) > best[:2]):
                best = (score, -index, key)
    return best[2] if best else None


@dataclass(frozen=True)
class RollRequest:
    """``skill`` bir SRD becerisi anahtarıdır; yoksa ``ability`` ham yetenek kontrolüdür."""

    explicit: bool
    skill: str | None = None
    ability: str | None = None

    @property
    def key(self) -> str | None:
        return self.skill or self.ability

    @property
    def resolved_ability(self) -> str | None:
        return SKILLS[self.skill][1] if self.skill else self.ability


def _first(phrase, table):
    best = None
    for key, pattern in table.items():
        match = re.search(rf"\b(?:{pattern})\b", phrase)
        if match and (best is None or match.start() < best[0]):
            best = (match.start(), key)
    return best[1] if best else None


def detect(text: str) -> RollRequest | None:
    """Oyuncu satırından zar isteğini çıkarır. Belirsiz veya ret ise None."""
    phrase = words(text)
    if not phrase or REFUSE.search(phrase) or ASK_RULE.search(phrase) or rule_question(text):
        return None
    skill = _first(phrase, SKILL_NAMES)
    ability = None if skill else _first(phrase, ABILITY_NAMES)
    cue = bool(CUE.search(phrase))
    single = len(phrase.split()) == 1
    # "Pelerinimi atıyorum ve diyorum ki": "atıyorum" tek başına zar sözü değildir. Bulanık arama yalnız zar
    # açıkça anıldığında ya da söz birkaç sözcükten ibaretken yapılır.
    near = cue and (DICE.search(phrase) or len(phrase.split()) <= 3 or _GLUED_NAME.search(phrase))
    if not skill and not ability and (near or single):
        # STT bozuk yazdıysa ("insajt zaratmak"): bulanık eşleşme; tek başına sözde daha katı.
        skill = _fuzzy_first(phrase, FUZZY_ALIASES, strict=not cue)
        ability = None if skill or not cue else _fuzzy_first(phrase, FUZZY_ABILITIES, strict=False)
    named = skill or ability
    # Tek başına beceri adı ("perception", "algı zarı") da açık istektir.
    alone = named is not None and single
    if named and (cue or alone):
        # İngilizce üç harfli kısaltmalar (str, int, con) yalnız açık zar sözüyle sayılır.
        if ability and not skill and re.fullmatch(r"str|dex|con|int|wis|cha", ability) and not CUE.search(phrase):
            return None
        return RollRequest(True, skill=skill, ability=ability)
    if re.search(r"\bzar(?:i|imi)? at\w*|\bzar istiyorum\b|\broll\b", phrase):
        # Hangi zar olduğu söylenmedi: DM seçer.
        return RollRequest(True)
    if searches(text):
        return RollRequest(False, skill="perception")
    done = QUOTING.sub("", phrase)
    for key, pattern in HINTS:
        if re.search(pattern, done):
            return RollRequest(False, skill=key)
    return None


_BARE = re.compile(
    rf"(?:(?:bir|bi|ben|simdi|hemen|tamam|hadi) )*(?:{'|'.join(SKILL_NAMES.values())})(?: (?:zar\w*|kontrol\w*|check\w*))?"
    r" (?:at(?:iyorum|ayim|acagim|mak istiyorum|abilir miyim)|yapiyorum|deniyorum)"
)


def only_roll(text: str) -> bool:
    """Söz yalnız zar isteği mi ("Perception zarı atıyorum")? O zaman DM'in zardan önce söyleyeceği bir şey yoktur."""
    return "," not in text and bool(_BARE.fullmatch(words(text)))


_ROLL_FILLER = re.compile(
    r"\b(?:bir|bi|tane|ben|simdi|hemen|tamam|hadi|lutfen|tekrar|istiyorum|istedim|miyim|miyiz|"
    r"yapayim|yapabilir|yapiyorum|acaba|mumkun|olur|mi|mu)\b"
)


def bare_skill(text: str) -> bool:
    """STT beceriyi bölse ya da zar sözünü bitiştirse bile salt istek eylem sayılmaz."""
    phrase = words(text)
    if " " in phrase and not CUE.search(phrase):
        return False
    wanted = detect(text)
    if not wanted or not wanted.explicit or not wanted.skill:
        return False
    # "İnsajt zaratmak istiyorum" → "insajt". Hedef veya eylem varsa geriye yalnız ad kalmaz.
    remainder = " ".join(_ROLL_FILLER.sub(" ", CUE.sub(" ", phrase)).split())
    name = re.search(rf"\b(?:{SKILL_NAMES[wanted.skill]})\b", phrase)
    if name and name.group() == remainder:
        return True
    # "in sight" gibi ikiye ayrılan adı da tek parça olarak karşılaştır.
    aliases = FUZZY_ALIASES[wanted.skill]
    if " " not in remainder:
        return any(_score(remainder, alias, strict=False) for alias in aliases)
    heard = phonetic(remainder.replace(" ", ""))
    return any(_ratio(heard, phonetic(alias), 0.8) >= 0.8 for alias in aliases)


def label(key: str) -> str:
    """Ekranda gösterilen ad: "Insight (Wisdom)" ya da "Strength"."""
    if key in SKILLS:
        name, ability = SKILLS[key]
        return f"{name} ({ABILITY_LABELS[ability]})"
    return ABILITY_LABELS[key]


DIFFICULTY = {"easy": 10, "medium": 15, "hard": 20}
#: Oyuncunun kendi istediği zarda DM henüz zorluk söylemedi: SRD'deki kolay (10) ile
#: orta (15) arası, masada en sık kullanılan değer.
PLAYER_DC = 12
