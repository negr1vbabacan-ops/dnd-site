"""Buluşma: tanıtımdan sonra, olay patlamadan önce ekibin toplandığı yer (DX79).

DM yeri, orayı kimin yönettiğini ve duyulan söylentileri anlatır; kapı kapanır ve herkes gecikmiş birini bekler. Her
yerin kendi olayı vardır (Halkalı Değirmen'de deftere yanlış yazılan yolcular, Yol Ocağı'nda yargılanan keçi).
Oyuncular birbirleriyle konuşurken buluşma bekler. Açık bekleme sözüyle bir adım ilerler:

1. ``beats``: olay adım adım büyür; son adım ("an") konuşan oyuncunun karakterine döner.
2. ``moment``: karışan ilk oyuncunun zarı olayın sonunu seçer; kimse karışmazsa ``pass`` yaşanır.
3. ``turn``: beklenen kişinin neden gelmediği ortaya çıkar ve açılışın kendi sahnesi başlar.

Metinler ``WORLDS/vaelthar/GATHERINGS.json`` içindedir, oyuncuya açıktır ve oyun sırasında üretilmez. Bekleyiş
sürerken DM olayı bilmez: tur kaydında macera yerine yalnız buradaki ``brief`` durur, bu yüzden ağzından kaçıramaz.
Buluşması yazılmamış açılış (Varnesk) eskisi gibi doğrudan ilk sahnesiyle başlar.
"""

import json
import os
import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import openings
from openings import load_openings, opening_for, opening_id, opening_text
from reflex import words
from roll_intent import detect, only_roll
from voice_output import NARRATOR, voice_segments

#: ``off``: masa buluşmayı atlar, doğrudan olayla açılır (test ve prova araçları için).
GATHERING_ENV = "VAELTHAR_GATHERING"
ART = Path(__file__).parent / "art"
#: Açılış anlatımının paragrafları sırasıyla hangi karede okunur: haritadaki yer, kapı, ekip, kapanan kapı.
SHOTS = ("yer", "kapi", "kalabalik", "avlu")
#: Anın zarı: konusu ve DC'si.
MOMENT = "hall:moment"
MOMENT_DC = 13
#: Karakterinin adı yazılmamış oyuncu.
SOMEONE = "Biriniz"
#: Karışmak sayılmayan sözler: oyuncu bakar, bekler, susar ya da kendi üstüyle başıyla uğraşır.
PASSIVE = re.compile(
    r"\b(?:sus|bekl|izl|dinl|bak|seyre|gozl|suz|karism|cekil|yaslan|otur|duzelt|isin|gulums|esn|titr|silk|kaldir|"
    r"tut|yap|kal|demi|soylemi|cikarm)\w*(?:yorum|yoruz|cagim|cagiz|cegim|cegiz|[ae]yim|[ae]lim|[aei]rim|mam|mem)\b"
)
#: Bakarken bile söz söyleyen oyuncu karışmıştır.
SPEAKS = re.compile(r"\b(?:diyorum|soyluyorum|fisildiyorum|bagiriyorum|sesleniyorum|anlatiyorum)\b")
CHATTING = re.compile(r"\b(?:sohbet ed|muhabbet ed|laflas|konus|selamlas)[iu]yo(?:rum|ruz)\b")
#: Gözlemek, sormak ve tanışmak da anı bitirmez; cevabı DM verir, istenen zar olağan zardır.
WONDERS = re.compile(
    r"\b(?:(?:sor|incel)\w*yo(?:rum|ruz)|merak ed\w+|selam ver\w+|anlamaya calis\w+|"
    r"(?:sohbet|muhabbet) etmek ist\w+)\b"
)
OBSERVES = {"insight", "investigation", "perception"}
#: Tek başına söylenince de cevap sayılan sözler.
ANSWERS = {"hayir", "evet", "ben", "olmaz", "dur", "durun", "yok", "elime", "kagidima", "bes", "on"}
#: "Kimin sorduğunu görmedim" soru değil, cevaptır.
DENIES = re.compile(r"\b(?:gormedim|duymadim|bilmiyorum|bilmiyoruz|gormedik|duymadik)\b")
ASKS = re.compile(r"\b(?:ne|neler|neden|niye|nasil|kim|kimin|nerede|neresi|hangi|kac|m[iu](?:y\w+|s\w+)?)\b")
RULES = (
    "Olay henüz başlamadı: herkes bekliyor. Bu sahnenin işi sohbettir; oyuncular birbirini tanısın, çevreyi sorsun, "
    "kalabalıkla laflasın. Kalabalıktan adsız insanları bu yerin âdetine ve derdine göre kısa ve canlı konuştur. "
    "Beklenen kişiyi getirme, kapıyı açma, tehlike, canavar ya da felaket başlatma; bunların zamanı gelince masaya "
    "kendiliğinden yazılır. Beklenen kişinin başına ne geldiğini kimse bilmez, sen de bilmiyorsun: tahmin sorulursa "
    "kişiler kendi tahminini söyler ve yanılabilir. Kişiler gündelik soruya kendi hayatından cevap verir; "
    "ne istediği ya da derdi sorulan, goal'daki açık amacını kendi sözüyle söyler, uygunsa yardım ister, istemeyeni "
    "zorlamaz. Oyuncu gitmeye ya da kapıyı zorlamaya kalkarsa engelin görünen karşılığını anlat, yapma deme. "
    "Uzun sessizlikte oyuncuya ne yapacağını söyleme. adventure_move her zaman none'dır."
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
    crew = " ".join(
        filter(None, (meeting, start["companion"], start["guard"], start["aim"], seeking, book["vendor"], book["crew"]))
    )
    return "\n\n".join((*book["place"], crew, book["wait"]))


def alone(opening: dict, text: str) -> str:
    """İlk anlatımın tek oyunculu hâli. Sonraki metinler oyuncu sayısını bilmez; onlar kimseye "siz" demez."""
    for record in filter(None, (gathering_of(opening), opening)):
        text = openings.alone(record, text)
    return text


def turn_text(opening: dict, *, able: bool) -> str:
    """Bekleyişi bitiren olay ve açılışın sahnesi. ``able``: muhafız ile yol arkadaşı ayakta mı?"""
    book = gathering_of(opening)
    return "\n\n".join((book["turn"], opening["scene"]) if able else (opening["errand"],))


def moment_open(story, book: dict) -> bool:
    """An masaya soruldu ve henüz kimse karışmadı."""
    return story is not None and story.hall == len(book["beats"]) and not story.deeds


def advances(text: str) -> bool:
    """Soru, alıntı veya başka bir işin parçası olan bekleme zaman atlatmaz."""
    return not re.search(r'[?"“”«»‘’]', text) and bool(
        re.fullmatch(
            r"(?:(?:ben|biz|hadi|haydi|tamam|peki|simdi) )*"
            r"(?:(?:biraz |bir sure |bir muddet |sessizce )?bekl(?:iyorum|iyoruz|eyelim|eyeyim)"
            r"|devam (?:edelim|ediyorum|ediyoruz)|ilerleyelim|zamani ilerlet|sahneyi ilerlet)",
            words(text),
        )
    )


def status(story, book: dict) -> str:
    if story.deeds:
        return story.deeds[-1]
    if book is load_gatherings()["yanan-rihtim"] and story.hall:
        if moment_open(story, book):
            return "Son sandık için teklif veriliyor. Yüzüklü adam yanıt bekliyor."
        return "İlk sandık Baldomar’a satıldı. Son sandık hâlâ gemide."
    return book["status"]


def steps_in(text: str) -> bool:
    """Söz ana karışıyor mu? Soru sormak, bakmak ve susmak karışmak değildir."""
    if advances(text) or only_roll(text):
        return False
    wanted = detect(text)
    if wanted and wanted.explicit and wanted.skill in OBSERVES:
        return False
    for part in re.findall(r"[^.,!?…]+[.,!?…]*", text):
        said = words(part)
        asks = "?" in part or ASKS.search(said) and not DENIES.search(said)
        idle = (PASSIVE.search(said) or CHATTING.search(said) or WONDERS.search(said)) and not SPEAKS.search(said)
        if not (asks or idle) and (len(said.split()) > 1 or said in ANSWERS):
            return True
    return False


def moment_result(success: bool, die: int | None) -> str:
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


def now(story, book: dict) -> str:
    """DM'in o an masada ne olduğuna dair bildiği."""
    if not story.hall:
        return "Kapı yeni kapandı. Ortam sessiz, oyuncular birbiriyle konuşabilsin diye boşluk bırak."
    if story.deeds:
        return f"Az önce oldu, geri alınmaz: {story.deeds[-1]} Kalabalık bunu konuşuyor; biten işi sürdürme."
    if moment_open(story, book):
        return (
            f"{book['moment']['stake']} Anın sonucunu sen söyleme: oyuncu karışınca zar belirler. Soruyu kısa cevapla, "
            "herkesin hâlâ beklediğini hissettir."
        )
    return "Olay yeni başladı ve büyüyor. Kalabalık onu konuşsun; nereye varacağını sen de bilmiyorsun."


def brief(scene, story) -> dict | None:
    """DM'in bekleyiş boyunca bildiği her şey."""
    if story is None or not story.waiting:
        return None
    book = gathering_for(scene)
    return {
        "name": book["name"],
        "region": opening_for(scene)["region"],
        "summary": book["summary"],
        "status": status(story, book),
        "idle": book["idle"],
        "hint": book["hint"],
        "note": f"# {book['name']}\n\n## Yer\n\n{book['summary']} {book['note']}\n\n## Söylentiler\n\n"
        + "\n".join(f"- {line}" for line in book["rumors"])
        + "\nBunlar duyulmuş sözlerdir; soran oyuncuya söylenir, kesin gerçek diye değil."
        + f"\n\n## Şimdi\n\n{RULES}",
        "now": now(story, book),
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
