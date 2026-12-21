# Vaelthar — Kalıcı Geliştirme Kuralları

Bu proje Türkçe, ses öncelikli, çok oyunculu (2–4 oyuncu) D&D 5e 2024 AI Dungeon Master deneyimidir. Kanonik geliştirme dizini [PROJECT](PROJECT) altındadır.

## Varsayılan Bağlam Girişi (Yalnız 3 Dosya)

Yeni oturumda yalnızca şu 3 dosyayı oku; derin belgeleri yalnız görev gerektirdiğinde aç:
1. [AGENTS.md](AGENTS.md) — Kalıcı kurallar, mimari sınırlar ve ekip düzeni.
2. [CURRENT_STATE.md](CURRENT_STATE.md) — Tek yetkili operasyonel durum.
3. [PROJECT/NEXT_TASK.md](PROJECT/NEXT_TASK.md) — Sıradaki tek aktif görev ve kabul ölçütü.

## Ekip ve Otonomi

- **ChatGPT:** Ürün vizyonu, yaratıcı yön, stratejik koordinasyon ve oyuncu deneyimi değerlendirmesi.
- **Claude (Claude Code):** Birincil geliştirici ve teknik lider (19.12.2026 itibarıyla). Ayrıntı: [CLAUDE.md](CLAUDE.md).
- **Codex:** Yedek uygulama ajanı (kota açıldığında; eşzamanlı çakışan dosya düzenlemesi yok).
- **Accio:** Yalıtılmış oyun içeriği/lore üretimi (bu depoda yok).
- **Qodo:** Yalnız yüksek riskli değişikliklerde bağımsız kod inceleme.
- **Antigravity:** Kullanılmıyor (19.12.2026). `CURRENT_STATE.md` ve `PROJECT/NEXT_TASK.md` içindeki `ANTIGRAVITY-*` kayıtları tarihsel kanıttır, güncel iş emri değildir.
- Tek seferde **tek aktif geliştirme görevi** ve **tek birincil uygulama ajanı** çalışır.

## Mimari Değişmezler

- **Sunucu otoriter durum:** Zar, HP, saldırı izni, sahne kuralları ve `idempotency_key` sunucuda (`game_store.py`, `rules_room.py`) kesinleşir.
- **Epistemik izolasyon:** Gizli sahneler, oyuncu görünürlüğü (`visible_to_players`) ve DM bilgisi sızdırılmaz.
- **Taşıma / alan ayrımı:** HTTP/WebSocket katmanı (`room_app.py`) HTML/UI yerine domain komutları ve projeksiyonlar taşır.
- **Sağlayıcı adaptör sınırı:** DM, STT ve TTS (`cloud_dm.py`, `gemini_voice.py`, `fish_voice.py`) arayüz arkasına yalıtılır; Charon ve çalışan yerel yedekler korunur.
- **Spekülatif göç yok:** Ölçülen bir darboğaz olmadan React/TypeScript, LiveKit veya Docker’a geçilmez.

## Operasyonel Kurallar

- Tek başına `+`: yarım kalan mevcut görevi baştan başlatmadan sürdür.
- `!` öneki: yalnız gerçek kullanıcı müdahalesi gerektiğinde kullan (ürün/kanon/kural değişikliği, ücretli servis, fiziksel test, yıkıcı/geri döndürülemez işlem).
- **Ücretli API yok:** İzinsiz ücretli API, otomatik ücretli yedek veya abonelik kullanılmaz; gizli anahtarlar yerelde kalır.
- **89 gereksinim korunur:** Ertelenen özellikler iptal edilmiş sayılmaz ([REQUIREMENTS_MATRIX.md](PROJECT/REQUIREMENTS_MATRIX.md)).
- **Teknik test != oyuncu deneyimi:** Geçen birim testleri gerçek oyuncu veya fiziksel cihaz kabulü sayılmaz.
- **Skill kullanımı:** Varsayılan olarak `ponytail`, `karpathy-guidelines`, `context-engineering`; diğerleri yalnız gerektiğinde. `caveman` yalnızca geliştirici raporlarında kullanılır, DM/NPC metnine sızdırılmaz.
- **Ortak Beyin (depo dışı, yerel):** Yalnızca destekleyici geliştirici hafızası ve erişim katmanıdır; repo ve `CURRENT_STATE.md` tek gerçek kaynaktır. Oyun içi `MEMORY_ENGINE` ile kesinlikle ayrı tutulur.
- **Yedekleme:** Kod/belge değiştiren her görev sonunda bu kökten `python -B .\tools\backup.py` (veya ortam Python’ı) çalıştırılır ve doğrulanır.
- **Dal ve PR:** Kod işi `feat/kamikaze-v10`'dan dallanır ve o dala PR olarak gelir; `main`'e doğrudan push veya merge yok.
- **Depo sınırı:** DM sırları, `.env`, gerçek API anahtarları, `.sqlite`/`.db` ve ses kayıtları depoya girmez (`tools/check_forbidden_files.py`).
- **Dil:** Türkçe; yerleşik D&D/oyun terimleri İngilizce (hook, background, bond, session 0, DM, clock).
- Kısa, net Türkçe rapor ver ve görev bitince sonraki görevi otomatik başlatma.

## Derin Kaynak Haritası (Yalnız Gerektiğinde)

> Public depoda `ACCIO_WORKSPACE`, `SOURCE_INDEX.md` ve `DOCS_ARCHIVE` **yoktur** (yalnız yerel makinede); bkz. [DEPO_KAPSAMI.md](DEPO_KAPSAMI.md).

- Gereksinimler & yol haritası: [PROJECT/REQUIREMENTS_MATRIX.md](PROJECT/REQUIREMENTS_MATRIX.md) · [PROJECT/ROADMAP.md](PROJECT/ROADMAP.md)
- Mimari & motorlar: [PROJECT/ARCHITECTURE.md](PROJECT/ARCHITECTURE.md) · [PROJECT/DM_CONSTITUTION.md](PROJECT/DM_CONSTITUTION.md) · [PROJECT/MEMORY_ENGINE.md](PROJECT/MEMORY_ENGINE.md) · [PROJECT/VOICE_ENGINE.md](PROJECT/VOICE_ENGINE.md)
- Yaratıcı evren & içerik: [PROJECT/WORLDS](PROJECT/WORLDS) · [ACCIO_WORKSPACE](ACCIO_WORKSPACE) · [SOURCE_INDEX.md](SOURCE_INDEX.md)
- Arşivlenen eski devir/kural belgeleri: [DOCS_ARCHIVE](DOCS_ARCHIVE)
