# Yol haritası

## Vertical Slice ve aşamalı kalite

Hedef arkadaşlarla oynanabilen, bütün gereksinimleri karşılayan, ücretsiz ve S+ kalitesinde bir D&D AI DM ürünüdür. Her aşama çalışan oyun üzerinden ilerler. Teknik kanıt ile gerçek oyuncu geri bildirimi ayrı kaydedilir. [Kullanıcı stratejisi](SOURCE/POST_ARCHIVE_REQUESTS.md#vertical-slice-strategy)

| Aşama | Bağımlılık ve kapsam | Geçiş kanıtı |
| --- | --- | --- |
| FOUNDATION | TASK-002B oyuncu iradesi ve saldırı, TASK-003 hafıza ve kanon mevcut taban. Güvenli kayıt ve bilgi ayrımı korunur. | 14/14 canlı ve 45/45 yerel TASK-002B, 56/56 yerel ve dört son canlı TASK-003 örneği. Dilim için gereken bağlantılar ayrıca denenir. |
| PLAYABLE SLICE | Mevcut masada küçük bir Vaelthar macerasını bağla. Oda girişi, başlangıç, farklı çözümlere açık karar, kural sonucu, kapanış ve kayıt. İlk dilimin ihtiyaç duyduğu anlatım, mekanik, ortak masa ve sunum bağlantıları öne alınabilir. | Başından sonuna en az iki farklı yol çalışır. Sonuç iki oyuncuya tutarlı görünür ve yeniden açınca korunur. Ardından kısa gerçek arkadaş provası yapılabilir. |
| DEPTH | TASK-004–008. Uzman DM, doğaçlama, tempo, NPC kişilikleri ve mizah, kurallar, yaşayan dünya, oyuncu özgürlüğü, yoldaş/dil/kültür. | Her ekleme mevcut oynanabilir macerada denenir. Alternatif hamleler inandırıcı ve farklı sonuçlar verir. |
| IMMERSION | TASK-009–011. Doğal ses, multiplayer, karakter sesleri, müzik/efektler, harita ve görsel atmosfer. Dilim için gereken temel bağlantıların olgunlaştırılması. | Aynı macera iki oyuncuda, ses ve metin yedeğiyle yürütülür. Görsel ve işitsel öğelerin oyuncu kararını nasıl desteklediği ölçülür. |
| PLAYTEST | TASK-012. Gerçek oyuncularla daha kapsamlı oturumlar. İlk kısa prova önceki aşamalarda yapılır. | Oyuncu tercihleri, eğlence, tempo, kontrol ve atmosfer hakkında gerçek geri bildirim alınır. Bulgular ilgili kimliklere bağlanır. |
| S+ POLISH | TASK-013. Açık gereksinimler, premium arayüz, optimizasyon ve nihai kalite/gerileme denetimi. | Tüm 89 kimlik ve D/C/B/A/S/S+ kapıları doğrulanır. Tamamlanmamış işler açık kalır. |

18. gün gerçek oyun ve 40. gün nihai kalite hedefleri geçerli. Hedef tarih kanıtın veya kalite kapısının yerini tutmaz. Her önemli değişiklikte mevcut kısa maceradan bir uçtan uca akış çalıştırılır. Kredi/kota için etkilenen giriş yolları seçilir. Eğlence, yaratıcılık, doğallık, atmosfer ve oyuncunun aldığı karar da rapora girer.

## Görev kimlikleri ve kapsam eşleştirmesi

Aşağıdaki kimlikler korunur. Uygulama sırası aşamalara ve bağımlılıklara göre belirlenir. TASK-003 doğrulanmış temeldir ve ilk macera onun üstünde devam eder. Ses, görsel veya anlatımın küçük bir bağlantısı erkene alınırsa ilgili görevin tamamı tamamlanmış sayılmaz. [TASK-002B kanıtı](TASK-002B_REPORT.md#final-npc-regression) · [TASK-003 kanıtı](TASK-003_REPORT.md)

| Görev | Geliştirme kapsamı | Ana gereksinimler |
| --- | --- | --- |
| TASK-003 | Kalıcı hafıza, kanon ve bilgi izolasyonu | R021, R035–R038, R040, R044–R048, E12 |
| TASK-004 | Uzman DM anlatımı, doğaçlama ve tempo | R011–R017, R039, E09, E11 |
| TASK-005 | NPC kişilikleri, geçmişleri, ilişkileri ve doğal mizah | R018–R021, R033–R034, E05, E13 |
| TASK-006 | D&D kuralları ve savaş mekanikleri | R022–R024, E08, E13–E14 |
| TASK-007 | Yaşayan dünya, nedensellik ve özgün evren üretimi | R004, R025–R032, E04, E11 |
| TASK-008 | Dinamik yol arkadaşları, diller ve kültür | R033–R036, E02, E05 |
| TASK-009 | Multiplayer, doğal sesli iletişim ve karakter sesleri | R002, R006–R010, R041–R042, R045, R060, E01, E03 |
| TASK-010 | Music Director, Leitmotif Engine ve Sound Effects Director | R051–R053, E15 |
| TASK-011 | Visual Director, dinamik haritalar ve premium arayüz | R003, R028, R049–R050, E07 |
| TASK-012 | Gerçek oyuncularla kapsamlı oturum testi | R001, R005, R059, R061, E16–E17 |
| TASK-013 | Geri bildirim, optimizasyon ve S+ kalite denetimi | R043, R054–R065, E06, E17–E18, E22–E24 |

Görev eşleştirmeleri [gereksinim matrisinden](REQUIREMENTS_MATRIX.md) izlenir. TASK-007'nin özgün üretim kapsamı mevcut tek büyük Vaelthar kararına bağlıdır. Çoklu evren fikri ve Groq erişim incelemesi kendi bekleyen kayıtlarında durur.

## Önceki gün hedefleri ve kalite kapsamı

Gün hedefleri ilk planın kilometre taşlarıdır. Güncel uygulama sırasını aşama tablosu belirler.

| Gün | Sonuç |
| --- | --- |
| 1–2 | Anayasa, mimari, devir ve fizibilite hazırlığı. Ücretsiz API ve kayıt çekirdeğini küçük ölçekte dene. |
| 3–5 | Oda, kimlik, yeniden bağlanma ve gerçek zamanlı ses/refleks prototipi. |
| 6–8 | DM muhakeme, doğaçlama, NPC davranışı ve refleks kalibrasyonu. |
| 9–10 | Model bağımsız hafıza ve bir başka geliştirici/AI için çalıştırılabilir devir. |
| 11–14 | Rules, zar, karakter, savaş, HP ve envanter. |
| 15–17 | Vaelthar başlangıç bölgesi, harita, portre, müzik ve Session 0. |
| 18 | İlk gerçek oyun. Yetkili roll/oyun durumu, çalışan ses ve metin yedeği, tutarlı kayıt ve temel görsel/müzik. |
| 19–25 | Gerçek oturum bulgularına göre kritik düzeltmeler. |
| 26–32 | Derin dünya simülasyonu, hafıza, doğaçlama. |
| 33–37 | Arayüz, ses oyunculuğu, görsel ve atmosfer. |
| 38–40 | Uzman DM/S+ ölçümü, stres, oynanabilirlik ve dayanıklılık. |

- **P0 temel:** ortak ve sürümlü şema, durum ve Event Bus, deterministik Canon Guardian, checkpoint/rollback, failover, epistemik izolasyon, Development Lab ve ilk oyunun temel dilimi.
- **P1 ilk oyun/iyileştirme:** Causality, Emotional Continuity, Player Understanding, Split Party, Private Interaction ve seçmeli semantik canon testi. Hazır olanı ilk oyun denemesine al. P0'da sahne/izin alanları hazır bulunur.
- **P2 derinleştirme:** Downtime, Legacy ve sonraki simülasyon. Gizli sahneler veya 100 oturum dayanımı için ölçülebilir kanıt topla.
- İlk planın mantıksal fazları 0 belge, 1 çalışan çekirdek, 2 hafıza, 3 canlı ses, 4 mekanik, 5 görsel/müzik, 6 uzman kalite olarak arşivde korunur. 18. gün ilk gerçek oyun ve 40. gün kalite hedefi garanti veya tamamlanma iddiası değildir.
- Laptopta belge, çekirdek, arayüz, hafıza, web/ses/metin tabanı. SSD/masaüstü sonrası ağır ComfyUI, gelişmiş TTS, yerel model, eşzamanlı performans ve kapsamlı oyun testi.
- 14 kalite alanı: doğaçlama, doğal mizah, NPC derinliği, evren özgünlüğü, tarih, oyuncu özgürlüğü, uzun hafıza, görsel, müzik, doğal ses, mekanik adalet, genişletilebilirlik, kurtarma ve ücretsiz sürdürülebilirlik. [Ölçüm planı](TEST_REPORT.md)

## Güncel uzman DM kalite kapıları

| Seviye | Denetlenecek davranış |
| --- | --- |
| D | Anayasa, izinli 2024/uyumlu 2014 kuralları, kayırmama, özgür seçim ve ahlaki tarafsızlık |
| C | Oturum, karakter geçmişi, NPC ilişkisi, dünya kronolojisi, dil/kültür hafızası, bilgi erişimi ve model değişimi |
| B | Otomatik savaş, zar, envanter/ekonomi, büyü/etkiler, ölüm/yeni karakter, Rule of Cool ve deterministik adalet |
| A | Tek Vaelthar'da özgün mitoloji, tarih, siyaset, dil, kültür, yaşayan NPC'ler, gizli olay, uzun vadeli sonuç ve gündelik mizah |
| S | Doğal Türkçe konuşma ve barge-in, kişisel olaylar, gizli ipucu, dinamik tempo/sonuç, süreklilik, klişe kontrolü, en az bir yoldaşın bağımsızlığı ve ayrı kalıcı sesi |
| S+ | S kapılarıyla birlikte çoklu NPC ve yoldaş diyaloğu, duygusal ses/failover, çok ölçekli harita, portre, sinematik sahne, müzik, özel bilgi, canlı panel ve atmosferik masa |

Development Lab özellik başına hedef seviye, kanıt/test sonucu, açık eksik ve sonraki işi gösterir. Çalışan kod için davranış doğrulaması ve örneklem gerekir. Birden fazla evren üretimi bu seviyeler için koşul değildir. Gerçek Vaelthar oyunuyla yaklaşık bir aylık deneyimden sonra kullanıcı devam etmek isterse yeniden değerlendirilir.

## PLAYABLE SLICE son durumu

Karanlık Geçit iki farklı canlı kapanış ve bir yerel başarısızlık kapanışıyla sınandı. 20–30 dakika ve masa deneyimi gerçek arkadaş provasında değerlendirilecek. [Prova raporu](KARANLIK_GECIT_REPORT.md)

## DEPTH · ilk kalibrasyon

TASK-004'te ilk tur, genel anlatım/doğaçlama ve doğal mizah kalibrasyonu. Mevcut PLAYABLE SLICE deneme kayıtları korunur. Sonraki iş, aynı ölçütleri gerçek oyuncu temposunda ve daha çeşitli NPC ilişkilerinde ölçmektir. [Karşılaştırmalı prova](DEPTH_DM_REPORT.md)

## DEPTH · NPC ilişkisi ilk dilimi

TASK-005 ilk dilimi kısa NPC DNA ve oyuncu başına ilişki kaydıyla çalışıyor. Derin gelişim ve gerçek oyuncu kabulü açık. [Sınama](NPC_DEPTH_REPORT.md).

## DEPTH · Yaşayan dünya ilk dilimi

TASK-007'nin ilk dilimi dünya saati, geçit sonrasında bağımsız NPC işi ve kimlikli haber yayılımıyla sınandı. Geniş yaşayan dünya kapsamı ve gerçek arkadaş oturumu açık. [Doğrulama](LIVING_WORLD_REPORT.md)

## DEPTH · D&D mekanikleri ilk dilimi

TASK-006 ilk dilimi, Karanlık Geçit’te sıra, saldırı ve hareketi; iki büyü, envanter, durumlar, ölüm ve yetkili yaratıcı kontrollerle birleştirir. İlk gerçek arkadaş oturumunda akış ve oyuncu özgürlüğü değerlendirilecek. Bu ilerleme B kalite kapısının tamamlandığını göstermez. [Kapsam, kanıt ve açıklar](DND_RULES_REPORT.md)

## IMMERSION · Türkçe ses ilk dilimi

TASK-009’da Türkçe mikrofon girdisi, yetkili oda koltuğu ve yerel sesli anlatım bağlandı. Yerel ve canlı prova var. İlk ses hedefi ve iki ayrı fiziksel cihazla çoklu konuşma açık. [Kanıt ve açıklar](IMMERSION_VOICE_REPORT.md)

TASK-009 dinamik ses sağlayıcı dilimi dört NPC’de temel profilleme ve isteğe bağlı Free adaptörü ekledi. İnsan dinleme, gerçek Fish kalitesi, ağda kesme ve sürdürülebilir ücretsiz kota açık. [Karşılaştırma](DYNAMIC_VOICE_REPORT.md)

## Gelecek arayüz kapsamı

Aşağıdaki ekranlar mevcut aşama sırasını değiştirmez; ilgili aşamada ele alınır. Görsel tasarım Google Stitch'tedir (D30).

| Ekran / kapsam | Bağlı aşama | Kaynak |
| --- | --- | --- |
| **Ayrı Karakter Yaratma ekranı** (mevcut Karakter Kâğıdı'ndan bağımsız; manuel, sesli ve opsiyonel AI destekli akışlar) | IMMERSION / TASK-011 arayüz kapsamı ile birlikte değerlendirilir | [CHARACTER_CREATION.md](CHARACTER_CREATION.md), K33–K37 |
| Karakter portresi üretimi ve onay akışı | TASK-011 (Visual Director hattı) | [CHARACTER_CREATION.md §7–8](CHARACTER_CREATION.md) |
| Oyuncu arayüzünün sadeleştirilmesi | Mevcut sıra içinde 5. madde olarak korunur | [NEXT_TASK.md](NEXT_TASK.md) |

Aktif uygulama görevi `ANTIGRAVITY-005` fiziksel ses kabulüdür ve bu tablo o görevi veya sırasını değiştirmez.

## Ürün yönü — onaylı öncelik (2026-12-11)

**Birincil hedef:** kullanıcı ve arkadaşları için üstün nitelikli bir yapay zekâ Dungeon Master deneyimi sunmak. Aşağıdaki başlıklar bu hedefe hizmet ettiği sürece önceliklidir:

- Uzman DM zekâsı.
- Doğal sesli etkileşim.
- Sahici masaüstü oynanışı.
- Güvenilir çok oyunculu oturum.
- Kalıcı kampanyalar.
- Anlamlı oyuncu özgürlüğü.
- Yaşayan dünya zekâsı.
- Premium sunum.

### Ertelenmiş ürün genişlemesi

İki ek mod **onaylı ancak ertelenmiş** ürün gereksinimidir; bu aşamada uygulanmaz ve birincil AI DM deneyimini geciktirmemeli, seyreltmemeli veya taviz vermemelidir:

1. **İnsan Dungeon Master** modu.
2. **Yapay zekâ destekli İnsan Dungeon Master** modu.

Mimari genişletilebilirlik, ek karmaşıklık getirmeden korunabilir. Bu modlar için etkin olmayan mod seçicileri, yarım özellikler veya ek çalışma zamanı bağımlılıkları **eklenmez**. Ayrıntı: [DECISIONS.md](DECISIONS.md) K43–K44.

### Onaylı orkestrasyon modeli

Gemini Master, yetenekleri doğrulandıkça görev hazırlama ve koordinasyonu aşamalı olarak devralabilir. ChatGPT, özellikle sonuç doğuran görevlerde bağımsız stratejik ve kalite denetçisi olarak kalır. Otomatik ajan dağıtımı **henüz uygulanmadı**; mevcut manuel koordinasyon, yerine geçen yetenekler doğrulanana kadar korunur. Ayrıntı: [DECISIONS.md](DECISIONS.md) K45.

Aktif uygulama görevi `ANTIGRAVITY-005` fiziksel ses kabulüdür; bu bölüm o görevi veya sırasını değiştirmez.

## Yaratıcı zekâ ve DM otoritesi — onaylı davranış yönü (2026-12-11)


2026-12-11 tarihli onaylı oynanış gereksinimleri **kayıt altına alındı**; bu bölüm uygulama iddiası taşımaz. Teknik ayrıntı: [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md). Kararlar: [DECISIONS.md](DECISIONS.md) K46–K60.

**Kapsam:** DM otoritesi ve kişiliği · ilerleme ve ödül bütünlüğü · karakter eksantrikliği · doğaçlama mizah · konuşma ve immersiyon · duygusal ritim · gizem koruma ve oyuncu defteri · görünüm–gerçeklik ve kanıta dayalı belirsizlik · organik anlaşmazlık ve çatışan taahhütler · karakter geçmişi ve duygusal karmaşıklık · tür/ekoloji/kültür/dil çeşitliliği · Vaelthar birincil evren statüsü.

**Ertelenen ürünleştirme (onaylı, uygulanmaz):** insan DM modu · yapay zekâ destekli insan DM modu · prosedürel evren üretimi · prosedürel kampanya üretimi · belirgin üretilmiş karakter/geçmişler · farklı dünya tarihleri ve ana hikâyeler · isteğe bağlı özel evrenler. (K44 genişletildi: K58.)

**Açık denge kararları:** kesin ilerleme takvimi ve kilometre taşı eşikleri; erken/geç ilerleme ivme eğrisi; eksantriklik yoğunluğunun ölçüm yöntemi; ödül seyrekliğinin tehlike ile eşlemesi; Heroic Inspiration sıklık üst sınırı.

**Araştırma önerileri (yapılmış sayılmaz):** Velutan ve SwaggyBark masa dinamiği, Critical Role duygusal anlatım, Dimension 20 doğaçlama teknikleri, deneyimli DM tartışmaları, resmî D&D 2024 mekanikleri. Sahne/karakter/diyalog kopyalanmaz; aktarılabilir ilke çıkarılır.

**Gelecek kabul ölçütleri:** CI V1.0 §19 (12 madde). Benchmark'lar görülmemiş durum kombinasyonlarını sınamalı; ezber değil genelleme aranmalı.

**Ayrıntılı evren tasarımı:** ayrı gelecek görevi. Bu bölüm yeni kanon üretmez; Vaelthar el yapımı birincil evren olarak kalır.

`ANTIGRAVITY-005` aktif uygulama görevi olarak değişmeden korunur; bu bölüm o görevi veya sırasını değiştirmez.

## Anlatı güdümlü sunum — onaylı yön (NP V1.0, 2026-12-11)

2026-12-11 tarihli onaylı sunum gereksinimleri **kayıt altına alındı**; bu bölüm uygulama iddiası taşımaz ve mevcut görev sırasını değiştirmez. Teknik ayrıntı: [ARCHITECTURE.md](ARCHITECTURE.md).

**Kapsam:** anlatı güdümlü görsel senkron · yapısal sunum olayları ve dayanıklılık · roleplay öncelikli tüccar etkileşimi · dinamik çevresel kimlik · yaşayan meyhaneler · premium çok yüzlü zar sunumu · müzik kütüphanesi ve anlatı bütünlüğü · Journal V5 yazılı spesifikasyonu.

**Ertelenen / doğrulanmamış:** zorunlu ağır gerçek zamanlı 3B zar render'ı · her anlatı turu için görsel üretimi · Spotify Jam katılımı ve kimlik doğrulamasının teknik doğrulaması · zar kozmetik mağazası.

**Açık kararlar:** görsel üretim bütçesi ve önbellek politikası · sunum olayı veri şeması · zar animasyon motoru seçimi · kategori–çalma listesi varsayılan haritası.

**Bağımlılık notu:** sunum katmanı, DM anlatı ve ses zamanlamasına bağlıdır; fiziksel ses kabulü (`ANTIGRAVITY-005`) tamamlanmadan bu katman uygulanmaz.

`ANTIGRAVITY-005` aktif uygulama görevi olarak değişmeden korunur; G3 ve MASTER TASK 009 başlatılmadı.

## Ürün hedefi ve orkestrasyon modeli — onaylı yön (2026-12-12)

- **`[ONAYLI]` Birincil hedef (K72):** kullanıcı ve arkadaşları için üstün YZ DM deneyimi. Kalite ölçütleri: uzman DM zekâsı, doğal ses, otantik masaüstü oynanış, güvenilir çok oyunculu, kalıcı kampanyalar, anlamlı özgürlük, yaşayan dünya, premium sunum.
- **`[ERTELENDİ]` İnsan DM ve YZ destekli İnsan DM (K73):** onaylı, uygulanmayacak. Birincil deneyimi geciktirmez; pasif mod seçici veya ek bağımlılık eklenmez.
- **`[ONAYLI]` Orkestrasyon (K74):** Gemini Master koordinasyonu kademeli devralabilir; ChatGPT bağımsız gözden geçirici. Otomatik ajan dağıtımı yok; manuel koordinasyon sürüyor.
- **Durum:** kayıtlı ürün/süreç kararı. G3 başlamadı, ANTIGRAVITY-005 aktif uygulama görevi olarak önceliğini koruyor.
