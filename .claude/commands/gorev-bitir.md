---
description: Görevi kapat — testler, durum kaydı, değişiklik kaydı, rapor
---

Mevcut görevi `AGENTS.md` kurallarına göre kapat:

1. Depo kökünden üç zorunlu kontrolü çalıştır ve gerçek sayıları not et:
   - `python -m pytest -q -rs`
   - `node --test PROJECT/tests/*.test.cjs`
   - `python3 tools/check_forbidden_files.py`
   Bir test başarısızsa dur, düzeltmeden kapatma ve durumu bildir.
2. `CURRENT_STATE.md`'yi güncelle: tarih, yapılan değişiklik, gerçek test sayıları, hangi
   ortamda çalıştırıldığı (Windows / Linux bulut). Fiziksel/oyuncu kabulü yapılmadıysa
   "doğrulanmadı" olarak bırak.
3. `PROJECT/CHANGELOG.md` başına kısa, tarihli bir girdi ekle (mevcut biçimle aynı).
4. Yedek: Windows'taysan kökten `python -B tools/backup.py` çalıştır ve doğrula; Linux/bulut
   oturumundaysan çalıştırma, raporda belirt.
5. Değişiklik `feat/kamikaze-v10`'a PR olarak gider; `main`'e push/merge yok.
6. Kısa Türkçe rapor: ne değişti, test sonuçları, doğrulanmayanlar. Sıradaki iş belliyse sormadan devam et.

$ARGUMENTS
