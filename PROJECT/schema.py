"""Kampanya veritabanının şema sürümü ve sıralı göç (migration) zinciri.

Yol haritası 3.4 / YH17: ilk gerçek oturumdan sonra oyuncu verisi (karakter
sihirbazı çıktısı, Session 0 paketi, oturum arası seçimleri, karar defteri) artık
yeniden üretilemez. Şema değişince bu veri sessizce bozulmamalı.

Nasıl çalışır
-------------
* Sürüm, SQLite'ın kendi ``PRAGMA user_version`` alanında tutulur: ayrı tablo yok,
  dosya kopyalanınca/yedeklenince sürüm de onunla gider.
* :data:`MIGRATIONS` sıralı bir listedir. ``N`` numaralı adım dosyayı ``N-1``'den
  ``N``'e taşır. Her adım **tek işlem** içinde çalışır ve ``user_version`` aynı
  işlemde yazılır: adım yarıda kalırsa hem şema hem sürüm eski hâline döner.
* Adımlar eklenir, asla değiştirilmez ve silinmez. Yeni şema değişikliği = listenin
  sonuna yeni bir fonksiyon + :data:`SCHEMA_VERSION` bir artar.
* Kodun bildiğinden **yeni** bir dosya açılmaz (:class:`SchemaTooNew`): eski bir
  sürümün yeni kampanya dosyasına yazıp onu bozmasını engeller.
* Sürümlü bir dosya (``user_version >= 1``) yükseltilmeden önce
  :func:`db_backup.yedek_al` ile dosyanın yanına, ``goc-yedekleri/`` altına
  bütünlüğü doğrulanmış bir yedek alınır. Yedek alınamazsa göç yapılmaz.

Sürüm 1 (taban)
---------------
Sürüm numarasından önceki bütün dosyalar ``user_version = 0`` taşır. Taban adımı
bugünkü şemanın tamamını kurar; hepsi ``CREATE TABLE IF NOT EXISTS`` ve eksik
sütun ekleme olduğu için eski dosyadaki satırlara dokunmaz:

* oyun çekirdeği, hafıza, macera, dünya saati, kural odası (sihirbazın yazdığı
  ``rules_characters`` / ``rules_score_rolls`` dahil),
* ``character_memory``: Session 0 / sihirbaz hikâyesi (``character_backstories``),
  bağlar, karar defteri, oturum arası (``downtime_choices``) ve saatler,
* lobi (``table_lobby``, ``table_lobby_phase``) ve oda/koltuk kimlikleri.

Oturum sonu anketi SQLite'ta değil, ``PLAYTEST_LOGS/session_survey.jsonl``
dosyasındadır; onun satır sürümü :data:`session_survey.ROW_FORMAT` ile tutulur.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path


class SchemaTooNew(RuntimeError):
    """Dosya, bu kodun tanıdığından daha yeni bir şema sürümünde."""


def _v1_baseline(db: sqlite3.Connection) -> None:
    """Taban: bugünkü şemanın tamamı, eski dosyalarda idempotent."""
    # Geç içe aktarma: game_store bu modülü içe aktarır; döngü ve starlette
    # bağımlılığı yalnız göç anında yüklenir.
    from adventure import SCHEMA as adventure_schema
    from character_memory import migrate as migrate_character_memory
    from lobby import SCHEMA as lobby_schema
    from local_rooms import SCHEMA as rooms_schema
    from memory_store import SCHEMA as memory_schema
    from rules_room import SCHEMA as rules_schema
    from world_clock import SCHEMA as world_schema

    # executescript örtük COMMIT yapar ve göçün tek işlem kuralını bozar; bu
    # yüzden betikler ifade ifade çalıştırılır.
    for script in (memory_schema, adventure_schema, world_schema, rules_schema):
        _execute_script(db, script)
    migrate_character_memory(db, script_runner=_execute_script)
    for statement in (*lobby_schema, *rooms_schema):
        db.execute(statement)


def _execute_script(db: sqlite3.Connection, script: str) -> None:
    """``executescript`` gibi, ama açık işlemi kapatmadan."""
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                db.execute(buffer)
            buffer = ""
    if buffer.strip():
        db.execute(buffer)


def _v2_version_stamps(db: sqlite3.Connection) -> None:
    """Kampanya sürüm damgası: hangi kural/dünya/prompt sürümüyle oynandığı (YH09/YH14).

    Yalnız yeni bir tablo ekler; mevcut tablolara dokunmaz. Bu yüzden v2 dosyadan
    v1 kodunun okuyabileceği veri değişmez, ama v1 kodu v2 dosyasını açmaz
    (:class:`SchemaTooNew`): geri alma ``docs/GERI-ALMA.md`` içindeki yoldan yapılır.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS campaign_version_stamps (
            world_id TEXT NOT NULL,
            campaign_id TEXT NOT NULL,
            ruleset_version TEXT NOT NULL,
            world_version TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT '',
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            PRIMARY KEY (world_id, campaign_id, ruleset_version, world_version, prompt_version)
        )
    """)


def _v3_goods(db: sqlite3.Connection) -> None:
    """Eşya, sahte mal ve inanış tabloları (goods.py). Yalnız yeni tablo ekler."""
    from goods import SCHEMA as goods_schema

    _execute_script(db, goods_schema)


def _v4_room_worlds(db: sqlite3.Connection) -> None:
    """Masanın dünyanın hangi köşesinde açıldığı ve kaç kişilik kurulduğu (kayıtlı dünyalar listesi).

    Yalnız yeni bir tablo ekler. Eski masaların satırı olmaz; onlar Karanlık Geçit'te açılmıştır.
    """
    from local_rooms import WORLD_SCHEMA

    db.execute(WORLD_SCHEMA)


def _v5_story_after(db: sqlite3.Connection) -> None:
    """Esirler, açılıştan sonraki bölüm, pazarlıkla değişen fiyatlar ve oturum özeti. Yalnız yeni tablo ekler."""
    from bargain import SCHEMA as bargain_schema
    from captives import SCHEMA as captive_schema
    from chapters import SCHEMA as chapter_schema
    from recap import SCHEMA as recap_schema

    for script in (captive_schema, chapter_schema, bargain_schema, recap_schema):
        _execute_script(db, script)


#: Sıralı göç adımları. Liste indeksi + 1 = adımın hedef sürümü.
MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [
    _v1_baseline,
    _v2_version_stamps,
    _v3_goods,
    _v4_room_worlds,
    _v5_story_after,
]

#: Bu kodun yazdığı şema sürümü.
SCHEMA_VERSION = len(MIGRATIONS)

BACKUP_DIR_NAME = "goc-yedekleri"


def current_version(db: sqlite3.Connection) -> int:
    return int(db.execute("PRAGMA user_version").fetchone()[0])


def migrate(
    db: sqlite3.Connection,
    *,
    path: str | Path | None = None,
    migrations: list[Callable[[sqlite3.Connection], None]] | None = None,
) -> tuple[int, int]:
    """Dosyayı en son sürüme taşı ve ``(önceki, sonraki)`` sürümü döndür.

    ``db`` otomatik işlemsiz (``isolation_level=None``) bir bağlantı olmalıdır.
    ``path`` verilirse ve dosya zaten sürümlüyse, ilk adımdan önce yedek alınır.
    """
    steps = MIGRATIONS if migrations is None else migrations
    target = len(steps)
    start = current_version(db)
    if start > target:
        raise SchemaTooNew(
            f"Kampanya dosyası şema sürümü {start}, bu kod en çok {target} tanıyor. "
            "Kodu güncelle; dosyaya eski sürümle yazılmadı."
        )
    if start == target:
        return start, start
    if start >= 1 and path is not None and str(path) != ":memory:":
        from db_backup import yedek_al

        yedek_al(path, Path(path).parent / BACKUP_DIR_NAME)
    for version in range(start + 1, target + 1):
        db.execute("BEGIN IMMEDIATE")
        try:
            # Başka bir süreç aynı adımı bizden önce bitirmiş olabilir.
            if current_version(db) >= version:
                db.execute("COMMIT")
                continue
            steps[version - 1](db)
            db.execute(f"PRAGMA user_version = {int(version)}")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return start, current_version(db)
