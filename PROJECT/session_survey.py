"""Oturum sonu anketi (YH13 + B6): 1–5 puanlı 7 başlık, "gelir misin?" ve en sevilen an.

Yanıtlar oyun veritabanına değil ayrı bir JSONL dosyasına yazılır
(``PLAYTEST_LOGS/surveys.jsonl``, commit edilmez): prova başlatıcısı veritabanını geçici
klasörde açar, anket oturumdan sonra da kalmalı. Dosya yalnız eklenir; aynı koltuğun
aynı oturumdaki son yanıtı geçerlidir (oyuncu fikrini değiştirebilir).

Sonuçları oyuncular birbirinden görmez. Özet ``tools/survey_report.py`` ile okunur;
masada DM masası varsa ``/api/dm/survey`` yalnız ortalamaları gösterir.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

LOG = logging.getLogger("vaelthar.survey")

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "PLAYTEST_LOGS" / "surveys.jsonl"

#: YH13: sabit sıra; anahtarlar kalıcı kayıtta kullanılır, değiştirme.
QUESTIONS = (
    ("mechanics", "Mekanik doğruluk", "Zarlar, HP ve kurallar doğru işledi mi?"),
    ("world", "Evren uyumu", "Anlatım Vaelthar'a ve önceki olaylara uydu mu?"),
    ("continuity", "Karakter devamlılığı", "DM karakterini, geçmişini ve hook'unu hatırladı mı?"),
    ("agency", "Seçime saygı", "Kararların sonucu oldu mu, senin yerine karar verilmedi mi?"),
    ("narration", "Anlatım", "Sahneler canlı ve oynanabilir miydi?"),
    ("pacing", "Tempo", "Bekleme, sıra ve oturumun akışı iyi miydi?"),
    ("recovery", "Hata sonrası toparlanma", "Bir şey ters gittiğinde masa hızlı toparlandı mı?"),
)
KEYS = tuple(key for key, *_ in QUESTIONS)
RETURN_CHOICES = {"yes": "Gelirim", "maybe": "Belki", "no": "Gelmem"}
TEXT_LIMIT = 400
#: 3.4: anket satırının biçim sürümü. Satır şekli değişirse artır ve ``read_rows``
#: eski biçimi yenisine çevirsin. Alansız (eski) satırlar 1 sayılır.
ROW_FORMAT = 1


def _clean_text(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Metin alanı geçersiz.")
    text = " ".join(value.split())
    if len(text) > TEXT_LIMIT:
        raise ValueError(f"Metin en fazla {TEXT_LIMIT} karakter olabilir.")
    return text or None


def validate(answer: dict) -> dict:
    """Ham yanıtı doğrular ve kalıcı biçime çevirir. Eksik puan kabul edilmez."""
    scores = answer.get("scores")
    if not isinstance(scores, dict) or set(scores) != set(KEYS):
        raise ValueError("Yedi başlığın hepsine puan ver.")
    clean = {}
    for key in KEYS:
        value = scores[key]
        if type(value) is not int or not 1 <= value <= 5:
            raise ValueError("Puanlar 1 ile 5 arasında olmalı.")
        clean[key] = value
    come_back = answer.get("come_back")
    if come_back not in RETURN_CHOICES:
        raise ValueError("Bir sonraki oturuma gelip gelmeyeceğini seç.")
    return {
        "scores": clean,
        "come_back": come_back,
        "favorite_moment": _clean_text(answer.get("favorite_moment")),
        "note": _clean_text(answer.get("note")),
    }


class SurveyLog:
    def __init__(self, path: Path | str | None = DEFAULT_PATH):
        self.path = Path(path) if path else None
        self._lock = Lock()
        self._memory: list[dict] = []  # path=None iken (testler) kalıcı yerine bellek.

    def submit(
        self, *, run: str, room: str, session: str, seat: str, name: str | None, answer: dict, ending: bool
    ) -> dict:
        row = {
            "format": ROW_FORMAT,
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "run": run,
            "room": room,
            "session": session,
            "seat": seat,
            "name": name,
            "after_ending": bool(ending),
            **validate(answer),
        }
        row = {key: value for key, value in row.items() if value is not None}
        with self._lock:
            if self.path is None:
                self._memory.append(row)
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def forget(self, *, room: str, seat: str | None = None) -> int:
        """Oyuncunun (``seat``) ya da tüm odanın anket satırlarını siler; silinen sayısını verir.

        Dosya atomik yeniden yazılır (geçici dosya + replace). Okunamayan/yeni biçimli
        satırlar olduğu gibi korunur: yanlışlıkla başkasının verisi silinmez."""

        def mine(row):
            return isinstance(row, dict) and row.get("room") == room and (seat is None or row.get("seat") == seat)

        with self._lock:
            if self.path is None:
                kept = [row for row in self._memory if not mine(row)]
                removed, self._memory = len(self._memory) - len(kept), kept
                return removed
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()
            except FileNotFoundError:
                return 0
            kept, removed = [], 0
            for line in lines:
                try:
                    row = json.loads(line)
                except ValueError:
                    row = None
                if mine(row):
                    removed += 1
                else:
                    kept.append(line)
            if removed:
                temp = self.path.with_suffix(self.path.suffix + ".tmp")
                temp.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
                temp.replace(self.path)
            return removed

    def rows(self) -> list[dict]:
        if self.path is None:
            return list(self._memory)
        try:
            return read_rows(self.path)
        except FileNotFoundError:
            return []

    def latest(self, *, run: str | None = None, room: str | None = None, session: str | None = None) -> list[dict]:
        return latest(self.rows(), run=run, room=room, session=session)

    def own(self, *, run: str, room: str, session: str, seat: str) -> dict | None:
        for row in self.latest(run=run, room=room, session=session):
            if row["seat"] == seat:
                return row
        return None


def read_rows(path: Path | str) -> list[dict]:
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not (isinstance(row, dict) and isinstance(row.get("scores"), dict)):
                continue
            row_format = row.get("format", 1)
            if not isinstance(row_format, int) or row_format > ROW_FORMAT:
                # Daha yeni bir sürümün satırı: yanlış okumaktansa atla, dosyaya dokunma.
                LOG.warning("Anket satırı tanınmayan biçimde (%r); atlandı.", row_format)
                continue
            rows.append(row)
    return rows


def latest(rows, *, run: str | None = None, room: str | None = None, session: str | None = None) -> list[dict]:
    """Her (sunucu çalışması, oda, oturum, koltuk) için son yanıt."""
    newest: dict[tuple, dict] = {}
    for row in rows:
        if run is not None and row.get("run") != run:
            continue
        if room is not None and row.get("room") != room:
            continue
        if session is not None and row.get("session") != session:
            continue
        newest[(row.get("run"), row.get("room"), row.get("session"), row.get("seat"))] = row
    return list(newest.values())


def summarize(rows) -> dict:
    """Başlık ortalamaları ve B6 ölçütü (4 oyuncudan en az 3'ü "gelirim")."""
    rows = list(rows)
    averages = {}
    for key, title, _ in QUESTIONS:
        values = [row["scores"][key] for row in rows if key in row.get("scores", {})]
        averages[key] = {
            "title": title,
            "average": round(sum(values) / len(values), 2) if values else None,
            "lowest": min(values) if values else None,
        }
    come_back = {choice: sum(1 for row in rows if row.get("come_back") == choice) for choice in RETURN_CHOICES}
    weakest = sorted(
        (item for item in averages.items() if item[1]["average"] is not None), key=lambda item: item[1]["average"]
    )[:2]
    return {
        "responses": len(rows),
        "averages": averages,
        "come_back": come_back,
        # B6: en az 3 yanıt ve yanıtların en az %75'i "gelirim".
        "b6_met": len(rows) >= 3 and come_back["yes"] * 4 >= len(rows) * 3,
        "weakest": [key for key, _ in weakest],
    }


def public_questions() -> list[dict]:
    return [{"id": key, "title": title, "hint": hint} for key, title, hint in QUESTIONS]
