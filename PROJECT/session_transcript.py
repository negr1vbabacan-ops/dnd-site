"""Oturum kaydı: masada söylenenler ve zarlar, DM'i oyundan sonra geliştirmek için (K95).

Kayıt yalnız sunucunun çalıştığı bilgisayarda durur (``PLAYTEST_LOGS/transcript.jsonl``, commit edilmez);
ses kaydı yoktur, oyun veritabanı ve şeması değişmez. Her oyuncu masada kaydın açık olduğunu görür ve
kapatabilir: biri kapattıysa kimsenin sözü yazılmaz, o arada söylenenler sonradan da eklenmez.

``Recorder`` masanın veritabanındaki yeni satırları okur; tur akışına dokunmaz. Metni yazılmayan satırlar:

* masanın bir kısmının duyduğu sözler (ayrı yerdeki oyuncular, fısıltılar),
* bir oyuncunun secret'ına ya da masanın lines/veils notlarına değen sözler.

Bunların yalnız kimden geldiği ve neden boş olduğu kalır (``hidden``).

Mikrofonla söylenen sözün satırında ``heard`` durur: her tanıma motorunun düzeltilmeden önce yazdığı metin.
Böylece yanlış cevabın yanlış duymadan mı, DM'den mi geldiği ayrılır. Yalnız oyuna giren ve metni yazılan sözde
bulunur; oyuncunun göndermediği söz hiç yazılmaz.

Karakter yaratırken kaydedilen hikâye, hook, bond ve kişilik notları da ``character`` satırı olur; her satır
yalnız o kaydetmede değişeni taşır. Secret'ın metni hiç yazılmaz, hikâyenin ona değen cümleleri çıkarılır.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from time import monotonic

from character_memory import BOND_QUESTIONS
from reflex import words
from server_stt import Heard, likeness

LOG = logging.getLogger("vaelthar.transcript")

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "PLAYTEST_LOGS" / "transcript.jsonl"
ROW_FORMAT = 1
#: Hikâyeden çıkarılan cümlenin yerinde duran işaret.
HELD = "[gizli cümle yazılmadı]"

#: Duyulan söz oyuna bu kadar saniye içinde girmediyse unutulur ("Bunu mu dedin?" ile DM'in cevabı arada geçer).
HEARD_FOR = 180
#: Oyuncu yazıyı düzeltip gönderebilir; bundan az benzeyen söz başka sözdür.
SAME_WORDS = 0.6

FIELDS = {
    "sheet": "Karakter kâğıdı",
    "story": "Hikâye",
    "hook": "Hook",
    "npc_bond": "NPC bond",
    "secret": "Secret",
    "look": "Görünüş",
    "personality": "Kişilik",
    "ideal": "İdeal",
    "flaw": "Kusur",
}

#: lines/veils notlarında konuyu değil isteği anlatan sözler.
_FILLER = re.compile(
    r"^(?:yok|olma|iste|lutfe|sahne|detay|ayrin|anlat|goste|gerek|hicbi|sadec|yalni|icin|gibi|veya|bir)"
)


def _stems(text: str) -> set[str]:
    return {word[:5] for word in words(text).split() if len(word) > 2 and not _FILLER.match(word)}


def touches(text: str, notes, *, topics: bool = False) -> bool:
    """Söz, bu gizli notlardan birinin konusuna değiyor mu? Kuşkuda kalırsa değiyor sayar.

    ``topics``: notlar lines/veils'tir; "işkence" gibi tek sözcük de başlı başına bir konudur. Secret bir
    cümledir: tek sözcüğü ("babam") yalnız notun tamamı oysa aranır."""
    said = _stems(text)
    for note in notes:
        whole = _stems(note)
        for topic in (*(_stems(part) for part in re.split(r"[.!?;,\n]", note)), whole):
            if not topic or (len(topic) < 2 and not topics and topic != whole):
                continue
            shared = sum(1 for stem in topic if any(word.startswith(stem) for word in said))
            if shared >= (len(topic) if len(topic) < 3 else max(2, -(-len(topic) // 2))):
                return True
    return False


def without_notes(text: str, private) -> str:
    """Uzun metnin gizli notlara değen cümleleri çıkarılmış hâli. ``private(cümle)``: çıkarılsın mı?"""
    parts = re.split(r"(?<=[.!?…])\s+|\n+", text)
    return " ".join(HELD if private(part) else part for part in parts if part.strip())


def packages(db, scene) -> dict[str, dict]:
    """Koltukların yazdığı karakter paketleri, secret dahil; süzmek ``Recorder``'ın işidir."""
    key = (scene.world_id, scene.campaign_id)
    found: dict[str, dict] = {}
    for row in db.execute("SELECT * FROM character_backstories WHERE world_id=? AND campaign_id=?", key):
        bond = ("npc_bond_name", "npc_bond_npc", "npc_bond_kind", "npc_bond_text", "npc_bond_quest")
        found[row["seat"]] = {
            "hook": row["hook"],
            "secret": row["secret"],
            "story": row["story"],
            "npc_bond": ". ".join(row[name] for name in bond if row[name] and not (name == bond[1] and row[bond[0]])),
            **json.loads(row["traits"] or "{}"),
        }
    for row in db.execute(
        "SELECT asker, answerer, question, answer FROM player_bonds WHERE world_id=? AND campaign_id=?", key
    ):
        found.setdefault(row["answerer"], {})["bond:" + row["asker"]] = (
            f"{BOND_QUESTIONS[row['question']]} {row['answer']}"
        )
    for row in db.execute("SELECT player, data FROM rules_characters WHERE world=? AND campaign=?", key):
        build = json.loads(row["data"]).get("build") or {}
        parts = [str(build[name]) for name in ("name", "species", "archetype", "background") if build.get(name)]
        if parts:
            found.setdefault(row["player"], {})["sheet"] = ", ".join(parts)
    return {seat: {key: text for key, text in fields.items() if text} for seat, fields in found.items()}


class TranscriptLog:
    """Satır başına bir JSON nesnesi. ``path=None``: bellek (testler)."""

    def __init__(self, path: Path | str | None = DEFAULT_PATH):
        self.path = Path(path) if path else None
        self._lock = RLock()
        self._memory: list[str] = []

    def _lines(self) -> list[str]:
        if self.path is None:
            return list(self._memory)
        try:
            return self.path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []

    def write(self, rows: list[dict]) -> None:
        lines = [json.dumps({"format": ROW_FORMAT, **row}, ensure_ascii=False) for row in rows]
        with self._lock:
            if self.path is None:
                self._memory += lines
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write("".join(line + "\n" for line in lines))

    def rows(self) -> list[dict]:
        with self._lock:
            return parse(self._lines())

    def off(self, room: str) -> set[str]:
        """Kaydı kapatmış koltuklar; seçim sunucu yeniden açılınca da geçerlidir."""
        seats = {row["seat"]: row["on"] for row in self.rows() if row["type"] == "consent" and row["room"] == room}
        return {seat for seat, on in seats.items() if not on}

    def _rewrite(self, change) -> int:
        """``change(row)``: aynı satır, yeni satır ya da None (sil). Okunamayan satır olduğu gibi kalır."""
        with self._lock:
            kept, changed = [], 0
            for line in self._lines():
                row = next(iter(parse([line])), None)
                new = change(row) if row else row
                changed += new != row
                if row and new is None:
                    continue
                kept.append(line if new == row else json.dumps(new, ensure_ascii=False))
            if changed and self.path is None:
                self._memory = kept
            elif changed:
                temp = self.path.with_suffix(self.path.suffix + ".tmp")
                temp.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
                temp.replace(self.path)
            return changed

    def forget(self, *, room: str, seat: str | None = None) -> int:
        """Oyuncunun sözlerini ve zarlarını (``seat``) ya da odanın bütün kaydını siler.

        Oyuncunun "kayıt kapalı" seçimi kalır: verisini silen kişinin kaydı kendiliğinden açılmaz."""

        def mine(row):
            return row["room"] == room and (seat is None or (row["seat"] == seat and row["type"] != "consent"))

        return self._rewrite(lambda row: None if mine(row) else row)

    def retire(self, *, room: str, seat: str) -> None:
        """Koltuk boşaldı: yeni oturan, öncekinin sözlerini kendi verisi diye indirmez."""
        left = seat + ".ayrildi"

        def moved(row):
            if (row["room"], row["seat"]) != (room, seat):
                return row
            return None if row["type"] == "consent" else {**row, "seat": left}

        self._rewrite(moved)

    def own(self, *, room: str, seat: str) -> list[dict]:
        rows = [row for row in self.rows() if row["room"] == room and row["seat"] == seat and row["type"] != "consent"]
        return [
            {key: row[key] for key in ("ts", "type", "text", "heard", "hidden", "fields") if key in row} for row in rows
        ]


def parse(lines) -> list[dict]:
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("format") == ROW_FORMAT:
            rows.append(row)
    return rows


class Recorder:
    """Bir masanın kaydı. ``log=None``: bu sunucuda kayıt yok."""

    def __init__(self, log: TranscriptLog | None, store, scene, room: str, *, roster, names, safety):
        self.log, self.store, self.scene, self.room = log, store, scene, room
        self.roster, self.names, self.safety = roster, names, safety
        self._lock = RLock()
        #: Koltuğun mikrofonundan yeni çıkan, henüz kayda geçmemiş sözler; yalnız bellekte durur.
        self._heard: dict[str, list[tuple[float, Heard]]] = {}
        self.off = log.off(room) if log else set()
        # Bu açılıştan önceki sözler ya kayıtlıdır ya da kayıt kapalıyken söylenmiştir; geriye dönülmez.
        self._message, self._roll = self._ends() if log else (0, 0)
        self._written: dict[str, dict] = {}
        #: Oyuncunun sonradan değiştirdiği secret da secret kalır.
        self._secrets: set[str] = set()
        if log:
            self._read_packages()

    def hear(self, seat: str, heard: Heard) -> None:
        """Mikrofonun duyduğu; söz oyuna girince satırına eklenir."""
        with self._lock:
            if self.log is None or self.off or not heard.raw:
                return
            now = monotonic()
            recent = [entry for entry in self._heard.get(seat, ()) if now - entry[0] < HEARD_FOR]
            self._heard[seat] = [*recent, (now, heard)]

    def _heard_as(self, seat: str, text: str) -> dict:
        """Bu satırın duyulan hâli ({} yazılmış söz). Aynı kayıt ikinci bir satıra eklenmez."""
        entries = [entry for entry in self._heard.get(seat, ()) if monotonic() - entry[0] < HEARD_FOR]
        near, _, best = max(
            (
                (max(likeness(text, option) for option in (entry[1].text, *entry[1].options)), -at, entry)
                for at, entry in enumerate(entries)
            ),
            default=(0, 0, None),
        )
        if near < SAME_WORDS:
            return {}
        self._heard[seat] = [entry for entry in entries if entry is not best]
        return {**best[1].raw, "asked": not best[1].sure}

    def _ends(self) -> tuple[int, int]:
        scope = (json.dumps(self.scene),)
        with self.store._transaction() as db:
            return tuple(
                db.execute(f"SELECT COALESCE(MAX({key}), 0) FROM {table} WHERE scope=?", scope).fetchone()[0]
                for key, table in (("id", "table_messages"), ("rowid", "rules_commands"))
            )

    def _read_packages(self) -> dict[str, dict]:
        """Son bakıştan beri değişen alanlar; koltuğu boşalmış paket değişiklik sayılmaz."""
        with self.store._transaction() as db:
            now = packages(db, self.scene)
        self._secrets |= {fields["secret"] for fields in now.values() if "secret" in fields}
        before, self._written = self._written, now
        changed = {}
        for seat, fields in now.items():
            old = before.get(seat, {})
            if new := {
                key: fields.get(key, "")
                for key in (*fields, *(old.keys() - fields.keys()))
                if fields.get(key) != old.get(key)
            }:
                changed[seat] = new
        return changed

    def capture(self) -> None:
        """Yeni satırları kayda ekler. Kayıt yazılamadı diye oyun durmaz."""
        if self.log is None:
            return
        try:
            with self._lock:
                self._capture()
        except Exception:
            LOG.exception("transcript: kayıt yazılamadı")

    def _capture(self) -> None:
        if self.off:
            self._heard.clear()
            self._message, self._roll = self._ends()
            self._read_packages()
            return
        written = self._written
        changed = self._read_packages()
        try:
            self._write_new(changed)
        except Exception:
            self._written = written  # yazılamayan değişiklik sonraki bakışta yeniden bulunur
            raise

    def _write_new(self, changed) -> None:
        scope = json.dumps(self.scene)
        with self.store._transaction() as db:
            said = db.execute(
                "SELECT id, author, text, channel FROM table_messages WHERE scope=? AND id>? ORDER BY id",
                (scope, self._message),
            ).fetchall()
            rolls = db.execute(
                "SELECT rowid, actor, result FROM rules_commands WHERE scope=? AND rowid>? ORDER BY rowid",
                (scope, self._roll),
            ).fetchall()
            if not said and not rolls and not changed:
                return
            apart = set().union(*(self.store.vision.unheard(db, self.scene, seat) for seat in self.roster))
        limits = [note for kind in (self.safety() or {}).values() for note in kind]
        names = self.names()
        base = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "room": self.room,
            "session": self.scene.session_id,
        }

        def private(text):
            return touches(text, self._secrets) or touches(text, limits, topics=True)

        def worded(text, apart=False):
            if apart:
                return {"hidden": "ayrı"}
            return {"hidden": "gizli"} if private(text) else {"text": text}

        rows = []
        for seat, fields in changed.items():
            kept = {
                key: ("[yazıldı, metni saklanmadı]" if text else "")
                if key == "secret"
                else without_notes(text, private)
                for key, text in fields.items()
            }
            rows.append({**base, "type": "character", "seat": seat, "name": names.get(seat), "fields": kept})
        for row in rolls:  # zar, sonucunu anlatan DM satırından önce gelir
            result = json.loads(row["result"])
            if isinstance(roll := result.get("roll"), dict) and "die" in roll:
                line = {"type": "roll", "seat": row["actor"], "name": names.get(row["actor"])}
                line |= {key: roll.get(key) for key in ("die", "total", "dc")}
                rows.append({**base, **line, "success": bool(result.get("success")), **worded(result["text"])})
        for row in said:
            line = {"type": "line", "id": row["id"], "seat": row["author"], "name": names.get(row["author"])}
            if row["channel"] == "table":
                line["ooc"] = True
            line |= worded(row["text"], row["id"] in apart)
            heard = self._heard_as(row["author"], row["text"])
            if heard and "text" in line and not any(private(said) for said in heard.values() if isinstance(said, str)):
                line["heard"] = heard
            rows.append({**base, **line})
        if rows:
            self.log.write(rows)
        self._message = said[-1]["id"] if said else self._message
        self._roll = rolls[-1]["rowid"] if rolls else self._roll

    def choose(self, seat: str, on: bool) -> None:
        with self._lock:
            if self.log is None or on == (seat not in self.off):
                return
            self._capture()
            self._heard.clear()
            self.log.write(
                [
                    {
                        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
                        "type": "consent",
                        "room": self.room,
                        "session": self.scene.session_id,
                        "seat": seat,
                        "on": on,
                    }
                ]
            )
            self.off = self.off - {seat} if on else self.off | {seat}

    def forget(self, seat: str) -> None:
        """Oyuncunun şimdiye kadar kayda giren her şeyi silinir; oyundaki karakteri ve sözleri durur."""
        with self._lock:
            if self.log is not None:
                self._capture()
                self._heard.pop(seat, None)
                self.log.forget(room=self.room, seat=seat)

    def leave(self, seat: str) -> None:
        """Kalkan oyuncunun sözleri ve seçimi koltuğun yeni sahibine geçmez."""
        self.capture()
        with self._lock:
            self.off = self.off - {seat}
            self._heard.pop(seat, None)
            try:
                if self.log is not None:
                    self.log.retire(room=self.room, seat=seat)
            except OSError:
                LOG.exception("transcript: kayıt yazılamadı")

    def story(self, seat: str) -> dict[str, str]:
        """Bu oyuncunun karakterinden kayıtta duran son metinler; yalnız kendisine gösterilir."""
        kept: dict[str, str] = {}
        for row in self.log.rows() if self.log else ():
            if row["type"] == "character" and (row["room"], row["seat"]) == (self.room, seat):
                kept |= row["fields"]
        return {FIELDS.get(key, "Oyuncu bond'u"): text for key, text in kept.items() if text}

    def view(self, seat: str) -> dict:
        names = self.names()
        return {
            "enabled": self.log is not None,
            "on": self.log is not None and not self.off,
            "mine": seat not in self.off,
            "off_by": [names.get(other, other) for other in self.roster if other in self.off],
            "can_choose": seat != "dm",
            "seat": f"{self.room}/{seat}",
        }
