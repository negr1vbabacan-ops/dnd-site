"""Açılıştan sonraki bölüm: masa maceranın gösterdiği yere yürür, orada kendi derdi olan bir sahne açılır.

Aşamalar: açılış biter ve bir iz bırakır (``hook``) → herkes yola çıkmak ister → varış → oyuncular üç ipucunun
ikisini bulur → iki yollu bir karar → bölüm kapanır. Yazılı metinler ``CHAPTERS.json``'dadır; hangi ipucunun
bulunduğunu, kimin nerede olduğunu ve verilen kararı yalnız sunucu yazar. Bulunmamış ipucu DM modeline gitmez,
bu yüzden sızamaz; model yalnız gözle görüneni bilir.

Açılışın muhafızı, işçisi, yolcusu ve bağlanmamış rakibi geride kalır. Yoldaş, Baldomar, kurtarılan kişi ve bağlı
esir masayla gelir.
"""

import json
import re
from dataclasses import dataclass, replace

from chapter_book import book_for
from combat_intent import NOT_NOW, QUOTED
from memory_store import EntityRef
from openings import opening_for, opening_id, person_name
from player_intent import (
    DEFAULT_TARGET,
    LOCAL_STATS,
    LOCALS,
    PEDDLER,
    VISITORS,
    Entity,
    resolve,
    scene_entities,
    visitor_for,
)
from reflex import words
from turn_notes import stranded_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS chapter_runs (
    scope TEXT PRIMARY KEY REFERENCES scenes(scope), state TEXT NOT NULL
);
"""

ABSENT = "sahnede değil"
#: Yolun yediği vakit.
TRAVEL_MINUTES = 60
#: Karara varmak için gereken ipucu.
ENOUGH = 2
CLUE_DC = 12

GO = re.compile(
    r"\b(?:gid(?:iyoruz|iyorum|iyom|iyoz|elim|eyim)|yuru(?:yoruz|yorum|yom|yelim)|"
    r"yola (?:cik|koyul)(?:iyoruz|iyorum|uyoruz|uyorum|iyom|alim|ayim)|ilerl(?:iyoruz|iyorum|iyom|eyelim)|"
    r"yolumuza (?:devam ed(?:iyoruz|elim)|bak(?:iyoruz|alim))|yol(?:a|umuza)? devam (?:ediyoruz|ediyorum|edelim)|"
    r"(?:donuyoruz|donuyorum|donelim|geciyoruz|geciyorum|gecelim|variyoruz|variyorum|giriyoruz|giriyorum))\b"
)
#: Yer adı geçmese de yola çıkmak demektir.
ONWARD = re.compile(
    r"\b(?:yola (?:cik|koyul)\w*|yolumuza (?:devam|bak)\w*|yola devam\w*|(?:hadi|haydi|artik) gid\w*|"
    r"buradan gid\w*)\b"
)
#: Kişiden bir şey öğrenmeye çalışan söz. Selam ve hâl hatır ipucu sayılmaz.
PROBE = re.compile(
    r"\b(?:neden|niye|nicin|ne oldu|ne var|anlat\w*|soyle\w*|sakl\w*|gizl\w*|dogru\w*|bili\w*|gordu\w*|derdi\w*|"
    r"yardim\w*|goster\w*|yalan\w*|kim\w*|sor(?:uyor|gulu)\w*|can\w*|ambar\w*|anahtar\w*|serit\w*|cam\w*|mektup\w*|kus\w*|su\w*)\b"
)
SMALL_TALK = re.compile(
    r"^(?:\w+ )?(?:selam\w*|merhaba\w*|nasilsin\w*|iyi (?:gunler|geceler|aksamlar)|adin ne\w*|kimsin\w*)"
)
THREAT = re.compile(
    r"\b(?:yoksa|tehdit\w*|korkut\w*|kirarim|keserim|oldururum|bagir(?:iyorum|arak)|kilic\w*|son kez)\b"
)
LOOKING = re.compile(
    r"\b(?:bak\w*|incel\w*|arastir\w*|ar(?:ayor|asti|iyor)\w*|oku\w*|kontrol\w*|yokl\w*|goz (?:at|gezdir)\w*|ac(?:iyor|ip)\w*|"
    r"dokun\w*|takip\w*|izli\w*|tak(?:ip|il)\w*|sor(?:uyor)\w*|al(?:iyor|ip)\w*|kokla\w*|say(?:iyor)\w*|ne yaz\w*)\b|\?"
)


#: "Herkese anlatmıyorum": söylenenin tersi karar sayılmaz.
REFUSAL = re.compile(r"\b\w+m[iu]yo(?:rum|ruz|m|z)\b")


@dataclass(frozen=True)
class Stage:
    """Sahnenin şu anki oyuncuları: kim konuk, kim geride kaldı, kim esir. Bütün katmanlar bunu okur."""

    there: bool = False
    guests: tuple[Entity, ...] = ()
    absent: frozenset = frozenset()
    captives: dict | None = None
    #: Bölümün DM'e giden özeti (yalnız bulunmuş olanlar); açılıştayken None.
    chapter: dict | None = None

    def place(self, entities):
        """Kişilerin yerini ve hâlini bugünkü duruma getirir; geride kalan eşya sahneden çıkar."""
        held = self.captives or {}
        placed = []
        for entity in entities:
            if self.there and not entity.id.startswith(("guard_", "companion_", "opponent_", "worker_", "rescuer_")):
                continue
            if entity.id in self.absent:
                entity = replace(entity, location="burada değil", state=ABSENT)
            elif entity.id in held:
                state = held[entity.id]
                tied = "elleri bağlı" if state["bound"] else "elleri serbest"
                entity = replace(
                    entity,
                    state=(
                        f"baygın, nefes alıyor, {tied}; konuşamaz ve eylem yapamaz"
                        if state["down"]
                        else f"yenilmiş, kendinde, {tied}, yerde oturuyor; dövüşecek hâli yok"
                    ),
                )
                if self.there:
                    entity = replace(entity, location="yanınızda")
            elif self.there and (entity.id == PEDDLER or entity.id.startswith("companion_")):
                entity = replace(entity, location="yanınızda", state="sizinle geldi, çevreyi süzüyor")
            placed.append(entity)
        return tuple(placed)


class Chapters:
    def __init__(self, store):
        self.store = store

    # --- kayıt ------------------------------------------------------------------------------
    @staticmethod
    def _load(db, scene) -> dict:
        row = db.execute("SELECT state FROM chapter_runs WHERE scope=?", (json.dumps(scene),)).fetchone()
        return json.loads(row["state"]) if row else {}

    @staticmethod
    def _save(db, scene, state):
        db.execute(
            "INSERT INTO chapter_runs VALUES (?,?) ON CONFLICT(scope) DO UPDATE SET state=excluded.state",
            (json.dumps(scene), json.dumps(state, ensure_ascii=False)),
        )

    def state(self, scene) -> dict:
        with self.store._transaction() as db:
            return self._load(db, scene)

    @staticmethod
    def _say(db, scene, key, text):
        db.execute(
            "INSERT OR IGNORE INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
            (json.dumps(scene), "internal-chapter:" + key, text),
        )

    # --- sahnede kim var ----------------------------------------------------------------------
    def absent(self, db, scene, player=None) -> frozenset:
        """Masa yola çıkınca geride kalanlar; hayal gücü ekranında bu oyuncudan başka yerde duranlar."""
        elsewhere = self.store.vision.away(db, scene, player) or frozenset()
        if not self._load(db, scene).get("there"):
            return elsewhere
        opening = opening_for(scene)
        away = {opening["guard"], opening["worker"], *(person.id for person in VISITORS)}
        enemy = self.store.captives.rows(db, scene).get(DEFAULT_TARGET)
        if not (enemy and enemy["bound"]):
            away.add(DEFAULT_TARGET)
        return elsewhere | away

    def stage(self, scene, audience=None, player=None) -> Stage:
        if scene.scene_id != "alley":
            return Stage()
        visitor = visitor_for(scene) if self.store.adventure.snapshot(scene)[0] is not None else None
        with self.store._transaction() as db:
            state = self._load(db, scene)
            absent = self.absent(db, scene, player)
        there = bool(state.get("there"))
        guests = ((visitor,) if visitor else ()) + (LOCALS.get(opening_id(scene), ()) if there else ())
        return Stage(
            there=there,
            guests=guests,
            absent=absent,
            captives=self.store.captives.visible(scene, audience),
            chapter=self._public(scene, state) if there else None,
        )

    def entities(self, scene, audience=None, player=None):
        """Sahnedeki kişi ve nesneler, bugünkü yerleriyle."""
        stage = self.stage(scene, audience, player)
        return stage.place(scene_entities(scene, False, visitors=stage.guests))

    @staticmethod
    def _public(scene, state) -> dict:
        book, found = book_for(scene), state.get("clues", [])
        choice = next((c for c in book["choices"] if c["id"] == state.get("choice")), None)
        return {
            "title": book["title"],
            "place": book["place"],
            "summary": book["summary"],
            "problem": book["problem"],
            "idle": book["idle"],
            "found": [clue["text"] for clue in book["clues"] if clue["key"] in found],
            "hints": [clue["hint"] for clue in book["clues"] if clue["key"] not in found] if not choice else [],
            "turn": book["turn"] if state.get("turned") else None,
            "ending": choice["text"] if choice else None,
        }

    def status(self, scene) -> dict | None:
        """Ekranın üst satırı: yalnız masanın zaten bildiği."""
        chapter = self.stage(scene).chapter
        if chapter is None:
            return None
        return {
            "title": chapter["title"],
            "place": chapter["place"],
            "art": book_for(scene).get("scene", {}).get("art") or book_for(scene).get("art"),
            "message": chapter["ending"] or chapter["problem"],
            "closed": bool(chapter["ending"]),
        }

    # --- oyuncu sözü --------------------------------------------------------------------------
    def turn(self, scene, player, message_id, text) -> dict | None:
        """Sözün bölümdeki karşılığı. ``told``: yazılı metin masaya işlendi, DM ayrıca cevap vermez.
        ``check``: (beceri, çerçeve) açılacak kontrol. Bölümle ilgisi yoksa None."""
        story, _ = self.store.adventure.snapshot(scene)
        if story is None or not story.ending or not book_for(scene) or self.store.rules.fight_running(scene, player):
            return None
        spoken = QUOTED.sub(" ", text)
        kind = resolve(spoken, self.entities(scene, player=player)).kind
        if kind in {"out_of_character", "hypothetical", "uncertain", "correction"}:
            return None
        phrase = words(spoken)
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            done = state.setdefault("said", {}).get(str(message_id))
            if done is not None:
                return done or None
            if not state.get("there"):
                result = self._travel(db, scene, player, message_id, phrase, spoken, state, story)
            elif state.get("choice"):
                return None
            else:
                result = self._investigate(db, scene, player, phrase, text, kind, state)
            if result is not None:
                state["said"][str(message_id)] = result
                self._save(db, scene, state)
            return result

    @staticmethod
    def sets_out(book, phrase, spoken) -> bool:
        """Söz, sonraki yere yola çıkmak mı demek?"""
        if not GO.search(phrase) or "?" in spoken or NOT_NOW.search(phrase):
            return False
        return bool(ONWARD.search(phrase) or re.search(rf"\b(?:{book['to']})\w*", phrase))

    def _travel(self, db, scene, player, message_id, phrase, spoken, state, story):
        book = book_for(scene)
        if not self.sets_out(book, phrase, spoken):
            return None
        audience = json.loads(
            db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
        )
        ready = sorted({*state.get("ready", ()), player})
        seated = self.store.adventure._seated(db, scene, audience)
        waiting = seated - set(ready)
        state["ready"] = ready
        # Üç ve dört kişilik masada yarıdan fazlası yola çıkınca sessiz kalan da gelir.
        if waiting and len(set(ready) & seated) * 2 <= len(seated):
            self._say(
                db,
                scene,
                f"ready:{message_id}",
                f"{book['place']} yolu önünüzde. Yola çıkmak için herkesin sözü bekleniyor.",
            )
            return {"told": True}
        self._arrive(db, scene, state, story, audience)
        return {"told": True}

    def _arrive(self, db, scene, state, story, audience):
        book, opening = book_for(scene), opening_for(scene)
        captive = self.store.captives.rows(db, scene).get(DEFAULT_TARGET)
        state.pop("vision", None)  # açılışın köşeleri geride kaldı
        state.update(there=True, clues=state.get("clues", []), ready=[])
        for person in LOCALS[opening_id(scene)]:
            db.execute(
                """INSERT INTO combat_targets(scope,target_id,hp,armor_class,checkpoint_hp) VALUES (?,?,?,?,?)
                ON CONFLICT(scope,target_id) DO NOTHING""",
                (json.dumps(scene), person.id, LOCAL_STATS[0], LOCAL_STATS[1], LOCAL_STATS[0]),
            )
        self._save(db, scene, state)
        text = book["arrival"]
        if captive and captive["bound"]:
            name = person_name(opening, DEFAULT_TARGET)
            text += f" Aranızda, elleri bağlı yürüyen {name} başını öne eğiyor; gözünü yerden kaldırmıyor."
        self._say(db, scene, "arrival", text)
        self.store.world.advance(scene, "chapter:" + json.dumps(scene), TRAVEL_MINUTES, database=db)
        self._remember(db, scene, "arrival", f"Grup {book['place']} yerine vardı. {book['problem']}", audience)
        self._news(db, scene, state)
        self._turned(db, scene, state)

    def claims(self, scene, spoken, text, kind) -> bool:
        """Söz bir ipucuna ya da karara mı değiyor? Hayal gücü ekranı o sözü bölüme bırakır."""
        with self.store._transaction() as db:
            state = self._load(db, scene)
            return not state.get("choice") and bool(self._reads(db, scene, words(spoken), text, kind, state))

    def _reads(self, db, scene, phrase, text, kind, state):
        """Sözün karşılığı: ("choice", karar), ("clue", ipucu) ya da None."""
        book = book_for(scene)
        firm = kind != "question" and "?" not in text and not NOT_NOW.search(phrase)
        if state.get("turned") and firm and kind != "planning" and not REFUSAL.search(phrase):
            choice = next((c for c in book["choices"] if re.search(rf"\b(?:{c['stems']})", words(text))), None)
            if choice:
                return "choice", choice
        locals_ = {person.id: person for person in LOCALS[opening_id(scene)]}
        gone = {npc for npc in locals_ if self.store._gone(db, scene, npc)}
        for clue in book["clues"]:
            if clue["key"] in state["clues"] or not re.search(rf"\b(?:{clue['stems']})\b", phrase):
                continue
            person = next((p for p in locals_.values() if self._names(clue, p)), None)
            asking = "?" in text or PROBE.search(phrase)
            if person and (person.id in gone or SMALL_TALK.search(phrase) or not asking):
                continue
            if person is None and not LOOKING.search(phrase) and "?" not in text:
                continue
            return "clue", clue
        return None

    def _investigate(self, db, scene, player, phrase, text, kind, state):
        found = self._reads(db, scene, phrase, text, kind, state)
        if found is None:
            return None
        what, item = found
        if what == "choice":
            state["choice"] = item["id"]
            self._say(db, scene, "choice", item["text"])
            self._remember(db, scene, "choice", f"{book_for(scene)['title']} böyle kapandı: {item['text']}")
            return {"told": True}
        if self.store.vision.strayed(db, scene, player):
            return None  # dışarıdaki oyuncu buradaki rafı okuyamaz
        if item["skill"] is None:
            self._found(db, scene, state, item)
            return {"told": True}
        skill = item["skill"]
        person = any(self._names(item, local) for local in LOCALS[opening_id(scene)])
        if person and skill == "persuasion" and THREAT.search(phrase):
            skill = "intimidation"
        tries = state.get("tries", {}).get(item["key"], 0)
        frame = {"topic": "clue:" + item["key"], "dc": CLUE_DC - 2 * min(tries, 3), "advantage": False}
        return {"check": [skill, frame]}

    @staticmethod
    def _names(clue, person):
        return bool(re.search(rf"\b(?:{clue['stems']})", words(person.name))) or person.id.endswith(clue["key"])

    # --- ipuçları -----------------------------------------------------------------------------
    def _found(self, db, scene, state, clue):
        """İpucu yazılı metniyle masaya işlenir; yeterince ipucu varsa düğüm çözülür."""
        state["clues"] = [*state["clues"], clue["key"]]
        self._tell(db, scene, state, "clue:" + clue["key"], clue["text"])
        self._news(db, scene, state)
        self._turned(db, scene, state)
        self._save(db, scene, state)

    def _tell(self, db, scene, state, key, text):
        """Yerin içinde öğrenilen: dışarı çıkmış oyuncu onu duymaz, arkadaşından öğrenir."""
        seats = self.store.vision._seats(db, scene)
        inside = [seat for seat in seats if not self.store.vision.strayed(db, scene, seat)] or seats
        self._say(db, scene, key, text)
        self._remember(db, scene, key, text, audience=inside)
        line = db.execute(
            "SELECT id FROM table_messages WHERE scope=? AND request_key=?",
            (json.dumps(scene), "internal-chapter:" + key),
        ).fetchone()
        self._save(db, scene, state)
        self.store.vision.overhear(db, scene, line["id"], inside)
        state.update(self._load(db, scene))

    def _news(self, db, scene, state):
        """Tutulmamış sözün haberi buraya ulaştıysa oranın bir insanı onu bilir (deeds.Deeds.travels)."""
        word = book_for(scene)["word"]
        self._save(db, scene, state)
        if self.store._gone(db, scene, word["by"]) or self.store.deeds.travels(db, scene) is None:
            return
        state["deeds"] = self._load(db, scene)["deeds"]
        self._say(db, scene, "word", word["text"])
        locals_ = tuple(person.id for person in LOCALS[opening_id(scene)])
        person = stranded_for(scene)
        told = f"Haber buraya ulaştı: gruptan biri {person['who']} için söz vermişti, o kişi kurtarılmadı."
        self._remember(db, scene, "word", told, known_by=locals_)

    def _turned(self, db, scene, state):
        if state.get("there") and not state.get("turned") and len(state["clues"]) >= ENOUGH:
            state["turned"] = True
            text = book_for(scene)["turn"]
            self._tell(db, scene, state, "turn", text)
        self._save(db, scene, state)

    def learn(self, db, scene, key):
        """İpucu başka yoldan öğrenildi (esirin sorgusu); metni orada söylendi, burada yalnız sayılır."""
        state = self._load(db, scene)
        if key not in state.get("clues", ()):
            state["clues"] = [*state.get("clues", []), key]
            self._turned(db, scene, state)

    def settle(self, scene, topic, success) -> dict:
        """İpucu kontrolünün sonucu. Başarıda yazılı metin işlenir (``told``); tutmazsa sonraki deneme kolaylaşır."""
        key = topic.partition(":")[2]
        clue = next(clue for clue in book_for(scene)["clues"] if clue["key"] == key)
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            if success:
                if key not in state["clues"]:
                    self._found(db, scene, state, clue)
                return {"told": True}
            tries = state.setdefault("tries", {})
            tries[key] = tries.get(key, 0) + 1
            self._save(db, scene, state)
        return {"sonuc": f"Bu kez bir şey çıkmıyor. Yine de gözden kaçmayan bir şey var: {clue['hint']}."}

    def _remember(self, db, scene, key, content, audience=None, known_by=None):
        if audience is None:
            row = db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()
            audience = json.loads(row["visible_to"])
        self.store.memory.remember(
            scene,
            "internal-chapter:" + key,
            level=3,
            kind="fact",
            content=content[:1000],
            subjects=(EntityRef("location", opening_id(scene) + ":bolum"),),
            audience=tuple(audience),
            known_by=known_by or (opening_for(scene)["companion"],),
            database=db,
        )
