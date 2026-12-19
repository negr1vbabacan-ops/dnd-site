---
description: Görevi kapat — testler, durum kaydı, değişiklik kaydı, rapor
---

Mevcut görevi `AGENTS.md` kurallarına göre kapat:

1. Testleri `PROJECT/` dizininden çalıştır ve gerçek sayıları not et:
   - `python -B -m unittest discover -s tests`
   - `node --test tests/room-voice.test.cjs`
   Bir test başarısızsa dur, düzeltmeden kapatma ve durumu bildir.
2. `CURRENT_STATE.md`'yi güncelle: tarih, yapılan değişiklik, gerçek test sayıları, hangi
   ortamda çalıştırıldığı (Windows / Linux bulut). Fiziksel/oyuncu kabulü yapılmadıysa
   "doğrulanmadı" olarak bırak.
3. `PROJECT/CHANGELOG.md` başına kısa, tarihli bir girdi ekle (mevcut biçimle aynı).
4. Yedek: Windows'taysan kökten `python -B tools/backup.py` çalıştır ve doğrula; Linux/bulut
   oturumundaysan çalıştırma, raporda belirt.
5. Kısa Türkçe rapor: ne değişti, test sonuçları, doğrulanmayanlar. Sonraki görevi başlatma.

$ARGUMENTS
