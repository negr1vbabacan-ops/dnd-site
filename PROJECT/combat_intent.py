"""Oyuncunun sözünden savaş niyeti: kural tabanlı, yerel, ücretsiz katman.

Yalnız şimdi ve kesin olarak bir kişiyi hedefleyen saldırı savaşı açar. Hedef söylenmezse haydut
varsayılır; Selma, Darius ve işçi yanlışlıkla hedef olmasın diye açıkça söylenmelidir.
Emin olunamayan söz savaş açmaz; olağan DM akışında kalır ve DM ne yapıldığını sorabilir.
"""

import re

from player_intent import DEFAULT_TARGET, NPC_TARGETS, Entity, resolve
from reflex import words
from turkish_speech import MINE, other_object

# Tek başına yeterli beyanlar: hedef söylenmese de sahnedeki düşmana yönelir.
CHARGE = re.compile(
    r"^saldir$|\b(?:saldiriyo(?:rum|ruz|m|z|rm)|saldirdim|saldir[iu]cam|saldiriya geciyo(?:rum|ruz|m|z)|"
    r"savasa gir(?:iyorum|iyoruz)|savasi baslatiyo(?:rum|ruz))\b"
)
_NOW = r"(?:[iu]yo(?:rum|ruz|m|z|rm)|[aeiu]?[dt][iu]m|[iu]cam)"
_SWING = rf"(?:sall|savur|sapl|indir|gecir|firlat|at){_NOW}"
# Bu fiiller ancak haydut da anılırsa saldırıdır ("kapıya vuruyorum" değildir).
AIMED = re.compile(
    rf"\b(?:(?:vur|oldur|yumrukl|tekmel|tokatl|bicakl|isir|pencel|ates ed|(?:uzerine|ustune) at(?:il|l)|yere (?:dusur|devir|ser|yik)|"
    rf"bir? tane (?:\w+ )?(?:cak|patlat|gecir|yapistir)){_NOW}|"
    r"(?:ok|kilic|hancer|bicag|bicak|balta|mizrag|mizrak|gurz|topuz|yumru|tekme|tokat|samar|fire bolt|eldritch(?: blast)?|smite|kutsal darbe)\w*"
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
#: Az önce olanı anlatan söz yeni hamle değildir.
JUST_DID = re.compile(r"\b(?:az once|demin|deminden|zaten) (?:\w+ ){0,3}\w+[dt][iu]m\b")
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
_MISSILES = r"(?:ok|fire bolt|eldritch(?: blast)?)\w* (?:at|firlat)"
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
SWING = re.compile(rf"\b(?:vur|ates ed|isir|pencel){_NOW}\b")
SPELL = re.compile(r"\b(?:fire bolt|ates oku|alev oku|ates topu)\w*")
GUARD = re.compile(
    r"\b(?:savunuyo(?:rum|m)|(?:savunmaya|gard|siper) (?:geciyo|aliyo)(?:rum|m)|savunmada (?:kaliyo|bekliyo|duruyo)(?:rum|m)|"
    r"(?:gardimi|savunma pozisyonu) (?:\w+ )?aliyo(?:rum|m)|(?:savunma|bloke?) yapiyo(?:rum|m)|"
    r"(?:korunuyo|savusturuyo|blokl[iu]yo|kaciniyo)(?:rum|m)|kaciniyo(?:rum|m)|dodge(?: \w+)? (?:yapiyo|atiyo|kullaniyo|aliyo)(?:rum|m)|"
    r"kendimi (?:savunuyo|koruyo)(?:rum|m)|(?:savunma|defans|defensive|gard) (?:stance|durus|pozisyon)\w* (?:\w+ )?(?:aliyo|geciyo|giriyo)(?:rum|m))\b|^dodge$"
)
#: "Battle stance alıyorum": kuralda karşılığı olmayan, sıra harcamayan bir duruş. Korunmak Dodge'dur.
STANCE = re.compile(
    r"\b(?:battle|combat|fighting|savas|dovus|saldiri|bat[iu]l) (?:stance|stans|sten[cs]|durus|pozisyon)\w*"
    r"(?: (?:\w+ )?(?:al|gec|gir)(?:iyo(?:rum|m)|dim|tim|eyim|ayim))?$"
)
#: Kalkanı kaldırmak, aynı sözde bir darbe yoksa savunmadır.
SHIELD = re.compile(rf"\bkalkan\w* (?:\w+ ){{0,2}}(?:kaldir(?:ip\b|{_NOW}\b)|(?:saklan|sigin|gizlen|siper ed){_NOW}\b)")
#: Rakibe yönelen güçler; ötekiler oyuncunun kendisine ya da silahınadır.
STRIKING = {
    "divine_spark",
    "magic_missile",
    "guiding_bolt",
    "thunderwave",
    "quickened_spell",
    "reckless",
    "scorching_ray",
    "shatter",
    "divine_smite",
    "action_surge",
    "eldritch_blast",
}
#: Class gücünün adı söylenir ya da Türkçesiyle anlatılır. Hakkı ve class'ı motor denetler.
POWER_SAID = {
    "rage": re.compile(
        rf"\b(?:rage|reyc)\w*|\bofkelenip\b|\b(?:ofkelen|cilgina don){_NOW}\b|\b(?:ofkem|gazab)\w* (?:\w+ )?(?:birak|sal){_NOW}\b"
    ),
    "reckless": re.compile(r"\breckless\w*|\b(?:pervasizca|gozumu karartip|gozum kararmis) \w+"),
    "flurry": re.compile(rf"\bflurry\w*|\byumruk yagdir{_NOW}\b"),
    "martial_arts": re.compile(r"\bmartial arts?\b|\b(?:bir|ikinci) yumruk daha\b"),
    "cure_wounds_2": re.compile(
        r"\b(?:2|iki|ikinci) seviye cure wounds\w*|\bcure wounds\w* (?:2|iki|ikinci) seviye\w*"
    ),
    "sacred_weapon": re.compile(rf"\bsacred weapon\w*|\bsilahimi kutsa{_NOW}\b|\bsilahimi kutsuyo(?:rum|m)\b"),
    "scorching_ray": re.compile(r"\b(?:scorching ray|ates isin)\w*"),
    "shatter": re.compile(r"\bshatter\w*"),
    "divine_smite": re.compile(r"\b(?:divine smite|smite|smayt)\w*|\bkutsal (?:darbe|vurus)\w*"),
    "action_surge": re.compile(
        rf"\b(?:action surge|aksiyon surge)\w*|\b(?:iki (?:kez|kere|defa)|ust uste|arka arkaya) (?:\w+ )?(?:vur|saldir){_NOW}\b"
    ),
    "eldritch_blast": re.compile(r"\b(?:eldritch|eldric)\w*"),
    "second_wind": re.compile(
        rf"\bsecond wind\w*|\b(?:kendimi|nefesimi|solugumu|gucumu) (?:\w+ )?top(?:ar)?l(?:ayip|{_NOW})\b"
    ),
    "lay_on_hands": re.compile(
        rf"\blay on hands?\w*|\bellerimi (?:\w+ ){{0,3}}(?:koy|bastir)(?:up|ip|{_NOW})\b|"
        rf"\belimi (?:\w+ )?yara\w* (?:\w+ )?(?:koy|bastir)(?:up|ip|{_NOW})\b"
    ),
    "hunters_mark": re.compile(
        rf"\bhunter ?s? mark\w*|\bavci isaret\w*|\b(?!kapi|duvar|yol|yer|harita|agac|tas)\w+[iu] (?:\w+ )?isaretl(?:eyip|{_NOW})\b"
    ),
    "bardic_inspiration": re.compile(rf"\bbardi[ck] insp\w*|\bilham ver{_NOW}\b|\byureklendir{_NOW}\b"),
    "divine_spark": re.compile(r"\bdivine spark\w*|\bkutsal kivilcim\w*"),
    "preserve_life": re.compile(r"\bpreserve life\w*"),
    "wild_shape": re.compile(
        rf"\bwild shape\w*|\b(?:kurda|kurt sekline|hayvana) (?:\w+ )?don(?:us)?{_NOW}\b|\bkurt ol{_NOW}\b|"
        rf"\b(?:kendi|insan|eski) \w+ (?:geri )?don(?:us)?{_NOW}\b"
    ),
    "innate_sorcery": re.compile(
        rf"\binnate sorcer\w*|\bicimdeki (?:buyu|guc)\w* (?:\w+ )?(?:uyandir|birak|sal){_NOW}\b"
    ),
    "quickened_spell": re.compile(r"\bquicken\w*"),
    "magic_missile": re.compile(r"\bmagic missile\w*|\b(?:buyulu|sihirli) (?:ok|mermi|fuze)\w*"),
    "guiding_bolt": re.compile(r"\bguiding bolt\w*"),
    "thunderwave": re.compile(r"\bthunder ?wave\w*|\bgok gurultusu dalga\w*"),
    "steady_aim": re.compile(rf"\bsteady aim\w*|\bnisan al{_NOW}\b"),
}
#: Tek başına söylenen güç adı: "Second Wind!"
CALLED = re.compile(
    r"rage|reckless attack|martial arts|flurry of blows|sacred weapon|scorching ray|shatter|divine smite|action surge|"
    r"second wind|lay on hands|hunter ?s? mark|eldritch blast|bardic inspiration|divine spark|preserve life|wild shape|"
    r"innate sorcery|quickened spell|steady aim|magic missile|guiding bolt|thunder ?wave"
)
#: "Rage kullanmıyorum"
REFUSED = re.compile(r"\b(?!tamam\b)\w{2,}m(?:[iu]yo(?:rum|ruz|m|z)|[ae]y[ae]c[ae]\w+|[ae]m|[ae]d[iu][mk])\b")
#: "İyileştiriyorum": hangisini biliyorsa, önce bonus action olan.
HEAL = re.compile(rf"\b(?:cure wounds\w*|(?:iyilestir|sifa (?:\w+ )?ver|yara\w* (?:\w+ )?(?:sar|kapat)){_NOW}\b)")
HEALS = ("lay_on_hands", "cure_wounds")
_CURE = re.compile(r"\bcure wounds")


def power_said(phrase: str, known=None) -> str | None:
    """``known``: karakterin güçleri; verilirse bilmediği gücün sözü düz hamle sayılır."""
    for power, said in POWER_SAID.items():
        if (known is None or power in known) and said.search(phrase):
            return power
    if known and "cure_wounds" in known and _CURE.search(phrase):
        return "cure_wounds"
    return next((heal for heal in HEALS if known and heal in known), None) if HEAL.search(phrase) else None


#: "Arkadaşıma", "yoldaşımı": adı söylenmeyen yol arkadaşı.
FRIEND = re.compile(r"\b(?:arkadas|yoldas|dost|yol arkadas)i[mn]\w*|\byanimdaki\w*")


def healed(raw: str, others: dict[str, str]) -> tuple[str | None, bool]:
    """Şifanın kime gittiği: (koltuk, belli mi). ``others``: koltuk -> ad; kimse anılmadıysa oyuncunun kendisi."""
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", raw))
    if re.search(r"\bkendi(?:m|me|mi|min)\b", phrase):
        return None, True
    # Ad ilk sözüyle ve ekiyle anılır: "Kaya'yı", "Kaya Demir'e".
    named = [
        seat for seat, name in others.items() if re.search(rf"\b{re.escape(words(name).split()[0])}\w{{0,4}}\b", phrase)
    ]
    if not named and FRIEND.search(phrase):
        named = list(others)
    return (named[0] if len(named) == 1 else None), len(named) < 2 and bool(named or not FRIEND.search(phrase))


#: Herkesin yapabildiği, sözle söylenen hamleler.
PLAIN_MOVES = {
    "potion": re.compile(rf"\b(?:iksir|potion)\w* (?:\w+ ){{0,2}}(?:ic|icir|ver|kullan|dik){_NOW}\b"),
    "breath_weapon": re.compile(
        rf"\bbreath weapon\w*|\b(?:ates|alev|asit|buz|zehir|yildirim|simsek|nefes)\w* (?:\w+ )?(?:puskur|uflu|ufl|kus)t?{_NOW}\b"
    ),
    "disengage": re.compile(r"\bdisengage\w*"),
    "stand": re.compile(rf"\b(?:ayaga kalk|yerden kalk|dogrul){_NOW}\b"),
    "shove": re.compile(
        rf"\b(?:(?:onu|yere) (?:\w+ )?it|omuz (?:\w+ )?(?:at|vur)|omuzl|celme (?:\w+ )?tak|(?:onu )?yere (?:devir|dusur|yik)|"
        rf"kalkan\w* (?:\w+ )?(?:yuklen|cullan)){_NOW}\b"
    ),
    "help": re.compile(
        rf"\b(?:dikkatini (?:\w+ )?(?:dagit|cek)|(?:onu|rakibi) (?:\w+ )?oyal|(?:ustume|uzerime|kendime) (?:\w+ )?cek|"
        rf"(?:arkadas|yoldas|dost)\w* (?:\w+ )?yardim ed){_NOW}\b"
    ),
}
_WEAPON = r"(?:kilic|kilig|hancer|bicag|bicak|balta|mizrag|mizrak|gurz|topuz|yay|asa|silah|kalkan)\w*"
#: Sırayı harcamayan fiiller: konuşmak, bakmak, düşünmek, yer değiştirmek, silah çekmek, hâlini anlatmak (SRD 5.2.1:
#: söz, hareket ve bir eşyaya dokunmak eylem yemez). Kuşkulu söz bedava sayılır: yanlış duyuş sıra yakmasın.
FREE_ACT = re.compile(
    r"(?:^| )(?:bak|gor|dinle?|duy|kokla?|dusun|hatirla?|anla?|bil|san|ist|iste|izle?|incele?|suz|fark ed|hissed|merak ed|goz at|"
    r"konus|soyle?|sor|d|de|bagir|haykir|fisilda?|seslen|cagir|yalvar|mirildan|kufr ?ed|kufret|"
    r"(?:alay|tehdit|ikna|rica|itiraz|kabul|devam|dua|yemin|teklif|tesekkur|takip) e[dt]|ozur dile?|selam ver|cevap ver|"
    r"yaklas|yuru|kos|ilerle?|gid|git|gel|gec|don|yanas|sokul|cekil|egil|dikil|kalk|dogrul|dur|bekle?|hazirlan|adim at|"
    r"gul|gulumse|gulums|sirit|agla?|kork|titre?|terle?|yutkun|yorul|sevin|uzul|kiz|sinirlen|ofkelen|nefes al|kan|ol|"
    r"(?:basimi|kafami) salla?|omuz silk|goz kirp|al|birak|(?:tamam|onu|bunu|oyle|boyle) yap|"
    rf"{_WEAPON} (?:\w+ )?(?:cek|tut|kaldir|kavra?|sik|dogrult|hazirla?))"
    r"(?:[iu]?yo\w*|[dt][iu][mk]|y?[iu]c[ae]\w*|y?[ae]c[ae]\w*|y?[ae]y[iu]m|y?[ae]l[iu]m)$"
)


def busy_move(raw: str, entities: tuple[Entity, ...]) -> bool:
    """Oyuncu dövüşün ortasında, saldırı ya da güç olmayan ama sırasını dolduran bir iş mi yapıyor?"""
    spoken = QUOTED.sub(" ", raw)
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", spoken))
    if "?" in raw or resolve(spoken, entities).kind != "action" or NOT_NOW.search(phrase) or REFUSED.search(phrase):
        return False
    phrase = _LETS.sub(" ", phrase)  # "kaçalım" arkadaşa öneridir, iş değildir
    done = [" ".join(phrase[: verb.end()].split()[-3:]) for verb in MINE.finditer(phrase)]
    return any(not FREE_ACT.search(act) for act in done)


#: Dövüşten çıkmak. Bir adım geri atmak ya da yana kaçılmak çekilmek değildir.
RETREAT = re.compile(
    rf"\b(?:geri(?:ye)? cekil{_NOW}|(?:savastan|dovusten|kavgadan) (?:\w+ )?(?:cekil|cik|kac|ayril){_NOW}|"
    rf"(?:arkami|sirtimi) donup (?:\w+ )?(?:kac|kos|git|gid){_NOW}|kac{_NOW}|(?:kosarak )?uzaklas{_NOW}|geriye dogru kos{_NOW}|"
    rf"(?:kosarak|kosa kosa) (?:\w+ )?(?:cik|git|gid|kac){_NOW})\b"
)
PASS = re.compile(
    r"\b(?:(?:sirami|sirayi|turumu|turu) (?:bitiriyo|geciyo|saliyo|saviyo|veriyo)(?:rum|m)|pas geciyo(?:rum|m)|"
    r"(?:silahimi|kilicimi) (?:indiriyo|birakiyo)(?:rum|m)|(?:saldirmayi|dovusmeyi|savasmayi) (?:birakiyo|kesiyo)(?:rum|m))\b"
)
#: Yalnız bu söylendiyse sıra biter: "Pas.", "Sıra sende.", "Bu tur bekliyorum."
PASS_ONLY = re.compile(
    r"(?:(?:tamam|ben|bu (?:tur|sira)) )*(?:pas|sira (?:sende|sizde|onda)|sira(?:m|mi|yi) bitir|(?:bitti sira|sira\w* bitti)m?|bekliyo(?:rum|m)|(?:hic ?bir|bir) sey yapmiyo(?:rum|m))"
)
#: "Kılıcımı kafasına indiriyorum" darbedir; yalın "kılıcımı indiriyorum" silah bırakmaktır.
_FORCE = re.compile(
    r"\b(?:(?:guc|kuvvet|hiz|hirs|ofke)\w*(?:la|le)|sert\w*|ona|onun|uzerine|ustune|tepesine|"
    r"(?:kafa|yuz|surat|karn|gogs|bogaz|kol|bacag|omz|omuz|sirt|boyn|diz)\w*)\b"
)

# ------------------------------------------------------------------ süren dövüşte söyleyiş payı
# Savaşı açan söz kesin olmalıdır (KR14). Dövüş sürerken istek, niyet ve çaba da hamledir: zarı yine oyuncu atar.

_WISH = re.compile(r"\b(\w{2,}?)m[ae](?:k istiyo(?:rum|m)|y[ae] (?:calisiyo|basliyo|devam ediyo)(?:rum|m))\b")
_KEEPS_ON = re.compile(r"\bdevam ediyo(?:rum|m) (\w{2,}?)m[ae]y[ae]\b")
_SOON = re.compile(r"\b(\w{2,}?)y?(?:[ae]c[ae]g[iu]m|[ae]y[iu]m)\b")
_LETS = re.compile(r"\b(\w{2,}?)y?[ae]l[iu]m\b")
#: Tek başına oynayanın DM'e buyruğu: "Vur ona!", "Bir daha saldır."
_ORDER = re.compile(
    r"^(?:(?:hadi|haydi|tamam|o zaman|simdi|yine|gene|tekrar|(?:bir|bi) (?:daha|tane daha)) )*"
    r"(?:(?:ona|onu|adama|adami|dusmana|dusmani|{foe}) )?(?:(?:yine|tekrar|(?:bir|bi) (?:daha|tane daha)) )*"
    r"(vur|saldir|oldur|kes)(?: (?:ona|onu|artik|hadi|sunu|suna))*$"
)
AGAIN = re.compile(
    rf"(?:(?:hadi|tamam|simdi|ben) )*(?:(?:\w+ca )?(?:bir|bi) (?:darbe |hamle |saldiri )?daha|tekrar|yine|gene|ayni sekilde(?: devam)?|"
    rf"(?:ayni(?:sini|si| sey\w*| hamle\w*)|(?:bir|bi) daha|tekrar)(?: (?:\w+ )?(?:yap|dene){_NOW})?)"
)
#: Yalnız süren dövüşte saldırı sayılan sözler; hedef zaten karşıdadır.
_BLOW_SAID = re.compile(
    rf"\b(?:dal|bog|(?:girtla|bogaz)\w* yapis){_NOW}\b|"
    rf"\b(?:(?:saldiri|atak|attack|hamle|darbe)\w* (?:\w+ )?(?:yap|at|vur|indir)|karsilik ver|(?:kafa|dirsek) at|"
    rf"(?:kilic|hancer|bicak|balta|mizrak|gurz|topuz|silah)\w*(?:la|le) (?:kes|giris)|"
    rf"(?:onu|adami|herifi|(?:kol|bacag|boyn|karn|parmag|el)\w*n[iu]) (?:\w+ )?(?:kes|bic|des|sisl|dogr)|"
    rf"ok\w* (?!yere)(?:\w+ ){{0,4}}(?:birak|gonder|yoll)|yay\w* gerip (?:\w+ ){{0,2}}birak){_NOW}\b|"
    rf"\bkes{_NOW} onu\b|\bfire bolt\w* (?:\w+ )?(?:kullan|yap|gonder){_NOW}\b"
)
#: Rakibin bedeni ve oyuncunun silahı: sözde başka bir nesne yoksa fiil ne olursa olsun darbedir ("bacağını kırıyorum").
_HIS_BODY = re.compile(
    r"(?:kafa|yuz|surat|karn|gogs|bogaz|girtla|kol|bacag|omz|sirt|boyn|diz|ense|cene|burn|kaburga|bogr|goz)\w*n(?:[aeiu]|[dt][ae]n?)"
)
_MY_BLADE = re.compile(_WEAPON.removesuffix(r"|asa|silah|kalkan)\w*") + r"|silah)\w*")
_FILLER = re.compile(
    r"\w+(?:la|le|ca|ce)|ben|bir|bi|tane|daha|ona|onun|onu|sunun|bunun|adamin|dogru|tam|orta\w*|sert|hemen|simdi|yine|tekrar"
)
_GENTLE = re.compile(rf"(?:tut|yakala?|sik|sar|bagla?|oksa?|op|incele?|temizle?|goster|uzat|ver){_NOW}")


def _plain_blow(phrase: str, foe_words=()) -> bool:
    """Son hamlede yalnız rakibin bedeni ya da oyuncunun silahı mı var?"""
    clause = re.split(r"\b(?:ve|sonra|\w{2,}(?:ip|up))\b", phrase)[-1].split()
    if len(clause) < 2 or not re.fullmatch(rf"\w+?{_NOW}", clause[-1]) or _GENTLE.fullmatch(clause[-1]):
        return False
    aimed = [word for word in clause[:-1] if _HIS_BODY.fullmatch(word) or _MY_BLADE.fullmatch(word)]
    rest = [word for word in clause[:-1] if word not in aimed and word not in foe_words]
    return bool(aimed) and all(_FILLER.fullmatch(word) for word in rest) and not FREE_ACT.search(" ".join(clause))


_CUT = re.compile(rf"\b(?:kes|bic|des|sisl|dogr|hakl|parcal){_NOW}\b")
_HIT_AND_RUN = re.compile(r"\b(?:saldir|vur)(?:ip|up) ")
_THEN_AWAY = re.compile(rf"\b(?:saldir|vur)(?:ip|up) (?:\w+ )?(?:cekil|kac|uzaklas){_NOW}\b")
#: Adı söylenmeyen büyü: bilinen saldırı cantrip'i varsa odur.
_ANY_SPELL = re.compile(
    rf"\bbuyu(?:m|mu|yu|mle|yle|ler\w*)? (?:\w+ )?(?:yap|at|kullan|firlat|sal|gonder|saldir){_NOW}\b"
)
#: Zar penceresini yeniden isteyen söz.
ROLLS = re.compile(rf"\bzar\w* (?:\w+ )?(?:at|firlat|salla?){_NOW}\b|^(?:olum |saldiri )?zari?m?i? at$")


def _present(stem: str) -> str:
    if stem in {"et", "git"}:
        stem = stem[:-1] + "d"
    elif stem[-1] in "ae":
        stem = stem[:-1]
    if stem[-1:] in "iu":
        return stem + "yorum"
    last = next((char for char in reversed(stem) if char in "aeiou"), "i")
    return stem + ("uyorum" if last in "ou" else "iyorum")


def at_once(phrase: str, *, alone=False) -> str:
    """Süren dövüşteki isteği, niyeti ve çabayı şimdiki hamle olarak yazar: "vurmak istiyorum" -> "vuruyorum".

    ``alone``: yanında dövüşen yok; "kaçalım" o zaman öneri değil hamledir."""
    now = lambda match: _present(match[1])  # noqa: E731
    phrase = _WISH.sub(now, _KEEPS_ON.sub(now, phrase))
    # "Seni öldüreceğim" rakibe söylenen tehdittir; "sonra vuracağım" şimdi değildir.
    if not re.search(r"\b(?:sen|seni|sana|sizi|size|sonra)\b", phrase):
        phrase = _SOON.sub(now, phrase)
    return _LETS.sub(now, phrase) if alone else phrase


#: Dövüşün ortasında sorulan durum soruları; cevabı modelde değil masadadır.
_STATUS = (
    (
        "moves",
        r"\b(?:simdi )?(?:ben )?(?:ne(?:ler)?|baska ne) (?:yapabilir|yapabilecegim|yapayim|yapmaliyim|yapmam)\w*|\bhamlelerim\b|"
        r"\bne yap(?:sam|acagim|mam lazim)\b|\b(?:hangi|ne) (?:buyu|guc|hamle)\w* (?:var|yapabil|kullanabil)\w*",
    ),
    (
        "health",
        r"\b(?:kac|ne kadar) (?:can|hp)\w*|\b(?:can|hp)\w* (?:ne kadar|kac)\b|\bdurumum (?:ne|nasil)\w*|\bolecek miyim\b",
    ),
    ("turn", r"\bsira (?:kimde|kimin|bende mi|kime)\b|\bkimin sirasi\b"),
    (
        "foe",
        r"\b(?:{foe}|rakib\w*|dusman\w*|o|adam\w*)(?: \w+)? (?:yarali mi|ne halde|ne durumda|durumu (?:ne|nasil)\w*|canli mi|cani ne kadar|kac can\w*)\b",
    ),
)


def status_asked(raw: str, foe_name: str = "") -> str | None:
    """Oyuncu dövüşün durumunu mu soruyor? moves, health, turn, foe ya da None."""
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", QUOTED.sub(" ", raw)))
    foe = rf"{re.escape(words(foe_name).split()[0])}\w{{0,4}}" if words(foe_name) else "rakip"
    asked = [key for key, said in _STATUS if re.search(said.replace("{foe}", foe), phrase)]
    if "foe" in asked:
        return "foe"
    return asked[0] if asked else None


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
    phrase = words(raw)
    if CHARGE.search(phrase) or AIMED.search(phrase) and _lands(phrase):
        return False  # "Yeter artık, saldırıyorum!", "Bütün gücümle kılıcımı indiriyorum"
    return bool(MERCY.search(phrase)) and not wants_blood(raw)


def _lands(phrase: str) -> bool:
    """İnen silah birine mi iniyor, yoksa oyuncu onu bırakıyor mu?"""
    return bool(_FORCE.search(phrase))


def wants_blood(raw: str) -> bool:
    """Oyuncu bu sözle öldürmek istediğini açıkça söyledi mi?"""
    phrase = words(QUOTED.sub(" ", raw))
    return bool(KILL.search(phrase)) and not SPARE.search(phrase) and not NOT_NOW.search(phrase)


def strikes_a_pose(raw: str) -> bool:
    return "?" not in raw and bool(STANCE.search(words(raw)))


def hits_and_leaves(raw: str) -> bool:
    """ "Vurup geri çekiliyorum": darbenin ardından aynı sırada dövüşten çıkmak."""
    return bool(_THEN_AWAY.search(words(raw)))


def attack_kind(raw: str) -> str:
    return "fire_bolt" if SPELL.search(words(raw)) else "attack"


def combat_order(raw: str, entities: tuple[Entity, ...], foe: str, known=None) -> str | None:
    """Süren savaşta söylenen kesin hamle: attack, fire_bolt, dodge, retreat, end ya da class gücü; belirsizse None.

    ``known``: karakterin bildiği güçler ve büyüler (``power_said``). "help" yoksa yanında dövüşen de yoktur.
    "again": son saldırının aynısı; "spell": adı söylenmeyen büyü."""
    spoken = QUOTED.sub(" ", raw)
    phrase = words(re.sub(r"(?<=\w)['’](?=\w)", "", spoken))
    alone = known is not None and "help" not in known
    said, phrase = phrase, at_once(phrase, alone=alone)
    intent = resolve(spoken, entities)
    if phrase != said and intent.kind not in {"question", "npc_speech", "out_of_character", "correction"}:
        intent = resolve(phrase, entities)
    if NOT_NOW.search(phrase) or JUST_DID.search(phrase):
        return None
    if "?" not in raw and PASS_ONLY.fullmatch(phrase):
        return "end"
    if "?" not in raw and AGAIN.fullmatch(phrase):
        return "again"
    if "?" not in raw and phrase in {"saldiri", "atak", "attack"}:
        return "attack"
    if intent.kind != "action":
        if "?" in raw or intent.kind == "question":
            return None
        if GUARD.fullmatch(phrase):
            return "dodge"
        # "Divine Smite!", "Hayduda Divine Smite!": gücün yalnız adı da hamledir; soru değildir.
        for entity in entities:
            if entity.id == foe and 0 in _positions(phrase, entity):
                phrase = "{foe} " + phrase.partition(" ")[2]
        if alone and _ORDER.search(phrase):
            return "attack"
        phrase = phrase.removeprefix("{foe} ")
        return power_said(phrase, known) if known and CALLED.fullmatch(phrase) else None
    named = {
        entity.id
        for entity in entities
        if (entity.id in NPC_TARGETS or entity.id == DEFAULT_TARGET) and _positions(phrase, entity)
    }
    if PASS.search(phrase) and not (AIMED.search(phrase) and (foe in named or _lands(phrase))):
        return "end"
    struck = CHARGE.search(phrase) or AIMED.search(phrase) or SWING.search(phrase) or _HIT_AND_RUN.search(phrase)
    if _THEN_AWAY.search(phrase) and (not named or foe in named):
        return "attack"
    if (away := RETREAT.search(phrase)) and not (struck and struck.start() < away.start()):
        return "retreat"
    if power := power_said(phrase, known):
        if REFUSED.search(phrase):
            return None
        # "Selma'ya Eldritch Blast": rakipten başkasına yönelen saldırı bu dövüşün hamlesi değildir.
        return None if power in STRIKING and named and foe not in named else power
    for move, how in PLAIN_MOVES.items():
        if known and move in known and how.search(phrase) and (not named or foe in named or move == "potion"):
            return None if REFUSED.search(phrase) else move
    if known and foe in named:
        for move, verb in (("shove", "it"), ("help", "oyal")):
            if move in known and re.search(rf"\b{verb}{_NOW}\b", phrase):
                return move
    if GUARD.search(phrase) and not named:
        return "dodge"
    if known and _ANY_SPELL.search(phrase) and (not named or foe in named) and not REFUSED.search(phrase):
        return next((cantrip for cantrip in ("fire_bolt", "eldritch_blast") if cantrip in known), "spell")
    if named:
        aimed = fight_target(phrase, entities) == foe or intent.attack and intent.target_id == foe
        aimed = aimed or named == {foe} and bool(_CUT.search(phrase) or _BLOW_SAID.search(phrase))
    else:
        verb = CHARGE.search(phrase) or AIMED.search(phrase) or SWING.search(phrase) or KILL.search(phrase)
        aimed = (
            intent.attack or bool(verb) and not other_object(phrase, verb.start()) or bool(_BLOW_SAID.search(phrase))
        )
    if REFUSED.search(phrase) and not aimed:
        return None
    if not aimed and (not named or named == {foe}):
        aimed = _plain_blow(phrase, {word for word in phrase.split() if foe in named and _names(word, foe, entities)})
    if not aimed and SHIELD.search(phrase):
        return "dodge"
    return attack_kind(raw) if aimed else None


def _names(word, foe, entities) -> bool:
    return any(_positions(word, entity) for entity in entities if entity.id == foe)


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
