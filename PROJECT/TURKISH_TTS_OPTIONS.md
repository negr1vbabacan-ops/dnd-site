# IMMERSION · Fish’ten bağımsız Türkçe ses seçenekleri

9 Aralık 2026 · Donanım, resmî model belgeleri ve lisans incelemesi. Bu turda model ağırlığı indirilmedi. Yeni yerel sentez veya insan dinleme deneyi yapılmadı.

## Karar

**Laptopta ilk çevrimdışı aday Piper. Yeni bilgisayarda ilk Brian ve karakter sesi adayı Chatterbox Multilingual V3.** Ana DM modeli 3.5 Flash-Lite. Windows’un Türkçe sesi prova ve acil durum yedeği olarak kalır. Fish, oynanabilir masanın önkoşulu değildir. Alternatif sağlayıcı, mevcut ücretli geçiş kapısını veya oyun mekaniğini değiştirmez.

| Motor | Türkçe ve konuşmacılar | Proje kararı |
| --- | --- | --- |
| **Chatterbox Multilingual V3** | `tr`, yaklaşık 500 milyon parametre, referans ses kullanımı, konuşma yoğunluğu ayarı. Belgelenen çalıştırma seçenekleri CPU, CUDA ve MPS. | Brian ve birbirinden bağımsız NPC referansları için ilk yerel kalite denemesi. Üreticinin hızlı Nano ve Turbo örnekleri İngilizce ailesine ait. Türkçede aynı hız varsayılmaz. |
| **Piper** | Yerel VITS/ONNX, sabit Türkçe ses modelleri. İki gerçekten ayrı konuşmacı için iki ayrı ses modeli. Anında Brian klonlama veya kapsamlı oyunculuk kontrolü sunmaz. | Mevcut laptopta ilk hafif seçenek. Bir lisanslı Türkçe modeli tek başına ölç. Hız ve telaffuz yeterliyse ikinci ayrı konuşmacıyı ekle. Motor ve her sesin lisansı ayrı kontrol edilir. |
| **XTTS-v2** | Türkçe ve kısa referanstan diller arası klonlama. Model ve ses çıktıları CPML altında ticari olmayan kullanım için. | Chatterbox benzerlik veya Türkçe kabulünü kaçırırsa kişisel masa için karşılaştırma adayı. Yerel hız ölçülmedi. |
| **VoxCPM2** | Türkçe, metinle ses tasarımı ve referansla klonlama. İki milyar parametre. Model kartı yaklaşık 8 GB VRAM, CUDA kurulumu ve RTX 4090 ölçümü veriyor. | Geniş ses tasarımı açısından ilgili. Her iki mevcut donanım hedefinde ilk indirme veya GPU planı olarak seçilmedi. |
| **Gemini 3.8 Flash-Lite TTS** | Bu projede gerçek Türkçe anlatıcı örneği verdi. Önceki tek örnekte 8,81 sn ses için toplam 3,518 sn. | Fish’ten bağımsız, ağ üzerinden geçici ses provası. İlk ses veya uzun oturum kotası kanıtı yok. Brian örneği Gemini’ye aktarılmadı. |

[Chatterbox model ailesi](https://github.com/resemble-ai/chatterbox#-model-zoo) · [Chatterbox model kartı](https://huggingface.co/ResembleAI/chatterbox) · [Piper sesleri ve lisans notları](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md) · [XTTS modeli](https://huggingface.co/coqui/XTTS-v2) · [XTTS lisansı](https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt) · [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) · [Gemini TTS ve fiyatlandırma](https://aistudio.google.com/docs/models/gemini-3.8-flash-lite-tts#pricing).

Yayımlanan Chatterbox V3 dil ve sentez ağırlıkları toplam yaklaşık **3,2 GB**. Çalışma belleği bundan ayrı ölçülür. Piper’da **Fahrettin** ve **Fettah** Türkçe tek konuşmacı modellerinin veri kartı CC0 gösteriyor. **DFKI** kartındaki kaynak veri CC BY-NC-SA 4.0 altında. İlk laptop provası Fahrettin ile yapılabilir. [Chatterbox ağırlık listesi](https://huggingface.co/ResembleAI/chatterbox/tree/main) · [Fahrettin kartı](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/tr/tr_TR/fahrettin/medium/MODEL_CARD) · [Fettah kartı](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/tr/tr_TR/fettah/medium/MODEL_CARD) · [DFKI kartı](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/tr/tr_TR/dfki/medium/MODEL_CARD).

## Donanım

- **Mevcut laptop.** Intel i5-8250U, 4 çekirdek ve 8 iş parçacığı, yaklaşık 8 GB RAM, Intel UHD 620. Önce Piper CPU üzerinde denenir. Chatterbox CPU yolu belgelenmiş. Bu cihazın bellek ve gecikme davranışı ölçülmeden canlı masada birincil kabul edilmez.
- **Gelecekteki masaüstü.** Ryzen 5 7500F ve 32 GB RAM, yalıtılmış Chatterbox CPU provası için daha uygun aday. RX 6600’ü araştırılan AMD resmî ROCm uyumluluk listelerinde doğrulayamadım. Kurulum ve hız planı CPU üzerinden yapılır. DirectML ve topluluk ROCm yolları Chatterbox için bu projede doğrulanmadı. Windows ses sürücüsü veya GPU hızlandırması için ek yazılım kurulmadı.

[AMD ROCm uyumluluk matrisi](https://rocm.docs.amd.com/en/latest/compatibility/compatibility-matrix.html) · [Radeon Windows uyumluluğu](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/windows/windows_compatibility.html).

## Brian ve kabul ölçümü

Onur’un bire bir klonlama izni kayıtlı. Referans 5,98 saniyelik İngilizce kayıt. Hedef tok ve sakin tını, doğal İstanbul Türkçesi ve duygu geçişi. Yerel denemede kaynak dosya özel kalır. Chatterbox için ilk ölçüm, özgün ayar ve üreticinin diller arası aksan aktarımını azaltmak için belgelediği `cfg_weight=0` denemesiyle aynı Türkçe replikleri karşılaştırır. İzinli başka sesler kullanılırsa her NPC’nin kimliğine ayrı referans bağlanır. Genel tür profilleri, aynı konuşmacıyı perdeyle çoğaltmak yerine mümkünse ayrı model veya onaylı referans kullanır.

İlk kabul setinde kısa çatışma, uzun anlatım ve duygusu değişen aynı replik tekrar edilir. İsimlerin telaffuzu, İstanbul Türkçesinin doğallığı, Brian’a benzerlik ve iki oturumda aynı NPC’nin tanınabilirliği dinlenir. Soğuk/sıcak ilk ses, toplam süre, RAM ve söz kesme ayrı kaydedilir. Mevcut hedefler ilk duyulabilir ses 2 sn, yerel ve uzak kesme 300 ms. 8 GB laptop veya RX 6600’de bu hedeflerin karşılandığına dair veri yok. [Chatterbox kullanım ayarları](https://github.com/resemble-ai/chatterbox#-tips-and-tricks).

## İki fiziksel cihaz provası

Mevcut sunucuda geçici, ayrı bir Karanlık Geçit odası HTTPS ile açıldı. Yalnız özel Wi-Fi adresine bağlandı. İki koltuk kodu ve Türkçe yerel acil durum WAV yanıtı bu bilgisayardan doğrulandı. Oda bağlantısı ve geçici kodlar kullanıcıya ayrıca verilir, proje paketine konmaz. Sunucu başlangıçtan dört saat sonra kapanır. Sertifika yalnız prova için oluşturulmuştur. Sertifikayı güvenilir olarak yükleme, mikrofon izni, ikinci fiziksel cihazdan erişim ve akustik oyun provası kullanıcı adımı gerektirir.

İki cihaz aynı Wi-Fi’da ve farklı oda kodlarıyla girer. Önce sırayla konuşup iki ekranda doğru koltuk adını ve DM yanıtını kontrol et. Sonra bir cihazda DM sesi çalarken diğerinde mikrofonu aç. Son olarak iki cihazda aynı anda farklı bir soru sor. Ham oyuncu sesleri birbirine aktarılmaz. Tur sonucu ve DM anlatımı ortak masada paylaşılır. [HTTPS mikrofon gereksinimi](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia) · [Apple sertifika güveni](https://support.apple.com/en-ca/102390).
