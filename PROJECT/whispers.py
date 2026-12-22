"""İç ses: pasif Perception ve Insight'ın yalnız sahibine fısıldadığı kısa gözlemler.

Kural deterministiktir (zar ve model yok): pasif puan = 10 + ability modifier + (proficient ise) proficiency
bonus. Puanı yeten oyuncu, gözlemin bağlı olduğu DM satırından sonra onu kendi akışında görür. Fısıltı masa
mesajı değildir: kaydedilmez, seslendirilmez ve yalnız o oyuncunun ``/api/state`` yanıtına girer; öteki
oyuncunun tarayıcısına varlığı bile gitmez. Metinler ``WORLDS/vaelthar/WHISPERS.json`` içindedir, DM sırrı içermez.
"""

import json
from functools import lru_cache
from pathlib import Path

LABELS = {"perception": "Perception", "insight": "Insight"}


@lru_cache(maxsize=1)
def load_whispers() -> dict[str, list[dict]]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "WHISPERS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def heard(opening: str, messages: list[dict], speakers, passive) -> list[dict]:
    """Oyuncunun duyduğu fısıltılar.

    ``messages``: oyuncunun gördüğü hikâye satırları. ``speakers(text)``: satırda konuşan kişilerin kimlikleri.
    ``passive(skill)``: oyuncunun pasif puanı. ``after``: gözlem en erken kaçıncı DM satırından sonra gelir;
    ``speaker`` varsa o kişinin konuştuğu ilk uygun satır beklenir.
    """
    narration = [message for message in messages if message["author"] == "dm"]
    found = []
    for whisper in load_whispers().get(opening, ()):
        if passive(whisper["skill"]) < whisper["dc"]:
            continue
        speaker = whisper.get("speaker")
        line = next(
            (m for m in narration[whisper["after"] - 1 :] if not speaker or speaker in speakers(m["text"])), None
        )
        if line:
            found.append(
                {"id": whisper["id"], "after": line["id"], "skill": LABELS[whisper["skill"]], "text": whisper["text"]}
            )
    return sorted(found, key=lambda item: item["after"])
