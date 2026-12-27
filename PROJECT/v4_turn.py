"""Vaelthar rules shared by the local and model-backed narrators."""

import re

from reflex import words
from srd52 import daily_uses

PROMPT = (
    "Plan, soru veya tereddüt dünyayı ve saati ilerletmez. Yalnız kesin beyanı uygula. "
    "Konuşmayı bitiren veya ayrılan NPC bu sahnede bir daha konuşmaz. "
    "NPC bilmediğine bilmiyorum der; duyumunu gerçek saymadan kendi inancına sadık kalır. "
    "Doğal 20 fiziksel veya sosyal imkânsızı başaramaz; olası en iyi sonucu veya bedelli çıkışı sun. "
    "Kaçırılmış ipucunu yalnız revealed=true ise an; otomatik açma. "
    "DM_SECRETS.md ve visibility: dm içeriğini asla aktarma. "
    "Bağ Zarı, dinlenme, mühür ve para sunucuya aittir; sonuç uydurma. "
)
MARK = 10
SOVREL = 10 * MARK
REST = {"inn": "Han", "monastery": "Manastır", "healer": "Şifa evi", "road": "Yol", "ruin": "Harabe"}
SAFE = {"inn", "monastery", "healer"}
PARTIAL = "İstediğin sonuç mümkün değil. Bedelini öğrenip daha dar bir hedef seçebilirsin."
#: Kişinin kendisi gitti ya da konuşmayı kapattı. "Orlim'den uzaklaşırken" oyuncuyu anlatır, sayılmaz.
EXIT = re.compile(
    r"\b(?:(?:konusmayi|sohbeti) (?:bitir|kapat|kes)(?:iyor|iyo|di|ti|ip)\w*|"
    r"(?:ayril|uzaklas|cekilip gid|cekip gid|veda ed)(?:iyor|di|ti)\b|"
    r"(?:ayrildi|uzaklasti|gitti|cekilip gitti|cekip gitti|veda etti))\b"
)
_QUOTED = re.compile(r'"[^"]*"|“[^”]*”')
FORBIDDEN = re.compile(r"\b(?:dm_secrets|gercek gecmis|kime ne soyler|visibility dm|gizli saat)\b")
ORDERS = {
    "uzun dinleniyorum": "rest",
    "uzun dinlenmeye geciyorum": "rest",
    "atesli silah kiraliyorum": "rent",
    "atesli silah satin aliyorum": "buy",
    "dua ediyorum": "pray",
}


def committed(turn):
    phrase = words(turn.action)
    return (
        turn.intent.kind == "action"
        and "?" not in turn.action
        and not re.search(
            r"\b(?:dusunuyorum|planliyorum|istiyorum|"
            r"\w+(?:sam|sem|miyorum|miyoruz)|acaba|eger|belki)\b",
            phrase,
        )
    )


def bond(archetype, die):
    if archetype not in ("Cleric", "Paladin"):
        return None
    value = die(6)
    return {
        "value": value,
        "unanswered": value == 1,
        "result": ("Dua cevapsız. Büyülerin çalışır. Hangi bedeli göze alırsın?" if value == 1 else "Bağın sürüyor."),
    }


def resting(pc, site, sheet):
    if site not in REST or pc["dead"] or not pc["hp"]:
        raise ValueError("Bu durumda dinlenemezsin.")
    safe = site in SAFE
    if safe:
        pc["hp"] = pc["max_hp"]
        pc["slots"] = sheet["slots"]
        pc.update(spent={}, **daily_uses(sheet))  # a safe rest is the Long Rest (KR12)
    else:
        pc["hp"] = max(pc["hp"], (pc["max_hp"] + 1) // 2)
    pc["hit_dice"] = 1  # current game uses level-one sheets
    return (
        "Güvenli yerde tam dinlendin."
        if safe
        else "Güvensiz yerde yalnız can zarın ve en fazla yarı cana kadar sağlığın yenilendi."
    )


def rental(card):
    if not card["seal"]:
        return "Kiralama için lonca mührü gerekiyor."
    if card["rented"]:
        return "Zaten etkin bir kira sözleşmen var."
    if card["chime"] < SOVREL:
        return "Bir aylık kiraya paran yetmiyor."
    card["chime"] -= SOVREL
    card["rented"] = True
    return "Bir aylık kira kaydedildi. Bir sovrel ödendi."


def bounded_check(check, die, success, *, modifier=None, parts=(), mode="normal"):
    """Resolve an offered check.

    ``success`` and ``text`` are the original contract and never change. When the
    caller knows the modifier, the same answer also carries a ``roll`` block so the
    table can see the arithmetic (die + modifier against the DC) instead of only the
    verdict. Old call sites that pass no modifier get the original shape back.
    """
    if check.get("impossible"):
        result = {"success": False, "text": PARTIAL if die == 20 or success else check["failure"]}
    else:
        result = {"success": success, "text": check["success"] if success else check["failure"]}
    if modifier is not None:
        result["roll"] = {
            "die": die,
            "modifier": modifier,
            "total": die + modifier,
            "dc": check.get("dc"),
            "ability": check.get("ability"),
            "mode": mode,
            "parts": [{"label": label, "value": value} for label, value in parts],
        }
    return result


def mentions(text, names):
    phrase = " " + words(text) + " "
    return {key for key, name in names.items() if " " + words(name) + " " in phrase}


def departures(text, names):
    """Sahneden kendi ayağıyla ayrılan kişiler. Kişi cümlenin öznesidir: adı ek almaz, fiil onu anlatır."""
    leaving = set()
    for sentence in re.split(r"[.!?\n]", _QUOTED.sub(" ", text)):
        if not EXIT.search(words(sentence)):
            continue
        found = mentions(sentence, names)
        if len(found) == 1:
            name = names[next(iter(found))]
            subject = re.search(rf"(?<!\w){re.escape(name)}(?![\w'’])(.*)", sentence, re.IGNORECASE | re.DOTALL)
            if subject and EXIT.search(words(subject[1])):
                leaving.update(found)
    return leaving


#: 27 Aralık 2026'ya kadar kapatan kalıp; yalnız o günlerde yanlış kapanan kişiyi geri açmak için durur.
_OLD_EXIT = re.compile(
    r"\b(?:konusmayi (?:bitir|kapat|kes)|sohbeti (?:bitir|kapat)|"
    r"(?:sahneden|oradan|yanindan|buradan) ayril|ayriliyor|gitti\b|uzaklas|cekilip git|cekip gid|veda ed)"
)


def still_gone(closed, lines, names):
    """Kapalı sayılanlardan gerçekten ayrılmış olanlar. Kaydı yalnız eski, yanlış okunan cümle kapattıysa kişi döner."""
    left = set().union(*(departures(line, names) for line in lines))
    mistaken = set()
    for line in lines:
        for sentence in re.split(r"[.!?\n]", line):
            found = mentions(sentence, names)
            if len(found) == 1 and _OLD_EXIT.search(words(sentence)):
                mistaken |= found
    return [npc for npc in closed if npc in left or npc not in mistaken]


def public_line(text, closed, names):
    if FORBIDDEN.search(words(text)):
        return "Bu bilgi masaya açık değil."
    if mentions(text, names) & set(closed):
        return "Konuşma sona erdi. Yanıt gelmiyor."
    return text


def match_order(text):
    """Match committed Vaelthar table orders even with natural Turkish phrasing."""
    phrase = words(text)
    if phrase in ORDERS:
        return ORDERS[phrase]
    if re.search(r"\b(?:uzun dinleniyorum|uzun dinlenmeye ge[cç]iyorum|tam dinleniyorum)\b", phrase):
        return "rest"
    if re.search(r"\b(?:ate[sş]li silah|t[uü]fek|tabanca)\b", phrase):
        if re.search(r"\bkiral[iı]yorum\b", phrase):
            return "rent"
        if re.search(r"\bsat[iı]n al[iı]yorum\b", phrase):
            return "buy"
    if re.search(r"\bdua ediyorum\b", phrase):
        return "pray"
    return None


def format_currency(chime):
    """Format integer chime balance into Vaelthar sovrel/mark/chime string."""
    total = max(0, int(chime))
    sovrel, rem = divmod(total, SOVREL)
    mark, rem_chime = divmod(rem, MARK)
    parts = []
    if sovrel:
        parts.append(f"{sovrel} sovrel")
    if mark:
        parts.append(f"{mark} mark")
    if rem_chime or not parts:
        parts.append(f"{rem_chime} chime")
    return ", ".join(parts)


def spend(card, amount_chime):
    """Deduct chime atomically if balance suffices; returns (ok, message)."""
    cost = int(amount_chime)
    if cost < 0:
        raise ValueError("Geçersiz tutar.")
    if card.get("chime", 0) < cost:
        return False, "Paran yetmiyor."
    card["chime"] -= cost
    return True, f"{format_currency(cost)} ödendi."
