# Kod envanteri (21 Aralık 2026)

Plan §18'in karşılığı: repodaki her parçanın ne olduğu, kimin sahibi olduğu ve ne yapılacağı. Etiketler:
**keep** (olduğu gibi kalsın) · **fix** (bilinen eksik/hata var, düzeltilecek) · **refactor** (çalışıyor ama yapısı borç) ·
**defer** (şimdilik dokunma, sonra karar) · **delete** (güvenle silinebilir) · **unknown** (kullanımı doğrulanamadı).

Bu belge bir **anlık görüntüdür**; gerçek durum için `CURRENT_STATE.md` yetkilidir. Sayılar: `PROJECT/` 41 Python modülü (~14 bin satır),
13 JS betiği (~5,8 bin satır), 70 test dosyası (~650 test fonksiyonu; 741 pytest + 120 node testi geçiyor), 36 araç betiği (`tools/`).

## 1. Ekranlar (tarayıcı)

| Parça | Dosyalar | Not | Etiket |
| --- | --- | --- | --- |
| Lobi (oda kodu, hazır, karakter, bond, özel DM) | `room.html`, `room-lobby.js`, `room-creator*.js`, `room-data.js` | Karakter oluşturucu 1013 satır; tek dosyada çok sorumluluk | keep (creator: refactor) |
| Masa (anlatı, zar, günlük, ses) | `room.html`, `room.js` (1414 sat.), `room-dice.js`, `room-prose.js`, `room-journal.js`, `room-voice.js`, `room-mic.js` | Sinematik zar yeniden yapılıyor (3B) → `room-dice.js` değişecek | keep (dice: fix, 3B bekliyor) |
| DM paneli (kaynak, session 0, clock, anket) | `room-dm.js`, `room-reference.js`, `room-survey.js` | Yalnız DM kimliğine açılır | keep |
| Genel site + wiki | `PROJECT/site/**` (~120 HTML, `build_wiki_site.py` ile üretilir) | Üretilmiş çıktı; elle düzenlenmez. Hedef-A arayüzü 5–10 gün içinde gelecek | defer |
| Eski/ikincil görsel | `scene-art.jpg`, `karanlik-gecit.png`, `oyuncu-portreleri.png` rotaları | Dosyalar `PROJECT/art/` altında; kullanım `room.html`'de | keep |
| `room-hud.js` rotası | (dosya yoktu) | **Silindi** — ölü rota, 500 dönerdi | delete ✔ |

## 2. API uç noktaları (`room_app.py`, 75 rota)

| Grup | Uç noktalar | Etiket |
| --- | --- | --- |
| Statik/varlık | `/`, `/room*.js`, `/room.css`, `/art/*`, `/fonts/*`, `/favicon.*`, `/dunya` (site) | keep — **tekrar eden 16 JS rotası** döngüye indirilebilir (§8) |
| Lobi | `/api/lobby/{ready,private,character,bond,start}`, `/api/join`, `/api/leave` | keep |
| Durum/WS | `/api/state`, `/api/ws`, `/api/build`, `/api/seat-live` | keep |
| Masa eylemi | `/api/scenes/{id}/{table,attack,adventure-check,confirm,utterance,dialogue,memory}` | keep (`table` ~230 satır, refactor adayı) |
| Kural motoru | `/api/scenes/{id}/rules/{start,action,roll-scores,rest,offer,check,check/cancel}` | keep |
| Ses | `/api/voice/{narrator,npcs}`, `/api/stt`, `/api/scenes/{id}/{voice-floor,voice/*.wav,narration/*.wav}` | keep (Türkçe STT kalitesi: fix, yerel Whisper denenecek) |
| Dünya/DM | `/api/world/advance`, `/api/dm/{survey,session-zero,reference,clock}`, `/api/downtime`, `/api/journal` | keep |
| Oyuncu verisi | `/api/me/{data,export,delete}`, `/api/campaign/{export,delete}` | keep |
| Anket | `/api/survey` (GET/POST) | keep |

JS tarafından/test'ten hiç çağrılmayan tek `/api/` yolu: yok (yalnız bir test sabitidir). Kullanılmayan route bulunmadı; ölü olan yalnız `room-hud.js` idi.

## 3. Veritabanı tabloları (SQLite, tek kampanya dosyası; şema sürümü `schema.py`)

| Sahip modül | Tablolar | Etiket |
| --- | --- | --- |
| `game_store.py` | `scenes`, `table_messages`, `attack_permissions`, `combat_targets`, `mutations`, `state_meta`, `campaign_deaths` | keep |
| `character_memory.py` | `character_backstories`, `player_bonds`, `campaign_sessions`, `decisions`, `clock_session_ticks`, `character_retirements`, `downtime_choices`, `decision_hearsay`, `decision_callbacks` | keep (1025 satır; refactor adayı) |
| `rules_room.py` | `rules_encounters`, `rules_characters`, `rules_commands`, `rules_score_rolls`, `rules_checks`, `rules_auto_checks` | keep |
| `memory_store.py` | `memory_records` | keep |
| `lobby.py` / `local_rooms.py` | `table_lobby`, `table_lobby_phase`; `local_rooms`, `local_room_seats`, `local_room_lobby`, `local_room_members` | keep |
| `world_clock.py` | `world_clock`, `world_advances`, `world_events` | keep |
| `adventure.py`, `v4_campaign.py` | `adventure_runs`, `adventure_rolls`; `v4_campaign` | keep (v4_* adlandırması eski; unknown: `v4_` önekinin kaldırılması) |
| `schema.py` | `campaign_version_stamps` | keep |

## 4. DM / ajan modülleri

| Modül | Rol | Etiket |
| --- | --- | --- |
| `dm_turn.py`, `ollama_dm.py` (769 sat.), `cloud_dm.py` | Tur kurma, sağlayıcı zinciri (Gemini → Groq → OpenRouter `:free` → yerel), yeniden deneme | keep (`ollama_dm.py` adı yanıltıcı: asıl DM katmanı; refactor, ad değişikliği sonra) |
| `dm_audit.py`, `eval_adapter.py` | Uydurma sayı/ad, secret sızıntısı denetimi | keep |
| `dm_style.py`, `reflex.py`, `player_intent.py`, `roll_intent.py` | Üslup, niyet, otomatik zar | keep |
| `dm_turn_log.py`, `golden_conversations.py` | Tur kaydı, 20 golden conversation | keep |
| `voice_output.py`, `gemini_voice.py`, `fish_voice.py`, `server_stt.py`, `local_model.py` | TTS/STT | keep; `fish_voice` ücretsiz pencere 2026-12-31'de bitiyor → defer karar |
| `dm_acceptance.py`, `memory_acceptance.py` | Elle çalıştırılan kabul betikleri; `import` eden yok, `tools/` ve CI'dan çağrılmıyor | unknown (kullanım doğrulanacak; kullanılmıyorsa delete) |

## 5. Prompt dosyaları

Prompt metinleri ayrı dosya değil, **kod içinde**: `v4_turn.PROMPT`, `ollama_dm.py` (sistem/sahne notları + `WORLDS/vaelthar/*.md` yüklenir),
`server_stt.PROMPT_BASE`, `eval_adapter.PROMPT_LEAK_MARKERS` (sızıntı belirteçleri). Anlatım kuralları `DM_CONSTITUTION.md`, `AUTHENTICITY_DOCTRINE.md`.
Etiket: **refactor** (promptları ayrı, sürümlü dosyalara taşımak; DM kalitesi işiyle birlikte yapılmalı, şimdi yapılmadı).

## 6. Model ve dış servis çağrıları

| Servis | Modül | Kullanım | Etiket |
| --- | --- | --- | --- |
| Gemini (metin, `generativelanguage…/models`) | `cloud_dm.py` | DM birincil | keep |
| Groq (chat + STT) | `cloud_dm.py`, `server_stt.py` | DM yedek 2, STT | keep |
| OpenRouter `:free` | `cloud_dm.py` | DM yedek 3 | keep |
| Gemini TTS (`/interactions`) | `gemini_voice.py` | Anlatıcı sesi (Charon) | keep |
| Fish Audio | `fish_voice.py` | NPC sesleri | defer |
| Ollama (yerel) | `ollama_dm.py`, `local_model.py` | Çevrimdışı yedek | keep |

Tüm dış ağ çağrıları testte `VAELTHAR_BLOCK_NETWORK=1` ile engellenir. Ortam değişkenleri: `GEMINI_API_KEY`, `GROQ_API_KEY`, `FISH_AUDIO_API_KEY`,
`FISH_AUDIO_VOICE_IDS`, `VAELTHAR_{CHARON,DM_CHAIN,FREE_TIER,GEMINI_VOICE,ROLL_NARRATION,STT_MODEL,STT_TERMS,BACKUP_DIR}`.

## 7. State sahipleri

| State | Sahip | Kalıcılık |
| --- | --- | --- |
| Sahne/mesaj/mutasyon günlüğü | `GameStore` | SQLite (kampanya dosyası) |
| Karakter hafızası, kararlar, bond | `CharacterMemory` | SQLite |
| Kural/çatışma | `rules_room` | SQLite |
| Lobi, oda üyeliği | `Lobby`, `LocalRooms` | SQLite |
| Dünya saati | `world_clock` | SQLite |
| Oturum çerezi, join kodları, WS dinleyicileri, ses sırası (voice-floor), prewarm görevleri | `create_app` **kapanışı içindeki bellek durumu** | Bellekte; sunucu yeniden başlayınca kaybolur → **refactor** (kapanıştan sınıfa) |
| Tur/metrik kaydı, anket | `dm_turn_log`, `session_survey` | JSONL (`PLAYTEST_LOGS`/yerel) |

## 8. `room_app.py` bölünme planı

`room_app.py` 2470 satır; **tek `create_app()` fonksiyonu ~1800 satır** ve tüm rotalar bu kapanışın içinde (ortak `store`, `locks`, `ws_clients`,
`prewarm` durumu). Güvenli bölme sırası (her adım kendi PR'ında, testler yeşil kalarak):

1. ✔ **Yapıldı (bu PR):** 26 pydantic istek modeli `room_models.py`'ye taşındı (`room_app` içe aktarır; davranış aynı).
2. Statik rotalar: 16 elle yazılmış `/room-*.js` rotası → tek döngü + `STATIC_FILES` tablosu (~150 satır azalır). Düşük risk; **sonra** (`test_site.py` kapsıyor).
3. Rota gruplarını `APIRouter`'a ayır: `routes_static`, `routes_lobby`, `routes_data` (me/campaign/survey), `routes_dm`, `routes_rules`, `routes_voice`, `routes_table`.
   Önkoşul: kapanış durumunu `AppState` sınıfına taşımak (bağımlılık `Depends` ile). **Orta risk**; ses/WS yeniden yapılırken yapılmalı, şimdi değil.
4. `table_message` (≈230 satır) ve `notify_ws`/`narration_active` yardımcıları ayrı modüle. **Orta risk.**
5. Sunucu başlatma (`main`, `load_local_env`, `build_info`) → `server_main.py`. Düşük risk ama `tools/*.cmd` yollarını etkiler; son adım.

Bu PR'da yalnız 1. adım yapıldı: 3–4. adımlar WS/ses ve zar işleri sürerken büyük çakışma yaratır.

## 9. Bilinen hatalar ve teknik borç (backlog)

| # | Konu | Etiket |
| --- | --- | --- |
| 1 | `B023`: 18 yerde döngü değişkenini kapanışta kullanma (çoğu test); tek tek incelenmedi, lint'te kapalı | fix · sonra |
| 2 | `B905`: 11 `zip()` `strict=` olmadan; davranış değiştirebileceği için dokunulmadı | fix · sonra |
| 3 | `cloud_dm.py`, `ollama_dm.py`, `rules_room.py` dosya ortasında içe aktarma (döngüsel bağımlılık çözümü); E402 bu üç dosya için kapalı | refactor · sonra |
| 4 | `dm_acceptance.py` / `memory_acceptance.py`: çağıran yok | unknown · sonra |
| 5 | Yalnız test tarafından kullanılan üretim fonksiyonları: `character_memory.use_secret_pressure/hear/use_callback`, `d20_odds.check_odds`, `game_store.version_stamps`, `v4_turn.spend`, `v4_world_lore.search_public_lore`, `seats.live_rooms` (hiçbir üretim kodu çağırmıyor) | unknown · özellik kararı gerekir, silinmedi |
| 6 | Gerçek 2 cihazla ses kabulü, gerçek DM+mikrofon e2e: `CURRENT_STATE.md` "Açık Blokajlar" | fix · acil (ayrı iş) |
| 7 | Türkçe STT bozuk yazımda niyet kayması; yerel Whisper denemesi | fix · sonra |
| 8 | Aralıklı Gemini 503; yedek zincir var, gerçek ölçüm yok | defer |
| 9 | Zar animasyonu 2B → 3B yeniden yapım | fix · şimdi (ayrı iş) |
| 10 | `room-creator.js` 1013 satır, `room.js` 1414 satır; modülleştirme | refactor · sonra |
| 11 | Eski klasör klonları (`vaelthar-temiz` dışı) `_ARSIV-KLONLAR`'a taşınacak (kullanıcı onayladı) | fix · acil (elle) |
| 12 | JS için formatter yok (yalnız eslint hata kuralları) | defer |
| 13 | `.pytest_tmp_vaelthar` ve `PLAYTEST_LOGS` ruff'tan hariç; `tools/build_draskeld.py` tek seferlik betik, biçimlendirildi ama kalitesi düşük | defer |

## 10. Asset'ler

`PROJECT/art/` (6 `img-*` + 5 `scene-*` JPEG), `PROJECT/fonts/` (Cormorant Garamond, Source Sans 3; OFL), `PROJECT/audio/` (`darius.wav`, `dm.wav` test örnekleri; lisans "belirsiz").
Kayıt: `docs/asset-register.json` (28 kayıt, 13 sorunlu varlık); dışa açmadan önce çözülmeli. Etiket: **keep**; ses örnekleri: **unknown** (kaynağı doğrulanmalı).

## 11. Testler

| Katman | Yer | Durum |
| --- | --- | --- |
| Python birim/entegrasyon | `PROJECT/tests/` (70 dosya), `tools/test_*.py` | 741 geçti, 1 atlandı (DM sırrı tohum dosyası bilerek repoda yok) |
| JS | `PROJECT/tests/*.test.cjs` | 120 geçti |
| Gerçek tarayıcı uçtan uca | `tools/e2e_play.py` (Playwright Chromium, sahte DM/TTS/STT) | CI'da çalışır; gerçek mikrofon/DM yok |
| DM eval | `eval_scenarios/DM-001..042`, `eval_golden/GC-001..020`, `eval_audit/*` | CI'da |
| Lint | `ruff` (Python lint+format), `eslint` (JS) | **bu PR ile CI'da** |

## 12. Linter nasıl çalışır

```
cd /d "C:\Users\negr1\Documents\ChatGPT\vaelthar-temiz"
pip install ruff==0.16.9
ruff check .          :: hata denetimi
ruff check . --fix    :: güvenli otomatik düzeltme (import sırası vb.)
ruff format .         :: biçimlendirme
npm install
npm run lint:js
```

Kurallar `ruff.toml` ve `eslint.config.mjs` içinde; her kapatılan kuralın yanında nedeni yazılıdır. Toplu biçimlendirme commit'i `.git-blame-ignore-revs`
içindedir (`git config blame.ignoreRevsFile .git-blame-ignore-revs`). Not: `world_pack.json` kaynak dosya özetini içerir; Python dosyaları değişince
`python tools/build_world_pack.py` ile yeniden üretilmelidir (testler eski paketi reddeder).
