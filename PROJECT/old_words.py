"""Masanın eski sözleri: hangisi saklanır, hangisi DM'in önüne gelir, hangisi kendiliğinden geri döner.

Kayıt yeni tablo açmaz; kaynak masanın söz kaydıdır (``GameStore.table_messages``). Seçimi kod yapar, ek model
çağrısı yoktur. Kalıcı söz (ad koyma, işaret, karar, kendini tanıtma, bir şeyi bir yere bırakma) konusu geçmese de
DM'in önünde kalır; ötekiler ancak o anki söze değerse gelir. DM'in kendi anlattığı da aynı yoldan geçer: uzun anlatım
cümlelerine ayrılır, ilk kez söylenen ad, sayı, borç, vaat ve yer saklanır (``told_weights``). Oyuncunun DM'den kalıcı
isteği ("bundan sonra kısa anlat") hiç düşmez (``wishes``).
"""

from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from memory_store import akin, terms
from reflex import words

EARLIER_LIMIT = 14
#: Konuya değen sözler bundan çok yer tutmaz; kalan yer kalıcı sözlerindir.
RELEVANT_LIMIT = 7
EARLIER_CHARS = 220
#: DM'in kendi anlattıklarından konu geçmese de önünde kalan cümle sayısı.
TOLD_LIMIT = 14
#: Bu kadar parçadan eskisi taranmaz; kalıcı sözler yine de hep taranır.
SCAN = 4000
#: Yalnız herkesin adı geçtiği için değen, başka ağırlığı olmayan DM cümlesi yer tutmaz.
FAINT = 0.15

#: Fiilin kendisi konu değildir: "duvara bakıyorum" ile "suya bakıyorum" aynı şeyi anlatmaz.
_BLAND = re.compile(
    r"^(?:bak|gid|git|gel|dur|et|ed|yap|ol|var|yok|al|ver|de|di|soyl|sor|iste|bil|gor|duy|don|gec|gir|cik|ne|kim|"
    r"etraf|cevre|sagima|soluma|hadi|haydi|tamam|nere|nasil|hangi|simdi|burada|orada|kendi|sana|seni|benim|senin|onun|bunu|sunu|gibi|kadar|biraz|cok|daha)"
    r"(?:\w{0,3}(?:yor|mis|di|ti|du|tu)\w*|ecek\w*|acak\w*|\w{0,4})$"
)
_VOW = re.compile(
    r"\b(?:soz (?:ver\w*|olsun)|sozum|vaat\w*|yemin\w*|anlas(?:tik|alim|ma)\w*|karar\w*|sakla\w*|biraktim|birakiyorum|verecegim|"
    r"\w{2,}[ae]c[ae]giz|getirecegim|gostermeyecegim|ogrendi\w*|(?:sunu|bunu) bil)\b"
)
_NAMING = re.compile(r"\b(?:adini|ismini)\b(?: \w+){0,2} (?:ver|koy|tak)\w*|\b(?:adim|ismim|adi|ismi|lakabim|lakabi)\b")
_RULE = re.compile(r"\b(?:bundan sonra|bundan boyle|her zaman|hicbir zaman|asla|parola\w*|isaretimiz|sifremiz)\b")
_SELF = re.compile(
    r"\b(?:kardes|abla|abi|agabey|anne|baba|dede|nine|teyze|amca|dayi|hala|usta|koy|memleket|oglu|kiz|es|dost)"
    r"[iu]?m(?:[iuae]\w{0,2}|d[ae]n?)?\b|\bben (?:\w+ ){0,4}(?!\w*yor)\w{3,}(?:[iu]m|degilim)\b"
)
_CHOICE = re.compile(r"\b\w{2,}(?:al|el)[iu]m\b|\b(?:onun|bunun|\w+) yerine\b|\bkullanmi?yoruz\b")
_KEPT = re.compile(
    r"\b(?:cebim|cantam|heybem|kemerim|koynum)[ae]\b|\b(?:sakl(?:iyor|adi)|gomuyor|gomdu|bagli?yor|bagladi|koydu|biraktim|birakiyor)\w*\b"
)
_HUSHED = re.compile(r"\b(?:fisil\w*|kulagina|sessizce|kimse duymadan|alcak sesle|gizlice)\b")


#: Geniş zaman huy, korku ve ilke anlatır: "ateşten korkarım", "o hana gitmem".
_HABIT = re.compile(r"\b\w{2,}(?:[aeiu]r[iu]m|(?<!yor)m[ae]m)\b")
#: Bir şeyin eline geçmesi ya da elinden çıkması.
_CHANGED_HANDS = re.compile(
    r"\b(?:\w*(?:at|dok|kaybet|sikistir|bul|cal|yak|kir|topla)[dt][iu](?:m|k)|(?:ver|al|sat)di[mk]|veriyoruz|veriyorum)\b"
)
#: Bundan ağır söz kendiliğinden geri dönebilir; hafifi yalnız boş yer kalırsa DM'in önünde durur.
RETURNS = 2


def weight(text: str) -> int:
    """Söz ne kadar kalıcı? 3 ad, ilke, kimlik; 2 karar, eşya, huy; 1 dolu bir cümle; 0 sıradan. Soru iz bırakmaz."""
    phrase = words(text)
    if "?" in text:
        return 0
    if _NAMING.search(phrase) or _RULE.search(phrase) or _SELF.search(phrase):
        return 3
    subject = topic(text)
    lasting = any(rule.search(phrase) for rule in (_VOW, _KEPT, _HABIT, _CHANGED_HANDS))
    if lasting or _CHOICE.search(phrase) and len(subject) >= 2:
        return 2 if subject else 0
    return int(len(phrase.split()) >= 4 and len(subject) >= 2)


def names_said(dialogue) -> frozenset[str]:
    """Masada anılan adlar. Konuşma tanıma adı küçük harfle yazabilir: ad koyan sözün her sözcüğü sayılır."""
    found = set()
    for author, text in dialogue:
        naming = author != "dm" and weight(text) == 3
        found |= {words(raw) for raw in re.findall(r"[^\W\d_]+", text) if len(raw) > 2 and (naming or raw[0].isupper())}
    return frozenset(found)


@lru_cache(maxsize=8192)
def topic(text: str) -> frozenset[str]:
    """Sözün konusu: ad ve nesneler; sıradan fiiller sayılmaz."""
    return frozenset(word for word in terms(text) if not _BLAND.match(word))


# ------------------------------------------------------------------ DM'in kendi anlattıkları

_QUOTED = re.compile(r'["“][^"“”]*["”]')
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
#: Cümle başı büyük harfi ad değildir; kesme işareti alan sözcük her yerde addır.
_NAME = re.compile(r"(?<![.!?…\"“] )(?<![\"“])(?<!^)\b([A-ZÇĞİÖŞÜ][^\W\d_]{2,})|\b([A-ZÇĞİÖŞÜ][^\W\d_]{2,})(?=['’])")
_NUMBER = re.compile(
    r"\b(?:iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|otuz|kirk|elli|altmis|yetmis|seksen|doksan|yuz|bin)\b|\d"
)
_BOUND = re.compile(
    r"\b(?:borc\w*|soz ver\w*|yemin\w*|anlas\w*|yasak\w*|parola\w*|sifre\w*|ihanet\w*|oldurdu\w*|calindi|kayboldu|kayip|"
    r"safak\w*|yarin|gece yarisi\w*|\w{2,}[ae]c[ae]g(?:im|iz)|\w{2,}[ae]cek(?:ler)?)\b"
)
_KIN = re.compile(
    r"\b(?:kardes|abla|agabey|anne|baba|dede|ogl|ogul|kiz|kari|koca|usta|efendi|sahip|sahib|reis)(?:i|u|si|su|im|um|n?in)\w*\b"
)
_PLACED = re.compile(
    r"\b(?:var|yazili|yaziyor|kazin\w*|sakli|gomulu|asili|duruyor|kilitli|muhurlu|bagli|denir|deniyor|diyorlar|adinda|adli)\b"
)


@lru_cache(maxsize=4096)
def sentences(text: str) -> tuple[str, ...]:
    """DM satırının tek başına okunabilen parçaları. Tırnaklı söz, kimin söylediğini belli eden cümleyle birlikte kalır."""
    found, at = [], 0
    for quote in _QUOTED.finditer(text):
        before = [part for part in _SENTENCE.split(text[at : quote.start()].strip()) if part]
        lead = before.pop() if before else ""
        found += before
        head = f"{lead[-90:]} " if lead else ""
        inner, room = [], ""
        for part in _SENTENCE.split(quote.group()[1:-1].strip()):  # uzun konuşma da kesilmeden bölünür
            if room and len(head) + len(room) + len(part) > EARLIER_CHARS:
                inner.append(room)
                room = part
            else:
                room = f"{room} {part}".strip()
        found += [f'{head}"{said}"' for said in (*inner, room) if said]
        at = quote.end()
    found += [part for part in _SENTENCE.split(text[at:].strip()) if part]
    return tuple(part for part in found if re.search(r"\w", part))


def told_weights(told) -> list[int]:
    """DM cümlelerinin ağırlığı. Adı ilk kez söyleyen cümle ağır basar; soru ve sıradan betim iz bırakmaz."""
    seen, found = set(), []
    for text in told:
        names = {words(a or b) for a, b in _NAME.findall(text)}
        fresh = {name for name in names if not any(akin(name, other) for other in seen)}
        seen |= fresh
        phrase = words(text)
        said = _QUOTED.search(text)
        if text.rstrip("\"”' ").endswith("?"):
            found.append(0)
            continue
        found.append(
            2 * bool(fresh)
            + bool(_NUMBER.search(phrase)) * (2 if said else 1)
            + 2 * bool(said and _BOUND.search(words(said.group())))
            + bool(_KIN.search(phrase))
            + bool(_PLACED.search(phrase))
        )
    return found


def retold(told, query, limit=3) -> tuple[str, ...]:
    """Oyuncu eskiden anlatılan bir şeyi soruyorsa DM'in o konudaki kendi cümleleri, en çok değenden başlayarak."""
    parts = [("dm", part) for text in told for part in sentences(text)][-SCAN:]
    scores, marks = _relevance(topic(query), parts), told_weights([text for _, text in parts])
    best = sorted((i for i, score in enumerate(scores) if score >= FAINT), key=lambda i: (-scores[i], -marks[i], -i))
    return tuple(dict.fromkeys(parts[i][1][:EARLIER_CHARS] for i in best))[:limit]


#: "Loncamız" ile "loncanız" aynı yerdir: iyelik eki konu sayılmaz.
_OURS = re.compile(r"(?<=\w{4})(?:[iu]?[mn][iu]z)(?:[iu]n|[iuae]|[dt][ae]n?)?$")
#: "Planımız neydi?", "ne karar vermiştik?": sorulan, verilmiş karardır.
_PLAN = re.compile(r"\b(?:plan|karar)\w*\b")


def _relevance(wanted, older) -> list[float]:
    """Her satırın soruya ne kadar değdiği. Seyrek geçen sözcük ağır basar."""
    bare = {word: _OURS.sub("", word) for word in wanted}
    planned = {word for word in wanted if _PLAN.match(word)}
    hits = []
    for author, text in older:
        line = topic(text)
        found = {word for word in wanted if any(akin(word, other) for other in line)}
        found |= {
            word for word, root in bare.items() if root != word and any(_OURS.sub("", other) == root for other in line)
        }
        if planned and author != "dm" and _VOW.search(words(text)):
            found |= planned
        hits.append(found)
    seen = Counter(word for found in hits for word in found)
    return [sum(1 / seen[word] for word in found) for found in hits]


def earlier(
    older, query, *, limit=EARLIER_LIMIT, chars=EARLIER_CHARS, told=0, named=None
) -> tuple[tuple[str, str], ...]:
    """Yakın pencereden düşmüş satırlardan DM'e gidecekler, söylenme sırasıyla.

    Önce o anki söze değenler, sonra konu geçmese de unutulmaması gerekenler. DM satırı cümle cümle seçilir.
    ``told``: DM'in kendi anlattıklarına ayrılan ek yer; ``named``: kişi adları da duran söz (DM cümlesi bununla aranır)."""
    lines = []
    for author, text in older:
        lines += [("dm", part) for part in sentences(text)] if author == "dm" else [(author, text)]
    spoken = [i for i, (author, _) in enumerate(lines) if author == "dm"]
    marks = [0 if author == "dm" else weight(text) for author, text in lines]
    for i, mark in zip(spoken, told_weights([lines[i][1] for i in spoken])):
        marks[i] = min(mark, 3)  # oyuncunun kendi sözüyle aynı ölçek
    recent = max(0, len(lines) - SCAN)
    scores = [0.0] * recent + _relevance(topic(query), lines[recent:])
    if named and named != query:
        for i, score in enumerate(_relevance(topic(named), lines[recent:]), recent):
            scores[i] = score if lines[i][0] == "dm" else scores[i]
    near = [i for i in range(len(lines)) if scores[i] and (lines[i][0] != "dm" or marks[i] or scores[i] >= FAINT)]
    near = sorted(near, key=lambda i: (-scores[i], -marks[i], -i))[: min(limit, RELEVANT_LIMIT)]
    said = {words(lines[i][1]) for i in near}

    def lasting(room, mine):
        kept = []
        for i in sorted((i for i in range(len(lines)) if marks[i] and mine(i)), key=lambda i: (-marks[i], -i)):
            if len(kept) >= room:
                break
            if words(lines[i][1]) not in said:
                said.add(words(lines[i][1]))
                kept.append(i)
        return kept

    if told:
        kept = lasting(limit - len(near), lambda i: lines[i][0] != "dm") + lasting(told, lambda i: lines[i][0] == "dm")
    else:
        kept = lasting(limit - len(near), lambda i: True)
    return tuple((lines[i][0], lines[i][1][:chars]) for i in sorted((*near, *kept)))


# ------------------------------------------------------------------ DM'den kalıcı istek

_ABOUT = re.compile(
    r"\b(?:anlat|betim|cumle|konus|oyun|hikaye|sahne|dovus|savas|npc|karakter|espri|saka|korku|kan|siddet|soru|secenek|"
    r"tavsiye|ogut|hitap|seslen|dm)\w*\b"
)
_LASTING = re.compile(r"\b(?:bundan (?:sonra|boyle)|artik|hep|her zaman|her seferinde|hic|asla|bir daha|surekli)\b")
_WANT = re.compile(
    r"\b(?:olmasin|olsun|istemiyor\w*|istiyor\w*|ister(?:im|iz)|lutfen|sevm\w+|seviyor\w*|kork\w+|rahatsiz\w*|"
    r"daha (?:az|cok|kisa|uzun|yavas|hizli|detayli|ayrintili|ciddi|komik|sade)|(?:anlat|konus|sor|uzat|soyle|tekrarla|betimle|ver)m[ae]\w{0,4})\b"
)
_CALL_ME = re.compile(r"\bbana (?:\w+ ){1,3}(?:de|diye (?:seslen|hitap et)\w*|dersin|diyebilirsin)$")
#: O ana ait istek ya da oyunun kuralı: zarı ve sonucu istek değiştirmez.
_NOT_WISH = re.compile(r"\b(?:zar|hp|hasar|level|altin|dc|ac|geri al|kazan|oldur)\w*\b")
WISH_LIMIT, WISH_CHARS = 8, 140


def wishes(said) -> tuple[str, ...]:
    """Oyuncuların DM'den kalıcı istekleri, söylenme sırasıyla. ``said``: masa dışı ya da DM'e seslenen sözler."""
    found = []
    for text in said:
        phrase = words(text)
        if "?" in text or _NOT_WISH.search(phrase):
            continue
        asked = _ABOUT.search(phrase) and (_LASTING.search(phrase) or _WANT.search(phrase))
        if asked or _CALL_ME.search(phrase):
            found.append(text[:WISH_CHARS])
    return tuple(reversed(list(dict.fromkeys(reversed(found)))))[-WISH_LIMIT:]


#: Eski söz oyuncunun on beşinci sözünden başlayarak sekiz sözde bir geri döner; geçmişe dokunuşun
#: (``backstory.due``: 3, 11, 19...) sırasına denk gelmez.
FIRST_RETURN, RETURN_EVERY = 15, 8


def returns_now(count: int) -> bool:
    return count >= FIRST_RETURN and (count - FIRST_RETURN) % RETURN_EVERY == 0


def returning(older, later, count: int) -> tuple[str, str] | None:
    """Kendiliğinden geri dönecek eski söz: (oyuncu, söz). ``later``: DM'in o günden beri anlattıkları.

    DM'in zaten yeniden andığı söz seçilmez. Fısıldanan söz masaya geri dönmez."""
    if not returns_now(count):
        return None
    found = []
    for index, (author, text) in enumerate(older):
        mark = 0 if author == "dm" or _HUSHED.search(words(text)) else weight(text)
        subject = topic(text)
        if mark < RETURNS or not subject:
            continue
        # Sözün hemen ardından gelen cevap onu zaten anar; sayılan, sonradan anılmasıdır.
        told = [line for at, line in later if at > index + 1]
        if any(akin(word, other) for word in subject for line in told for other in topic(line)):
            continue
        found.append((-mark, index, author, text[:EARLIER_CHARS]))
    found.sort()
    return found[(count - FIRST_RETURN) // RETURN_EVERY % len(found)][2:] if found else None


# ------------------------------------------------------------------ hamlenin kendisi

#: Hiçbir şey olmadığını anlatan jest cümlesi.
_SHRUG = re.compile(
    r"\b(?:sessizlik|sessiz\w*|basini (?:\w+ )?salli\w*|omuz\w* (?:silk|oynat)\w*|"
    r"(?:bak|suz|bekli|izli|duraksi|kipirdami|gulumsu|ic cek)\w*yor\w*|"
    r"(?:isine|kendi isine|sana) (?:\w+ )?donuyor|goz ucuyla|kas\w* (?:kaldir|cat)\w*|goz kirp\w*)\b"
)
_ODD = re.compile(
    r"\b(?:gibi (?:kullan|tut|salla|savur)\w*|niyetine|kullanarak|yerine (?:kullan|koy|tak|sok|tut)\w*|"
    r"takli[td]\w*|(?:numarasi|rolu) yap\w*|gibi yap\w*|sus(?:u|unu) ver\w*)\b"
)


def objects(action: str) -> list[str]:
    """Hamlede geçen ad ve nesneler, söylendiği yazımla. Çekimli fiil (kendi hamlesi) sayılmaz."""
    from turkish_speech import MINE

    found = []
    for raw in re.findall(r"[^\W\d_]+", action):
        plain = words(raw)
        if len(plain) > 3 and plain in topic(raw) and not MINE.fullmatch(plain) and not re.search(r"(?:ip|up)$", plain):
            found.append(raw)
    return list(dict.fromkeys(found))[:5]


def odd(action: str) -> bool:
    """Sıra dışı hamle: bir şeyi başka iş için kullanmak ya da üç ayrı şeyi bir araya getirmek."""
    return bool(_ODD.search(words(action))) or len(objects(action)) >= 3


def passes_over(action: str, text: str) -> bool:
    """Cevap hamleyi geçiştiriyor mu: söylenen hiçbir şeye değmeyen, yalnız jest ya da sessizlik."""
    things = {words(thing) for thing in objects(action)}
    if not things or re.search(r'["“”]', text):
        return False
    if any(akin(thing, word) for thing in things for word in words(text).split()):
        return False
    parts = [part for part in re.split(r"(?<=[.!?…;])\s+", text) if part.strip()]
    return bool(parts) and all(_SHRUG.search(words(part)) for part in parts)
