"""Conservative local cues for agency and stable scene identity."""

import hashlib
import re
from dataclasses import dataclass

from reflex import words


@dataclass(frozen=True)
class Entity:
    id: str
    name: str
    aliases: tuple[str, ...]
    location: str
    state: str


# Standalone rehearsal profiles, independent of faction and campaign-level NPC sheets.
NPC_TARGETS = {
    "companion_darius": (12, 14),
    "guard_selma": (12, 15),
    "worker_mill": (6, 10),
    "worker_peddler": (6, 11),
    "worker_ambroz": (6, 10),
    "worker_ziri": (6, 13),
    "worker_dorn": (9, 11),
    "worker_urda": (11, 10),
    "worker_marga": (8, 10),
}
DEFAULT_TARGET = "opponent_bandit"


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


def visitor_for(scene) -> Entity | None:
    """Bu masanın yolcusu: kampanya boyunca aynı kişi, başka masada başkası."""
    if scene.scene_id != "alley":
        return None
    digest = hashlib.sha256(f"{scene.world_id}:{scene.campaign_id}".encode()).digest()
    return VISITORS[digest[0] % len(VISITORS)]


def scene_entities(
    scene_id: str, target_fallen: bool, *, similar_name_fixture: bool = False, visitors: tuple[Entity, ...] = ()
):
    if scene_id != "alley":
        return ()
    entries = (
        Entity("guard_selma", "Selma", ("muhafız",), "geçit ağzı", "ana geçidi kapatmayı düşünüyor"),
        Entity("companion_darius", "Darius", ("yoldaş",), "geçit ağzı", "içeridekiler için kaygılı"),
        Entity(
            "opponent_bandit",
            "Haydut",
            ("hedef", "silahlı haydut", "haydud"),
            "iç geçit",
            "yerde, eylem yapamaz" if target_fallen else "silahlı, kaygan geçidi tutuyor",
        ),
        Entity(
            "warning_bell",
            "Uyarı çanı",
            ("çan", "çanı", "çanını", "çanın ipi", "kilisenin çanı"),
            "geçit ağzı",
            "çalışır durumda",
        ),
        Entity("entrance_lantern", "Fener", ("lamba",), "geçit ağzı", "yanıyor"),
        Entity("stream_bed", "Dere yatağı", ("dere",), "geçidin yanı", "yükselen su"),
        Entity(
            "worker_mill", "Değirmen işçisi", ("işçi",), "yüksek yol", "geçitten haber bekliyor ve uyarı çanını tanıyor"
        ),
        Entity(
            "worker_peddler",
            "Baldomar",
            ("Muhterem Baldomar", "Muhterem", "satıcı", "çerçi", "tüccar"),
            "yüksek yol",
            "saçak altında arabasını tuvalle örtmüş, yağmurun dinmesini ve müşteri bekliyor",
        ),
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
ATTACK = re.compile(r"\b(?:saldiriyor(?:um|uz)|saldiriyo[mz]|saldirdim)\b")
STRIKE = re.compile(r"\b(?:vuruyor(?:um|uz)|vuruyo[mz]|vurdum)\b")
# "Suratına şamar vurdum", "tokat attım": açıkça fiziksel saldırı; hedef sözde geçmese de
# son konuşulan kişi hedef sayılır (``with_context_target``).
BLOW = re.compile(
    r"\b(?:samar\w*|tokat\w*|yumruk\w*|tekme\w*)\b[^.!?]*\b"
    r"(?:vur\w*|at(?:iyorum|tim|ti|iyoruz)|indir\w*|patlat\w*|cak\w*|yapistir\w*)\b"
)
DECLARED = re.compile(r"\b\w+(?:yorum|yoruz|yom|yoz)\b")
CORRECTION = re.compile(r"\b(?:vazgectim|hayir demek istedigim|duzeltiyorum|saldirmiyorum|vurmuyorum)\b")
QUESTION = re.compile(r"\b(?:mi|mu|nasil|nedir|nerede|kim|neden|ne olur|mumkun|duyarlar|duyulur)\b")
NPC_SPEECH = re.compile(r"\b(?:soyluyorum|diyorum|sesleniyorum|seslenip|emrediyorum|itiraz ediyorum|soruyorum)\b")
PLAYER_VERB = re.compile(r"\b\w+(?:yorsun(?:uz)?|acaksin(?:iz)?|eceksin(?:iz)?)\b")
PLAYER_PAST = re.compile(r"\b(?:cek|don|vur|soyle|inan|karar ver|harca|kork|saldir|kalk|yuru)(?:[dt][iu])n(?:[iu]z)?\b")
UNCOMMITTED_ACT = re.compile(
    r"\b(?:uzanil|dokunul|cekil|calin|egil|saldiril|vurul|alin|harcan|gidil|birakil|baglan)"
    r"(?:diginda|dugunda|digindan|dugundan)\b"
)
PERCEPTION = {"goruyorsun", "goruyorsunuz", "duyuyorsun", "duyuyorsunuz", "seziyorsun", "seziyorsunuz"}


@dataclass(frozen=True)
class Intent:
    kind: str
    target_id: str | None = None
    attack: bool = False


def entity_mentions(raw: str, entities: tuple[Entity, ...]):
    phrase = words(raw)
    hits = []
    for entity in entities:
        positions = []
        for name in (entity.name, *entity.aliases):
            alias = words(name)
            # Match complete names and common Turkish case endings.
            match = re.search(
                rf"\b{re.escape(alias)}(?:ya|ye|yu|yi|a|e|u|i|in|un|nin|nun|dan|den|la|le|yla|yle|sina|sine|sini)?\b",
                phrase,
            )
            if match:
                positions.append(match.start())
        if positions:
            hits.append((min(positions), entity))
    return [entity for _, entity in sorted(hits, key=lambda hit: hit[0])]


def resolve(raw: str, entities: tuple[Entity, ...]) -> Intent:
    phrase = words(raw)
    mentions = entity_mentions(raw, entities)
    first = mentions[0].id if mentions else None
    first_word = words(mentions[0].name) if mentions else ""
    candidates = [item for item in mentions if item.id in NPC_TARGETS or item.id in {DEFAULT_TARGET, "rescuer_selin"}]
    is_attack = bool(ATTACK.search(phrase) or (candidates and STRIKE.search(phrase)) or BLOW.search(phrase))
    declared = DECLARED.search(phrase)
    if OOC.search(raw):
        return Intent("out_of_character")
    correction = CORRECTION.search(phrase) or re.search(r"\b(?:yok yok|pardon|yok hayir)\b", phrase)
    if correction:
        revised = entity_mentions(phrase[correction.end() :], entities)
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
                or (
                    first_word
                    and phrase.startswith(first_word + " ")
                    and raw.split(",", 1)[0].strip().casefold() == mentions[0].name.casefold()
                )
            )
        )
    ):
        return Intent("npc_speech", first)
    if (
        "?" in raw
        or re.search(r"\b(?:mi|mu)(?:yum|sun|yuz|sunuz)?$", phrase)
        or (not declared and QUESTION.search(phrase))
    ):
        return Intent("question", first)
    if re.search(r"\b(?:belki|oneriyorum)\b", phrase) or re.search(r"\b(?:calmaliyiz|yapmaliyiz|girmeliyiz)\b", phrase):
        return Intent("planning", first)
    # Suffix matches alone confuse nouns and adjectives with conditional verbs.
    if re.search(
        r"\b(?:ol|yap|git|gel|cek|cal|vur|saldir|gir|cik|bagla|birak|dene|bekle|ac|kapat)"
        r"(?:sak|sek|saydik|seydik)\b",
        phrase,
    ):
        return Intent("hypothetical", first)
    if re.search(r"\b(?:karar veremedim|ne yapacagimi bilmiyorum|emin degilim)\b", phrase):
        return Intent("uncertain", first)
    if is_attack:
        # A person mentioned as well as the opponent may be the intended target.
        return Intent("action", candidates[0].id if len(candidates) == 1 else None, attack=True)
    if declared:
        return Intent("action", first)
    return Intent("open", first)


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


def narration_oversteps(text: str, *, uncommitted: bool = False) -> bool:
    """Screen clear second-person actions in prose. NPC quotes may give orders."""
    outside_quotes = re.sub(r'"[^"]*"|“[^”]*”|‘[^’]*’|(?<!\w)\x27[^\x27]*\x27(?!\w)', " ", text)
    normalized = words(outside_quotes)
    if uncommitted and UNCOMMITTED_ACT.search(normalized):
        return True
    return bool(PLAYER_PAST.search(normalized)) or any(
        match.group() not in PERCEPTION for match in PLAYER_VERB.finditer(normalized)
    )
