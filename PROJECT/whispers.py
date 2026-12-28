"""İç ses: pasif Perception ve Insight'ın yalnız sahibine fısıldadığı kısa gözlemler.

Kural deterministiktir (zar ve model yok): pasif puan = 10 + ability modifier + (proficient ise) proficiency
bonus. Puanı yeten oyuncu, gözlemin bağlı olduğu DM satırından sonra onu kendi akışında görür. Fısıltı masa
mesajı değildir: kaydedilmez, seslendirilmez ve yalnız o oyuncunun ``/api/state`` yanıtına girer; öteki
oyuncunun tarayıcısına varlığı bile gitmez. DM modeli yalnız konuşan oyuncunun fısıltılarını, onlarla çelişmesin
diye görür; anlatım bütün masaya gittiği için fısıltıyı tekrarlayan cevap yayından önce elenir (``repeats``).
Metinler ``WORLDS/vaelthar/WHISPERS.json`` içindedir, DM sırrı içermez.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from openings import opening_id
from reflex import words
from voice_output import voice_segments

SCOPE = (
    "ic_ses yalnız bu oyuncunun fark ettiği ayrıntılardır; öbür oyuncular bilmez ve anlatım bütün masaya gider. "
    "Bunlarla çelişen bir şey anlatma. Oyuncu kendisi söylemedikçe tekrarlama, ima etme, bir kişiye söyletme."
)
#: Sahne başına en çok bu kadar iç ses gelir (kullanıcı, 27 Aralık 2026); kalanını oyuncu sorup zarla öğrenir.
PER_SCENE = 1
LABELS = {"perception": "Perception", "insight": "Insight"}


@lru_cache(maxsize=1)
def load_whispers() -> dict[str, list[dict]]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "WHISPERS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def heard(opening: str, messages: list[dict], speakers, passive) -> list[dict]:
    """Oyuncunun duyduğu fısıltılar.

    ``messages``: oyuncunun gördüğü hikâye satırları. ``speakers(text)``: satırda konuşan kişilerin kimlikleri.
    ``passive(skill)``: oyuncunun pasif puanı. ``after``: gözlem en erken kaçıncı DM satırından sonra gelir;
    ``speaker`` varsa o kişinin konuştuğu, ``about`` varsa bu düzenli ifadeyi içeren ilk uygun satır beklenir.
    """
    narration = [message for message in messages if message["author"] == "dm"]
    found = []
    for whisper in load_whispers().get(opening, ()):
        if passive(whisper["skill"]) < whisper["dc"]:
            continue
        speaker, about = whisper.get("speaker"), whisper.get("about", "")
        line = next(
            (
                m
                for m in narration[whisper["after"] - 1 :]
                if re.search(about, m["text"]) and (not speaker or speaker in speakers(m["text"]))
            ),
            None,
        )
        if line:
            found.append(
                {"id": whisper["id"], "after": line["id"], "skill": LABELS[whisper["skill"]], "text": whisper["text"]}
            )
    return sorted(found, key=lambda item: item["after"])[:PER_SCENE]


def unheard(store, scene, player: str, messages: list[dict], skill: str) -> str | None:
    """Zarı tutan oyuncunun fark edeceği, henüz duymadığı ilk ayrıntı; bu beceride kalmadıysa None."""
    told = {item["id"] for item in heard_by(store, scene, player, messages)}
    messages = _since(store, scene, messages)
    said = " ".join(message["text"] for message in messages if message["author"] == "dm")
    lines = sum(message["author"] == "dm" for message in messages)
    for whisper in load_whispers().get(opening_id(scene), ()):
        if whisper["skill"] != skill or whisper["id"] in told or whisper["after"] > lines:
            continue
        if whisper.get("about") and not re.search(whisper["about"], said) or repeats(said, [whisper["text"]]):
            continue
        return whisper["text"]
    return None


def _since(store, scene, messages: list[dict]) -> list[dict]:
    """İç sesler olayın sahnesine aittir: olaydan önceki bekleyişin satırları sayılmaz."""
    story, _ = store.adventure.snapshot(scene)
    if story is not None and story.waiting:
        return []
    began = store.adventure.turned(scene)
    return [message for message in messages if message["id"] >= began]


def heard_by(store, scene, player: str, messages: list[dict]) -> list[dict]:
    """Bu oyuncunun bu masada şimdiye kadar duyduğu fısıltılar; ekran da DM bağlamı da buradan okur."""
    return heard(
        opening_id(scene),
        _since(store, scene, messages),
        lambda text: {actor for actor, *_ in voice_segments(text, scene)},
        lambda skill: store.rules.passive_score(scene, player, skill) or 0,
    )


def _stems(text: str) -> set[str]:
    return {word[:5] for word in words(text).split() if len(word) > 3}


def repeats(text: str, inner_voice, spoken: str = "") -> bool:
    """Metin, masada henüz söylenmemiş bir fısıltıyı ele veriyor mu? ``spoken``: masanın zaten duyduğu sözler."""
    told, known = _stems(text), _stems(spoken)
    for whisper in inner_voice:
        secret = _stems(whisper) - known
        if len(secret) >= 3 and len(secret & told) >= max(3, len(secret) * 0.5):
            return True
    return False
