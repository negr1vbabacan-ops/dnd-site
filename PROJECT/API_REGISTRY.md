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
