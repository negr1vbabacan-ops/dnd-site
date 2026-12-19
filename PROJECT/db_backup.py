# -*- coding: utf-8 -*-
"""Kampanya veritabanı için güvenli yedekleme ve geri yükleme.

Neden ``Connection.backup``?
---------------------------
``GameStore`` her işlem için yeni bir bağlantı açar ve dosya tabanlı veritabanında
``PRAGMA journal_mode = WAL`` kullanır (``game_store.py:199-210``). WAL açıkken
``.sqlite`` dosyasını elle kopyalamak, henüz ana dosyaya taşınmamış bir işlemi
kaçırabilir ya da yarım bir an yakalayabilir. SQLite'ın çevrimiçi yedekleme API'si
tutarlı bir an görüntüsü alır; bu modül onu kullanır.

Kurallar
--------
* Yedek adı zaman damgalıdır ve var olan bir dosyanın üzerine **yazılmaz**.
* Yeni yedek yazılıp ``PRAGMA integrity_check`` ``ok`` dönmeden eski yedeklere
  dokunulmaz. Döndürme ancak bundan sonra çalışır.
* Döndürme yalnızca bu modülün kendi adlandırmasına uyan dosyaları hedefler; son
  7 geçerli kopya ana klasörde kalır. Eskiler **silinmez**, ``arsiv/`` altına
  taşınır: geri dönüşü olmayan silme yapılmaz.
* Geri yükleme kaynak dosyanın üzerine asla yazmaz; hedef ayrı bir yol olmalıdır.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import os
from pathlib import Path
import re
import sqlite3

#: Bu modülün ürettiği yedek adları. Döndürme yalnızca bu desene uyanları görür.
AD_DESENI = re.compile(r"^vaelthar-campaign-\d{8}-\d{6}(-\d{2})?\.sqlite$")
AD_ONEK = "vaelthar-campaign-"
VARSAYILAN_TUT = 7


class BackupError(RuntimeError):
    """Yedekleme veya geri yükleme güvenli biçimde tamamlanamadı."""


def varsayilan_konum() -> Path:
    """Yedeklerin varsayılan klasörü: depo dışında, açık adres.

    ``VAELTHAR_BACKUP_DIR`` ile değiştirilebilir. Varsayılan yol deponun dışındadır
    ki yedekler yanlışlıkla sürüm kontrolüne girmesin.
    """
    ortam = os.environ.get("VAELTHAR_BACKUP_DIR")
    if ortam:
        return Path(ortam)
    return Path.home() / "Vaelthar-Backups" / "campaign"


def integrity_ok(yol: str | Path) -> bool:
    """``PRAGMA integrity_check`` sonucu tam olarak ``ok`` mu."""
    yol = Path(yol)
    if not yol.is_file():
        return False
    try:
        with closing(sqlite3.connect(yol)) as db:
            satir = db.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error:
        return False
    return bool(satir) and str(satir[0]).strip().lower() == "ok"


def _bos_ad(dizin: Path) -> Path:
    """Çakışmayan bir yedek adı üret; var olan dosyanın üzerine yazma."""
    kok = datetime.now().strftime(AD_ONEK + "%Y%m%d-%H%M%S")
    aday = dizin / f"{kok}.sqlite"
    if not aday.exists():
        return aday
    for i in range(1, 100):
        aday = dizin / f"{kok}-{i:02d}.sqlite"
        if not aday.exists():
            return aday
    raise BackupError("Aynı saniye için boş yedek adı bulunamadı")


def _sayimlar(yol: str | Path) -> dict:
    """Kaynak dosyanın mantıksal durumu: tablo sayıları ve durum sürümü."""
    with closing(sqlite3.connect(yol)) as db:
        db.row_factory = sqlite3.Row
        sonuc = {}
        for tablo in ("scenes", "table_messages", "state_meta"):
            try:
                sonuc[tablo] = int(db.execute(f"SELECT count(*) FROM {tablo}").fetchone()[0])
            except sqlite3.Error:
                sonuc[tablo] = None
        try:
            row = db.execute("SELECT state_version FROM state_meta WHERE id = 1").fetchone()
            sonuc["state_version"] = int(row[0]) if row is not None else None
        except sqlite3.Error:
            sonuc["state_version"] = None
        return sonuc


def yedek_al(kaynak: str | Path, hedef_dizin: str | Path | None = None,
             tut: int = VARSAYILAN_TUT) -> Path:
    """Canlı veritabanından tutarlı bir yedek al ve yolunu döndür.

    Sıra önemlidir: yedek yazılır, bütünlüğü doğrulanır, ancak ondan sonra eski
    yedekler döndürülür. Doğrulama başarısızsa yeni dosya silinir ve eski
    yedeklerin hiçbirine dokunulmaz.
    """
    kaynak = Path(kaynak)
    if str(kaynak) == ":memory:" or not kaynak.is_file():
        raise BackupError(f"Yedeklenecek dosya bulunamadı: {kaynak}")
    if not integrity_ok(kaynak):
        raise BackupError(f"Kaynak veritabanı bütünlük kontrolünden geçmedi: {kaynak}")

    hedef_dizin = Path(hedef_dizin) if hedef_dizin is not None else varsayilan_konum()
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    hedef = _bos_ad(hedef_dizin)

    try:
        with closing(sqlite3.connect(kaynak)) as src, closing(sqlite3.connect(hedef)) as dst:
            # Yalnızca okuma: kaynak üzerinde tek bir yazma yapılmaz.
            src.backup(dst)
            dst.commit()
    except sqlite3.Error as error:
        hedef.unlink(missing_ok=True)
        raise BackupError(f"Yedek yazılamadı: {error}") from error

    if not integrity_ok(hedef):
        # Yeni ve kendi ürettiğimiz dosya: yarım kalmış yedeği bırakmayız.
        hedef.unlink(missing_ok=True)
        raise BackupError("Yeni yedek bütünlük kontrolünden geçmedi; eski yedekler korundu")

    dondur(hedef_dizin, tut=tut)
    return hedef


def dondur(hedef_dizin: str | Path, tut: int = VARSAYILAN_TUT) -> list[Path]:
    """Son ``tut`` geçerli yedeği ana klasörde bırak, eskileri ``arsiv/`` altına taşı.

    Yalnızca :data:`AD_DESENI` desenine uyan dosyalar hedeflenir; başka adlar
    (kullanıcının kendi kopyaları, notlar) hiç ellenmez. Eskiler silinmez.
    """
    hedef_dizin = Path(hedef_dizin)
    adaylar = sorted((p for p in hedef_dizin.iterdir()
                      if p.is_file() and AD_DESENI.match(p.name)), reverse=True)
    gecerliler = [p for p in adaylar if integrity_ok(p)]
    arsiv = hedef_dizin / "arsiv"
    tasinan = []
    takilan = []
    for yol in gecerliler[tut:]:
        arsiv.mkdir(parents=True, exist_ok=True)
        varis = arsiv / yol.name
        if varis.exists():
            varis = arsiv / (yol.stem + f"-{datetime.now():%H%M%S%f}" + yol.suffix)
        try:
            yol.replace(varis)
        except OSError as error:
            # Windows'ta açık bir tanıtıcı taşımayı engeller. Dosya silinmez,
            # yerinde bırakılır; çağıran taraf durumu görsün diye hata toplanır.
            takilan.append(yol.name)
            continue
        tasinan.append(varis)
    if takilan:
        raise BackupError("Şu yedekler arşive taşınamadı: " + ", ".join(takilan))
    return tasinan


def geri_yukle(yedek: str | Path, hedef: str | Path, *, uzerine_yaz: bool = False) -> Path:
    """Yedeği **yeni** bir dosyaya geri yükle; kaynak yedeğe dokunma.

    ``hedef`` var olan bir dosyaysa ve ``uzerine_yaz`` verilmediyse hata verir:
    kampanya veritabanının üzerine kazara yazılmasını engeller.
    """
    yedek = Path(yedek)
    hedef = Path(hedef)
    if not yedek.is_file():
        raise BackupError(f"Yedek bulunamadı: {yedek}")
    if yedek.resolve() == hedef.resolve():
        raise BackupError("Kaynak ve hedef aynı dosya olamaz")
    if hedef.exists() and not uzerine_yaz:
        raise BackupError(f"Hedef zaten var: {hedef}")
    if not integrity_ok(yedek):
        raise BackupError(f"Yedek bütünlük kontrolünden geçmedi: {yedek}")

    hedef.parent.mkdir(parents=True, exist_ok=True)
    # Bozuk bir hedefe SQLite bağlanamaz ("file is not a database"); üzerine yazma
    # açıkça istendiyse önce kaldırılır, aksi hâlde aşağıdaki kontrol hata verirdi.
    if hedef.exists() and uzerine_yaz:
        hedef.unlink()
    try:
        with closing(sqlite3.connect(yedek)) as src, closing(sqlite3.connect(hedef)) as dst:
            src.backup(dst)
            dst.commit()
    except sqlite3.Error as error:
        raise BackupError(f"Geri yükleme başarısız: {error}") from error

    if not integrity_ok(hedef):
        raise BackupError(f"Geri yüklenen dosya bütünlük kontrolünden geçmedi: {hedef}")
    return hedef


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Vaelthar kampanya veritabanı yedeği")
    parser.add_argument("kaynak", type=Path, help="Yedeklenecek .sqlite dosyası")
    parser.add_argument("--dizin", type=Path, default=None, help="Yedek klasörü (varsayılan: depo dışı)")
    parser.add_argument("--tut", type=int, default=VARSAYILAN_TUT)
    parser.add_argument("--dogrula", type=Path, help="Yalnızca bu yedeğin bütünlüğünü kontrol et")
    args = parser.parse_args(argv)

    if args.dogrula is not None:
        print("ok" if integrity_ok(args.dogrula) else "bozuk", flush=True)
        return 0 if integrity_ok(args.dogrula) else 1

    try:
        yol = yedek_al(args.kaynak, args.dizin, tut=args.tut)
    except BackupError as error:
        print(f"HATA: {error}", flush=True)
        return 1
    print(f"yedek: {yol}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
