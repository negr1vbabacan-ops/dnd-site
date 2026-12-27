"""Dövüşün kısa kaydı: aynı sonuç her seferinde başka bir cümleyle, rakibin ağzı ve silahıyla söylenir.

Sonucu ``rules_room`` belirler; burada yalnız sözü seçilir. Seçim olayın sıra numarasına bağlıdır, zar harcamaz ve
aynı kayıt her okunuşta aynı cümleyi verir. DM modeli sonucu kendisi anlatacaksa bu cümleler yalnız yedektir;
modele giden kayıt (``text``) kuru ve kesin kalır.
"""

import json
from functools import lru_cache
from pathlib import Path

from chapter_book import rivals
from openings import opening_id
from player_intent import DEFAULT_TARGET

HIT = (
    "Darbe {o} omzundan yakalıyor; nefesi kesiliyor.",
    "{f} gardını bir an geç kaldırıyor ve darbe böğrüne oturuyor.",
    "Savunmanın altından geçen darbe {o} bir adım geri atıyor.",
    "{f} darbeyi koluyla karşılıyor, kolu yanına düşüyor.",
)
CRIT = (
    "Darbe tam boşluğu buluyor: {f} iki büklüm oluyor, silahını elinde zor tutuyor.",
    "{f} geleni hiç görmüyor. Darbe {o} yerinden savuruyor.",
)
MISS = (
    "{f} son anda yana kayıyor; darbe havayı biçiyor.",
    "{f} geri çekiliyor; darbe bir karış önünde tükeniyor.",
    "{f} hamleyi okuyor ve gardıyla kenara itiyor.",
    "{f} yarım adım dönüyor, darbe yanından geçip gidiyor.",
)
FIRE_HIT = (
    "Ateş oku {o} göğsünden vuruyor; yanık kumaş kokusu yükseliyor.",
    "Alev göğsünde patlıyor; {f} kıvılcımları silkeleyip geriliyor.",
)
FIRE_MISS = (
    "Ateş oku {o} kıl payı ıskalayıp karanlıkta sönüyor.",
    "{f} eğiliyor; alev başının üstünden geçip dağılıyor.",
)
BLAST_HIT = (
    "Mor bir ışın karanlığı yırtıp {o} göğsünden vuruyor; {f} geriye savruluyor.",
    "Işın çarptığında ses çıkmıyor. {f} bir an nefes almayı unutuyor.",
)
BLAST_MISS = (
    "Mor ışın {o} kıl payı ıskalıyor; arkasındaki taş sessizce çatlıyor.",
    "{f} kendini yana atıyor; ışın geçtiği yerde havayı soğutuyor.",
)
LIGHT_HIT = (
    "Beyaz bir ışık {o} göğsünden vuruyor; üstünde kalan parıltı onu karanlıkta ele veriyor.",
    "Işık {o} yakalayıp sarıyor; {f} gözlerini kısıp geriliyor.",
)
LIGHT_MISS = (
    "Beyaz ışık {o} kıl payı ıskalayıp duvarda sönüyor.",
    "{f} başını eğiyor; ışık üstünden akıp gidiyor.",
)
SMITE = "Silahın üstünde beyaz bir ışık patlıyor."
GRAZED = "Yine de çeliğin ağırlığı omzunu sıyırıp geçiyor."
BLOODIED = "{f} artık ayakta zor duruyor."
DOWN = (
    "{f} dizlerinin üstüne çöküyor, sonra yüzüstü kapanıyor. Sırtı inip kalkıyor: baygın, ama yaşıyor.",
    "Son darbeyle {f} olduğu yere yığılıyor. Kıpırdamıyor; yine de nefesi duyuluyor.",
)
DEAD = (
    "{f} yere düşüyor ve bir daha kıpırdamıyor.",
    "{f} bir adım daha atmak istiyor, atamıyor. Yere düştüğünde artık nefes almıyor.",
)
FOE_HIT = (
    "{f} açığı görüyor; {w} bu kez hedefini buluyor. {p} yaralı.",
    "{f} aradaki boşluğa dalıyor, {w} savunmayı yarıyor. {p} kan içinde.",
    "Sahte bir hamle, ardından gerçeği: {p} yara alıyor, {f} çoktan geri çekilmiş.",
)
FOE_MISS = (
    "{f} savuruyor; {p} sıyrılıyor, {w} boşluğu biçiyor.",
    "{f} atılıyor ama {p} artık orada değil.",
    "{w} ıslık çalarak geçiyor; {p} yara almıyor.",
)
CLOSER = (
    "{f} gözünü ayırmadan aradaki yeri kapatıyor.",
    "{f} yan yan ilerliyor, her adımda biraz daha yakın.",
)

RETREATED = "Ayak sesleri geride kalıyor. Kimse peşinizden gelmiyor; bir süre yalnız kendi nefesiniz duyuluyor."
FELL_BACK = (
    "{p} gözünü rakibinden ayırmadan adım adım geriliyor.",
    "{p} gardını indirmeden araya mesafe koyuyor.",
)


def fell_back(name, turn) -> str:
    return _pick(FELL_BACK, turn).format(p=name)


def quip(foe, name, *, turned) -> str:
    if turned:
        return _upper(f"{name} tek bir laf ediyor. {foe['name']} bir an duraksıyor ve darbe boşa gidiyor.")
    return _upper(f"{name} araya bir laf atıyor ama {foe['name']} oralı olmuyor.")


def burst(foe, *, fallen) -> str:
    end = "yere yığılıyor" if fallen else "kulaklarını tutup sendeliyor"
    return _upper(f"Hava tek bir çınlamayla yırtılıyor; taşlardan toz kalkıyor. {foe['name']} {end}.")


def spark(foe, *, fallen) -> str:
    end = "yere yığılıyor" if fallen else "gözlerini kolunun arkasına saklıyor"
    return _upper(f"Uzanan elden beyaz bir ışık kopuyor. {foe['name']} {end}.")


def missiles(foe, *, fallen) -> str:
    end = "yere yığılıyor" if fallen else "kaçıyor, oklar yine de peşinden dönüyor"
    return _upper(f"Üç ışık oku havada kavis çiziyor. {foe['name']} {end}.")


def deflected(name, *, whole) -> str:
    end = "darbe boşluğa savruluyor" if whole else "darbenin hızı kesiliyor, yine de sıyırıyor"
    return _upper(f"{name} açık avucuyla araya giriyor; {end}.")


def lifted(name) -> str:
    return _upper(f"Ezgi hâlâ kulağında; {name} son anda açıyı düzeltiyor.")


def helped(foe, name) -> str:
    return _upper(f"{name} {foe['object']} oyalıyor; {foe['name']} bir an için yalnız ona bakıyor.")


def opening(foe) -> str:
    return _upper(f"{foe['name']} bir an dengesini yitiriyor; savunmasında açık bir yer var.")


BRACES = (
    "{f} sendeliyor, dizi yere değiyor; sonra dişini sıkıp doğruluyor. Bu kez geri adım atmayacak.",
    "Herkes {o} bitti sanıyor. {f} ağzındaki kanı siliyor ve silahını yeniden kaldırıyor.",
)


def braces(foe, turn) -> str:
    return _upper(_pick(BRACES, turn).format(f=foe["name"], o=foe["object"]))


FURY = (
    "{f} artık kendini korumuyor. Bundan sonra inen her darbe daha ağır.",
    "Gözlerindeki hesap siliniyor; {f} yalnız ileri bakıyor. Silahı bu kez bütün gövdesiyle geliyor.",
)


def fury(foe, turn) -> str:
    return _upper(_pick(FURY, turn).format(f=foe["name"]))


#: Ölüm zarı: kaçıncı başarı ya da başarısızlık olduğu sözden anlaşılır.
HOLDS_ON = (
    "{p} karanlıkta bir sese tutunuyor. İlk başarı.",
    "{p} göğsünün yeniden inip kalktığını duyuyor. İkinci başarı; bir tane daha yeter.",
)
SLIPS = (
    "{p} üşüyor; sesler uzaklaşıyor. İlk başarısızlık.",
    "{p} artık kendi nefesini de duymuyor. İkinci başarısızlık; bir tane daha olursa dönüş yok.",
)


def clings(name, die, successes, failures) -> str:
    lines, count = (HOLDS_ON, successes) if die >= 10 else (SLIPS, failures)
    return lines[min(count, len(lines)) - 1].format(p=name)


def beaten(foe, *, alive) -> str:
    end = "Bu dövüşü kaybettiniz ama yaşıyorsunuz." if alive else "Bu dövüş kaybedildi."
    return _upper(f"{foe['name']} ayakta kimse kalmadığını görüyor ve silahını indiriyor. {end}")


def turned_back(foe, name) -> str:
    return _upper(f"{name} sırtını dönüyor; {foe['name']} o anı bekliyormuş.")


@lru_cache(maxsize=1)
def fight_lines() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "FIGHT_LINES.json"
    return json.loads(path.read_text(encoding="utf-8"))


def lines_for(scene, foe_id) -> dict | None:
    """Silahlı rakibin savaş sözleri; dövüşmek istemeyen kişinin yoktur."""
    if foe_id == DEFAULT_TARGET:
        return fight_lines()[opening_id(scene)]
    return rivals().get(foe_id, {}).get("lines")


def _pick(options, turn):
    return options[turn % len(options)]


def _upper(text):
    return ("İ" if text[:1] == "i" else text[:1].upper()) + text[1:]


def _own(scene, foe_id, key, turn):
    """Rakibin kendi ağzından bir söz; her darbede konuşmaz. Dövüşmek istemeyen kişiler susar."""
    lines = lines_for(scene, foe_id)
    if not lines or turn % 2:
        return ""
    return f" “{_pick(lines[key], turn // 2)}”"


def player_blow(scene, foe_id, foe, turn, *, hit, critical, hp, was, top, spell=None) -> str:
    """Oyuncunun vuruşu. ``spell``: büyüyse adı. ``hp``/``was``: rakibin sonraki ve önceki canı, ``top``: tam canı."""
    if hit and hp > 0:
        options = (
            CRIT
            if critical
            else BLAST_HIT
            if spell == "eldritch_blast"
            else LIGHT_HIT
            if spell == "guiding_bolt"
            else FIRE_HIT
            if spell
            else HIT
        )
    else:
        options = (
            BLAST_MISS
            if spell == "eldritch_blast"
            else LIGHT_MISS
            if spell == "guiding_bolt"
            else FIRE_MISS
            if spell
            else MISS
        )
    text = _pick(options, turn).format(f=foe["name"], o=foe["object"])
    if hit and 2 * hp <= top < 2 * was:
        lines = lines_for(scene, foe_id)
        cry = f" “{lines['bloodied']}”" if lines else ""
        return _upper(f"{text} {BLOODIED.format(f=foe['name'])}{cry}")
    return _upper(text + _own(scene, foe_id, "hurt" if hit else "missed", turn))


def fallen(foe, turn, *, spared) -> str:
    return _pick(DOWN if spared else DEAD, turn).format(f=foe["name"])


def foe_blow(scene, foe_id, foe, name, turn, *, hit) -> str:
    weapon = (lines_for(scene, foe_id) or {"weapon": "darbesi"})["weapon"]
    text = _pick(FOE_HIT if hit else FOE_MISS, turn).format(f=foe["name"], p=name, w=weapon)
    return _upper(text) + _own(scene, foe_id, "strikes", turn)


def closing_in(foe, turn) -> str:
    return _pick(CLOSER, turn).format(f=foe["name"])


def foe_note(scene, foe_id, name, hp, top, *, spared=False) -> str:
    """DM'e: rakip şu an ne hâlde, ne istiyor. Söz uydururken sahneden kopmasın."""
    if spared:
        return (
            f"{name} baygın yatıyor ama yaşıyor: öldü deme, konuşturma. Son cümlede nefes aldığı görülsün; ne "
            "yapılacağına oyuncular karar verir."
        )
    if not hp:
        return f"{name} öldü; konuşturma."
    state = "zor ayakta duruyor" if 2 * hp <= top else "yaralı ama ayakta" if hp < top else "yara almadı"
    lines = lines_for(scene, foe_id)
    if not lines:
        return f"{name} {state}; bu dövüşü istemiyor, yalnız kendini koruyor."
    return (
        f"{name} {state}. Derdi: {lines['stake']}. Konuşursa tek, kısa, bu darbeye verilmiş "
        "bir söz söylesin: acı, öfke, korku ya da pazarlık. Genel tehdit ve sahneyle ilgisiz laf etmesin; dövüşte "
        "daha önce söylediğini yinelemesin."
    )
