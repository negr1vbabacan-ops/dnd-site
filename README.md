# Vaelthar — D&D 5e (2024) AI Dungeon Master

Türkçe, ses öncelikli, çok oyunculu (2–4 oyuncu) bir masa üstü rol yapma deneyimi.
Sunucu otoriter durumu (zar, HP, sahne kuralları) Python/FastAPI tarafında tutulur; istemci
tarayıcıda çalışır ve mikrofon/konuşma ile oynanır.

Bu depo, projenin **herkese açık paylaşılabilir geliştirme alt kümesidir**: uygulama kodu,
testler, kurulum dosyaları ve proje belgeleri. Özel arşivler, sohbet kayıtları, kişisel
veriler ve üçüncü taraf materyaller depoya dahil edilmemiştir (bkz. `DEPO_KAPSAMI.md`).

## Yapı

| Yol | İçerik |
| --- | --- |
| `PROJECT/` | Oynanabilir dilim: `room_app.py` (FastAPI + WebSocket), `game_store.py`, `rules_room.py`, `adventure.py`, `world_clock.py`, `memory_store.py`, DM/ses adaptörleri (`cloud_dm.py`, `gemini_voice.py`, `fish_voice.py`, `voice_output.py`), arayüz (`room.html`, `room.css`, `room.js`, `room-mic.js`, `room-voice.js`) |
| `PROJECT/tests/` | Python `unittest` paketi + tarayıcı ses katmanı için `node --test` dosyası |
| `PROJECT/WORLDS/` | Dünya/şablon belgeleri |
| `PROJECT/audio/` | Uygulamanın yerel Türkçe TTS ile ürettiği örnek ses klipleri |
| `tools/` | LAN HTTPS prova başlatıcısı, ses ölçüm betiği, taşınabilir yedekleme |
| `CURRENT_STATE.md` | Son doğrulanan durum ve açık blokajlar (tek yetkili durum kaydı) |

## Kurulum

Windows, Python 3.12 ve Node.js (yalnız tarayıcı testi için) gerekir.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\PROJECT\requirements.txt
```

`winrt-Windows.Media.SpeechSynthesis` yalnız Windows'ta kurulur; yerel Türkçe ses için
sistemde Türkçe bir ses paketi bulunmalıdır.

## Çalıştırma

Tek tık deneme (LAN HTTPS + geçici veritabanı + tarayıcı probu):

```powershell
.\tools\Start-Vaelthar-Playtest.cmd --check
.\tools\Start-Vaelthar-Playtest.cmd
```

Tek tık güncelle + başlat (önerilen; eski sunucuyu kapatır, `git pull --ff-only`, bağımlılık ve `.env` denetimi, sürüm satırı, kapanınca yeniden başlat menüsü):

```cmd
cd /d "C:\Users\negr1\Documents\ChatGPT\vaelthar-temiz"
tools\Vaelthar-Guncelle-Baslat.cmd
tools\Masaustu-Kisayolu-Olustur.cmd
```

`--dry-run` hiçbir şey değiştirmeden raporlar, `--no-update` git adımını atlar. `tools\Vaelthar-Gelistirici-Modu.cmd` `.py` değişince sunucuyu yeniden başlatır; prova odaları geçici veritabanında olduğu için her yeniden başlatmada sıfırlanır, oyun sırasında kullanma.

Doğrudan sunucu:

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn room_app:app --host 0.0.0.0 --port 8765
```

Ayrıntılı akış ve iki cihazlı prova adımları için `PROJECT/START_ROOM.md`.

## Ortam değişkenleri

Anahtarlar depoya **konmaz**; `.env.example` dosyasını kopyalayıp kendi anahtarınızı yerel
ortamda tanımlayın. Sağlayıcılar isteğe bağlıdır: anahtar yoksa yerel Türkçe TTS ve yerel
kural motoru çalışmaya devam eder.

| Değişken | Amaç |
| --- | --- |
| `GEMINI_API_KEY` | Gemini DM/anlatım sağlayıcısı (isteğe bağlı) |
| `VAELTHAR_FREE_TIER` | Ücretsiz hesap onayı, virgülle (`gemini,groq,openrouter`); listede olmayan sağlayıcı hiç çağrılmaz. Kalıcı yeri `PROJECT/.env` (ortam değişkeni, `PROJECT/.env`, kök `.env`, eski özel dosya sırasıyla okunur) |
| `VAELTHAR_CHARON` | Charon anlatım hattı (`yes`) |
| `GROQ_API_KEY` | Ücretsiz DM zincirinin 2. halkası (Groq ücretsiz plan) |
| `OPENROUTER_API_KEY` | Ücretsiz DM zincirinin 3. halkası; yalnız `:free` modeller |
| `VAELTHAR_DM_CHAIN`, `VAELTHAR_<SAĞLAYICI>_MODELS` | İsteğe bağlı zincir sırası ve model listesi ([API_REGISTRY](PROJECT/API_REGISTRY.md#ücretsiz-dm-zinciri)) |
| `FISH_AUDIO_API_KEY`, `FISH_AUDIO_FREE_CONFIRMED`, `FISH_AUDIO_VOICE_IDS` | Fish ses adaptörü (ücretsiz pencere + yerel yedek) |

## Testler

Testler `PROJECT` dizininden çalıştırılır (modüller kök dizinden import edilir):

```powershell
Set-Location .\PROJECT
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
node --test tests/room-voice.test.cjs
```

## Kapsam notu

- Görsel/sanat dosyaları ve müzik listeleri telif ve kişisel veri nedeniyle bu depoda yoktur.
- Üçüncü taraf D&D referans taramaları, sohbet arşivleri ve yerel veritabanları depoda yoktur.
- Eksiklerin tam listesi ve neyin nereden sağlanacağı `DEPO_KAPSAMI.md` dosyasındadır.
