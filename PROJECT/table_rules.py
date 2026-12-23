"""Masada en çok sorulan D&D 5e 2024 kuralları: yerel anlatıcı bunları modelsiz cevaplar.

Yalnız sorulan kural söylenir; hamle ya da seçenek önerilmez."""

import re

from reflex import words

ASKED = re.compile(
    r"\b(?:kac\w*|nasil|nedir|ne demek|ne (?:yap|ol|ise)\w*|\w*bilir (?:mi|mu)\w*|m[iu](?:y[iu]m|y[iu]z|d[iu]r)?|ne zaman)\b"
)
RULES = (
    (
        r"hareket\w*|yuru(?:mek|yebil)\w*|(?:speed|dash)\w*",
        r"tur\w*|kere|kez|kac|bol\w*|dash\w*",
        "Bir turda hızın kadar hareket edersin; bunu bölüp hamlenin öncesinde ve sonrasında kullanabilirsin. Dash hamlesi "
        "o tur bir hız daha ekler.",
    ),
    (
        r"(?:kac|iki|birden fazla) (?:\w+ )?(?:saldir|hamle|aksiyon|action)\w*|bonus action\w*",
        "",
        "Turunda bir action, bir de hareketin var. Bonus action ancak bir özelliğin ya da büyün verirse olur. İkinci "
        "saldırı için Extra Attack gibi bir özellik gerekir.",
    ),
    (
        r"(?:dis)?advantage\w*|(?:dez)?avantaj\w*",
        "",
        "Advantage iki d20 atıp yükseğini, Disadvantage düşüğünü almaktır. Üst üste binmezler; ikisi birden varsa "
        "birbirini götürür.",
    ),
    (
        r"kritik\w*|critical\w*|crit\w*",
        "",
        "Saldırı zarında doğal 20 kritik vuruştur: hasarın bütün zarları iki kez atılır.",
    ),
    (
        r"(?:can\w*|hp) (?:\w+ ){0,2}(?:sifir\w*|0\w*|bit\w*)|death sav\w*|olum zar\w*",
        "",
        "Canın sıfıra inince bayılırsın ve her turunun başında d20 atarsın: 10 ve üstü başarı, altı başarısızlık. Üç "
        "başarı durumunu dengeler, üç başarısızlık ölümdür. Doğal 20 seni 1 canla ayağa kaldırır.",
    ),
    (
        r"concentration\w*|konsantrasyon\w*",
        "",
        "Aynı anda tek bir büyüye concentration tutabilirsin. Hasar alırsan Constitution save gerekir: DC 10 ya da hasarın yarısı, hangisi yüksekse.",
    ),
    (
        r"opportunity\w*|firsat saldiri\w*",
        "",
        "Bir düşmanın erişiminden çıkarsan reaction ile sana bir saldırı yapabilir. Disengage hamlesi bunu önler.",
    ),
    (
        r"initiative\w*|inisiyatif\w*",
        "",
        "Initiative d20 artı Dexterity değiştiricindir; savaşta sıra yüksekten düşüğe gider.",
    ),
    (
        r"(?:short|long) rest\w*|(?:kisa|uzun) dinlenme\w*",
        "",
        "Short Rest bir saattir, Hit Dice harcayıp can toplarsın. Long Rest sekiz saattir, canın ve büyü slotların döner.",
    ),
    (
        r"armor class\w*|zirh sinif\w*|ac",
        r"ne|nasil|nedir",
        "Armor Class sana isabet etmek için gereken sayıdır: saldırı toplamı ona eşit ya da yüksekse vuruş tutar.",
    ),
)


def table_rule(text: str) -> str | None:
    """Söz bilinen bir kuralı soruyorsa kısa cevabı."""
    phrase = words(text)
    if not ("?" in text or ASKED.search(phrase)) or not ASKED.search(phrase):
        return None
    return next(
        (
            answer
            for topic, about, answer in RULES
            if re.search(rf"\b(?:{topic})\b", phrase) and (not about or re.search(rf"\b(?:{about})\b", phrase))
        ),
        None,
    )
