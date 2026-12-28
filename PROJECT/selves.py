"""Karakterler kendini tanıtır: DM'in açılış konuşmasından sonra, hikâyeden önce (DX70).

Söz masadaki sırayla gezer ama kimse beklemez: herkes kendi tanıtımını aynı anda yazar, isteyen geçer. Hepsi bitince
ilk sahne gelir. Kimin tanıttığı ya da geçtiği bölüm kaydının ``selves`` alanında, söylenen söz ise karakterin kendi
paketinde durur (``CharacterMemory.introduce``): DM onu hikâyesinin başı sayar, koltuk silinince o da silinir.
Şema değişmez. Tanıtım masaya açıktır, DM cevabı doğurmaz.
"""

from __future__ import annotations

import cues
from character_memory import INTRODUCTION

import seats


def begin(store, scene, seated: list[str], marks: dict | None = None):
    """Masa açılırken çağrılır; sıra o an oturanlarındır. ``marks``: DM'in söylediği cümlelerin özeti (``intro.marks``)."""
    with store._transaction(write=True) as db:
        store.chapters._save(
            db,
            scene,
            {**store.chapters._load(db, scene), "selves": {"order": seated, "done": [], "marks": marks or {}}},
        )


def tell(store, scene, seat: str, text: str = ""):
    """``seat`` kendini tanıttı; boş söz "geç" demektir. İkinci kez söylenmez."""
    text = " ".join(text.split())
    with store._transaction(write=True) as db:
        state = store.chapters._load(db, scene)
        record = state.get("selves") or {"order": [], "done": []}
        if seat not in record["order"] or seat in record["done"]:
            raise ValueError("Tanıtım sırası geçti.")
        if text:
            store.characters.introduce(db, scene, seat, text)
        done = [*record["done"], seat]
        store.chapters._save(db, scene, {**state, "selves": {**record, "done": done}})


def projection(store, scene, party, connected: set[str], names: dict[str, str], viewer: str) -> dict | None:
    """Ekrana giden kısım. ``turn``: sözü beklenen ilk koltuk; hepsi bitince None. Eski masalarda kayıt yoktur.

    ``cues``: neyi anlatabileceği ve neyi söylememesi gerektiği; yalnız ``viewer`` koltuğunun kendi listesidir."""
    record = store.chapters.state(scene).get("selves")
    if not record:
        return None
    packages = store.characters.projection(scene, "dm")["characters"]
    members = {member["id"]: member for member in party}
    people = [
        {
            "seat": seat,
            "name": members.get(seat, {}).get("name") or names.get(seat, "Oyuncu"),
            "art": seats.art(seat),
            "portrait": members.get(seat, {}).get("portrait"),
            "done": seat in record["done"],
            "away": seat not in connected,
            "text": ((packages.get(seat) or {}).get("traits") or {}).get(INTRODUCTION, ""),
        }
        for seat in record["order"]
        if seat in members
    ]
    found = {"turn": next((person["seat"] for person in people if not person["done"]), None), "people": people}
    if viewer in record["order"] and (own := packages.get(viewer)):
        found["cues"] = cues.projection(own, (record.get("marks") or {}).get(viewer), alone=len(record["order"]) == 1)
    return found
