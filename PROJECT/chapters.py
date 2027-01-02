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
from difflib import SequenceMatcher

import gathering
from chapter_book import all_books, guest_back, next_book, trace
from combat_intent import NOT_NOW, QUOTED
from memory_store import EntityRef
from openings import opening_for, opening_id, person_name
from player_intent import (
    DEFAULT_TARGET,
    LOCALS,
    PEDDLER,
    VISITORS,
    Entity,
    entity_mentions,
    heard_words,
    local_stats,
    resolve,
    scene_entities,
    visitor_for,
)
from plot import beat_every, plot_for
from reflex import words
from srd52 import LEVEL
from trip_talk import agrees, beckons, commits, holds_back, invites, joins, keeps_going, postpones, refuses
from turn_notes import stranded_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS chapter_runs (
    scope TEXT PRIMARY KEY REFERENCES scenes(scope), state TEXT NOT NULL
);
"""

ABSENT = "sahnede değil"
#: Yolun yediği vakit.
TRAVEL_MINUTES = 60
TRAVEL_STEP = 120
#: Bu kadar süren yolda uyunur: varınca herkes uzun dinlenmiştir.
NIGHT = 24 * 60
#: Karara varmak için gereken ipucu.
ENOUGH = 2
CLUE_DC = 12
#: Silahlı rakibi sözle vazgeçirmek: iki kez denenir.
PLEA_DC, PLEAS = 13, 2
#: Yer adını tanımak için harf benzerliği.
SOUNDS_LIKE = 0.8
#: Bağışlanan rakip nasıl döner: d20 + geçmişinin eğilimi (``lean``) bunu bulursa iyi, bulmazsa hesap sormaya.
WARM = 11
#: Canını açıkça bağışladığını söylemiş olmak dönüş zarına bunu katar.
SPOKEN_MERCY = 3
#: Kaç bölüm kapanınca yeni level gelir: ilk ikisi çabuk, sonra iki bölümde bir (DX13, DX57).
MILESTONES = (1, 2, 4)

_GO = (
    r"(?:gid(?:iyoruz|iyorum|iyom|iyoz|elim|eyim|ecegim|ecegiz|icem|icez)|"
    r"git(?:mek|meye) (?:istiyo\w*|hazir\w*|karar\w*)|gidip \w+(?:iyoruz|iyorum|alim|elim)|"
    r"gotur(?:uyoruz|uyorum|elim|eyim)|(?:ayril|cik)(?:iyoruz|iyorum|alim|ayim)|in(?:iyoruz|iyorum|elim|eyim)|"
    r"(?:iz|izi|izini|izleri|tuyun) (?:takip ed\w+|sur(?:uyoruz|uyorum|elim|eyim)|pesin\w+ (?:dus|gid|tak)\w+)|yuru(?:yoruz|yorum|yom|yelim)|"
    r"yola (?:cik|koyul)(?:iyoruz|iyorum|uyoruz|uyorum|iyom|alim|ayim)|ilerl(?:iyoruz|iyorum|iyom|eyelim)|"
    r"yolu?mu?z?a (?:devam ed(?:iyoruz|iyorum|elim|eyim)|bak(?:iyoruz|iyorum|alim|ayim))|yol(?:a|umuza)? devam (?:ediyoruz|ediyorum|edelim)|"
    r"(?:donuyoruz|donuyorum|donelim|geciyoruz|geciyorum|gecelim|variyoruz|variyorum|giriyoruz|giriyorum))"
)
GO = re.compile(rf"\b{_GO}\b")
#: Gidilecek yer az önce anıldıysa yalnız bu da yeter: "Tamam, gidelim", "Oraya gidiyoruz".
JUST_GO = re.compile(
    r"^(?:(?:tamam|peki|hadi|haydi|evet|o zaman|oyleyse|artik|simdi|biz|ben|hep|birlikte|beraber|hemen|oraya|o yere|"
    r"bu yoldan|(?:yolcu|esir|onu|herkes)\w*|de|da|alip|yanimiza|gun dogunca|sabah\w*) )*"
    r"(?:gid(?:iyoruz|iyorum|elim|eyim|ecegiz|ecegim)|yuru(?:yoruz|yorum|yelim))$"
)
#: Yarım kalan işi bırakıp gitmek; "çancının yanına gidiyorum" bu değildir.
QUIT = re.compile(
    r"\b(?:yola (?:cik|koyul)\w*|yolu?mu?z?a (?:devam|bak)\w*|yola devam\w*|"
    r"(?:buradan|burdan|bu (?:kent|sehir|kasaba|kapi|yer|koy|manastir|ocak|ocag)\w*) (?:cikip )?(?:gid|ayril|uzaklas|cekip)\w*|"
    r"(?:burayi|kenti|sehri|kasabayi) (?:terk|birak)\w*(?: gid\w*)?|"
    r"(?:bana ne|beni ilgilendirmi\w*|umurumda degil|isim (?:yok|bitti|degil)|karismi\w*|karismak istemi\w*)(?: \w+){0,4} gid\w*|"
    r"^(?:(?:hadi|haydi|artik|tamam|evet|ben|biz|de) )*gid(?:iyoruz|iyorum|elim))\b"
)
REPORTED = re.compile(r"\b(?:dedi|demedi|diyen|demis|diyor(?!u[mz]\b)|soyledi|sordu)\w*\b")
#: Karar verilmeden bırakılan yerin kaydında kalan oyuncu sözü sayısı.
LAST_WORDS = 2
#: Devrik yol sözü; ardından gelen "mı", "diye", "deme", "sanmıştım" onu soruya ya da aktarmaya çevirir.
INVERTED = re.compile(
    r"\bcik(?:iyoruz|iyorum|alim|ayim) yola\b"
    r"(?P<told> (?:m[iu](?:y[iu][mz]|s[iu]n\w*)?|diye\w*|"
    r"de(?:di|me|yince|yip|mis|se|rim|riz|rdi|rken)\w*|san(?:mis|di|iyor)\w*)\b)?"
)
#: Yer adı geçmese de yola çıkmak demektir.
ONWARD = re.compile(
    r"\b(?:yola (?:cik|koyul)\w*|yolu?mu?z?a (?:devam|bak)\w*|yola devam\w*|(?:hadi|haydi|artik) gid\w*|"
    r"bur(?:a)?dan (?:gid|ayril)\w*|(?:iz|izi|izini|izleri|tuyun) (?:takip ed|sur|pesin)\w*)\b"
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
    r"\b(?:yoksa|tehdit\w*|korkut\w*|kirarim|keserim|oldururum|gebertirim|bagir(?:iyorum|arak)|kilic\w*|son kez)\b"
)
#: Yanında yumuşak bir söz geçse de tehdittir: "Geri çekil yoksa seni keserim".
GRIM = re.compile(r"\b(?:tehdit ed\w*|korkut\w*|(?:kirar|keser|oldurur|gebertir|yakar|bicer|deser)(?:im|iz))\b")
#: Silahlı rakibi vazgeçirmeye çalışan söz.
PLEA = re.compile(
    r"\b(?:vazgec\w*|birak(?:in|sana|san|sin|ma\w*|abilir\w*)?|cekil\w*|yol ver\w*|izin ver\w*|indir\w*|dovusme\w*|gerek yok|"
    r"dusun\w*|ikna\w*|inan\w*|anlas(?:alim|abiliriz|ma)\w*|yalvar\w*|bir daha bak\w*|gunu(?:ne|nu)?\w*|tarih\w*|"
    r"zorunda degil\w*|git(?:ebilirsin|sene|men)\w*|bos don\w*|soz veri\w*|dinle\w*|adil\w*|haksiz\w*|suc\w*|deg(?:er mi|mez|meye\w*)|"
    r"teklif (?:ed|et)\w*|mektu[bp]\w*|merhamet\w*|vicdan\w*)\b"
)
#: Hesap sormaya dönen eski rakibin vicdanına seslenen söz.
REMIND = re.compile(
    r"\b(?:bagisla\w*|canini\w*|oldur(?:me|ebil)\w*|hatirla\w*|borclu\w*|yapma\w*|karisma\w*|ozur\w*)\b"
)
#: Geri dönenin masaya tavrı (DM notu), ``grudge`` hâline göre.
MANNER = {
    None: "Dostça ama temkinlidir",
    "open": "Bağışlanması onu yumuşatmadı: soğuk ve hesapçıdır, oyuncuları başkalarına kötüler",
    "hard": "Yatıştırılmayı reddetti: soğuk ve hesapçıdır, oyuncuları başkalarına kötüler",
    "settled": "Sözleri ona dokundu: oyunculara karşı konuşmaz, yanlarında da durmaz",
}
LOOKING = re.compile(
    r"\b(?:bak\w*|incel\w*|arastir\w*|ar(?:ayor|asti|iyor)\w*|oku\w*|kontrol\w*|yokl\w*|goz (?:at|gezdir)\w*|ac(?:iyor|ip)\w*|"
    r"dokun\w*|takip\w*|izli\w*|tak(?:ip|il)\w*|sor(?:uyor)\w*|al(?:iyor|ip)\w*|kokla\w*|say(?:iyor)\w*|ne yaz\w*)\b|\?"
)


#: "Herkese anlatmıyorum": söylenenin tersi karar sayılmaz.
#: "Oldu diye yaz" bir buyruktur; niyet anlatan "yakarım diye düşünüyorum" değildir.
ORDERED = re.compile(r"\bdiye (?=yaz|soyle|goster)")
REFUSAL = re.compile(r"\b\w+m[iu]yo(?:rum|ruz|m|z)\b")
#: "Thyra'ya yalan söylüyorum": oyuncunun kendi yalanı gerçeği açıklamak değildir, bölümün kararını vermez.
LYING = re.compile(r"\b(?:yalan (?:soyl|at|uydur)\w*(?:um|uz|im|iz|om|oz)|blof \w+)\b")


@dataclass(frozen=True)
class Stage:
    """Sahnenin şu anki oyuncuları: kim konuk, kim geride kaldı, kim esir. Bütün katmanlar bunu okur."""

    there: bool = False
    guests: tuple[Entity, ...] = ()
    absent: frozenset = frozenset()
    captives: dict | None = None
    #: Bölümün DM'e giden özeti (yalnız bulunmuş olanlar); açılıştayken None.
    chapter: dict | None = None
    #: Bulunulan yerin anahtarı (chapter_book.all_books); açılıştayken None.
    book: str | None = None
    #: Canı bağışlandığı için burada yeniden karşılaşılan eski rakip (chapter_book.guest_back).
    back: dict | None = None
    #: Adı söylenmeyen saldırının gideceği kişi: açılışın ya da yerin silahlı rakibi. Yoksa None.
    enemy: str | None = DEFAULT_TARGET
    #: Olaydan önceki bekleyişte kimin nerede olduğu (gathering.place); bekleyiş yoksa None.
    hall: dict | None = None

    def place(self, entities):
        """Kişilerin yerini ve hâlini bugünkü duruma getirir; geride kalan eşya sahneden çıkar."""
        if self.hall is not None:
            entities = gathering.place_people(entities, self.hall)
        held = self.captives or {}
        placed = []
        for entity in entities:
            if self.there and not entity.id.startswith(("guard_", "companion_", "opponent_", "worker_", "rescuer_")):
                continue
            if entity.id in self.absent:
                entity = replace(entity, location="burada değil", state=ABSENT, aliases=())
            elif self.back and entity.id == self.back["id"]:
                entity = replace(entity, location=self.back["location"], state=self.back["state"])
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


def _sound(word) -> str:
    """Yer adının kulağa gelen hâli: Korvath = korvat, Hallwyn = halvin."""
    return re.sub(r"(.)\1", r"\1", word.replace("th", "t").replace("w", "v").replace("y", "i"))


def names_place(phrase, book) -> bool:
    """Yanlış yazılmış ya da yanlış duyulmuş yer adı da o yerdir: "Korvata", "salt holma"."""
    known = [words(book["place"]).split()[0], *(stem for stem in book["to"].split("|") if stem.isalpha())]
    tokens = [_sound(token) for token in phrase.split()]
    heard = [*tokens, *(a + b for a, b in zip(tokens, tokens[1:]))]
    return any(
        SequenceMatcher(None, name, token[:size]).ratio() >= SOUNDS_LIKE
        for name in map(_sound, known)
        if len(name) >= 6
        for token in heard
        if len(token) >= len(name) - 1
        for size in (len(name) - 1, len(name), len(name) + 1)
    )


def _destination_words(book, tokens):
    named = re.findall(rf"\b(?:{book['to']})\w*", " ".join(tokens))
    known = {word for name in named for word in name.split()}
    # Yerin tam adındaki her sözcük: "kuş çarşısına". Kısa olanlar aynen geçmeli; "evime" tartı evi değildir.
    place = words(book["place"]).split()
    stems = tuple(word for word in place if len(word) > 3)
    known |= {token for token in tokens if token in place or token.startswith(stems)}
    known |= {token for token in tokens if names_place(token, book)}
    pairs = zip(tokens, tokens[1:])
    known |= {word for pair in pairs if names_place("".join(pair), book) for word in pair}
    return known


# Yalnız hazır bölüm anlatısının hitapları. Alıntı ve konuşma içindeki resmî hitaplar korunur.
_SOLO = {
    "siz": "sen",
    "sizi": "seni",
    "size": "sana",
    "sizin": "senin",
    "sizde": "sende",
    "adlarınız": "adın",
    "adlarınızı": "adını",
    "adınız": "adın",
    "yanınızda": "yanında",
    "önünüze": "önüne",
    "yanınıza": "yanına",
    "avucunuza": "avucuna",
    "aranızda": "yanında",
    "aranıza": "arana",
    "izlerinizin": "izlerinin",
    "izlerinize": "izlerine",
    "geldiğinizi": "geldiğini",
    "duvarın dibinde taze çukurlar var; sayıları sizin sayınız kadar. sonuncusu yarım": "duvarın dibinde yeni kazılmış bir çukur var. Yarım kalmış",
    "borcunuz": "borcun",
    "nefesinizi": "nefesini",
    "camınız": "camın",
    "yüzünüzü": "yüzünü",
    "kâğıdınız": "kâğıdın",
    "kâğıdınızı": "kâğıdını",
    "kâğıdınızın": "kâğıdının",
    # Oyuncunun kendi camının etiketi: konuşma değil, ona yazılmış.
    "‘bir gün siz de gülersiniz.’": "‘Bir gün sen de gülersin.’",
}
_ADDRESS = re.compile(rf"{QUOTED.pattern}|‘[^’]*’|\b(?:{'|'.join(map(re.escape, _SOLO))})\b", re.I)


def _solo_prose(text):
    def change(match):
        word = match.group()
        singular = _SOLO.get(word.replace("İ", "i").lower())
        if not singular:
            return word
        return singular[0].replace("i", "İ").upper() + singular[1:] if word[0].isupper() else singular

    return _ADDRESS.sub(change, text)


def _solo(db, scene):
    """Masa tercihi ve üyelik kalıcıdır. Sekmesi kapanan oyuncu masadan ayrılmış sayılmaz."""
    if (
        not scene.campaign_id.startswith("masa-")
        or not db.execute("SELECT 1 FROM sqlite_master WHERE name='local_room_worlds'").fetchone()
    ):
        return False
    return bool(
        db.execute(
            "SELECT 1 FROM local_room_worlds w WHERE w.room_id=? AND w.party=1 "
            "AND (SELECT count(*) FROM local_room_members m WHERE m.room_id=w.room_id)=1",
            (scene.campaign_id.removeprefix("masa-"),),
        ).fetchone()
    )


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
    def _address(db, scene, text):
        return _solo_prose(text) if _solo(db, scene) else text

    @staticmethod
    def _say(db, scene, key, text):
        db.execute(
            "INSERT OR IGNORE INTO table_messages(scope,author,request_key,text) VALUES (?,'dm',?,?)",
            (json.dumps(scene), "internal-chapter:" + key, text),
        )

    def _notice(self, db, scene, state, player, key, text, *, quiet):
        """Yol bildirimi. ``quiet``: özel sözden doğdu, yalnız sahibi görür; yoksa arkadaşı niyetini öğrenirdi."""
        self._say(db, scene, key, text)
        if quiet:
            line = db.execute(
                "SELECT id FROM table_messages WHERE scope=? AND request_key=?",
                (json.dumps(scene), "internal-chapter:" + key),
            ).fetchone()
            self._save(db, scene, state)
            self.store.vision.overhear(db, scene, line["id"], (player,), own=True)
            state.update(self._load(db, scene))

    @staticmethod
    def _secretly_ready(state, player) -> set:
        """Onayını özel sözle vermiş öteki oyuncular: ``player`` bunu bilmez."""
        return set(state.get("ready", ())) & set(state.get("ready_secret", ())) - {player}

    @staticmethod
    def _knows(state, key, player) -> bool:
        """Uyarıyı ya da çağrıyı bu oyuncu gördü mü? Özel olanda kayıt ``True`` değil, sahibinin koltuğudur."""
        return state.get(key) in (True, player)

    # --- hangi bölüm ---------------------------------------------------------------------------
    @staticmethod
    def key(scene, state) -> str:
        return state.get("book") or opening_id(scene)

    def book(self, scene, state, *, solo=False) -> dict | None:
        """Masanın bulunduğu (ya da ilk kez gideceği) bölüm, bu masanın geldiği yola göre okunmuş metinleriyle."""
        book = all_books().get(self.key(scene, state))
        if book and solo:
            book = {**book, "turn": _solo_prose(book["turn"])}
        if book is None or "from" not in book:
            return book
        names = state.get("names") or []
        told = " ve ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names) or (
            "senin adın" if solo else "sizin adlarınız"
        )
        way = trace(self.key(scene, state), opening_id(scene))
        return {
            **book,
            "clues": [{**clue, "text": clue["text"].replace("{iz}", way["iz"])} for clue in book["clues"]],
            "turn": book["turn"].replace("{adlar}", told),
        }

    def onward(self, scene, state) -> dict | None:
        """Şimdi yola çıkılsa varılacak bölüm; önce buradaki iş bitmelidir."""
        if not state.get("there"):
            return self.book(scene, state)
        if not state.get("choice"):
            return None
        key = next_book(opening_id(scene), state.get("book"))
        return all_books()[key] if key else None

    def _ending(self, scene, state, choice) -> str:
        """Kararın sonu ve varsa sonraki yere götüren iz."""
        key = next_book(opening_id(scene), state.get("book"))
        way = trace(key, opening_id(scene)).get(choice["id"]) if key else None
        return f"{choice['text']} {way}" if way else choice["text"]

    @staticmethod
    def _line(state, key) -> str:
        """Satır ve hafıza anahtarı: ilk bölümünki eski kayıtlarla aynı kalır, sonrakiler yerin adını taşır."""
        return f"{state['book']}:{key}" if state.get("book") else key

    @staticmethod
    def level(state) -> int:
        """Kapanan bölümler level getirir (milestone); açılış ve düğümü hiç görülmeden bırakılan yer sayılmaz."""
        closed = sum(not left.get("skipped") for left in state.get("past", ())) + bool(state.get("choice"))
        return LEVEL + sum(closed >= needed for needed in MILESTONES)

    # --- sahnede kim var ----------------------------------------------------------------------
    def absent(self, db, scene, player=None) -> frozenset:
        """Masa yola çıkınca geride kalanlar; hayal gücü ekranında bu oyuncudan başka yerde duranlar."""
        elsewhere = self.store.vision.away(db, scene, player) or frozenset()
        if not self._load(db, scene).get("there"):
            return elsewhere
        state = self._load(db, scene)
        foe = (all_books().get(self.key(scene, state)) or {}).get("foe")
        if foe and not self._rival_here(db, scene, state, foe["id"]):
            elsewhere |= {foe["id"]}
        opening = opening_for(scene)
        away = {opening["guard"], opening["worker"], *(person.id for person in VISITORS)}
        enemy = self.store.captives.rows(db, scene).get(DEFAULT_TARGET)
        if not (enemy and enemy["bound"]) and not self._met(scene, state, DEFAULT_TARGET):
            away.add(DEFAULT_TARGET)
        return elsewhere | away

    # --- bağışlanan rakip -----------------------------------------------------------------------
    def _guest(self, scene, state) -> dict | None:
        """Bulunulan yerin eski rakibi, bu masaya döndüğü hâliyle."""
        return guest_back(self.key(scene, state), opening_id(scene), bool(state.get("grudge")))

    def _met(self, scene, state, npc) -> bool:
        """Bu eski rakip burada masanın karşısına çıktı mı (sonradan yenilmiş olsa da)?"""
        guest = self._guest(scene, state) if state.get("met") else None
        return bool(guest and guest["id"] == npc)

    def returned(self, db, scene, state=None) -> dict | None:
        """Yeniden karşılaşılan ve hâlâ ayakta, serbest duran eski rakip."""
        state = self._load(db, scene) if state is None else state
        guest = self._guest(scene, state) if state.get("met") else None
        if not guest or guest["id"] in self.store._visible_deaths(db, scene):
            return None
        held = self.store.captives.rows(db, scene).get(guest["id"])
        return None if held and (held["bound"] or not held["awake"]) else guest

    def _spared(self, db, scene, state, key) -> str | None:
        """``key`` yerine varan masa oranın eski rakibine ne yapmıştı: "yielded", "spared" ya da (gelmeyecekse) None."""
        guest = guest_back(key, opening_id(scene)) if key else None
        if not guest or guest["id"] in self.store._visible_deaths(db, scene):
            return None
        held = self.store.captives.rows(db, scene).get(guest["id"])
        if held:
            return None if held["bound"] else "spared"
        foe = self.book(scene, state).get("foe") or {}
        return "yielded" if foe.get("id") == guest["id"] and state.get("foe") == "yielded" else None

    def _comes_back(self, db, scene, state):
        """İlk ipucundan sonra canı bağışlanan rakip ortaya çıkar; yarası iyileşmiştir."""
        guest = self._guest(scene, state)
        if not state.get("back") or state.get("met") or guest["id"] in self.store._visible_deaths(db, scene):
            return
        state["met"] = True
        self.store.captives.recovered(db, scene, guest["id"])
        self.store.heal_foe(db, scene, guest["id"])
        self._tell(db, scene, state, "back", guest["after"][state["back"]])

    def _grudge(self, db, scene, key, end) -> bool:
        """Bağışlanan rakip kötü mü döner? Geçmişi zarı iter, son sözü zar söyler; oyuncuya gösterilmez."""
        guest = guest_back(key, opening_id(scene))
        lean = guest["lean"]
        with_words = SPOKEN_MERCY if guest["id"] in self.store.deeds.spared(db, scene) else 0
        return self.store._roll_d20() + (lean[end] if isinstance(lean, dict) else lean) + with_words < WARM

    def _beaten(self, db, scene, foe) -> bool:
        """Silahlı rakip bir daha yol kesemez: öldü, baygın ya da esir."""
        return foe in self.store._visible_deaths(db, scene) or foe in self.store.captives.rows(db, scene)

    def _rival_here(self, db, scene, state, foe) -> bool:
        """Düğüm çözülünce gelir; çekilince, kazanınca ya da karar verilince gider. Yenilen kaldığı yerdedir."""
        if not state.get("turned"):
            return False
        return self._beaten(db, scene, foe) or not (state.get("foe") in {"yielded", "won"} or state.get("choice"))

    def _rival(self, db, scene, state) -> dict | None:
        """Şu an ayakta ve karşı koyan silahlı rakip."""
        foe = self.book(scene, state).get("foe")
        if foe and self._rival_here(db, scene, state, foe["id"]) and not self._beaten(db, scene, foe["id"]):
            return foe
        return None

    def stage(self, scene, audience=None, player=None) -> Stage:
        if scene.scene_id != "alley":
            return Stage()
        story, _ = self.store.adventure.snapshot(scene)
        hall = gathering.place(scene, story)
        visitor = visitor_for(scene) if story is not None and hall is None else None
        with self.store._transaction() as db:
            state = self._load(db, scene)
            solo = state.get("there") and _solo(db, scene)
            absent = self.absent(db, scene, player)
            rival = self._rival(db, scene, state) if state.get("there") else None
            back = self.returned(db, scene, state) if state.get("there") else None
            foe = self.book(scene, state).get("foe") if state.get("there") else None
            armed = foe["id"] if foe and self._rival_here(db, scene, state, foe["id"]) else None
        there = bool(state.get("there"))
        guests = ((visitor,) if visitor else ()) + (LOCALS.get(self.key(scene, state), ()) if there else ())
        guests += tuple(p for people in LOCALS.values() for p in people if there and self._met(scene, state, p.id))
        return Stage(
            there=there,
            guests=guests,
            absent=absent,
            captives={
                npc: row
                for npc, row in self.store.captives.visible(scene, audience).items()
                if not back or npc != back["id"]
            },
            chapter=self._public(scene, state, rival, back, solo=solo) if there else None,
            book=self.key(scene, state) if there else None,
            back=back,
            hall=hall,
            enemy=armed
            or (None if hall is not None or there and (back or DEFAULT_TARGET in absent) else DEFAULT_TARGET),
        )

    def entities(self, scene, audience=None, player=None):
        """Sahnedeki kişi ve nesneler, bugünkü yerleriyle."""
        stage = self.stage(scene, audience, player)
        return stage.place(scene_entities(scene, False, visitors=stage.guests))

    def _public(self, scene, state, foe=None, back=None, *, solo=False) -> dict:
        narrate = _solo_prose if solo else str
        book, found = self.book(scene, state, solo=solo), state.get("clues", [])
        choice = next((c for c in book["choices"] if c["id"] == state.get("choice")), None)
        return {
            "title": book["title"],
            "place": book["place"],
            "summary": book["summary"],
            "problem": book["problem"],
            # Oranın insanları masayı tanıyorsa yazılır; yoksa kimse tanımaz.
            "known": book.get("known"),
            "idle": book["idle"],
            "found": [narrate(clue["text"]) for clue in book["clues"] if clue["key"] in found],
            "hints": [clue["hint"] for clue in book["clues"] if clue["key"] not in found] if not choice else [],
            "turn": book["turn"] if state.get("turned") else None,
            "ending": narrate(self._ending(scene, state, choice)) if choice else None,
            "region": book.get("region"),
            "past": state.get("past", []),
            "rival": f"{next(p['name'] for p in book['people'] if p['id'] == foe['id'])} ne istiyor: {foe['wants']}. "
            "Kendiliğinden saldırmaz, sözünü geri almaz, kararı oyunculara bırakır."
            if foe
            else None,
            "back": f"{self._name(scene, back['id'])}: {back['goal']} Oyuncuları tanır, canını onlar bağışladı. "
            f"{MANNER[state.get('grudge')]}; kendiliğinden dövüşmez, kararı oyunculara bırakır."
            if back
            else None,
            "met": narrate(self._back_text(scene, state)) if state.get("met") else None,
        }

    @staticmethod
    def _name(scene, npc) -> str:
        if npc == DEFAULT_TARGET:
            return person_name(opening_for(scene), npc)
        return next(p.name for people in LOCALS.values() for p in people if p.id == npc)

    def _back_text(self, scene, state) -> str:
        return self._guest(scene, state)["after"][state["back"]]

    def status(self, scene) -> dict | None:
        """Ekranın üst satırı: yalnız masanın zaten bildiği."""
        stage = self.stage(scene)
        chapter = stage.chapter
        if chapter is None:
            return None
        book = all_books()[stage.book]
        return {
            "title": chapter["title"],
            "place": chapter["place"],
            "land": chapter["region"],
            "art": book.get("scene", {}).get("art") or book.get("art"),
            "message": chapter["ending"] or chapter["problem"],
            "closed": bool(chapter["ending"]),
        }

    # --- oyuncu sözü --------------------------------------------------------------------------
    def turn(self, scene, player, message_id, text) -> dict | None:
        """Sözün bölümdeki karşılığı. ``told``: yazılı metin masaya işlendi, DM ayrıca cevap vermez.
        ``check``: (beceri, çerçeve) açılacak kontrol. Bölümle ilgisi yoksa None."""
        story, _ = self.store.adventure.snapshot(scene)
        if (
            story is None
            or not story.ending
            or opening_id(scene) not in all_books()
            or self.store.rules.fight_running(scene, player)
        ):
            return None
        spoken = QUOTED.sub(" ", text)
        kind = resolve(spoken, self.entities(scene, player=player)).kind
        phrase = heard_words(spoken)
        firm = kind not in {"question", "planning", "npc_speech"} and "?" not in spoken and not REPORTED.search(phrase)
        self.reconsider(scene, player, message_id, text)
        if kind in {"out_of_character", "hypothetical", "uncertain", "correction"}:
            return None
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            done = state.setdefault("said", {}).get(str(message_id))
            if done is not None:
                return done or None
            self._lost(db, scene, state)
            onward = self.onward(scene, state)
            led = state.pop("led", None)
            joining = self._joins_trip(db, scene, state, player, message_id, spoken)
            firm = firm or joining and kind == "planning"  # "bence de gidelim" davete cevaptır
            if onward:
                sure = bool(led and (agrees(spoken) or joins(spoken)))
                result = (
                    self._travel(db, scene, player, message_id, phrase, spoken, state, onward, sure=sure or joining)
                    if firm
                    else None
                )
                if sure and state.get("ready"):
                    state["led"] = True  # öteki oyuncunun da "geliyorum" demesi yeter
                if led and result is None:
                    self._save(db, scene, state)
            elif state.get("choice"):
                return None
            else:
                asked = state.pop("leaving") if self._knows(state, "leaving", player) else None
                result = self._abandon(db, scene, player, message_id, phrase, spoken, state, asked) if firm else None
                if result is None:
                    result = self._investigate(db, scene, player, phrase, text, kind, state)
                    if asked and result is None:
                        self._save(db, scene, state)
            if result is not None:
                state["said"][str(message_id)] = result
                self._save(db, scene, state)
            return result

    def reconsider(self, scene, player, message_id, text):
        """Yola hazır olduğunu söyleyen oyuncu duraksadı mı? Sözü kime ya da hangi kanaldan söylediği fark etmez."""
        spoken = QUOTED.sub(" ", text)
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            ready = state.get("ready", [])
            # Yeniden gönderilen eski söz, ondan sonra verilen onayı silemez.
            if message_id <= max(state.get("held", 0), state.get("ready_at", {}).get(player, 0)):
                return
            dropped = player in ready and not self._still_going(db, scene, state, player, message_id, spoken)
            doubted = self._knows(state, "leaving", player) and holds_back(spoken, bool(GO.search(heard_words(spoken))))
            if not dropped and not doubted:
                return
            state["held"] = message_id
            state["ready"] = [seat for seat in ready if seat != player]
            state.pop("led", None)
            if doubted:
                state.pop("leaving", None)
            self._save(db, scene, state)

    def _still_going(self, db, scene, state, player, message_id, spoken) -> bool:
        """Onay yalnız sürdükçe geçerlidir: sonraki anlamlı söz gitmeyi söylemiyorsa oyuncu yerinde kalır."""
        if keeps_going(spoken, self._trip_words(db, scene, state, spoken)):
            return True
        return agrees(spoken) and self._invited(db, scene, state, player, message_id)

    def _trip_words(self, db, scene, state, spoken) -> frozenset:
        """Sözde geçen yol adları: gidilecek yer, yol arkadaşları ve oyuncular."""
        from rules_room import character_name

        tokens = heard_words(spoken).split()
        key = next_book(opening_id(scene), state.get("book"))
        book = self.onward(scene, state) or (all_books()[key] if key else None)
        party = self.store.rules._party(db, scene)
        people = [character_name(party, seat) for seat in party] + [
            entity.name for entity in scene_entities(scene, False) if entity.id.startswith(("companion_", "rescuer_"))
        ]
        known = {*party, *(word for name in people for word in heard_words(name).split())}
        if book:
            known |= _destination_words(book, tokens)
        return frozenset(known)

    def _joins_trip(self, db, scene, state, player, message_id, spoken) -> bool:
        """Arkadaşı yola çıkmayı bekliyor: "geliyorum" her zaman, yalın "evet" ancak davetin hemen ardından onaydır."""
        others = any(seat != player for seat in state.get("ready", ()))
        # Çağrı yapıldıysa öteki oyuncunun onayı düşmüş olsa da "geliyorum" kaydedilir.
        if joins(spoken):
            return others or self._knows(state, "called", player)
        return others and agrees(spoken) and self._invited(db, scene, state, player, message_id)

    def _invited(self, db, scene, state, player, message_id=None) -> bool:
        """Başka oyuncudan duyduğu son söz onu yola çağırıyor mu? Araya giren oyuncu sözü daveti tüketir; geç gelen
        DM anlatımı ve sistem kaydı tüketmez. Yalnız oyuncunun bekleyen bir kararı varsa DM'in sorusu önce gelir."""
        from rules_room import character_name

        rows = db.execute(
            "SELECT id, author, text, request_key, channel FROM table_messages WHERE scope=? "
            "AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT 40",
            (json.dumps(scene), message_id, message_id),
        ).fetchall()
        heard = {line["id"] for line in self.store._lines(db, scene, player)}
        last = None
        for row in rows:
            if row["id"] not in heard:
                continue
            if row["author"] != "dm":
                last = row
                break
            if row["request_key"].startswith("internal-chapter:ready:"):
                return True
            if "?" in row["text"] and player in self.store.rules._checks(db, scene):
                return False  # DM ona bekleyen bir kararı soruyor
        if last is None or last["author"] == player or last["author"] not in state.get("ready", ()):
            return False
        party = self.store.rules._party(db, scene)
        names = {seat: {seat, *heard_words(character_name(party, seat)).split()} for seat in party}
        tokens = set(heard_words(last["text"]).split())
        others = (names[seat] - names.get(player, set()) for seat in party if seat not in (player, last["author"]))
        called = entity_mentions(last["text"], scene_entities(scene, False))
        people = ("guard_", "companion_", "opponent_", "rescuer_", "worker_")
        if any(tokens & other for other in others) or any(hit.id.startswith(people) for hit in called):
            return False  # soru başkasına
        place, said = self.onward(scene, state), QUOTED.sub(" ", last["text"])
        return beckons(said, self._trip_words(db, scene, state, said)) or invites(
            said,
            names.get(player, ()),
            onward=lambda phrase: bool(place) and names_place(phrase, place),
        )

    def invited(self, scene, player) -> bool:
        """Kısa "evet" şu an bu oyuncudan beklenen cevap mı?"""
        with self.store._transaction() as db:
            state = self._load(db, scene)
            waited = any(seat != player for seat in state.get("ready", ()))
            return waited and self._invited(db, scene, state, player)

    def drift(self, scene, player, message_id) -> bool:
        """Masa oyalanınca hikâye gelir: yol arkadaşı sonraki yere çağırır, bulunmamış ipucu kendini gösterir.

        Kararı kimse oyuncunun yerine vermez; yalnız bir kez beklendiği duyurulur."""
        story, _ = self.store.adventure.snapshot(scene)
        if story is None or not story.ending or opening_id(scene) not in all_books():
            return False
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            onward, there = self.onward(scene, state), state.get("there")
            if onward is None and (not there or state.get("choice")) or self.store.rules._checks(db, scene):
                return False
            audience = json.loads(
                db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
            )
            if onward is None:
                self._news(db, scene, state)  # yoldaki haber masa beklerken de ulaşır
            state["idle"] = state.get("idle", 0) + 1
            wait = beat_every(len(self.store.adventure._seated(db, scene, audience)), 0 if onward else 1)
            if state["idle"] < wait or state.get("leaving") or self.store.vision.strayed(db, scene, player):
                self._save(db, scene, state)
                return False
            state["idle"] = 0
            if onward:
                if state.get("led_to") == onward["place"]:
                    self._save(db, scene, state)
                    return False  # bir kez çağırır, ısrar etmez
                state.update(led=True, led_to=onward["place"])
                self._save(db, scene, state)
                self._say(db, scene, f"lead:{message_id}", self._lead(db, scene, state, onward))
                return True
            if state.get("turned"):
                waited = state.get("waited")
                state["waited"] = True
                self._save(db, scene, state)
                person = next(
                    (p for p in LOCALS[self.key(scene, state)] if not self.store._gone(db, scene, p.id)), None
                )
                if waited or person is None:
                    return False
                self._tell(
                    db,
                    scene,
                    state,
                    "waits",
                    f"{person.name} size dönüyor. “Artık hepimiz biliyoruz. Bundan sonrası neye karar verdiğinize bağlı.”",
                )
                return True
            clue = next((clue for clue in self.book(scene, state)["clues"] if clue["key"] not in state["clues"]), None)
            if clue is None:
                self._save(db, scene, state)
                return False
            self._found(db, scene, state, clue)
            return True

    def _lead(self, db, scene, state, onward) -> str:
        opening = opening_for(scene)
        able = self.store.adventure._able(db, scene, opening["companion"])
        if able and not state.get("there") and (line := plot_for(scene).get("lead")):
            return line
        if able:
            name = person_name(opening, opening["companion"])
            return f"{name} yolun başında duruyor. “İz oraya gidiyor: {onward['place']}. Ben yürüyorum. Geliyor musun?”"
        return f"İz burada bitmiyor; yol {onward['place']} yönüne uzanıyor."

    @staticmethod
    def sets_out(book, phrase, spoken) -> bool:
        """Söz, sonraki yere yola çıkmak mı demek?"""
        if refuses(spoken) or postpones(spoken):
            return False
        wish = re.sub(r"\b(gitmek) istiyo\w*", r"\1", phrase)  # "gitmek istiyorum" bir plan değil, yola çıkıştır
        if not GO.search(phrase) or "?" in spoken or NOT_NOW.search(wish):
            return False
        # Devrik yol sözü tek başına da onaydır. Tanınmayan sözcük varsa karar, her sözdeki gibi, yer adına kalır.
        if inverted := INVERTED.search(phrase):
            if inverted["told"]:
                return False
            if commits(spoken, _destination_words(book, heard_words(spoken).split())):
                return True
        named = re.search(rf"\b(?:{book['to']})\w*", phrase) or names_place(phrase, book)
        return bool(ONWARD.search(phrase) or JUST_GO.search(phrase) or QUIT.search(phrase) or named)

    def heads_out(self, scene, phrase, spoken) -> bool:
        """Söz bir sonraki yere mi götürüyor? Hayal gücü ekranı o sözü yola bırakır."""
        story, _ = self.store.adventure.snapshot(scene)
        if story is None or not story.ending:
            return False
        state = self.state(scene)
        if (state.get("ready") or state.get("called")) and joins(spoken):
            return True
        if onward := self.onward(scene, state):
            return self.sets_out(onward, phrase, spoken)
        return self._quits(scene, state, phrase, spoken)

    def _quits(self, scene, state, phrase, spoken) -> dict | None:
        """Karar verilmemiş yeri bırakıp gitme sözü: gidilecek yer. Ötesi yazılmadıysa None."""
        if not state.get("there") or state.get("choice"):
            return None
        key = next_book(opening_id(scene), state.get("book"))
        if key is None or "?" in spoken or NOT_NOW.search(phrase) or refuses(spoken) or postpones(spoken):
            return None
        book = all_books()[key]
        named = names_place(phrase, book) and GO.search(phrase)
        return book if named or QUIT.search(phrase) else None

    def _abandon(self, db, scene, player, message_id, phrase, spoken, state, asked):
        """Oyuncu işi yarım bırakıp gidebilir: bir kez hatırlatılır, yinelerse yol açılır."""
        if "?" in spoken or refuses(spoken) or postpones(spoken):
            return None
        going = self._quits(scene, state, phrase, spoken)
        sure = asked and (agrees(spoken, warned=True) or joins(spoken))
        if not going and not sure and not self._joins_trip(db, scene, state, player, message_id, spoken):
            return None
        hidden = self.store.whispered(db, scene, message_id)
        ready = set(state.get("ready", ())) - self._secretly_ready(state, player)
        if not asked and not ready and not self._knows(state, "called", player):
            state["leaving"] = player if hidden else True
            here = self.book(scene, state)
            text = (
                f"Adımların {here['place']} ile yolun arasında yavaşlıyor. {here['problem']} "
                "Şimdi gidersen burası sensiz sürecek. Yine de gidiyorsan söyle, yol açık."
            )
            self._notice(db, scene, state, player, f"leaving:{message_id}", text, quiet=hidden)
            return {"told": True}
        key = next_book(opening_id(scene), state.get("book"))
        # Yalnız kendisinin gördüğü uyarıya "evet" diyen, gideceğini arkadaşına söylemiş değildir.
        quiet = asked == player and not going and not joins(spoken)
        return self._travel(
            db, scene, player, message_id, phrase, spoken, state, all_books()[key], sure=True, quiet=quiet
        )

    def _own_way(self, db, scene) -> str:
        """Karar verilmeden bırakılan yerin sonu: masanın orada söylediği son kesin sözler."""
        from deeds import quote

        # Ortak özet hiçbir oyuncunun özel dinleyici yetkisini devralmaz.
        rows = [
            row
            for row in reversed(self.store._lines(db, scene, viewer=None))
            if row["author"] != "dm" and row["channel"] == "character"
        ][:12]
        people = scene_entities(scene, False, visitors=tuple(p for local in LOCALS.values() for p in local))
        did = [
            said
            for row in rows
            if resolve(row["text"], people).kind == "action"
            and not GO.search(words(row["text"]))
            and not LOOKING.search(words(row["text"]))
            and (said := quote(row["text"]))
        ][:LAST_WORDS]
        left = "Grup burada işi bağlamadan, kendi bildiğini yapıp yola çıktı."
        return f"{left} Son yaptıkları: " + ", ".join(f"“{said}”" for said in reversed(did)) + "." if did else left

    def _travel(self, db, scene, player, message_id, phrase, spoken, state, book, *, sure=False, quiet=False):
        if "?" in spoken or refuses(spoken) or postpones(spoken):
            return None
        if not sure and not self.sets_out(book, phrase, spoken):
            return None
        audience = json.loads(
            db.execute("SELECT visible_to FROM scenes WHERE scope=?", (json.dumps(scene),)).fetchone()["visible_to"]
        )
        seated = self.store.adventure._seated(db, scene, audience)
        ready = set(state.get("ready", ()))
        quiet = quiet or self.store.whispered(db, scene, message_id)
        if seated <= {player} or self._consents(db, scene, state, player, message_id, spoken, sure):
            ready.add(player)
            state.setdefault("ready_at", {})[player] = message_id
            secret = set(state.get("ready_secret", ())) - {player}
            state["ready_secret"] = sorted(secret | {player} if quiet else secret)
        state["ready"] = sorted(ready)
        if waiting := seated - ready:
            from rules_room import character_name

            # Kimin neden beklendiği söylenmez: hiç söz vermeyen, onayı düşen ve özel söyleyen aynı görünür.
            waiting |= self._secretly_ready(state, player)
            if not quiet or not state.get("called"):
                state["called"] = player if quiet else True
            party = self.store.rules._party(db, scene)
            names = ", ".join(character_name(party, seat) for seat in sorted(waiting))
            text = f"{book['place']} yolu önünüzde. Yola çıkmak için beklenen: {names}. “Geliyorum” demek yeter."
            self._notice(db, scene, state, player, f"ready:{message_id}", text, quiet=quiet)
            return {"told": True}
        self._arrive(db, scene, state, audience)
        return {"told": True}

    def _consents(self, db, scene, state, player, message_id, spoken, sure) -> bool:
        """Yol arkadaşı olan oyuncunun sözü güncel ve açık onay mı? Sonradan başka şey söylediyse değildir."""
        known = self._trip_words(db, scene, state, spoken)
        if not commits(spoken, known) and not (sure and agrees(spoken, warned=True)):
            return False
        later = db.execute(
            "SELECT text FROM table_messages WHERE scope=? AND author=? AND id>?",
            (json.dumps(scene), player, message_id),
        ).fetchall()
        said = [QUOTED.sub(" ", row["text"]) for row in later]
        return all(keeps_going(line, self._trip_words(db, scene, state, line)) for line in said)

    def _leave(self, db, scene, state):
        """Kapanan bölüm geride kalır: ne olduğu saklanır, yenisi temiz başlar."""
        choice = next((c for c in self.book(scene, state)["choices"] if c["id"] == state.get("choice")), None)
        public = self._public(scene, state, solo=_solo(db, scene))
        state["past"] = [
            *state.get("past", []),
            {
                "place": public["place"],
                "problem": public["problem"],
                "ending": self._address(db, scene, choice["text"]) if choice else self._own_way(db, scene),
                **({} if choice or state.get("turned") else {"skipped": True}),
                **({"met": public["met"]} if public["met"] else {}),
            },
        ]
        state["book"] = next_book(opening_id(scene), state.get("book"))
        self.store.rules.advance_party(db, scene, self.level({"past": state["past"]}))  # eski kayıtlar için
        state["names"] = self.store.rules.travellers(db, scene)
        for old in (
            "choice",
            "turned",
            "tries",
            "foe",
            "foe_tries",
            "back",
            "met",
            "grudge",
            "leaving",
            "idle",
            "led",
            "waited",
        ):
            state.pop(old, None)
        state["clues"] = []

    def _arrive(self, db, scene, state, audience):
        opening = opening_for(scene)
        if state.get("there"):
            back = self._spared(db, scene, state, next_book(opening_id(scene), state.get("book")))
            self._leave(db, scene, state)
            if back:
                state["back"] = back
                if self._grudge(db, scene, self.key(scene, state), back):
                    state["grudge"] = "open"
        book = self.book(scene, state)
        captive = self.store.captives.rows(db, scene).get(DEFAULT_TARGET)
        state.pop("called", None)
        state.pop("ready_at", None)
        state.pop("ready_secret", None)
        state.pop("vision", None)  # açılışın köşeleri geride kaldı
        state.update(there=True, clues=state.get("clues", []), ready=[])
        for person in LOCALS[self.key(scene, state)]:
            db.execute(
                """INSERT INTO combat_targets(scope,target_id,hp,armor_class,checkpoint_hp) VALUES (?,?,?,?,?)
                ON CONFLICT(scope,target_id) DO NOTHING""",
                (json.dumps(scene), person.id, *local_stats(person.id), local_stats(person.id)[0]),
            )
        self._save(db, scene, state)
        text = book["arrival"]
        if captive and captive["bound"]:
            name = person_name(opening, DEFAULT_TARGET)
            text += f" Aranızda, elleri bağlı yürüyen {name} başını öne eğiyor; gözünü yerden kaldırmıyor."
        self._say(db, scene, self._line(state, "arrival"), self._address(db, scene, text))
        minutes = book.get("travel", TRAVEL_MINUTES)
        for step in range(0, minutes, TRAVEL_STEP):  # dünya saati tek seferde en çok bu kadar ilerler
            part = f":{state['book']}:{step}" if state.get("book") else ""
            self.store.world.advance(
                scene, "chapter:" + json.dumps(scene) + part, min(TRAVEL_STEP, minutes - step), database=db
            )
        if minutes >= NIGHT:
            self.store.rules.rest_on_the_road(db, scene)
        self._remember(
            db, scene, self._line(state, "arrival"), f"Grup {book['place']} yerine vardı. {book['problem']}", audience
        )
        self._news(db, scene, state)
        self._turned(db, scene, state)

    def claims(self, scene, spoken, text, kind) -> bool:
        """Söz bir ipucuna ya da karara mı değiyor? Hayal gücü ekranı o sözü bölüme bırakır."""
        with self.store._transaction() as db:
            state = self._load(db, scene)
            return not state.get("choice") and bool(self._reads(db, scene, heard_words(spoken), text, kind, state))

    def calls_back(self, scene, spoken, text, kind) -> bool:
        """Söz bölümün kararı ya da buradaki birinin bildiği mi? Yoldan sapan oyuncu bunun için geri döner."""
        with self.store._transaction() as db:
            state = self._load(db, scene)
            if state.get("choice"):
                return False
            what, found = self._reads(db, scene, heard_words(spoken), text, kind, state, away=True) or (None, None)
            people = LOCALS[self.key(scene, state)]
            return what == "choice" or what == "clue" and any(self._names(found, person) for person in people)

    def _reads(self, db, scene, phrase, text, kind, state, away=False):
        """Sözün karşılığı: ("choice", karar), ("clue", ipucu) ya da None. ``away``: sorulan kişi uzakta olabilir."""
        book = self.book(scene, state)
        firm = kind != "question" and "?" not in text and not NOT_NOW.search(ORDERED.sub("", phrase))
        if (
            state.get("turned")
            and firm
            and kind != "planning"
            and not REFUSAL.search(phrase)
            and not LYING.search(phrase)
        ):
            choice = next((c for c in book["choices"] if re.search(rf"\b(?:{c['stems']})", heard_words(text))), None)
            if choice:
                return "choice", choice
        locals_ = {person.id: person for person in LOCALS[self.key(scene, state)]}
        out = self.store._visible_deaths(db, scene, None) if away else self.store._out(db, scene)
        gone = out & set(locals_)
        # "Çancı, çan neden çalmıyor?": soru eşyaya değil, seslenilen kişiyedir.
        told = resolve(text, tuple(locals_.values()))
        to = told.target_id if told.kind in {"npc_speech", "question"} else None
        clues = sorted(book["clues"], key=lambda clue: not (to and self._names(clue, locals_[to])))
        for clue in clues:
            if clue["key"] in state["clues"] or not re.search(rf"\b(?:{clue['stems']})\b", phrase):
                continue
            person = next((p for p in locals_.values() if self._names(clue, p)), None)
            asking = "?" in text or PROBE.search(phrase) or THREAT.search(phrase)
            if person and (person.id in gone or SMALL_TALK.search(phrase) or not asking):
                continue
            if person is None and not LOOKING.search(phrase) and "?" not in text:
                continue
            return "clue", clue
        return None

    def _investigate(self, db, scene, player, phrase, text, kind, state):
        found = self._reads(db, scene, phrase, text, kind, state)
        if found is None:
            return self._plead(db, scene, player, phrase, text, state)
        what, item = found
        foe = self._rival(db, scene, state) if what == "choice" else None
        if foe and item["id"] in foe["against"]:
            if state.get("foe") == "barred":
                return {"fight": foe["id"]}
            state["foe"] = "barred"
            self._tell(db, scene, state, "foe:bars", foe["bars"])
            return {"told": True}
        if what == "choice":
            state["choice"] = item["id"]
            ending = self._address(db, scene, self._ending(scene, state, item))
            self._say(db, scene, self._line(state, "choice"), ending)
            self.store.rules.advance_party(db, scene, self.level(state))
            title = self.book(scene, state)["title"]
            self._remember(db, scene, self._line(state, "choice"), f"{title} böyle kapandı: {ending}")
            return {"told": True}
        if self.store.vision.strayed(db, scene, player):
            return None  # dışarıdaki oyuncu buradaki rafı okuyamaz
        if item["skill"] is None:
            self._found(db, scene, state, item)
            return {"told": True}
        skill = item["skill"]
        person = any(self._names(item, local) for local in LOCALS[self.key(scene, state)])
        if person and skill == "persuasion" and THREAT.search(phrase):
            skill = "intimidation"
        tries = state.get("tries", {}).get(item["key"], 0)
        frame = {"topic": "clue:" + item["key"], "dc": CLUE_DC - 2 * min(tries, 3), "advantage": False}
        return {"check": [skill, frame]}

    # --- silahlı rakip --------------------------------------------------------------------------
    def _lost(self, db, scene, state):
        """Dövüş, rakip ayaktayken bittiyse istediğini almıştır; yolu açar ve gider. Geri çekilen masa sayılmaz."""
        foe = self._rival(db, scene, state) if state.get("there") else None
        fight = self.store.rules._load(db, scene) if foe else None
        if not fight or not fight["ended"] or fight.get("foe") != foe["id"] or fight.get("retreated"):
            return
        state["foe"] = "won"
        self._tell(db, scene, state, "foe:wins", foe["wins"])

    def _reconcile(self, db, scene, player, phrase, text, state):
        """Hesap sormaya dönen eski rakibi yatıştırmak: bir kez denenir."""
        back = self.returned(db, scene, state)
        if not back or state.get("grudge") != "open" or self.store.vision.strayed(db, scene, player):
            return None
        people = scene_entities(scene, False, visitors=tuple(p for people in LOCALS.values() for p in people))
        named = {entity.id for entity in entity_mentions(text, people)} & {back["id"], *self._foes(scene, state)}
        if named != {back["id"]} or not (REMIND.search(phrase) or PLEA.search(phrase) or THREAT.search(phrase)):
            return None
        gentle = REMIND.search(phrase) or PLEA.search(phrase)
        frame = {"topic": "back:" + back["id"], "dc": PLEA_DC, "advantage": False}
        return {"check": ["persuasion" if gentle else "intimidation", frame]}

    def _foes(self, scene, state) -> set:
        return {foe["id"]} if (foe := self.book(scene, state).get("foe")) else set()

    def reconciled(self, scene, topic, success) -> dict:
        """Yatıştırma kontrolünün sonucu: tutarsa masaya karşı konuşmaz, yanına da geçmez."""
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            back = self.returned(db, scene, state)
            if not back or back["id"] != topic.partition(":")[2] or state.get("grudge") != "open":
                return {}
            solo = _solo(db, scene)
            state["grudge"] = "settled" if success else "hard"
            self._save(db, scene, state)
        name = self._name(scene, back["id"])
        if success:
            if solo:
                return {"sonuc": f"{name} gözlerini kaçırıyor. Artık sana karşı konuşmayacak, yanında da durmayacak."}
            return {"sonuc": f"{name} gözlerini kaçırıyor. Artık size karşı konuşmayacak, yanınızda da durmayacak."}
        return {"sonuc": f"{name} başını iki yana sallıyor. Kararını yolda vermiş."}

    def _plead(self, db, scene, player, phrase, text, state):
        """Rakibi vazgeçirmeye çalışan söz: masanın öğrendiği her şey işe yarar, iki ret son sözdür."""
        if calmed := self._reconcile(db, scene, player, phrase, text, state):
            return calmed
        foe = self._rival(db, scene, state)
        tries = state.get("foe_tries", 0)
        if not foe or tries >= PLEAS or self.store.vision.strayed(db, scene, player):
            return None
        if not (PLEA.search(phrase) or THREAT.search(phrase)):
            return None
        person = next(p for p in LOCALS[self.key(scene, state)] if p.id == foe["id"])
        named = re.search(rf"\b(?:{'|'.join(words(name) for name in (person.name, *person.aliases))})", phrase)
        others = [p for p in LOCALS[self.key(scene, state)] if p.id != foe["id"]]
        if not named and (
            state.get("foe") != "barred"
            or any(re.search(rf"\b{words(name)}", phrase) for p in others for name in (p.name, *p.aliases))
        ):
            return None
        harsh = GRIM.search(phrase) or THREAT.search(phrase) and not PLEA.search(phrase)
        skill = "intimidation" if harsh else "persuasion"
        known = len(state["clues"]) == len(self.book(scene, state)["clues"])
        # Bağışlanan rakip ayaktaysa sözü tartılır: iyi döndüyse masadan yana, kötü döndüyse masaya karşı.
        grudge = state.get("grudge") if self.returned(db, scene, state) else "settled"
        frame = {
            "topic": "foe:" + foe["id"],
            "dc": PLEA_DC,
            "advantage": known or not grudge,
            "disadvantage": grudge in {"open", "hard"},
        }
        return {"check": [skill, frame]}

    def stands_down(self, db, scene, npc) -> bool:
        """Dövüşte canı bağışlanan silahlı rakip istediğinden vazgeçer ve gider. Başka biriyse False."""
        state = self._load(db, scene)
        foe = self._rival(db, scene, state) if state.get("there") else None
        if not foe or foe["id"] != npc:
            return False
        state["foe"] = "yielded"
        self._tell(db, scene, state, "foe:yields", foe["yields"])
        self._save(db, scene, state)
        return True

    def answer(self, scene, topic, success) -> dict:
        """Rakibi vazgeçirme kontrolünün sonucu."""
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            foe = self._rival(db, scene, state)
            if foe is None or foe["id"] != topic.partition(":")[2]:
                return {}
            if success:
                state["foe"] = "yielded"
                self._tell(db, scene, state, "foe:yields", foe["yields"])
                return {"told": True}
            state["foe_tries"] = state.get("foe_tries", 0) + 1
            self._save(db, scene, state)
        return {"sonuc": foe["refuses"]}

    @staticmethod
    def _names(clue, person):
        return bool(re.search(rf"\b(?:{clue['stems']})", words(person.name))) or person.id.endswith(clue["key"])

    # --- ipuçları -----------------------------------------------------------------------------
    def _found(self, db, scene, state, clue):
        """İpucu yazılı metniyle masaya işlenir; yeterince ipucu varsa düğüm çözülür."""
        state["clues"] = [*state["clues"], clue["key"]]
        self._tell(db, scene, state, "clue:" + clue["key"], clue["text"])
        self._comes_back(db, scene, state)
        self._news(db, scene, state)
        self._turned(db, scene, state)
        self._save(db, scene, state)

    def _tell(self, db, scene, state, key, text):
        """Yerin içinde öğrenilen: dışarı çıkmış oyuncu onu duymaz, arkadaşından öğrenir."""
        if key != "turn":  # turn, karakter adları yerleştirilmeden önce uyarlanır.
            text = self._address(db, scene, text)
        key = self._line(state, key)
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
        word = self.book(scene, state)["word"]
        self._save(db, scene, state)
        if self.store._gone(db, scene, word["by"]) or self.store.deeds.travels(db, scene) is None:
            return
        state["deeds"] = self._load(db, scene)["deeds"]
        self._say(db, scene, "word", word["text"])
        locals_ = tuple(person.id for person in LOCALS[self.key(scene, state)])
        person = stranded_for(scene)
        told = f"Haber buraya ulaştı: gruptan biri {person['who']} için söz vermişti, o kişi kurtarılmadı."
        self._remember(db, scene, "word", told, known_by=locals_)

    def _turned(self, db, scene, state):
        if state.get("there") and not state.get("turned") and len(state["clues"]) >= ENOUGH:
            state["turned"] = True
            text = self.book(scene, state, solo=_solo(db, scene))["turn"]
            self._tell(db, scene, state, "turn", text)
            if foe := self.book(scene, state).get("foe"):
                self._tell(db, scene, state, "foe:enters", foe["enters"])
                back = self.returned(db, scene, state)
                if back and state.get("grudge") != "settled":
                    self._tell(db, scene, state, "back:stands", back["stands"])
        self._save(db, scene, state)

    def learn(self, db, scene, key):
        """İpucu başka yoldan öğrenildi (esirin sorgusu); metni orada söylendi, burada yalnız sayılır."""
        state = self._load(db, scene)
        if state.get("book"):
            return  # esirin bildiği geride kalan yere aitti
        if key not in state.get("clues", ()):
            state["clues"] = [*state.get("clues", []), key]
            self._turned(db, scene, state)

    def settle(self, scene, topic, success) -> dict:
        """İpucu kontrolünün sonucu. Başarıda yazılı metin işlenir (``told``); tutmazsa sonraki deneme kolaylaşır."""
        key = topic.partition(":")[2]
        with self.store._transaction(write=True) as db:
            state = self._load(db, scene)
            clue = next((clue for clue in self.book(scene, state)["clues"] if clue["key"] == key), None)
            if clue is None:
                return {}  # zar atılırken masa yola çıkmış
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
