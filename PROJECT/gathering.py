"""Buluşma: tanıtımdan sonra, olay patlamadan önce ekibin toplandığı yer (DX79).

DM yeri, bağlı olduğu loncayı ve duyulan söylentileri anlatır; kapı kapanır ve herkes gecikmiş birini bekler. Oyuncular
birbirleriyle konuşurken bekleyiş kendi kendine ilerler (``adventure.drift``):

1. ``murmur``: kalabalıktan adsız iki kişi homurdanır.
2. ``elbow``: biri konuşan oyuncuya çarpar, kemerinde bir el gezinir. Sonucu ``purse`` zarı söyler.
3. ``turn``: beklenen kişinin neden gelmediği ortaya çıkar ve açılışın kendi sahnesi başlar.

Metinler ``WORLDS/vaelthar/GATHERINGS.json`` içindedir, oyuncuya açıktır ve oyun sırasında üretilmez. Bekleyiş
sürerken DM olayı bilmez: tur kaydında macera yerine yalnız buradaki ``brief`` durur, bu yüzden ağzından kaçıramaz.
Buluşması yazılmamış açılış (Varnesk) eskisi gibi doğrudan ilk sahnesiyle başlar.
"""

import json
import os
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from openings import load_openings, opening_for, opening_id, opening_text
from voice_output import NARRATOR, voice_segments

#: ``off``: masa buluşmayı atlar, doğrudan olayla açılır (test ve prova araçları için).
GATHERING_ENV = "VAELTHAR_GATHERING"
ART = Path(__file__).parent / "art"
#: Açılış anlatımının paragrafları sırasıyla hangi karede okunur: haritadaki yer, kapı, ekip, kapanan kapı.
SHOTS = ("yer", "kapi", "kalabalik", "avlu")
#: Kesenin zarı: konusu ve DC'si.
PURSE = "hall:purse"
PURSE_DC = 13
#: ``StoryState.hall`` değeri: dirseğin çarptığı adım.
ELBOW = 2
#: Karakterinin adı yazılmamış oyuncu.
SOMEONE = "Biriniz"
#: Keseyi geri alacak yol arkadaşı ayakta değilse.
DROPPED = "Kese ıslak taşa düşüyor; ona uzanan el kalabalığa karışıp kayboluyor. Kesenin ağzı hâlâ bağlı, içi tamam."
#: Sonucun hafızada kalan cümlesi.
DEEDS = {
    "crit": "{place} denen yerde beklerken {name}, kesesine uzanan yankesicinin bileğini kırdı.",
    "success": "{place} denen yerde beklerken {name}, kesesine uzanan yankesiciyi suçüstü yakaladı.",
    "failure": "{place} denen yerde beklerken {name} kesesini çaldırdı, {companion} geri aldı.",
    "fumble": "{place} denen yerde beklerken {name} hırsız diye yanlış kişiyi yakaladı, herkes güldü; keseyi {companion} geri aldı.",
}
RULES = (
    "Olay henüz başlamadı: herkes bekliyor. Bu sahnenin işi sohbettir; oyuncular birbirini tanısın, çevreyi sorsun, "
    "kalabalıkla laflasın. Kalabalıktan adsız insanları kısa ve canlı konuştur, homurdansınlar, şakalaşsınlar. "
    "Beklenen kişiyi getirme, kapıyı açma, tehlike, canavar ya da felaket başlatma; bunların zamanı gelince masaya "
    "kendiliğinden yazılır. Beklenen kişinin başına ne geldiğini kimse bilmez, sen de bilmiyorsun: tahmin sorulursa "
    "kişiler kendi tahminini söyler ve yanılabilir. Oyuncu gitmeye ya da kapıyı zorlamaya kalkarsa engelin görünen "
    "karşılığını anlat, yapma deme. Uzun sessizlikte oyuncuya ne yapacağını söyleme. adventure_move her zaman none'dır."
)


@lru_cache(maxsize=1)
def load_gatherings() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "GATHERINGS.json"
    return json.loads(path.read_text(encoding="utf-8"))


def gathering_for(scene) -> dict | None:
    return load_gatherings().get(opening_id(scene))


def gathering_of(opening: dict) -> dict | None:
    """Elde yalnız açılış kaydı varken."""
    return next((load_gatherings().get(key) for key, item in load_openings().items() if item is opening), None)


def planned(opening: dict) -> dict | None:
    """Yeni açılan masanın yaşayacağı buluşma."""
    return None if os.environ.get(GATHERING_ENV) == "off" else gathering_of(opening)


def call(opening: dict) -> str:
    """Tanıtım konuşmasının son sözü. Buluşması olan açılışta olayı değil, bekleyişi haber verir."""
    book = planned(opening)
    return book["call"] if book else opening["errand"]


def first_text(opening: dict, seeking: str = "", meeting: str = "") -> str:
    """Tanıtımdan sonra okunan ilk anlatım; her paragraf bir kareye karşılık gelir (``SHOTS``)."""
    book, start = planned(opening), opening["start"]
    if book is None:
        return opening_text(opening, seeking, meeting)
    crew = " ".join(filter(None, (meeting, start["companion"], start["guard"], start["aim"], seeking, book["crew"])))
    return "\n\n".join((*book["place"], crew, book["wait"]))


def turn_text(opening: dict, *, able: bool) -> str:
    """Bekleyişi bitiren olay ve açılışın sahnesi. ``able``: muhafız ile yol arkadaşı ayakta mı?"""
    book = gathering_of(opening)
    return "\n\n".join((book["turn"], opening["scene"]) if able else (opening["errand"],))


def purse_result(success: bool, die: int | None) -> str:
    return "crit" if die == 20 else "fumble" if die == 1 else "success" if success else "failure"


def shot_art(book: dict, shot: str) -> str:
    """Karenin adı (``scene-<ad>.jpg``); resmi gelmediyse aynı yerin avlusu, o da yoksa eldeki en yakın sahne."""
    names = (f"{book['art']}-{name}" for name in (shot, "avlu"))
    return next((art for art in names if (ART / f"scene-{art}.jpg").exists()), book["fallback"][shot])


def art_files() -> tuple[str, ...]:
    """Sunulacak kareler; yalnız dosyası gelmiş olanlar."""
    names = (f"scene-{book['art']}-{shot}.jpg" for book in load_gatherings().values() for shot in book["fallback"])
    return tuple(name for name in names if (ART / name).exists())


def chunks(text: str, scene) -> list[tuple[str, tuple]]:
    """Ses parçaları: paragraf başına bir, ekrandaki kareyle aynı sırada. Kişinin sözü kendi sesiyle okunur."""
    return [
        (part, tuple(voice_segments(part, scene, directed=True)) or ((NARRATOR, part),)) for part in text.split("\n\n")
    ]


def projection(scene, told: dict | None, *, live: bool) -> dict | None:
    """Ekrana giden kısım: ``shots`` sırası ses parçalarının sırasıdır. ``live``: bekleyiş sürüyor."""
    book = gathering_for(scene)
    if book is None or told is None:
        return None
    parts = told["text"].split("\n\n")
    return {
        "id": told["id"],
        "shots": [{"art": shot_art(book, shot), "text": part} for shot, part in zip(SHOTS, parts)],
        "live": live,
    }


def view(scene, story) -> dict | None:
    """Bekleyiş sürerken sahnenin adı, yeri ve resmi."""
    if story is None or not story.waiting:
        return None
    book = gathering_for(scene)
    return {
        "title": book["name"],
        "place": opening_for(scene)["place"],
        "art": shot_art(book, "kalabalik" if story.hall else "avlu"),
    }


def place(scene, story) -> dict | None:
    """``chapters.Stage.hall``: bekleyişte kim nerede; adı olmayan kişi ve eşya sahnede değildir."""
    return gathering_for(scene)["people"] if story is not None and story.waiting else None


def brief(scene, story) -> dict | None:
    """DM'in bekleyiş boyunca bildiği her şey."""
    if story is None or not story.waiting:
        return None
    book = gathering_for(scene)
    return {
        "name": book["name"],
        "region": opening_for(scene)["region"],
        "summary": book["summary"],
        "status": book["status"],
        "idle": book["idle"],
        "hint": book["hint"],
        "note": f"# {book['name']}\n\n## Yer\n\n{book['summary']} {book['note']}\n\n## Söylentiler\n\n"
        + "\n".join(f"- {line}" for line in book["rumors"])
        + "\nBunlar duyulmuş sözlerdir; soran oyuncuya söylenir, kesin gerçek diye değil."
        + f"\n\n## Şimdi\n\n{RULES}",
        "now": (
            "Kapı yeni kapandı. Ortam sessiz, oyuncular birbiriyle konuşabilsin diye boşluk bırak."
            if not story.hall
            else "Bekleyiş uzadı, kalabalık huysuz ve dirsek dirseğe. Laf atan, yakınan, meraklanan çıksın."
        ),
    }


def card(profile: dict, person: dict) -> dict:
    """Kişinin bekleyişteki kartı: olayı ve ona dair yanlış inancını bilmez."""
    known = {key: value for key, value in profile.items() if key != "misbelief" or "goal" not in person}
    return known | {key: person[key] for key in ("goal", "knows") if key in person}


def place_people(entities, people: dict) -> tuple:
    return tuple(
        replace(entity, location=people[entity.id]["location"], state=people[entity.id]["state"])
        for entity in entities
        if entity.id in people
    )


def lived(scene, story) -> list[str]:
    """Bekleyiş geride kalınca DM'in ve özetin unutmayacağı olgular."""
    if story is None or not (story.waiting or story.gathered):
        return []
    book = gathering_for(scene)
    return [*([f"Ekip {book['name']} denen yerde buluştu."] if story.gathered else []), *story.deeds]
