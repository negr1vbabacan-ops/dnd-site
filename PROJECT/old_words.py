"""Oyuncunun eski sözleri: hangisi saklanır, hangisi DM'in önüne gelir, hangisi kendiliğinden geri döner.

Kayıt yeni tablo açmaz; kaynak masanın söz kaydıdır (``GameStore.table_messages``). Seçimi kod yapar, ek model
çağrısı yoktur. Kalıcı söz (ad koyma, işaret, karar, kendini tanıtma, bir şeyi bir yere bırakma) konusu geçmese de
DM'in önünde kalır; ötekiler ancak o anki söze değerse gelir.
"""

from __future__ import annotations

import re
from collections import Counter

from memory_store import akin, terms
from reflex import words

EARLIER_LIMIT = 14
#: Konuya değen sözler bundan çok yer tutmaz; kalan yer kalıcı sözlerindir.
RELEVANT_LIMIT = 7
EARLIER_CHARS = 220
#: Bu kadar satırdan eskisi taranmaz; kalıcı sözler yine de hep taranır.
SCAN = 600

#: Fiilin kendisi konu değildir: "duvara bakıyorum" ile "suya bakıyorum" aynı şeyi anlatmaz.
_BLAND = re.compile(
    r"^(?:bak|gid|git|gel|dur|et|ed|yap|ol|var|yok|al|ver|de|di|soyl|sor|iste|bil|gor|duy|don|gec|gir|cik|ne|kim|"
    r"etraf|cevre|sagima|soluma|hadi|haydi|tamam|nere|nasil|hangi|simdi|burada|orada|kendi|sana|seni|benim|senin|onun|bunu|sunu|gibi|kadar|biraz|cok|daha)"
    r"(?:\w{0,3}(?:yor|mis|di|ti|du|tu)\w*|ecek\w*|acak\w*|\w{0,4})$"
)
_VOW = re.compile(
    r"\b(?:soz (?:ver\w*|olsun)|sozum|vaat\w*|yemin\w*|anlas(?:tik|alim|ma)\w*|karar\w*|sakla\w*|biraktim|birakiyorum|verecegim|"
    r"getirecegim|gostermeyecegim|ogrendi\w*|(?:sunu|bunu) bil)\b"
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


def topic(text: str) -> set[str]:
    """Sözün konusu: ad ve nesneler; sıradan fiiller sayılmaz."""
    return {word for word in terms(text) if not _BLAND.match(word)}


def _relevance(wanted, older) -> list[float]:
    """Her satırın soruya ne kadar değdiği. Seyrek geçen sözcük ağır basar."""
    lines = [topic(text) for _, text in older]
    hits = [{word for word in wanted if any(akin(word, other) for other in line)} for line in lines]
    seen = Counter(word for found in hits for word in found)
    return [sum(1 / seen[word] for word in found) for found in hits]


def earlier(older, query, *, limit=EARLIER_LIMIT, chars=EARLIER_CHARS) -> tuple[tuple[str, str], ...]:
    """Yakın pencereden düşmüş satırlardan DM'e gidecekler, söylenme sırasıyla.

    Önce o anki söze değenler, sonra konu geçmese de unutulmaması gerekenler."""
    older = list(older)
    recent = max(0, len(older) - SCAN)
    marks = [0 if author == "dm" else weight(text) for author, text in older]
    scores = [0.0] * recent + _relevance(topic(query), older[recent:])
    near = [i for i in range(len(older)) if scores[i]]
    near = sorted(near, key=lambda i: (-scores[i], -marks[i], -i))[: min(limit, RELEVANT_LIMIT)]
    said = {words(older[i][1]) for i in near}
    lasting = []
    for i in sorted((i for i in range(len(older)) if marks[i]), key=lambda i: (-marks[i], -i)):
        if len(near) + len(lasting) >= limit:
            break
        if words(older[i][1]) not in said:
            said.add(words(older[i][1]))
            lasting.append(i)
    return tuple((older[i][0], older[i][1][:chars]) for i in sorted((*near, *lasting)))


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
