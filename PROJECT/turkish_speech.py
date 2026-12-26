"""Türkçe söz kalıpları: oyuncunun ağzından çıkan biçimlerin tek listesi.

Başka dil eklenirken değişecek yer burasıdır: aynı adları veren ikinci bir modül yazılır, oyun kuralları değişmez.
Bütün kalıplar ``reflex.words`` çıktısına bakar (küçük harf, aksansız, noktalamasız)."""

import re

# ------------------------------------------------------------------ oyuncunun kendi hamlesi

#: Fiile benzeyen ama ad ya da sıfat olan sözcükler.
_NOT_VERBS = (
    r"(?:yardim|adim|kadim|artik|katik|mantik|sandik|tanidik|bildik|yatalim|selim|halim|talim|zalim|alim|elim|dilim|"
    r"bilim|iklim|kalim|gelim|resim|acam|babacim|abicim|canim|hocam|bacam|gecem|bahcem|pencerem|bohcam)\b"
)
_PRESENT = r"\w+(?:yorum|yoruz|yom|yoz|yorm|yorz|yrum)"
#: "indim", "açtık"; olumsuzu ("inmedim") ve durum bildirimi ("evdeydim") hamle değildir.
_PAST = r"\w+(?<!m[ae])(?<!y)(?<!m[iu]s)[dt][iu]m|(?:koy|duy|say|soy|giy|boya|topla)d[iu]m"
_PAST_WE = r"(?:git|gec|gel|in|cik|gir|ac|al|yap|bak|don|dur|kos|yuru|bul|cek|tut|vur|saldir|atla|basla)[dt][iu]k"
_SOON = r"\w+(?:[iu]c[ae]m|ac[ae]m|ec[ae]m|[ae]cagim|[ae]cegim|[iu]caz|[iu]cez|[ae]cagiz|[ae]cegiz)"
_LET = r"\w+(?:y[aeiu]y[iu]m|(?<![dt])[aeiu]y[iu]m|[ae]l[iu]m)|(?:gid|ed|tad)[ei]y[iu]m|(?:tut|at|yat|kat)[ai]y[iu]m"
#: Şimdi yapılan ya da hemen yapılacak hamle: "açıyorum", "açtım", "açıcam", "açayım", "açalım".
MINE = re.compile(rf"\b(?!{_NOT_VERBS})(?:{_PRESENT}|{_PAST_WE}|{_SOON}|{_LET}|{_PAST})\b")
#: "Görüyorum" bilgi anlatır; "istemiyorum", "düşünüyorum" hamle değildir.
UNDECIDED = re.compile(
    r"\b(?:karar ver(?:emedim|emiyorum|emedik)|ne yapacagimi bilmiyorum|emin degilim|bilmiyorum ki|"
    r"\w+m[ae](?:k|yi|y[iu]) (?:(?:hic|su an|simdilik) )?(?:istemiyo\w*|istemem|dusunuyo\w*|dusunmuyo\w*|planliyo\w*)|"
    r"keske|(?:gider|yapar|ister|olur|alir|gelir|verir|bilir|derdi?|girer|vurur)d[iu]m)\b"
)
#: Masaya sunulan öneri: "saldıralım", "ne yapalım". Kavga başlatmaz.
SUGGESTING = re.compile(r"\b(?:(?:saldir|vur|oldur)(?:m[ae]y)?[ae]lim|ne yap[ae]lim)\b")
#: Geçmişi anlatan söz şimdiki hamle değildir.
LONG_AGO = re.compile(r"\b(?:dun|gecen (?:sefer|oturum|gece|hafta|gun|kez|yil)\w*|eskiden|gecmiste|bir zamanlar)\b")
_SUFFIX = re.compile(
    r"(?:[iu]?yo(?:rum|ruz|m|z|rm|rz)|[dt][iu][mk]|[iu]c[ae][mz]|[ae]c[ae]m|[ae]ca[g][iu][mz]|[ae]ce[g][iu][mz]|"
    r"y?[aeiu]y[iu]m|y?[ae]l[iu]m)$"
)


def echo_forms(phrase: str) -> frozenset[str]:
    """Oyuncunun söylediği hamlelerin ikinci şahıs hâlleri: "yürüdüm" -> "yuruyorsun"."""
    forms = set()
    for match in MINE.finditer(phrase):
        word = match.group()
        if "yor" in word:
            forms |= {re.sub(r"yor.*$", "yorsun", word), re.sub(r"yor.*$", "yorsunuz", word)}
            continue
        stem = _SUFFIX.sub("", word)
        for base in {stem, stem[:-1] if stem[-1:] in "ae" else stem, stem[:-1] + "d" if stem[-1:] == "t" else stem}:
            joints = ("",) if base[-1:] in "iu" else ("i", "u")
            forms |= {f"{base}{joint}yorsun{end}" for joint in joints for end in ("", "uz")}
    return frozenset(forms)


def moves_in(phrase: str) -> int:
    """Sözdeki ayrı hamle sayısı: "feneri yakıyorum sonra aşağı bakıyorum" iki hamledir."""
    joined = len(re.findall(r"\b\w{2,}(?:ip|up)\b(?= \w+ (?:\w+ ){0,3}\w+)", phrase))
    return len(MINE.findall(phrase)) + min(joined, 1)


# ------------------------------------------------------------------ soru

#: Soru işareti olmadan da soru olan sözler. Hamle bildiren cümlede ("ne varsa topluyorum") aranmaz.
ASKING = re.compile(
    r"\b(?:ne(?:ler|yi|ye|yin|yle)?|niye|neden|nicin|nasil\w*|nedir|kac(?:i|imiz|iniz|inci|ar)?|hangi\w*|kim(?:in|e|i|de|den|ler\w*)?|"
    r"nere\w*|nerd\w*|ner[ed]\w*|ki?mdi?r|nedi?r|ne olur|mumkun|duyarlar|duyulur|"
    r"m[iu](?:y[iu]m|y[iu]z|s[iu]n(?:[iu]z)?|yd[iu]\w*|ym[iu]s|d[iu]r)?)\b"
)
#: Hamle fiili olsa da soru: "tırmanabilir miyim", "kaç kişi duyuyorum", "ne dedin duyamadım".
ASKING_ANYWAY = re.compile(
    r"\bm[iu](?:y[iu]m|y[iu]z|s[iu]n(?:[iu]z)?|yd[iu]\w*)\b(?! diye)|"
    r"\b\w+[ae]l[iu]m m[iu]\b|\b(?:kac|hangi|nasil) (?:\w+ ){0,3}(?:goru|duyu|bili|seziyo|hissedi)\w*|\bne (?:(?:de|yap|ol)[dt][iu]\w*|\w+[ae]c[ae]\w+)\b"
)

# ------------------------------------------------------------------ birine seslenmek

_VERB_SAY = (
    r"(?:sor|soyl|soyle|de|di|seslen|fisilda|fisild|bagir|haykir|konus|anlat|danis|yalvar|emred|emret|dil|fikr|cevap ver|"
    r"itiraz ed|itiraz et|tesekkur ed|tesekkur et|selam ver|soz ver|rica ed|rica et|teklif ed|teklif et|tehdit ed|"
    r"tehdit et|ikna ed|ikna et|pazarlik ed|pazarlik et|pazarlik yap|yardim ist[ei]|izin ist[ei]|ozur dil|ovgu yagdir|"
    r"sakinlestir|teselli ed|teselli et|azarla|azarli|uyar|kandir|sikayet ed)"
)
_SAID = r"(?:[iu]?yo\w*|[dt][iu][mk]|[iu]c[ae]m|[ae]c[ae]\w*|y?[aeiu]y[iu]m|y?[ae]l[iu]m|m[ae]y[ae] (?:calis|basl)\w*|m[ae]k ist\w*|ip|up)"
#: Kişi adından sonra gelen konuşma işi: "Selma'ya sordum", "Darius'u ikna etmeye çalışıyorum".
SPEAKING = re.compile(rf"\b(?:{_VERB_SAY}{_SAID}|(?:ikna|razi|tehdit) etmey?e (?:calis\w*|basl\w*)|ikna etmek \w+)\b")
#: "Selma'ya söyle kapağı bıraksın": oyuncu sözünü DM aracılığıyla iletiyor.
TELL_THEM = re.compile(r"\b(?:soyle|de|sor|anlat|haber ver) (?:ki )?\w+")
#: Adın önünde durabilen sesleniş sözleri.
_CALL = (
    r"(?:hey|bak|ya|yaa|hadi|haydi|peki|tamam|merhaba|selam|gunaydin|dinle|evet|hayir|abi|abla|ee|eee|sey|"
    r"simdi|yani|sagol|tesekkurler|tesekkur ederim|pardon|affedersin|sus|dur)"
)
_COMMAND = (
    r"(?:tut|ver|at|gel|git|dur|bak|cekil|birak|bekle|kal|yap|ac|kapat|al|dinle|sus|kos|kac|don|otur|kalk|soyle|anlat|"
    r"getir|gotur|indir|kaldir|yakala|saklan|korkma|merak etme|cek|it|uzat|yardim et|bagla|coz|gecme|gitme|birakma|"
    r"dikkat et|uyan|sakin ol|goster|nerelisin|nasilsin|iyi misin)"
)
#: Karşıdaki kişiye söylenen söz: "sen", "verir misin", "tut", "teşekkür ederim".
TO_YOU = re.compile(
    rf"\b(?:sen|sana|seni|senin|senden|seninle|siz|size|sizi|sizin|m[iu]s[iu]n(?:[iu]z)?|\w+yorsun(?:uz)?|\w+s[iu]n[iu]z|"
    rf"{_COMMAND}|gidelim|konusalim|tesekkur\w*|sagol\w*|merhaba|selam|ozur dilerim|affet|hosca kal|gunaydin)\b"
)


def calls(phrase: str, name: str) -> bool:
    """Ad ek almadan, sesleniş olarak mı geçiyor: "bak Selma ben sana yalan söylemem"?"""
    head = re.search(rf"^(?:(?:{_CALL}) )*{re.escape(name)}\b(?P<rest>.*)$", phrase)
    if head:
        polite = phrase[: head.start("rest")].split()[0] in {
            "merhaba",
            "selam",
            "tesekkurler",
            "sagol",
            "gunaydin",
            "hey",
        }
        return polite or bool(TO_YOU.search(head["rest"]))
    return bool(re.search(rf"\b(?:hey|merhaba|selam|tesekkurler|sagol) {re.escape(name)}$", phrase))


def speaks_to(phrase: str, name: str) -> bool:
    """Ad, konuşma fiilinin muhatabı mı: "Selma'ya soruyorum", "haydutla pazarlık yapıyorum"?"""
    # "Selma'nın adını soruyorum" kişinin kendisine sorudur; başka iyelik ("Selma'nın yanına") hamledir.
    to = rf"\b{re.escape(name)}(?P<case>y?[ae]|y?[iu]|y?l[ae]| ile|[dt][ae]n|n?[iu]n ad[iu]n[iu])\b(?P<rest>.*)$"
    match = re.search(to, phrase)
    if not match:
        return False
    rest = match["rest"]
    return bool(SPEAKING.search(rest) or match["case"].endswith(("a", "e")) and TELL_THEM.match(rest.strip()))


# ------------------------------------------------------------------ düzeltme

TAKING_BACK = re.compile(
    r"\b(?:vazgectim|hayir demek istedigim|duzeltiyorum|saldirmiyorum|vurmuyorum|yok yok|pardon|yok hayir|hayir hayir|"
    r"dur dur|oyle (?:degil|demedim|demek istemedim)|yanlis (?:soyledim|anladin|oldu)|demek iste(?:dim|digim)|"
    r"saka saka|saka yaptim)\b"
)

# ------------------------------------------------------------------ vurmanın yöneldiği yer

#: Hedefsiz saldırıda fiilden önceki yönelme hâli başka bir hedefi gösterir ("yemeğe saldırıyorum").
OPEN_TARGET = frozenset(
    "ona onlara suna buna adama kadina herife alcaga serefsize dusmana dusmanlara rakibe rakibime karsimdakine uzerine ustune "
    "hepsine yine gene hala daha once birlikte beraberce aniden derhal hemen ileriye".split()
)
BODY = re.compile(
    r"^(?:kafa|yuz|surat|karn|gogs|gogus|kolu|baca|bacag|omz|boyn|sirt|cene|dizi|eli|bogaz|burn|ense|govde|bileg|sakag|"
    r"agz|goz)"
)


def other_object(phrase: str, verb: int) -> bool:
    """Fiilden hemen önceki yönelme hâlli sözcük düşmanı göstermiyor mu?"""
    before = phrase[:verb].split()
    if not before:
        return False
    word = before[-1]
    if word in OPEN_TARGET or BODY.match(word) or re.search(r"(?:la|le|ca|ce)$", word):
        return False
    return word.endswith(("a", "e"))
