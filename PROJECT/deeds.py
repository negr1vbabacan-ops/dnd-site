"""Sözler, borçlar, iyilikler ve verilen zararlar: kişiler kime ne yaşattığınızı unutmaz.

Kayıt yeni tablo açmaz; ``chapter_runs`` kaydında ``deeds`` listesinde durur, bu yüzden bölümden bölüme taşınır,
silme ve yedek onu zaten kapsar. Bir kaydı yalnız muhatabı, onu yapan ve o sırada yanında duranlar bilir. Kişilerin
yazılı karşılıkları ``VISIONS.json`` içindeki ``deeds`` bölümündedir; gerçek DM aynı kaydı ``context`` ile okur.
"""

from __future__ import annotations

import json
import re

from chapters import ABSENT
from npc_profiles import detect_shift
from openings import opening_for
from player_intent import DEFAULT_TARGET, NPC_TARGETS, recent_target, resolve
from reflex import words
from secrecy import is_hushed
from turn_notes import stranded_for
from vision import NOT_ACTING, vision_of

PROMISE, DEBT, KINDNESS, HARM, AMENDS = "soz", "borc", "iyilik", "zarar", "ozur"
OPEN, KEPT, BROKEN = "acik", "tutuldu", "tutulmadi"
QUOTE_CHARS = 140
#: En çok bu kadar kayıt taşınır; açık söz ve zarar hiç düşmez.
LIMIT = 60
#: DM'in önüne aynı anda gelen kayıt sayısı.
NOTED = 6
#: Sözün ayağına gelen yankısı, oyuncunun kendisi bu kadar söz daha söyledikten sonra gelir: hemen ertesi odada değil.
RIPE = 5
#: Aynı kişiye bu kadar satır içinde inen darbeler tek kayıttır.
SAME_FIGHT = 12

VOW = re.compile(
    r"\b(?:soz veri(?:yor|r)\w*|sana soz|soz sana|yemin ed(?:er|iyor)\w*|namus sozu|"
    r"(?:seni|sizi|kardesini|ailene|ona)(?: \w+){0,4} (?:cikar\w*|kurtar\w*|goturec\w*|ulastir\w*|soyley\w*|birakma(?:m|yac)\w*)|"
    r"(?:cikaraca[gk]|kurtaraca[gk])\w* seni|(?:geri|yine|tekrar) (?:gelece[gk]\w*|gelirim|geliriz|donece[gk]\w*|donerim|doneriz))\b"
)
#: Söz gelecekle ilgilidir: "seni çıkardım" ya da "kardeşini çıkar" bir söz değildir.
WILL = re.compile(r"\b(?:soz|yemin|namus|\w+(?:acag|eceg)(?:im|iz)|\w+[iu]r[iu][mz]|\w+[ae]r[iu][mz]|birakmam)\b")
#: Mahsur kişiye verilen söz; o kişi sahnede duran biri değildir, kaydı bu adla tutulur.
TRAPPED = "mahsur"
RESCUE_VOW = re.compile(
    r"\b(?:(?:seni|sizi|onu)(?: \w+){0,4} (?:cikar|kurtar|birakma)\w*|(?:cikara|kurtara)ca[gk]\w* (?:seni|sizi|onu))\b"
)
#: Haber yaya gelir. Karardan sonra masada bu kadar söz geçmeden sonraki yere varmaz: hemen yürüyen onu geçer.
NEWS_AFTER = 8
NOT_A_VOW = re.compile(
    r"\b(?:veremem|vermem|veremeyiz|vermiyor\w*|etmiyor\w*|edemem|belki|keske|eger|(?!aksam\b)\w+s[ae]m|(?!yuksek\b)\w+s[ae]k|sanma\w*|"
    r"gelmeyece\w*|donmeyece\w*|cikarmayaca\w*|kurtarmayaca\w*|\w*saydi\w*|vazgec\w*)\b"
)
#: Aktarılan sözde birinci tekil kişi oyuncu olmayabilir. Koşul da henüz gerçekleşmemiştir.
NOT_COMMITTED = re.compile(
    r"\b(?:dedi(?!kodu|m\b|gi[mn])\w*|demis\w*|diyor(?:du\w*|lar)?|diyen\w*|soyledi(?!m\b|gi[mn])\w*|demiyorum|demiyoruz|"
    r"soz veri(?:yor|r)(?:lar|sin|sun)?|yemin ed(?:iyor|er)(?:lar|sin|sun)?|"
    r"eger|\w+(?:rse|rsa|acaksa|ecekse|saydi|seydi)(?:n|niz|nuz|m|k|ler|lar)?)\b"
)
_ASKS = re.compile(r"\bm[iu]\b")
#: Şart ya da soru gibi durur ama sözü pekiştirir: "kim gelirse gelsin", "ne istersen", "ölsem bile", "duydun mu".
FIRM = re.compile(
    r"\b(?:ne|kim(?:i|e|in|le|den)?|nere\w*|nasil|kac|hangi\w*)(?: (?!zaman\b|olur\b)\w+){0,4}? \w+s[ae](?:l[ae]r)? \w+s[iu]n(?:l[ae]r)?\b|"
    r"\b(?:ne|kim(?:i|e|in|le|den)?|nere\w*|nasil|kac|hangi\w*)(?: (?!zaman\b|olur\b)\w+){0,2}? \w+s[ae](?:n|niz|m|k|l[ae]r)?\b|"
    r"\b(?:\w+s[ae](?:n|niz|m|k|l[ae]r)? (?:bile|de|da)|gerekirse|istersen(?:iz)?|\w+[dt][iu]n(?:iz)? m[iu]|tamam mi)\b"
)
THEFT = re.compile(
    r"\b(?:cal(?:iyorum|dim|iyoruz|dik)|calip (?:\w+ ){0,2}(?!\w+m[iu]yor)\w+(?:[iu]yor[uo][mz]|[dt][iu][mk])|asir(?:iyorum|dim)|"
    r"cebin\w* (?:\w+ ){0,2}al(?:iyorum|dim))\b"
)
#: Günlük söyleyişte "çalmak" yerine geçen işler; ne alındığına ve kimden alındığına bakılır (``_slips``).
POCKETS = re.compile(r"\bceb(?:e|ime|imize) (?:\w+ )?(?:at(?:iyoru[mz]|ti[mk])|indir(?:iyoru[mz]|di[mk]))\b")
LIFTS = re.compile(r"\byurut(?:uyoru[mz]|tu[mk])\b")
_SLY = r"(?:gizlice|sessizce|usulca|ustaca|caktirmadan|sezdirmeden|hissettirmeden|(?:fark|belli) et(?:tir)?meden)"
#: Kendisinin, verilen ya da bulunan şey çalınmış sayılmaz.
_MINE = re.compile(
    r"\b(?:benim|bizim|kendi\w*|hediye\w*|odul\w*|satin|(?:ver|uzat|bul|birak|iste|kazan|al)[dt][iu][gk]\w*|\w+[aeiu]m[iu])\b"
)
_FROM_SOMEONE = re.compile(rf"\b(?:{_SLY}|senden|sizden|ondan|onlardan|(?:tezgah|kasa|kese|ceb|canta)\w*[dt][ae]n)\b")
#: "Tilda'nın kesesini", "senin yüzüğünü", "satıcının elmasını"; "ağacın altındaki elmayı" ve "kapının anahtarını" değil.
_SOMEONES = re.compile(
    r"\b(?:senin|sizin|onun|\w+ n?[iu]n|(?:adam|kadin|cocuk|muhafiz|nobetci|asker|tuccar|haydut|\w+c[iu])(?:n?[iu]n|lar[iu]n)) "
    r"(?:(?!\w+d[ae]ki\b)\w+ ){0,2}?\w+[aeiu]n[iu]\b"
)
#: Elde taşınan şey "yürütülüyorsa" çalınıyordur; proje, iş ve at yürütülür.
_PORTABLE = re.compile(
    r"\b(?:kese|para|altin|gumus|sikke|lira|mucevher|yuzu[kg]|kolye|kupe|bilezi[kg]|madalyon|tilsim|muska|cuzdan|anahtar|"
    r"hancer|bica[kg]|kili[cg]|iksir|sise|kitap|kitab|mektup|mektub|harita|canta|ekme[kg]|elma|peynir|sarap|kupa|pelerin|eldiven)"
    rf"(?!\w*d[ae]ki\b)\w*(?: (?:{_SLY}|ben|hemen|hizla|cabucak|simdi|de|da))* $"
)
#: Günlük gelecek zaman: "kurtarıcam", "dönücez", "gelcem", "dönecem", "kurtarıcağım". "Hocam" ve "parçam" böyle değildir.
_LOOSE_FUTURE = re.compile(
    r"\b(?!(?:parcam|harcam|kalcam)\b)(\w{2,}?)(?:(m)[aeiu]y?|[aeiu]?y|[aeiu]|(?<=[rltpkszv]))c([ae])(?:g[iu])?([mz])\b"
)
#: Açıkça bozulan söz. "Sözümden dönmem" ve "sözünden döndü" böyle değildir.
RENEGE = re.compile(
    r"\b(?:(?:sozum|sozumuz|sozlerim|sozlerimiz|yeminim|yeminimiz|verdig(?:im|imiz) (?:soz|yemin))(?:[iu]|d[ae]n)) (?:\w+ ){0,2}?"
    r"(?:don(?:uyoru[mz]|du[mk])|cay(?:iyoru[mz]|di[mk])|vazgec(?:iyoru[mz]|ti[mk])|boz(?:uyoru[mz]|du[mk])|"
    r"cign(?:iyoru[mz]|edi[mk])|tutm(?:uyoru[mz]|adi[mk]|ayaca(?:gi[mz]))|tutam(?:iyoru[mz]|adi[mk]|ayaca(?:gi[mz])))\b|"
    r"\bverdig(?:im|imiz) sozu geri al(?:iyoru[mz]|di[mk])\b"
)
#: Açıkça yapılan ihanet ve ihbar; kime yapıldığı ``Deeds._wronged`` ile bulunur.
BETRAY = re.compile(
    r"\b(?:(?P<dative>ihanet ed(?:iyoru[mz])|ihanet etti[mk])|ihbar (?:ediyoru[mz]|etti[mk])|ele (?:veriyoru[mz]|verdi[mk])|"
    r"(?:gammazl|ispiyonl)(?:[iu]yoru[mz]|adi[mk])|(?<=seni )(?:\w+ ){0,2}?sat(?:iyoru[mz]|ti[mk]))\b"
)
#: İhanette ve bozulan sözde kuşku: plan, şart, oyun, rüya. Böyle söz iz bırakmaz.
_DOUBTFUL = re.compile(
    r"\b(?:yarin|ileride|birazdan|sonra|sanma\w*|sanki|gibi|guya|yalandan|numara\w*|ruya\w*|diye|yoksa|sart\w*|yeter ki|"
    r"\w+s[ae](?:m|n|niz|k|l[ae]r)|\w+(?:rs|zs|diys|misys|yors)[ae]|istiyor\w*|dusunuyor\w*|niyet\w*|plan\w*|belki|galiba)\b"
)
#: "Şaka yapıyorum" sözü geri alır; "şaka yapmıyorum" pekiştirir.
_JOKE = re.compile(r"\bsaka(?:ydi|si|m|cikta\w*|yla|lasiyor\w*)?\b(?! (?:yapmi\w*|degil\w*|etmi\w*|yok)\b)")
#: Çan, boru, kapı çalmak hırsızlık değildir.
RINGING = re.compile(
    r"\b(?:(?:can|gong|zil|kapi|ip|muzik)(?:i|yi|u|ini|sini|larini)?|"
    r"(?:boru|lavta|levha|cingira[kg]|tokma[kg]|sarki|flut|isli[kg]|keman|ezgi|melodi|turku|saz(?!li)|lir(?!a)|arp(?!a))\w*)\b"
)
SHIFT_KINDS = {"borc": DEBT, "iyilik": KINDNESS, "tehdit": HARM, "hakaret": HARM, "ozur": AMENDS}


def listeners(deed) -> set[str]:
    # Eski kayıtta işaret yoksa açıkça fısıldanmış alıntı yine sahibinindir.
    if deed.get("hushed") or is_hushed(deed.get("said") or ""):
        return {deed["seat"]}
    return {deed["seat"], *deed["near"]}


#: Belirtili nesne: "parayı", "kesesini". "Hızlı" ve "iki" nesne değildir.
_TAKEN = re.compile(r"^(?!(?:iki|yedi|yeni|eski|simdi|hadi)$)\w*(?<!l)[iu]$")
#: Nesnesiz "gizlice çaldım", "ondan çaldım" ve değerli mal hırsızlıktır; yalın başka ad çalgıdır: "ut çalıyorum".
_LOOT = re.compile(r"^(?:\w*(?:c[ae]|d[ae]n|[iu]p|[ae]r[ae]k)|ben|biz|para|altin|gumus|mucevher|yiyecek|ekmek|at)$")


def plain_words(text) -> str:
    """``words`` gibi; günlük ekler yazı diline çevrilir: "kurtarıcam" -> "kurtaracagim", "atıyom" -> "atiyorum"."""

    def future(found):
        stem, no, vowel, person = found.groups()
        link = "may" if no and vowel == "a" else "mey" if no else "y" if stem[-1] in "aeiu" else ""
        return f"{stem}{link}{vowel}c{vowel}gi{person}"

    return _LOOSE_FUTURE.sub(future, re.sub(r"([iu]yo)([mz])\b", r"\1ru\2", words(text)))


def _slips(phrase) -> bool:
    """ "Cebime atıyorum" ve "yürütüyorum" çalmak mı? Kuşkuda değil."""
    if found := LIFTS.search(phrase):
        before = phrase[: found.start()]
        return bool(_PORTABLE.search(before)) and not _MINE.search(before)
    if found := POCKETS.search(phrase):
        before = phrase[: found.start()]
        return bool(_FROM_SOMEONE.search(before) or _SOMEONES.search(before)) and not _MINE.search(before)
    return False


def steals(phrase) -> bool:
    """Söz hırsızlık mı, yoksa çan, kapı ya da çalgı çalmak mı? Çalınan şey fiilden önceki nesnedir."""
    if _slips(phrase):
        return True
    found = THEFT.search(phrase)
    if not found or not found.group().startswith("cal"):
        return bool(found)
    before = phrase[: found.start()]
    rings = list(RINGING.finditer(before))
    if rings:
        return any(_TAKEN.match(word) for word in before[rings[-1].end() :].split())
    named = before.split()
    return not named or named[-1][-1] in "iu" or any(map(_TAKEN.match, named)) or bool(_LOOT.match(named[-1]))


def read(text, intent) -> str | None:
    """Oyuncunun kesin sözü ne bırakıyor? Soru, plan, şaka ve olasılık iz bırakmaz. ``BROKEN``: verdiği sözden dönüyor."""
    # "Kim gelirse gelsin" içindeki soru sözcüğü cümleyi soru yapmaz.
    unsure = intent.kind in NOT_ACTING or intent.kind == "question"
    # "Sözümden vazgeçtim" bir düzeltme gibi görünür ama sözün kendisini bozar.
    breaks = intent.kind == "correction" and RENEGE.search(plain_words(text))
    if "?" in text or _JOKE.search(words(text)) or unsure and not breaks and not FIRM.search(words(text)):
        return None
    for sentence in re.split(r"(?<![.!])(?:[.!;]\s+|\n+)", text):
        # Soru yalnız kendi virgül arasını bağlar: "seni kurtaracağım, duydun mu" yine sözdür.
        clauses = [FIRM.sub(" ", plain_words(clause)) for clause in sentence.split(",")]
        phrase = " ".join(" ".join(clause for clause in clauses if not _ASKS.search(clause)).split())
        if NOT_COMMITTED.search(phrase):
            continue
        if (broken := RENEGE.search(phrase)) or BETRAY.search(phrase):
            if _DOUBTFUL.search(phrase):
                continue
            return BROKEN if broken else HARM
        if VOW.search(phrase) and WILL.search(phrase) and not NOT_A_VOW.search(phrase):
            return PROMISE
        if steals(phrase):
            return HARM
    return SHIFT_KINDS.get(detect_shift(text, intent))


def act_of(deed) -> str | None:
    """Kaydın türünden daha belirli olan iş: çalma, vurma ya da can bağışlama."""
    if deed["key"].startswith(("hit:", "mercy:")):
        return deed["key"].partition(":")[0]
    if "act" in deed:
        return deed["act"]
    return "theft" if deed["kind"] == HARM and steals(words(deed["said"] or "")) else None


def unaware(deed) -> bool:
    """Kişi kendisine yapılanı bilmiyor mu? Zarı atılmamış çalmada da bilmez; sonuç alanı olmayan eski kayıtta belirsizdir."""
    return deed["kind"] == HARM and "noticed" in deed and not deed["noticed"]


def seen_state(deed, beside) -> str:
    """Kaydın bu kişilere görünen durumu: sözün bozulduğunu yalnız duyanlar bilir. Sonunu yine macera belirler."""
    broke = deed.get("broke")
    return BROKEN if broke and deed["state"] == OPEN and set(beside) <= set(broke["near"]) else deed["state"]


def _said(deed, state) -> str | None:
    """Oyuncunun sözü ve yanında, varsa, kişinin bundan haberi olup olmadığı."""
    said = deed["said"] and deed["said"].translate(str.maketrans("[]", "()"))
    if state == BROKEN and not deed.get("broke", {"aware": True})["aware"]:
        known = "sözünden döndü, kişi bunu bilmiyor"
    elif deed.get("noticed") is None:
        return said
    elif act_of(deed) == "theft":
        known = "kişi fark etti" if deed["noticed"] else "kişi fark etmedi"
    else:
        known = None if deed["noticed"] else "kişi bunu bilmiyor"
    return f"{said or ''} [{known}]".strip() if known else said


def _weighs(deed) -> int:
    """DM'e giden yer sınırlıdır: tutulmamış söz ve borç, sonra kapanmamış zarar ve bağışlanan can önce gelir."""
    if deed["state"] != KEPT and deed["kind"] in {PROMISE, DEBT}:
        return 2
    return int(deed["state"] == OPEN or deed["key"].startswith("mercy:"))


def quote(text) -> str | None:
    """Oyuncunun kendi sözü; DM'e yönerge taşıyan söz saklanmaz."""
    from eval_adapter import check_player_text
    from ollama_dm import INJECTION_HINT

    said = " ".join(re.sub(r'["“”«»]', "", text).split())
    if INJECTION_HINT.search(text) or check_player_text(text):
        return None
    return said if len(said) <= QUOTE_CHARS else said[:QUOTE_CHARS].rsplit(" ", 1)[0] + "…"


class Deeds:
    def __init__(self, store):
        self.store = store

    # --- kayıt ------------------------------------------------------------------------------
    def _load(self, db, scene) -> list[dict]:
        deeds = self.store.chapters._load(db, scene).get("deeds", [])
        # Eski alıntının sonunda kesilen gizlilik ifadesini tam sözden al.
        old = {
            d["key"].rpartition(":")[2]: d
            for d in deeds
            if d["key"].startswith(("say:", "mercy:"))
            and ("hushed" not in d or not d["hushed"] and (d.get("said") or "").endswith("…"))
        }
        if old:
            rows = db.execute(
                "SELECT id, text FROM table_messages WHERE scope=? AND id IN (SELECT value FROM json_each(?))",
                (json.dumps(scene), json.dumps(list(old))),
            )
            for row in rows:
                if is_hushed(row["text"]):
                    old[str(row["id"])]["hushed"] = True
        return deeds

    def _save(self, db, scene, deeds):
        while len(deeds) > LIMIT:
            spent = next((d for d in deeds if d["state"] != OPEN and d["kind"] != HARM), deeds[0])
            deeds.remove(spent)
        whole = self.store.chapters._load(db, scene)
        self.store.chapters._save(db, scene, {**whole, "deeds": deeds})

    def _add(self, db, scene, player, npc, kind, key, said=None, *, hushed=False, **outcome):
        """``outcome``: işin adı (``act``) ve kişinin fark edip etmediği (``noticed``; None: zar atılmadı)."""
        deeds = self._load(db, scene)
        if any(deed["key"] == key for deed in deeds):
            return
        if kind == AMENDS:
            for deed in deeds:
                if deed["seat"] == player and deed["npc"] == npc and deed["kind"] == HARM:
                    deed["state"] = KEPT
        latest = db.execute("SELECT COALESCE(MAX(id), 0) FROM table_messages").fetchone()[0]
        deeds.append(
            {
                "key": key,
                "at": latest,
                "seat": player,
                "npc": npc,
                "kind": kind,
                "said": said,
                "near": list(self.store.vision.near(db, scene, player)),
                "state": KEPT if kind in {AMENDS, KINDNESS} or outcome.get("noticed") is False else OPEN,
                "echoes": [],
                "hushed": hushed,
                **outcome,
            }
        )
        self._save(db, scene, deeds)

    def turn(self, scene, player, message_id, text) -> str | None:
        """Oyuncunun sözünü tartar; iz bırakıyorsa kaydeder ve türünü döner."""
        entities = self.store.chapters.entities(scene, player=player)
        if not entities:
            return None
        intent = resolve(text, entities)
        if intent.kind == "out_of_character":
            return None
        present = self.store.vision.present(scene, player)
        kind = read(text, intent)
        if kind is None:
            return None
        here = {item.id for item in entities if item.state != ABSENT} if present is None else set(present)
        phrase = plain_words(text)
        betrayal = kind == HARM and BETRAY.search(phrase)
        named = (
            self._wronged(phrase, entities, dative=kind == BROKEN or bool(betrayal["dative"]))
            if (betrayal or kind == BROKEN)
            else None
        )
        facing = bool(re.search(r"\b(?:sana|seni|size|sizi)\b", phrase))
        if betrayal and not facing and named is None:
            return None  # kime yapıldığı belli değil
        npc = intent.target_id if intent.target_id in here or present is None else None
        if npc is None:
            own = [
                line["text"]
                for line in self.store.table_messages(scene, player)
                if line["author"] == player and line["id"] < message_id and line["channel"] != "table"
            ]
            npc = recent_target(own[-2:], entities)
            if present is not None and npc not in present:
                npc = present[0] if len(present) == 1 else None
        if kind == BROKEN:
            told = named or intent.target_id
            if self._to_trapped(scene, text, None) and re.search(r"\bkurtar\w*", phrase):
                told = told or TRAPPED
            return self._renounce(scene, player, message_id, text, told, npc, here, facing)
        if betrayal and not facing:
            npc = named
        if kind == PROMISE and present is None and self._to_trapped(scene, text, npc):
            npc = TRAPPED
        if npc is None or npc in {item["id"] for item in opening_for(scene)["entities"]} - {
            *NPC_TARGETS,
            DEFAULT_TARGET,
        }:
            return None
        with self.store._transaction(write=True) as db:
            hushed = is_hushed(text) or self.store.whispered(db, scene, message_id)
            outcome = {}
            if betrayal:
                aware = npc in here and self._reaches(db, scene, message_id, hushed, facing)
                outcome = {"act": None, "noticed": aware}
            elif kind == HARM and steals(phrase):
                outcome = {"act": "theft", "noticed": None}
            self._add(db, scene, player, npc, kind, f"say:{message_id}", quote(text), hushed=hushed, **outcome)
        return kind

    @staticmethod
    def _wronged(phrase, entities, *, dative) -> str | None:
        """İhanet edilen ("Tilda'ya") ya da ihbar edilen ("Tilda'yı") kişi; "muhafızlara ihbar" diyenin muhafızı değil."""
        case = "(?:y|n|sin)?[ae]" if dative else "(?:y|n|sin)?[iu]"
        hits = [
            (found.start(), item.id)
            for item in entities
            if item.id in NPC_TARGETS or item.id == DEFAULT_TARGET
            for name in (item.name, *item.aliases)
            for found in re.finditer(rf"\b{re.escape(words(name))} ?{case}\b", phrase)
        ]
        people = {npc for _, npc in hits}
        return max(hits)[1] if len(people) == 1 else None

    def _reaches(self, db, scene, message_id, hushed, facing) -> bool:
        """Oradaki kişi bu sözü duydu mu? Yalnız DM'e söyleneni duymaz; fısıldananı ancak ona söylendiyse duyar."""
        alone = message_id in self.store.chapters._load(db, scene).get("dm_only", ())
        return not alone and (not hushed or facing)

    def _renounce(self, scene, player, message_id, text, told, npc, here, facing) -> str | None:
        """Oyuncu verdiği sözden döndü. ``told``: adı geçen kişi; anılmadıysa yanındaki, o da yoksa tek açık sözün sahibi.

        Kayıt açık kalır, sonunu macera belirler (``reckon``); o zamana kadar duyanlara bozulmuş görünür."""
        with self.store._transaction(write=True) as db:
            deeds = self._load(db, scene)
            if any(deed.get("broke", {}).get("at") == message_id for deed in deeds):
                return BROKEN  # aynı söz yeniden gönderildi
            given = [
                deed
                for deed in deeds
                if (deed["seat"], deed["kind"], deed["state"]) == (player, PROMISE, OPEN)
                and "broke" not in deed
                and deed["at"] < message_id
            ]
            people = {deed["npc"] for deed in given}
            whom = told or (npc if npc in people else next(iter(people)) if len(people) == 1 else None)
            given = [deed for deed in given if deed["npc"] == whom]
            if not given:
                return None
            roots = {word[:5] for word in plain_words(text).split() if len(word) > 4}
            roots -= {"sozum", "sozle", "yemin", "verdi", "donuy", "bozuy", "tutma", "tutmu", "vazge"}
            # Sözün ne olduğu anıldıysa yalnız o söz bozulur: "kapını onarma sözümden dönüyorum".
            meant = [deed for deed in given if roots & {word[:5] for word in words(deed["said"] or "").split()}]
            hushed = is_hushed(text) or self.store.whispered(db, scene, message_id)
            reached = whom in here or whom == TRAPPED and facing
            broke = {
                "at": message_id,
                "near": [player] if hushed else list(self.store.vision.near(db, scene, player)),
                "aware": reached and self._reaches(db, scene, message_id, hushed, facing or told == whom),
            }
            for deed in meant if meant and not {words(whom)} & roots else given:
                deed["broke"] = broke
            self._save(db, scene, deeds)
        return BROKEN

    def rolled(self, scene, player, source, check, success) -> dict:
        """Çalma zarı atıldı: tuttuysa kişi bilmez, tutmadıysa bilir. Dönen: DM'in anlatacağı sonuç; zar başka işinse boş.

        ``source``: zarı açan söz. Zar ayrı bir sözle istendiyse hemen önceki çalmaya sayılır."""
        skill = check.get("skill") or check.get("ability")
        if source is None or skill not in {"sleight_of_hand", "stealth", "dex"}:
            return {}
        with self.store._transaction(write=True) as db:
            deeds = self._load(db, scene)
            waiting = [
                deed
                for deed in deeds
                if deed["seat"] == player and deed.get("noticed") is None and act_of(deed) == "theft"
            ]
            deed = next((deed for deed in waiting if deed["key"] == f"say:{source}"), None)
            if deed is None and skill == "sleight_of_hand" and waiting:
                late = self._since(db, scene, player, waiting[-1]["at"])
                deed = waiting[-1] if waiting[-1]["at"] < source and late <= 2 else None
            if deed is None:
                return {}
            deed["noticed"] = not success
            if success:
                deed["state"] = KEPT
            self._save(db, scene, deeds)
        entities = self.store.chapters.entities(scene, player=player)
        name = next((item.name for item in entities if item.id == deed["npc"]), "Karşındaki")
        if success:
            return {"sonuc": f"İstediğini alıyorsun; {name} bunu fark etmiyor."}
        return {"sonuc": f"Alamıyorsun; {name} ne yapmaya çalıştığını fark ediyor."}

    def _to_trapped(self, scene, text, npc) -> bool:
        """Söz, içeride mahsur kalan kişiye mi verildi? (Macera sürerken; adıyla ya da başka muhatap yokken.)"""
        phrase = words(text)
        story, _ = self.store.adventure.snapshot(scene)
        if story is None or story.ending or not RESCUE_VOW.search(phrase):
            return False
        person = stranded_for(scene)
        inside = re.search(r"\b(?:icerideki|icerdeki|iceride|mahsur|asagidaki|orda|orada)\w*", phrase)
        return (
            npc is None or bool(inside) or bool(re.search(rf"\b(?:{person['stems']}|{words(person['name'])})", phrase))
        )

    def harmed(self, db, scene, player, npc, event_id):
        """Vurulan kişi vuranı hatırlar; aynı dövüşün her darbesi ayrı kayıt değildir."""
        latest = db.execute("SELECT COALESCE(MAX(id), 0) FROM table_messages").fetchone()[0]
        for deed in self._load(db, scene):
            if (deed["seat"], deed["npc"], deed["kind"], deed["state"]) == (player, npc, HARM, OPEN):
                if latest - deed["at"] < SAME_FIGHT:
                    return
        self._add(db, scene, player, npc, HARM, f"hit:{event_id}")

    def mercy(self, scene, player, npc, message_id, *, text=None):
        """Yenilen kişinin canı bağışlandı: hem o hem görenler unutmaz."""
        with self.store._transaction(write=True) as db:
            for deed in (deeds := self._load(db, scene)):
                if (deed["seat"], deed["npc"], deed["kind"]) == (player, npc, HARM):
                    deed["state"] = KEPT
            self._save(db, scene, deeds)
            # Alıntı kısalır; gizlilik sözün tamamından okunur.
            hushed = bool(text) and (is_hushed(text) or self.store.whispered(db, scene, message_id))
            key, said = f"mercy:{npc}:{message_id}", quote(text) if text else None
            self._add(db, scene, player, npc, KINDNESS, key, said, hushed=hushed)

    def spared(self, db, scene) -> set[str]:
        """Canı sözle bağışlanan kişiler."""
        return {deed["npc"] for deed in self._load(db, scene) if deed["key"].startswith("mercy:")}

    @staticmethod
    def retire(whole, seat, alias, *, erase):
        """Koltuk boşaldı: söz, veren karakterin adıyla kalır; yeni oturan onun borcunu devralmaz."""
        for deed in whole.get("deeds", ()):
            for heard in (deed, deed.get("broke")):
                if heard:
                    heard["near"] = [alias if name == seat else name for name in heard["near"]]
            if deed["seat"] == seat:
                deed["seat"] = alias
                if erase:
                    deed["said"] = None

    def own(self, scene, player) -> list[dict]:
        """Oyuncunun kendi izleri (veri dökümü için)."""
        with self.store._transaction() as db:
            deeds = [deed for deed in self._load(db, scene) if deed["seat"] == player]
        return [
            {**{key: deed[key] for key in ("npc", "kind", "said")}, "state": seen_state(deed, {player})}
            for deed in deeds
        ]

    # --- karşılıklar --------------------------------------------------------------------------
    @staticmethod
    def _since(db, scene, player, message_id) -> int:
        """Oyuncunun o satırdan sonra söylediği sözler."""
        return db.execute(
            "SELECT COUNT(*) FROM table_messages WHERE scope=? AND author=? AND id>? AND channel='character'",
            (json.dumps(scene), player, message_id),
        ).fetchone()[0]

    def _echo(self, db, scene, deeds, deed, name):
        deed["echoes"].append(name)
        self._save(db, scene, deeds)

    def meets(self, db, scene, player, message_id, to, book) -> dict | None:
        """Verilen sözün kendi ayağıyla karşısına çıkması: sözü duymuş biri yolunu keser."""
        deeds = self._load(db, scene)
        story = self.store.vision._story(db, scene)
        if story.ending:
            return None
        for deed in deeds:
            sent = book["deeds"].get(deed["npc"], {}).get("messenger")
            if (
                sent
                and (deed["seat"], deed["kind"], deed["state"]) == (player, PROMISE, OPEN)
                and "messenger" not in deed["echoes"]
                and "broke" not in deed
                and self._since(db, scene, player, deed["at"]) >= RIPE
                and to in sent["at"]
            ):
                self._echo(db, scene, deeds, deed, "messenger")
                meeting = next(m for m in book["meet"] if m["id"] == sent["meeting"])
                return {**meeting, "text": sent["text"]}
        return None

    def greets(self, db, scene, player, message_id, to, book) -> str | None:
        """Geri dönen oyuncuya, orada duran kişinin aralarında geçene verdiği karşılık. Her iz bir kez."""
        deeds = self._load(db, scene)
        present, beside = self.store.vision.standing(db, scene, player), set(self.store.vision.near(db, scene, player))
        for deed in reversed(deeds):
            if deed["seat"] != player or deed["npc"] not in present or "greeting" in deed["echoes"]:
                continue
            if deed["state"] != OPEN and deed["kind"] == HARM or deed["at"] >= message_id:
                continue
            # Kişi bilmediğine karşılık vermez, bozulmuş sözü beklemez; gizli işi arkadaşın yanında anmaz.
            if unaware(deed) or "broke" in deed or not beside <= listeners(deed):
                continue
            line = book["deeds"].get(deed["npc"], {}).get(deed["kind"], {}).get("later")
            if line and not self.store.vision._story(db, scene).ending:
                self._echo(db, scene, deeds, deed, "greeting")
                return line
        return None

    def reckon(self, db, scene, ending, key):
        """Macera bitti: açık sözler tutuldu mu? Karşılığı yalnız sözü veren oyuncuya gelir."""
        book = vision_of(scene)
        deeds, told = self._load(db, scene), {}
        if not book:
            for deed in deeds:
                if deed["npc"] == TRAPPED and deed["state"] == OPEN:
                    deed["state"] = KEPT if ending == "rescued" else BROKEN
            self._save(db, scene, deeds)
            return
        for deed in deeds:
            fates = book["deeds"].get(deed["npc"], {}).get("ending")
            if deed["kind"] != PROMISE or deed["state"] != OPEN or not fates:
                continue
            deed["state"] = BROKEN if ending == "withdrawn" else KEPT
            # Haberi kız kardeşi taşır: sözü ancak gizli verilmediyse ve gece ona ulaşacak kadar sürdüyse bilir.
            deed["spread"] = not deed.get("hushed") and self._since(db, scene, deed["seat"], deed["at"]) >= RIPE
            told[deed["seat"]] = fates[ending]
        self._save(db, scene, deeds)
        for seat, line in told.items():
            self.store.adventure._say(db, scene, f"{key}:soz:{seat}", line, seats=(seat,))

    def vowed(self, db, scene, player, since, friends) -> bool:
        """Oyuncu o satırdan sonra, bu arkadaşları yokken söz verdi mi?"""
        return any(
            deed["seat"] == player
            and deed["kind"] == PROMISE
            and deed["at"] >= since
            and not set(friends) & set(deed["near"])
            for deed in self._load(db, scene)
        )

    # --- haber --------------------------------------------------------------------------------
    def rumour(self, db, scene, player, to, book) -> str | None:
        """Tutulmamış sözün kale içindeki haberi: sabah bir kişi onu biliyor. Bir kez."""
        deeds = self._load(db, scene)
        for deed in deeds:
            line = book["deeds"].get(deed["npc"], {}).get("word", {}).get(to)
            if deed["seat"] == player and deed["state"] == BROKEN and deed.get("spread") and line:
                if "word" not in deed["echoes"]:
                    self._echo(db, scene, deeds, deed, "word")
                    return line
        return None

    def travels(self, db, scene) -> dict | None:
        """Tutulmamış söz sonraki yere vardı mı? Gören, taşıyan ve yeterli zaman gerekir; vardıysa kaydı işaretler.

        Gören: açık söz geçitteki herkesçe duyulur, fısıldanan duyulmaz. Taşıyan: haberi götüren kişi sağ ve ayakta
        olmalıdır (``world_clock``). Zaman: masa oyalanmadıysa haber henüz yoldadır."""
        deeds = self._load(db, scene)
        deed = next((d for d in deeds if d["npc"] == TRAPPED and d["state"] == BROKEN and not d.get("hushed")), None)
        if deed is None or "word" in deed["echoes"]:
            return None
        carried = db.execute(
            "SELECT 1 FROM world_events WHERE scope=? AND phase='arrival' AND result='news_delivered'",
            (json.dumps(scene),),
        ).fetchone()
        ended = db.execute(
            "SELECT MAX(id) FROM table_messages WHERE scope=? AND request_key LIKE 'internal-adventure:%'",
            (json.dumps(scene),),
        ).fetchone()[0]
        said = db.execute(
            "SELECT COUNT(*) FROM table_messages WHERE scope=? AND author!='dm' AND channel='character' AND id>?",
            (json.dumps(scene), ended or 0),
        ).fetchone()[0]
        if not carried or said < NEWS_AFTER:
            return None
        self._echo(db, scene, deeds, deed, "word")
        return deed

    # --- DM ---------------------------------------------------------------------------------
    def traces(self, scene, player) -> list[dict]:
        """Ekran için: oyuncunun bıraktığı ya da bırakıldığını gördüğü izler. Fısıldananı yalnız söyleyen bilir."""
        with self.store._transaction() as db:
            deeds = self._load(db, scene)
        return [
            {**{key: d[key] for key in ("key", "at", "npc", "kind", "said")}, "state": seen_state(d, {player})}
            | {"own": d["seat"] == player}
            for d in deeds
            if player in listeners(d) and not unaware(d)
        ]

    def context(self, scene, player, people, message_id=None, *, private=False) -> dict | None:
        """Oyuncunun yanındaki kişilerle arasındaki izler: kendi yaptıkları ve tanık oldukları."""
        with self.store._transaction() as db:
            deeds = self._load(db, scene)
            beside = {player} if private else set(self.store.vision.near(db, scene, player))
        known = [(d, beside <= heard) for d in deeds if d["npc"] in people and player in (heard := listeners(d))]
        # Kişinin bilmediği gizli iş, arkadaşın duyacağı cevabın tavrını da değiştirmez.
        known = [(d, audible) for d, audible in known if audible or not unaware(d)]
        if not known:
            return None
        just = next((d for d, _ in known if d["seat"] == player and d["key"] == f"say:{message_id}"), None)
        chosen = sorted(range(len(known)), key=lambda i: (known[i][0] is not just, -_weighs(known[i][0]), -i))[:NOTED]
        return {
            "now": {"npc": just["npc"], "kind": just["kind"], "act": act_of(just)}
            if just and not unaware(just)
            else None,
            "records": [
                {
                    "npc": d["npc"],
                    "player": d["seat"],
                    "kind": d["kind"],
                    "act": act_of(d) if audible else None,
                    "said": _said(d, state) if audible else None,
                    "secret": not audible,
                    "state": state,
                }
                for d, audible in (known[i] for i in sorted(chosen))
                for state in (seen_state(d, beside),)
            ],
        }
