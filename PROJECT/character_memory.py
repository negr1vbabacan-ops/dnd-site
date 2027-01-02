"""Karakter geçmişi paketi ve kalıcı karar hafızası (DX10, DX11, DENEYIM-TASARIMI §4-§5).

İki ayrı sözleşme tek modülde durur, çünkü ikisi de aynı görünürlük kuralına bağlıdır:

* **Geçmiş paketi** (``backstory``): kanca, sır, NPC bağı ve 4 dilimli kişisel saat
  her koltuk için bir satırdır. Kanca, sır ve NPC bağı yalnız sahibine ve DM'e görünür;
  kişisel saatin yalnız adı ve dolu dilim sayısı sahibine görünür, nedeni DM'de kalır.
  Oyuncu bağları (``player_bonds``) iki karakter arasındadır ve masaya açıktır (P3).
* **Karar kaydı** (``decisions``): kesinleşmiş her önemli karar kaynaklı bir satırdır.
  Kaynaksız karar reddedilir; kaynak, aynı sahnenin mutasyon günlüğünde ya da masa
  mesajlarında gerçekten bulunan bir kayıttır. Böylece model hafızaya yazar olamaz
  (K52, MEMORY_ENGINE "model hafıza yazarı değildir").

NPC'ler yalnız tanık oldukları ya da haber olarak duydukları kararı bilir. Oturum
başına en fazla 2 karar geri döner (vade, §5.4).

Bu modül oda/lobi koduna dokunmaz; ``GameStore`` şemayı göç eder, ``dm_turn`` DM
bağlamını buradan okur.
"""

import json
import re
from contextlib import nullcontext
from time import time_ns

from backstory import ANSWERS, touch
from reflex import words
from story_excerpt import excerpt, public_part, stems

KINDS = frozenset({"söz", "kurtarma", "bırakma", "öldürme", "bağışlama", "ihanet", "sadakat", "borç", "ifşa", "taraf"})
NPC_BOND_KINDS = ("borçlu", "korkuyor", "seviyor", "yalan_söylüyor", "bağlı")
BOND_QUESTIONS = (
    "Bana bir kez hayatımı borçlusun. Neydi?",
    "Senin hakkında bildiğim ve kimseye söylemediğim bir şey var. Ne kadar tehlikeli?",
    "Aynı borç defterinde adlarımız yan yana. Kime?",
    "Seninle bir kez kavga ettik. Kim haklıydı?",
)
CLOCK_SIZE = 4
#: CHARACTER_CREATION §13: aynı kırılganlık tekrar tekrar sömürülmez.
SECRET_PRESSURE_LIMIT = 2
MAX_CALLBACKS = 2
#: Her oyuncunun kararı bu kadar oturum içinde en az bir kez dönmeli.
FAIRNESS_WINDOW = 3
DEFAULT_DUE = {1: 1, 2: 2, 3: 3}
#: DX15/LB31: "Kancanın peşine düşmek" zorluğu (d20). Oyuncuya gösterilmez (K31).
PURSUE_DC = 11
NPC_RECALL_LIMIT = 3

REFERENCE = re.compile(r"[a-z0-9][a-z0-9_.:-]{0,95}\Z")
SOURCE = re.compile(r"(mutation|message):([1-9][0-9]{0,11})\Z")
VISIBILITY = re.compile(r"(party|dm|seat:[a-z0-9][a-z0-9_.-]{0,40})\Z")

SCHEMA = """
CREATE TABLE IF NOT EXISTS character_backstories (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    hook TEXT,
    secret TEXT,
    npc_bond_npc TEXT,
    npc_bond_kind TEXT,
    npc_bond_text TEXT,
    clock_name TEXT,
    clock_detail TEXT,
    clock_filled INTEGER NOT NULL DEFAULT 0 CHECK (clock_filled BETWEEN 0 AND 4),
    secret_pressure_used INTEGER NOT NULL DEFAULT 0 CHECK (secret_pressure_used BETWEEN 0 AND 2),
    secret_revealed INTEGER NOT NULL DEFAULT 0 CHECK (secret_revealed IN (0, 1)),
    version INTEGER NOT NULL DEFAULT 1,
    updated_ns INTEGER NOT NULL,
    PRIMARY KEY (world_id, campaign_id, seat)
);
CREATE TABLE IF NOT EXISTS player_bonds (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    asker TEXT NOT NULL,
    answerer TEXT NOT NULL,
    question INTEGER NOT NULL CHECK (question BETWEEN 0 AND 3),
    answer TEXT NOT NULL,
    created_ns INTEGER NOT NULL,
    PRIMARY KEY (world_id, campaign_id, asker, answerer),
    CHECK (asker <> answerer)
);
CREATE TABLE IF NOT EXISTS campaign_sessions (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    opened_ns INTEGER NOT NULL,
    PRIMARY KEY (world_id, campaign_id, session_id),
    UNIQUE (world_id, campaign_id, ordinal)
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    session_ordinal INTEGER NOT NULL,
    scene_id TEXT NOT NULL,
    game_day INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL,
    actor_seats TEXT NOT NULL,
    target_ref TEXT,
    summary TEXT NOT NULL,
    witnesses TEXT NOT NULL,
    visibility TEXT NOT NULL,
    weight INTEGER NOT NULL CHECK (weight BETWEEN 1 AND 3),
    due INTEGER,
    callback_used TEXT,
    status TEXT NOT NULL DEFAULT 'final' CHECK (status IN ('pending', 'final')),
    source_mutation_id TEXT NOT NULL,
    created_ns INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    UNIQUE (world_id, campaign_id, source_mutation_id, kind)
);
-- AI DM'li masada oturum sonu clock ilerlemesi: oturum başına koltuk başına bir kez.
CREATE TABLE IF NOT EXISTS clock_session_ticks (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    filled INTEGER NOT NULL,
    created_ns INTEGER NOT NULL,
    PRIMARY KEY (world_id, campaign_id, session_id, seat)
);
-- LB29: koltuktan ayrılan karakterin emekli kimliği (koltuk.rN). Kararlar ve hafıza
-- koltuğa değil karaktere aittir; koltuğa gelen yeni kişi eskisinin kaydını devralmaz.
CREATE TABLE IF NOT EXISTS character_retirements (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    generation INTEGER NOT NULL,
    alias TEXT NOT NULL,
    created_ns INTEGER NOT NULL,
    PRIMARY KEY (world_id, campaign_id, seat, generation)
);
-- DX15/LB31: oturum arası etkinliği; oturum başına koltuk başına bir seçim.
CREATE TABLE IF NOT EXISTS downtime_choices (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    seat TEXT NOT NULL,
    activity TEXT NOT NULL,
    roll INTEGER NOT NULL,
    success INTEGER NOT NULL CHECK (success IN (0, 1)),
    filled INTEGER,
    created_ns INTEGER NOT NULL,
    PRIMARY KEY (world_id, campaign_id, session_id, seat)
);
CREATE INDEX IF NOT EXISTS decisions_due
    ON decisions(world_id, campaign_id, due) WHERE callback_used IS NULL AND status = 'final';
CREATE TABLE IF NOT EXISTS decision_hearsay (
    decision_id INTEGER NOT NULL REFERENCES decisions(id),
    npc TEXT NOT NULL,
    carrier TEXT NOT NULL,
    learned_ns INTEGER NOT NULL,
    PRIMARY KEY (decision_id, npc)
);
CREATE TABLE IF NOT EXISTS decision_callbacks (
    world_id TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    session_ordinal INTEGER NOT NULL,
    -- 0 = "bu oturum için seçim yapıldı, aday yok" işareti; bu yüzden yabancı anahtar değil.
    decision_id INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0 CHECK (used IN (0, 1)),
    PRIMARY KEY (world_id, campaign_id, session_ordinal, decision_id)
);
"""


def migrate(db, *, script_runner=None):
    """Idempotent göç. Eski veritabanında tabloları açar, mevcut satırlara dokunmaz.

    ``script_runner`` açık bir işlemi kapatmadan çalıştırmak için (``schema.py``);
    verilmezse ``executescript`` kullanılır."""
    if script_runner is None:
        db.executescript(SCHEMA)
    else:
        script_runner(db, SCHEMA)
    # LB30: emekli karakterin adı (ad sütunu sonradan eklendi).
    columns = {row[1] for row in db.execute("PRAGMA table_info(character_retirements)")}
    if "name" not in columns:
        db.execute("ALTER TABLE character_retirements ADD COLUMN name TEXT")
    # LB32: oturum arası sonucunun oyuncuya gösterilen cümlesi ve DM açılışında anlatıldı mı.
    columns = {row[1] for row in db.execute("PRAGMA table_info(downtime_choices)")}
    if "detail" not in columns:
        db.execute("ALTER TABLE downtime_choices ADD COLUMN detail TEXT")
    if "narrated" not in columns:
        db.execute("ALTER TABLE downtime_choices ADD COLUMN narrated INTEGER NOT NULL DEFAULT 0")
    # LB33–LB35: uzun karakter hikâyesi, kişilik notları ve serbest NPC bağı (ad + görev).
    columns = {row[1] for row in db.execute("PRAGMA table_info(character_backstories)")}
    for column in ("npc_bond_name", "npc_bond_quest", "story", "traits"):
        if column not in columns:
            db.execute(f"ALTER TABLE character_backstories ADD COLUMN {column} TEXT")


def _text(value, limit, *, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.isprintable() or not 1 <= len(value.strip()) <= limit:
        raise ValueError("Metin geçersiz.")
    return value.strip()


#: LB33: uzun hikâye ve kişilik notları. Hikâye çok satırlıdır; kontrol karakteri taşımaz.
STORY_LIMIT = 6000
#: Karakterin masa açılırken kendi ağzından söylediği tanıtım (``selves.py``); hikâyenin ilk cümleleri sayılır.
INTRODUCTION, INTRODUCTION_LIMIT = "introduction", 600
TRAIT_FIELDS = {"look": 300, "personality": 300, "ideal": 200, "flaw": 200, **dict.fromkeys(ANSWERS, 200)}
#: DM bağlamına giren hikâye parçası (story_excerpt): her turda tam metin göndermek gereksiz token harcar.
STORY_CONTEXT_LIMIT = 900


def _story(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Hikâye metni geçersiz.")
    lines = ["".join(ch for ch in line if ch.isprintable()).rstrip() for line in value.replace("\r", "").split("\n")]
    text = "\n".join(lines).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) > STORY_LIMIT:
        raise ValueError(f"Hikâye en çok {STORY_LIMIT} karakter olabilir.")
    return text


def _traits(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - set(TRAIT_FIELDS):
        raise ValueError("Kişilik notları geçersiz.")
    clean = {}
    for key, limit in TRAIT_FIELDS.items():
        text = " ".join(str(value.get(key) or "").split())
        if len(text) > limit:
            raise ValueError("Kişilik notu çok uzun.")
        if text:
            clean[key] = text
    return clean


def _ref(value):
    if not isinstance(value, str) or not REFERENCE.fullmatch(value):
        raise ValueError("Geçersiz kimlik.")
    return value


def _visible(visibility, viewers):
    """Görünürlük kuralı: party herkese, seat:X yalnız X'e, dm hiçbir oyuncuya."""
    if visibility == "party":
        return True
    if visibility.startswith("seat:"):
        return bool(viewers) and all(viewer == visibility[5:] for viewer in viewers)
    return False


#: Oyuncunun kendi "kimse bilmesin" işareti. "Gizli haritayı arıyorum" böyle bir işaret değildir.
_HELD_BACK = re.compile(
    r"\b(?:kimse(?:ye|nin)? (?:\w+ )?(?:bil|duy|ogren|soyl|anlat|haber)\w*|bilen yok|haberi yok|aramizda kalsin)\b"
)


def _unsecret(text, secret):
    """Sırrın kopyasını taşıyan cümleler atılmış metin; kalan yoksa None. Sıradan "gizli" ya da "casus" sözü hook'u silmez."""
    if not text:
        return None
    whole, theme, kept = f" {words(secret)} ", stems(secret), []
    for part in re.split(r"(?<=[.!?…])\s+|\n+", re.sub(r"\[[^\]]*(?:\]|$)", " ", text)):
        shared = stems(part) & theme
        copied = whole.strip() and whole in f" {words(part)} " or theme and len(shared) >= min(2, len(theme))
        if words(part) and not copied and not _HELD_BACK.search(words(part)):
            kept.append(part.strip())
    return " ".join(kept) or None


class CharacterMemory:
    def __init__(self, transaction):
        self._transaction = transaction

    def _db(self, database, *, write=False):
        return nullcontext(database) if database is not None else self._transaction(write=write)

    # ------------------------------------------------------------------ geçmiş paketi
    def save_backstory(self, scene, seat, *, hook=None, secret=None, npc_bond=None, story=None, traits=None):
        """Oyuncu kendi paketini yazar. ``npc_bond`` = (kişi kimliği, ilişki, tek cümle[, ad, görev]).

        İlişki (``kind``) artık serbest metindir (LB34); eski beş tür de geçerlidir.
        ``story`` / ``traits`` None ise mevcut değer korunur, boş metin siler.
        """
        _ref(seat)
        hook = _text(hook, 240, optional=True)
        secret = _text(secret, 240, optional=True)
        story = _story(story)
        traits = _traits(traits)
        bond = (None, None, None, None, None)
        if npc_bond is not None:
            npc, kind, text, *extra = npc_bond
            name, quest = (list(extra) + [None, None])[:2]
            kind = _text(kind, 40)
            bond = (
                _ref(npc),
                kind,
                _text(text, 240),
                _text(name, 40, optional=True) if name else None,
                _text(quest, 240, optional=True) if quest else None,
            )
        with self._transaction(write=True) as db:
            row = db.execute(
                "SELECT secret_revealed, secret, traits FROM character_backstories "
                "WHERE world_id=? AND campaign_id=? AND seat=?",
                (scene.world_id, scene.campaign_id, seat),
            ).fetchone()
            if row and row["secret_revealed"] and secret != row["secret"]:
                raise ValueError("Masada açılmış sır değiştirilemez.")
            if traits is not None and row and (told := self._traits(row).get(INTRODUCTION)):
                traits[INTRODUCTION] = told
            db.execute(
                """
                INSERT INTO character_backstories(world_id, campaign_id, seat, hook, secret,
                    npc_bond_npc, npc_bond_kind, npc_bond_text, npc_bond_name, npc_bond_quest,
                    story, traits, updated_ns)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(world_id, campaign_id, seat) DO UPDATE SET
                    hook=excluded.hook, secret=excluded.secret, npc_bond_npc=excluded.npc_bond_npc,
                    npc_bond_kind=excluded.npc_bond_kind, npc_bond_text=excluded.npc_bond_text,
                    npc_bond_name=excluded.npc_bond_name, npc_bond_quest=excluded.npc_bond_quest,
                    story=COALESCE(excluded.story, character_backstories.story),
                    traits=COALESCE(excluded.traits, character_backstories.traits),
                    updated_ns=excluded.updated_ns, version=version+1
            """,
                (
                    scene.world_id,
                    scene.campaign_id,
                    seat,
                    hook,
                    secret,
                    *bond,
                    story,
                    json.dumps(traits, ensure_ascii=False) if traits is not None else None,
                    time_ns(),
                ),
            )

    def introduce(self, db, scene, seat, text):
        """Oyuncunun masaya kendini tanıtırken söyledikleri; paketinin geri kalanına dokunmaz."""
        row = self._backstory_row(db, scene, seat)
        traits = json.dumps({**(self._traits(row) if row else {}), INTRODUCTION: text}, ensure_ascii=False)
        db.execute(
            """INSERT INTO character_backstories(world_id, campaign_id, seat, traits, updated_ns) VALUES (?,?,?,?,?)
            ON CONFLICT(world_id, campaign_id, seat) DO UPDATE SET
                traits=excluded.traits, updated_ns=excluded.updated_ns, version=version+1""",
            (scene.world_id, scene.campaign_id, seat, traits, time_ns()),
        )

    def manage_clock(self, scene, actor, seat, op, *, name=None, detail=None):
        """Kişisel saati yalnız DM kurar ve ilerletir (§4.5): set, tick, intervene, clear."""
        if actor != "dm":
            raise PermissionError("Kişisel saati yalnız DM yönetir.")
        with self._transaction(write=True) as db:
            row = self._backstory_row(db, scene, seat)
            if row is None:
                raise ValueError("Önce karakter geçmişi yazılmalı.")
            if op == "set":
                db.execute(
                    """UPDATE character_backstories SET clock_name=?, clock_detail=?, clock_filled=0,
                              version=version+1, updated_ns=? WHERE world_id=? AND campaign_id=? AND seat=?""",
                    (
                        _text(name, 60),
                        _text(detail, 240, optional=True),
                        time_ns(),
                        scene.world_id,
                        scene.campaign_id,
                        seat,
                    ),
                )
                return 0
            if op == "clear":
                # The hook was resolved or dropped: the clock leaves the table entirely.
                db.execute(
                    """UPDATE character_backstories SET clock_name=NULL, clock_detail=NULL, clock_filled=0,
                              version=version+1, updated_ns=? WHERE world_id=? AND campaign_id=? AND seat=?""",
                    (time_ns(), scene.world_id, scene.campaign_id, seat),
                )
                return None
            if op not in ("tick", "intervene") or row["clock_name"] is None:
                raise ValueError("Saat işlemi uygulanamadı.")
            filled = min(CLOCK_SIZE, max(0, row["clock_filled"] + (1 if op == "tick" else -1)))
            db.execute(
                """UPDATE character_backstories SET clock_filled=?, version=version+1, updated_ns=?
                          WHERE world_id=? AND campaign_id=? AND seat=?""",
                (filled, time_ns(), scene.world_id, scene.campaign_id, seat),
            )
            return filled

    def session_end_tick(self, scene, seats):
        """Oturum sonu kuralı (LB24): masadaki her kişisel clock 1 dilim ilerler.

        Oturum başına bir kez (idempotent): aynı oturumu kapatan ikinci çağrı, o
        sırada kim bağlanmış olursa olsun, hiçbir şey yapmaz. Dolu clock taşmaz. ``{koltuk: yeni dolu}`` döner.
        """
        ticked = {}
        with self._transaction(write=True) as db:
            # One settlement per session (LB26): the seats connected at the ending are
            # the ones that tick; somebody reconnecting later the same session does not.
            # "*" is the session marker row (never a seat id: REFERENCE forbids "*").
            settled = db.execute(
                "INSERT OR IGNORE INTO clock_session_ticks VALUES (?,?,?,'*',0,?)", (*scene[:3], time_ns())
            ).rowcount
            if not settled:
                return ticked
            for seat in sorted(set(seats)):
                _ref(seat)
                row = self._backstory_row(db, scene, seat)
                if row is None or row["clock_name"] is None:
                    continue
                filled = min(CLOCK_SIZE, row["clock_filled"] + 1)
                inserted = db.execute(
                    "INSERT OR IGNORE INTO clock_session_ticks VALUES (?,?,?,?,?,?)",
                    (*scene[:3], seat, filled, time_ns()),
                ).rowcount
                if not inserted:
                    continue
                db.execute(
                    """UPDATE character_backstories SET clock_filled=?, version=version+1, updated_ns=?
                              WHERE world_id=? AND campaign_id=? AND seat=?""",
                    (filled, time_ns(), scene.world_id, scene.campaign_id, seat),
                )
                ticked[seat] = filled
        return ticked

    def pursue_hook(self, scene, seat, roll):
        """DX15 "Kancanın peşine düşmek" (LB31): oturum arasında oyuncu kendi clock'unu
        1 dilim geri almayı dener. Zorluk sabittir ve gösterilmez (K31): ``roll`` ≥
        :data:`PURSUE_DC` başarıdır. Başarısızlık cezasızdır. Oturum başına koltuk başına
        bir seçim; ikinci deneme reddedilir. ``{success, filled}`` döner."""
        _ref(seat)
        with self._transaction(write=True) as db:
            row = self._backstory_row(db, scene, seat)
            if row is None or row["clock_name"] is None:
                raise ValueError("Peşine düşecek bir clock'un yok.")
            if row["clock_filled"] <= 0:
                raise ValueError("Clock'un zaten boş; geri alınacak dilim yok.")
            success = roll >= PURSUE_DC
            filled = row["clock_filled"] - 1 if success else row["clock_filled"]
            inserted = db.execute(
                "INSERT OR IGNORE INTO downtime_choices(world_id, campaign_id, session_id, "
                "seat, activity, roll, success, filled, created_ns, detail) "
                "VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    *scene[:3],
                    seat,
                    "pursue_hook",
                    int(roll),
                    int(success),
                    filled,
                    time_ns(),
                    "Hook'unun peşine düştün: iz tazelendi, clock'undan bir dilim geri aldın."
                    if success
                    else "Hook'unun peşine düştün ama iz soğuktu. Clock'un olduğu yerde kaldı.",
                ),
            ).rowcount
            if not inserted:
                raise ValueError("Bu oturum arasında etkinliğini zaten seçtin.")
            if success:
                db.execute(
                    """UPDATE character_backstories SET clock_filled=?, version=version+1, updated_ns=?
                              WHERE world_id=? AND campaign_id=? AND seat=?""",
                    (filled, time_ns(), scene.world_id, scene.campaign_id, seat),
                )
        return {"success": success, "filled": filled}

    def downtime(self, scene, seat):
        """Bu oturum arasında koltuğun seçimi (yalnız sahibine gösterilir), ya da None."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT activity, success, filled, detail FROM downtime_choices WHERE world_id=? "
                "AND campaign_id=? AND session_id=? AND seat=?",
                (*scene[:3], seat),
            ).fetchone()
        return (
            dict(activity=row["activity"], success=bool(row["success"]), filled=row["filled"], detail=row["detail"])
            if row
            else None
        )

    def claim_downtime(self, scene, seat, activity, roll, success, detail):
        """Oturum başına koltuk başına tek seçim (LB32). İkinci seçim ValueError."""
        _ref(seat)
        with self._transaction(write=True) as db:
            inserted = db.execute(
                "INSERT OR IGNORE INTO downtime_choices(world_id, campaign_id, session_id, "
                "seat, activity, roll, success, filled, created_ns, detail) "
                "VALUES (?,?,?,?,?,?,?,NULL,?,?)",
                (*scene[:3], seat, activity, int(roll), int(success), time_ns(), detail),
            ).rowcount
        if not inserted:
            raise ValueError("Bu oturum arasında etkinliğini zaten seçtin.")

    def use_secret_pressure(self, scene, actor, seat):
        """DM sırrı kampanya boyunca en fazla 2 kez baskı unsuru yapar."""
        if actor != "dm":
            raise PermissionError
        with self._transaction(write=True) as db:
            changed = db.execute(
                """UPDATE character_backstories SET secret_pressure_used=secret_pressure_used+1
                WHERE world_id=? AND campaign_id=? AND seat=? AND secret IS NOT NULL
                  AND secret_pressure_used < ?""",
                (scene.world_id, scene.campaign_id, seat, SECRET_PRESSURE_LIMIT),
            ).rowcount
            if changed != 1:
                raise ValueError("Sır baskı hakkı kalmadı.")

    def add_player_bond(self, scene, asker, answerer, question, answer):
        """Session 0 bağ turu: soran sorar, cevaplayan yazar. Masaya açıktır (P3)."""
        if _ref(asker) == _ref(answerer):
            raise ValueError("Bağ iki farklı karakter arasında kurulur.")
        if type(question) is not int or not 0 <= question < len(BOND_QUESTIONS):
            raise ValueError("Geçersiz bağ sorusu.")
        with self._transaction(write=True) as db:
            db.execute(
                """INSERT INTO player_bonds VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(world_id, campaign_id, asker, answerer) DO UPDATE SET
                question=excluded.question, answer=excluded.answer""",
                (scene.world_id, scene.campaign_id, asker, answerer, question, _text(answer, 240), time_ns()),
            )

    def forget_backstory(self, scene, seat):
        """Koltuk yeni birine verildiğinde eski sahibinin paketi ve bağları silinir.

        Karar kaydı kalır: kampanyada olmuş şey olmuştur (DX11). Ama yalnız o koltuğa
        özel (``seat:X``) kararlar DM'e özel olur (LB28): koltuğa gelen yeni kişi,
        NPC'lerin eski sahibin özel kararını hatırlamasıyla karşılaşmaz. ``dm``
        kararlar NPC hatırlamasına ve geri dönüş adaylarına girmez (DX19).
        """
        _ref(seat)
        with self._transaction(write=True) as db:
            db.execute(
                "UPDATE decisions SET visibility='dm', version=version+1 "
                "WHERE world_id=? AND campaign_id=? AND visibility=?",
                (scene.world_id, scene.campaign_id, "seat:" + seat),
            )
            db.execute(
                "DELETE FROM character_backstories WHERE world_id=? AND campaign_id=? AND seat=?",
                (scene.world_id, scene.campaign_id, seat),
            )
            db.execute(
                "DELETE FROM player_bonds WHERE world_id=? AND campaign_id=? AND (asker=? OR answerer=?)",
                (scene.world_id, scene.campaign_id, seat, seat),
            )

    def retire_seat(self, scene, seat, *, name=None):
        """LB29: koltuktan ayrılan karakter emekli kimliğe (``koltuk.rN``) taşınır.

        Kararlardaki aktör, tanık (``player:<koltuk>``), hedef ve söylenti taşıyıcısı
        emekli kimliğe geçer; kayıt silinmez. NPC'ler ayrılan karakteri hatırlamaya
        devam eder, ama koltuğa gelen yeni karakter o kararların sahibi sayılmaz.
        Emekli kimliği döner (hafıza ve karakter kâğıdı da ona taşınır)."""
        _ref(seat)
        with self._transaction(write=True) as db:
            generation = db.execute(
                "SELECT COALESCE(MAX(generation), 0) + 1 FROM character_retirements "
                "WHERE world_id=? AND campaign_id=? AND seat=?",
                (scene.world_id, scene.campaign_id, seat),
            ).fetchone()[0]
            alias = f"{seat}.r{generation}"
            db.execute(
                "INSERT INTO character_retirements(world_id, campaign_id, seat, generation, alias, "
                "created_ns, name) VALUES (?,?,?,?,?,?,?)",
                (
                    scene.world_id,
                    scene.campaign_id,
                    seat,
                    generation,
                    alias,
                    time_ns(),
                    name.strip()[:60] if isinstance(name, str) and name.strip() else None,
                ),
            )
            player, retired = "player:" + seat, "player:" + alias
            rows = db.execute(
                "SELECT id, actor_seats, witnesses, target_ref FROM decisions WHERE world_id=? AND campaign_id=?",
                (scene.world_id, scene.campaign_id),
            ).fetchall()
            for row in rows:
                actors = [alias if value == seat else value for value in json.loads(row["actor_seats"])]
                seen = sorted({retired if value == player else value for value in json.loads(row["witnesses"])})
                target = retired if row["target_ref"] == player else row["target_ref"]
                packed = (json.dumps(actors), json.dumps(seen), target)
                if packed != (row["actor_seats"], row["witnesses"], row["target_ref"]):
                    db.execute(
                        "UPDATE decisions SET actor_seats=?, witnesses=?, target_ref=?, version=version+1 WHERE id=?",
                        (*packed, row["id"]),
                    )
            db.execute(
                """UPDATE decision_hearsay SET carrier=? WHERE carrier=? AND decision_id IN
                (SELECT id FROM decisions WHERE world_id=? AND campaign_id=?)""",
                (alias, seat, scene.world_id, scene.campaign_id),
            )
        return alias

    @staticmethod
    def _backstory_row(db, scene, seat):
        return db.execute(
            "SELECT * FROM character_backstories WHERE world_id=? AND campaign_id=? AND seat=?",
            (scene.world_id, scene.campaign_id, seat),
        ).fetchone()

    def _bonds(self, db, scene, seats=None):
        rows = db.execute(
            "SELECT asker, answerer, question, answer FROM player_bonds "
            "WHERE world_id=? AND campaign_id=? ORDER BY asker, answerer",
            (scene.world_id, scene.campaign_id),
        ).fetchall()
        return [
            dict(between=[r["asker"], r["answerer"]], question=BOND_QUESTIONS[r["question"]], answer=r["answer"])
            for r in rows
            if seats is None or r["asker"] in seats or r["answerer"] in seats
        ]

    def projection(self, scene, viewer):
        """Oyuncu ya da DM görünümü. Başka oyuncunun kancası, sırrı ve saati asla dönmez."""
        with self._transaction() as db:
            if viewer == "dm":
                rows = db.execute(
                    "SELECT * FROM character_backstories WHERE world_id=? AND campaign_id=? ORDER BY seat",
                    (scene.world_id, scene.campaign_id),
                ).fetchall()
                return dict(characters={r["seat"]: self._full(r) for r in rows}, bonds=self._bonds(db, scene))
            _ref(viewer)
            row = self._backstory_row(db, scene, viewer)
            own = None
            if row is not None:
                own = dict(
                    hook=row["hook"],
                    secret=row["secret"],
                    npc_bond=self._npc_bond(row),
                    story=row["story"] or "",
                    traits=self._traits(row),
                    clock=(
                        dict(name=row["clock_name"], filled=row["clock_filled"], size=CLOCK_SIZE)
                        if row["clock_name"]
                        else None
                    ),
                )
            return dict(own=own, bonds=self._bonds(db, scene), bond_questions=list(BOND_QUESTIONS))

    @staticmethod
    def _npc_bond(row):
        if not row["npc_bond_npc"]:
            return None
        bond = dict(npc=row["npc_bond_npc"], kind=row["npc_bond_kind"], text=row["npc_bond_text"])
        if row["npc_bond_name"]:
            bond["name"] = row["npc_bond_name"]
        if row["npc_bond_quest"]:
            bond["quest"] = row["npc_bond_quest"]
        return bond

    @staticmethod
    def _traits(row):
        try:
            value = json.loads(row["traits"]) if row["traits"] else {}
        except ValueError:
            value = {}
        return value if isinstance(value, dict) else {}

    def _full(self, row):
        return dict(
            hook=row["hook"],
            secret=row["secret"],
            secret_revealed=bool(row["secret_revealed"]),
            secret_pressure_left=SECRET_PRESSURE_LIMIT - row["secret_pressure_used"],
            npc_bond=self._npc_bond(row),
            story=row["story"] or "",
            traits=self._traits(row),
            clock=(
                dict(name=row["clock_name"], detail=row["clock_detail"], filled=row["clock_filled"], size=CLOCK_SIZE)
                if row["clock_name"]
                else None
            ),
        )

    # ------------------------------------------------------------------ oturumlar
    def open_session(self, scene, *, database=None):
        """Oturumun kampanyadaki sırasını verir; ilk açılışta numara atar (idempotent)."""
        with self._db(database, write=True) as db:
            row = db.execute(
                "SELECT ordinal FROM campaign_sessions WHERE world_id=? AND campaign_id=? AND session_id=?", scene[:3]
            ).fetchone()
            if row:
                return row["ordinal"]
            ordinal = db.execute(
                "SELECT COALESCE(MAX(ordinal), 0) + 1 FROM campaign_sessions WHERE world_id=? AND campaign_id=?",
                scene[:2],
            ).fetchone()[0]
            db.execute("INSERT INTO campaign_sessions VALUES (?,?,?,?,?)", (*scene[:3], ordinal, time_ns()))
            return ordinal

    # ------------------------------------------------------------------ karar kaydı
    def _verify_source(self, db, scene, source):
        match = SOURCE.fullmatch(source or "")
        if not match:
            raise ValueError("Kaynaksız karar kaydedilmez.")
        kind, number = match.group(1), int(match.group(2))
        scope = json.dumps(list(scene))
        if kind == "mutation":
            found = db.execute("SELECT 1 FROM mutations WHERE scope=? AND sequence=?", (scope, number)).fetchone()
        else:
            found = db.execute("SELECT 1 FROM table_messages WHERE scope=? AND id=?", (scope, number)).fetchone()
        if not found:
            raise ValueError("Karar kaynağı bu sahnede bulunamadı.")

    def record(
        self,
        scene,
        *,
        kind,
        actor_seats,
        summary,
        source,
        witnesses=(),
        target_ref=None,
        visibility="party",
        weight=1,
        due=None,
        game_day=0,
        proposed_by="server",
    ):
        """Kesinleşmiş kararı yazar.

        ``source`` = ``mutation:<sıra>`` ya da ``message:<id>``; aynı sahnede bulunmalı.
        ``witnesses`` = ``npc:<id>`` / ``player:<koltuk>``. DM modeli ağırlık 3 bir kararı
        önerirse satır ``pending`` kalır ve DM ekranındaki onaya kadar hafızaya girmez.
        """
        if kind not in KINDS:
            raise ValueError("Geçersiz karar türü.")
        actors = sorted({_ref(seat) for seat in actor_seats})
        if not actors:
            raise ValueError("Kararın sahibi olmalı.")
        seen = sorted({_ref(w) for w in witnesses})
        if any(not w.startswith(("npc:", "player:")) for w in seen):
            raise ValueError("Tanık npc: ya da player: ile başlamalı.")
        if not isinstance(visibility, str) or not VISIBILITY.fullmatch(visibility):
            raise ValueError("Geçersiz görünürlük.")
        if type(weight) is not int or weight not in DEFAULT_DUE:
            raise ValueError("Ağırlık 1-3 olmalı.")
        if target_ref is not None:
            _ref(target_ref)
        if proposed_by not in ("server", "dm_model"):
            raise ValueError("Geçersiz öneren.")
        summary = _text(summary, 240)
        status = "pending" if proposed_by == "dm_model" and weight == 3 else "final"
        with self._transaction(write=True) as db:
            self._verify_source(db, scene, source)
            ordinal = self.open_session(scene, database=db)
            if due is None:
                due = ordinal + DEFAULT_DUE[weight]
            elif type(due) is not int or due < ordinal:
                raise ValueError("Vade geçmiş bir oturum olamaz.")
            # Kararı veren oyuncu kendi kararının tanığıdır.
            seen = sorted(set(seen) | {f"player:{seat}" for seat in actors})
            existing = db.execute(
                "SELECT id FROM decisions WHERE world_id=? AND campaign_id=? AND source_mutation_id=? AND kind=?",
                (*scene[:2], source, kind),
            ).fetchone()
            if existing:
                return existing["id"]
            cursor = db.execute(
                """
                INSERT INTO decisions(world_id, campaign_id, session_id, session_ordinal, scene_id, game_day,
                    kind, actor_seats, target_ref, summary, witnesses, visibility, weight, due, status,
                    source_mutation_id, created_ns)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
                (
                    *scene[:3],
                    ordinal,
                    scene.scene_id,
                    int(game_day),
                    kind,
                    json.dumps(actors),
                    target_ref,
                    summary,
                    json.dumps(seen),
                    visibility,
                    weight,
                    due,
                    status,
                    source,
                    time_ns(),
                ),
            )
            decision_id = cursor.lastrowid
            if kind == "ifşa" and status == "final":
                db.execute(
                    """UPDATE character_backstories SET secret_revealed=1, version=version+1
                    WHERE world_id=? AND campaign_id=? AND seat IN (SELECT value FROM json_each(?))""",
                    (*scene[:2], json.dumps(actors)),
                )
            return decision_id

    def confirm(self, scene, actor, decision_id):
        if actor != "dm":
            raise PermissionError
        with self._transaction(write=True) as db:
            changed = db.execute(
                "UPDATE decisions SET status='final', version=version+1 WHERE id=? "
                "AND world_id=? AND campaign_id=? AND status='pending'",
                (decision_id, *scene[:2]),
            ).rowcount
            if changed != 1:
                raise ValueError("Onay bekleyen karar yok.")

    def hear(self, scene, decision_id, npc, carrier):
        """Haber aktarımı: NPC kararı tanık olmadan duyar; bağlamda söylenti olarak döner."""
        with self._transaction(write=True) as db:
            if not db.execute(
                "SELECT 1 FROM decisions WHERE id=? AND world_id=? AND campaign_id=?", (decision_id, *scene[:2])
            ).fetchone():
                raise ValueError("Karar bulunamadı.")
            db.execute(
                "INSERT OR IGNORE INTO decision_hearsay VALUES (?,?,?,?)",
                (decision_id, _ref(npc), _ref(carrier), time_ns()),
            )

    @staticmethod
    def _decision(row, *, hearsay=None):
        entry = dict(
            id=row["id"],
            kind=row["kind"],
            actors=json.loads(row["actor_seats"]),
            target=row["target_ref"],
            summary=row["summary"],
            weight=row["weight"],
            session=row["session_ordinal"],
            day=row["game_day"],
        )
        if hearsay is not None:
            entry["known_as"] = "söylenti" if hearsay else "tanık"
        return entry

    def npc_recall(self, scene, npc, viewers, *, limit=NPC_RECALL_LIMIT, database=None):
        """Bir NPC'nin hatırladığı kararlar: yalnız tanık olduğu ya da duyduğu, izleyiciye görünenler."""
        with self._db(database) as db:
            rows = db.execute(
                """
                SELECT d.*, NOT EXISTS (SELECT 1 FROM json_each(d.witnesses) w WHERE w.value = :witness)
                       AS hearsay
                FROM decisions d
                WHERE d.world_id=:world AND d.campaign_id=:campaign AND d.status='final'
                  AND (EXISTS (SELECT 1 FROM json_each(d.witnesses) w WHERE w.value = :witness)
                       OR EXISTS (SELECT 1 FROM decision_hearsay h WHERE h.decision_id=d.id AND h.npc=:npc))
                ORDER BY d.weight DESC, d.session_ordinal DESC, d.id DESC
            """,
                {"world": scene.world_id, "campaign": scene.campaign_id, "npc": npc, "witness": f"npc:{npc}"},
            ).fetchall()
        visible = [r for r in rows if _visible(r["visibility"], viewers)]
        return [self._decision(r, hearsay=bool(r["hearsay"])) for r in visible[:limit]]

    def ledger(self, scene, viewer):
        """Karar defteri. DM hepsini görür; oyuncu yalnız görünürlüğü izin verenleri."""
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM decisions WHERE world_id=? AND campaign_id=? ORDER BY id", scene[:2]
            ).fetchall()
        if viewer == "dm":
            return [
                dict(
                    self._decision(r),
                    witnesses=json.loads(r["witnesses"]),
                    visibility=r["visibility"],
                    due=r["due"],
                    callback_used=r["callback_used"],
                    status=r["status"],
                    source=r["source_mutation_id"],
                )
                for r in rows
            ]
        return [self._decision(r) for r in rows if r["status"] == "final" and _visible(r["visibility"], (viewer,))]

    # ------------------------------------------------------------------ geri dönüş (vade)
    def callbacks(self, scene, *, database=None):
        """Bu oturumun geri dönüş adayları. İlk çağrıda seçilir ve saklanır (deterministik).

        Kurallar (§5.4): en fazla 2; aynı oyuncudan en fazla 1; ağırlık 3 önce; 3 oturumdur
        kararı dönmeyen oyuncu önce; aynı NPC üst üste iki oturum geri dönüş taşımaz;
        aynı karar iki kez dönmez.
        """
        with self._db(database, write=True) as db:
            ordinal = self.open_session(scene, database=db)
            chosen = db.execute(
                """SELECT d.* FROM decision_callbacks c JOIN decisions d ON d.id=c.decision_id
                WHERE c.world_id=? AND c.campaign_id=? AND c.session_ordinal=? ORDER BY d.weight DESC, d.id""",
                (*scene[:2], ordinal),
            ).fetchall()
            if (
                chosen
                or db.execute(
                    "SELECT 1 FROM decision_callbacks WHERE world_id=? AND campaign_id=? "
                    "AND session_ordinal=? AND decision_id=0",
                    (*scene[:2], ordinal),
                ).fetchone()
            ):
                return [self._decision(r) for r in chosen]
            due = db.execute(
                """SELECT * FROM decisions WHERE world_id=? AND campaign_id=? AND status='final'
                AND callback_used IS NULL AND due IS NOT NULL AND due<=? AND session_ordinal<?""",
                (*scene[:2], ordinal, ordinal),
            ).fetchall()
            used = db.execute(
                """SELECT d.actor_seats, d.target_ref, c.session_ordinal
                FROM decision_callbacks c JOIN decisions d ON d.id=c.decision_id
                WHERE c.world_id=? AND c.campaign_id=? AND c.used=1""",
                scene[:2],
            ).fetchall()
            recent_seats = {
                seat
                for r in used
                if r["session_ordinal"] > ordinal - 1 - FAIRNESS_WINDOW
                for seat in json.loads(r["actor_seats"])
            }
            blocked_targets = {r["target_ref"] for r in used if r["session_ordinal"] == ordinal - 1 and r["target_ref"]}

            def starved(row):
                return any(seat not in recent_seats for seat in json.loads(row["actor_seats"]))

            ranked = sorted(
                (r for r in due if r["target_ref"] not in blocked_targets),
                key=lambda r: (r["weight"] != 3, not starved(r), -r["weight"], r["due"], r["id"]),
            )
            picked, seats, targets = [], set(), set()
            for row in ranked:
                actors = set(json.loads(row["actor_seats"]))
                if actors & seats or (row["target_ref"] and row["target_ref"] in targets):
                    continue
                picked.append(row)
                seats |= actors
                if row["target_ref"]:
                    targets.add(row["target_ref"])
                if len(picked) == MAX_CALLBACKS:
                    break
            db.executemany(
                "INSERT INTO decision_callbacks(world_id, campaign_id, session_ordinal, decision_id) VALUES (?,?,?,?)",
                [(*scene[:2], ordinal, r["id"]) for r in picked]
                or
                # Boş seçim de kayda geçer; oturum ortasında vadesi gelen karar seçimi değiştirmez.
                [(*scene[:2], ordinal, 0)],
            )
            return [self._decision(r) for r in picked]

    def use_callback(self, scene, actor, decision_id):
        """DM adayı sahnede kullandıysa işlenir. Kullanılmayan aday sonraki oturuma kayar."""
        if actor != "dm":
            raise PermissionError
        with self._transaction(write=True) as db:
            ordinal = self.open_session(scene, database=db)
            changed = db.execute(
                """UPDATE decision_callbacks SET used=1 WHERE world_id=? AND campaign_id=?
                AND session_ordinal=? AND decision_id=? AND used=0""",
                (*scene[:2], ordinal, decision_id),
            ).rowcount
            if changed != 1:
                raise ValueError("Bu oturumda böyle bir geri dönüş adayı yok.")
            db.execute(
                "UPDATE decisions SET callback_used=?, version=version+1 WHERE id=?", (scene.session_id, decision_id)
            )

    # ------------------------------------------------------------------ DM bağlamı
    def dm_context(self, scene, player, viewers, npcs=(), focus="", count=0):
        """DM turuna giren paket. Görünürlük kuralı sahnedeki herkes için geçerlidir.

        Sır metni yalnız sahne sahibine özelse (izleyici yalnız o) bağlama girer;
        ortak sahnede yalnız "baskı hakkı var" bilgisi gider, böylece model sırrı
        başka oyuncunun duyacağı anlatıma taşıyamaz. Hikâye ve kişilik notlarındaki gizli
        cümleler de ortak sahnede çıkarılır (``story_excerpt.public_part``). ``focus`` o an
        konuşulandır; uzun hikâyeden hangi cümlelerin gideceğini belirler. ``count`` oyuncunun
        bu sahnedeki kaçıncı sözü olduğudur; sırası gelince ``past_touch`` eklenir.
        """
        viewers = tuple(viewers)
        with self._transaction(write=True) as db:
            # LB32: what the seats here did between sessions, told once at the next opening.
            between = db.execute(
                """SELECT rowid, seat, activity, detail FROM downtime_choices
                WHERE world_id=? AND campaign_id=? AND session_id<>? AND narrated=0
                  AND seat IN (SELECT value FROM json_each(?)) ORDER BY seat""",
                (scene.world_id, scene.campaign_id, scene.session_id, json.dumps(list(viewers))),
            ).fetchall()
            if between:
                db.execute(
                    "UPDATE downtime_choices SET narrated=1 WHERE rowid IN (SELECT value FROM json_each(?))",
                    (json.dumps([row["rowid"] for row in between]),),
                )
            callbacks = self.callbacks(scene, database=db)
            row = self._backstory_row(db, scene, player) if player else None
            bonds = self._bonds(db, scene, set(viewers))
            recall = {npc: self.npc_recall(scene, npc, viewers, database=db) for npc in npcs}
        context = {}
        if row is not None:
            own = dict(hook=row["hook"], npc_bond=self._npc_bond(row))
            private = viewers == (player,)
            secret = None if row["secret_revealed"] else row["secret"]
            # LB33: tam metin DM ekranındadır; tura en çok STORY_CONTEXT_LIMIT karakter girer.
            story = row["story"] or ""
            traits = self._traits(row) or {}
            # Kendini tanıtırken söyledikleri hikâyesinin başıdır ve aynı bütçeden düşer.
            story = "\n".join(filter(None, (traits.pop(INTRODUCTION, ""), story)))
            if not private:
                story = public_part(story, secret)
                traits = {key: public_part(text, secret) for key, text in traits.items()}
                if secret:  # dört harften kısa sırlar da korunur
                    story = _unsecret(story, secret) or ""
                    traits = {key: _unsecret(text, secret) for key, text in traits.items()}
            if story:
                # Beş kısa cevap da aynı bütçeden düşer; istem büyümez.
                spent = sum(len(traits.get(key) or "") for key in ANSWERS)
                own["story"] = excerpt(story, max(300, STORY_CONTEXT_LIMIT - spent), focus)
            if traits := {key: text for key, text in traits.items() if text}:
                own["traits"] = traits
            if row["clock_name"]:
                own["personal_clock"] = dict(
                    name=row["clock_name"], detail=row["clock_detail"], filled=row["clock_filled"], size=CLOCK_SIZE
                )
            left = SECRET_PRESSURE_LIMIT - row["secret_pressure_used"]
            if secret and not private:
                # Aynı sır hook, NPC bağı veya saat notunda da yazılmış olabilir; past_touch seçilmeden önce süzülür.
                for holder, fields in (
                    (own, ("hook",)),
                    (own["npc_bond"] or {}, ("name", "kind", "text", "quest")),
                    (own.get("personal_clock") or {}, ("name", "detail")),
                ):
                    for field in fields:
                        if field in holder:
                            holder[field] = _unsecret(holder[field], secret)
            if row["secret"] and (row["secret_revealed"] or private):
                own["secret"] = row["secret"]
            own["secret_pressure_left"] = left if row["secret"] and not row["secret_revealed"] else 0
            context["current_character"] = {k: v for k, v in own.items() if v is not None}
            closed = (self._traits(row) or {}).get("hands_off", "")
            if nudge := touch(count, own, closed):
                context["past_touch"] = nudge
        if bonds:
            context["party_bonds"] = bonds
        recall = {npc: items for npc, items in recall.items() if items}
        returning = [c for c in callbacks if self._callback_visible(scene, c["id"], viewers)]
        # LB30: a departed character appears by name, never by its retired id.
        names = self.retired_names(scene)
        for entry in [item for items in recall.values() for item in items] + returning:
            entry["actors"] = [names.get(actor, actor) for actor in entry["actors"]]
        if between:
            context["between_sessions"] = [
                dict(seat=row["seat"], activity=row["activity"], outcome=row["detail"]) for row in between
            ]
        if recall:
            context["npc_remembers"] = recall
        if returning:
            context["callback_candidates"] = returning
        return context

    def retired_names(self, scene):
        """``{emekli kimlik: "Ad (masadan ayrıldı)"}`` (LB30). Adı bilinmeyen için genel ifade."""
        with self._transaction() as db:
            rows = db.execute(
                "SELECT alias, name FROM character_retirements WHERE world_id=? AND campaign_id=?",
                (scene.world_id, scene.campaign_id),
            ).fetchall()
        return {row["alias"]: (row["name"] or "Bir yol arkadaşı") + " (masadan ayrıldı)" for row in rows}

    def _callback_visible(self, scene, decision_id, viewers):
        with self._transaction() as db:
            row = db.execute("SELECT visibility FROM decisions WHERE id=?", (decision_id,)).fetchone()
        return row is not None and _visible(row["visibility"], viewers)
