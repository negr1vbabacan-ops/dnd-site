"""Hayal gücü ekranı olmayan açılışta masa başka yere geçince ekrandaki resim de değişir.

Resmi DM'in anlatımı değiştirir, oyuncunun sözü tek başına yetmez: "dama çıkıyorum" sözünden sonra DM kapıyı
kilitli bulursa resim yerinde kalır. DM masayı kendisi de götürebilir ("mahzene iniyorsunuz"). Kareler önceden
hazır dosyalardır (``elsewhere.TERRAINS``); emin olunamazsa sahnenin kendi resmi durur. Hiçbir şey kaydedilmez:
durum her seferinde oyuncunun okuduğu satırlardan çıkar, bu yüzden duymadığı bir yere geçiş ona görünmez.
"""

import json
import re
from functools import lru_cache

from elsewhere import TERRAINS, going
from player_intent import resolve
from reflex import words
from vision import BACK, MOVE, NOT_ACTING, QUOTED

#: DM'in masayı götüren sözü: "iniyorsunuz", "vardınız", "çıkıyorsun".
TAKES = re.compile(
    r"\b(?:gir|in|cik|var|ulas|gec|dal|tirman|atl|sigin|sap|suzul|don|gel)(?:[iu]?yorsun(?:uz)?|[dt][iu]n(?:[iu]z)?)\b"
)
#: "Mahzenin içine", "damın üstüne": varılan yer eki bir sonraki sözcüktedir.
_INTO = r"(?:ic|ust|alt|dib|agz|basi|kiyisi|onu|arasi|kenari)\w*[ae]"


def _arrives(terrain, phrase: str) -> int:
    """Cümle bu yere *varıyorsa* sözün yeri, değilse -1. "Mahzenden çıkıyorsunuz" varış değildir."""
    found = [
        m.start()
        for m in re.finditer(rf"\b(?:{terrain.stems})\b(?: {_INTO}\b)?", phrase)
        if m.group()[-1] in "ae" and not re.search(r"[dt]a$|[dt]e$", m.group().split()[-1])
    ]
    return max(found, default=-1)


def _leaves(terrain, phrase: str) -> bool:
    return any(re.search(r"[dt][ae]n$", m.group()) for m in re.finditer(rf"\b(?:{terrain.stems})\b", phrase))


@lru_cache(maxsize=4096)
def moved(said: tuple[str, ...], told: str, now: str | None) -> tuple[bool, str | None]:
    """``said``: DM'in cevapladığı sözler, ``now``: bulunulan arazinin adı. Dönen: (yer değişti mi, yeni arazi)."""
    story = QUOTED.sub(" ", told)
    for sentence in reversed(re.split(r"(?<=[.!?…])\s+", story)):
        phrase = words(sentence)
        if not TAKES.search(phrase) or sentence.rstrip().endswith("?"):
            continue
        at, terrain = max(((_arrives(t, phrase), t) for t in TERRAINS), key=lambda item: item[0])
        if at >= 0:
            return True, terrain.name
        if now and (BACK.search(phrase) or _leaves(_named(now), phrase)):
            return True, None
    answer = words(story)
    for text in reversed(said):
        spoken = QUOTED.sub(" ", text)
        phrase = words(spoken)
        if "?" in spoken or not MOVE.search(phrase) or resolve(spoken, ()).kind in NOT_ACTING:
            continue
        terrain = going(phrase)
        if terrain:
            # DM aynı yeri anlatmıyorsa oraya varılmamıştır.
            return (True, terrain.name) if re.search(rf"\b(?:{terrain.stems})\b", answer) else (False, None)
        if now and (BACK.search(phrase) or _leaves(_named(now), phrase)):
            return True, None
    return False, None


def _named(name: str):
    return next(terrain for terrain in TERRAINS if terrain.name == name)


def shot(messages: list[dict], region: str, arrivals: frozenset = frozenset(), opening: str = "") -> dict | None:
    """Masanın şu an durduğu yerin resmi: {"name", "art"}; sahnenin kendi yerindeyse None.

    ``messages``: oyuncunun okuduğu hikâye satırları. ``arrivals``: yeni bölümü açan satırlar; yolculuk biter.
    ``opening``: masa hâlâ açılışın yerindeyse onun kimliği."""
    now, said = None, []
    for message in messages:
        if message["author"] != "dm":
            said.append(message["text"])
            continue
        if message["id"] in arrivals:
            now = None
        else:
            changed, terrain = moved(tuple(said), message["text"], now)
            now = terrain if changed else now
        said = []
    if now is None:
        return None
    terrain = _named(now)
    art = terrain.lands.get(opening, terrain.lands.get(region, terrain.art))
    return {"name": now, "art": art} if art else None


def arrivals(store, scene) -> frozenset:
    with store._transaction() as db:
        rows = db.execute(
            "SELECT id FROM table_messages WHERE scope=? AND request_key LIKE 'internal-chapter:%arrival'",
            (json.dumps(scene),),
        ).fetchall()
    return frozenset(row["id"] for row in rows)
