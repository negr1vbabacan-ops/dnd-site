"""NPC kartları: üç kademe, yalnız sahnedeki NPC için DM bağlamı ve organik yükselme.

Kademeler (NPC-KARARLARI NP02): ``figuran`` kartsızdır, kısa ve düz konuşur; ``tanidik`` huylu ve
hatırlar; ``onemli`` kendi gündemini taşır. Figüranın kartı dosyada hazır bekler ama DM onu ancak
oyuncu o kişiyle bir şey yaşadığında (borç, iyilik, tehdit, yanlış anlaşılma) görür. Yükselme ayrı
bir kayıt tutmaz: NPC'nin bir oyuncuyla ilişki olayı varsa artık figüran değildir.
Bu dosya herkese açık depodadır; kartlara DM sırrı yazılmaz.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from openings import load_openings
from reflex import words

EXTRA = "figuran"
CARD_LIMIT = 2
VOICE_KEYS = {"gender", "delivery", "voice_preset", "fish_voice", "voice_provider", "voice_name"}
#: Oyuncuya kelimesi kelimesine okunmaması gereken kart alanları.
PRIVATE_KEYS = ("goal", "past", "tension", "worry", "misbelief")

NPC_SCOPE = (
    "profiles yalnız sahnedeki tanınmış kişilerin oyunculuk notudur; oyuncu bunları görmez, okuyup aktarma. "
    "goal ve worry kişinin kendi derdidir: oyuncuyu bilgilendirmek için değil, bunun için konuşur; reddedebilir, "
    "pazarlık edebilir, lafı kesip işine dönebilir. rhythm cümlelerinin ritmidir, her replikte duyulsun. habit "
    "sözlü huyudur, birkaç replikte bir geçsin, her cevapta değil. knows bildiğinin sınırıdır; dışını sorarlarsa "
    "bilmediğini kendi ağzıyla söyler. misbelief içtenlikle inandığı yanlıştır: konusu açılırsa "
    "kendi iddiası olarak söyler; anlatıcı bunu ne doğrular ne düzeltir ne de yanıldığını sezdirir. "
    "Derdini ve geçmişini sorulmadan anlatmaz. "
    "figuranlar sıradan insanlardır: sorulana tek kısa, düz cümleyle cevap verirler; hikâye, sır, gizemli bakış, "
    "espri ve süslü jest ekleme. Görmediklerini kesin bilgi gibi söylemezler: kim geçti, kaç kişiydi, ne zaman "
    "oldu gibi kayıtta olmayan olguyu uydurma; 'ben görmedim' ya da 'öyle diyorlar' yeter."
)


def extra_note(name):
    """Kartsız figüran muhatap için not: düz cevap, uydurma tanıklık yok."""
    return (
        f"Bu cevapta {name} konuşuyor; sıradan biri. Tek kısa, düz cümleyle sözlü cevap verir. Kimin geçtiği, kaç kişi "
        "olduğu veya ne zaman olduğu bağlamda yazmıyorsa görmediğini ya da bilmediğini söyler, yolcu veya olay uydurmaz."
    )


def speaker_note(name, card, *, with_habit=True):
    """Muhatabın kartından bu cevap için kısa oyunculuk notu; model uzun kartı değil bunu izliyor."""
    habit = f"Sözlü huy: {card['habit']}" if with_habit else "Sözlü huyunu bu cevapta kullanma, az önce duyuldu."
    return (
        f"Bu cevapta {name} konuşuyor; tırnak içinde en az bir kısa sözü olsun, yalnız jest yetmez. Ritim: {card['rhythm']} {habit} "
        f"Bilgi sınırı: {'; '.join(card['knows'])}. Bilmediği konu sorulursa açıklama yapmaz, bilmediğini kendi "
        f"üslubuyla söyler; sebep, mekanizma veya çözüm uydurmaz. Konu buna değerse kendi kesin inancı olarak "
        f"söylediği yanlış: {card['misbelief']} Bu notun cümlelerini aynen kullanma."
    )


SHIFT_SCOPE = (
    "Oyuncu bir figüranla uğraşıyor. Oyuncunun bu sözü ya da hareketi o kişide gerçekten iz bırakıyorsa npc_shift "
    "alanına borc, iyilik, tehdit veya yanlis_anlama yaz; sıradan soru ve sohbette none yaz."
)

#: İz türü -> (ilişki değişimi, hafızaya yazılan cümle)
SHIFTS = {
    "borc": ("trust", "Bu oyuncu ona bir borç ya da söz bıraktı."),
    "iyilik": ("trust", "Bu oyuncu ona bir iyilik yaptı."),
    "tehdit": ("strain", "Bu oyuncu onu tehdit etti."),
    "yanlis_anlama": ("boundary", "Bu oyuncunun davranışını yanlış anladı ve ondan çekindi."),
}

_CUES = (
    (
        "tehdit",
        re.compile(
            r"\b(?:seni|sizi)\b(?:\s+\w+){0,3}\s+(?:oldurur\w*|gebertir\w*|doverim|pisman ederim|bicerim|bogarim)\b"
            r"|\b(?:canini yakarim|kemiklerini kirarim|bogazini keserim|tehdit ediyorum|pisman olursun)\b"
        ),
    ),
    (
        "borc",
        re.compile(
            r"\b(?:borcum olsun|sana borclu\w*|sonra oderim|borcumu oderim|karsiligini veririm|karsiligini verecegim|"
            r"soz veriyorum|sana soz|geri getirecegim|borc aliyorum|borc istiyorum)\b"
        ),
    ),
    (
        "iyilik",
        re.compile(
            r"\b(?:al bunu|bu senin olsun|sana veriyorum|sana yardim ediyorum|yarasini sariyorum|yarani sariyorum)\b"
            r"|\b(?:altin|gumus|bakir|para|ekmeg|yemeg|suyum|pelerin|battaniye|iksir)\w*(?:\s+\w+){0,2}\s+"
            r"(?:veriyorum|uzatiyorum|paylasiyorum|birakiyorum)\b"
        ),
    ),
)


@lru_cache(maxsize=1)
def load_profiles():
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "NPC_PROFILES.json"
    profiles = json.loads(path.read_text(encoding="utf-8"))
    for opening in load_openings().values():
        profiles.update(opening.get("cards", {}))
    return profiles


def is_extra(npc, promoted=()):
    """Kartsız figüran mı: dosyada figüran ya da hiç kaydı yok ve henüz yükselmemiş."""
    return npc not in promoted and load_profiles().get(npc, {}).get("tier", EXTRA) == EXTRA


def active_profiles(npcs, promoted=()):
    profiles = load_profiles()
    cast = [npc for npc in npcs if npc in profiles and not is_extra(npc, promoted)]
    return {
        npc: {
            key: "tanidik" if key == "tier" and value == EXTRA else value
            for key, value in profiles[npc].items()
            if key not in VOICE_KEYS
        }
        for npc in cast[:CARD_LIMIT]
    }


def scene_cast(people, focus=(), promoted=()):
    """(kartlar, figüran adları). ``people`` yalnız sahnede ve ayakta olanlar; ``focus`` önce gelir."""
    order = {npc: index for index, npc in enumerate(focus)}
    present = sorted(people, key=lambda person: order.get(person.id, len(order)))
    ids = {person.card or person.id: person.id for person in present}
    extras = [person.name for person in people if is_extra(person.card or person.id, promoted)]
    cards = active_profiles(tuple(ids), promoted)
    return {ids[card]: profile for card, profile in cards.items()}, extras


def detect_shift(action, intent):
    """Oyuncunun kesin sözünden borç/iyilik/tehdit izi; soru, plan ve saldırı sayılmaz."""
    if not can_shift(action, intent):
        return None
    phrase = words(action)
    return next((kind for kind, cue in _CUES if cue.search(phrase)), None)


def can_shift(action, intent):
    return bool(
        intent.target_id
        and intent.kind in {"npc_speech", "action", "open"}
        and not intent.attack
        and "?" not in action
        and intent.target_id in load_profiles()
    )


def card_leaks(text, cards):
    """Karttan altı ardışık sözcük (kısa alanda tamamı) aynen anlatıya geçmişse o alanların adları."""
    said = f" {words(text)} "
    leaks = []
    for card in (cards or {}).values():
        for key in PRIVATE_KEYS:
            tokens = words(str(card.get(key, ""))).split()
            size = min(6, len(tokens))
            if size > 3 and any(f" {' '.join(tokens[i : i + size])} " in said for i in range(len(tokens) - size + 1)):
                leaks.append(key)
    return leaks
