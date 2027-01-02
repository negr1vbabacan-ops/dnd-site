"""Oyuncunun kendi yazdıkları, masaya göre ikiye ayrılmış: anlatılabilecekler ve söylenmemesi gerekenler (DX74).

DM açılışta anlatılabileceklerin yaklaşık yarısını söyler (``intro.py``); kalanı oyuncuya öneri olarak kalır.
İkinci liste yalnız sahibinin ekranına gider: oyun kimseyi engellemez, söyleyen kendi kararını vermiştir.

Liste her seferinde karakterin kendi paketinden çıkar. Kayıtta yalnız cümlelerin özeti durur (``mark``): sır ikinci bir
yere yazılmaz, paket silinince liste de gider. Kural tabanlıdır; işaretsiz bir sırrı açılışta model ayırabilir, o da
yalnız cümlenin numarasını verir, neden metni buradadır.
"""

from __future__ import annotations

import re
from hashlib import sha256
from typing import NamedTuple

from reflex import words
from story_excerpt import public_part, stems

#: Oyuncunun cevapladığı alanlar ve ekrandaki adları; sıra, DM'in anlatma önceliğidir.
TOPICS = {
    "hook": "Amacın",
    "origin": "Geldiğin yer",
    "together": "Neden birlikte",
    "unfinished": "Yarım kalan iş",
    "story": "Geçmişin",
    "joy": "Yüzünü güldüren",
    "personality": "Kişiliğin",
    "ideal": "İnandığın",
    "bond": "Bond'un",
}
#: DM'in söyleyebileceği konular. Kalanlar oyuncunun kendi ağzına bırakılır.
SPOKEN = ("hook", "origin", "together", "unfinished", "story")
WHY = {
    "secret": "Secret'ın bu. Şimdi söylersen ileride açılacak sürpriz gider.",
    "hidden": "Kimsenin bilmediği bir şey. Duyan biri ileride karşına çıkarabilir.",
    "near": "Secret'ına çok yakın. Bunu duyan gerisini de sorar.",
    "crime": "Suç sayılır. Yanlış kulağa giderse başın derde girer.",
    "hunted": "Peşinde biri var. Bunu duyan, onu sana getirebilir.",
    "identity": "Kim olduğunu ele verir. Bir kez söylenince geri alınmaz.",
    "closed": "Dokunulmasın demiştin. Sen açarsan ötekiler de sorar.",
    "risky": "İleride başına iş açabilir. Ne zaman söyleyeceğini sen seç.",
}
#: ``reflex.words`` çıktısında aranır. Yalnız oyuncunun kendisi için söyledikleri: "Kaçakçılar köyümü yaktı" suç değildir.
_RISKS = (
    (
        "crime",
        re.compile(
            r"\b(?:(?:kacakci|hirsiz|dolandirici|korsan|haydut|tetikci|suikastci|katil|yankesici|sahteci)(?:y?[iu]m|yd[iu]m|d[iu]m)|"
            r"(?:kacakcilig|hirsizlig|dolandiricilig|korsanlig|sahtecilig)[iu]\w*|"
            r"(?:kacakcilik|hirsizlik|dolandiricilik|korsanlik|sahtecilik) \w+|"
            r"(?:zindan|hapis|hapishane)\w* kac\w*|soydu[mk]|dolandirdi[mk]|"
            r"(?:oldur|cal|zehirle)(?:dum|dim|mistim|mustum)|yaktim)\b"
        ),
    ),
    (
        "hunted",
        re.compile(
            r"\b(?:araniyorum|kacagim|firariyim|firar ettim|pesimde\w*|pesime \w+|basima \w*\s?odul\w*|"
            r"beni (?:\w+ )?(?:ariyor|arayan|bulurs|bulmas|kovaliyor)\w*|izimi \w+)\b"
        ),
    ),
    (
        "identity",
        re.compile(
            r"\b(?:takma ad\w*|sahte (?:ad|isim|ism|kimli)\w*|(?:adimi|ismimi|kimligimi) (?:degis|sak|giz)\w*)\b"
        ),
    ),
)
_BRACKETS = re.compile(r"\[([^\]]*)(?:\]|$)")
_SENTENCE = re.compile(r"[^.!?…\n]+(?:[.!?…]+[\"”’')]*)?")
#: Uzun hikâyeden alınan cümle: baştan ve sondan. Modele ve ekrana aynı cümleler gider.
STORY_HEAD, STORY_TAIL = 4, 2
SHOWN = 7


class Line(NamedTuple):
    topic: str
    text: str


def mark(text: str) -> str:
    """Cümlenin kayda giren özeti; metni geri vermez."""
    return sha256(words(text).encode()).hexdigest()[:12]


def _sentences(text: str) -> list[str]:
    return [part for match in _SENTENCE.finditer(text) if len(words(part := match.group().strip())) > 2]


def _near(topic: set[str], note: set[str]) -> bool:
    return bool(note) and len(topic & note) >= min(2, len(note))


#: Sırrın tek cümlesinde konuyu taşımayan sözler: "Ben bir vampirim" ile "Vampirim" aynı itiraftır.
_FILLERS = frozenset("ben bir benim o bu ve de da ki aslinda".split())


def repeats(part: str, note: str) -> bool:
    """Cümle, gizli notun bütününü ya da tek bir cümlesini yeniden söylüyor mu? Uzunluğa bakmaz."""
    said, whole = words(part), words(note)
    if not said or not whole:
        return False
    if _near(stems(part), stems(note)) or len(said.split()) > 1 and f" {said} " in f" {whole} ":
        return True
    if said in {words(clause) for clause in re.split(r"[.!?…,;:\n]+", note)}:
        return True
    for claim in (note, *re.split(r"[.!?…;\n]+", note)):
        told = set(words(claim).split())
        told = told - _FILLERS or told
        if told and told <= set(said.split()):
            return True
    return False


def sort(package: dict, *, alone: bool = False) -> tuple[list[Line], list[tuple[str, str]]]:
    """(anlatılabilecek cümleler, [(söylenmemesi gereken, neden kimliği)])."""
    traits = package.get("traits") or {}
    secret, closed = package.get("secret") or "", traits.get("hands_off") or ""
    bond = package.get("npc_bond") or {}
    fields = {key: package.get(key) or traits.get(key) or "" for key in TOPICS}
    if alone:
        fields["together"] = ""
    if bond.get("npc") == "custom" and bond.get("text"):
        fields["bond"] = f"{bond.get('name') or ''}: {bond['text']}".strip(" :")
    keep = [(secret, "secret")] if secret else []
    keep += [(part.strip(), "hidden") for text in fields.values() for part in _BRACKETS.findall(text) if part.strip()]
    kept, left_out = [], []
    for topic, text in fields.items():
        text = _BRACKETS.sub(" ", text)
        shown = public_part(text)
        for part in _sentences(text):
            if reason := next((name for name, pattern in _RISKS if pattern.search(words(part))), None):
                keep.append((part, reason))
            elif not public_part(part):
                keep.append((part, "hidden"))
            elif part not in shown:
                left_out.append(part)  # gizli cümlenin komşusu: ne DM söyler ne de önerilir
            elif topic == "bond" and "yalan" in words(bond.get("kind") or ""):
                keep.append((part, "hidden"))
            else:
                kept.append(Line(topic, part))
    notes, shut = [text for text, _ in keep], stems(closed)
    lines = []
    for line in kept:
        if any(repeats(line.text, note) for note in notes):
            keep.append((line.text, "near"))
        elif not _near(stems(line.text), shut):
            lines.append(line)
    if closed:
        keep.append((closed, "closed"))
    story = [line for line in lines if line.topic == "story"]
    skipped = story[STORY_HEAD : max(STORY_HEAD, len(story) - STORY_TAIL)]
    lines = [line for line in lines if line not in skipped]
    unique = {mark(text): (text, reason) for text, reason in reversed(keep)}
    return list({mark(line.text): line for line in reversed(lines)}.values())[::-1], list(unique.values())[::-1]


def spoken(lines: list[Line]) -> list[Line]:
    """DM'in payı: amaç, geçmişten bir cümle, neden birlikte; sonra toplamın yarısına kadar öncelik sırasıyla."""
    past = next((line for topic in ("origin", "story") for line in lines if line.topic == topic), None)
    must = [line for line in lines if line.topic == "hook"][:2]
    must += [line for line in (past, next((line for line in lines if line.topic == "together"), None)) if line]
    for line in lines:
        if len(must) >= min(5, (len(lines) + 1) // 2):
            break
        if line.topic in SPOKEN and line not in must:
            must.append(line)
    return [line for line in lines if line in must]


def projection(package: dict, marks: dict | None = None, *, alone: bool = False) -> dict:
    """Yalnız sahibine giden iki liste. ``marks``: açılışta DM'in söyledikleri ve modelin ayırdıkları."""
    marks = marks or {}
    lines, keep = sort(package, alone=alone)
    kept = [line for line in lines if mark(line.text) in marks.get("kept", ())]
    rows = [
        {"topic": TOPICS[line.topic], "text": line.text, "told": mark(line.text) in marks.get("told", ())}
        for line in lines
        if line not in kept
    ]
    keep = [*keep, *((line.text, "risky") for line in kept)]
    return {
        "tell": [row for row in rows if not row["told"]][:SHOWN] + [row for row in rows if row["told"]],
        "keep": [{"text": text, "why": WHY[reason]} for text, reason in keep[:SHOWN]],
    }
