"""Oyuncunun uzun hikâyesinden DM'e bu tur giden parça.

İki iş yapar, ikisi de model çağrısı olmadan:

* **Ortak sahnede gizli kalan cümle gitmez.** Köşeli parantez içi, sır ya da itiraf kokan cümle ve
  secret alanıyla aynı şeyi anlatan cümle, komşu cümleleriyle birlikte çıkarılır. DM'in görmediği
  metin ağzından kaçamaz; bu yüzden modele "söyleme" demek yerine metin hiç verilmez.
* **Sınır aynı kalır, hikâyenin tamamı aday olur.** Hikâye sınırı aşarsa ilk 900 karakter yerine
  başı, sonu ve o an konuşulanla ilgili cümleler seçilir.

Kural tabanlıdır: hiçbir işaret taşımayan bir sırrı tanıyamaz ("Ustamın yüzüğü bende.").
"""

from __future__ import annotations

import re

from reflex import words

_SENTENCE = re.compile(r"[^.!?…\n]+(?:[.!?…]+[\"”’')\]]*)?")
_BRACKETS = re.compile(r"\[[^\]]*(?:\]|$)")
#: ``reflex.words`` çıktısında aranır (küçük harf, Türkçe işaretsiz).
_HIDDEN = re.compile(
    r"\b(?:sir|sirri\w*|sirrim\w*|sirlar\w*|gizli\w*|gizle\w*|gizliyor\w*|sakla(?:d|r|m|y)\w*|sakliyor\w*|itiraf\w*|casus\w*|"
    r"soyleyem\w*|soylemed\w*|anlatmad\w*|anlatam\w*|"
    r"kimseye (?:hic )?(?:soyl|anlat|bahset|ac)\w*|kimse (?:bil|duy|ogren|gorme|anlama)\w*|kimsenin (?:bil|haber)\w*|bilen yok|haberi yok|"
    r"(?:arkadas|yoldas|yol arkadas)\w* bilm\w*|gercek (?:adi|kimli)\w*|"
    r"ihanet et\w*|yalan soyle\w*|sucum\w*|suclu\w*|"
    r"(?:oldur|cal|zehirle|ele ver)(?:dum|dim|tim|mistim|mustum)|yaktim)\b"
)
#: Yalnız kendi cümlesini saklar: "Aslında bir prensim." Sık bir dolgu sözü olduğu için komşularına dokunmaz.
_TURN = re.compile(r"\baslinda\b")
_STOP = frozenset(
    "icin gibi kadar sonra once zaman daha bana beni benim bizi bizim onun onlar olan olarak oldu vardi yoktu "
    "cunku ancak fakat butun hicbir bunu buna simdi hala yine artik birlikte".split()
)
_STEM = 4
_GAP = " … "


def stems(text: str) -> set[str]:
    """Türkçe eki yok sayan kaba konu kökleri."""
    return {word[:_STEM] for word in words(text).split() if len(word) >= 4 and word not in _STOP}


def _sentences(text: str) -> list[str]:
    return [part for match in _SENTENCE.finditer(text) if words(part := match.group().strip())]


def public_part(text: str, secret: str | None = None) -> str:
    """Ortak sahnede DM'e gidebilecek cümleler; satır düzeni tek boşluğa iner."""
    kept, hidden = [], set()
    parts = _sentences(_BRACKETS.sub(" ", text))
    themes = [stems(note) for note in (secret or "", *_BRACKETS.findall(text))]
    for index, part in enumerate(parts):
        if _HIDDEN.search(words(part)):
            hidden |= {index - 1, index, index + 1}
            themes.append(stems(part))
        elif _TURN.search(words(part)):
            hidden.add(index)
            themes.append(stems(part))
    for index, part in enumerate(parts):
        if index in hidden:
            continue
        topic = stems(part)
        if any(len(topic & theme) >= min(2, len(theme)) for theme in themes if theme):
            continue
        kept.append(part)
    return " ".join(kept)


def excerpt(text: str, limit: int, focus: str = "") -> str:
    """``limit`` karakteri aşmayan parça. Kısa hikâye olduğu gibi döner."""
    if len(text) <= limit:
        return text
    parts = _sentences(text)
    wanted = stems(focus)
    last = len(parts) - 1
    # Baş ve son her zaman önce gelir; kalan yeri konuşulanla ilgisi, sonra sona yakınlığı doldurur.
    order = sorted(
        range(len(parts)),
        key=lambda i: (i not in (0, last), -len(stems(parts[i]) & wanted), i != last - 1, i != 1, -i),
    )
    chosen: list[int] = []
    for index in order:
        trial = _join(parts, sorted([*chosen, index]))
        if len(trial) <= limit:
            chosen.append(index)
    if not chosen:
        return text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return _join(parts, sorted(chosen))


def _join(parts: list[str], picked: list[int]) -> str:
    text = parts[picked[0]]
    for before, index in zip(picked, picked[1:]):
        text += (" " if index == before + 1 else _GAP) + parts[index]
    return text
