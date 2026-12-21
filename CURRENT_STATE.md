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

- **DM çıktı denetimi + world pack (21.12):** `PROJECT/dm_audit.py` (uydurma mekanik sayı, çözülmemiş olay sonucu, lore dışı özel ad, secret sızıntısı; 1 yeniden dene, sonra `local_dm` şablonu) `make_dm` içinde; `WORLDS/vaelthar/CANON.md` → `world_pack.json` (`tools/build_world_pack.py`, çelişen hard canon üretimi durdurur). Ölçüm: `tools/dm_audit_eval.py` (33 temiz anlatımda 0 yanlış pozitif, 24 uydurmada 24 yakalama; küçük derlem). Gerçek modelle canlı denetim yok: yanlış pozitif oranı gerçek oturum günlüğüyle (`PLAYTEST_LOGS`, `audit` alanı) ölçülmeli. Ayrıntı `PROJECT/CHANGELOG.md`.
- **Sinematik zar + epik metin (21.12):** `room-dice.js`, `room-prose.js`; ayrıntı `PROJECT/CHANGELOG.md`. Gerçek dokunmatik cihazda ve gerçek DM isteğiyle oynanmadı; yalnız Chromium (masaüstü + 390 px) ve testlerle doğrulandı.
- **Oyuncu niyetinden otomatik zar (21.12):** `PROJECT/roll_intent.py` + `rules_room.offer_auto`; "Insight zarı atmak istiyorum" gibi açık istek kontrolü hemen açar, eylem ipucunda zar kararını aynı DM çağrısı verir, sonucu motor belirler, zar sonrası DM tek ek çağrıyla anlatır. Test: kökten pytest **541 geçti, 1 atlandı**, node **99/99**. Gerçek sesle ve gerçek modelle oynanmadı.
- **Masa düzeltmeleri (21.12):** PR 53/54 eski klasörlerde yoktu (kök neden); sürüm izi (`/api/build`, ekran köşesi, başlangıç satırı), STT toleranslı zar niyeti, Space odak düzeltmesi, DM netleştirme sırası. Chromium ile doğrulandı; gerçek sesle ve fiziksel cihazla denenmedi.
- **Oynama turu düzeltmeleri (21.12):** F5 masada tutar, zarda çift tık sonucu gizlemez, öncü ayrılınca dönüş kodu menüde hazır; e2e `return` senaryosu (Chromium, sahte DM; Linux bulut). Gerçek model, ses ve fiziksel cihazla doğrulanmadı.
- **Sözle savaş başlatma (21.12):** `PROJECT/combat_intent.py`; kesin saldırı sözü haydutla inisiyatifi başlatır, sırası gelenin hamle formu açılır. pytest, node ve Chromium (sahte DM) geçti; gerçek model, mikrofon ve fiziksel cihazla doğrulanmadı.
- **Metrik paneli + golden conversation (21.12):** `tools/metrics_panel.py` (p50/p95, yedek/audit/tekrar/hata oranları, kırmızı eşik; yerel HTML, yalnız DM) ve `PROJECT/eval_golden/GC-001..020` (`tools/golden_conversations.py`, sahte model, her CI'da pytest). `tools/e2e_play.py` puan kartına "Golden konuşmalar" ve "Metrikler" kategorileri eklendi. Gerçek prova kaydıyla panel ve gerçek modelle golden (`--live`) henüz koşulmadı.

- **Oyuncu verisi dışa aktarma/silme (21.12):** `PROJECT/player_data.py`, `PROJECT/PLAYER_DATA.md`; lobi ve masadaki "Verilerim" düğmesi. Gerçek Chromium e2e (`--only data`) geçti; gerçek iki cihazla ve gerçek oyuncuyla denenmedi. Yedek geri yükleme provası ayrı iş.
- **Kod envanteri + linter (21.12):** `docs/KOD-ENVANTERI.md`, `ruff.toml`, `eslint.config.mjs`, CI "Lint" işi; `room_models.py` ayrıldı. Python dosyası değişince `python tools/build_world_pack.py` gerekir.
- **NPC kartları (22.12):** `npc_profiles.py`, `NPC_PROFILES.json`; üç kademe, muhatap notu, figürandan Tanıdık'a yükselme. Canlı karşılaştırma: `tools/npc_scene_eval.py`. Açık: sahnede kayıtlı olmayan kişi yükselemez; NPC'ler zamanla yer değiştirmez; oyuncu kabulü yok.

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
