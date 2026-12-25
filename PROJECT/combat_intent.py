"""Oyuncunun sözünden savaş niyeti: kural tabanlı, yerel, ücretsiz katman.

Yalnız şimdi ve kesin olarak bir kişiyi hedefleyen saldırı savaşı açar. Hedef söylenmezse haydut
varsayılır; Selma, Darius ve işçi yanlışlıkla hedef olmasın diye açıkça söylenmelidir.
Emin olunamayan söz savaş açmaz; olağan DM akışında kalır ve DM ne yapıldığını sorabilir.
"""

import re

from player_intent import DEFAULT_TARGET, NPC_TARGETS, Entity, resolve
from reflex import words
from turkish_speech import other_object

# Tek başına yeterli beyanlar: hedef söylenmese de sahnedeki düşmana yönelir.
CHARGE = re.compile(
    r"^saldir$|\b(?:saldiriyo(?:rum|ruz|m|z|rm)|saldirdim|saldir[iu]cam|saldiriya geciyo(?:rum|ruz|m|z)|"
    r"savasa gir(?:iyorum|iyoruz)|savasi baslatiyo(?:rum|ruz))\b"
)
_NOW = r"(?:[iu]yo(?:rum|ruz|m|z|rm)|[aeiu]?[dt][iu]m|[iu]cam)"
_SWING = rf"(?:sall|savur|sapl|indir|gecir|firlat|at){_NOW}"
# Bu fiiller ancak haydut da anılırsa saldırıdır ("kapıya vuruyorum" değildir).
AIMED = re.compile(
    rf"\b(?:(?:vur|oldur|yumrukl|tekmel|tokatl|bicakl|ates ed|(?:uzerine|ustune) at(?:il|l)|yere (?:dusur|devir|ser|yik)|"
    rf"bir? tane (?:\w+ )?(?:cak|patlat|gecir|yapistir)){_NOW}|"
    r"(?:ok|kilic|hancer|bicag|bicak|balta|mizrag|mizrak|gurz|topuz|yumru|tekme|tokat|samar|fire bolt)\w*"
    rf"(?: \w+)? (?:{_SWING})|(?:kilic|hancer|bicag|bicak|balta|mizrag|mizrak|gurz|topuz)\w* (?:\w+ ){{1,2}}"
    rf"(?:kafa|yuz|surat|karn|gogs|bogaz|kol|baca|omz|sirt|boyn)\w* (?:sapl|indir|gecir|savur){_NOW})\b"
)
# Şimdi olmayan, koşullu, şaka, aktarma ya da rol yapma sözleri.
NOT_NOW = re.compile(
    r"\b(?:gecen (?:oturum|sefer|gece|hafta|gun|yil|kez)\w*|dun|eskiden|gecmiste|ruya\w*|hayal\w*|"
    r"yarin|birazdan|az sonra|ileride|eger|belki|acaba|galiba|sanki|sayet|"
    r"\w{2,}(?:arsa|erse|irsa|irse|ursa|urse|mazsa|mezse|inca|ince|unca|unce)(?:niz|n|lar|ler)?|"
    r"saka|sakadan|sakaciktan|sakasina|yalandan|sozde|guya|diyelim|farz\w*|mis gibi|gibi yap\w*|numarasi|"
    r"ha(?:ha)+|he(?:he)+|nasil|neden|niye|nicin|ne zaman|kime|"
    r"(?:diye|diyorum|diyoruz|dedim|demistim|derken|demek|desem|dersem|sanip|saniyo\w*|saniyor\w*)|"
    r"istiyor\w*|dusunuyor\w*|planliyor\w*)\b"
)
#: Açıkça can almaya yönelik söz. "Vuruyorum", "saldırıyorum" buna girmez; onlar yere serer, öldürmez.
KILL = re.compile(
    rf"\b(?:oldur{_NOW}|oldurmek icin|(?:canini|hayatini|kellesini|kafasini) (?:\w+ )?(?:al|kes|kopar|ucur){_NOW}|"
    rf"(?:isini|onu) (?:\w+ )?(?:bitir|hakl){_NOW}|(?:bogaz|girtla)\w* (?:\w+ )?(?:kes|sapl|des){_NOW}|"
    rf"kalbine (?:\w+ )?(?:sapl|indir){_NOW}|(?:gebert|katled|infaz ed|idam ed){_NOW})\b"
)
#: "Öldürmeden", "canlı yakalıyorum": can almama isteği öldürme sözünden önce gelir.
SPARE = re.compile(
    r"\b(?:oldurm(?:eden|uyo\w*|eye\w*|eyecegim|ek istemi\w*)|canini almadan|bayilt\w*|sersemlet\w*|"
    r"canli (?:\w+ )?(?:ele|yakal)\w*)\b"
)
JOINED = re.compile(r"\b(?:ve|veya|ya da|yada|yahut|hem)\b")
# Düşman olmayan birine saldırı: ad doğrudan fiilin hedefi olmalı, araya yalnız "nasıl" sözleri girebilir.
_HOW = (
    r"(?:(?:hemen|aniden|birden|derhal|yine|tekrar|sert|sertce|dogru|kosup|atilip|"
    r"(?:kilicimi|hancerimi|bicagimi|silahimi|baltami) (?:cekip|kaldirip)|(?!birlikte)\w{2,}(?:la|le|ca|ce)) )*"
)
_BLOWS = r"(?:yumru|tekme|tokat|samar)\w*(?: \w+)? (?:at|savur|indir|gecir)"
_MISSILES = r"(?:ok|fire bolt)\w* (?:at|firlat)"
_BLADES = r"(?:kilic|hancer|bicag|bicak|balta|mizrag|mizrak|gurz|topuz)\w* (?:savur|sapl|indir|gecir)"
_SPOT = r"(?:kafa|yuz|surat|karn|gogs|bogaz|cene|burn)\w*"
AT_PERSON = re.compile(
    rf"^(?:(?:y|n)?[ae] {_HOW}(?:{CHARGE.pattern}|(?:vur|ates ed|{_BLOWS}|{_MISSILES}|{_BLADES}){_NOW}\b)"
    rf"|(?:y|n)?[iu] {_HOW}(?:oldur|yumrukl|tekmel|tokatl|bicakl){_NOW}\b"
    rf"|n?[iu]n (?:(?:uzerine|ustune) atl{_NOW}\b"
    rf"|{_SPOT} {_HOW}(?:vur|{_BLOWS}|{_BLADES}){_NOW}\b))"
)
QUOTED = re.compile(r'"[^"]*"|“[^”]*”|«[^»]*»')


def _positions(phrase: str, entity: Entity) -> list[int]:
    return [
        match.start()
        for name in (entity.name, *entity.aliases)
        for match in re.finditer(
            rf"\b{re.escape(words(name))}(?:lar|ler)?(?:ya|ye|yu|yi|a|e|u|i|in|un|nin|nun|dan|den)?\b", phrase
        )
    ]


def _attacks_person(phrase: str, entity: Entity) -> bool:
    names = sorted({words(name) for name in (entity.name, *entity.aliases)}, key=len, reverse=True)
    return any(
        AT_PERSON.match(phrase[match.end() :])
        for name in names
        for match in re.finditer(rf"\b{re.escape(name)}", phrase)
    )


def fight_target(raw: str, entities: tuple[Entity, ...], enemy: str = DEFAULT_TARGET) -> str | None:
    """Bu söz savaşı şimdi başlatıyorsa kime karşı? Başlatmıyorsa None. ``enemy``: ad geçmezse kastedilen."""
    spoken = QUOTED.sub(" ", raw)
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", spoken))  # Haydut'a -> hayduta
    if resolve(spoken, entities).kind != "action" or NOT_NOW.search(phrase):
        return None
    if _attacks_foe(phrase, entities, enemy):
        return enemy
    other = next((entity for entity in entities if entity.id == DEFAULT_TARGET != enemy), None)
    if other and _positions(phrase, other) and _attacks_foe(phrase, entities):
        return DEFAULT_TARGET
    people = [entity for entity in entities if entity.id in NPC_TARGETS and _attacks_person(phrase, entity)]
    if len(people) != 1:
        return None
    # "Hayduda ve Selma'ya saldırıyorum": iki hedef birden, kime olduğu belli değil.
    others = (e for e in entities if e.id != people[0].id and (e.id in NPC_TARGETS or e.id == DEFAULT_TARGET))
    if JOINED.search(phrase) and any(_positions(phrase, entity) for entity in others):
        return None
    return people[0].id


#: Savaş sürerken hedef zaten bellidir; "vuruyorum" tek başına yeter.
SWING = re.compile(rf"\b(?:vur|ates ed){_NOW}\b")
SPELL = re.compile(r"\b(?:fire bolt|ates oku|ates topu)\w*")
GUARD = re.compile(
    r"\b(?:savunuyo(?:rum|m)|(?:savunmaya|gard|siper) (?:geciyo|aliyo)(?:rum|m)|savunmada (?:kaliyo|bekliyo)(?:rum|m)|"
    r"kendimi (?:savunuyo|koruyo)(?:rum|m))\b"
)
#: Class gücünün adı söylenir ya da Türkçesiyle anlatılır. Hakkı ve class'ı motor denetler.
POWER_SAID = {
    "rage": re.compile(
        rf"\b(?:rage|reyc)\w*|\b(?:ofkelen|cilgina don){_NOW}\b|\b(?:ofkem|gazab)\w* (?:\w+ )?(?:birak|sal){_NOW}\b"
    ),
    "reckless": re.compile(r"\breckless\w*|\b(?:pervasizca|gozumu karartip|gozum kararmis) \w+"),
    "flurry": re.compile(rf"\bflurry\w*|\byumruk yagdir{_NOW}\b"),
    "martial_arts": re.compile(r"\bmartial arts?\b|\b(?:bir|ikinci) yumruk daha\b"),
    "sacred_weapon": re.compile(rf"\bsacred weapon\w*|\bsilahimi kutsa{_NOW}\b|\bsilahimi kutsuyo(?:rum|m)\b"),
    "scorching_ray": re.compile(r"\b(?:scorching ray|ates isin)\w*"),
    "shatter": re.compile(r"\bshatter\w*"),
}


def power_said(phrase: str) -> str | None:
    return next((power for power, said in POWER_SAID.items() if said.search(phrase)), None)


#: Dövüşten çıkmak. Bir adım geri atmak ya da yana kaçılmak çekilmek değildir.
RETREAT = re.compile(
    rf"\b(?:geri(?:ye)? cekil{_NOW}|(?:savastan|dovusten|kavgadan) (?:\w+ )?(?:cekil|cik|kac|ayril){_NOW}|"
    rf"(?:arkami|sirtimi) donup (?:\w+ )?(?:kac|kos|git|gid){_NOW}|kac{_NOW}|(?:kosarak )?uzaklas{_NOW}|"
    rf"(?:kosarak|kosa kosa) (?:\w+ )?(?:cik|git|gid|kac){_NOW})\b"
)
PASS = re.compile(
    r"\b(?:sirami (?:bitiriyo|geciyo|saliyo|veriyo)(?:rum|m)|pas geciyo(?:rum|m)|"
    r"(?:silahimi|kilicimi) (?:indiriyo|birakiyo)(?:rum|m)|(?:saldirmayi|dovusmeyi|savasmayi) (?:birakiyo|kesiyo)(?:rum|m))\b"
)


#: Dövüşün ortasında can bağışlamak ya da teslim olmasını istemek.
MERCY = re.compile(
    r"\b(?:can(?:ini|inizi) (?:\w+ )?bagisl(?:iyo|ar|aya|ad)\w*|bagisliyo(?:rum|m) (?:seni|canini)|"
    r"(?:seni|onu) (?:\w+ )?(?:bagisliyo|birakiyo|oldurmeyece|oldurmuyo|oldurmem)\w*|"
    r"teslim ol(?:un|ur mu\w*|sana|abilirsin)?|vazgec(?:in|sene|ebilirsin)?|oldurm(?:eyecegim|ek istemiyo\w*)|"
    r"(?:silah|asa|kilic|kilig|bicag|balta|hancer|yay|kazma)\w*(?:ni|ini|ini yere) (?:yere )?(?:birak|indir|at)(?:sana|in)?|"
    r"(?:savas|dovus|vurus|kavga)\w* (?:etmek )?istemiyo\w*|(?:saldirmayi|dovusmeyi|savasmayi|vurmayi) (?:birakiyo|kesiyo)\w*|"
    r"(?:silahimi|kilicimi|baltami|hancerimi|yayimi) (?:yere )?(?:indiriyo|birakiyo|kinina)\w*|"
    r"(?:birakmasini|teslim olmasini|gitmesini|vazgecmesini|durmasini) (?:soylu|isti|emred)\w*|git(?:sene|ebilirsin| buradan| hadi)|birak(?:in|iyorum)? gitsin|cek(?:il)? git|bitirelim bunu|yeter (?:artik|bu kadar))\b"
)


def offers_mercy(raw: str, entities: tuple[Entity, ...]) -> bool:
    """Oyuncu dövüşü şimdi, rakibi öldürmeden bitirmek mi istiyor?"""
    spoken = QUOTED.sub(" ", raw)
    if resolve(spoken, entities).kind in {"out_of_character", "hypothetical", "planning"}:
        return False
    return bool(MERCY.search(words(raw))) and not wants_blood(raw)


def wants_blood(raw: str) -> bool:
    """Oyuncu bu sözle öldürmek istediğini açıkça söyledi mi?"""
    phrase = words(QUOTED.sub(" ", raw))
    return bool(KILL.search(phrase)) and not SPARE.search(phrase) and not NOT_NOW.search(phrase)


def attack_kind(raw: str) -> str:
    return "fire_bolt" if SPELL.search(words(raw)) else "attack"


def combat_order(raw: str, entities: tuple[Entity, ...], foe: str) -> str | None:
    """Süren savaşta söylenen kesin hamle: attack, fire_bolt, dodge, retreat, end ya da class gücü; belirsizse None."""
    spoken = QUOTED.sub(" ", raw)
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", spoken))
    intent = resolve(spoken, entities)
    if intent.kind != "action" or NOT_NOW.search(phrase):
        return None
    if PASS.search(phrase):
        return "end"
    if RETREAT.search(phrase):
        return "retreat"
    if power := power_said(phrase):
        return power
    named = {
        entity.id
        for entity in entities
        if (entity.id in NPC_TARGETS or entity.id == DEFAULT_TARGET) and _positions(phrase, entity)
    }
    if GUARD.search(phrase) and not named:
        return "dodge"
    if named:
        aimed = fight_target(raw, entities) == foe or intent.attack and intent.target_id == foe
    else:
        verb = CHARGE.search(phrase) or AIMED.search(phrase) or SWING.search(phrase) or KILL.search(phrase)
        aimed = intent.attack or bool(verb) and not other_object(phrase, verb.start())
    return attack_kind(raw) if aimed else None


def heard_once(orders: list[str | None], kinds: list[str]) -> str | None:
    """Mikrofonun seçenekleri tek hamlede birleşiyor mu? Bozuk duyulan (open) seçenek oy sayılmaz;
    soru, vazgeçme ya da başka bir hamle duyulduysa hamle kesin değildir."""
    first = orders[0]
    if first is None or any(o != first and (o is not None or kind != "open") for o, kind in zip(orders, kinds)):
        return None
    return first


def _attacks_foe(phrase: str, entities: tuple[Entity, ...], enemy: str = DEFAULT_TARGET) -> bool:
    """Sahnede ayakta duran rakibe, şimdi?"""
    foe = next((entity for entity in entities if entity.id == enemy), None)
    if foe is None:
        return False
    charge = CHARGE.search(phrase)
    verb = charge or AIMED.search(phrase) or KILL.search(phrase)
    if not verb:
        return False
    people = [
        (position, entity.id)
        for entity in entities
        if entity.id == DEFAULT_TARGET or entity.id in NPC_TARGETS or entity.id == "rescuer_selin"
        for position in _positions(phrase, entity)
    ]
    if not people:
        return bool(charge) and not other_object(phrase, verb.start())
    # "Selma'yı korumak için hayduda saldırıyorum": hedef, fiile en yakın kişidir.
    before = sorted(item for item in people if item[0] < verb.start())
    position, target = before[-1] if before else min(people)
    if target != enemy:
        return False
    others = [item[0] for item in before if item[1] != enemy]
    if others and JOINED.search(phrase[max(others) : position]):
        return False  # "Selma'ya ve hayduda": kimin hedef olduğu belli değil
    last = phrase[: verb.start()].split()[-1:]
    named = last and any(start == phrase[: verb.start()].rstrip().rfind(last[0]) for start, _ in before)
    return bool(named) or not other_object(phrase, verb.start())
