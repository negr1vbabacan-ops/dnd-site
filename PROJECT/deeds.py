"""Sözler, borçlar, iyilikler ve verilen zararlar: kişiler kime ne yaşattığınızı unutmaz.

Kayıt yeni tablo açmaz; ``chapter_runs`` kaydında ``deeds`` listesinde durur, bu yüzden bölümden bölüme taşınır,
silme ve yedek onu zaten kapsar. Bir kaydı yalnız muhatabı, onu yapan ve o sırada yanında duranlar bilir. Kişilerin
yazılı karşılıkları ``VISIONS.json`` içindeki ``deeds`` bölümündedir; gerçek DM aynı kaydı ``context`` ile okur.
"""

from __future__ import annotations

import json
import re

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


def steals(phrase) -> bool:
    """Söz hırsızlık mı, yoksa çan, kapı ya da çalgı çalmak mı? Çalınan şey fiilden önceki nesnedir."""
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
    """Oyuncunun kesin sözü ne bırakıyor? Soru, plan ve olasılık iz bırakmaz."""
    # "Kim gelirse gelsin" içindeki soru sözcüğü cümleyi soru yapmaz.
    unsure = intent.kind in NOT_ACTING or intent.kind == "question"
    if "?" in text or unsure and not FIRM.search(words(text)):
        return None
    for sentence in re.split(r"(?<![.!])(?:[.!;]\s+|\n+)", text):
        # Soru yalnız kendi virgül arasını bağlar: "seni kurtaracağım, duydun mu" yine sözdür.
        clauses = [FIRM.sub(" ", words(clause)) for clause in sentence.split(",")]
        phrase = " ".join(" ".join(clause for clause in clauses if not _ASKS.search(clause)).split())
        if NOT_COMMITTED.search(phrase):
            continue
        if VOW.search(phrase) and WILL.search(phrase) and not NOT_A_VOW.search(phrase):
            return PROMISE
        if steals(phrase):
            return HARM
    return SHIFT_KINDS.get(detect_shift(text, intent))


def act_of(deed) -> str | None:
    """Kaydın türünden daha belirli olan iş: çalma, vurma ya da can bağışlama."""
    if deed["key"].startswith(("hit:", "mercy:")):
        return deed["key"].partition(":")[0]
    return "theft" if deed["kind"] == HARM and steals(words(deed["said"] or "")) else None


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

    def _add(self, db, scene, player, npc, kind, key, said=None, *, hushed=False):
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
                "state": KEPT if kind in {AMENDS, KINDNESS} else OPEN,
                "echoes": [],
                "hushed": hushed,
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
        npc = intent.target_id if present is None or intent.target_id in present else None
        if npc is None:
            own = [
                line["text"]
                for line in self.store.table_messages(scene, player)
                if line["author"] == player and line["id"] < message_id and line["channel"] != "table"
            ]
            npc = recent_target(own[-2:], entities)
            if present is not None and npc not in present:
                npc = present[0] if len(present) == 1 else None
        if kind == PROMISE and present is None and self._to_trapped(scene, text, npc):
            npc = TRAPPED
        if npc is None or npc in {item["id"] for item in opening_for(scene)["entities"]} - {
            *NPC_TARGETS,
            DEFAULT_TARGET,
        }:
            return None
        with self.store._transaction(write=True) as db:
            hushed = is_hushed(text) or self.store.whispered(db, scene, message_id)
            self._add(db, scene, player, npc, kind, f"say:{message_id}", quote(text), hushed=hushed)
        return kind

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
            deed["near"] = [alias if name == seat else name for name in deed["near"]]
            if deed["seat"] == seat:
                deed["seat"] = alias
                if erase:
                    deed["said"] = None

    def own(self, scene, player) -> list[dict]:
        """Oyuncunun kendi izleri (veri dökümü için)."""
        with self.store._transaction() as db:
            deeds = [deed for deed in self._load(db, scene) if deed["seat"] == player]
        return [{key: deed[key] for key in ("npc", "kind", "said", "state")} for deed in deeds]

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
        present = self.store.vision.standing(db, scene, player)
        for deed in reversed(deeds):
            if deed["seat"] != player or deed["npc"] not in present or "greeting" in deed["echoes"]:
                continue
            if deed["state"] != OPEN and deed["kind"] == HARM or deed["at"] >= message_id:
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
            {**{key: d[key] for key in ("key", "at", "npc", "kind", "said", "state")}, "own": d["seat"] == player}
            for d in deeds
            if player in listeners(d)
        ]

    def context(self, scene, player, people, message_id=None, *, private=False) -> dict | None:
        """Oyuncunun yanındaki kişilerle arasındaki izler: kendi yaptıkları ve tanık oldukları."""
        with self.store._transaction() as db:
            deeds = self._load(db, scene)
            beside = {player} if private else set(self.store.vision.near(db, scene, player))
        known = [(d, beside <= heard) for d in deeds if d["npc"] in people and player in (heard := listeners(d))]
        if not known:
            return None
        just = next((d for d, _ in known if d["seat"] == player and d["key"] == f"say:{message_id}"), None)
        chosen = sorted(range(len(known)), key=lambda i: (known[i][0] is not just, -_weighs(known[i][0]), -i))[:NOTED]
        return {
            "now": {"npc": just["npc"], "kind": just["kind"], "act": act_of(just)} if just else None,
            "records": [
                {
                    "npc": d["npc"],
                    "player": d["seat"],
                    "kind": d["kind"],
                    "act": act_of(d) if audible else None,
                    "said": d["said"] if audible else None,
                    "secret": not audible,
                    "state": d["state"],
                }
                for d, audible in (known[i] for i in sorted(chosen))
            ],
        }
