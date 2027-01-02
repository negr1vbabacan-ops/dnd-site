"""Anlatı zanaatı: DM üslup kılavuzu, sahne ritmi, hava dolgusu temizliği ve ölçüm.

Araştırma özeti (kaynaklar PR açıklamasında): iyi AI DM istemleri (a) kuralları olumsuz yasak
listesi yerine kısa, olumlu zanaat ilkeleri ve iyi/kötü örnek çiftleriyle verir, (b) her NPC'ye
ayrı konuşma kalıbı ve niyet verir, (c) her turda hangi tür bilgiyle açılacağını döndürür,
(d) gözlenen her hatayı denetlenebilir bir kurala çevirir. Burada (a)-(d) uygulanır; model
çağrısı sayısı artmaz.
"""

from __future__ import annotations

import re

from reflex import words

#: Anlatı stil kılavuzu. Sistem istemine eklenir; kısa ve olumlu tutuldu.
STYLE_GUIDE = (
    "ANLATI ZANAATI. Gerçek bir masa DM'i gibi konuş: kısa, somut, oyuncunun söylediğine yanıt veren. "
    "1) Önce oyuncunun sözüne ya da eylemine cevap ver; ilk cümle yeni bir bilgi, tepki veya replik olsun. "
    "Hava, yağmur, su sesi, yankı yalnız olayı değiştiriyorsa ve en çok her dördüncü cevapta bir kez geçer; "
    "sahne açılışındaki ortam kalıcı fondur, her cevapta yeniden anlatılmaz. "
    "2) Göster, söyleme: 'Selma sinirlendi' yerine çenesini sıkıp kapağa yaslanır. "
    "Ekranda sahne planı yok: sahneyi oyuncu yalnız senden görür. Yer değişince, dövüşte ya da biri çevresine bakınca önce mekânı "
    "kur: ışık nereden geliyor, kim ne kadar uzakta, çıkış nerede; sonra göz dışı bir duyudan tek keskin ayrıntı ver. "
    "Hayal gücünü kullan: yere uyan sıradan ayrıntıyı (doku, iz, leke, koku, gıcırdayan tahta, birinin elindeki iş) "
    "sen uydur ve sonra ona sadık kal. Kendiliğinden yeni çıkış, kişi, alınabilir eşya, ipucu ya da tehlike ekleme. "
    "Genel sıfat yerine nesne ve fiil kullan: 'ürkütücü bir oda' değil, 'masada hâlâ tüten bir mum'. "
    "3) Tanınmış NPC kendi sesiyle konuşur, adı söylenmese de tanınır: Selma kısa ve emir kipinde; Darius sıcak, "
    "kendi sözünü düzelterek; haydut hesap diliyle. Aynı NPC'nin iki cevabı aynı kalıpla başlamaz. "
    "Kendi işi ve küçük derdi için konuşur, her bildiğini dökmez, bilmediğini uydurup kesinleştirmez. "
    "Sıradan bir figüran gizemsiz, tek düz cümleyle cevap verir. "
    "4) Cümleleri tamamla. Yarım kalmış tamlama, havada kalan 'ama', konu dışı süs yok. Sohbette 1-3 cümle yeter; "
    "oyuncunun kesin hamlesi 2-4 cümledir: önce hamlenin değdiği şeyde görünen karşılığı, sonra ses, koku ya da doku, "
    "en son varsa birinin tepkisi. Oyuncu bir şey yaparken yalnız bir NPC'nin jestini anlatmak cevap değildir. "
    "Yeni bir yere varış, çevreye bakış ya da büyük bir olay 3-5 cümle olabilir. "
    "5) Zar sonucu geldiyse sonucu doğal bir sahneye çevir: başarıda somut bir kazanım, başarısızlıkta yeni bir "
    "sorun ya da kaçan bir ayrıntı; 'kontrol başarısız' gibi sistem cümlesi yazma. "
    "6) Oyuncunun karakter geçmişi (hook, background, bond) ve önceki kararlar, uygun olduğunda bir NPC'nin "
    "tavrında ya da bir ayrıntıda görünür; özetlenip geri okunmaz. "
    "7) Sahne konuşma sorusuyla bitmez, seçenek sıralanmaz; oyuncu ne yapacağını kendisi bulur. "
    "Sahne doğal bir yere varınca cümleyi bırak, bekle. "
    "Kötü: 'Yağmurun taşı döven sesi kulaklarında yankılanırken, Selma gözlerini senden ayırmadan başını sallar.' "
    "İyi: 'Hancı bardağı kurulamayı bırakmaz. \"Konuşacaksan çabuk konuş.\"' ya da jestsiz: "
    "'\"Konuşacaksan çabuk konuş,\" diyor hancı.' Tiyatro metni gibi 'Ad: söz' yazma; 'gerekiyor', 'kontrol', 'başarılı' "
    "gibi oyun dili kullanma. Örnekler yalnız biçimdir, sözlerini ve jestini kullanma. "
    "Her replikten önce jest gerekmez; son cevaplarda geçen jesti yineleme."
)

#: Her tur sırayla başka bir açılış tekniği önerilir; böylece cevaplar aynı kalıpla başlamaz.
BEATS = (
    "Bu turun açılışı: muhatap NPC'nin doğrudan tek replikle yanıtı.",
    "Bu turun açılışı: oyuncunun söylediğinin ya da yaptığının sahnede bıraktığı somut iz (bir nesne, bir hareket).",
    "Bu turun açılışı: NPC'nin elindeki ya da bedenindeki küçük bir iş; ardından kısa bir söz.",
    "Bu turun açılışı: sahnede yeni bir bilgi ya da küçük bir gelişme; ortam betimi olmadan.",
    "Bu turun açılışı: olup bitenin kişide bıraktığı görünür iz; ardından sahneyi ilerleten bir söz.",
)


#: Oyuncu bir şey yaptığında açılış hep hamlenin kendisidir. Genel sıra, hamleye NPC jestiyle cevap verdiriyordu.
ACTION_BEATS = (
    "Bu turun açılışı: hamlenin değdiği nesnede görünen değişim; ne kıpırdadı, ne ses çıktı.",
    "Bu turun açılışı: hamlenin ortaya çıkardığı doku, koku ya da sıcaklık; ardından sahnenin karşılığı.",
    "Bu turun açılışı: hamlenin beklenmedik küçük yan etkisi; bir şey kayar, dökülür, söner ya da gıcırdar.",
    "Bu turun açılışı: hamleyle birlikte sahnede artık farklı olan tek şey; ardından onu fark eden birinin kısa sözü.",
)


def beat_for(dialogue, *, acting=False) -> str:
    """Geçmişteki DM satırı sayısına göre dönen açılış önerisi (deterministik)."""
    beats = ACTION_BEATS if acting else BEATS
    return beats[sum(1 for author, _ in dialogue if author == "dm") % len(beats)]


#: Ortam dolgusu kökleri (ascii-katlanmış). ``ollama_dm.AMBIENCE_STEMS`` ile aynı küme.
AMBIENCE = ("yagmur", "ruzgar", "gok gurult", "sis", "dere", "su sesi", "yanki", "islak", "soguk")
_CLAUSE = re.compile(r"^(?P<clause>[^,.;:!?\"“]{8,160}?(?:ken|erek|arak|ip|ıp|up|üp)),\s+(?P<rest>\S.*)$", re.S)

#: "Yağmur dinerken": hava değişiyor, bu yeni bilgidir. "Dinmek bilmezken" değildir.
_TURNS = re.compile(
    r"\b(?:din(?=er|ip|ince|m[ae]y[ae])|dur(?=up|unca|m[ae]y[ae])|kesil|basla|art(?!i[kn])|azal|hafifle|siddetlen|dagil|cekil)"
    r"(?!\w*m[ae](?:z|d[ae]n))\w*"
)
_NEVER_ENDS = re.compile(r"\bbilme(?:z|d[ae]n)")


def _turn_of_weather(clause: str) -> set[str]:
    plain = words(clause)
    return set() if _NEVER_ENDS.search(plain) else {match.group()[:3] for match in _TURNS.finditer(plain)}


def _ambient(text: str) -> bool:
    plain = words(text)
    return any(re.search(rf"\b{stem}", plain) for stem in AMBIENCE)


def trim_worn_ambience(text: str, dialogue, action: str = "") -> str:
    """Hava cümlesi son iki DM satırında zaten geçtiyse ve yeni cevap onu '...ken,' yan cümlesiyle
    yeniden açıyorsa, yan cümleyi at. Kalan ana cümle yeterince uzun değilse metne dokunma.

    Kullanıcının canlı masasında her cevap 'Yağmurun ... sesi ... yankılanırken, Selma ...' diye
    açılıyordu; model uyarılsa da döndürüyordu. Bu, deterministik son güvenlik ağıdır."""
    recent = [line for author, line in dialogue if author == "dm"][-2:]
    if not recent or not any(_ambient(line) for line in recent):
        return text
    first, sep, tail = text.partition(". ")
    match = _CLAUSE.match(first)
    if not match or not _ambient(match["clause"]) or _ambient(action):
        return text
    if re.search(r"[iıuü]p$", match["clause"]):
        return text  # "ıslak pelerinini çıkarıp": hava değil, birinin yaptığı iş
    told = {stem for line in recent if _ambient(line) for stem in _turn_of_weather(line)}
    if _turn_of_weather(match["clause"]) - told:
        return text  # değişimi ilk kez söylüyor; ikinci kez söylerse yine düşer
    rest = match["rest"]
    if len(rest.split()) < 3:
        return text
    rest = rest[0].replace("i", "İ").upper() + rest[1:]
    return rest + (sep + tail if sep else "")


#: Son bu kadar DM satırının üçünde geçen nesne tükenmiştir.
WORN_WINDOW, WORN_AT = 5, 3


def worn_things(dialogue, action: str = "", names=()) -> list[str]:
    """Arka arkaya dönüp duran nesneler ("balta", "yanık", "kabza"): oyuncu şimdi onları anmadıysa dinlensinler."""
    from memory_store import akin
    from old_words import topic

    lines = [line for author, line in dialogue if author == "dm"][-WORN_WINDOW:]
    if len(lines) < WORN_AT:
        return []
    known = {part for name in names for part in words(name).split()}
    asked = topic(action) | {
        "dogru",
        "adim",
        "adini",
        "sesi",
        "sesini",
        "arasina",
        "arasinda",
        "uzerine",
        "uzerinde",
        "icine",
    }
    groups: list[list] = []  # [kısa yazım, geçtiği satırlar]
    for at, line in enumerate(lines):
        for raw in re.findall(r"[^\W\d_]{4,}", line):
            plain = words(raw)
            if plain not in topic(raw) or _VERBISH.search(plain) or any(plain.startswith(name[:5]) for name in known):
                continue
            group = next(
                (group for group in groups if words(group[0])[:5] == plain[:5] or akin(words(group[0]), plain)), None
            )
            if group is None:
                groups.append([raw.lower(), {at}])
            else:
                group[1].add(at)
                group[0] = min(group[0], raw.lower(), key=len)
    worn = [group for group in groups if len(group[1]) >= WORN_AT]
    worn = [group for group in worn if not any(akin(words(group[0]), word) for word in asked)]
    return [name for name, _ in sorted(worn, key=lambda group: -len(group[1]))[:5]]


#: Çekimli fiil ve ulaç nesne değildir.
_VERBISH = re.compile(
    r"(?:yor\w*|ken|erek|arak|(?<=\w{3})[iu]p|dig\w*|dug\w*|mis|mus|acak\w*|ecek\w*|madan|meden|mak|mek)$"
)


def rest_worn(text: str, worn, keep=lambda text: True) -> str:
    """Tükenmiş nesneyle açılan yan cümleyi ya da yalnız onu anlatan cümleyi atar; söz ve anlam kalmıyorsa dokunmaz.

    ``keep(kalan)``: kalan metin hâlâ aynı kişileri taşıyor mu? Model çağrısı yoktur."""
    if not worn:
        return text
    stems = [words(thing)[:5] for thing in worn]

    def tired(part):
        opens = _CLAUSE.match(f"{part}, .")
        if opens and _ambient(opens["clause"]) and _turn_of_weather(opens["clause"]):
            return False  # "Yağmur dinerken": eski sözcükle yeni bilgi
        return any(re.search(rf"\b{re.escape(stem)}", words(part)) for stem in stems)

    parts = re.split(r"(?<=[.!?…])\s+(?![^“”]*”)", text)
    match = _CLAUSE.match(parts[0])
    if match and tired(match["clause"]) and len(match["rest"].split()) >= 3:
        shorter = [match["rest"][0].replace("i", "İ").upper() + match["rest"][1:], *parts[1:]]
        if keep(" ".join(shorter)):
            parts = shorter
    for part in list(parts):
        rest = [other for other in parts if other is not part]
        left = " ".join(rest)
        if not re.search(r'["“”]', part) and tired(part) and len(left.split()) >= 6 and keep(left):
            parts = rest
    return " ".join(parts)


#: Sohbet ya da kişiye yönelik saldırıda çeviklik (dex) zarı anlamsızdır.
_PHYSICAL_AT_PERSON = re.compile(
    r"\b(?:samar|tokat|yumruk|vur\w*|sille|tekme|it(?:(?:iyor|ti|mis|me|ecek|eceg|erek|ip|sek|se|sin|er|ekle)\w*)?|yakas\w*)\b"
)
_NIMBLE = re.compile(r"\b(?:denge|kac\w*|sizil\w*|surun\w*|atla\w*|tirman\w*|sicra\w*|yuvarlan\w*|egil\w*|kilit|cep)\b")
_DEX_KEYS = {"dex", "acrobatics", "sleight_of_hand", "stealth"}


def implausible_check(action: str, skill: str) -> bool:
    """True: seçilen yetenek eylemin doğasına uymuyor ('şamar attım' -> dex)."""
    if skill not in _DEX_KEYS:
        return False
    plain = words(action)
    return bool(_PHYSICAL_AT_PERSON.search(plain)) and not _NIMBLE.search(plain)


# ---- Ölçüm -----------------------------------------------------------------

_FILLER = (
    "sert bir ritim",
    "tok ve sabırsız",
    "kuru bir tonla",
    "yankılanırken",
    "yankısı sürerken",
    "boğuk sesi",
    "taşı döven",
    "sabırsız bir ses tonuyla",
)


def style_metrics(lines) -> dict:
    """DM satırları üzerinde tekrar ve dolgu ölçüsü (düşük = iyi).

    opener_repeat: aynı ilk üç sözcükle başlayan satır oranı. ambience_rate: hava köküyle başlayan/içeren
    satır oranı. max_jaccard: iki satır arası en yüksek sözcük örtüşmesi. filler_rate: bilinen dolgu
    kalıbı içeren satır oranı. avg_words: ortalama uzunluk."""
    lines = [line for line in lines if line.strip()]
    n = len(lines) or 1
    tokens = [words(line).split() for line in lines]
    openers = [" ".join(t[:3]) for t in tokens if t]
    opener_repeat = (len(openers) - len(set(openers))) / n
    ambience = sum(1 for line in lines if _ambient(line)) / n
    best = 0.0
    sets = [{w for w in t if len(w) > 3} for t in tokens]
    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            union = sets[i] | sets[j]
            if union:
                best = max(best, len(sets[i] & sets[j]) / len(union))
    filler = sum(1 for line in lines if any(f in line.lower() for f in _FILLER)) / n
    return {
        "lines": len(lines),
        "opener_repeat": round(opener_repeat, 3),
        "ambience_rate": round(ambience, 3),
        "max_jaccard": round(best, 3),
        "filler_rate": round(filler, 3),
        "avg_words": round(sum(len(t) for t in tokens) / n, 1),
    }
