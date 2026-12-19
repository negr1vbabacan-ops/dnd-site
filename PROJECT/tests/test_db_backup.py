# -*- coding: utf-8 -*-
"""Yedekleme ve geri yükleme doğrulaması.

Her test kendi geçici dizininde çalışır; canlı kampanya veritabanına hiç
dokunulmaz. Gerçek veritabanı yolu bu dosyada hiçbir yerde sabit değildir.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import db_backup
from game_store import GameStore


def _doldur(yol: Path) -> None:
    """Gerçek şemayı kur ve okunabilir örnek kayıtlar ekle."""
    store = GameStore(yol)
    kapsam = json.dumps(["vaelthar", "kamp", "seans1", "alley"])
    with store._transaction(write=True) as db:
        db.execute(
            "INSERT INTO scenes(scope, visible_to, active_player, hp, armor_class,"
            " attack_modifier, damage_on_hit, checkpoint_hp) VALUES (?,?,?,?,?,?,?,?)",
            (kapsam, json.dumps(["onur"]), "onur", 12, 15, 3, 4, 12),
        )
        for i, metin in enumerate(("Denetim: kapıyı dinliyorum.", "Denetim: geri çekiliyorum."), 1):
            db.execute(
                "INSERT INTO table_messages(scope, author, request_key, text) VALUES (?,?,?,?)",
                (kapsam, "onur", f"anahtar-{i}", metin),
            )


def _sahte_gecerli_yedek(dizin: Path, ad: str) -> Path:
    """Sadece döndürme mantığını sınamak için geçerli bir SQLite dosyası üret."""
    yol = dizin / ad
    yol.parent.mkdir(parents=True, exist_ok=True)
    # Bağlantı açıkken Windows dosyayı taşımaya izin vermez: açıkça kapatılır.
    db = sqlite3.connect(yol)
    try:
        db.execute("CREATE TABLE t(x INTEGER)")
        db.execute("INSERT INTO t VALUES (1)")
        db.commit()
    finally:
        db.close()
    return yol


class YedekGeriYuklemeTestleri(unittest.TestCase):
    def setUp(self):
        self._dizin = tempfile.TemporaryDirectory()
        self.addCleanup(self._dizin.cleanup)
        self.kok = Path(self._dizin.name)
        self.kaynak = self.kok / "campaign.sqlite"
        self.yedek_dizini = self.kok / "backups"
        _doldur(self.kaynak)

    # ---------------------------------------------------------------- yedek + geri yükleme
    def test_yedek_ve_geri_yukleme_kayitlari_korur(self):
        once = db_backup._sayimlar(self.kaynak)
        self.assertEqual(once["scenes"], 1)
        self.assertEqual(once["table_messages"], 2)

        yedek = db_backup.yedek_al(self.kaynak, self.yedek_dizini)

        self.assertTrue(yedek.is_file())
        self.assertGreater(yedek.stat().st_size, 0)
        self.assertTrue(db_backup.integrity_ok(yedek))
        self.assertEqual(db_backup._sayimlar(yedek), once)

        hedef = self.kok / "geri" / "campaign.sqlite"
        db_backup.geri_yukle(yedek, hedef)

        self.assertTrue(hedef.is_file())
        self.assertTrue(db_backup.integrity_ok(hedef))
        self.assertEqual(db_backup._sayimlar(hedef), once)

        # Kaynak veritabanı değişmedi.
        self.assertEqual(db_backup._sayimlar(self.kaynak), once)

        # Gerçek şema üzerinden okunabiliyor mu: geri yüklenen dosya bir GameStore'a açılabilir.
        store = GameStore(hedef)
        with store._transaction() as db:
            satirlar = db.execute("SELECT text FROM table_messages ORDER BY id").fetchall()
        self.assertEqual([r["text"] for r in satirlar],
                         ["Denetim: kapıyı dinliyorum.", "Denetim: geri çekiliyorum."])

    def test_yedek_kaynak_dosyanin_uzerine_yazmaz_ve_ayri_ad_uretir(self):
        ilk = db_backup.yedek_al(self.kaynak, self.yedek_dizini)
        ikinci = db_backup.yedek_al(self.kaynak, self.yedek_dizini)
        self.assertNotEqual(ilk, ikinci)
        self.assertTrue(ilk.is_file() and ikinci.is_file())
        self.assertEqual(db_backup._sayimlar(self.kaynak)["table_messages"], 2)

    # ---------------------------------------------------------------- döndürme
    def test_dondurme_son_yediyi_tutar_ve_yabanci_dosyaya_dokunmaz(self):
        for i in range(9):
            _sahte_gecerli_yedek(self.yedek_dizini, f"vaelthar-campaign-2026010{i + 1}-120000.sqlite")
        yabanci = [_sahte_gecerli_yedek(self.yedek_dizini, "benim-kopyam.sqlite"),
                   self.yedek_dizini / "notlar.txt"]
        yabanci[1].write_text("elle konulmus not", encoding="utf-8")

        tasinan = db_backup.dondur(self.yedek_dizini, tut=7)

        kalan = [p.name for p in self.yedek_dizini.iterdir()
                 if p.is_file() and db_backup.AD_DESENI.match(p.name)]
        self.assertEqual(len(kalan), 7)
        self.assertEqual(len(tasinan), 2)
        for yol in tasinan:
            self.assertTrue(yol.is_file())
            self.assertEqual(yol.parent.name, "arsiv")
        # Yabancı dosyalar yerinde ve sağlam.
        for yol in yabanci:
            self.assertTrue(yol.is_file())

    def test_dondurme_bozuk_yedegi_saymaz(self):
        for i in range(3):
            _sahte_gecerli_yedek(self.yedek_dizini, f"vaelthar-campaign-2026020{i + 1}-120000.sqlite")
        bozuk = self.yedek_dizini / "vaelthar-campaign-20260209-120000.sqlite"
        bozuk.write_bytes(b"bu bir sqlite dosyasi degil")
        self.assertFalse(db_backup.integrity_ok(bozuk))

        db_backup.dondur(self.yedek_dizini, tut=2)

        kalan = [p.name for p in self.yedek_dizini.iterdir()
                 if p.is_file() and db_backup.AD_DESENI.match(p.name)]
        self.assertEqual(len(kalan), 3)  # 2 geçerli + 1 bozuk yerinde
        self.assertIn(bozuk.name, kalan)

    # ---------------------------------------------------------------- hata yolları
    def test_basarisiz_yedek_eski_yedekleri_silmez(self):
        eski = db_backup.yedek_al(self.kaynak, self.yedek_dizini)
        once = {p.name for p in self.yedek_dizini.iterdir() if p.is_file()}
        gercek = db_backup.integrity_ok

        def sahte(yol):
            yol = Path(yol)
            # Kaynak gerçek kontrolünden geçsin; yeni üretilen yedek geçmesin.
            if yol.parent == self.yedek_dizini and db_backup.AD_DESENI.match(yol.name):
                return False
            return gercek(yol)

        with patch.object(db_backup, "integrity_ok", side_effect=sahte):
            with self.assertRaises(db_backup.BackupError):
                db_backup.yedek_al(self.kaynak, self.yedek_dizini)

        sonra = {p.name for p in self.yedek_dizini.iterdir() if p.is_file()}
        self.assertEqual(sonra, once)          # eski yedek duruyor
        self.assertTrue(eski.is_file())
        self.assertEqual(len(sonra), 1)        # yarım dosya bırakılmadı
        self.assertEqual(db_backup._sayimlar(self.kaynak)["table_messages"], 2)

    def test_bozuk_kaynaktan_yedek_alinmaz(self):
        bozuk = self.kok / "bozuk.sqlite"
        bozuk.write_bytes(b"sqlite degil")
        with self.assertRaises(db_backup.BackupError):
            db_backup.yedek_al(bozuk, self.yedek_dizini)
        self.assertFalse(self.yedek_dizini.exists() and any(self.yedek_dizini.iterdir()))

    def test_geri_yukleme_var_olan_hedefe_yazmaz(self):
        yedek = db_backup.yedek_al(self.kaynak, self.yedek_dizini)
        hedef = self.kok / "geri" / "campaign.sqlite"
        db_backup.geri_yukle(yedek, hedef)
        with self.assertRaises(db_backup.BackupError):
            db_backup.geri_yukle(yedek, hedef)
        with self.assertRaises(db_backup.BackupError):
            db_backup.geri_yukle(yedek, yedek)

    def test_geri_yukleme_uzerine_yaz_acikca_verilirse_calisir(self):
        yedek = db_backup.yedek_al(self.kaynak, self.yedek_dizini)
        hedef = self.kok / "geri" / "campaign.sqlite"
        db_backup.geri_yukle(yedek, hedef)
        hedef.write_bytes(b"bozuldu")
        self.assertFalse(db_backup.integrity_ok(hedef))
        db_backup.geri_yukle(yedek, hedef, uzerine_yaz=True)
        self.assertTrue(db_backup.integrity_ok(hedef))
        self.assertEqual(db_backup._sayimlar(hedef)["table_messages"], 2)


if __name__ == "__main__":
    unittest.main()
