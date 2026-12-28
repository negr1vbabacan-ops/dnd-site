"""Oyuncunun kendi geçmişi: DM oyuncuya doğru söyler, sahnedeki kişiler bilmez.

Üç iş, üçü de model çağrısı olmadan:

* ``asks``: oyuncu kendi hikâyesini mi soruyor? Adın cevabı kayıttan aynen gelir (``name_answer``); nedenin cevabı için
  ilgili cümleler DM'e verilir (``facts``).
* ``leaks``: bir kişi, kendisine hiç söylenmemiş yakını ya da adı ağzına alıyor mu ("Kardeşini arıyorsan...")?
* ``claims``: oyuncu geçmişi hakkında bir şey mi ileri sürüyor ("Son gemimde kimse yoktu")? Yalansa kişi tepki verir.

Secret metni hiçbir işte kullanılmaz; ortak masada söylenmesin diye burada hiç okunmaz.
"""

from __future__ import annotations

import re

from addressing import to_dm
from memory_store import akin
from reflex import words
from story_excerpt import public_part

_KIN = r"(?:kiz kardes|erkek kardes|kardes|abla|abi|agabey|anne|baba|dede|nine|teyze|hala|amca|dayi|oglu|ogul|kizi|esi|karisi|kocasi|usta|dost|arkadas|nisanli|sevgili|yegen|kuzen)"
_QUESTION = re.compile(
    r"\b(?:ne|neydi|nedir|neden|niye|nicin|kim|kimim|kimdi|kimi|kimin|nerede|nereden|nereye|neredeydi|neyi|nasil|hangi|kac|"
    r"m[iu]|m[iu]s[iu]n(?:[iu]z)?|m[iu]yd[iu]\w*|m[iu]y[iu]m)\b"
)
_RECORD_ASKED = re.compile(
    r"\b(?:ne|neydi|nedir|neden|niye|nicin|kim|kimim|kimdi|kimi|kimin|nerede|nereden|nereye|neredeydi|neyi|nasil|hangi|kac|"
    r"m[iu]yd[iu]\w*|hatirli\w*|biliyor mu\w*)\b"
)
_NAME_ASKED = re.compile(r"\b(?:ad|ism)(?:i|im|imi|ini|in|lari|larini)\b|\bkimdi\b|\bkim(?:di|dir)?$")
_WHY = re.compile(r"\b(?:neden|niye|nicin|ne icin)\b")
#: "arıyordum", "gelmiştim", "yola çıktım": oyuncu kendi eski işini soruyor.
_MY_VERB = re.compile(r"\b\w+(?:yordum|mistim|mustum|[dt][iu]m|yorum|yormusum)\b")
_YOUR_VERB = re.compile(r"\b\w+(?:yordun|mistin|yorsun)\b")
_LIFE = re.compile(
    r"\b(?:gecmis(?:im|imi|imde|imden)|hikaye(?:m|mi|mde|mden)|hook(?:um|umu)?|background(?:um|umu)?|bond(?:um|umu)?|"
    r"amac(?:im|imi)|hedef(?:im|imi)|memleket(?:im|imi)|koy(?:um|umu)|ailem(?:i|in)?)\b"
)
_ASKS_ME = re.compile(
    r"\bben kimim\b|\b(?:neden|niye) (?:\w+ )?(?:buradayim|geldim|yoldayim|geldik)\b|\b(?:adim|ismim) ne\w*\b"
)
#: Dünyaya bakan soru geçmiş sorusu değildir: "ne görüyorum", "neredeyim", "ne yapayım".
_NOW = re.compile(
    r"\b(?:goru|duyu|hissedi|seziyo|fark edi)\w*yorum\b|\bneredeyim\b|\bne yap(?:ayim|abilirim|acagim|malyim)\b|"
    r"\b(?:canim|esyalarim|cantam|kesem|param|altinim)\b|\bzar\w*\b"
)


def record(own: dict | None, sheet: dict | None = None) -> dict | None:
    """Oyuncunun masada kendisine okunabilecek kaydı: {"name", "lines"}. Gizli cümleler ve secret girmez."""
    if not own and not sheet:
        return None
    own = own or {}
    secret = own.get("secret")
    texts = [own.get("hook") or "", own.get("story") or ""]
    texts += [
        text
        for key, text in (own.get("traits") or {}).items()
        if key not in {"hands_off", "look"} and isinstance(text, str)
    ]
    lines = [
        sentence.strip()
        for text in texts
        for sentence in re.split(r"(?<=[.!?…])\s+|\n+", public_part(text, secret))
        if sentence.strip()
    ]
    bond = own.get("npc_bond") or {}
    about = " ".join(part for part in (bond.get("text"), bond.get("quest")) if part)
    if bond.get("npc") == "custom" and bond.get("name"):
        lines.append(f"{bond['name']}: {public_part(about, secret)}".strip(" :"))
    elif about and (told := public_part(about, secret)):
        lines.append(told)
    return {
        "name": (sheet or {}).get("name") or "",
        "bond": bond.get("name") if bond.get("npc") == "custom" else "",
        "bond_npc": bond.get("npc") if bond.get("npc") != "custom" else "",
        "lines": tuple(dict.fromkeys(lines)),
    }


def names_in(mine: dict | None) -> frozenset[str]:
    """Kaydın özel adları, düz yazımla. Cümle başındaki sıradan sözcük, başka yerde de büyük yazılmışsa addır."""
    if not mine:
        return frozenset()
    found = set()
    for line in mine["lines"]:
        for match in re.finditer(r"(?<![\w'’])([A-ZÇĞİÖŞÜ][^\W\d_]{2,})(?=(['’])?)", line):
            head = line[: match.start()].rstrip()
            if match[2] or head and head[-1] not in ".!?…:\n\"“":
                found.add(words(match[1]))
    if mine["bond"]:
        found |= {words(part) for part in re.findall(r"[^\W\d_]{3,}", mine["bond"])}
    return frozenset(found) - {"dm"}


_SEEKS = re.compile(
    r"\b(?:ari\w*|goren|gordu\w*|tani\w*|duydu\w*|bili\w*|nerede\w*|hakkinda|haber\w*|rastla\w*|gecti mi)\b"
)


def seeks(text: str, mine: dict | None) -> bool:
    """Oyuncu sahnedeki birine kendi hikâyesindeki adı mı soruyor ("Dorvan adında bir komutan arıyorum")?"""
    names = {words(name)[:6] for name in names_in(mine) if len(name) > 3}
    phrase = words(text)
    return bool(_SEEKS.search(phrase)) and any(word.startswith(name) for name in names for word in phrase.split())


def asks(text: str, mine: dict | None, *, following=False) -> bool:
    """Oyuncu kendi geçmişini DM'e mi soruyor? ``following``: bir önceki sözü de böyle bir soruydu."""
    phrase = words(text)
    if not mine or not ("?" in text or _QUESTION.search(phrase)) or not _QUESTION.search(phrase):
        return False
    if _ASKS_ME.search(phrase):
        return True
    if _NOW.search(phrase):
        return False
    # "Bu kadın kardeşime benziyor mu?" sahneye bakar; "Kardeşimin adı Mira mıydı?" kayda.
    if not _RECORD_ASKED.search(phrase):
        return False
    named = any(name in phrase.split() for name in names_in(mine))
    if re.search(rf"\b(?:benim )?{_KIN}(?:l[ae]r)?[iu]?m(?:[iu]n|[iuae]|[dt][ae]n?)?\b", phrase) or _LIFE.search(
        phrase
    ):
        return True
    if named and (_MY_VERB.search(phrase) or following and _YOUR_VERB.search(phrase) or to_dm(text)):
        return True
    return bool(
        re.search(r"\bben(?:im)?\b", phrase)
        and _WHY.search(phrase)
        and re.search(r"\w+(?:yordum|mistim|mustum)\b", phrase)
    )


def _owner(phrase: str) -> str:
    kin = re.search(rf"\b({_KIN})", phrase)
    return kin[1].split()[-1] if kin else ""


def name_answer(text: str, mine: dict) -> str | None:
    """Sorulan ad kayıtta açıkça yazıyorsa cevap cümlesi. İki yakın karışıyorsa None: cümleyi DM kurar."""
    phrase = words(text)
    if re.search(r"\b(?:adim|ismim)\b|\bben kimim\b", phrase) and mine["name"]:
        return f"Adın {mine['name']}."
    kin = _owner(phrase)
    if not kin or not _NAME_ASKED.search(phrase):
        return None
    known, found = names_in(mine), []
    for line in mine["lines"]:
        # Cümle içinde yakınlık sözüne en yakın özel ad: "kardeşim Mira", "Mira adında bir kız kardeşim".
        tokens = re.findall(r"[^\W\d_]+", line)
        plain = [words(token) for token in tokens]
        at = [i for i, word in enumerate(plain) if word.startswith(kin)]
        near = [
            (abs(i - j) + (0 if j > i else 0.5), tokens[j]) for i in at for j, word in enumerate(plain) if word in known
        ]
        if near and min(near)[0] <= 4.5:
            found.append(min(near)[1])
    if len({words(name) for name in found}) != 1:
        return None
    label = {"kardes": "Kardeşinin", "abla": "Ablanın", "abi": "Abinin", "agabey": "Ağabeyinin", "anne": "Annenin",
             "baba": "Babanın", "dede": "Dedenin", "nine": "Ninenin", "teyze": "Teyzenin", "hala": "Halanın",
             "amca": "Amcanın", "dayi": "Dayının", "usta": "Ustanın", "dost": "Dostunun", "arkadas": "Arkadaşının",
             "oglu": "Oğlunun", "ogul": "Oğlunun", "kizi": "Kızının", "esi": "Eşinin"}.get(kin)  # fmt: skip
    return f"{label} adı {found[0]}." if label else f"{found[0]}."


def facts(text: str, mine: dict, limit: int = 4) -> list[str]:
    """Soruya değen kayıt cümleleri; özel ad en ağır basar. Hiçbiri değmiyorsa boş."""
    if _ASKS_ME.search(words(text)) or _LIFE.search(words(text)):
        return list(mine["lines"][:limit])  # kayıt hook ile başlar: karakterin buradaki nedeni
    asked = [word for word in words(text).split() if len(word) > 3 and not _QUESTION.fullmatch(word)]
    known = names_in(mine)
    scored = []
    for index, line in enumerate(mine["lines"]):
        plain = words(line).split()
        score = sum((3 if word in known else 1) for word in asked if any(akin(word, other) for other in plain))
        if score:
            scored.append((-score, index, line))
    best = {index for _, index, _ in sorted(scored)[:limit]}
    if best and _WHY.search(words(text)):
        best.add(min(scored)[1] + 1)  # nedeni çoğu zaman bir sonraki cümle söyler
    return [line for index, line in enumerate(mine["lines"]) if index in best]


def plain_answer(text: str, mine: dict) -> str:
    """Model anlatamazsa kaydın kendisi okunur; yazılmamış şey için söz oyuncudadır."""
    if answer := name_answer(text, mine):
        return answer
    if found := facts(text, mine, 1)[:2]:
        return f"Karakterinin kaydında şöyle yazıyor: “{' '.join(found)}”"
    return "Masaya açık notlarında bu yazmıyor. Sen söyle, öyle kalsın."


# ------------------------------------------------------------------ kişilerin bilmediği

_YOURS = re.compile(rf"\b({_KIN})(?:l[ae]r)?[iu]?n(?:[iu]z)?(?:[iu]|[iu]n|[ae]|[dt][ae]n?|la|le)?\b")


def spoken_aloud(dialogue) -> str:
    """Oyuncuların sahnede duyulan sözleri; DM'e sorulan soru ve masa sözü duyulmuş sayılmaz."""
    return " ".join(text for author, text in dialogue if author != "dm" and not to_dm(text) and not _asks_kin(text))


def _asks_kin(text: str) -> bool:
    phrase = words(text)
    return bool(_QUESTION.search(phrase) and re.search(rf"\b{_KIN}(?:l[ae]r)?[iu]?m", phrase))


def leaks(quote: str, mine: dict | None, heard: str, public=()) -> bool:
    """Kişinin sözü, duymadığı bir yakını ya da kaydın özel adını mı anıyor? ``public``: herkesin bildiği adlar."""
    if not mine:
        return False
    phrase, known = words(quote), words(heard)
    written = words(" ".join(mine["lines"]))
    for match in _YOURS.finditer(phrase):
        kin = match[1].split()[-1]
        if kin in written and kin not in known:
            return True
    names = names_in(mine) - {words(name) for name in public}
    return any(re.search(rf"\b{re.escape(name)}", phrase) and name not in known for name in names)


_QUOTE = re.compile(r'“([^”]+)”|"([^"]+)"')


def quotes(text: str) -> list[str]:
    return [match[1] or match[2] for match in _QUOTE.finditer(text)]


def without_leaks(text: str, leaking) -> str:
    """Tırnak içinden yalnız sızan cümleyi atar; söz tümüyle sızıntıysa boş döner."""

    def trim(match):
        said = match[1] or match[2]
        kept = " ".join(part for part in re.split(r"(?<=[.!?…])\s+", said) if not leaking(part))
        return f"“{kept}”" if kept else ""

    if all(leaking(part) for said in quotes(text) for part in re.split(r"(?<=[.!?…])\s+", said)):
        return ""
    return " ".join(_QUOTE.sub(trim, text).split())


# ------------------------------------------------------------------ geçmiş hakkında söylenen

_PAST = re.compile(
    r"\b\w+(?:mistim|mustum|yordum|mistik|yorduk)\b|\b(?:yoktu|vardi|kurtuldu|kurtulmustu|oldu(?:ler)?|olmustu|battim?|yandi|kaldi|"
    r"kacti(?:m|k)?|hic \w+(?:madim|medim))\b"
)
_MY_PAST = re.compile(
    r"\b(?:son|eski|onceki|ilk|gecen) \w+(?:[iu]m|[iu]mde|[iu]mden|[iu]mle)\b|"
    rf"\b(?:gemim|evim|koyum|birligim|adamlarim|murettebatim|bolugum|kervanim|{_KIN}[iu]?m)\w*\b|\b(?:eskiden|gecmiste|bir zamanlar)\b|"
    r"\bben (?:\w+ ){0,3}\w+(?:mistim|mustum|yordum)\b"
)


def claims(text: str, before=()) -> bool:
    """Oyuncu geçmişine dair bir şey ileri sürüyor mu? ``before``: oyuncunun bir önceki sözleri; iddia sürebilir."""
    # "Biliyor musun? Son gemimde kimse yoktu.": soru cümlesi iddiayı gizlemez.
    text = " ".join(part for part in re.split(r"(?<=[.!?…])\s+", text) if "?" not in part)
    phrase = words(text)
    if not _PAST.search(phrase) or re.search(r"\w+yo(?:rum|ruz)\b", phrase):
        return False
    if _MY_PAST.search(phrase):
        return True
    return len(phrase.split()) <= 5 and any(claims(line) for line in before)
