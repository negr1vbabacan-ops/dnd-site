"""Yola çıkma konuşması: söz gitmek mi, kalmak mı, arkadaşın davetine katılmak mı demek?

Kuşkuda kimse taşınmaz: erteleme ve şart gitme sözünü de bastırır, tek başına "evet" ancak davetin hemen ardından
sayılır (bunu ``chapters`` denetler).
"""

import re

from player_intent import heard_words

_GO = r"(?:git|gel|cik|ayril|yuru|ilerle|katil|(?:devam|takip|terk) et)"
_WENT = r"(?:gid|gel|cik|ayril|yuruy|katil|(?:devam|takip|terk) ed)"
#: Birinci kişinin olumsuz ekleri, konuşma diliyle: gitmiyorum, gitmicem, gitmeyelim, gitmesek.
_NOT = (
    r"(?:m[iu]yo(?:r?[uo][mz]|m|z)|m[ae]m(?! (?:lazim|gerek\w*|sart))|m[ae]yiz|m[ae]y[ae](?:lim|yim)|"
    r"m[ae]yec[ae]\w*[iu][mz]|m[ae]yac[ae]\w*[iu][mz]|m\w{0,4}c[ae][mz]|m[ae]s[ae][km])"
)
#: Başka bir şeyden söz eden olumsuzlar: "sensiz gitmem" kalmak, "kalmaktan vazgeçtim" gitmemek değildir.
_TURNED = re.compile(
    r"\b(?:sensiz|sizsiz|onsuz|seni (?:\w+ )?birakip|(?:kal|bekle)m[ae]kt[ae]n|geri (?:kal|don)m\w*) ?"
    r"(?:gitm\w*|cikm\w*|ayrilm\w*|vazgec\w*)?"
)
#: Başkasının aktarılan sözü.
_TOLD = re.compile(
    r"\b(?:\w+ ){0,4}?(?:diye )?(?:dedi(?:n|ler|niz)?|diyen\w*|demis\w*|diyor(?:lar|sun|du)?|soyledi|sordu|soruyor)\b"
)
_MI = re.compile(r"\bm[iu](?:yim|yiz|sin|siniz|sun|sunuz|yum|yuz)?\b")
REFUSES = re.compile(
    rf"\b(?:{_GO}{_NOT}|{_WENT}[ae]m(?:[ae]m|iyo\w*[mz]|[ae]y\w*[iu][mz])|gitme(?:yin|yiniz)?(?= ?$| dur| lutfen)|"
    rf"{_GO}m(?:ek|ak|eyi|ayi|eye|aya) (?:\w+ )?(?:istem\w*|dusunmu\w*|redded\w*|niyeti\w* (?:yok|degil\w*)|"
    rf"hazir degil\w*)|"
    rf"{_WENT}[ae]s\w* (?:\w+ )?yok|"
    r"(?<!gec )(?<!hayatta )(?<!ac )(?<!sag )kal(?:iyo(?:r?[uo][mz]|m|z)|acagi[mz]|ayim|alim|[ia]?c[ae]m|iri[mz]|sam|"
    r"sak|"
    r"m[ae]k (?:ist(?:iyor|er)\w*|niyet\w*|daha iyi)|mayi (?:tercih|sec|yegl)\w*|mam (?:lazim|gerek\w*))|"
    r"vazgec(?:tim|tik|iyo\w*[mz]|eli?[mi]m?|ecegi[mz])|cayd?i(?:m|yorum)|iptal|"
    r"(?:beni|bizi) (?:bekleme|sayma|katma|hesaba katma|alma|birak)(?:yin|yiniz|in)?|(?:ben|"
    r"biz) (?:\w+ ){0,3}?yok(?:um|uz)|"
    r"geri don(?:up|elim|eyim|uyor[uo][mz]|ecegi[mz])|(?:gid|cik)ilmaz|gidilmez|bensiz (?:\w+ )?(?:git|gid|cik|devam|"
    r"yuru)\w*|hazir(?:lanmis|likli)? degil(?:im|iz)?|hazir hissetmi\w*|"
    r"(?:onay|soz|evet|karar)\w* geri al(?:iyor\w*|dim|dik)|"
    r"pas gec(?:iyo\w*[mz]|tim|tik|eyim|elim|er[iu][mz]|ecegi[mz]|[iu]?c[ae]m|mek istiyo\w*[mz])|"
    rf"(?:{_WENT}\w+|tamam|evet|olur) (?:\w+ )?dem(?:edim|iyorum|em))\b"
)
#: Gitme sözünün yanında da geçerli olan erteleme, şart ve kararsızlık.
POSTPONES = re.compile(
    r"(?<!az )(?<!daha )(?<!\ban )(?<!dan )(?<!den )\bonce\b(?! (?:sen|siz)\b)|"
    rf"\b(?:birazdan|yarin|sabaha|ileride|(?<!dan )(?<!den )sonra) (?:\w+ ){{0,3}}?(?:{_WENT}|{_GO}|yola)\w*|"
    rf"\b{_WENT}\w* (?:\w+ )?(?:birazdan|sonra)\b|"
    r"\b(?:simdi|henuz|hemen|daha) degil\b|\b(?:bir|iki|uc|bes|on) (?:dakika|dakka|dk|saniye|sn)\b|"
    r"\b(?:ama|fakat|yalniz|ancak) (?:\w+ ){1,5}?\w+(?:ayim|eyim|m[ae]m (?:lazim|gerek\w*)|m[ae]liyim)\b|"
    rf"\b(?:belki|galiba|sanirim|herhalde|eger)\b|\b\w+(?:rs[ae]|rs[ae]n\w*|ys[ae]|ms[ae]n\w*|"
    rf"zs[ae]n?) (?:\w+ ){{0,2}}?{_WENT}[ei]ri[mz]\b|"
    r"\b(?:emin|kararli) degil\w*|\bkararsiz\w*"
)
#: Ancak ortada gitme sözü yoksa duraksama sayılan sözler.
PAUSES = re.compile(
    r"^(?:(?:bir|bi|hele|bak|ya|hey) )?(?:hayir|yok|olmaz|dur|durun|bekle|bekleyin|sonra|daha sonra|"
    r"istemiyorum|istemem|acele etme\w*|pas)\b|\b(?:acelem|acelemiz|gerek) yok\b|"
    r"\b(?!gitmem|cikmam|yola)\w+m[ae]m(?:iz)? (?:lazim|gerek\w*|sart)\b|\bmusaade\b|"
    # "Oturalım", "bir düşüneyim": yol dışında bir iş öneriyor.
    r"\b(?!bakalim|gelelim|soyleyeyim)\w+(?:ayim|eyim|alim|elim)\b|"
    r"\b(?:dur|durun|bekle|bekleyin|duralim|bekleyelim|olmaz)$|"
    r"(?<!seni )(?<!sizi )\bbekl(?:iyo\w*[mz]|er[iu][mz]|eye\w*[mz]|eyeyim|icem|icam)\b|"
    r"\b(?:sen|siz|tek bas[iu]n\w*|yalniz) (?:\w+ ){0,2}?(?:git|gidin|cik|cikin|yuru|yuruyun|ilerle|"
    r"devam ed?[et]\w*)\b|"
    r"\b(?:bur(?:a)?da|yaninda|simdilik|henuz|biraz|daha) (?:\w+ ){0,4}?"
    r"\w+(?:iyorum|uyorum|iyoruz|uyoruz|acagim|ecegim|ayim|eyim|alim|elim|[aeiu]r[iu]m|[iu]?c[ae]m)\b|"
    r"\bbur(?:a)?da(?:yim|yiz)\b|\b(?:fikr|karar)\w* degis\w*|\bgeri al(?:iyorum|dim)\b|\b(?:cok|daha) erken\b|"
    r"\b(?:isim|isimiz|islerim) (?:\w+ )?(?:var|bitmedi)\b|\b(?:mola|dinlen\w*[mz])\b|\b(?:zaman|vakit|sure) (?:ver|"
    r"lazim)\w*|"
    r"\bbirakm[iu]yo(?:r[uo][mz]|m|z)\b|\b(?:bilmiyorum|bilemedim|supheliyim|korkuyorum|yorgunum)\b"
)
_COMING = re.compile(
    r"(?:gel(?:iyo(?:r?[uo][mz]|m|z)|iri[mz]|eyim|elim|ecegi[mz]|[iu]?c[ae]m)|katil(?:iyor[uo][mz]|iri[mz]|ayim)|"
    r"gid(?:iyo(?:r?[uo][mz]|m|z)|elim|eyim|eri[mz])|cik(?:alim|iyor[uo][mz]|abiliriz)|gidebiliriz|"
    r"yuruyelim|yuruyor[uo][mz])"
)
_AGREED = frozenset(
    "evet tamam tamamdir olur peki hadi haydi tabii tabi tabiki elbette varim variz hazirim haziriz kabul anlastik "
    "uyar olsun aynen kesinlikle memnuniyetle pesindeyim pesindeyiz arkandayim arkanizdayim yanindayim seninleyim "
    "ok okey okay eyvallah".split()
)
#: Yarım bırakma uyarısına verilen "biliyorum, yine de".
_SURE = frozenset("eminim eminiz farkindayim farkindayiz biliyorum kararliyim kararliyiz".split())
_FILL = _AGREED | frozenset(
    "ben biz bana bize de da seninle sizinle senle sizle birlikte beraber hep hepimiz ikimiz hemen simdi artik "
    "arkandan arkanizdan pesinden pesinizden yaninda o zaman oyleyse ki ya e eh hay seve bekle dur yine yola bence "
    "benden gun abi kanka dostum arkadasim kardesim yuru yuruyun bakalim".split()
)


def _clauses(spoken):
    """(sözcükler, soru mu) parçaları; aktarılan söz atılır."""
    for part in re.findall(r"[^.,;:!?…]+\??", spoken):
        phrase = _TURNED.sub(" ", _TOLD.sub(" ", heard_words(part)))
        phrase = " ".join(phrase.split())
        if phrase:
            yield phrase, "?" in part or bool(_MI.search(phrase))


def _comes(phrase) -> bool:
    """ "Ben de geliyorum" katılmaktır; "Selma'nın yanına geliyorum" ve "çay alıp geliyorum" değildir."""
    tokens = phrase.split()
    for at, token in enumerate(tokens):
        if not _COMING.fullmatch(token):
            continue
        start = at
        while start and (tokens[start - 1] in _FILL or _COMING.fullmatch(tokens[start - 1])):
            start -= 1
        before, after = tokens[start:at], tokens[at + 1 :]
        joined = start == 0 or bool({"ben", "biz"} & set(before) and {"de", "da"} & set(before))
        if joined and all(word in _FILL or _COMING.fullmatch(word) for word in after):
            return True
    return False


def refuses(spoken) -> bool:
    """Kesin kalma ya da vazgeçme. Soru ve aktarma sayılmaz; "gitmesek mi?" sayılır."""
    return any(
        REFUSES.search(phrase) and (not asked or re.search(rf"\b{_GO}m[ae]s[ae][km]\b", phrase))
        for phrase, asked in _clauses(spoken)
    )


def postpones(spoken) -> bool:
    return any(POSTPONES.search(phrase) for phrase, asked in _clauses(spoken) if not asked)


def holds_back(spoken, going) -> bool:
    """Daha önce "gidiyorum" diyenin sözü o onayı geri alır mı? ``going``: aynı söz yeniden gitmeyi söylüyor."""
    if refuses(spoken) or postpones(spoken):
        return True
    return not (going or joins(spoken) or agrees(spoken)) and any(
        PAUSES.search(phrase) for phrase, asked in _clauses(spoken) if not asked
    )


def _firm(spoken) -> bool:
    return not (refuses(spoken) or postpones(spoken) or any(asked for _, asked in _clauses(spoken)))


def joins(spoken) -> bool:
    """Arkadaşı yola çıkmayı beklerken açık katılım sözü."""
    return _firm(spoken) and any(_comes(phrase) for phrase, _ in _clauses(spoken))


def agrees(spoken, *, warned=False) -> bool:
    """Yalnız onaydan ibaret söz. ``warned``: "yine de gidiyorsan söyle" uyarısına verilen karşılık."""
    tokens = [token for phrase, _ in _clauses(spoken) for token in phrase.split()]
    core = _AGREED | _SURE if warned else _AGREED
    return (
        bool(tokens)
        and _firm(spoken)
        and any(token in core or _COMING.fullmatch(token) for token in tokens)
        and all(token in _FILL or token in core or _COMING.fullmatch(token) for token in tokens)
    )


#: Karşısındakine gelip gelmeyeceğini sormak ya da birlikte gitmeyi önermek. "Haydut geliyor mu?" üçüncü kişidir.
_CALLS = re.compile(
    r"\b(?:(?:gel(?:iyor|ir|ecek)|gid(?:iyor|ecek)|cik(?:iyor|acak)|katil(?:iyor|ir|acak)|devam ediyor|"
    r"(?:gid|cik)[ae]bilir) m[iu](?:sin|sun|yiz|yuz)\w*|"
    r"(?:gid|yuruy|ayril|cik|devam ed)(?:elim|alim|iyoruz|iyorum)|yuruyoruz|(?:git|cik)s[ae]k|"
    r"(?:git|cik|gel)m[ae](?:k|ye|ya) (?:ister|hazir|var) m[iu]s[iu]n\w*|"
    r"(?:hadi|haydi|benimle|bizimle|sen de|siz de) gel(?:in|sene|senize)?|"
    r"gel(?:in|sene|senize)? (?:benimle|bizimle|hadi|haydi))\b"
)
_ROAD = (_FILL - {"bana", "yaninda"}) | frozenset(
    "sen siz bizimle benimle buradan burdan oraya yoldan hazir hazirsan hazirsaniz istersen misin musun mi mu ne "
    "dersin".split()
)
#: Davetin ardına eklenen "hazır mısın?", "ne dersin?" onu değiştirmez; tek başına davet de değildir.
_TAG = re.compile(r"(?:hazir|var) m[iu]s[iu]n\w*|(?:tamam|olur) m[iu]|ne (?:dersin|diyorsun)\w*")


def invites(spoken, names=(), *, onward=lambda phrase: False) -> bool:
    """Söz, ``names`` adlı oyuncuyu açıkça yola çağırıyor mu? ``onward``: cümle gidilecek yeri mi anıyor?

    "Hadi iksirini iç" ve "kılıcın hazır mı?" davet değildir; birden çok soru varsa "evet" sonuncusunadır."""
    if refuses(spoken) or postpones(spoken):
        return False
    parts = [part for part in _clauses(spoken) if not _TAG.fullmatch(part[0])]
    parts = [part for part in parts if part[1]] or [
        part for part in parts if " " in part[0] or _CALLS.search(part[0]) or PAUSES.search(part[0])
    ]
    if not parts or not _CALLS.search(parts[-1][0]):
        return False
    rest = _CALLS.sub(" ", parts[-1][0]).split()
    return all(word in _ROAD or word in names for word in rest) or onward(parts[-1][0])


# --- güncel onay ------------------------------------------------------------------------------------------
# Aşağısı ters yönden bakar: gitmeyi sürdüren söz tanınır, tanınmayan her söz "henüz değil" demektir.
_MOVING = re.compile(
    r"(?:(?:gid|gel|cik|ayril|yuru|ilerl|katil|koyul|dus|ed)[iu]?yo(?:r?[uo][mz]|m|z)|"
    r"(?:gid|gel|yuruy|ilerley|ed|dus)e(?:lim|yim)|yuruyelim|(?:cik|ayril|katil|koyul)a(?:lim|yim))"
)
#: Tek başına "çıkıyorum", "ayrılalım" masadan kalkmak ya da yolları ayırmak da olabilir; yol sözüyle birlikte sayılır.
_LEAVING = re.compile(r"(?:cik[iu]yo\w+|cikayim|ayril\w+|dus\w+|ed\w+)")
_WAY = re.compile(r"yola|yoldan|yolum\w*|bur(?:a)?dan|burayi")
_LANE = frozenset(
    "yoldan yolum yoluma yolumuza yola burayi onden dogru devam takip terk ile alip yanimiza kapisina yoluna yonune "
    "tarafina e a ye ya ne na nin in un".split()
)
_ESCORT = re.compile(r"(?:yolcu|esir|herkes)\w*|onu")
_READY = frozenset("hazirim haziriz varim variz".split())
_AWAITS = frozenset("seni sizi bekliyorum bekliyoruz arkadaslar".split())
_HALT = frozenset("dur bekle".split())
#: Söz sayılmayan ünlem ve duraklar.
_HUM = re.compile(r"h+[iu]*m+|e+h*|a+h*|o+h*|(?:ha|he)+h?|sey|ya|yani|iste|of+|uf+")
_WISH = re.compile(r"\b(?:git|yola cik|gel)(?:mek istiyor[uo][mz]|meye (?:hazirim|haziriz|varim|variz))\b")


def _moving(phrase, known) -> bool:
    """Cümle yalnız yola çıkmayı mı söylüyor? Tanınmayan tek sözcük ("uyumaya gidiyorum") bile onu kuşkulu yapar."""
    tokens = _WISH.sub("gidiyorum", phrase).split()
    at = next((i for i in reversed(range(len(tokens))) if _MOVING.fullmatch(tokens[i])), None)
    if at is None:
        return False
    if _LEAVING.fullmatch(tokens[at]) and not any(_WAY.fullmatch(word) or word in known for word in tokens):
        return False
    if _comes(phrase) and re.search(r"\w[iu]p (?:ben|biz) d[ae]\b", phrase):
        return True  # "Selma'ya el sallayıp ben de geliyorum"
    return not _HALT & set(tokens[at:]) and all(
        word in _ROAD or word in _LANE or word in known or _ESCORT.fullmatch(word) or _MOVING.fullmatch(word)
        for word in tokens
    )


def _idle(phrase, known) -> bool:
    """Gitme sözüne eklenebilen, onu değiştirmeyen parça: "hazır mısın?", "seni bekliyorum", bir ad."""
    return bool(_TAG.fullmatch(phrase)) or all(
        word not in _HALT and (word in _ROAD or word in _AWAITS or word in known or _HUM.fullmatch(word))
        for word in phrase.split()
    )


def commits(spoken, known=frozenset()) -> bool:
    """Oyuncunun son sözü açıkça "şimdi gidiyorum" mu? ``known``: sözde geçebilecek yer ve oyuncu adları."""
    if refuses(spoken) or postpones(spoken):
        return False
    for phrase, asked in reversed(list(_clauses(spoken))):
        if not asked and _moving(phrase, known):
            return True
        if not _idle(phrase, known):
            return False
    return False


def says_nothing(spoken) -> bool:
    """Ünlem, duraksama sesi ya da yalnız başkasının aktarılan sözü."""
    return all(_HUM.fullmatch(word) for phrase, _ in _clauses(spoken) for word in phrase.split())


def _follows(spoken, known) -> tuple[bool, bool]:
    """(yola çağırıyor mu, çağırmasa da gitmeyi sürdürüyor mu); araya başka iş girdiyse ikisi de değil."""
    if refuses(spoken) or postpones(spoken):
        return False, False
    calls = ready = False
    for phrase, asked in _clauses(spoken):
        call = _CALLS.search(phrase)
        # "Sen gidiyor musun?" birlikte gitmek değildir.
        if call and not re.match(r"(?:gid|cik)\w* m[iu]s[iu]n", call[0]):
            rest = re.sub(r"\bdegil mi$", "", _CALLS.sub(" ", phrase)).split()
            if not all(word in _ROAD or word in _LANE or word in known for word in rest):
                return False, False
            calls = True
        elif not _idle(phrase, known):
            return False, False
        ready = ready or bool(_TAG.fullmatch(phrase)) or bool(_READY & set(phrase.split())) and not asked
    return calls, calls or ready


def beckons(spoken, known=frozenset()) -> bool:
    """Yola hazır olanın bu sözü arkadaşını da çağırıyor mu?"""
    return commits(spoken, known) or _follows(spoken, known)[0]


def keeps_going(spoken, known=frozenset()) -> bool:
    """Daha önce onay verenin yeni sözü gitmeyi sürdürüyor mu? Sürdürmüyorsa eski onay geçmez."""
    return says_nothing(spoken) or commits(spoken, known) or _follows(spoken, known)[1]
