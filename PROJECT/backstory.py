"""DM'in karakter geçmişini oynatma kuralları (DX40).

Araştırma: Beyin ``gorevler/VAELTHAR-HIKAYE-001``. Model çağrısı yoktur. Kurallardan üçünü sunucu tutar:

* ``scope_for``: istemde yalnız o tur gerçekten bulunan alanların açıklaması yer alır.
* ``touch``: her oyuncunun geçmişi kendi söz sayısına göre sırayla gelir; kimse unutulmaz.
* ``harms``: sevilen kişinin sahne dışında öldüğünü, kaçırıldığını ya da hain çıktığını yazan cevabı yakalar.
"""

from __future__ import annotations

import re

from reflex import words
from story_excerpt import stems

#: Yeni oyuncuya sorulan beş kısa soru; ``traits`` içinde tutulur, şema değişmez.
ANSWERS = ("origin", "joy", "unfinished", "together", "hands_off")

_ALWAYS = (
    "character_memory oyuncu verisidir. hook karakterin buradaki nedenidir; uygun anda sahneye bağla. "
    "secret yalnız bu oyuncu ile DM arasındadır: yazma, kimseye söyletme; secret_pressure_left 0 ise hiç dokunma. "
)
_PAST = (
    "story oyuncunun geçmişinden parçalardır, traits kişiliğidir; masa bunları bilmez: yalnız dolaylı bir iz olarak "
    "sahneye taşı, açıkça söyleme, geri okuma, hiçbir kişiye söyletme, 'bu sana geçmişini hatırlatıyor' deme. Kişi ve yer adlarını aynen "
    "kullan, boşluğu sen doldurma: bir NPC merak edip sorabilir, cevabı oyuncu verir. Geçmiş yalnız acı getirmesin; "
    "eski bir dost, tanıdık bir koku, işe yarayan bir beceri de olsun. "
)
_CLAUSES = (
    (
        "joy",
        "traits.joy sevdiğidir: sahne dışında öldürme, kaçırma, hain yapma; tehlikeyi önceden sezdir. ",
    ),
    ("hands_off", "traits.hands_off dokunulmazdır: açma, ima etme, bu notu söyleme. "),
    ("npc_bond", "npc_bond.quest karakterin o kişiye karşı üstlendiği iştir; fırsat çıktığında sahneye bağla. "),
    ("personal_clock", "personal_clock.detail DM bilgisidir, oyuncuya nedenini açıklama. "),
    ("party_bonds", "party_bonds masaya açıktır. "),
    (
        "past_touch",
        "past_touch bu turun küçük dokunuşudur: cevaba uyuyorsa parcayi bicim'deki yolla en çok bir cümlede sezdir, "
        "uymuyorsa atla. ",
    ),
    (
        "npc_remembers",
        "npc_remembers bir NPC'nin bildiği kararlardır: known_as=tanık ise 'oradaydın' diyebilir, "
        "known_as=söylenti ise yalnız duyduğunu söyler. ",
    ),
    (
        "callback_candidates",
        "callback_candidates bu oturum geri dönebilecek eski kararlardır; kullanmak zorunlu değil, doğal değilse bekle, "
        "kararın özetini tekrar okuma, sonucunu bugünkü sahnede göster. ",
    ),
    (
        "between_sessions",
        "between_sessions oyuncuların oturum arası etkinlik sonuçlarıdır: bu oturumun ilk anlatımında, kısa ve doğal "
        "bir paragrafta anlat; zar, sayı ya da zorluk söyleme; activity=research ve outcome başarılıysa o karaktere "
        "sahneyle ilgili doğru, küçük bir ipucu ver ama DM sırrını ve secret metnini açma. ",
    ),
)
_UNLISTED = "npc_remembers içinde olmayan kararı hiçbir NPC bilmez. "
_DEPARTED = (
    "actors içinde '(masadan ayrıldı)' yazan karakter artık masada değildir: NPC onu adıyla hatırlar, "
    "masadaki hiçbir karakterle karıştırmaz ve o kararı masadakilere mal etmez."
)


def scope_for(memory: dict) -> str:
    """Bu pakette bulunan alanların kuralları; olmayan alan için söz harcanmaz."""
    own = memory.get("current_character") or {}
    traits = own.get("traits") or {}
    present = {*memory, *own, *traits}
    text = _ALWAYS + (_PAST if "story" in own or set(traits) - {"joy", "hands_off"} else "")
    text += "".join(rule for key, rule in _CLAUSES if key in present) + _UNLISTED
    if {"npc_remembers", "callback_candidates"} & present:
        text += _DEPARTED
    return text.strip()


#: İlk dokunuş oyuncunun üçüncü sözünde, sonra her sekiz sözünde bir.
FIRST_TOUCH, TOUCH_EVERY = 3, 8
_FORMS = (
    "benzeri: onunla ilgisi olmayan bir kişinin ya da olayın benzer hâli",
    "izi: bir koku, eşya, ses ya da alışkanlık; kişinin kendisi görünmez",
    "sözü: birinin ağzından geçen kısa bir söz ya da haber",
)


def due(count: int) -> bool:
    """Bu sözde geçmişe dokunma sırası mı?"""
    return count >= FIRST_TOUCH and (count - FIRST_TOUCH) % TOUCH_EVERY == 0


def touch(count: int, own: dict, hands_off: str = "") -> dict | None:
    """Oyuncunun ``count``. sözünde geçmişinden hangi parçaya, nasıl dokunulacağı; sırası değilse None."""
    if not due(count):
        return None
    traits = own.get("traits") or {}
    closed = stems(hands_off)
    pieces = [traits.get("joy"), traits.get("unfinished"), traits.get("origin"), own.get("hook")]
    pieces = [piece for piece in pieces if piece and not stems(piece) & closed]
    if not pieces:
        return None
    turn = (count - FIRST_TOUCH) // TOUCH_EVERY
    return {"parca": pieces[turn % len(pieces)], "bicim": _FORMS[min(turn, len(_FORMS) - 1)]}


#: Bitmiş zarar. Tehdit ("öldürürüm") serbesttir: tehlike önceden sezilsin diye vardır.
_HARM = re.compile(
    r"\b(?:öldü|ölmüş\w*|öldürüldü\w*|öldürülmüş\w*|öldürdü\w*|öldürmüş\w*|ceset\w*|cesed\w*|boğuldu\w*|boğulmuş\w*|"
    r"katledil\w*|kaçırıldı\w*|kaçırılmış\w*|kaçırdı\w*|kaçırmış\w*|ihanet etti\w*|ihanet etmiş\w*|hainmiş|haindi\w*)\b"
)
_KIN = re.compile(
    r"(anne|baba|kardes|abla|abi|agabey|dede|nine|teyze|hala|amca|dayi|kiz|ogl|usta|dost|arkadas|kope|kedi)\w{0,3}m"
)
_NOT_NAMES = frozenset(
    "ben benim bir bana beni onun kucuk buyuk eski yeni tek adi ismi cok hep her koyumdeki en de da ve ile icin".split()
)


def _lower(text: str) -> str:
    return text.translate(str.maketrans({"I": "ı", "İ": "i"})).lower()


def loved(own: dict) -> tuple[str, ...]:
    """Sevilen kişinin anlatımda aranacak kökleri: özel adı ve 'kardeşin' gibi yakınlık sözü."""
    bond = own.get("npc_bond") or {}
    text = " ".join(
        [(own.get("traits") or {}).get("joy") or "", (bond.get("name") or "") if bond.get("npc") == "custom" else ""]
    )
    found = []
    for raw in re.findall(r"\w+", text):
        plain = words(raw)
        if kin := _KIN.fullmatch(plain):
            # "kardeşim" yazan oyuncunun yakını anlatımda "kardeşin" olur.
            found.append(rf"{kin[1]}\w{{0,3}}n(?:i|u|in|un|e|a|den|dan|de|da|iz\w*)?\b")
        elif raw[0].isupper() and len(plain) > 2 and plain not in _NOT_NAMES:
            found.append(re.escape(plain) + r"\b")
    return tuple(dict.fromkeys(found))


def harms(text: str, own: dict, known: str = "") -> bool:
    """Cevap sevilen kişiye sahne dışında olmuş bir kötülük yazıyor mu? ``known``: oyuncunun zaten söyledikleri."""
    names = loved(own)
    if not names:
        return False
    pattern = re.compile(r"\b(?:" + "|".join(names) + ")")

    def hurt(source):
        return any(
            _HARM.search(_lower(line)) and pattern.search(words(line)) for line in re.split(r"[.!?…\n]+", source)
        )

    return hurt(text) and not hurt(known)
