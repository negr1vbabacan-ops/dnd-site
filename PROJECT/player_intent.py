"""Conservative local cues for agency and stable scene identity."""

import hashlib
import re
from dataclasses import dataclass

from chapter_book import all_books, book_keys, rivals
from openings import DEFAULT_OPENING, ENEMY_ID, load_openings, opening_for, opening_id
from reflex import words
from turkish_speech import (
    ASKING,
    ASKING_ANYWAY,
    LONG_AGO,
    MINE,
    SUGGESTING,
    TAKING_BACK,
    UNDECIDED,
    calls,
    echo_forms,
    other_object,
    speaks_to,
)


@dataclass(frozen=True)
class Entity:
    id: str
    name: str
    aliases: tuple[str, ...]
    location: str
    state: str
    #: Kişi kartı kimliğinden farklıysa (rakibin mekanik kimliği her açılışta aynıdır).
    card: str = ""


DEFAULT_TARGET = ENEMY_ID
#: Rol başına (HP, AC). Kişiler açılıştan açılışa değişir, dayanıklılıkları değişmez.
ROLE_STATS = {"companion": (12, 14), "guard": (12, 15), "worker": (6, 10)}
#: Baldomar gezgindir: her açılışın yoluna arabasını çeker.
PEDDLER = "worker_peddler"
PEDDLER_STATS = (6, 11)


#: Geçide yolu düşen özgün kişiler. Her masa bunlardan yalnız biriyle karşılaşır (``visitor_for``).
VISITORS = (
    Entity("worker_ambroz", "Ambroz", ("ağıtçı",), "geçit ağzı", "suyun çekilmesini bekliyor"),
    Entity("worker_ziri", "Ziri", ("kurye",), "geçit ağzı", "karşıya geçecek bir yol arıyor"),
    Entity("worker_dorn", "Dorn", ("gece bekçisi", "bekçi"), "geçit ağzı", "sesleri dinliyor"),
    Entity(
        "worker_urda",
        "Urda",
        ("taş ustası", "taş ustasını", "taş ustasına"),
        "geçit ağzı",
        "kemerin taşlarını yokluyor",
    ),
    Entity("worker_marga", "Marga", ("ebe",), "geçit ağzı", "karşı yakaya geçmek için bekliyor"),
)
VISITOR_OBJECTS = {
    "worker_ambroz": "Ambroz'u",
    "worker_ziri": "Ziri'yi",
    "worker_dorn": "Dorn'u",
    "worker_urda": "Urda'yı",
    "worker_marga": "Marga'yı",
}
VISITOR_STATS = {
    "worker_ambroz": (6, 10),
    "worker_ziri": (6, 13),
    "worker_dorn": (9, 11),
    "worker_urda": (11, 10),
    "worker_marga": (8, 10),
}


#: Bölümün geçtiği yerin insanları, yer başına. Masa oraya varınca sahneye girerler (``chapters.py``).
LOCALS = {
    opening: tuple(
        Entity(person["id"], person["name"], tuple(person["aliases"]), person["location"], person["state"])
        for person in book["people"]
    )
    for opening, book in all_books().items()
}
#: (HP, AC); yöre insanı dövüşçü değildir.
LOCAL_STATS = (7, 10)


def local_stats(person: str) -> tuple[int, int]:
    """Bölüm insanının (HP, AC) değeri; silahlı rakibin canı dövüş açılırken gruba göre kurulur."""
    rival = rivals().get(person)
    return (LOCAL_STATS[0], rival["rules"]["armor_class"]) if rival else LOCAL_STATS


#: Belirtme hâli ve dövüş açılışı cümlesi: yolcularınki kodda, yöre insanlarınınki bölüm dosyasında.
GUEST_OBJECTS = VISITOR_OBJECTS | {
    person["id"]: person["object"] for book in all_books().values() for person in book["people"]
}


def possible_guests(scene) -> tuple[Entity, ...]:
    """Bu masanın hikâyesinde adı geçebilecek konuklar: sözün kime ait olduğunu çözmek için, sahnede olmasalar da."""
    return VISITORS + tuple(person for key in book_keys(opening_id(scene)) for person in LOCALS.get(key, ()))


def visitor_for(scene) -> Entity | None:
    """Bu masanın yolcusu: kampanya boyunca aynı kişi, başka masada başkası.

    Beşi de Korvath çevresinin insanıdır; yalnız Karanlık Geçit'e yolları düşer."""
    if scene.scene_id != "alley" or opening_id(scene) != DEFAULT_OPENING:
        return None
    digest = hashlib.sha256(f"{scene.world_id}:{scene.campaign_id}".encode()).digest()
    return VISITORS[digest[0] % len(VISITORS)]


def combat_targets(scene) -> dict[str, tuple[int, int]]:
    """Bu sahnede saldırılabilecek kişiler, rakip hariç."""
    opening = opening_for(scene)
    targets = {opening[role]: stats for role, stats in ROLE_STATS.items()} | {PEDDLER: PEDDLER_STATS}
    visitor = visitor_for(scene)
    return targets | ({visitor.id: VISITOR_STATS[visitor.id]} if visitor else {})


#: Bütün açılışların kişileri. Kimlikler açılışlar arasında tekrar etmez.
NPC_TARGETS = {opening[role]: stats for opening in load_openings().values() for role, stats in ROLE_STATS.items()}
NPC_TARGETS |= {PEDDLER: PEDDLER_STATS, **VISITOR_STATS}
NPC_TARGETS |= {person.id: local_stats(person.id) for people in LOCALS.values() for person in people}


def scene_entities(
    scene, target_fallen: bool, *, similar_name_fixture: bool = False, visitors: tuple[Entity, ...] = ()
):
    """Sahnedeki kişi ve nesneler. ``scene`` bir ``Scene``; yalnız sahne adı verilirse Karanlık Geçit sayılır."""
    if getattr(scene, "scene_id", scene) != "alley":
        return ()
    opening = opening_for(scene)
    entries = tuple(
        Entity(
            item["id"],
            item["name"],
            tuple(item["aliases"]),
            item["location"],
            "yerde, eylem yapamaz" if target_fallen and item["id"] == DEFAULT_TARGET else item["state"],
            opening.get("enemy_card", "") if item["id"] == DEFAULT_TARGET else "",
        )
        for item in opening["entities"]
    )
    entries += visitors
    if similar_name_fixture:
        entries += (
            Entity("rescuer_selin", "Selin", ("kurtarıcı",), "dere kenarı", "yaralıları taşımak için bekliyor"),
        )
    return entries


INTENTS = (
    "question",
    "action",
    "hypothetical",
    "planning",
    "npc_speech",
    "uncertain",
    "correction",
    "out_of_character",
    "open",
)
OOC = re.compile(r"^\s*(?:\(?ooc\)?\b|oyun dışı\b|masa dışı\b)", re.IGNORECASE)
ATTACK = re.compile(r"^saldir$|\b(?:saldiriyo(?:rum|ruz|m|z|rm)|saldirdim|saldir[iu]cam)\b")
STRIKE = re.compile(r"\b(?:vuruyor(?:um|uz)|vuruyo[mz]|vurdum)\b")
# "Suratına şamar vurdum", "tokat attım": açıkça fiziksel saldırı; hedef sözde geçmese de
# son konuşulan kişi hedef sayılır (``with_context_target``).
BLOW = re.compile(
    r"\b(?:samar\w*|tokat\w*|yumruk\w*|tekme\w*)\b[^.!?]*\b"
    r"(?:vur\w*|at(?:iyorum|tim|ti|iyoruz)|indir\w*|patlat\w*|cak\w*|yapistir\w*)\b"
)
#: Bilgi sorusu: "neredeyim", "ne görüyorum", "o kimdir". Konuşma tanıma soru işaretini çoğu kez
#: yazmaz ve "-yorum" bunları eylem gibi gösterir; yine de sorudur.
INFO_QUESTION = re.compile(
    r"\b(?:nere?de(?:y(?:im|iz|di\w*)|sin\w*)?|neresi\w*|kimdir|kimler\w*|kim(?:in)? (?:bu|o|su|var)|(?:bu|o|su) kim|nedir|"
    r"ne(?:ler)?(?: \w+){0,3} (?:goru|duyu|bili|hatirli|seziyo|taniyo|hissedi)\w*(?:yorum|yoruz|yor)|"
    r"ne(?:ler)? (?:var|oldu|oluyor|olmus)|hangi (?:\w+ )?\w+(?:deyim|dayim|teyim|tayim|deyiz|dayiz|teyiz|tayiz))\b"
)
NPC_SPEECH = re.compile(r"\b(?:soyluyorum|diyorum|sesleniyorum|seslenip|emrediyorum|itiraz ediyorum|soruyorum)\b")
PLAYER_VERB = re.compile(r"\b\w+(?:yorsun(?:uz)?|acaksin(?:iz)?|eceksin(?:iz)?)\b")
PLAYER_PAST = re.compile(r"\b(?:cek|don|vur|soyle|inan|karar ver|harca|kork|saldir|kalk|yuru)(?:[dt][iu])n(?:[iu]z)?\b")
UNCOMMITTED_ACT = re.compile(
    r"\b(?:uzanil|dokunul|cekil|calin|egil|saldiril|vurul|alin|harcan|gidil|birakil|baglan)"
    r"(?:diginda|dugunda|digindan|dugundan)\b"
)
PERCEPTION = {
    *("goruyorsun", "goruyorsunuz", "duyuyorsun", "duyuyorsunuz", "seziyorsun", "seziyorsunuz"),
    # Durum ve bilgi: "neredeyim", "karakterim ne biliyor" sorusunun doğal cevabı; eylem değil.
    *("isitiyorsun", "isitiyorsunuz", "hatirliyorsun", "hatirliyorsunuz", "taniyorsun", "taniyorsunuz"),
    *("bulunuyorsun", "bulunuyorsunuz", "duruyorsun", "duruyorsunuz", "biliyorsun", "biliyorsunuz"),
}
#: Duyu anlatımı eylem sayılmaz; duygu atfetmek ("korku hissediyorsun") hâlâ yasaktır.
SENSING = re.compile(
    r"\bfark ediyorsun(?:uz)?\b|"
    r"\b(?<!kendini )(?!(?:kork|ofke|huzur|umut|umud|pisman|suclu|guven|endise|huzun|mutlu|uzgun|sevinc|nefret|kendi|icin\w*)\w*)\w+ "
    r"hissediyorsun(?:uz)?\b"
)
#: Adı söylenmeyen birine sesleniş: "yanımdaki adama soruyorum", "oradakilere sesleniyorum".
_SOMEONE = (
    r"(?:adam|kadin|kisi|insan|yabanci|koylu|nobetci|cocuk|cocug|ihtiyar|yasli|genc|tuccar|kalabalik|kalabalig|"
    r"asker|isci|hanci|biri|birisi|kimse|oradaki|buradaki|cevredeki|etraftaki|yanimdaki|en yakindaki)"
)
UNNAMED = re.compile(rf"\b{_SOMEONE}(?:ler|lar)?(?:y?[ae]|n[ae]|sin[ae]|yl[ae]|l[ae])\b")
ADDRESSING = re.compile(
    r"\b(?:sor|soyl|soyle|de|di|seslen|konus|bagir|fisilda|danis|rica ed|selam ver|anlat)"
    r"(?:uyor|iyor|u?yor|yor|up|ip|dum|dim|acagim|ecegim)\w*"
)


@dataclass(frozen=True)
class Intent:
    kind: str
    target_id: str | None = None
    attack: bool = False


#: "Canını bağışlıyorum": aksansız yazılınca "çanını" ile aynı görünen "can".
_LIFE_ACT = r"(?:bagis|al(?:m[ai]|ir|iyo|dim|abil)|kurtar|aci|yak|yan|esirge|kiy|kast|okuma|tehlike|pahasina|borc|cok sev|sag birak)"
_LIFE = re.compile(
    rf"\bcan(?=(?:i|in|ini|ina|inizi|iniza|larini)\b(?: \w+){{0,2}} {_LIFE_ACT})|(?<=bagisliyorum )can(?=ini\b)"
)


def heard_words(raw: str) -> str:
    """``words`` gibi; ama hayat anlamındaki "can" sahnedeki çanla karışmaz."""
    phrase = words(raw)
    return phrase if "çan" in raw.casefold() else _LIFE.sub("hayat", phrase)


def entity_mentions(raw: str, entities: tuple[Entity, ...]):
    phrase = heard_words(raw)
    hits = []
    for entity in entities:
        positions = []
        for name in (entity.name, *entity.aliases):
            alias = words(name)
            # Match complete names and common Turkish case endings.
            match = re.search(
                rf"\b{re.escape(alias)}(?:ya|ye|yu|yi|a|e|u|i|in|un|nin|nun|dan|den|la|le|yla|yle|na|ne|nda|nde|sina|sine|sini)?\b",
                phrase,
            )
            if match:
                positions.append(match.start())
        if positions:
            hits.append((min(positions), entity))
    return [entity for _, entity in sorted(hits, key=lambda hit: hit[0])]


def _addressed(raw: str, person: Entity) -> bool:
    """Oyuncu bu kişiye konuşuyor mu? Virgül ya da "soruyorum" beklenmez."""
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", raw))  # Selma'ya -> selmaya
    names = {words(name) for name in (person.name, *person.aliases)}
    return any(calls(phrase, name) or speaks_to(phrase, name) for name in names)


_PEOPLE = ("guard_", "companion_", "opponent_", "rescuer_", "worker_")
#: Bir işi değil sözü bildiren, kişiye verilen laf: "söz veriyorum, Orlim."
_VOW = re.compile(
    r"\b(?:soz (?:veriyorum|verdim|olsun)|yemin (?:ederim|ediyorum)|\w+yecegim|\w+yacagim|inan bana|guven bana)\b"
)


def called(raw: str, entities) -> Entity | None:
    """Virgülle, adıyla seslenilen kişi: "Söz veriyorum, Orlim." Başta, sonda ya da cümle arasında olabilir."""
    for sentence in re.split(r"(?<=[.!?…])\s+", raw):
        parts = [words(part) for part in sentence.split(",")]
        for part in (parts[0], parts[-1]) if len(parts) > 1 else ():
            for entity in entities:
                if entity.id.startswith(_PEOPLE) and part in {words(name) for name in (entity.name, *entity.aliases)}:
                    return entity
    return None


def resolve(raw: str, entities: tuple[Entity, ...]) -> Intent:
    phrase = words(raw)
    mentions = entity_mentions(raw, entities)
    if person := called(raw, entities):
        # Adı virgülle söylenen kişi muhataptır; önce anılan başka ad onun yerini almaz.
        mentions = [person, *(entity for entity in mentions if entity.id != person.id)]
    first = mentions[0].id if mentions else None
    first_word = words(mentions[0].name) if mentions else ""
    candidates = [item for item in mentions if item.id in NPC_TARGETS or item.id in {DEFAULT_TARGET, "rescuer_selin"}]
    blow = BLOW.search(phrase)
    if blow and not candidates and other_object(phrase, blow.start()):
        blow = None  # "kapıya tekme atıyorum" kimseye saldırı değildir
    is_attack = bool(ATTACK.search(phrase) or (candidates and STRIKE.search(phrase)) or blow)
    declared = MINE.search(phrase) or ATTACK.search(phrase)
    if OOC.search(raw):
        return Intent("out_of_character")
    correction = TAKING_BACK.search(phrase)
    if correction:
        # "Selma'ya değil hayduda": geçerli olan sonraki addır.
        meant = phrase[correction.end() :]
        revised = entity_mentions(meant.rpartition(" degil ")[2], entities)
        return Intent("correction", revised[0].id if revised else None)
    # Explicit party address takes precedence over "I say" in the same utterance.
    if re.search(r"\b(?:gruba|arkadaslarima|bence|tartisiyoruz|konusuyoruz)\b", phrase):
        return Intent("planning", first)
    if (
        mentions
        and first
        and (
            mentions[0].id.startswith(("guard_", "companion_", "opponent_", "rescuer_", "worker_"))
            and (
                NPC_SPEECH.search(phrase)
                or (person and _VOW.search(phrase))
                or _addressed(raw, mentions[0])
                or (
                    first_word
                    and words(re.split(r"[,!:]", raw, maxsplit=1)[0])
                    in {words(name) for name in (mentions[0].name, *mentions[0].aliases)}
                    and re.search(r"[,!:]", raw)
                )
            )
        )
    ):
        return Intent("npc_speech", first)
    if (
        "?" in raw
        or re.search(r"\b(?:mi|mu)(?:yum|sun|yuz|sunuz)?$", phrase)
        or (not declared and ASKING.search(phrase))
        or (not is_attack and ASKING_ANYWAY.search(phrase))
        or (not is_attack and INFO_QUESTION.search(phrase))
    ):
        return Intent("question", first)
    if (
        SUGGESTING.search(phrase)
        or re.search(r"\b(?:belki|oneriyorum)\b", phrase)
        or re.search(r"\b(?:calmaliyiz|yapmaliyiz|girmeliyiz)\b", phrase)
    ):
        return Intent("planning", first)
    # Suffix matches alone confuse nouns and adjectives with conditional verbs.
    if re.search(
        r"\b(?:ol|yap|git|gel|cek|cal|vur|saldir|gir|cik|bagla|birak|dene|bekle|ac|kapat)"
        r"(?:sak|sek|saydik|seydik)\b",
        phrase,
    ):
        return Intent("hypothetical", first)
    if UNDECIDED.search(phrase) or LONG_AGO.search(phrase):
        return Intent("uncertain", first)
    if is_attack:
        # A person mentioned as well as the opponent may be the intended target.
        return Intent("action", candidates[0].id if len(candidates) == 1 else None, attack=True)
    if declared:
        return Intent("action", first)
    return Intent("open", first)


def unnamed_addressee(raw: str, entities: tuple[Entity, ...]) -> bool:
    """Oyuncu sahnedeki adsız birine mi sesleniyor? Kayıtlı bir kişi anıldıysa hayır."""
    phrase = words(raw)
    people = ("guard_", "companion_", "opponent_", "rescuer_", "worker_")
    if OOC.search(raw) or any(entity.id.startswith(people) for entity in entity_mentions(raw, entities)):
        return False
    return bool(UNNAMED.search(phrase) and ADDRESSING.search(phrase))


ABOUT = re.compile(
    r"\b(?:kimdir|kimmis|kimin nesi|kim (?:bu|o|su)|(?:bu|o|su) kim|hakkinda (?:\w+ ){0,2}ne(?:ler)? bili\w*)\b"
)


def asked_about(raw: str, entities: tuple[Entity, ...]) -> Entity | None:
    """Oyuncu bir kişiyi DM'e mi soruyor ("Selma kimdir")? "Selma, sen kimsin?" kişiye sorudur, sayılmaz."""
    if not ABOUT.search(words(raw)) or NPC_SPEECH.search(words(raw)):
        return None
    people = [
        entity
        for entity in entity_mentions(raw, entities)
        if entity.id in (*NPC_TARGETS, DEFAULT_TARGET)
        and (entity not in VISITORS or words(entity.name) in words(raw))  # yolcunun adı takma adla açılmaz
    ]
    if not people or raw.split(",", 1)[0].strip().casefold() == people[0].name.casefold():
        return None
    return people[0]


def declared_echoes(raw: str) -> frozenset[str]:
    """Oyuncunun kendi söylediği eylemler, ikinci şahısla: "bakıyorum" -> "bakiyorsun"."""
    return echo_forms(words(raw))


#: Tek başına anlam taşımayan dolgu sözler; yalnız bunlardan oluşan söz gerçekten anlaşılmamıştır.
FILLER = frozenset("sey ee eee ii iii hi hmm hm yani iste ya ha he ah oh of off aa sonra ama ve bi bir de da".split())


#: Tek sözcük olsa da cevap olan sözler: NPC'nin sorusuna "Evet" demek anlaşılmaz değildir.
SHORT_ANSWERS = frozenset(
    "evet hayir tamam tamamdir olur olmaz peki yok var hadi haydi dur bekle git gel kos kac sus selam merhaba "
    "elbette tabii tabi kabul anlastik tesekkurler sagol hosca belki".split()
)


def meaningless(raw: str, intent: Intent) -> bool:
    """Açıklama istemeyi hak eden tek durum: boş, yalnız dolgu, yarım kalmış ya da tek başına anlamsız söz."""
    tokens = [token for token in words(raw).split() if token not in FILLER and len(token) > 1]
    if not tokens:
        return True
    if intent.kind == "question" or (len(tokens) < 3 and tokens[0] in SHORT_ANSWERS):
        return False
    # Konuşma tanıma tam cümlenin sonuna da üç nokta koyar; eylem ya da sesleniş yine anlaşılır.
    cut_off = raw.rstrip().endswith(("...", "…")) and intent.kind not in {"action", "npc_speech"}
    return cut_off or (len(tokens) == 1 and intent.kind == "open")


def card_id(scene, npc: str) -> str:
    """Kişinin kart kimliği; rakip dışında kendi kimliğiyle aynıdır."""
    return opening_for(scene).get("enemy_card", npc) if npc == DEFAULT_TARGET else npc


def recent_target(lines, entities) -> str | None:
    """Oyuncunun en son söz ettiği saldırılabilir kişi (en yeni satırdan geriye)."""
    for line in reversed(tuple(lines)):
        for entity in entity_mentions(line, entities):
            if entity.id in NPC_TARGETS or entity.id in {DEFAULT_TARGET, "rescuer_selin"}:
                return entity.id
    return None


def with_context_target(intent: Intent, target_id: str | None) -> Intent:
    """Hedefsiz saldırı ("tokat attım") son konuşulan kişiye bağlanır."""
    if intent.attack and intent.target_id is None and target_id:
        return Intent(intent.kind, target_id, attack=True)
    return intent


def narration_oversteps(text: str, *, uncommitted: bool = False, echoes=frozenset()) -> bool:
    """Screen clear second-person actions in prose. NPC quotes may give orders.

    ``echoes``: the player's own declared verbs; repeating them back assigns nothing new."""
    outside_quotes = re.sub(r'"[^"]*"|“[^”]*”|‘[^’]*’|(?<!\w)\x27[^\x27]*\x27(?!\w)', " ", text)
    normalized = SENSING.sub(" ", words(outside_quotes))
    if uncommitted and UNCOMMITTED_ACT.search(normalized):
        return True
    return bool(PLAYER_PAST.search(normalized)) or any(
        match.group() not in PERCEPTION and match.group() not in echoes for match in PLAYER_VERB.finditer(normalized)
    )
