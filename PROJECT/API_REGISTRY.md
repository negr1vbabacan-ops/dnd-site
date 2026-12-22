# API ve çalışma profili kaydı

Aşağıdakiler kaynak sohbetten gelen adaylar. Bu çalışmada model uç noktaları, hesap planı, güncel kotalar, ücret ve lisans canlı doğrulaması yapılmadı. Sohbetteki kesin model adları, ücretsiz dakika/token/görsel sayıları ve kota yenilenme saati tarihsel kayıttır. Net miktar uydurma ve sabit kodlama yok.

| İşlev | Aday birincil | Aday yedek |
| --- | --- | --- |
| DM metin | Ücretsiz olduğu doğrulanacak Gemini sınıfı | Groq GPT-OSS/Qwen, yalnız doğrulanmış Cloudflare metin modeli, test edilmiş yerel Ollama/llama.cpp |
| Doğal ses | Doğrulanmış Gemini Live | Whisper STT + doğrulanmış DM modeli + yerel TTS |
| Konuşma tanıma | Yerel Whisper | Groq Whisper |
| Yerel Türkçe sentez | Ahenk-CEP/Piper kalite ve lisans testi | Metin, P1 XTTS v2/Chatterbox/DSP |
| Multiplayer taşıma | Self-hosted LiveKit | WebRTC, metin WebSocket |
| Hafıza | SQLite + FTS5 + sqlite-vec adayı, yerel multilingual embedding | Yetki/veri koşulları uygunsa Cloudflare embedding |
| Görsel | Workers AI FLUX ücretsiz kota adayı | ComfyUI ve SDXL/SD 1.5 yerel |
| Kontrol | Provider Adapter, duruma göre LiteLLM metin yönlendirme | Doğrudan adaptör. Native ses, STT/TTS ve görsel ayrı yeteneklerdir. |
| Müzik | İzinli kaynaklarla kendi Music Room | Sessizlik veya manuel seçim. Spotify bağlantıları referans. |

## Zero Cost Lock

Çağrıdan önce yerel profil veya uç nokta/model/hesap için ücret koşulu, ücretsiz kalan limit, akış yeteneği, bölge ve konfigürasyon eşleşmesi kontrol edilir. Şüpheli fiyat, tükenen kota, 429, süre aşımı ve plan değişikliğinde ücret ihtimali olan çağrıyı kes. Doğrulanmış ücretsiz yedeğe geç veya kaydı koruyup oyunu duraklat. Yerel seçenek uygun donanım ve kaliteyle devreye girer. Oturum/zar/durum sağlayıcıyla taşınmaz.

API Radar çalışma zamanında Quota Tracker, Health Check, Latency Monitor, Auto Fallback ve bildirim. Model Radar ve Pricing Watch için düzenli tekrar doğrulama hedefi. Dış zamanlanmış görev bu devir paketinde kurulmadı. Aday kaydına resmî kaynak, doğrulama tarihi, plan, limit, fiyat/overage davranışı, veri işleme ve ölçülen gecikmeyi yaz. Cloudflare Free planı doğrulanır, otomatik ücretli yükseltme kullanılmaz. Claude, OpenAI API, DeepSeek, ElevenLabs, Fish Audio, fal.ai ve Cerebras ilk ücretsiz üretim havuzu dışındadır. Prototip sağlayıcı varlığı ve hesabı doğrulayacak.

## Kimlik bilgileri

Yerel sunucu ortam değişkeni veya yerel `.env` kullan. Anahtar değeri sohbet, arşiv, Git, terminal çıktısı, ön yüz ve devir kopyasına yazılmaz. Paylaşılmış eski değerlerin yenilendiği 5528'de kullanıcı tarafından bildirildi. Eskilerin iptali ve yeni erişim canlı doğrulanmadı. Bu aşamada anahtar istenmiyor. Oyuncu verisini dış sağlayıcıya göndermeden önce hangi içerik işlendiğini ve koşulları doğrula, minimum veri gönder, yerel STT'yi tercih et.

[Kaynak adaylar ve revizyon](SOURCE/0001-2751.md) · [Yenileme ve son altyapı listesi](SOURCE/5159-6994.md)

## TASK-002B canlı kayıt

Gemini canlı masa ana modeli **gemini-3.5-flash-lite**. **gemini-3.8-flash** karşılaştırma seçeneği kaldı. Groq **DM** kapalı. **whisper-large-v3-turbo** ayrı ücretsiz STT provasında çalıştı. **gemini-3.5-transcribe-live** aynı Türkçe provada doğru kesin metin verdi. Her iki STT adayının oyuncu giriş akışı kapalı, Chrome cihaz içi tanıma açık. Fish için tek izinli başlık **s3-pro-free** ve son doğrulanmış gün 31 Aralık 2026. [Sağlayıcı kanıtları](DYNAMIC_VOICE_REPORT.md), [önceki Groq DM denetimi](TASK-002B_REPORT.md).

## Ücretsiz DM zinciri

19 Aralık 2026'da web'den doğrulandı; limitler sağlayıcıya göre değişir, oyundan önce konsolda kontrol et. `room_app.py --cloud-dm chain` ve prova başlatıcısı bu zinciri kullanır.

| Sıra | Sağlayıcı · model | Ücretsiz limit (doğrulanan) | Neden bu sırada |
| --- | --- | --- | --- |
| 1 | Gemini · `gemini-3.5-flash-lite` | ~15 RPM, ~500 RPD (Google proje başına konsolda gösteriyor; [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)) | 14/14 Türkçe canlı kabul geçti, en yüksek günlük kota, şema zorlamalı JSON |
| 1b | Gemini anahtarıyla Gemma · `gemma-4-31b-it`, `gemma-4-26b-a4b-it` | Resmî sayfada ücretli katmanı yok ([fiyat](https://aistudio.google.com/docs/pricing)). Üçüncü taraf kayıtlarına göre model başına 30 RPM, 16K TPM, 14,4K RPD; Google sayıyı yayımlamıyor | Gemini kotası dolunca aynı anahtarla sürer. Düşünme yalnız `minimal`/`high`; JSON'u kod çitiyle sarabilir, çit atılır. 22.12'de 503 verdi, canlı kabulü yok |
| 2 | Groq · `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` | Her model 10 RPM, 100 RPD, **8K TPM**, 200K TPD ([Groq rate limits](https://console.groq.com/docs/rate-limits)) | Çok düşük gecikme; ama tam DM istemi 7,4–8,3K token ve sınıra sığmıyordu. Groq'a üslup notları çıkarılmış ~6–6,8K tokenlık istem gider (kurallar, sır korumaları ve sahne aynen kalır); yani dakikada model başına ~1 tur. Ana sağlayıcı olamaz, yedek olur. Önceki 403 (Cloudflare 1010) Python'un varsayılan istemci adınaydı; kullanıcı onayıyla (22.12) oyun kendini "Vaelthar" diye tanıtır, tek kısa deneme 200 döndü (1,6 sn). Yeni bir 403 yine aşılmaz, sağlayıcı 30 dk atlanır (E22). |
| 3 | OpenRouter · `google/gemma-4-31b-it:free`, `z-ai/glm-5.3:free` | 20 RPM; hiç kredi alınmamışsa **günde 50 istek** (tüm free modeller toplamı), 10 $ kredi sonrası 1.000 ([OpenRouter fiyat](https://openrouter.ai/pricing)) | Son çare. Gemma 4 Türkçe'de güçlü ve OpenRouter etiketine göre istemle eğitim yapmıyor; GLM 5.3 çok dilli güçlü. NVIDIA free modelleri istemle eğitim yapabildiği için varsayılan dışında. |

**Ücret kilidi (Zero Cost Lock):** sağlayıcı ancak anahtarı **ve** `VAELTHAR_FREE_TIER` içinde adı varsa çağrılır. Gemini/Groq yalnız izin listesindeki modellerle, OpenRouter yalnız `:free` ile biten model kimliğiyle çalışır; `openrouter/auto`, `openrouter/free` yönlendiricisi ve `models` yedek listesi gönderilmez. OpenRouter akışı sıfırdan büyük `usage.cost` bildirirse o tur atılır ve sağlayıcı süreç boyunca kapanır.

**Atlama kuralı:** 429 → 5 dk (dakikalık kota 1 dk, günlük kota sağlayıcının bildirdiği açılışa kadar), 401/403 → 30 dk (sağlayıcının tüm modelleri), 5xx sonrası → 1 dk, ağ hatası → 2 dk beklemeye alınır. Kesik/geçersiz akış beklemesiz sonraki halkaya geçer. Turun 10. saniyesinden sonra yeni halka başlamaz, susan halka 14. saniyede kesilir ve yerel anlatıcı cevap verir. Hepsi beklemedeyse yalnız yoğunluk/ağ yüzünden bekleyenlerin tümü, yoksa en erken açılacak olan yine denenir. Sırada başka halka varken susan model 8 saniyede bırakılır.

**İkinci Gemini modeli yedek değil (22.12 canlı oyun):** `gemini-3.8-flash` denendiği hiçbir çağrıda cevap vermedi (503, 429, zaman aşımı) ve hamle başına 12 saniye bekletti; varsayılana eklenmedi. Yoğunlukta gerçek yedek ayrı sağlayıcıdır (Groq, OpenRouter).

**Kayıt:** hangi sağlayıcı/modelin turu yazdığı ve atlananlar `PLAYTEST_LOGS/events.jsonl` sunucu satırına `dm_provider`, `dm_model`, `dm_skipped` olarak düşer; oyuncu ekranına çıkmaz.

**Türkçe kalite karşılaştırması:** her model aynı eval paketiyle ölçülür, örnek: `python -B tools/dm_eval_smoke.py --provider groq --model qwen/qwen3.8-27b`. Gemini dışındaki modellerin DM-001…019 sonucu henüz canlı ölçülmedi.

`gemini-4-hydrogen` Gemini izin listesine eklendi (ücretsiz katmanda; [kaynak](https://ofox.ai/blog/gemini-4-free-api-tier/)) ama canlı kabulü yok; `VAELTHAR_GEMINI_MODELS=gemini-4-hydrogen,gemini-3.5-flash-lite` ile denenebilir.
