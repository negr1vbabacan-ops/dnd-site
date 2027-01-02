"""DM turuna kısa, koda dayalı oyunculuk notları: mahsur kişi, görünen kişiler, tekrar eden söz, kurtarma adımı.

Canlı oyunda modelin tek başına tutturamadığı şeyler burada karara bağlanır; model yalnız anlatır.
Metinler oyuncuya açıktır, DM sırrı yoktur.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from openings import opening_id
from player_intent import DEFAULT_TARGET, NPC_TARGETS
from reflex import words
from turkish_speech import MINE
from voice_output import QUOTE


@lru_cache(maxsize=1)
def load_stranded() -> dict[str, dict]:
    path = Path(__file__).parent / "WORLDS" / "vaelthar" / "STRANDED.json"
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ mahsur kişi


def stranded_for(scene) -> dict:
    """Bu açılışta mahsur kalan kişi; tanınmayan oturum Karanlık Geçit sayılır."""
    return load_stranded()[opening_id(scene)]


_INSIDE = r"(?:iceri|icerde|ordaki|oradaki|asagidaki|kurtardig|mahsur)\w*"
_CALL = re.compile(
    r"\b(?:bagir|seslen|sor|soyle|konus|haykir|fisilda)\w*(?:yorum|yoruz|yom|dum|dim|tim)\b|"
    r"\b(?:dayan|duyuyor musun|beni duy\w*|iyi misin|yarali misin|adin ne)\b"
)


def calls_stranded(action: str, person: dict, *, addressed: bool, recent=()) -> bool:
    """Oyuncu mahsur kişiyle konuşuyor mu? ``addressed``: söz zaten başka birine yönelik."""
    phrase = words(action)
    if addressed or not _CALL.search(phrase):
        return False
    noun = rf"\b(?:{person['stems']}|{words(person['name'])})\w*|\b{_INSIDE}"
    if re.search(noun, phrase):
        return True
    # "Dayan, geliyorum!" : hemen önceki alışveriş onunlaysa sürer.
    return any(re.search(rf"\b(?:{person['stems']}|{words(person['name'])})", words(line)) for line in recent[-2:])


def stranded_note(person: dict, *, rescued=False) -> str:
    if rescued:
        return (
            f"Oyuncu, az önce kurtardığı kişiyle konuşuyor. Bu cevapta konuşan {person['name']} ({person['look']}); artık "
            f"yanınızda ve güvende. Konuşması: {person['voice']} Derdi: {person['worry']} Çift tırnak içinde, sorulana "
            "doğrudan karşılık versin; kendini kurtaranı tanır. Başka kimse onun yerine konuşmasın. target_id=null, "
            "check_skill=none."
        )
    return (
        f"Oyuncu mahsur kişiye sesleniyor. Bu cevapta konuşan {person['who']}: {person['look']}. Adı {person['name']}; "
        f"sorulursa söyler. Konuşması: {person['voice']} Bildiği: {person['knows']} Derdi: {person['worry']} "
        "Çift tırnak içinde, sorulana doğrudan karşılık versin; bağırarak konuşuyor, sesi duyuluyor. Başka kimse "
        "onun yerine konuşmasın. Hâlâ mahsur, kurtulmuş gibi anlatma. target_id=null, check_skill=none."
    )


# ------------------------------------------------------------------ kurtarma adımı

_RESCUE = re.compile(r"\b(?:kurtar|cikar|cek|yakala|uzan|asil|tut|sirtla|tasi|kaldir|kucakla)\w*")
_FREE = re.compile(r"\b(?:disari|disariya|guvenli|getir|gotur|indir|al|aliyor|kurtul|gecir)\w*")


def frees(action: str) -> bool:
    """Söz mahsur kişiyi yerinden çıkarmaya benziyor mu? Benzemiyorsa kurtarma zarı açılmaz."""
    phrase = words(action)
    return bool(_RESCUE.search(phrase) or _FREE.search(phrase))


#: Model zar istemese de kurtarma sayılan net hamle; "bir daha çekiyorum" önceki hamleyi sürdürür.
_PULL = re.compile(r"\b(?:kurtar|cek|yakala|sirtla)\w*(?:yorum|yoruz|yom)\b")
_AGAIN = re.compile(r"\b(?:bir daha|yeniden|tekrar|yine|bu kez|bu sefer)\b")
_PATH = re.compile(
    r"\b(?:ip|ipi|ipe|iple|halat|cikinti|gecit|gecid|yol|yolu|merdiven|kapag|kapak|kapi|kalas|oyuk|oyug|izgara|suya|iceri)\w*"
)
_STROLL = re.compile(
    r"^(?:in|cik|yuru|git|gid|gel|ilerl|gec|gir|don|yaklas|dolan|dolas|bak|dur|bekl|otur|kalk|sus|"
    r"yak(?!al)|uzaklas|sondur|dinl|dinil|kokl|izl|gor|duy|sor|soyl|konus|dusun)"
)


def strolls(action: str) -> bool:
    """Söz yalnız yürümek, bakmak, fener yakmak gibi zararsız bir iş mi? O zaman macera zarı istemez."""
    phrase = words(action)
    moves = [match.group() for match in MINE.finditer(phrase)]
    # "geçidi açıp içeri giriyorum": asıl iş -ip ekli fiildedir.
    moves += re.findall(r"\b\w{2,}(?:ip|up)\b", phrase) if moves else []
    return bool(moves) and all(_STROLL.match(word) for word in moves) and not _RESCUE.search(phrase)


_WALK = re.compile(
    r"^(?:in(?!ce|le|an|at)|cik(?!ar)|yuru(?!t)|git|gid|gel(?!is)|ilerl|gec(?!ir)|gir(?!is)|don(?!d[uo]r)|yaklas|uzaklas|dolan|dolas|var(?!s)|ayril|kalk(?!is)|otur(?!t)|dur(?!d)|bekl)"
)
#: Yolun kendisi tehlikeliyse ya da gizli gidiliyorsa yürümek de sonucu belirsiz bir iştir.
_RISKY_WAY = re.compile(
    r"\b(?:sessiz|gizli|sez(?:dir|il)|sinsi|golge|kos|firla|dal(?:iy|d)|atla|sicra|tirman|surun|yuz(?:u|er)|zorla|kaciyor|kacarak|"
    r"alev|ates|dumanin ic|ip(?:in|ten|e)? uzerin|halat|kalas|ucurum|akinti|suya|buz(?:un|a) (?:ust|bas)|kimse gormeden|farkettirmeden)\w*"
)


def just_walks(action: str) -> bool:
    """Söz yalnız bir yerden bir yere gitmek mi: iniyorum, yürüyorum, yaklaşıyorum? O zaman hiçbir zar açılmaz."""
    phrase = words(action)
    moves = [match.group() for match in MINE.finditer(phrase)]
    moves += re.findall(r"\b\w{2,}(?:ip|up)\b", phrase) if moves else []
    return bool(moves) and all(_WALK.match(word) for word in moves) and not _RISKY_WAY.search(phrase)


#: Kurtarmayı ilerleten bedensel beceriler; başka zarlar (insight, persuasion...) kendi yolunda kalır.
BODY = {"athletics", "acrobatics", "sleight_of_hand", "str", "dex", "con"}


def rescue_step(action: str, story, person: dict, *, body=True, recent=()) -> str | None:
    """Mahsur kişiye ulaşan bedensel hamlenin maceradaki karşılığı.

    Yol açılmadan yapılan kurtarma hamlesi yolu açmayı dener: oyuncu "önce yol aç" duvarına çarpmaz.
    ``body``: model bu hamle için bedensel zar istedi. ``recent``: oyuncunun son sözleri."""
    if story is None or story.ending:
        return None
    phrase = words(action)
    known = rf"\b(?:mahsur|{person['stems']}|{words(person['name'])})\w*"
    reaching = re.search(rf"{known}|\b(?:adam|kadin|kiz|onu|kisi)\w*", phrase)
    again = _AGAIN.search(phrase) and any(
        re.search(known, line) and _RESCUE.search(line) for line in map(words, recent)
    )
    out = reaching and re.search(r"\bdisari\w*", phrase)  # "onu dışarı çekiyorum"
    if not body and not (_PULL.search(phrase) and (again or out or re.search(known, phrase))):
        return None
    if (reaching or again) and _RESCUE.search(phrase):
        return "extract" if story.open_route else "open_route"
    if _PATH.search(phrase) and not story.open_route:
        return "open_route"
    return None


#: "İçeride kimse yok mu?", "yolcudan başka kimse yok", "yardım edecek kimse yok" kişinin yok olduğunu söylemez.
_GONE = re.compile(
    r"\b(?:iceri\w*|geride|orada)\b(?P<between>(?: \w+){0,4}) kimse\w* (?:(?P<none>yok)(?! (?:m[iu]|san\w*|diye)\b)|"
    r"kalma(?:di|mis|yinca|yan|dig)\w*)|\bgeride kalan kimse\w*(?: \w+){0,2} (?:yok|kalma)"
)
_OTHERS = re.compile(r"\b(?:baska|(?!(?:kal|yasay|dur|bulun)an\b)\w{2,}(?:[ae]n|[ae]c[ae]k))\b")
_SAVED = re.compile(
    r"\b(?:(?P<pulled>(?:disari (?:cekiyor|cikariyor|cekti|cikardi|aliyor|aldi)|kurtar(?:di|iyor|mis))(?:n|niz|k|lar|sun|sunuz|uz)?)|"
    r"disari (?:cikiyor|cikti|cikarildi|cekildi)|kurtul(?:du|uyor|mus)|kurtarildi)\b"
    r"(?! (?:m[iu]|degil|sayilmaz|gibi|san\w*|diye)\b)"
)
_LIMB = r"(?:kol|el|bile[kg]|omu?z|beden|vucu[td]|govde|sirt|yaka|baca[kg]|aya[kg]|sac|parma[kg])"
_LIMB_HELD = re.compile(rf"^{_LIMB}(?:lar|ler)?[iu]n[iu]$")
_BODY = re.compile(r"\b(?:beden|vucud|govde)\w*")
#: "-i" ile biten ama nesne olmayan sözcükler.
_NO_OBJECT = frozenset(
    "disari iceri yukari asagi geri ileri simdi sanki belki gibi iki yedi eski yeni hadi yani hani kendi sonraki "
    "onceki oteki".split()
)
#: Öznesi söylenmemiş "sonunda kurtuldu" cümlesinde fiilin yanında durabilen sözcükler.
_BARE = frozenset(
    "sonunda nihayet artik simdi sonra de da bile ama ve hemen birden guvenle sag salim zar zor zorla iste su evet "
    "neyse ki cok sukur boylece tamamen".split()
)


@lru_cache(maxsize=1)
def _trapped() -> tuple[re.Pattern, re.Pattern, re.Pattern]:
    """Mahsur kişiyi anan sözcükler: yalın ("yolcu"), nesne ("yolcuyu") ve tamlayan ("yolcunun") hâli."""
    people = load_stranded().values()
    stems = "|".join(f"{person['stems']}|{words(person['name'])}" for person in people)
    someone = rf"(?:{stems}|adam|kadin|kiz|cocu[kg]|kisi|yarali|mahsur|(?:iceri|asagi|ora)daki|kimse|herkes|hepsi)"
    return (
        re.compile(rf"^(?:{stems}|mahsur|o|herkes|hepsi)$"),
        re.compile(rf"^(?:onu|{someone} ?(?:[yn]?[iu]))$"),
        re.compile(rf"^(?:onun|{someone} ?n?[iu]n)$"),
    )


def _object(before: list[str]) -> str | None:
    """Fiile en yakın belirtili nesne: "Selma yolcuyu bırakıp kovayı dışarı çekiyor" -> "kovayi"."""
    for at in range(len(before) - 1, -1, -1):
        word = before[at]
        if re.search(r"\w[iu]$", word) and word not in _NO_OBJECT:
            return word
        if word == "bir" and at + 1 < len(before) and not re.search(r"[dt][ae]$|l[ae]$", before[at + 1]):
            return before[at + 1]  # "bir sandık dışarı çekiyor"
    return None


def _frees_trapped(sentence: str) -> bool:
    """Cümle mahsur kişinin kurtulduğunu mu söylüyor, yoksa bir kovanın, kolun ya da düğümün mü?"""
    alone, held, owner = _trapped()
    clauses = [words(part) for part in re.split(r"[,;:“”\"]|\b(?:ve|ama)\b", re.sub(r"['’]", "", sentence))]
    earlier: list[str] = []
    for clause in filter(None, clauses):
        for match in _SAVED.finditer(clause):
            before = clause[: match.start()].split()
            if not before and not match["pulled"]:
                before = [word for word in clause[match.end() :].split() if word not in _BARE]  # "Kurtuldu yolcu."
            if len(earlier) == 1 and alone.match(earlier[0]):  # "Yolcu, Selma'nın eline tutunup çıkıyor."
                before = earlier + before
            whole = earlier + before
            named = any(map(alone.match, whole))
            if match["pulled"]:
                thing = _object(before) or _object(clause[match.end() :].split()) or _object(earlier)
                if (
                    thing is None
                    or held.match(thing)
                    or earlier
                    and held.match(earlier[-1])  # "yolcuyu ve çantasını"
                    or thing == "kendini"
                    and named
                    or _LIMB_HELD.match(thing)
                    and any(map(owner.match, whole))
                ):
                    return True
                continue
            if all(word in _BARE for word in before):  # özne önceki cümlecikte ya da hiç söylenmemiş
                if named or not earlier:
                    return True
                continue
            at = max((i for i, word in enumerate(before) if alone.match(word)), default=None)
            if at is not None and not re.search(r"\b\w+(?:k[ae]n|[iu]nc[ae]|dik[cs]a)\b", " ".join(before[at:])):
                return True
            if _BODY.search(" ".join(before)) and any(map(owner.match, before)):
                return True
            if "kurt" in match.group() and re.search(r"\b(?:adam|kadin|kiz|cocuk|kisi)\b", " ".join(before)):
                return True
        # Cümlecik sonundaki çekimli fiil ("gerildi") nesne değildir.
        tokens = clause.split()
        earlier += tokens[:-1] if re.search(r"[dt][iu]$", clause) else tokens
    return False


def _nobody_left(phrase: str) -> bool:
    return any(
        not (match["none"] and ("orada" in match.group() or _OTHERS.search(match["between"])))
        for match in _GONE.finditer(phrase)
    )


def false_ending(text: str) -> list[str]:
    """Kişi hâlâ mahsurken onu çıkarılmış ya da yok olmuş anlatan cümleler."""
    parts = re.split(r"(?<=[.!?…])\s+", text)
    return [part for part in parts if _nobody_left(words(part)) or _frees_trapped(part)]


_DEAD = re.compile(
    r"\böl(?:dü(?:ler)?\b|düğ|müş|üyor|ü\b|üsü)|\bcansız|\bson nefesini|\bcan ver(?:di|iyor|miş)|\bcese[td]"
)


def false_death(text: str, unconscious: list[str]) -> list[str]:
    """Baygın yatan kişiyi ölmüş anlatan cümleler. Tırnaklı söz (birinin sandığı) sayılmaz."""
    if not unconscious:
        return []
    parts = re.split(r"(?<=[.!?…])\s+(?![^“”]*”)", text)
    return [part for part in parts if _DEAD.search(QUOTE.sub(" ", part).replace("İ", "i").lower())]


def one_breath(text: str) -> str:
    """ "Sandığımı alamazsın, sandığımı alamazsın." : aynı söz tek nefeste iki kez söylenmez."""
    return re.sub(r"([^\"“”.,;:!?…]{12,})[.,;:!?…]+ \1(?=[\"”.,;!?…])", r"\1", text, flags=re.IGNORECASE)


def strike_verdict(told: str) -> str:
    """Motor kaydındaki ilk sonuç oyuncunun vuruşudur; model isabeti ıska gibi anlatıyordu."""
    first = words(told).split(" hamle yapti")[0]
    if "hamle isabet etti" in first or "yere dustu" in first:
        return " Oyuncunun vuruşu HEDEFE DEĞDİ: ilk cümlede darbenin rakipte bıraktığı iz görülsün."
    if "hamle iskaladi" in first:
        return " Oyuncunun vuruşu BOŞA GİTTİ: ilk cümlede rakibin nasıl kurtulduğu görülsün."
    return ""


_STRIKE = re.compile(r"\b(?:vur|saldir|tekmele|yumrukla|bicakla|sapla)\w*(?:yorum|yoruz|yom)\b")


def strikes_the_fallen(action: str, text: str, down: list[str]) -> bool:
    """Yerdekine yeniden vuran oyuncuya gelen cevap ondan hiç söz etmiyor mu?"""
    plain = words(text)
    return bool(down and _STRIKE.search(words(action))) and not any(words(name)[:5] in plain for name in down)


# ------------------------------------------------------------------ görünen kişiler

LOOKS_AROUND = re.compile(
    r"\b(?:etraf|cevre|ortalig|sagima soluma)\w*(?: \w+){0,3} (?:bak|goz|incele|suz|kolacan)\w*|"
    r"\bne(?:ler)? var (?:bur(?:a|)da|etraf|cevre)\w*|\b(?:bur(?:a|)da|etrafta|cevrede) ne(?:ler)? var\b|"
    r"\b(?:ne(?:ler)?|kim(?:ler|leri)?) (?:\w+ ){0,2}(?:goruyor|gorunuyor)\w*|"
    r"\bkim(?:ler)? (?:\w+ ){0,2}var\b|\b(?:burada|burda|yanimda|cevrede|etrafta) (?:\w+ ){0,2}kim\w*|"
    r"\bbaska (?:kimse|biri) (?:\w+ )?(?:var|yok)\b"
)


def visible_people(turn, entities, closed=()) -> list[dict]:
    """Ayakta, sahnede ve görülebilen kişiler. Tanışılmamış yolcu adıyla değil görünüşüyle geçer."""
    away = set(turn.fallen_npcs) | set(closed)
    visitor = (getattr(turn, "npc_context", None) or {}).get("visitor")
    people = []
    for entity in entities:
        if entity.id not in (*NPC_TARGETS, DEFAULT_TARGET) or entity.id in away:
            continue
        hidden = visitor and not visitor["tanisildi"] and getattr(turn, "visitor", None) == entity
        people.append(
            {"kim": visitor["gorunus"] if hidden else entity.name, "yer": entity.location, "hal": entity.state}
        )
    return people


def names_said(text: str, people: list[dict]) -> int:
    plain = words(text)
    return sum(1 for person in people if re.search(rf"\b{re.escape(words(person['kim']).split()[-1][:5])}", plain))


def crowd(people: list[dict]) -> str:
    """Kayıttan düz cümle: model kişileri iki kez atlarsa sahne yine kalabalık görünür."""
    names = [person["kim"] for person in people]
    listed = f"{', '.join(names[:-1])} ve {names[-1]}" if len(names) > 1 else names[0]
    return f"Çevrende {listed} var."


# ------------------------------------------------------------------ tekrar eden söz

_RUN = 4


def spoken_lines(text: str) -> list[str]:
    return [next(group for group in match.groups() if group is not None) for match in QUOTE.finditer(text)]


def worn_quote(text: str, history) -> str | None:
    """Yeni cevaptaki söz daha önce duyulduysa o eski söz: dört sözcük aynen ya da kısa sözün tamamı."""
    old = [line for author, said in history if author == "dm" for line in spoken_lines(said)]
    for quote in spoken_lines(text):
        for sentence in re.split(r"(?<=[.!?…;])\s+", quote):
            tokens = words(sentence).split()
            size = min(_RUN, len(tokens))
            if size < 3:
                continue
            for line in old:
                past = f" {words(line)} "
                if any(f" {' '.join(tokens[i : i + size])} " in past for i in range(len(tokens) - size + 1)):
                    return line
    return None


def drop_worn(text: str, history) -> str:
    """Yinelenen cümleyi tırnağın içinden atar; geriye söz kalmıyorsa metne dokunmaz."""
    old = [f" {words(line)} " for author, said in history if author == "dm" for line in spoken_lines(said)]

    def fresh(sentence):
        short = words(sentence)  # "Halka sağlam." yeniden sordurmaya değmez ama ikinci kez de duyulmaz
        if len(short.split()) == 2 and any(f" {short} " in line for line in old):
            return False
        return worn_quote(f'"{sentence}"', history) is None

    def clean(match):
        body = next(group for group in match.groups() if group is not None)
        kept = [sentence for sentence in re.split(r"(?<=[.!?…;])\s+", body) if fresh(sentence)]
        return match.group().replace(body, " ".join(kept)) if kept else match.group()

    return QUOTE.sub(clean, text)


def asks_who(action: str) -> bool:
    return bool(re.search(r"\b(?:kim(?:ler|leri)?|kimse|biri)\b", words(action)))


def is_look_around(action: str) -> bool:
    phrase = words(action)
    return bool(LOOKS_AROUND.search(phrase)) and not re.search(r"\bkim(?:dir|sin)\b", phrase)
