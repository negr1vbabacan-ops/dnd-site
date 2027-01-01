"""Oyuncunun sözü herkese mi, yalnız DM'e ya da bir kişiye mi? Görünürlük kuralının tek yeri burasıdır.

Sıra hep aynıdır: önce sıradan kullanımlar ("fısıldayan adam", "muhafız duymasın") sözden çıkarılır, kalanda gizlilik
niyeti aranır. İki genel kural sözcük sırasına bakmaz: ``_labelled`` ("gizli" kökü söylenen söze mi bağlı?) ve
``_forbidden`` (bir yol arkadaşının duyması, görmesi, bilmesi mi istenmiyor?). ``HIDDEN`` söyleyiş biçimlerini tutar.
Kuşkuda söz özel sayılır; yanlış gizlenen söz yeniden söylenir, yanlış açılan geri alınamaz.
"""

import re
from functools import cache, lru_cache

from reflex import words

_BI = re.compile(r"\bbi\b")
DM_NAME = r"(?:dm|d m|de em|di em|dungeon master|anlatici|oyun yoneticisi)"
ONLY = r"(?:yalnizca|sadece|yalniz|bir tek|tek)"
#: Masadaki öbür insanlar; "kimse" ve "onlar" oyundaki kişiler de olabilir.
FRIEND = (
    r"(?:(?:diger|oteki|obur|baska) (?:oyuncu|arkadas|kisi)\w*|oyuncular\w*|arkadas\w*|"
    r"digeri(?:ne|nin|nden)|(?:digerler|otekiler|oburler|baskas|baskalar)\w*)"
)
ANYONE = rf"(?:{FRIEND}|kimse\w*|kims\w*|herkes\w*|onlar\w*|ona|ondan|geri kalan\w*)"
#: Bunlardan saklanan şey arkadaştan saklanmıyordur.
FOE = (
    r"(?:muhafiz|nobetci|bekci|haydut|asker|dusman|canavar|goblin|yaratik|hirsiz|esir|katil|devriye|koylu|tuccar|"
    r"kaptan|kral|lord|leydi|baron|subay|komutan|gardiyan|hanci|korsan|ejderha)\w*"
)
_TELL = r"(?:soyl|anlat|sor(?!un)|konus|seslen|ilet|aktar|paylas|bildir|itiraf ed|acikl|mirildan|haber ver|ekl)"
#: Birinci kişinin söyleme fiili ya da onun zarf hâli.
SAYS = (
    rf"(?:{_TELL}\w*(?:[iu][mz]|[iu]p|[ae]rek|arak|sem|sam|mek|mak|m[ae]m|cem|cam)|"
    r"d(?:iyor[uo][mz]|iyoz|iyom|eyip|iyerek|edim|erim|iyeyim|iyecegi[mz]|i(?:ye|y)?c[ae][mz])|"
    r"(?:soyl|anlat|sor|konus|de|di)\w*bilir m[iu]y[iu][mz]|demem (?:lazim|gerek\w*)|demek isti\w*)\b"
)
VOWS = r"(?:soz veriyor\w*|yemin ediyor\w*)\b"
#: Bilmek ve duymak; "gizli" işin bilgi olduğunu gösterir.
_LEARN = r"(?:duy|bil|oku|ogren|isit|anla|sez|gor|fark et|farkina var|haberi? ol|haberdar ol)"
#: Konuşulan şeyin kendisi: "bu bilgi dışarı çıkmasın".
_MATTER = (
    r"(?:bilgi|laf|soz(?!ler\b)|haber|sir|sey|konu|"
    r"(?:konustuk|dedik|anlattik|soyledik|soyleyecek)l?[ae]?r?[iu]?[mn])\w*"
)
_NO_MORE = r"m[ae](?:y[ie]n|yiniz|sen|san|seniz|saniz|ni|lisin|melisin)?"
#: "Söylemeyeceksin", "anlatmayacağına söz ver": gelecek zamanla yasak.
_NEVER = r"m[ae]y[ae]c[ae](?:ksin(?:iz)?|g[iu]n(?:iz)?[ae])"
#: Sözü ya da işi başkasına ulaştırmak; "kutuyu kapıya taşıma" ile karışmasın diye yalnız kişiyle sayılır.
_SHOW = r"(?:hissettir|goster|yansit|ispiyonla|oku|okut|dinlet)"
_TELLING_NO = (
    r"(?:soyle|anlat|(?:bahs|belli |acik )et|ilet|aktar|bildir|citlat|sezdir|caktir|duyur|yetistir|acikla|haber ver)"
    rf"{_NO_MORE}"
)

ORDINARY = re.compile(
    r"\bfisildayan\w*|"
    r"\b(?:alcak|kisik) (?:bir )?sesle(?= (?:\w+ ){0,2}(?:soyleyen|konusan|soran|anlatan)\b)|"
    # "Selma sana ne fısıldadı?", "bana bir şey fısıldadı": başkasının fısıltısı konuşuluyor.
    r"\b(?:ne|neler|neyi|kim|kime|kimin|niye|neden) (?:\w+ ){0,3}?fisild\w*\b(?<!u[mz])(?<!i[mz])|"
    r"\b(?:bana|bize|kulagima) (?:\w+ ){0,4}?fisild(?:adi|iyor|ar)(?:lar|du|di|sa)?\b|"
    r"\bfisild(?:adi|iyor)(?:lar|n|niz|sun)? m[iu]\w*|"
    r"\bkulagina (?:kupe|bak|bagir|vur|gel|carp|takil|tak|yumruk|ok|sesler|bir ses)\w*|"
    rf"\b{FOE} (?:(?:bizi|beni|bunu|sesimizi|hicbir sey|bir sey) )?{_LEARN}m[ae](?:sin(?:lar|ler)?|d[ae]n)\b|"
    r"\b(?:bir|yeten\w*|guc\w*) sir m[iu]\b|\bbu (?:\w+ )?sir m[iu]\b|"
    # Dünyanın sırrı, ezgi, aktarılan uyarı, kralın kulağı: oyuncunun kendi sırrı değil.
    r"\bbu (?:\w+ )?sir\w* (?:\w+ )?(?:ne(?! olur)|nedir|neyin|yuzunden|icin|ugruna|hakkinda|"
    r"nasil|neden|nere\w*|kim\w*|coz\w*)\b|"
    r"\b(?:alcak|kisik|dusuk|hafif|yavas|sessiz) (?:bir )?sesle (?:\w+ ){0,2}?"
    r"(?:sarki|turku|ninni|ezgi|ilahi|melodi|dua)\w*|"
    rf"\b{_TELLING_NO} (?:de(?:di(?!m)|mis)\w*|diyor(?!um)\w*)|\b{FOE} kulagina (?:git|gid|ulas|var)\w*|"
    rf"\b(?:{FOE}|beni|bizi) (?:\w+ ){{0,2}}?{_LEARN}m[ae]\w*(?:ni|nu) istemiyo\w*|"
    r"\bsesimi (?:alcaltip|kisip|dusurup) (?:\w+ ){0,4}(?:bekl|izl|dinl|ilerl|yuru|gec)\w*$|"
    # Yanındakilere seslenip yabancıdan saklıyor: "onlara anlatma, biz hallederiz", "sessiz konuşalım, nöbetçi yakın".
    rf"\b(?:onlara|{FOE}) (?:\w+ ){{0,3}}?{_TELLING_NO}(?= (?:\w+ )?biz )|"
    rf"\b(?:sessiz|sessizce|usulca|yavas|(?:alcak|kisik) sesle) konus(?:alim|un)\b(?= (?:\w+ ){{0,3}}?{FOE}\b)"
)
#: Sessiz kalma çağrısı: gizlenen söz değil, grubun hareketidir.
STEALTH = re.compile(
    rf"^(?:\w+ ){{0,5}}(?:kimse|onlar) (?:(?:bizi|beni|bunu|sesimizi) )?{_LEARN}m[ae]sin(?:lar|ler)?\b"
    r"(?: \w+){0,5}$"
)
_QUIETLY = re.compile(r"\b(?:sessiz|yavas|parmak|egil|saklan|sus|golge|karanlik|diye)\w*")
#: Cümle bir hareketle bitiyor; ardından gelen bilgi ("... diye eğiliyorum, şifre yedi") onu yeniden sır yapar.
_MOVES = re.compile(
    r"(?:[ae]l[iu]m|[iu]yor[uo][mz]|"
    r"\b(?:bizi|sus|susun|ol|olun|yuru|yuruyun|egil|egilin|saklan|saklanin|\w+m[ae]sin))$"
)
HIDDEN = re.compile(
    r"\b(?:"
    # Nasıl söylendiği
    r"fisild\w*|fisiltiyla|fisiltim var|fisilti (?:ile|halinde)|fisiltimi? (?:dinle|duy|al)|"
    r"kulag?k?(?:ina|lar?ina|iniza)|kulagini(?:zi)? (?:\w+ )?(?:ver|uzat|yaklastir|yanastir|ac)|"
    r"(?:alcak|kisik|dusuk|hafif|yavas|sessiz|kisilmis|belirsiz|duyulmaz) (?:bir )?(?:ses|ton)(?:le|la|imle|umla)|"
    r"ses(?:imi| tonumu) (?:iyice |biraz )?(?:alcalt|kis|dusur)\w*|"
    rf"(?:sessizce|gizlice|gizliden|usulca|hissettirmeden|sezdirmeden|belli etmeden|caktirmadan) (?:.* )?(?:{SAYS}|"
    rf"{VOWS})|"
    rf"(?:{SAYS}|{VOWS}) (?:sessizce|gizlice|gizliden|usulca|caktirmadan)|"
    rf"(?:kenara|koseye|bir yana) (?:cek|al)\w*[iu]p (?:.* )?{SAYS}|kenara cekip usulca|"
    rf"(?:bas basa|ikimiz yalnizken|yalniz kal[iu]nca|aramizda) (?:\w+ )?(?:{SAYS}|konus\w*)|"
    # Kimin bilmeyeceği
    rf"{_LEARN}m[ae]sin(?:lar|ler)?(?<!gormesin)(?<!anlamasin)(?<!gormesinler)(?<!anlamasinlar)|"
    rf"{ANYONE} (?:\w+ ){{0,3}}?{_LEARN}m[ae](?:sin(?:lar|ler)?|sini|meli\w*|mali\w*|z(?:se|sa)\w*|yacak\w*|yecek\w*)|"
    r"ortaya cikmasin|"
    rf"{FRIEND} (?:\w+ ){{0,3}}?{_LEARN}m[ae]d[ae]n|"
    rf"\w+ (?:\w+ ){{0,2}}?(?:duy|duyur|isit|ogren|sez|fark et)m[ae]d[ae]n (?:.* )?{SAYS}|haberi? olmadan|"
    rf"{FRIEND} (?:\w+ )?(?:caktirmadan|fark ettirmeden|sezdirmeden|hissettirmeden|belli etmeden|gizlice)|"
    rf"(?:{FRIEND}|kimsenin|ekibin|grubun|partinin|masadakiler\w*) (?:\w+ )?haberi yok|"
    r"(?:kimseye|ona) (?:\w+ )?(?:tek|bir) (?:kelime|soz|laf) etme\w*|"
    rf"kimsenin (?:\w+ )?{_LEARN}m[ae]y?[ae]cagi|{FRIEND} (?:\w+ ){{0,2}}?{_LEARN}m[ae]dig\w*|"
    rf"{_MATTER} (?:\w+ ){{0,2}}?(?:burada|bu odada|icimizde|sizde) (?:kalsin|kalmali|kalacak)|"
    rf"{_MATTER} (?:\w+ ){{0,2}}?(?:disari (?:cik|siz)|yayil|sizdir)m[ae](?:sin|yin)?|"
    r"(?:konustuk|dedik|anlattik|soyledik|soyleyecek)l?[ae]?r[iu][mn]\w* (?:\w+ )?(?:gizli|sir)|"
    r"(?:kimseye|baskasina|ona) (?:bunu |bundan |hicbir sey )?(?:acma|sizdirma|yayma|fisildama)(?:yin)?|"
    r"ikimizin (?:\w+ )?sirri|"
    rf"{FRIEND}(?<=d[ae]n) (?:\w+ ){{0,3}}?(?:gizl\w*|sakl(?!an)\w*|habersiz\w*)|"
    # Kesme işareti sözcüğü böler: "Kaelan'dan sakla" özel ada gelen ektir.
    r"(?:ondan|onlardan|herkesten|kimseden|d[ae]n|t[ae]n) (?:\w+ ){0,2}?(?:gizl\w*|sakl(?!an)\w*|habersiz\w*)|"
    rf"(?:\w+ )?{_LEARN}m[ae]\w*(?:ni|nu) (?:\w+ )?(?:istemi\w*|istemem)|"
    rf"{_LEARN}m[ae]\w*n[ae] (?:hic )?gerek yok|{_LEARN}s[iu]n(?:ler|lar)? istemi\w*|"
    rf"{FRIEND} (?:\w+ )?(?:bilmiyor\b(?! m[iu])|(?:duymadi|gormedi|ogrenmedi) ama)|kimse bilmiyor ama|"
    rf"{_MATTER} (?:\w+ ){{0,2}}?tasima(?:yin)?|"
    rf"{DM_NAME} \w+ n?[iu]n (?:\w+ )?haberi yok|"
    # Kime söylenmeyeceği, gösterilmeyeceği
    rf"(?:{ANYONE}|\w+ [yn]?[ae]) (?:\w+ ){{0,3}}?(?:{_TELL}\w*?|bahset){_NEVER}|"
    rf"bunu (?:yay|sizdir|duyur|acik et)m[ae](?:yin)?|{_MATTER} (?:\w+ )?aramizda|"
    rf"(?:{_MATTER}|bu) (?:\w+ )?(?:bizden|aramizdan|buradan) cikm[ae]sin|"
    rf"{_MATTER} (?:\w+ )?sende kal(?:sin|acak|mali)|(?:{FRIEND}|\w+ n?[iu]n) {_LEARN}m[ae]y[ae]c[ae]gi|"
    r"gizli (?:bir )?sey goster\w*|sonraki (?:\w+m gizli|gizli$)|(?:gizli|ozel) (?:bir sey )?yaz(?:iyor|acag|ay)\w*m|"
    rf"^{DM_NAME} (?:\w+ ){{0,3}}?(?:gor|anla)m[ae]sin(?:lar|ler)?|"
    rf"(?:{FRIEND}|kimse\w*|bunu ona|ona(?= (?:bunu|bunlari|sakin|{_SHOW}))|\w+ [yn]?[ae]) (?:\w+ ){{0,3}}?"
    rf"(?:{_SHOW}(?:{_NO_MORE}|{_NEVER})|yansim[ae]sin)|"
    rf"(?:{FRIEND}|\w+ [yn]?[ae]) (?:\w+ ){{0,3}}?(?:{_SHOW}|{_TELL}\w*?)m[ae]d[ae]n|"
    r"agz\w*n?[dt]?[ae]?n? (?:\w+ ){0,2}?kac[iu]rm\w*|caktirma(?:yin)? ama|sesli (?:oku|soyle|tekrarla)m[ae](?:yin)?|"
    # "İksiri kendine sakla" eşya verir; "bunu / bu bilgiyi kendine sakla" sır verir.
    rf"(?:^|(?:bunu|{_MATTER}|\w*[^\Wiu]) )(?:kendine|icinde) (?:sakla|tut)(?:yin|malisin|)|"
    rf"(?:{ANYONE}|\w*[ae]) (?:\w+ ){{0,3}}?{_TELLING_NO}|(?:sakin|lutfen) (?:bunu )?{_TELLING_NO}|"
    rf"(?:{ANYONE}) (?:\w+ ){{0,3}}?(?:soyle|anlat|bahset|belli et|acik et|goster|acikla)"
    r"m(?:[ae]yelim|[ae]yalim|ez(?:sen|sin)\w*|"
    rf"az(?:san|sin)\w*)|"
    rf"(?:{FRIEND}|kimseye) (?:\w+ ){{0,3}}?(?:soyle|anlat|bahset|acikla)m[ae]dim|"
    r"\w+(?:le|la) (?:\w+ ){0,3}?paylasma(?:yin|yiniz|yalim|san|dim)?|"
    # Yalnız kimin bileceği
    rf"{ONLY} {DM_NAME} (?:e|ye|icin|duysun|bilsin)|{ONLY} (?:\w+ )?(?:sen|siz|ikimiz\w*|biz|sana|size|senin|seninle)"
    r" (?:\w+ ){0,2}?(?:duy|bil(?!iyorsun|ir)|ogren|soyl|anlat|diyor|paylas|itiraf|acikl)\w*|"
    rf"{ONLY} bana (?:\w+ ){{0,2}}?(?:soyle|goster|anlat|fisilda|cevap)\w*|{ONLY} \w+ duyacagi|"
    rf"{ONLY} ben (?:\w+ )?(?:duy|gor|bil|oku)(?:[ae]y[iu]m|m[ae]l\w*)|{ONLY} sana (?:\w+ )?(?:yaz|aciyor|actim)\w*|"
    rf"{FRIEND} (?:\w+ ){{0,2}}?(?:duy|bil|ogren|gor|anla)[aeiu]?rs[ae]\b|"
    rf"ona (?:caktir|sezdir|hissettir|fark ettir)m[ae]d[ae]n|"
    rf"{ONLY} ikimiz (?:gor|oku)\w*|{ONLY} (?:sen|siz|{DM_NAME}) (?:gor|oku)(?:sun|un|meli\w*|mali\w*|)|"
    r"(?:gizli|ozel|gizlice|ozelden|sessizce) (?:cevap|yanit)\w*|(?:cevab|yanit)\w* (?:\w+ )?"
    r"(?:gizli|ozel|gizlice|ozelden)|"
    rf"sen(?:den|in) (?:baska\w*|disinda) (?:\w+ ){{0,2}}?(?:{_LEARN}|soyle\w*|anlata)m\w*|"
    r"(?:aramizda|ikimizin arasinda|benimle senin aranda|seninle (?:benim )?aramda|seninle aramizda|(?:bilgi|laf|soz|"
    r"haber)\w* sende)"
    r" (?:\w+ ){0,2}?(?:sir\w*|sakli|gizli|kalsin|kalmali|kalacak|kalir|tut(?:alim|ar|un|)\b)|"
    # Sır, gizli, özel
    r"bu(?:nu)? (?:\w+ ){0,2}?sir|sirr?imi?z?i?(?<!sirim)(?<!sirimi)(?<!sirimiz)|"
    r"(?:sana|size) (?:\w+ ){0,2}?sir(?! (?:sor|m[iu]))|(?:bir )?sir (?:ver(?:iyorum|eyim|ecegim|icem|cem|mek|mem|"
    r"sem)|soyl\w*|olarak|paylas\w*|acikl\w*|sakla(?:r|yabil\w*|yalim|)\b|"
    r"tut(?:ar|abil\w*|alim|)\b|kalsin|kalmali)|"
    # Kendi sözüne ya da işine gizli demek; "bu gizli kapı" değil.
    r"(?:sozum|lafim|mesajim|sorum|hamlem|niyetim|planim|notum|isim) (?:\w+ )?gizli|"
    rf"^{DM_NAME} (?:\w+ ){{0,2}}?gizli olarak|gizli (?:bir )?(?:hamle|eylem|hareket) yap\w*|"
    r"gizli (?:bir )?(?:hamlem|niyetim|planim|amacim)|bunu (?:gizlice|gizli gizli|caktirmadan) yap\w*|"
    r"bu aramizda(?! (?:duran|olan|sorun))|(?:sen ve ben|ikimiz) (?:\w+ )?bil(?:elim|ecegiz)|"
    r"(?:gizli|sakli) (?:kalsin|kalma(?:si|li)\w*|kalacak|tut\w*)|agzini (?:siki|kapali) tut\w*|"
    rf"(?:gizli|ozel) (?:olarak )?(?:bir |birkac )?(?:(?:sey|soru|not|mesaj|haber|bilgi)\w* )?(?:{SAYS}|konus\w*)|"
    r"(?:gizli|ozel) (?:bir )?(?:sey|soru|not|mesaj|haber|bilgi)(?:im|m|um) (?:var|olacak)|"
    rf"(?:sana|size) ozel(?:den)? (?:{SAYS}|konus\w*)|ozelden|"
    rf"{DM_NAME} (?:bu )?(?:sozum|mesajim|notum) sana ozel(?! (?:bir )?(?:yeten|guc|esya|beceri|saldiri))|"
    rf"{DM_NAME} (?:e |ye |icin |(?:bu |bunu )?sana )?(?:bu |bunu )?ozel(?! (?:bir )?(?:yeten|guc|esya|beceri|"
    rf"saldiri))|"
    rf"{DM_NAME} (?:bu |bunu )?{ONLY} (?:sana|senin icin)"
    r")\b"
)
#: Söylenen sözün, istenen cevabın adları. "Gizli bir plan kuralım" ise masanın ortak işidir.
_WORD = (
    r"(?:(?:soz(?!les)|laf|mesaj|bilgi|haber|soru|sorum|cevap|cevab|yanit|sey|itiraf|istek|istegi|cumle|ricam|"
    r"konusma)\w*|"
    r"not(?:um\w*|lar\w*|u)?|\w+(?:[dt][iu]g[iu]m|[dt][iu]kl[ae]r[iu]m|[ae]c[ae]g[iu]m|[ae]c[ae]kl[ae]r[iu]m)(?!iz)\w*)"
)
#: "gizli" yüklemken özne olabilenler: "bu bölüm gizli", "hamlem gizli kalsın".
_SUBJECT = re.compile(
    rf"(?:{_WORD}|bu|bun\w*|sun\w*|burasi|(?:bolum|kisim|kism|parca|satir|konu|mesele|durum)\w*|"
    r"(?:plan|hamle|niyet|hareket|eylem|karar|amac|is)[iu]?m)"
)
_ROOT = re.compile(r"(?:gizli(?:dir|ce)?|gizlilik|ozel(?:dir)?|sir(?:dir)?|mahrem)")
#: Kök ile bağlandığı söz arasında durabilenler.
_BETWEEN = frozenset(
    "bir birkac cok tamamen bana sana size aramizda ikimize yalniz sadece yalnizca olarak biraz hala".split()
)
#: Kökten sonra gelince onu yüklem yapanlar: "gizli olsun", "gizli lütfen", "gizli rica ediyorum".
_BOUND = re.compile(
    r"(?:ol(?:sun|mali|arak|acak|maz)|kal\w*|tut\w*|ama|fakat|lutfen|tamam|cunku|rica|isti\w*|ister\w*|lazim|"
    r"gerek\w*|sart|onemli|kimse\w*|sakin|dm|bu|bunlar|"
    r"(?:yap|soyl|anlat|yaz|konus|sor|paylas)(?!\w*(?:di|dilar|lar|ler)$)\w*|diy\w*)"
)
#: Dünyadaki bir yazı, soru ya da başkasının sözü: "mektupta gizli bir mesaj var mı".
_WORLDLY = re.compile(
    r"\b(?:m[iu]\w{0,5}|degil|yok|ne|nerede\w*|nasil|kim\w{0,3}|bana|bize|"
    r"(?:ar[ai]|bul|coz|getir|tasi|yakala|ele gecir)\w*|\w+(?:iyorlar|iyormus|uyorlar|mislar))\b"
)
#: "Gizlilik zarı atıyorum": beceri.
_SKILL = re.compile(
    r"\bgizlilik (?:\w+ )?(?:zar|at[iay]|kontrol|beceri|yetenek|kullan|bonus|dene|puan|check)\w*"
)

_SENSE = r"(?:duy(?:ul|ur)?|bil(?:in)?|ogren(?:il)?|isit(?:il)?|haber(?:i|dar)? ol|farkina var|soylen|anlatil|yayil)"
#: Görmek ve anlamak dünyada da olur; kimden saklandığı da söylenmeli.
_SIGHT = (
    r"(?:gor(?:un|ul)?|anla(?:sil)?|sez(?:il)?|goster(?:il)?|oku(?:n)?|fark ed?[it]l?|yansi(?:til)?|dinlen|gozuk|"
    r"belli (?:ol|edil))"
)
#: Söz, mesaj ya da ekran ona ulaşmasın; "kılıç ona düşmesin" değil.
_REACH = re.compile(
    rf"\b(?:{_WORD}|bu|\w*ekran\w*) (?:\w+ ){{0,4}}?"
    r"(?:git|dus|ulas|cik|var|gec|iletil|aktaril)m[ae](?:sin|m[ae]li|m[ae]si)"
)


def _unwanted(verb) -> str:
    """Fiilin her olumsuz istek biçimi: duymasın, duymaması lazım, duymasını istemem, duymamalı, duymasa iyi olur."""
    return (
        rf"{verb}m[ae](?:sin(?:lar|ler)?|m[ae]li\w*|m[ae]s[iu]\w*|"
        r"s[iu]n[iae]n? (?:\w+ )?(?:istem\w*|gerek yok|izin verme\w*)|"
        r"(?:lar|ler)[iu]n[iae] (?:\w+ )?(?:istem\w*|gerek yok|izin verme\w*)|"
        r"s[ae](?:lar|ler)? (?:\w+ )?(?:iyi|daha|olur|sevin\w*|keske)|s[iu]nlar)"
    )


_NOBODY = (
    r"(?:duyan|bilen|ogrenen|isiten|goren|okuyan|anlayan|fark eden|haberi olan|soyleyen) (?:\w+ )?"
    r"(?:olmasin|cikmasin|olmamali|olmamasi|olursa)"
)
_KEEP_OUT = re.compile(rf"\b(?:{_unwanted(_SENSE)}|{_NOBODY})")
_KEEP_UNSEEN = re.compile(rf"\b{_unwanted(_SIGHT)}")
#: Kimden: yol arkadaşı, "o", "kimse" ya da kesme ekiyle ayrılmış özel ad.
_SOMEONE = re.compile(
    rf"\b(?:{FRIEND}|kims\w*|biri(?:si|leri)?(?:n\w*)?|o|ona|onun|ondan|onda|onlar\w*|yanimdaki\w*|masada\w*|ekip\w*|"
    r"grup\w*|grub\w*|parti\w*|\w{2,} (?:[yn]?[aeiu]|[iu]n|n[iu]n|[dt][ae]n?))\b"
)
#: "Bizi görmesinler": saklanan söz değil, grubun kendisi.
_OURSELVES = re.compile(r"\b(?:bizi|beni|bize|bana|izimizi|golgemizi|isigi\w*)\b")
#: Adı bilinen kişiler FOE gibidir; cümle başındaki ad ise yalnız seslenmedir ("Selma, duyan olmasın").
_AIMED = r"(?: (?:[yn]?[aeiu]|[iu]n|n[iu]n))? (?:(?:bundan|hicbir sey|bir sey|hic|\w+[iu]) )?"

#: "Gizli mesaj: ...", "(özel) ...", "Selma, sana özel: ...".
LABEL = re.compile(
    r"\b(?:gizli|özel|ozel|gizlice|özelden|fısıltı|sır|aramızda)(?:\s+(?:bir\s+)?(?:mesaj|not|söz|bilgi)\w*)?\s*[:;]|"
    r"\bbu (?:çok |tamamen )?gizli\s*[,.!…–-]|[(\[*]\s*(?:gizli|özel|fısıl|sır\b|sadece dm|dm['’]?e)",
    re.IGNORECASE,
)
#: Mikrofon iki noktayı yazmaz.
OPENS = re.compile(
    rf"^(?:{DM_NAME} |\w+ )?(?:gizli|ozel) (?:mesaj|not)(?:im|um)?\b"
    r"(?! (?:\w+ )?(?:nerede|m[iu]|var mi|nedir|bul\w*|ar[ai]\w*|oku\w*|gor\w*|al\w*|ver\w*|yaz\w*)\b)"
)
#: "Bana yalan söyleme", "ona öyle deme": sır değil, sitem.
SCOLDING = re.compile(
    rf"\b(?:bana|bize|{FOE}) (?:\w+ ){{0,3}}?{_TELLING_NO}\b|"
    rf"\b(?:yalan|oyle|boyle|sarki|turku|masal|sacma\w*) (?:sey\w* )?{_TELLING_NO}\b|"
    r"\b(?:benimle|bizimle) (?:\w+ )?paylasma\w*"
)
#: Söz daha gelmedi, geleceği haber verildi: "sana bir şey fısıldayacağım", "özel konuşabilir miyiz?".
PRELUDE = re.compile(
    r"\b(?:(?:fisild[ai]|soyle|anlat|yaz|ver|sor|de|di|konus|acikla|paylas|itiraf ed|goster|ilet)\w*?"
    r"(?:acagi[mz]|ecegi[mz]|[iu]?y?c[ae][mz]|[ae]y[iu]m|[ae]l[iu]m|s[ae]m|[ae]?bilir m[iu]y[iu][mz]|"
    r"m[ae]k isti\w+|m[ae]m (?:lazim|gerek\w*)|m[ae]liyim)|"
    r"(?:fisildiyorum|egiliyorum|fisiltimi? (?:dinle|duy)|sana ozel|(?:mesaji|notu|fisilti)m(?: var)?|mesaj|"
    r"(?:sey|sirr?|soru|haber|bilgi)\w*m (?:var|olacak)|gizli|ozel)|"
    r"kulagini(?:zi)? (?:\w+ )?(?:ver|uzat|yaklastir|yanastir|ac))$|"
    # Fısıldama haberi cümlenin ortasında da haberdir: "fısıldayacağım, sesi kapat".
    r"\bfisild[ai]\w*(?:acagi[mz]|[iu]?y?c[ae][mz]|m[ae]m (?:lazim|gerek\w*))\b"
)
#: "Selma'yı kenara çekiyorum": hareket herkese açıktır, ardından gelen söz değil. Kesme eki özel adı gösterir.
_ASIDE = re.compile(r"\b\w+ [yn]?[iu] (?:bir |biraz )?(?:kenara|koseye|yana) cek(?:iyorum|tim)$")
#: Haberin sonuna eklenen "hazır mısın?", "olur mu?" onu değiştirmez.
_ASKING = re.compile(
    r"(?: (?:(?:hazir|musait|duyuyor|dinliyor|orada) m[iu]s[iu]n\w*|(?:tamam|olur|uygun) m[iu]|m[iu]|sana|simdi|dinle|"
    r"bak|dm|lutfen|hazir ol))+$"
)
#: Sözün girişi; sır daha söylenmedi: "Şöyle ki.", "Hmm.", "Nasıl desem."
_LEADS_IN = frozenset(
    "soyle ki sey hm hmm himm hmmm e ee eee ya yani bak dinle simdi peki tamam evet nasil desem soylesem anlatsam "
    "anlatayim sana bana bir bi dakika saniye iste neyse pekala hazir misin bekle dur once".split()
)
PRELUDE_WORDS = 10


@cache
def _folk() -> str:
    """Oyunun yazılı kişileri: adları ve tek sözcüklük işleri."""
    from player_intent import LOCALS, VISITORS, load_openings

    names = [entity.name for entity in (*VISITORS, *(one for local in LOCALS.values() for one in local))]
    for opening in load_openings().values():
        for entity in opening["entities"]:
            if entity["id"].startswith(("guard_", "companion_", "opponent_", "rescuer_", "worker_")):
                names.append(entity["name"])
    return "|".join(sorted({token for name in names for token in words(name).split() if len(token) > 3}))


def _known() -> str:
    return rf"(?:{FOE}|(?:{_folk()})\w{{0,4}})"


def _clauses(text):
    """Noktalama cümleyi böler; mikrofon noktalama yazmadıysa söz tek parçadır."""
    for part in re.split(r"[.,;:!?…()\[\]–—]+", text):
        if phrase := _BI.sub("bir", words(part)):
            yield phrase


def _labelled(clause) -> bool:
    """ "gizli", "özel", "sır" söylenen söze mi bağlı, yoksa "gizli geçit" gibi bir nesneyi mi niteliyor?"""
    clause = ORDINARY.sub(" ", _SKILL.sub(" ", clause))
    asked = _WORLDLY.search(clause) and not re.search(r"\b(?:cevap|cevab|yanit)\w*", clause)
    tokens = clause.split()
    if asked:
        return False
    for at, token in enumerate(tokens):
        if not _ROOT.fullmatch(token) or token == "gizlice":
            continue
        after = [word for word in tokens[at + 1 :] if word not in _BETWEEN]
        before = [word for word in tokens[:at] if word not in _BETWEEN]
        if after and re.fullmatch(_WORD, after[0]):
            return True
        if after and not _BOUND.fullmatch(after[0]):
            continue
        calls = before and re.fullmatch(rf"{DM_NAME}|{_folk()}", before[-1])
        if token == "gizlilik" and after and re.fullmatch(r"lazim|gerek\w*|sart|onemli", after[0]):
            continue  # "burada gizlilik önemli": sessiz ilerlemek
        if token == "gizlilik" or not before or calls or _SUBJECT.fullmatch(before[-1]):
            return True
    return False


def _forbidden(clause) -> bool:
    """Birinin duyması, bilmesi, görmesi istenmiyor; o kişi açıkça oyun dünyasından değilse yol arkadaşıdır."""
    aimed = rf"\b{_known()}{_AIMED}(?=(?:{_unwanted(_SENSE)}|{_unwanted(_SIGHT)}))"
    if re.search(aimed, clause) and not re.search(rf"\b(?:{FRIEND}|kimse\w*|ona|onun|o)\b", clause):
        return False
    someone = _SOMEONE.search(clause)
    if _KEEP_OUT.search(clause):
        return bool(re.search(rf"\b(?:{FRIEND}|ona|onun)\b", clause)) or not re.search(r"\b(?:bizi|beni)\b", clause)
    kept = _KEEP_UNSEEN.search(clause) or _REACH.search(clause)
    return bool(someone and kept and not _OURSELVES.search(clause))


@lru_cache(maxsize=4096)
def is_hushed(text: str) -> bool:
    """Söz yalnız sahibine ve fısıldadığına mı ait? Sessizce yürümek ya da DM'e seslenmek özel değildir."""
    if LABEL.search(text):
        return True
    phrase = SCOLDING.sub(" ", ORDINARY.sub(" ", _BI.sub("bir", words(text))))
    if not re.search(rf"\b(?:{FRIEND}|kimse\w*|ona|onun|o)\b", phrase):
        # "Selma duymasın": saklanan kişi oyunun içinden.
        phrase = re.sub(
            rf"\b{_known()}{_AIMED}(?:{_unwanted(_SENSE)}|{_unwanted(_SIGHT)})", " ", phrase
        )
    phrase = " ".join(phrase.split())
    quiet_move = STEALTH.search(phrase) and _QUIETLY.search(phrase) and _MOVES.search(phrase)
    if quiet_move and not re.search(rf"\b{SAYS}", phrase):
        return False
    if HIDDEN.search(phrase) or OPENS.search(phrase):
        return True
    return any(_labelled(clause) or _forbidden(clause) for clause in _clauses(text))


def announces(*lines: str) -> bool:
    """Oyuncu sırrı değil, geleceğini mi söyledi? Öyleyse aynı oyuncunun sonraki tek sözü de özeldir.

    ``lines``: oyuncunun son sözleri, en yenisi önde. Aradaki boş giriş hakkı tüketmez."""
    heard = [_BI.sub("bir", words(line)) for line in lines]
    for at, phrase in enumerate(heard):
        # Seslenilen ad sonda da olabilir: "Kulağını uzat Selma".
        ends = (phrase, phrase.rpartition(" ")[0] if "kulagini" in phrase else "")
        if _ASIDE.search(phrase):
            return True
        if any(PRELUDE.search(_ASKING.sub("", end)) for end in ends) and is_hushed(lines[at]):
            return len(phrase.split()) <= PRELUDE_WORDS
        called = heard[at + 1].split() if at + 1 < len(heard) and " " not in phrase else ()  # yalnız "Selma..."
        if len(phrase.split()) > 4 or not set(phrase.split()) <= _LEADS_IN.union(called):
            return False
    return False
