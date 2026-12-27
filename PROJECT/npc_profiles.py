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

from chapter_book import chapter_cards
from openings import load_openings
from reflex import words

EXTRA = "figuran"
CARD_LIMIT = 2
VOICE_KEYS = {"delivery", "voice_preset", "fish_voice", "voice_provider", "voice_name", "gender"}
#: Oyuncuya kelimesi kelimesine okunmaması gereken kart alanları.
PRIVATE_KEYS = ("goal", "past", "tension", "worry", "misbelief", "warm", "cold")
#: Kartın tamamıyla değil, yalnız gerektiğinde ``moods`` ya da sahne notuyla giden alanlar.
NOTE_KEYS = {"warm", "cold", "look"}

#: Son ilişki değişimi -> masada görünen tavır. Ekrandaki etiket ve DM aynı kaynağı okur.
NPC_STATES = {"strain": "huzursuz", "trust": "ısınmış", "boundary": "mesafeli", "repair": "yumuşamış"}
OPEN_MOODS = frozenset({"trust", "repair"})
MOOD_NOTES = {
    "strain": "Bu oyuncunun yanında tetikte: yalnız zorunlu olanı söyler, eksik bıraktığını belirtmez, iyilik istemez.",
    "boundary": "Bu oyuncuya mesafeli: cevap verir ama ayrıntıyı ve kendi fikrini saklar.",
    "trust": "Bu oyuncuya ısınmış: bildiğini daha rahat paylaşır, küçük bir yardımı kendi önerebilir.",
    "repair": "Bu oyuncuya karşı yumuşamış: olanı unutmadı ama yeniden konuşuyor, temkini azaldı.",
}

NPC_SCOPE = (
    "profiles yalnız sahnedeki tanınmış kişilerin oyunculuk notudur; oyuncu bunları görmez, okuyup aktarma. "
    "goal ve worry kişinin kendi derdidir: oyuncuyu bilgilendirmek için değil, bunun için konuşur; reddedebilir, "
    "pazarlık edebilir, lafı kesip işine dönebilir. rhythm cümlelerinin ritmidir, her replikte duyulsun. habit "
    "sözlü huyudur, birkaç replikte bir geçsin, her cevapta değil. knows bildiğinin sınırıdır; dışını sorarlarsa "
    "bilmediğini kendi ağzıyla söyler. misbelief içtenlikle inandığı yanlıştır: konusu açılırsa "
    "kendi iddiası olarak söyler; anlatıcı bunu ne doğrular ne düzeltir ne de yanıldığını sezdirir. "
    "Derdini ve geçmişini sorulmadan anlatmaz. "
    "moods kişinin current_player'a şu anki tavrıdır: ne kadar açık ve sıcak olduğunu değiştirir, ritmini ve huyunu değiştirmez. "
    "Tavrın adını anma, davranışla göster. relationship_events o oyuncuyla yaşadıklarıdır; konusu açılınca doğru hatırlar, "
    "her cevapta yüzüne vurmaz. table_events başka oyuncuların ona yaptıklarıdır: bilir, ama hıncını ya da minnetini "
    "yapmayan oyuncuya yüklemez. said_before kişinin daha önceki kendi sözleridir: aynı ağızla sürsün, onlarla çelişmesin, "
    "aynen yinelemesin. cover derdini saklarken söylediği yalandır, tell o sırada görülebilen küçük izdir: anlatıcı cover'ın "
    "yalan olduğunu asla söylemez ve ima etmez. "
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


#: "Derdin ne", "bir sorun mu var": kişinin sakladığı şeye açık davet.
TROUBLE = re.compile(
    r"\b(?:derdin\w*|dert\w*|sorun\w*|neyin var|sakl\w*|gizl\w*|yalan\w*|itiraf\w*|kandir\w*|dogruyu|korkuyor\w*|endise\w*|canini ne sik\w*)\b"
)


def _stems(text):
    return {word[:5] for word in words(text).split() if len(word) > 3}


def touches_worry(card, action):
    """Oyuncu kişinin derdine değdi mi? Değmediyse yalanı ve izi modele hiç gitmez; model her cevaba katıyordu."""
    return bool(TROUBLE.search(words(action)) or _stems(action) & _stems(f"{card['worry']} {card['cover']}"))


def _heard(text, lines):
    """Kısa kart cümlesi son satırlardan birinde büyük ölçüde geçti mi? Çekim ekleri sayılmaz."""
    stems = _stems(text)
    return bool(stems) and any(
        len(stems & {word[:5] for word in words(line).split()}) >= max(2, 0.6 * len(stems)) for line in lines
    )


def candor_note(card, change, heard=(), asked=True):
    """Kişi derdini saklıyor mu, açıyor mu? Kararı model değil, oyuncuyla geçmişi verir.

    ``heard``: DM'in önceki satırları. Yalan ve iz bir kez duyulunca nota yeniden yazılmaz; model onları
    her cevapta aynen yineliyordu."""
    if change in OPEN_MOODS:
        return "Derdi açılırsa artık saklamaz; kendi sözüyle, kısaca doğruyu söyler. "
    if not asked:
        return "Derdini bu cevapta anmaz; oyuncunun sorduğuna kendi fikriyle doğrudan cevap verir. "
    note = (
        "Derdini bu oyuncudan saklar ve bu konudaki sözünü zaten söyledi: aynı cümleyi yineleme, sorulana cevap ver. "
        if _heard(card["cover"], heard)
        else f"Derdini bu oyuncudan saklar: sorulan söze karşılık verip konuyu şu yalana getirir: '{card['cover']}' "
        "Bu cümleyi aynen okumaz, soruya uydurup kendi sözüyle söyler. "
        "Başka soruda bunu anmaz. "
    )
    if not _heard(card["tell"], heard):
        note += f"O konu açılınca açıklamasız tek küçük hareket görülebilir: {card['tell']}. "
    return note + "Yalan olduğunu anlatıcı belirtmez. "


#: "Adın ne", "sen kimsin": cevapta ad geçmeli.
NAME_QUESTION = re.compile(r"\b(?:ad(?:in|iniz) (?:ne|nedir)|ismin(?:iz)? (?:ne|nedir)|kimsin(?:iz)?|sana ne d\w+)\b")


def name_note(title):
    """Adı sorulan kişi için not; ad kayıttan gelir, model çevirmez ya da uydurmaz."""
    return (
        f" Oyuncu adını soruyor: önce adını tırnak içinde, aynen şöyle söyler: {title}. Yalnız adla bitirmez: burada ne "
        "yaptığını ya da sorunun geri kalanını da aynı sözde söyler."
    )


def _worn_topics(said):
    """Son sözlerin en az ikisinde geçen kökler: kişi her cevapta aynı işe dönüyordu ("kapağı tutuyorum")."""
    lines = [{word[:5]: word for word in words(line).split() if len(word) > 4} for line in said]
    worn = [word for key, word in (lines[-1].items() if lines else ()) if sum(key in line for line in lines) > 1]
    return f"Şunlardan yeterince söz etti, bu cevapta hiç anmaz: {', '.join(worn[:4])}. " if worn else ""


def speaker_note(name, card, *, with_habit=True, mood=None, heard=(), asked=True, said=(), met=""):
    """Muhatabın kartından bu cevap için kısa oyunculuk notu; model uzun kartı değil bunu izliyor."""
    habit = f"Sözlü huy: {card['habit']}" if with_habit else "Sözlü huyunu bu cevapta kullanma, az önce duyuldu."
    bearing = f"Tavrı: {mood['manner']} Tavır ritmini bozmaz. " if mood else ""
    candor = candor_note(card, (mood or {}).get("change"), heard, asked)
    if said:
        candor += f"Şunları zaten söyledi, yinelemez ve yeni bir şey söyler: {' / '.join(said)} "
    wrong = card.get("misbelief")
    met = f"Oyuncularla (siz) tanışır, yabancı saymaz: {met} " if met else ""
    wrong = f"Konu buna değerse kendi kesin inancı olarak söylediği yanlış: {wrong} " if wrong else ""
    return (
        f"Bu cevapta {name} konuşuyor; tırnak içinde en az bir kısa sözü olsun, yalnız jest yetmez. Ritim: {card['rhythm']} {habit} "
        f"{bearing}{candor}{met}"
        f"{_worn_topics(said)}Bilgi sınırı: {'; '.join(card['knows'])}. Oyuncuların bu masada ona söylediklerini ve "
        f"yanında olanları da bilir, sorulursa söyler. Bunların dışında bilmediği konu sorulursa açıklama yapmaz, bilmediğini kendi "
        f"üslubuyla söyler; sebep, mekanizma veya çözüm uydurmaz. Bildiği bir şey soruluyorsa geçiştirmez, somut bir "
        f"ayrıntıyla cevap verir; istemiyorsa neden istemediğini belli eder. {wrong}Bu notun "
        f"cümlelerini aynen kullanma."
    )


SHIFT_SCOPE = (
    "Oyuncunun bu sözü ya da hareketi muhatap kişide gerçekten iz bırakıyorsa npc_shift alanına borc, iyilik, tehdit, "
    "hakaret, ozur veya yanlis_anlama yaz; sıradan soru, sohbet, nezaket ve plan için none yaz."
)
#: Tanıdık bir kişide modelin önerebileceği izler; borç ve tehdit yalnız oyuncunun açık sözünden çıkar.
SOFT_SHIFTS = frozenset({"iyilik", "hakaret", "ozur", "yanlis_anlama"})
ATTACK_LINE = "Bu oyuncu NPC'ye açıkça saldırdı."
#: İlişki kaydında oyuncunun kendi sözünün başladığı yer; veri silinirken buradan sonrası atılır.
SAID = " Sözü: "

#: İz türü -> (ilişki değişimi, hafızaya yazılan cümle)
SHIFTS = {
    "borc": ("trust", "Bu oyuncu ona bir borç ya da söz bıraktı."),
    "iyilik": ("trust", "Bu oyuncu ona bir iyilik yaptı."),
    "tehdit": ("strain", "Bu oyuncu onu tehdit etti."),
    "hakaret": ("strain", "Bu oyuncu ona hakaret etti."),
    "ozur": ("repair", "Bu oyuncu ondan özür diledi."),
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
        "hakaret",
        re.compile(
            r"\b(?:aptal|salak|ahmak|korkak|gerizekali|serefsiz|asagilik|yalanci|beceriksiz)(?:sin|siniz)\b"
            r"|\b(?:seni|sizi) (?:aptal|salak|ahmak|korkak|gerizekali|serefsiz|asagilik|yalanci|beceriksiz)\w*\b"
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
    ("ozur", re.compile(r"\b(?:ozur (?:dilerim|diliyorum)|beni affet|affet beni|hata ettim|pismanim)\b")),
)


@lru_cache(maxsize=1)
def load_profiles():
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "NPC_PROFILES.json"
    profiles = json.loads(path.read_text(encoding="utf-8"))
    for opening in load_openings().values():
        profiles.update(opening.get("cards", {}))
    profiles.update(chapter_cards())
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
            if key not in VOICE_KEYS | NOTE_KEYS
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


def come_back(card, goal):
    """Canı bağışlanıp sonraki bölümde yeniden çıkan rakibin kartı: eski işi bitti."""
    knows = [*card["knows"][:1], "oyuncularla dövüştüğünü ve onların canını bağışladığını"]
    return {key: value for key, value in card.items() if key != "misbelief"} | {"goal": goal, "knows": knows}


def on_the_road(card):
    """Yol arkadaşının açılıştan sonraki kartı: oradaki işi bitti, geldiği yeri ve kişilerini bilmez."""
    left = {key: value for key, value in card.items() if key != "misbelief"}
    return left | {
        "goal": "Açılıştaki işi bitti, masayla yola çıktı: buradan herkesle birlikte sağ çıkmak ister.",
        "knows": [*card["knows"][:1], "yolda masayla yaşadıkları", "burayı ve buradaki kişileri ilk kez görüyor"],
    }


def detect_shift(action, intent):
    """Oyuncunun kesin sözünden borç/iyilik/tehdit izi; soru, plan ve saldırı sayılmaz."""
    if not can_shift(action, intent):
        return None
    phrase = words(action)
    return next((kind for kind, cue in _CUES if cue.search(phrase)), None)


def allowed_shift(kind, *, extra):
    """Modelin önerdiği iz bu muhatapta kabul edilir mi?"""
    return kind in (SHIFTS if extra else SOFT_SHIFTS)


def resolve_shift(kind, events):
    """Yeni iz, kişinin bu oyuncuyla geçmişine göre tavrı neye çevirir? None: iz bırakmaz.

    Kırgın kişi tek iyilikle ısınmaz, yumuşar; saldırıya uğrayan önce yalnız mesafeye çekilir."""
    change = SHIFTS[kind][0]
    last = events[-1] if events else None
    before = last["change"] if last else None
    if change in OPEN_MOODS:
        if before not in {"strain", "boundary"}:
            return None if kind == "ozur" else change
        return "boundary" if before == "strain" and last["event"].startswith(ATTACK_LINE) else "repair"
    return "strain" if before == "strain" else change


def moods(npcs, events, card_of=lambda npc: npc):
    """{npc: {change, state, manner}}; yalnız bu oyuncuyla kayıtlı geçmişi olanlar. ``card_of``: kişi -> kart kimliği."""
    result = {}
    for npc in npcs:
        change = events[npc][-1]["change"] if events.get(npc) else None
        if change in NPC_STATES:
            card = load_profiles()[card_of(npc)]
            own = card["warm" if change in OPEN_MOODS else "cold"]
            result[npc] = {"change": change, "state": NPC_STATES[change], "manner": f"{MOOD_NOTES[change]} {own}"}
    return result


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
