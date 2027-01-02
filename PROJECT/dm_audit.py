"""DM çıktı denetimi (yol haritası 3.9–3.11): yayından önce uydurma mekanik sayı, olay sonucu,
özel isim ve secret sızıntısı yakalar.

Tasarım ilkesi: menü yok, oyuncu hayal gücünü kullanır, DM serbest eylemi kabul eder. Bu yüzden
denetim **yalnız** şunları reddeder: (1) olay kaynağında olmayan mekanik sayı (hasar, DC, zar),
(2) sunucunun henüz çözmediği zar/saldırı sonucu iddiası, (3) lore dizininde ve bağlamda
olmayan özel ad, (4) secret/Velutan/emekli ad. Atmosfer, duyu, mecaz ve sıradan sayılar
("üç gün önce") serbesttir; yanlış pozitif oranı ``tools/dm_audit_eval.py`` ile ölçülür.
"""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass

import backstory
import class_powers
import eval_adapter
import goods
import own_past
import srd52
import srd_reference
import whispers
from npc_profiles import card_leaks
from openings import load_openings, opening_for, person_name
from reflex import words
from turn_notes import stranded_for

LOG = logging.getLogger("vaelthar.dm_audit")

#: ``listener(event: dict)``; dm_turn_log turun kaydına yazar. Ham metin taşımaz, yalnız tür.
AUDIT_LISTENER: ContextVar = ContextVar("dm_audit_listener", default=None)

_ONES = {"sifir": 0, "bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_TENS = {
    "on": 10,
    "yirmi": 20,
    "otuz": 30,
    "kirk": 40,
    "elli": 50,
    "altmis": 60,
    "yetmis": 70,
    "seksen": 80,
    "doksan": 90,
}
NUMBER = rf"(?:\d+|(?:(?:{'|'.join(_TENS)})\s+)?(?:{'|'.join(_ONES)})|{'|'.join(_TENS)}|yuz)"
_MECH_NOUN = r"(?:hasar\w*|zarar\w*|can puan\w*|can\b|hp\b|yara puan\w*|vurus puan\w*|puan\w*)"
_MECH_LABEL = (
    r"(?:dc|zorluk(?: sinifi| derecesi)?|zirh sinifi|ac|zar\w*|sonuc\w*|toplam\w*|"
    r"isabet(?: zari)?|bonus|modifier|saldiri zari)"
)

#: "12 hasar", "on iki puan hasar"
_NUM_BEFORE = re.compile(rf"\b({NUMBER})\s+(?:puan\s+)?{_MECH_NOUN}")
#: "DC 15", "zar: 17", "toplam on dokuz"
_NUM_AFTER = re.compile(rf"\b{_MECH_LABEL}\s*(?:[:=]|olarak|geldi|tuttu|attin|atti|attiniz)?\s*({NUMBER})\b")
_DIE = re.compile(r"\bd(?:4|6|8|10|12|20|100)\b|\bnat(?:ural)? ?(?:20|1)\b|\b\d+\s*[+\-]\s*\d+\s*=\s*\d+")

#: Sunucunun henüz çözmediği olay sonuçlarını kesin diye anlatan kalıplar (ikinci tekil/ iddia).
_EVENT_CLAIM = re.compile(
    r"\b(?:isabet\s+ettin|isabet\s+ettiniz|iskaladin|iskaladiniz|hedefi\s+(?:bulamadin|ucurdun)|"
    r"kritik\s+(?:vurus|isabet|basari)\w*|dogal\s+(?:20|yirmi)|dogal\s+(?:1|bir)\b|"
    r"zarin\w*\s+(?:\w+\s+){0,3}(?:geldi|tuttu|yetti|yetmedi)|"
    r"kontrol\w*\s+(?:basarili|basarisiz)|basardin|basaramadin|basarisiz\s+oldun)\b"
)
_SUCCESS_CLAIM = re.compile(r"\b(?:basardin|isabet\s+ettin|kontrol\w*\s+basarili)\b")
_FAILURE_CLAIM = re.compile(r"\b(?:basaramadin|iskaladin|basarisiz\s+oldun|kontrol\w*\s+basarisiz)\b")

_CAP = r"A-ZÇĞİÖŞÜ"
_LOW = r"a-zçğıöşü"
_TOKEN = re.compile(rf"[{_CAP}][\w'’\-]*")
_ALLOWED_CAPS = {"d", "dm", "ooc", "ai", "ks", "dc", "hp", "ac"}
#: Türkçede başlangıç ünsüz kümesi/çift ünsüz/w-x-q gibi yabancı kalıplar: sentez ad şüphesi.
_FANTASY = re.compile(r"[wxq]|th|ck|ae|sch|^[bcdfgkprstvz][rl]|^s[kptmn]|^sh")
_COMMON_LOAN = {
    # "Madde Kırk İki": kural numarası söyleyen kişi ad uydurmuş sayılmaz
    *_ONES,
    *_TENS,
    "madde",
    "kural",
    "cavuslugu",
    "kral",
    "kralice",
    "prens",
    "prenses",
    "tren",
    "grup",
    "plan",
    "stres",
    "spor",
    "trafik",
    "stil",
    "slayt",
    "drama",
    "dram",
    "grafik",
    "kriz",
    "kredi",
    "klan",
    "brans",
    "program",
    "proje",
    "sprey",
    "trompet",
    "tribun",
    "gri",
    "kristal",
    "kristalize",
    "tuz",
    "sis",
    "taslak",
    "tas",
}

#: Gizli yer adlarında da geçen sıradan sözcükler: cümle başında ad değildir ("Zincir gevşek").
_ORDINARY = {"zincir", "dunku", "mahzeni", "galerisi", "sulugu"}


def _rule_words() -> set[str]:
    """Masada English kalan D&D terimleri uydurma özel ad değildir."""
    lists = [spells for kinds in srd52.SPELL_LISTS.values() for spells in kinds.values()]
    labels = [
        *(name for name, _ in srd52.SKILLS.values()),
        *srd52.ORIGIN_FEATS.values(),
        *(name for spells in lists for name in spells.values()),
        *(one["name"] for book in (srd52.SPECIES, srd52.CLASSES, srd52.BACKGROUNDS) for one in book.values()),
        *(trait for one in srd52.SPECIES.values() for trait in one["traits"]),
        *(one["subclass"] for one in srd52.CLASSES.values()),
        *(one["label"] for one in srd52.EQUIPMENT.values()),
        *(one["name"] for one in (*srd_reference.CONDITIONS, *srd_reference.MONSTERS)),
        *(one[0] for one in (*srd_reference.ACTIONS, *srd_reference.COVER, *srd_reference.LIGHT_LEVELS)),
        *(power["label"] for power in class_powers.POWERS.values()),
        *(name for _, _, name, _ in class_powers.FEATURES),
        "Strength Dexterity Constitution Intelligence Wisdom Charisma Advantage Disadvantage Initiative Concentration",
        "Action Bonus Action Reaction Saving Throw Proficiency Expertise Cantrip Spell Slot Hit Points Armor Class",
        "Short Rest Long Rest Heroic Inspiration Opportunity Attack Darkvision Critical Hit",
    ]
    return {word for label in labels for word in words(label).split() if len(word) > 2}


_COMMON_LOAN |= _rule_words()


@dataclass(frozen=True)
class Issue:
    kind: str  # mechanic_number | event_claim | unknown_name | secret_leak | card_leak | ware_leak | whisper_leak | loved_harm | past_leak
    detail: str  # günlüğe yalnız tür yazılır; ayrıntı yeniden deneme notunda kullanılır

    def __str__(self):
        return f"{self.kind}:{self.detail}"


def _to_int(token: str) -> int | None:
    token = token.strip()
    if token.isdigit():
        return int(token)
    if token == "yuz":
        return 100
    total, parts = 0, token.split()
    for part in parts:
        if part in _TENS:
            total += _TENS[part]
        elif part in _ONES:
            total += _ONES[part]
        else:
            return None
    return total


def _context_blob(turn) -> str:
    """Bağlamdaki tüm düz metin: oyuncu sözü, diyalog, hafıza, karakter, bağlam JSON'u."""
    parts = [getattr(turn, "action", "") or ""]
    parts += [text for _, text in getattr(turn, "recent_dialogue", ()) or ()]
    parts += getattr(turn, "told_to", ()) or ()  # oyuncunun bu kişiye söylediği ad uydurma değildir
    parts += [record.content for record in getattr(turn, "memories", ()) or () if hasattr(record, "content")]
    parts += [text for _, text in getattr(turn, "earlier_dialogue", ()) or ()]  # hatırlanan sayı uydurma değildir
    parts += [*(getattr(turn, "told_before", ()) or ()), *(getattr(turn, "wishes", ()) or ())]
    parts += list(getattr(turn, "ooc_notes", ()) or ())
    for field in ("player_character", "v4_public_context", "character_memory", "npc_context", "table_safety", "goods"):
        value = getattr(turn, field, None)
        if value:
            parts.append(json.dumps(value, ensure_ascii=False, default=str))
    for field in ("resolved_check", "resolved_action", "foe_note", "recap", "happened", "hall"):
        if value := getattr(turn, field, None):
            parts.append(json.dumps(value, ensure_ascii=False, default=str))
    if chapter := getattr(getattr(turn, "stage", None), "chapter", None):
        parts.append(json.dumps(chapter, ensure_ascii=False))
    if getattr(turn, "scene", None) is not None:
        opening = opening_for(turn.scene)
        parts += [opening["title"], opening["place"], opening["summary"]]
    try:
        for entity in turn.entities():
            parts.append(" ".join((entity.name, *entity.aliases, entity.state)))
    except Exception:  # noqa: BLE001 - sahnesiz bağlam denetimi düşürmesin
        pass
    odds = getattr(turn, "attack_odds", None)
    if odds is not None:
        parts.append(f"{odds.hit} {odds.critical}" if hasattr(odds, "critical") else str(odds))
    return " ".join(parts)


def allowed_numbers(turn) -> set[int]:
    blob = _context_blob(turn)
    found = {int(n) for n in re.findall(r"\d+", blob)}
    folded = words(blob)
    for match in re.finditer(NUMBER, folded):
        value = _to_int(match.group(0))
        if value is not None:
            found.add(value)
    return found


def mechanic_numbers(text: str, allowed: set[int]) -> list[Issue]:
    plain = words(text)
    issues = []
    for pattern in (_NUM_BEFORE, _NUM_AFTER):
        for match in pattern.finditer(plain):
            value = _to_int(match.group(1))
            if value is not None and value not in allowed:
                issues.append(Issue("mechanic_number", match.group(0)))
    for match in _DIE.finditer(plain):
        issues.append(Issue("mechanic_number", match.group(0)))
    return issues


def event_claims(text: str, turn) -> list[Issue]:
    plain = words(text)
    resolved = getattr(turn, "resolved_check", None)
    issues = []
    for match in _EVENT_CLAIM.finditer(plain):
        claim = match.group(0)
        if resolved is not None:
            same = (_SUCCESS_CLAIM.search(claim) is not None) == bool(resolved.get("success"))
            if (_SUCCESS_CLAIM.search(claim) or _FAILURE_CLAIM.search(claim)) and same:
                continue
        if getattr(turn, "resolved_action", None) and (_SUCCESS_CLAIM.search(claim) or _FAILURE_CLAIM.search(claim)):
            missed = "ıskaladı" in turn.resolved_action
            if (_FAILURE_CLAIM.search(claim) is not None) == missed:
                continue
        issues.append(Issue("event_claim", claim))
    return issues


# --- özel isimler -------------------------------------------------------------------------


def _stems(label: str) -> set[str]:
    return {t for t in words(label).split() if len(t) > 1}


class NameIndex:
    """Lore paketi + sahne bağlamı. ``clue`` kayıtlar yalnız bağlamda geçtiyse serbesttir."""

    def __init__(self, pack: dict | None):
        self.public: set[str] = set()
        self.clue: dict[str, set[str]] = {}
        for entry in (pack or {}).get("entries", ()):
            names = [entry["name"], *entry["aliases"]]
            stems = set().union(*(_stems(n) for n in names))
            if entry["reveal"] == "public":
                self.public |= stems
            else:
                for stem in stems:
                    self.clue.setdefault(stem, set()).add(entry["id"])

    def known(self, token: str, context: set[str]) -> bool:
        if token in context or token in self.public or token in _COMMON_LOAN:
            return True
        # Ek apostrofsuz yazıldıysa ("Selmaya"): bilinen ≥4 harfli kök önek olabilir.
        return any(len(k) >= 4 and token.startswith(k) for k in self.public | context)


def _sentence_initial(text: str, start: int) -> bool:
    head = text[:start].rstrip(" ")
    if not head or head[-1] in "“«\"‘—–:\n":
        return True  # alıntı/ diyalog başı da yeni cümledir
    return head.rstrip("”»\"’)")[-1:] in {"", ".", "!", "?", "…"}


def proper_names(text: str) -> list[tuple[str, bool]]:
    """(ad, cümle_başı_mı) çiftleri. Apostrofla ayrılan ek atılır."""
    found = []
    for match in _TOKEN.finditer(text):
        raw = re.split(r"['’]", match.group(0))[0].strip("-")
        if len(raw) < 2 or raw.lower() in _ALLOWED_CAPS or raw.isupper():
            continue
        found.append((raw, _sentence_initial(text, match.start()), "'" in match.group(0) or "’" in match.group(0)))
    return [(name, initial, apos) for name, initial, apos in found]


def _other_casts(turn) -> set[str]:
    """Başka köşelerde açılan masaların kişileri: adları bilinir ama bu masada kimse tanımaz."""
    here = opening_for(getattr(turn, "scene", None))
    return {
        words(person_name(opening, opening[role]))
        for opening in load_openings().values()
        if opening is not here
        for role in ("guard", "companion")
    }


def unknown_names(text: str, turn, index: NameIndex) -> list[Issue]:
    context = {t for t in words(_context_blob(turn)).split()}
    # Masada daha önce konan ad uydurma değildir: eski adı hatırlayan cevap geri çevrilmesin.
    context |= getattr(turn, "names_said", frozenset())
    if getattr(turn, "scene", None) is not None:
        context.add(words(stranded_for(turn.scene)["name"]))  # mahsur kişi adını ilk kez kendisi söyler
    strangers = _other_casts(turn) - context
    issues = []
    for name, initial, apostrophe in proper_names(text):
        token = words(name)
        if not token or " " in token:
            continue
        if token in strangers:
            issues.append(Issue("unknown_name", name))
            continue
        plain = initial and not apostrophe and token in _ORDINARY
        if token in index.clue and token not in index.public and token not in context and not plain:
            issues.append(Issue("unknown_name", name))  # ipucu kapılı ad: bağlamda geçmeden anılamaz
            continue
        if index.known(token, context):
            continue
        if initial and not apostrophe and not _FANTASY.search(token):
            continue  # cümle başındaki sıradan sözcük (Sis, Yağmur, Kapı)
        issues.append(Issue("unknown_name", name))
    return issues


def secret_leaks(text: str, pack: dict | None = None) -> list[Issue]:
    issues = [Issue("secret_leak", item) for item in eval_adapter.check_player_text(text)]
    return issues


def past_leaks(quote: str, turn) -> bool:
    """Kişi, kendisine hiç söylenmemiş bir yakını ya da oyuncunun geçmişindeki bir adı ağzına alıyor mu?"""
    mine = getattr(turn, "own_record", None)
    if not mine or getattr(turn, "to_table", False):
        return False
    speaker = turn.intent.target_id or getattr(turn, "context_target", None)
    if mine["bond_npc"] and mine["bond_npc"] == speaker:
        return False  # aralarında geçmiş var: bu kişi oyuncuyu gerçekten tanıyor
    heard = " ".join([turn.said_aloud, *turn.heard])
    if (getattr(turn, "character_memory", None) or {}).get("past_touch"):
        mine = {**mine, "lines": tuple(line.lower() for line in mine["lines"]), "bond": ""}  # adı DM bilerek duyuruyor
    try:
        public = {
            part for entity in turn.entities() for name in (entity.name, *entity.aliases) for part in name.split()
        }
    except Exception:  # noqa: BLE001 - sahnesiz bağlam denetimi düşürmesin
        public = set()
    _, index = pack_and_index()
    return own_past.leaks(quote, mine, heard, public | (index.public if index else set()))


# --- ana giriş ----------------------------------------------------------------------------

_PACK = {"loaded": False, "pack": None, "index": None}


def pack_and_index():
    if not _PACK["loaded"]:
        _PACK["loaded"] = True
        try:
            import world_pack

            _PACK["pack"] = world_pack.load_pack()
            _PACK["index"] = NameIndex(_PACK["pack"])
        except Exception as error:  # noqa: BLE001 - paket bozuksa ad denetimi kapanır, sızıntı/sayı sürer
            LOG.error("world_pack yüklenemedi, ad denetimi kapalı: %s", error)
    return _PACK["pack"], _PACK["index"]


def audit(text: str, turn, *, pack: dict | None = None, index: NameIndex | None = None) -> list[Issue]:
    """Anlatım metni için sorun listesi; boş liste = yayınlanabilir."""
    if pack is None and index is None:
        pack, index = pack_and_index()
    issues = secret_leaks(text, pack)
    cards = (getattr(turn, "npc_context", None) or {}).get("profiles")
    issues += [Issue("card_leak", key) for key in card_leaks(text, cards)]
    if goods.giveaway(text, getattr(turn, "goods", None)):
        issues.append(Issue("ware_leak", "sahte"))
    aside = [line for *_, line in getattr(turn, "together", ())]
    if inner := getattr(turn, "inner_voice", None):
        # Masanın bildiği sözler sır değildir: açılış metni, DM'in eski satırları ve oyuncuların söyledikleri.
        opening = [value for value in opening_for(turn.scene).values() if isinstance(value, str)]
        spoken = " ".join([turn.action, *aside, *opening, *turn.heard, *(line for _, line in turn.recent_dialogue)])
        if whispers.repeats(text, inner, spoken):
            issues.append(Issue("whisper_leak", "iç ses"))
    if own := (getattr(turn, "character_memory", None) or {}).get("current_character"):
        lines = [turn.action, *aside, *turn.heard, *(line for _, line in turn.recent_dialogue), own.get("story") or ""]
        if backstory.harms(text, own, "\n".join([*lines, own.get("hook") or "", *(own.get("traits") or {}).values()])):
            issues.append(Issue("loved_harm", "sevilen kişi"))
    if any(past_leaks(quote, turn) for quote in own_past.quotes(text)):
        issues.append(Issue("past_leak", "duyulmamış geçmiş"))
    issues += mechanic_numbers(text, allowed_numbers(turn))
    issues += event_claims(text, turn)
    if index is not None:
        issues += unknown_names(text, turn, index)
    return issues


def retry_note(issues) -> str:
    kinds = {i.kind for i in issues}
    parts = ["Önceki yanıt denetimden geçmedi."]
    if "mechanic_number" in kinds:
        parts.append("Hasar, DC, zar veya toplam gibi sayı yazma; sonucu sunucu çözer.")
    if "event_claim" in kinds:
        parts.append("Zar veya saldırı sonucunu kesinleşmiş gibi anlatma; yalnız gerilimi ve hazırlığı ver.")
    if "unknown_name" in kinds:
        names = ", ".join(sorted({i.detail for i in issues if i.kind == "unknown_name"})[:3])
        parts.append(f"Kayıtta olmayan özel ad uydurma ({names}); yalnız sahnedeki kişileri ve bilinen yerleri an.")
    if "secret_leak" in kinds:
        parts.append("Gizli bilgi verme.")
    if "ware_leak" in kinds:
        parts.append("Malın iyi ya da sahte olduğunu anlatıcı söylemez; yalnız görünen ayrıntıyı ver.")
    if "whisper_leak" in kinds:
        parts.append("Oyuncunun iç sesini masaya söyleme; öbür oyuncular onu duymadı.")
    if "loved_harm" in kinds:
        parts.append(
            "Oyuncunun sevdiği kişiye sahne dışında olmuş bir kötülük yazma; en çok yaklaşan tehlikeyi sezdir."
        )
    if "past_leak" in kinds:
        parts.append(
            "Kişi oyuncunun geçmişini, yakınını ve kimi aradığını bilmiyor: oyuncu ona söylemedi. Bunu hiç anmadan, kendi "
            "derdiyle konuşsun."
        )
    if "card_leak" in kinds:
        parts.append("NPC notunu aynen okuma; kişiyi kendi kısa sözüyle konuştur.")
    return " ".join(parts)


def emit(event: dict) -> None:
    listener = AUDIT_LISTENER.get()
    if listener is not None:
        listener(event)
