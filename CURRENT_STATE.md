# Vaelthar — Güncel Durum (20 Aralık 2026)

Bu dosya projenin tek yetkili operasyonel durum kaydıdır. Tarihsel ayrıntılar [DOCS_ARCHIVE](DOCS_ARCHIVE) ve [SOURCE_INDEX.md](SOURCE_INDEX.md) içindedir.

## Çalışan Çekirdek ve Son Doğrulamalar

- **Oynanabilir dilim:** Karanlık Geçit (`PROJECT/room_app.py`, `room.html`, `room.js`, `room-mic.js`, `room-voice.js`, `game_store.py`). Oda koduyla 2–4 oyunculu katılım/dönüş, ayrı SQLite kampanyaları, sınırlı 1. seviye karakter oluşturma (İnsan/Elf, Savaşçı/Büyücü, Muhafız/Bilge), risk zarı, sıra tabanlı savaş, dünya saati ve yerel/Gemini DM anlatımı çalışır.
- **Son düzeltmeler (`ANTIGRAVITY-007` — Nihai Ses Güvenilirliği Geçişi):**
  - `room_app.py` + `voice_output.py`: Kalıcı `narration_demanded` kaldırıldı; ön-sentez yalnız o sahnenin yetkili ve sesi açık WS dinleyicileri için çalışır (`narration_active(scene_id)`); iptal sahne kapsamlıdır (`prewarm_tasks[scene_id]`); eşzamanlı aynı ses istekleri `voice_inflight` + `shield` ile tek sentezi paylaşır; yavaş/hatalı WS istemcileri `1013` ile kapatılır ve bozuk/ikili çerçeveler güvenle yoksayılır; `split_voice_chunks` tam anlatım üzerinde konuşmacı ve duygu yönlendirmesini çözdükten sonra parçalara böler.
  - `room-voice.js` + `room-mic.js` + `room.js`: `waitForFloor` geçici ağ/HTTP hatalarında sınırlı yeniden dener; WS yeniden bağlanınca `refresh()` hemen çalışır; prefetch istekleri `AbortController` ile iptal edilir ve `URL.revokeObjectURL` ile temizlenir; mikrofon izin beklemesi (`getUserMedia`) tanıma başlatma zaman aşımından ayrıldı.
- **Yerel test ve yedek kanıtı (`ANTIGRAVITY-007` + `ANTIGRAVITY-008`):** `node --test tests/room-voice.test.cjs` **7/7**, `unittest` **101/101** geçti. Tek tıkla LAN HTTPS prova başlatıcısı ([tools/Start-Vaelthar-Playtest.cmd](tools/Start-Vaelthar-Playtest.cmd) / [tools/rehearsal_launcher.py](tools/rehearsal_launcher.py)) `--check` ile doğrulandı. Kanonik yedek (`tools/backup.py`) çalıştırıldı.
- **Güncel test sayısı (19 Aralık 2026, `feat/kamikaze-v10`, Linux bulut oturumu, Claude):** kökten `python -m pytest -q -rs` **477 geçti, 1 atlandı** (20.12, şema göçü + eşzamanlı saldırı testleri sonrası) (DM sırrı tohum dosyası bilerek repoda yok), `node --test PROJECT/tests/*.test.cjs` **84/84** (hazır karakter + species kademesi sonrası, 20.12), `tools/check_forbidden_files.py` temiz. Fiziksel/ses kabulü bu ölçümden etkilenmez; hâlâ açıktır.
- **Şema sürümü ve göç (yol haritası 3.4, 20.12):** `PROJECT/schema.py` kampanya dosyasının sürümünü `PRAGMA user_version`'da tutar (şu an **1**). Göç adımları sıralı ve her biri tek işlemde; sürümlü dosya yükseltilmeden önce yanına `goc-yedekleri/` altına doğrulanmış yedek alınır; koddan yeni dosya açılmaz (`SchemaTooNew`). Anket JSONL satırları `format` alanı taşır. Eşzamanlı komut (1.12): iki/dört oyuncu aynı anda saldırınca olaylar boşluksuz sırayla kaydedilir, öldürücü çift vuruş tek ölüm yazar (`tests/test_concurrent_commands.py`).

## Bu Hafta Biten (20 Aralık 2026 devir notu)

- Session 0 belgesi + 5 yeni DM eval senaryosu + üslup denetimi (PR 20).
- Oyuncu vitrini `/dunya` (5 sayfa + wiki) (PR 24); 26 yer sayfası ve Saltholm/Hallwyn/Marrowfen ayrıntısı (PR 40–41). Wiki kaynağı depo dışı (Beyin); siteye `tools/build_wiki_site.py` ile aktarılır.
- Kanon özeti: hook "Dünyayı ayakta tutan şey, kimsenin bilmediği bir bedel."; yıl 1328 KS = Solan Taçlar 82. yıl.

## Sıradaki Açık İşler (öncelik sırasıyla)

1. Fiziksel iki cihaz ses kabulü (kullanıcı gerekir).
2. İlk gerçek 20–30 dk arkadaş oturumu ve geri bildirim.
3. DM eval senaryoları (19) yalnız mock ile koştu; gerçek Gemini DM'e karşı (ücretsiz katman, K91 zinciri) bir kez denenmeli.
4. P0-3a/b/c kabul paketleri, S01–S22'yi koşulabilir kılmak, K4 "doğrulanmış olay" süzgeci.
5. UI işleri tasarım bekliyor (`projection["npcs"]` çizimi vb.).
6. Wiki: halklar/inançlar/kurumlar boşluk taraması.

## Açık Blokajlar ve Doğrulanmamış Alanlar

- **Fiziksel iki cihaz ses kabulü (EN YÜKSEK ÖNCELİK):** `vaelthar-retest-654d` kaydında mikrofon isteği 10,48 sn’de 200 dönmesine rağmen otomatik ses başlamamış ve kontroller kilitlenmişti. `ANTIGRAVITY-002` düzeltmesi sonrası iki fiziksel cihazda (LAN HTTPS + geçici SQLite) yeniden doğrulama henüz yapılmadı.
- **Ses hedefleri:** İlk duyulabilir ses `<2.000 ms` ve uzaktan kesme `<300 ms` akustik olarak kanıtlanmadı; Charon hattı korunuyor.
- **DM / Sağlayıcı:** Doğrudan DM kimlik/sahne sorularında doğruluk kısmi; canlı Gemini çağrılarında aralıklı HTTP 503 görülebiliyor. 19.12: ücretsiz yedek zinciri (Gemini → Groq → OpenRouter `:free`, K91) kodda ve ağsız testlerde hazır; Groq ve OpenRouter ile **canlı tur ve Türkçe eval yapılmadı**.
- **Gerçek arkadaş oturumu:** 20–30 dakikalık gerçek multiplayer deneyim ve oynanış geri bildirimi henüz toplanmadı.

## Korunan Yaratıcı Vizyon ve Ertelenen Kapsam

89 gereksinim ve sonradan eklenen tüm yaratıcı hedefler ([REQUIREMENTS_MATRIX.md](PROJECT/REQUIREMENTS_MATRIX.md)) geçerlidir; ertelenenler iptal edilmemiştir:
- Uzman DM doğaçlaması, psikolojik derinlikli NPC’ler, organik mizah, dinamik yoldaşlar, yaşayan dünya ve bağımsız uyanmayı bekleyen (dormant) hikâyeler.
- *Küllerin Mirası* ve *Kırık Gök* evren kanonu, özgün kültürler/diller/dinler/tarih, 50 türlük genişleme önerisi (`ACCIO_WORKSPACE/SPECIES_EXPANSION_PROPOSAL.md`, henüz kanon değil), sinematik müzik/efekt/harita/portre.
- **Accio destek envanteri:** `SPECIES_2024.json` (9 tür), `CLASSES_2024.json` (12 sınıf), `IMAGE_INDEX.json` + 19 referans görseli (oyuna entegre edilmedi, salt okunur).
