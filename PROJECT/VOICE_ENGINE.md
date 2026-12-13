# Ses ve refleks motoru

## IMMERSION · Yerel ses önceliği

Windows sesi acil durum yedeğidir. Laptopta hafif Piper Türkçe CPU ölçümü, yeni bilgisayarda Brian ve lisanslı NPC referanslarıyla Chatterbox Multilingual V3 CPU ölçümü önceliklidir. Motor lisansı, referans kullanım hakkı ve işletim sistemi/GPU desteği ayrı doğrulanır. [Alternatifler ve iki cihaz adımları](TURKISH_TTS_OPTIONS.md)

## IMMERSION · Dinamik Ses Yönetmeni

Dört Vaelthar NPC’si kimlik anahtarıyla hız, perde ve okuma yönlendirmesine bağlanır. Tek konuşmacısı açık alıntılar karakter profiliyle okunur. Diğer metin anlatıcıda kalır. Yerel ses ortak Windows Türkçe temelini paylaşır. Fish isteğe bağlıdır ve yalnız onaylı ses kimlikleriyle ortak sahnede çalışır. Arıza ve ücretsiz pencere sonunda yerel ses kullanılır. Tarayıcı konuşma tanıma varsayılan olarak cihazda kalır. [Seçenekler ve prova](DYNAMIC_VOICE_REPORT.md)

İnsan, goblin, golem ve elf için tür ve yaş yönlendirmesi aynı replik çözümüne bağlanır. Açık duygu ipuçları kalıcı ses kimliğinin üstünde tempo ve söyleyişe etki eder. Oda dışı kullanım için özel ağda HTTPS seçeneği var. [Güncel ses ve ağ ölçümü](IMMERSION_VOICE_PLAYTEST.md)

## IMMERSION · İlk uçtan uca ses dilimi

Cihaz içi Chrome Türkçe tanıma, yetkili multiplayer koltuğundan mevcut DM turuna bağlanır. Sentez yerel Windows Türkçe sesinden ve yetkili anlatım metninden üretilir. Ham kayıt tarayıcıda kalır. Mikrofon düğmesi yerelde sesi keser ve aynı sahneye söz alma bildirimi yayar. Dinleyen cihazın yenileme süresi uzak kesmenin bir parçasıdır. [Kapsam ve ölçüm](IMMERSION_VOICE_REPORT.md)

Ses ana kanal, yazı/altyazı erişilebilir yedektir. Her oyuncu track kimliğiyle tanınır. Sürekli dinleme oyun odasıyla sınırlanır, mikrofon/AI işleme bilgisi ve tercihler oyuncuya gösterilir. Söz hakkı, konuşmacı, muhatap, oyun içi/dışı ayrımı, ses aktivitesi ve konuşmanın bittiği an takip edilir. Ham ses varsayılan kalıcı kayıt değildir. İzinli metin ve kayıt kapsamı Session 0'da ele alınır.

| Girdi | Refleks |
| --- | --- |
| Gülme, kısa onay, masa içi planlama ve arkadaşlar arası tartışma | Dinle, gereksiz yanıt veya barge-in oluşturma |
| DM'ye soru veya açık karakter hamlesi | Sahneye uygun yanıt, gerektiğinde anlatımı kes |
| Acil hamle ve çakışan konuşma | Konuşmacıları track bazında ayır, aktif sesi ve bekleyen öbekleri durdur, yeni niyeti al |
| Bağlantı veya kota kesintisi | Yeniden bağlan, aynı sahneyi ve son kesinleşmiş durumu yükle, yedek hattı kullan |

- Native Gemini Live aday hat. Self-hosted LiveKit oyuncu ulaşımı. Hibrit hat yerel Whisper veya doğrulanmış Groq STT → metin modeli → yerel TTS. Son çare test edilmiş yerel model veya metinli görüntüleme/oyunu güvenle duraklatma. Ses geçişi kampanya verisini veya bağlayıcı oyun sürümünü değiştirmez.
- İlk güvenli ifade öbeğini/noktalanmış cümleyi TTS'e akıt. Barge-in aktif ses ve tüm bekleyen sesi nesil kimliğine göre iptal eder. Kesintiye uğrayan öneri otomatik olarak kesinleşmez. Önceden kesinleşmiş zar ve etkiler korunur, gerekirse anlatım yeniden senkronize edilir.
- NPC Voice Profile hız, ton, vurgu, duraklama, diksiyon/aksan, kelime seçimi ve gerektiğinde DSP efektini tutar. Ahenk-CEP ve Piper yerel P0 adayları. P1 karşılaştırmasında XTTS v2, Chatterbox Multilingual ve FFmpeg/DSP. Türkçe doğallık, hızlı cihaz, izin/lisans, örtüşme ve ayırt edilebilirlik ölçülür.
- Kale örneği [1026](SOURCE/0001-2751.md). Oyuncular sızma/rüşvet planlarken bekle. Muhafız sayısı sorulunca yanıtla. Gölgeyle ilgili doğrudan kesintiyi al. 10 altın teklifi ayrı oyuncu hamlesidir.
- Hedefler konuşmanın bitişinden ilk metin <1,5 sn, ilk duyulabilir ses <2 sn, normal tam metin <4 sn, haklı müdahale algısından sessizlik <300 ms. Erken tahminler basit yanıt 0,5–1,5 sn ve karmaşık karar 2–5 sn. Ayrı ayrı ölçülür. [Test koşulları](TEST_REPORT.md)

## Doğal konuşma ve karakter sesleri

- Ses hattı konuşma parçası, konuşmacı, muhatap, STT alternatifleri, son yetkili konuşma ve sahne bağlamıyla niyeti çözer. Yarım cümle, dil sürçmesi, yanlış telaffuz, argo ve konuşma bozukluğunda anlamı bağlamdan çıkar. Kahkaha, öksürük, kısa onay ve oyuncular arası sohbet yeni komut değildir. Oyuncunun kendi düzeltmesi henüz kesinleşmemiş yorumu günceller.
- Küçük belirsizlikte akışı sürdür veya geri alınabilir betimlemeyle karşılık ver. Saldırı, ölüm veya önemli harcama için niyet gerçekten belirsizse kısa doğal bir teyit al. Teyide kadar bağlayıcı eylemi commit etme. Hatalı yorumda oyuncuya eylem yükleme. Mikrofon/STT sorununu oyun dışında ele al. Kurgu içi dil bilgisi ayrı mekaniktir.
- Anlatıcı ve her önemli NPC/yol arkadaşı için kalıcı voice_profile_id kullan. Üslup, hız, tını ve duraklama kimliği taşır. Fısıltı, korku, öfke, neşe ve üzüntü sahneye özgü parametrelerdir. Sağlayıcı değişiminde eşleşen profil veya en yakın yerel ses seçilir.
- Tek DM çıktısı konuşmacı ve duygu etiketli kısa replik öbeklerini taşıyabilir. Oda sırası ve TTS kuyruğu karşılıklı NPC diyaloğunu yönetir. Oyuncu sözü alınca aktif ve bekleyen uygun ses iptal edilir. İzinsiz ses ve altyazı başka oyuncuya gitmez. Konuşma başına ayrı LLM çağrısı veya NPC ajanı gerektirme. Ücretsiz kota ile mevcut kesme ve ilk ses hedeflerini koru.

## Çalışan yerel refleks denemesi

[reflex.py](reflex.py) ve [oda sunucusu](room_app.py) yazılı örnek transkripsiyonla çalışır. Kısmi ifade, kahkaha/öksürük, kısa onay ve masa dışı konuşma zar üretmez. Tanınan açık saldırı aynı yerel yetki ve kayıt yolunu kullanır. Alternatif transkripsiyonlar çelişirse veya saldırı belirsizse sunucu kısa teyit sunar. Teyit oyuncu ve sahneye bağlıdır, 60 saniye içinde kullanılabilir. Oyuncu vazgeçtiğinde geçersiz olur. Teyidin tekrarı aynı zarı döndürür. Örnek cümleler kampanya kayıtlarına girmez.

Bu dilimde mikrofon, gerçek STT, genel Türkçe anlama, TTS ve Darius konuşması uygulanmadı. [Testler](TEST_REPORT.md)

## Tarayıcı mikrofonu ve cihaz içi adaptör

[room-mic.js](room-mic.js) mikrofonu kullanıcı tıklamasıyla açar. Görünür durum, durdurma, iptal, izin reddi, aygıt kaybı, sahne değişimi ve sayfadan ayrılmada track kapatma var. Cihaz içi Web Speech API kullanılırken `tr-TR` paketi ve `processLocally: true` gerekir. Paket indirilebilirse tarayıcı kurulumu kullanıcı tıklamasıyla başlar. Bulut moduna düşmez. [Web Speech yerel işleme](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/processLocally)

Kısmi metin tarayıcıda önizlenir. Tamamlanan metin düzenlenebilir taslaktır. Oyuncu Gönder'e basınca yalnız metin ve varsa alternatifleri yerel odaya ulaşır. Alternatifler yalnız değişmemiş taslakta kullanılır. Mikrofon denemesi gerçek bir ses track'i açar ama konuşmayı tanımaz. Sabit örnek cümle kullanır. Uzak ses, TTS ve gerçek Türkçe doğruluk/latency ölçümü bekliyor.

## Darius örnek ses kuyruğu

Anlatıcının `vaelthar.dm` ve Darius’un `vaelthar.darius` konuşmacı profilleri ayrıdır. İki test WAV'ı Windows Microsoft Tolga Türkçe senteziyle yerelde üretildi. Darius için daha yavaş tempo ve daha düşük perde istendi. Her ikisi aynı temel sentez sesini kullanır. Dinleme sırası tarayıcıda yönetilir. Mikrofon, yeni oyun girdisi, sahne değişimi ve durdurma eski ses sırasını iptal eder. Bu sahne önceden üretilmiş iki replik içerir. Dinamik TTS, canlı çoklu konuşma ve farklı temel karakter sesleri sonraki aşamadır.

## Müzik kütüphanesi ve anlatı bütünlüğü V1.0 (NP V1.0)

## Müzik kütüphanesi ve anlatı bütünlüğü V1.0 (NP V1.0) `[ONAYLI]`

**Durum:** Kayıtlı gereksinim; Spotify entegrasyonu bu belgeyle doğrulanmış veya uygulanmış sayılmaz.

- Mevcut **Spotify Jam** yönü korunur.
- Arayüz şunları desteklemelidir: mevcut çalma listelerini seçme, yapılandırılmış kategorileri tarama, kategori → çalma listesi eşlemesini değiştirme.
- **Host yapılandırması** ve yetkili **manuel müdahale** desteklenir.
- DM, **algılanabilir atmosfere** göre mevcut müziklerden seçim yapar.
- Müzik **gizli düşman, gizli niyet, keşfedilmemiş tehlike veya gelecek anlatı gelişmesi** sızdırmaz; müzik bir ipucu dedektörü değildir.
- **Yeni müzik üretilmez.**
- Teknik olarak doğrulanmamış Spotify yetenekleri **iddia edilmez**.

`[ERTELENDİ]` Gerçek Spotify kimlik doğrulaması, Jam katılımı ve kategori–çalma listesi otomasyonu bu dokümanın kapsamı dışındadır; doğrulanmadan vaat edilmez.

Zar sesleri ve anlatı hizalaması: [ARCHITECTURE.md](ARCHITECTURE.md) "Anlatı güdümlü sunum senkronizasyonu V1.0".

**Sınır:** Gereksinim kaydı; kod veya entegrasyon yapılmadı.
