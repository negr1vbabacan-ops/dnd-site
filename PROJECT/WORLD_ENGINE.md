# Dünya motoru

## Vaelthar ve yaşayan dünya

- Tek aktif evren Vaelthar. Coğrafya, tarih, kültür, yaşayan dünya ve sırlar ortak kanonda gelişir. İlk oyun ayrıntılı başlangıç bölgesine yoğunlaşır. Universe Studio ve rastgele yeni dünyalar beklemede.
- world_id ve campaign_id veri kapsamı ve taşınabilirlik için korunur. Geometri, büyü/bedel, ana çatışma, siyaset, yaratık, gizem ve hikâye türü Vaelthar kanonunda tutulur. Bölgesel çeşitlilik aynı dünyada test edilir.
- World Bible kamusal tarih, DM gerçeği ve yanlış inançları ayrı tutar. Her çağ için başlangıç/gelişme/son nedenleri, kilit kişiler, çatışmalar ve güncel etkiler yazılır. Antagonist kendi çıkarı, gerekçesi, ilişkisi ve hedefiyle ilerler. Oyuncunun kahraman olmasını beklemez.
- Haritalar dünya, bölge, yerel ve savaş ölçeğinde. Coğrafi gerçek kaynak yollar, nehirler, şehirler, mesafeler ve bağlantılardır. Çizim katmanı görsel üretimle desteklenir. Fog of War, keşif, gizli geçitler, işaretleme, seyahat, zoom ve savaş verisi scope'lanır. Gizli katman oyuncuya gönderilmez. Azgaar/prosedürel, Canvas/Foundry karşılaştırma adaylarıdır.
- Dünya takvimi, mevsim, seyahat, fraksiyon saatleri, ekonomi, fiyatlar, ekoloji, kültür, savaş/salgın/isyan, NPC hedefleri ve büyü bedelleri olaylar ve dünya zamanı ilerledikçe güncellenir. Tarihsel nedenler ve etkiler durum değişikliğiyle kaynak olayına bağlanır. Kralın ölümü tahtı, ekonomiyi, orduyu ve diplomasiyi etkileyebilir.
- Dormant Story olayları aktif, askıda veya sonuçlanmış olarak takip eder. Kaçırılan asker hikâyesi, oturum 2'de bilgi kaçırma → 5'te asker taşınır → 9'da dolaylı kayda ulaşılır → 14'te yeni bağlantı → 18'de kazanım veya kalıcı kayıp. Zorunlu geri dönüş yok.
- Wild Encounter gündelik absürtlüğü ve seyrek sürprizi destekler. Hayatta olmayan ya da elverişsiz konumdaki aktör müdahale edemez. Düşman tarafına katılma, taht kurma, tehdidi görmezden gelme ve toplu ölümde yaşayan dünya devam eder.
- P1 duygusal devamlılık, oyuncu tercihleri, nedensellik, bölünmüş grup ve özel etkileşim. P2 eğitim/ticaret/mülk/lonca gibi downtime ve mezar/ün/aile/kurumlarla legacy.

## NPC DNA

| Seviye | Sahnede kullanılacak çekirdek |
| --- | --- |
| I · Geçici | Mizaç ve güncel meşguliyet. Gerekirse kısa ilk izlenim. |
| II · Tekrarlayan | Motivasyon, üslup, alışkanlık, tutum/çıkar çatışması. İhtiyaç varsa korku, çelişki ve kusur. |
| III · Derin | Geçmiş, zekâ, mizaç, korku, takıntı, alışkanlık, mizah, konuşma, değer, çelişki, hobi, ilişki, bilgi/yanlış bilgi, motivasyon, zayıflık, koşullu gelişim. Görünüş, beden dili, oyuncuya özel tutum ve görsel/ses kimliği. |

Önemsiz NPC'ler sade kalabilir. Önem kazanma etkileşimle ortaya çıkar. Önceki kayıtlar korunur, değişim yeni gerekçeli olaydan doğar. Garrick Veyron, Gorath, hünerli/kibirli figürler, kedilere süt veren cellat, karanlıktan korkan şövalye ve kendini usta sanan simyacı örnek katalogdadır.

## Görsel yönetim

Visual Director sahne kimliği, hava, konum, duygu, karakter ve görünürlükten görsel isteği çıkarır. Prompt Architect ve evrenin Style Bible'ı özgün mimari ve sanat dili sağlar. Visual Memory yüz, kıyafet, referans görüntü, stil ve varlık kimliğini saklar. Kalite kapısı tutarsızlık ve yanlış spoilerı yakalar. Önemli portre ve dönüm noktaları önceden hazırlanır, yeni NPC portresi kalıcı kuyrukta gelir. Ekran oyuncuyu bekletmeden mevcut portre veya nötr görsel gösterir. Savaş, keşif, ölüm ve yerel mimari için ayrı kompozisyon. Yıpranmış ve inandırıcı görünüş, komik NPC'lerde de korunur. FLUX, ComfyUI/SDXL, SD 1.5, IP-Adapter ve gerektiğinde LoRA aday. AMD/DirectML/Vulkan performansı ve çıktı kalitesi denenecek.

## Music Director ve Music Room

Sahne/tehdit/tempo, bölge, karakter ve önceki olay bağlarından müzik, ortam sesi veya bilinçli sessizlik seçilir. Gösterim senkron ses zamanlaması, kişisel ses düzeyi, crossfade, DM konuşurken ducking, oynatma izni ve yeniden bağlanma eşitlemesini kapsar. Leitmotif oyuncu, NPC, fraksiyon, düşman ve hatıra temalarının duygu varyantlarını tutar. Kaynak örneği orman → terk edilmiş tapınak → gizli geçit → tehdit → savaş → sessizlik/ağıt. [Müzik kaydı](MUSIC_REGISTRY.json), Spotify referansları ve oynatılmasına izin verilen varlıklar için ayrı alanlar içerir. Premium şartı ve üretken müzik bağımlılığı yok. Bardy ilham, Spotify Jam davranış referansı. Müzik için ikinci konuşma modeli çalıştırılmaz.

[Evren dosyaları](WORLDS/README.md) · [Kaynak ve revizyonlar](REQUIREMENTS_MATRIX.md)

## NPC geçmişleri, dil ve yol arkadaşları

- Her NPC'nin kısa da olsa özgün bir geçmişi ve dünyada bulunma nedeni kaydedilir. Derin NPC'de doğum, aile, kültür, olaylar, hayaller, inanç/önyargı, yanlış bilgi, ilişki, meslek, ekonomik durum, günlük hayat, korku, çelişki, dil, aksan ve kendine özgü ifadeler bulunur. Örneğin Gorath'ın karınca korkusu kişisel bir geçmiş olayına dayanır. Yükseltme ve bağlam seçimi katmanlı kalır. Oyuncu geçmişi oyuncu onayıyla eklenir veya değişir.
- Vaelthar bölgesel dil, lehçe, aksan, sabit sözcük/anlam, deyim, selam, hakaret ve nezaket geleneği kullanır. Birebir karşılığı olmayan sözcük olabilir. NPC heyecanda ya da öfkede ana diline dönebilir. Tercüme ve yanlış anlama doğal mizah üretebilir. Tüccarın fiyat mı aile hakkında mı konuştuğunu ayıramayan tercüman örneğini hazır şaka olarak tekrarlama.
- Yol arkadaşı mevcut derin NPC kaydı üzerinden geçici veya uzun süreli katılır. Geçmiş, konuşma/voice_profile_id, savaş yetenekleri, korku/zayıflık, inanç/değer, oyuncu başına ilişki ve güven, hedef/sorumluluk, kişisel eşya/anı ve katılış/ayrılış nedenleri kayda girer.
- Yoldaş gerektiğinde oyuncularla şakalaşır, birbirleriyle konuşur, geçmişinden bahseder, kamp ateşinde sohbete katılır, lakap takar, karar eleştirir, tehlikeye dikkat çeker veya savaşta tepki verir. İnisiyatif ortam, bilgi, kişilik ve mevcut ilişkiyle gerekçelendirilir.
- Yoldaş ret, kaçış, kendi işi için ayrılış, ihanet, risk alma, rekabet ve yıllar sonra dönme ihtimaline sahiptir. İlişkileri olaylarla değişir. Ölüm aynı kesin mekanikle kaydedilir ve sonraki konuşmalarda Canon Guardian tarafından uygulanır. Rastgele drama ve oyuncu adına karar verme yok.

[Vaelthar bölge taslağı ve Darius örneği](WORLDS/vaelthar/REGIONAL_DESIGN.md)

## DEPTH · NPC niyeti ve ilişki olayları

[NPC profilleri](WORLDS/vaelthar/NPC_PROFILES.json) mevcut Karanlık Geçit kadrosu için amaç, geçmiş, kişisel çelişki ve ses özeti taşıyor. Bunlar prova profilleridir. Kazor referansındaki ciddiyet ile kişinin kendi tuhaf hesabının karşılaşması genel üslup seçimidir. Sahneye başka NPC'lerin de bildiği varsayılmaz ve geçmiş, gerekmedikçe konuşmada açıklanmaz.

İlişki, oyuncu ve NPC kimliğine göre doğrulanmış görülebilir olay kaydıdır. NPC geçmiş kararını hatırlayabilir ve güvense de kendi sınırını korur. Oyuncu davranışı resmen kayda geçtiğinde karşılık kalıcı olabilir. Derin DNA katman yükseltmesi, seçim ve bağımsız dünya simülasyonu açık. [Canlı kanıt](NPC_DEPTH_REPORT.md).

## DEPTH · Saat, nedensellik ve uzaklaşan oyuncu

Dünya ve kampanya kimliğiyle saklanan kurgu saati, açık macerada kesinleşen hamle veya zarla beş dakika ilerler. Ortak kapanıştan sonra masa DM'i sürenin geçtiğini bildirebilir. Sunucu kapalıyken gerçek saat kendi başına oyun durumunu ilerletmez.

Karanlık Geçit provasında işçi aşağıdaki yerleşimleri uyarmayı ve gerekirse ekip çağırmayı sürdürür. Kapanış, hareket, varış ve arama ayrı olaylardır. Her olay zamanı, kaynağı ve neden olan olay kimliğini taşır. Önceden uyarı gönderilmesi habercinin hareketini hızlandırabilir. Ölü işçi yola çıkamaz. Oyuncu ayrıldıktan sonra kurtarma girişimi başlayabilir. Önceden kesinleşen oyuncu kapanışı korunur.

Bir olgu, belirli konuşmacılara ulaştığı anda izinli hafızaya girer. Yanlış aktarım ayrı söylenti türüdür. Kaynak olayı ve dünyadaki doğru kayıt ayrı kalır. Bu ilk dilim takvim sistemi, serbest şehirler arası hareket veya bütün NPC'ler için dünya simülasyonu sağlamaz. [Canlı kanıt](LIVING_WORLD_REPORT.md)

## Yaşayan dünya V1.1 · NPC bağımsızlığı, düşman öğrenmesi, söylenti–itibar, dünya ilerlemesi

Onaylı gereksinimler (2026-12-11). Mevcut DNA, zaman ve hafıza yapılarının üzerine eklenir; yeni motor kurulmaz.

**NPC bağımsızlığı.** NPC'lerin kendi hayatı, hedefi ve ilişkileri vardır. Konuşma başlatabilir, soru sorabilir, konuşmayı bitirebilir, isteği reddedebilir, yanlış anlayabilir, dikkati dağılabilir, diğer NPC'lerle etkileşebilir, bağımsız iş yapabilir, fikir değiştirebilir, pazarlık edebilir, geri çekilebilir, teslim olabilir, ihanet edebilir veya mantıken gerekçeli biçimde destek olabilir. Davranış mevcut DNA ve koşullardan doğar; **sabit arketip veya zorunlu davranış dağılımı yoktur.**

**Düşman öğrenmesi ve bilgi sınırı.** Düşman kendini koruyabilir ve zekice uyum sağlayabilir; ancak uyarlama **meşru yolla elde edilmiş bilgiye** bağlıdır: doğrudan gözlem, önceki karşılaşmadan sağ kurtulma, inandırıcı tanıklık, casusluk, mevcut bilgi kanalları. Düşman otomatik olarak bilemez: oyuncu karakter kâğıtları, gözlenmemiş büyüler, gizli ekipman, özel konuşmalar, açıklanmamış planlar, kalan büyü yuvaları, gizli yetenekler, yalnız-DM bilgisi. Oyuncular başarılı oldu diye geriye dönük direnç, bağışıklık veya karşı önlem **uydurulmaz**. Bilgi kaydı `knowledge_facts` (kaynak olay, öğrenen, güven, görünürlük) üzerinden yürür; mevcut Knowledge Visibility ve Canon Guardian hattı kullanılır.

**Söylenti ve itibar.** Şunlar ayrı tutulur: nesnel dünya gerçeği, tanık olunan olay, bireysel tanıklık, söylenti, kasıtlı yalan, çarpıtılmış tarih anlatısı, şarkı, efsane, bireysel/bölgesel itibar. Bilgi inandırıcı kanallardan yayılır. **Evrensel itibar puanı yoktur.** Aynı olayın farklı NPC yorumları geçerlidir. **Yanlış söylenti nesnel gerçeği asla ezmez** (mevcut `fact/rumor/belief/false` türleri ve "doğrulanmış kanon anahtarı söylentiyle değişmez" kuralı). Kaynak ve keşif geçmişi korunur.

**Bağımsız dünya ilerlemesi.** Fraksiyonlar, NPC'ler ve kurulmuş dünya olayları mevcut kampanya zaman modeline göre ilerler (bkz. "DEPTH · Saat, nedensellik"). Oyuncular başka işle meşgulken ilgili olaylar yapay olarak durdurulmaz; her bağımsız olay partiyle kesişmeye zorlanmaz. Oturumlar arası dünya zamanı kararı (sunucu kapalıyken gerçek saat kendi başına ilerlemez) korunur. Arka planda gereksiz model çağrısı yapılmaz; ilerleme deterministik kayıt ve zaman modeliyle yürür.

## Yaşayan dünya V1.2 · eksantriklik, tür çeşitliliği, dil ve iletişim


2026-12-11 onaylı gereksinimler; ayrıntı [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md) §3, §5, §11. Yeni motor veya ayrı "eksantriklik üreteci" kurulmaz; mevcut NPC DNA, kültür, dil, ekonomi ve söylenti hatlarına dağıtılır.

- **Eksantriklik.** Dünya zaman zaman "Bu evrende düzgün adam yok mu?" dedirtebilir. "On karakterin yaklaşık yedisi belirgin/tuhaf/çelişkili" bir yaratıcı yöndür, üretim kotası değildir. Eksantriklik "herkes komedyen" demek değildir: yetkin, ayağı yere basan, duygusal olarak inandırıcı bireyler korunur. Aynı gimmick tekrar tekrar kullanılmaz.
- **Karakter bilişi.** NPC eylemleri kişiliği, bilgisi, hafızası, çıkarı ve sonraki deneyimleriyle tutarlıdır. Hatalı akıl yürütme (örn. parayı anlamayan bir hancının kalan borcu içtenlikle yanlış hesaplaması) düzeltilmez; **yetkili işlem defteri** gerçek ödemeyi ve sözleşme borcunu NPC'nin inancından bağımsız tutar.
- **Tür ve ekoloji.** Biyolojik, ekolojik ve kültürel çeşitlilik hedeflenir (toplu zihin ağları, koloni örgütlenmeleri, ağdan kopmuş bireyler, farklı değer/siyasi çıkar taşıyan topluluklar, alışılmadık bireysellik/zaman/sahiplik kavramları, mantar hafıza ağları). Aynı türün bireyleri arasında bireysel farklılık korunur. **Bu örnekler kanon değildir**; kanon statüsü ayrı evren tasarımı görevinin çıktısıdır.
- **Dil ve iletişim.** Bölgesel ve türe özgü diller, lehçeler, izole uygarlıklar, uygun yerde telepati, sözsüz iletişim, çok dilli bireyler, farklı yetkinlik ve güvenilirlikte tercümanlar. Otomatik çeviri yoktur; iletişim güçlüğü anlamlı sosyal, duygusal ve keşif durumları üretir; çözüm otomatik önerilmez.
- **Mizah kaynağı.** Absürtlük karakter etkileşiminden doğar: harfiyen yorumlama, deadpan tepki, şaşkın sessizlik, yanlış akıl yürütme, çelişkili özellikler, küçük kişisel öncelikler, destansı durumla sıradan derdin çarpışması, kültürel yanlış anlama, NPC–NPC ve OY–OY doğal tartışmaları. Dünya karikatüre çevrilmez; destansı unvanın sıradan takma ada indirgenmesi karaktere bağlıdır, evrensel değildir.

**Sınır:** Kayıtlı gereksinim; uygulanmış sayılmaz.

## Bölgesel kimlik ve merkezî olmayan dünya V1.3 (2026-12-12) `[ONAYLI]`

### A. Derin bölgesel kimlik (K79)
Her büyük ülke kendi tutarlı tarihine, kültürüne, kurumlarına, siyasi ilişkilerine, ekonomisine, inançlarına, çatışmalarına ve **bağımsız kampanya potansiyeline** sahiptir. Nesiller boyu süren tarihsel gelişmeler, büyüsel olaylar, hastalıklar, bilimsel keşifler, toplumsal bölünmeler, kurumsal yozlaşma ve uluslararası ilişkiler birbirine bağlanabilir. Her ülke aynı anlatı yapısını izlemek zorunda değildir; şablon tekrarı yasaktır. Özgün lore üretilir; Velutan karakterleri, terimleri, mekânları veya olay örgüleri kopyalanmaz (K59 ilkesi: araştırma ilham verir, kopya değil).

### B. Coğrafi özgürlük (K80)
Oyuncular bir kampanya boyunca aynı ülkede, şehirde veya yerleşimde kalabilir. DM, hazırlanmış içerik var diye oyuncuları keşfedilmemiş bölgelere gitmeye **asla** zorlamaz; hazırlık miktarı gerekçe değildir.

### C. Merkezî olmayan yaşayan dünya (K82)
Dünya oyuncuların etrafında dönmez. Tarihsel gelişmeler ve hizip faaliyetleri **kurulu dünya saatine** göre ilerler (bkz. "DEPTH · Saat, nedensellik ve uzaklaşan oyuncu" — bu bölümün açık kalan maddelerini K82 bağlar). Olaylar oyuncunun gelişini beklemez. Keşfedilmemiş içerik kalıcı olarak keşfedilmeden kalabilir. Kaçırılan fırsatlar otomatik olarak geri gelmez. Oyuncuyu hazırlanmış içeriğe yönlendirmek için olay **uydurulmaz**. Kaçırılan hikâye hakkında meta düzeyde uyarı verilmez. Doğal sonuçlar ve meşru bilgi yayılımı (söylenti, haber, tanık, kayıt) korunur.

### D. Bağımsız kampanyalar (K83)
Tek bir bölge, ana dünya hikâyesine bulaşmadan ciddi bir kampanya taşıyabilir. Barışçıl veya olağan bir yaşam geçerli bir oyuncu seçimidir. Oyuncu özgürlüğü, doğal olarak oluşan sonuçlardan **bağışıklık** değildir: seçimlerin sonucu, dünyanın kendi mantığı içinde işlemeye devam eder.

### E. Durum ve ilişki
K79–K83 kayıtlı gereksinimdir; motor veya içerik uygulaması bu maddeyle yapılmadı. `K13` (Vaelthar birincil evren), `K56` (tür çeşitliliği — örnek ekoloji kanon değil) ve "Yaşayan dünya V1.1/V1.2" bölümleri yürürlükte kalır. Kendi yönlendirdiği yaşam (K81) `AUTHENTICITY_DOCTRINE.md` §10'dadır; aynı kural iki yerde tekrarlanmaz.
