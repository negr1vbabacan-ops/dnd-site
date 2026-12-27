"""Olay örgüsü: şu an ne oluyor, kim ne istiyor, kimse karışmazsa ne olur?

Metinler ``WORLDS/vaelthar/PLOT.json`` içindedir. Kişi adları açılış kaydından gelir (``{guard}``, ``{companion}``).
``found`` yalnız tutan, ``missed`` yalnız tutmayan Perception zarından sonra oyuncuya söylenir.

Buradaki her karar koddadır, ek model çağrısı yoktur:

* ``pieces``: oyuncunun sözündeki ayrı sorular ("sen kimsin", "burada neler oluyor").
* ``completed``: "neler oluyor" sorusu cevapsız kaldıysa cevabı kayıttan tamamlar.
* ``BEAT_EVERY``: oyuncular konuşur ya da gezerken sahnenin kendi kendine ilerleme aralığı (``adventure.drift``).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from openings import opening_for, opening_id, person_name
from player_intent import entity_mentions
from reflex import words
from turkish_speech import ASKING

ROLES = ("guard", "companion", "worker")
#: Tek kişilik masada bu kadar söz hamlesiz geçince sahne bir adım ilerler; her ek oyuncu için iki söz daha.
BEAT_EVERY = 4


def beat_every(seats: int) -> int:
    return BEAT_EVERY + 2 * max(0, seats - 1)


@lru_cache(maxsize=1)
def load_plots() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "PLOT.json"
    return json.loads(path.read_text(encoding="utf-8"))


def plot_for(scene) -> dict:
    """Açılışın gidişatı, kişi adları yerine konmuş hâliyle."""
    opening = opening_for(scene)
    names = {role: person_name(opening, opening[role]) for role in ROLES}

    def named(value):
        if isinstance(value, str):
            for role, name in names.items():
                value = value.replace("{" + role + "}", name)
            return value
        if isinstance(value, dict):
            return {key: named(part) for key, part in value.items()}
        return [named(part) for part in value]

    return named(load_plots()[opening_id(scene)])


# ------------------------------------------------------------------ sorunun parçaları

#: "Burada neler oluyor": olay soruluyor; cevap durumun kendisidir.
HAPPENING = re.compile(r"\bne(?:ler)? (?:oluyor|olup bitiyor|donuyor)\b|\bolan biten\w*")
_KINDS = (
    ("sen kimsin", re.compile(r"\b(?:kimsin(?:iz)?|ad(?:in|iniz) (?:ne|nedir)|ismin(?:iz)? (?:ne|nedir))\b")),
    ("burada neler oluyor", HAPPENING),
    ("neredeyiz", re.compile(r"\b(?:neredeyi[mz]|nerdeyi[mz]|burasi neresi)\b")),
    ("ne istiyorsun", re.compile(r"\bne ist(?:iyorsun\w*|ersin\w*)\b")),
    ("ne yapıyorsun", re.compile(r"\bne yap(?:iyorsun\w*|iyordun\w*)\b")),
)


def pieces(text: str) -> list[str]:
    """Sözdeki ayrı sorular; tek soru varsa boş. Mikrofon noktalama yazmayabilir: bilinen sorular ayrıca aranır."""
    asked = [part.strip() for part in re.split(r"(?<=[.!?…])\s+", text)]
    asked = [part for part in asked if "?" in part or ASKING.search(words(part))]
    known = [name for name, pattern in _KINDS if pattern.search(words(text))]
    found = asked if len(asked) >= len(known) else known
    return found if len(found) > 1 else []


def asks_happening(text: str) -> bool:
    return bool(HAPPENING.search(words(text)))


def _stems(text: str) -> set[str]:
    return {word[:4] for word in words(text).split() if len(word) > 3}


def completed(text: str, action: str, scene, speaker=None, *, now: str | None = None, heard=()) -> str:
    """ "Neler oluyor" sorulduysa ve cevap olayı anlatmıyorsa kayıttaki tek cümle eklenir; yoksa metin aynen döner.

    ``speaker``: soruyu cevaplayan kişi; yoksa DM söyler. ``now``: açılış kapandıysa bulunulan yerin derdi."""
    if not asks_happening(action):
        return text
    plot, opening = plot_for(scene), opening_for(scene)
    role = next((role for role in ROLES if speaker is not None and opening[role] == speaker.id), None)
    if now is None and speaker is not None and role is None:
        return text  # kartında bu olaya dair söz yazılmamış kişi kendi bildiğiyle kalır
    line = now or (plot["says"][role] if role else plot["now"])
    if len(_stems(text) & _stems(f"{line} {now or plot['now']}")) >= 3:
        return text
    if any(words(line) in words(old) for old in heard):
        return text  # aynı cümle az önce söylendi
    return f"{text} {speaker.name} ekliyor: “{line}”" if speaker is not None else f"{text} {line}"


# ------------------------------------------------------------------ düzeltme, kararsızlık, durulan yer

_DENIES = re.compile(r"\bdegil$")


def corrects(text: str, entities=()) -> bool:
    """Kimseye seslenmeyen kısa düzeltme: "Eski bakım geçidinden değil." Kişi değil, DM karşılık verir."""
    phrase = words(text)
    return bool(
        "?" not in text
        and _DENIES.search(phrase)
        and 1 < len(phrase.split()) <= 6
        and not entity_mentions(text, tuple(entities))
    )


#: "Gideyim mi?", "Kapıyı açayım mı?"
UNSURE = re.compile(r"^(?:\w+ ){0,4}\w{2,}(?:[ae]yim|[ae]lim) m[iu]\b")


def unsure(text: str) -> bool:
    """Oyuncu kendi hamlesini DM'e soruyor."""
    return bool(UNSURE.search(words(text)))


def weighs(text: str, action: str) -> bool:
    """Cevap, sorulan hamleden ya da kararın oyuncuda olduğundan söz ediyor mu?"""
    verb = UNSURE.search(words(action)).group().split()[-2]
    root = re.sub(r"(?:[ae]yim|[ae]lim)$", "", verb).rstrip("y")
    roots = {root, root[:-1] + "t"} if root.endswith("d") else {root}
    return any(re.search(rf"\b{re.escape(part)}", words(text)) for part in roots) or bool(
        re.search(r"\b(?:karar|sana kalmis|sen bilirsin|istersen)\b", words(text))
    )


_WENT = re.compile(
    r"\b(?:gid|git|gir|in|cik|yuru|ilerle|yaklas|dal|saklan|don)\w*(?:yorum|yoruz|[dt][iu]m|[dt][iu]k)\b|"
    r"\b(?:gitmek|girmek|inmek|cikmak|ilerlemek|yaklasmak|donmek|saklanmak) ist(?:iyorum|iyoruz)\b"
)
_STAYS = re.compile(r"\b(?:gitm|girm|inm|cikm|donm)[iu]yor(?:um|uz)\b")


def last_way(lines) -> str | None:
    """Oyuncunun son sözlerinde en son nereye gittiği (kendi sözüyle). "İnmiyorum" tek başına gitmek değildir."""
    for line in reversed(tuple(lines)):
        if _WENT.search(_STAYS.sub(" ", words(line))):
            return line
    return None


# ------------------------------------------------------------------ Perception'ın bulduğu

_VERDICT = re.compile(
    r"\b(?:yok|yoktu|degil|hic\w*|kimse\w*|yalnizca|yalniz|sadece|canavar\w*|yaratik\w*|yaratig\w*|dusman\w*|tuzak\w*|tuzag\w*|var)\b"
)


def search_only(text: str) -> str:
    """Zar atılmadan önce aranan şeyin varlığını ya da yokluğunu söyleyen cümleleri atar."""
    parts = re.split(r"(?<=[.!?…])\s+(?![^“”]*”)", text)
    kept = " ".join(part for part in parts if not _VERDICT.search(words(part)))
    return kept if len(kept.split()) > 2 else "Bir şey kıpırdıyor. Rüzgâr mı, başka bir şey mi, gerisi zarında."


NOBODY = "Görünenlerden başka saklanan kimse yok; ne bir yaratık ne bir gözcü."


def search_result(scene, success: bool, *, opening: bool, told=()) -> dict:
    """ "Etrafta canavar var mı" zarının sonucu: tutan gerçeği, tutmayan emin ama eksik bir kanaati öğrenir."""
    if not opening:
        return {"gercek": NOBODY} if success else {}
    plot = plot_for(scene)
    if not success:
        return {"inanc": plot["missed"]}
    known = _stems(plot["found"])
    seen = any(len(known & _stems(line)) >= 0.6 * len(known) for line in told)
    return {"gercek": NOBODY if seen else plot["found"]}
