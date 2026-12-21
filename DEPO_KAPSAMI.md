# Depo kapsamı — ne var, ne yok, ne gerekiyor

Bu dosya, depoya **alınanları**, bilinçli olarak **dışarıda bırakılanları** ve uygulamanın
tam olarak çalışması için sonradan **elle sağlanması gerekenleri** listeler.

## 1. Alınan

- `PROJECT/` uygulama kodu: 20 Python modülü, 5 arayüz dosyası, `requirements.txt`,
  `tests/` (15 dosya), `WORLDS/`, `audio/` (2 klip; uygulamanın kendi yerel TTS çıktısı).
- `PROJECT/` proje belgeleri: mimari, DM anayasası, kural/motor/dünya/ses belgeleri, yol haritası,
  gereksinim matrisi, karar kaydı, değişiklik günlüğü, kurulum belgesi.
- `tools/`: LAN HTTPS prova başlatıcısı (`rehearsal_launcher.py`), `Start-Vaelthar-Playtest.cmd`,
  başlatıcı testi, ses ölçüm betiği (`voice_benchmark.py`), taşınabilir yedekleme (`backup.py`).
- `README.md`, `AGENTS.md` (yerel mutlak yol içermeyecek şekilde düzenlendi), `CURRENT_STATE.md`,
  `.gitignore`, `.env.example`.

## 2. Dışarıda bırakılan (ve nedeni)

| Öğe | Boyut | Neden dışarıda |
| --- | --- | --- |
| `PROJECT/REFERENCES/` (61 JPG + belgeler) | 12,8 MiB | Görseller WhatsApp üzerinden gelen üçüncü taraf/kopya materyal (`GORSel_KAYNAK.json` kaynakları gösteriyor); telif ve kişisel veri riski |
| `PROJECT/art/` (2 PNG) | 5,6 MiB | Kaynağı doğrulanamadı (üretici/ehliyet bilgisi yok) — "emin değilsen dışarıda bırak" kuralı |
| `PROJECT/SOURCE/` (4 MD) | 352 KiB | Eski sohbet arşivi dökümleri |
| `PROJECT/MUSIC_REGISTRY.json` | 7 KB | Kişisel Spotify profil bağlantısı ve başkasına ait çalma listeleri |
| `PROJECT/AVENOXBRAIN-*.md` (17 dosya) | 179,7 KB | Özel görev/denetim raporları |
| `AG005-PROVA.md`, `VAELTHAR-TWO-DEVICE-VOICE-ACCEPTANCE-2026-12-13.md`, `TASK-008-R1-KAYNAK-DURUMU.md` | 27,2 KB | Özel test/geçiş raporları |
| `PROJECT/BACKUPS/`, kök `BACKUPS/`, `MASTER_ARCHIVE.zip` | — | Yedek arşivleri |
| `DATA/rehearsal.sqlite` | 164 KB | Yerel veritabanı (prova kaydı) |
| `work/` | 311 MB | Çalışma artefaktları, geçici çıktılar, denetim dosyaları |
| `DESIGN-ARCHIVE/` | 249 MB | Tarayıcı profilleri ve ekran görüntüleri |
| `CODEX_HISTORY/` | 16,9 MB | Sohbet geçmişi arşivi |
| `SOURCES/` | 30,5 MB | Kaynak arşivleri (ZIP) |
| `DOCS_ARCHIVE/`, `ACCIO_WORKSPACE/`, `RESEARCH/`, `DND-AI-DM/` | 3,4 MB | Eski devir belgeleri, ajan çalışma alanı, görsel indeksleri |
| `.venv/`, `__pycache__/`, `.idea/` | — | Yeniden üretilebilir / kişisel IDE ayarları |
| `MANIFEST.sha256`, `ARCHIVE_MANIFEST.json`, `ARCHIVE_NOTES.md`, `SOURCE_INDEX.md`, `HANDOFF_NOW.md` | 94,7 KB | Özel arşiv dizinleri ve dosya özetleri (dışarıda bırakılan dosyaların adlarını listeliyor) |

Hiçbir gizli anahtar, `.env`, sertifika özel anahtarı veya token depoya girmedi; `.gitignore`
bu tür adları engelliyor.

## 3. Yeniden çalıştırmak için depoda OLMAYANLAR

| Eksik | Etkisi | Nasıl sağlanır |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini DM/anlatım hattı devre dışı; yerel kurallar ve yerel Türkçe TTS çalışır | `.env.example` → `.env`, kendi anahtarınız |
| `VAELTHAR_FREE_TIER=gemini` | Anahtar varsa başlatıcı onay olmadan **bilinçli olarak durur** (`BLOCKED`) | Ücretsiz kotalı hesap onayından sonra `PROJECT/.env` içine `VAELTHAR_FREE_TIER=gemini` satırı (ya da ortam değişkeni); başlatıcı `PROJECT/.env`, kök `.env` ve eski özel dosyayı sırayla okur |
| `PROJECT/art/*.png` | `/karanlik-gecit.png` ve `/oyuncu-portreleri.png` yolları 404 döner (arayüzde görsel boşluk) | Kendi görsellerinizi aynı adlarla `PROJECT/art/` altına koyun |
| `PROJECT/REFERENCES/2026-12-08/V05.jpg` | `/scene-art.jpg` yolu 404 döner | Kendi sahne görselinizi aynı yola koyun |
| Türkçe sistem ses paketi | `voice_output.speak_turkish` "No local Turkish voice" hatası verir | Windows Ayarlar → Dil → Türkçe konuşma paketi |
| Bir LLM arka ucu (Gemini/Groq/yerel) | Yalnız kural motoru + sabit anlatım; DM üretkenliği yok | Anahtar veya yerel model dizini (`local_model.py`) |
| Müzik/efekt kütüphanesi | Ses tasarımı özellikleri çalışmaz (kod müzik gerektirmiyor) | Lisanslı kendi arşiviniz |
| `DATA/*.sqlite` | Boş veritabanı ilk çalıştırmada yeniden oluşur | Gerekmiyor |

## 4. Notlar

- Depoda **lisans dosyası yoktur**. Herkese açık bir depo, otomatik olarak yeniden kullanım
  izni vermez; lisans eklenmesi ayrı bir karardır.
- `tools/rehearsal_launcher.py`, anahtarı `Documents\Codex\...\work\private\.env` gibi
  makineye özgü bir varsayılan yoldan okumayı dener; anahtar yoksa yalnızca ortam değişkeni
  kullanılır ve `--check` modunda hiçbir sağlayıcı çağrısı yapılmaz.
