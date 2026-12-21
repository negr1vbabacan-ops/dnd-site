# Vaelthar — Gemini S+ Leap 02

Bu paket, `S+ Leap 01` üzerine şu 4 tamamlayıcı geliştirmeyi ekler:

1. `PROJECT/room_app.py`: `build_turn(..., v4_public_context=v4_public_context(store, scene))` bağlantısı kuruldu. Artık her oyuncu turunda `dm_turn` ve `ollama_dm` canlı, oyuncu-güvenli V4 konum, takvim, açık söylenti ve kapalı NPC listesini doğrudan alır.
2. `PROJECT/v4_campaign.py`: `adjudicate()` içindeki `rent` ve `rest` ekonomik işlemleri `economy_log` (son 15 kayıt) olarak SQLite'a kalıcı kaydedilir ve `projection()` içinde `recent_economy` olarak hem oyuncuya (kendi işlemleri) hem DM'e sunulur.
3. `PROJECT/room-journal.js`, `PROJECT/room.css`, `PROJECT/tests/room-journal.test.cjs`: Defter arayüzünde kurum saatleri için segmentli görsel kutular (`.journal-clock-seg`), dünya rehberi ve kalıcı son ekonomi işlemleri (`.journal-economy`) görünümü ve stili eklendi.
4. `PROJECT/eval_adapter.py` & `PROJECT/tests/test_v4_splus_leap02.py`: Claude'un `DM-001`–`DM-012` senaryoları için deterministik Velutan / `DM_SECRETS` / görünürlük doğrulayıcı adaptör ve 5 yeni birim testi eklendi.
