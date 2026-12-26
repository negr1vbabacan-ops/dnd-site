"""DM'in araya girip kendi zarını atması: "Bir dakika, sesin ne kadar yükseliyor? Zar atıyorum… On yedi."

Ne zaman gireceğine ve zarın kaç geldiğine sunucu karar verir; DM modeli yalnız sorusunu sahneye uydurur ve
sonucu anlatır (tek çağrı, ek kota yok). Zar modelden önce atılır ve kaydedilir: aynı hamle yeniden denenirse
zar değişmez. Oyuncunun kendi zarını istediği, savaşın sürdüğü ya da kural sorduğu yerde araya girilmez.

Kayıt yeni tablo açmaz; ``chapter_runs.state`` içinde ``interludes`` anahtarındadır. Metinler
``INTERLUDES.json`` dosyasındadır.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from npc_profiles import detect_shift
from player_intent import INFO_QUESTION, resolve
from reflex import words
from roll_intent import detect, rule_question
from table_rules import table_rule
from turn_notes import just_walks, strolls

NOISE, CLASH, CLAIM, ROAD, FAME, SEQUEL, FREE = "ses", "celiski", "beyan", "yolda", "nam", "devam", "serbest"
#: Son araya girişten sonra geçmesi gereken oyuncu sözü. Gerilim beklemez, tesadüf seyrektir. İlk gerçek oyundan sonra
#: serbest ve yol zarı seyrekleşti: tek kişi arka arkaya konuşurken üç söz çok çabuk doluyordu.
GAPS = {CLASH: 1, SEQUEL: 2, NOISE: 2, CLAIM: 3, FREE: 5, ROAD: 6, FAME: 6}
#: Masanın ilk sözleri: gerilim hemen, ilk tesadüf bir söz sonra gelebilir.
FIRST = 3
#: Rastlantının devamı bu kadar söz içinde gelmezse kapanır.
SEQUEL_WITHIN = 3
LOG_LIMIT = 12
KNOWN_LIMIT = 3
OUTCOME_CHARS = 220
QUESTION_CHARS = (8, 110)

LEADS = ("Bir dakika, araya giriyorum.", "Dur, burada bir zar atacağım.", "Burayı zar belirlesin.")
_PREFIX = re.compile(
    rf"^(?:{'|'.join(map(re.escape, LEADS))}) [^\n]*? Zar atıyorum… (?P<roll>[^\n.]+)\.(?:\n|$)", re.IGNORECASE
)

_LOUD = re.compile(
    r"\b(?:(?:bagir|haykir|gurle|kukre)(?!m[aeiu])\w*|cigli[gk]\w*|avaz\w* ciktig\w*|sesimi yukselt(?!me)\w*)\b"
)
_HUSHED = re.compile(r"\b(?:fisil\w*|sessizce|alcak sesle|kulagina|bagirmadan|gizlice)\b")
_QUARREL = re.compile(
    r"\b(?:kes sesini|sus (?:be|artik|lan)|kapa ceneni|senin yuzunden|sacmalama\w*|delirdin mi|sana ne|karisma|"
    r"ne diyorsun sen)\b"
)
_COVER = re.compile(
    r"\b(?:icin|amaciyla|niyetiyle|maksadiyla|\w{2,}[ae]) geldi[km]\b|"
    r"\b(?:biz|ben) (?:sadece |yalnizca |yalniz )?(?:\w+ ){0,2}"
    r"(?:tuccar|yolcu|satici|gezgin|haci|asker|hekim|ozan|elci|misafir|koylu|isci|cirak|rahip)\w*\b|"
    r"\bbiz (?:bir sey|hicbir sey|kimseyi|onu) (?:\w+ )?(?:yapma|alma|gorme|bilmi|calma)\w*|"
    r"\b(?:satilik\w*|kusuruna bakma\w*)\b"
)
_DENIES = re.compile(
    r"^yalan\b|\b(?:yalan (?:soyluyor|atiyor|konusuyor|bunlar)\w*|bu yalan|(?:oyle|dogru) degil|oyle (?:bir )?sey yok|uyduru\w*|inanma(?:yin)?|ona bakma(?:yin)?|"
    r"nereden cikardin|kim dedi|haberim yok|alakasi yok)\b"
)
_NOT = re.compile(r"\b(?:degil\w*|yok)\b")
_ARMED = re.compile(
    r"\b(?:battle stance|savas durus\w*|dovus durus\w*|silah\w* (?:cek|davran|kaldir)\w*|"
    r"(?:kilic|balta|bicak|hancer|yay)\w* (?:cek|kaldir|savur|dogrult)\w*)\b"
)
#: Kurtarma hamlesi ve bedensel iş maceranın kendi zarını ister.
_BODY_WORK = re.compile(r"\b(?:kurtar|cek|tirman|kir|zorla|yuz|atla|it|sirtla|kaldir)\w*(?:yorum|yoruz)\b")
#: Oyuncu karakterinin kellesi sosyal sahnede alınmaz; tırnak içindeki tehdit serbesttir.
_KILLS = re.compile(
    r"\b(?:kellen\w* (?:\w+ ){0,3}dus\w*|(?:kellen|kafan|boynun|basin)\w* (?:\w+ ){0,3}(?:ucu|kop|kesil|vurul|govde)\w*|"
    r"(?:idam edil|asil|infaz edil|oldurul)(?:iyorsun|iyorsunuz|uyorsun|uyorsunuz|din|diniz|dun|dunuz)|"
    r"(?:oluyorsun|oluyorsunuz|oldun|oldunuz) (?:artik|orada|oracikta)|can (?:veriyorsun|verdin)\w*)\b"
)
_QUOTED = re.compile(r'"[^"]*"|“[^”]*”')

_NUMBERS = (
    "bir iki üç dört beş altı yedi sekiz dokuz on|on bir|on iki|on üç|on dört|on beş|on altı|on yedi|on sekiz|"
    "on dokuz|yirmi"
).split("|")
SPOKEN = dict(enumerate((*_NUMBERS[0].split(), *_NUMBERS[1:]), start=1))
SEVERITY = ("hafif", "orta", "ağır")
#: Oyuncu bunları seçmez, başına gelir: anlatıcı söyleyebilir.
INVOLUNTARY = frozenset(
    f"{verb}yorsun{plural}"
    for verb in ("carpi", "takili", "sendeli", "tokezli", "kayi", "irkili")
    for plural in ("", "uz")
)
SCOPE = (
    "DM olarak bu anda araya girip bir zar attın; zarı sunucu attı, sonuc odur, değiştirme. araya_giris alanına zarın "
    "neyi belirlediğini oyuncuya seslenen tek kısa soruyla yaz (sayı ve 'zar' sözü olmadan); ornek_sorular yalnız "
    "örnektir, bu ana özgü yenisini türet, onceki_sorular'ı yineleme. narration yalnız sonucu yaşatsın: ilk cümle "
    "sonucun görünen hâli, ardından kişilerin ona tepkisi. Tepkinin sertliği sonuc ile ciddiyet'ten çıkar: hafifte utanç, "
    "alay, küçük bedel; ortada kuşku, hesap sorma, ceza, kapı dışarı edilme; ağırda silahlara davranılması, "
    "tutuklanma, 'bir daha görmeyeyim' diye kovulma. Oyuncu karakteri bu yüzden öldürülmez, idam edilmez, "
    "kellesi alınmaz; öteki kişiler için bu sınır yok. Her kötü sonuçta çıkış kalsın, macera kapanmasın. Oyuncunun ne "
    "yaptığını, dediğini sen uydurma. Sahne uygunsa oradan geçen sıradan, adsız biri işe karışabilir; hayal_ekrani "
    "varsa yalnız oradaki kişiler. Yer ıssızsa rastlantı eşya, ses ya da zeminle olur. check_skill=none, adventure_move=none."
)
#: Groq'un dakika sınırına sığmayan turda SCOPE yerine gider.
SHORT_SCOPE = (
    "DM araya girip zar attı. narration dm_zari.sonuc'u ve kişilerin ona tepkisini yaşatsın; araya_giris alanına zarın "
    "neyi belirlediğini kısa bir soruyla yaz. Oyuncu karakteri bu yüzden ölmez. check_skill=none, adventure_move=none."
)
CLASH_SCOPE = (
    " Oyuncuların birbirini tutmayan sözlerini ve karakter kaydıyla uyuşmayan iddiayı kişi kendi gördüğüyle tartar; "
    "yalnız tutarsızlığı sezer. Oyuncunun gizli geçmişini, gerçek amacını açığa söyleme."
)
FREE_SCOPE = (
    "İstersen bu anda araya girip bir zar atabilirsin; sık kullan, ama yalnız sonucu sahneyi eğlenceli ya da gergin "
    "biçimde değiştirecekse. Kullanmazsan araya_giris boş kalsın ve bu kaydı yok say. Kullanırsan: "
)
LATER_SCOPE = (
    "Daha önce araya giren zarların sonuçları; yaşandı, geçerlidir. Kovulan kovulmuştur, davet duruyordur, kinlenen "
    "unutmaz. Yeri gelirse aynı kişi yeniden çıkabilir; her cevapta anma."
)


@lru_cache(maxsize=1)
def load() -> dict:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "INTERLUDES.json"
    return json.loads(path.read_text(encoding="utf-8"))


def band(roll: int) -> int:
    """0 felaket, 1 kötü, 2 orta, 3 iyi, 4 olağanüstü."""
    return 0 if roll == 1 else 1 if roll <= 6 else 2 if roll <= 13 else 3 if roll <= 19 else 4


def clashes(text: str, friend: str, *, claimed: bool) -> bool:
    """Bu söz arkadaşının az önce söylediğini yalanlıyor mu? ("satılık" / "satılık değil")"""
    if "?" in friend:
        return False
    mine, theirs = words(text), words(friend)
    if claimed and _DENIES.search(mine):
        return True
    if not _NOT.search(mine) or _NOT.search(theirs):
        return False
    said = {word[:5] for word in theirs.split() if len(word) >= 5}
    return any(word[:5] in said for word in mine.split() if len(word) >= 5)


def loud(text: str) -> bool:
    phrase = words(text)
    letters = [char for char in text if char.isalpha()]
    shouted = len(letters) >= 8 and all(char.isupper() for char in letters)
    return bool(_LOUD.search(phrase) or _QUARREL.search(phrase) or shouted) and not _HUSHED.search(phrase)


def occasion(text, intent, others, *, people, known_name, log, since) -> str | None:
    """Bu söz DM'in araya girmesini gerektiriyor mu? ``others``: arkadaşların yakın sözleri, (metin, niyet).

    ``since``: son araya girişten beri geçen oyuncu sözü."""
    wanted = detect(text)
    if intent.attack or intent.kind in {"out_of_character", "correction", "hypothetical", "planning", "uncertain"}:
        return None
    if (wanted and wanted.explicit) or rule_question(text) or table_rule(text):
        return None

    def ready(kind):
        return since >= GAPS[kind]

    phrase = words(text)
    if "?" in text or intent.kind == "question" or INFO_QUESTION.search(phrase):
        return None
    tense = _ARMED.search(phrase) or detect_shift(text, intent) in {"tehdit", "hakaret"}
    last = log[-1] if log else None
    if (
        not tense
        and last
        and last["kind"] in {ROAD, FAME}
        and band(last["roll"]) != 2
        and since <= SEQUEL_WITHIN
        and ready(SEQUEL)
    ):
        return SEQUEL
    if people and ready(CLASH):
        for line, said in others:
            claimed = said.kind == "npc_speech" or bool(_COVER.search(words(line)))
            if clashes(text, line, claimed=claimed):
                return CLASH
    if ready(NOISE) and (loud(text) or people and detect_shift(text, intent) in {"tehdit", "hakaret"}):
        return NOISE
    if people and ready(CLAIM) and _COVER.search(phrase):
        return CLAIM
    if wanted or _BODY_WORK.search(phrase):
        return None  # oyuncunun kendi zarı gelecek
    if just_walks(text):
        return None  # sıradan yürüyüş olay değildir; koşmak, dalmak ya da acele etmek olabilir
    if (
        ready(ROAD)
        and strolls(text)
        and re.search(r"\b(?:yuru|ilerl|gec|gid|gir|dolas|dolan|in|cik|yaklas)\w*yor", phrase)
    ):
        met = sum(1 for entry in log if entry["kind"] in {ROAD, FAME})
        return FAME if known_name and people and met % 2 else ROAD
    return FREE if ready(FREE) and intent.kind in {"action", "npc_speech", "open"} else None


def severity(text, intent, others, *, grudge) -> str:
    phrase = " ".join(words(line) for line in (text, *(line for line, _ in others[-2:])))
    points = bool(_ARMED.search(phrase)) + bool(grudge) + (detect_shift(text, intent) in {"tehdit", "hakaret"})
    points += bool(intent.target_id and intent.target_id.startswith(("guard_", "opponent_")))
    return SEVERITY[min(points, 2)]


def clean_question(value) -> str | None:
    """Modelin sorusu ekrana ve sese çıkar: kısa, sayısız, tırnaksız tek soru. Uymuyorsa None."""
    said = " ".join(str(value or "").split()).strip(" .?!…")
    said = re.sub(r"[,;:]?\s*(?:diye )?(?:bir )?zar at\w*$", "", said, flags=re.IGNORECASE).strip(" .?!…,")
    low, high = QUESTION_CHARS
    if not low <= len(said) <= high or re.search(r"[\d\"“”«»*\n.?!…]|\b(?:zar|dc|hp|none)\b", said, re.IGNORECASE):
        return None
    return said[0].replace("i", "İ").upper() + said[1:]


def kills_player(text: str) -> bool:
    return bool(_KILLS.search(words(_QUOTED.sub(" ", text))))


def without_killing(text: str) -> str:
    parts = re.split(r"(?<=[.!?…])\s+(?![^“”]*”)", text)
    return " ".join(part for part in parts if not kills_player(part))


def opening(message_id: int, question: str, roll: int) -> str:
    number = SPOKEN[roll]
    return (
        f"{LEADS[message_id % len(LEADS)]} {question}? Zar atıyorum… {number[0].replace('i', 'İ').upper()}{number[1:]}."
    )


def without_opening(text: str) -> str:
    """Anlatımın kendisi: model eski zarları kalıp sanıp yenisini kendi uydurmasın."""
    return _PREFIX.sub("", text, count=1).strip() or text


class Interludes:
    def __init__(self, store):
        self.store = store

    def _load(self, db, scene) -> dict:
        return self.store.chapters._load(db, scene).get("interludes", {})

    def _save(self, db, scene, kept):
        whole = self.store.chapters._load(db, scene)
        self.store.chapters._save(db, scene, {**whole, "interludes": kept})

    def prepare(self, scene, player, message_id, text) -> dict | None:
        """Bu hamlede araya girilecekse zarı atar ve saklar. Aynı hamlenin tekrarı aynı zarı bulur."""
        story, move = self.store.adventure.snapshot(scene, player)
        if story is None or move or self.store.rules.pending_check(scene, player):
            return None
        if self.store.rules.fight_running(scene):
            return None
        entities = self.store.chapters.entities(scene, player=player)
        intent = resolve(text, entities)
        seen = self.store.vision.present(scene, player)
        fallen = {npc for npc, hp in self.store.combat_status(scene, player).items() if hp == 0}
        people = [
            entity.id
            for entity in entities
            if entity.id.startswith(("guard_", "companion_", "opponent_", "rescuer_", "worker_"))
            and entity.id not in fallen
            and (seen is None or entity.id in seen)
        ]
        lines = [
            line
            for line in self.store.table_messages(scene, player)
            if line["author"] != "dm" and line["channel"] != "table" and line["id"] < message_id
        ]
        near = self.store.vision.company(scene, player)
        others = [
            (line["text"], resolve(line["text"], entities))
            for line in lines[-4:]
            if line["author"] != player and line["author"] in near
        ]
        with self.store._transaction(write=True) as db:
            kept = self._load(db, scene)
            waiting = kept.get("waiting", {})
            if (held := waiting.get(player)) and held["id"] == message_id:
                return held
            log = [entry for entry in kept.get("log", []) if player in entry["near"]]
            after = log[-1]["id"] if log else 0
            since = sum(1 for line in lines if line["id"] > after) + (1 if log else FIRST)
            deeds = self.store.deeds._load(db, scene)
            kind = occasion(
                text,
                intent,
                others,
                people=people,
                known_name=bool(story.ending or deeds),
                log=log,
                since=since,
            )
            if kind is None:
                return None
            grudge = any(
                deed["kind"] == "zarar" and deed["state"] == "acik" and deed["npc"] in people for deed in deeds
            )
            held = {
                "id": message_id,
                "kind": kind,
                "roll": self.store.dice.d20(),
                "weight": severity(text, intent, others, grudge=grudge),
            }
            self._save(db, scene, {**kept, "waiting": {**waiting, player: held}})
            return held

    def context(self, scene, player, message_id) -> tuple[dict | None, tuple[dict, ...]]:
        """(bu hamlenin zarı, oyuncunun yanında yaşanmış son zarlar)."""
        with self.store._transaction() as db:
            kept = self._load(db, scene)
        held = kept.get("waiting", {}).get(player)
        log = [entry for entry in kept.get("log", []) if player in entry["near"]]
        return held if held and held["id"] == message_id else None, tuple(log[-KNOWN_LIMIT:])

    def broken(self, scene, player) -> frozenset:
        """Zorunlu zarın kestiği sözlerin kimlikleri; o söze başka sahne olayı binmedi."""
        with self.store._transaction() as db:
            log = self._load(db, scene).get("log", [])
        return frozenset(entry["id"] for entry in log if entry["seat"] == player and entry["kind"] != FREE)

    def finish(self, scene, player, held, question, narration):
        """Araya giriş masaya söylendi: sonucu hatırlanır."""
        with self.store._transaction(write=True) as db:
            kept = self._load(db, scene)
            log = kept.get("log", [])
            if any(entry["id"] == held["id"] for entry in log):
                return
            near = list(self.store.vision.near(db, scene, player))
            log.append({**held, "seat": player, "near": near, "asked": question, "told": narration[:OUTCOME_CHARS]})
            waiting = {seat: entry for seat, entry in kept.get("waiting", {}).items() if seat != player}
            self._save(db, scene, {"log": log[-LOG_LIMIT:], "waiting": waiting})

    @staticmethod
    def retire(whole, seat, alias, *, erase):
        """Koltuk boşaldı: yeni oturan öncekinin utancını ve davetini devralmaz."""
        kept = whole.get("interludes")
        if not kept:
            return
        kept.get("waiting", {}).pop(seat, None)
        if erase:
            kept["log"] = [entry for entry in kept.get("log", []) if entry["seat"] != seat]
        for entry in kept.get("log", []):
            entry["near"] = [alias if name == seat else name for name in entry["near"]]
            if entry["seat"] == seat:
                entry["seat"] = alias

    def own(self, scene, player) -> list[dict]:
        """Oyuncunun başına gelenler (veri dökümü için)."""
        with self.store._transaction() as db:
            log = self._load(db, scene).get("log", [])
        return [{key: e[key] for key in ("kind", "roll", "asked", "told")} for e in log if e["seat"] == player]


def notes(held, known) -> dict:
    """DM bağlamına giren alanlar."""
    fields = {}
    if known:
        fields["onceki_araya_girisler"] = [{"soru": e["asked"], "olan": e["told"]} for e in known]
        fields["onceki_araya_giris_kapsami"] = LATER_SCOPE
    if held:
        book = load()[held["kind"]]
        fields["dm_zari"] = {
            "tur": held["kind"],
            "sonuc": book["bantlar"][band(held["roll"])],
            "yon": book["yon"],
            "ciddiyet": held["weight"],
            "ornek_sorular": book["sorular"],
            "onceki_sorular": [entry["asked"] for entry in known],
        }
        fields["dm_zari_kapsami"] = (
            (FREE_SCOPE if held["kind"] == FREE else "")
            + SCOPE
            + (CLASH_SCOPE if held["kind"] in {CLASH, CLAIM} else "")
        )
    return fields


def stage(held, narration, question, *, local) -> tuple[str, str] | None:
    """(masaya çıkacak metin, soru). Serbest anda model soru yazmadıysa araya girilmemiştir."""
    book = load()[held["kind"]]
    if held["kind"] == FREE and (local or not question):
        return None
    question = question or book["sorular"][held["id"] % len(book["sorular"])]
    if local:
        narration = f"{book['yerel'][band(held['roll'])]} {narration}".strip()
    return f"{opening(held['id'], question, held['roll'])}\n{narration}", question


def soured(held) -> bool:
    """Karşıdaki kişi bu zardan sonra oyuncuya soğur mu?"""
    return held["kind"] in {CLASH, CLAIM} and band(held["roll"]) < 2
