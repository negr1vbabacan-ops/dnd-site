# Karar ve revizyon kaydı

Yürürlükteki karar için kullanıcı onayı/düzeltmesi ve onu takip eden açık kabul öncelikli. Asistan önerileri plan, tartışmalı gerçek dünya iddiaları ve sayısal tahminler tarihsel referans olarak tutulur.

| Karar | Eski ifade / kaynak | Yürürlükteki yorum / kaynak |
| --- | --- | --- |
| K01 Ürün | ChatGPT veya geniş dağıtımlı özel VTT, 484–756 | Özel Türkçe tarayıcı oyunu, 2–4 + DM, 1453–1485, 2762–2763, 3086–3096 |
| K02 Kurallar | 2014 ve 2024 birlikte, 137 ve 1456 | 2024 temel, uyumlu 2014 ekleri; fiziksel ve animasyonlu sunucu zarı, 1483–1484, 1833–1892 |
| K03 Sağlayıcı | Belirli yeni modeller/kotalar, 2097–2135 | Uygun ücretsiz aday ve hesap doğrulaması, yerel öncelik, sıfır ücret kilidi, 2141–2222, 2633–2714, 2830–2895 |
| K04 Ses ve süre | Bulut dakika tavanı ve yazıya düşme, 2098–2135 | Yerel LiveKit, native ve hibrit hat, süre tavanı hedefi yok, kontrollü kesme, 2223–2315, 3088–3090, 7737–7738, 7782–7820 |
| K05 Müzik | Bardy veya doğrudan Spotify Jam, 2764, 4682 | Kendimizin Music Room'u, izinli parçalar, Spotify/Jam referans, 3153–3154, 4748–4798, 5406, 5529–5680 |
| K06 Anayasa | Mutlak “hayır deme”, sabit kısalık, her nat 1 felaket, 3156–3180 | Makul hamle, dinamik uzunluk, doğal sonuç, mekanik adalet, 3481–3514 |
| K07 Kazor | Alakasız yaratığa kapalı söz ve abartılı örnek, 4229–4271, 4679, 6580–6598 | Seyrek absürt karşılaşma, inandırıcı görünüş, ciddi iç mantık, gerçek risk, 4687, 5053–5058, 6541–6547, 6600–6693, 6926–6948 |
| K08 NPC | Her NPC'ye 16 tam alan, 6797–6869 | Üç DNA seviyesi, ilk gözlemler korunur, koşullu gelişim, 6949–6993, 7054–7085, 7271, 7567–7572, 7701 |
| K09 Epistemik | Public veya known_by şeklinde ilk örnek, 7248–7251 | Yetki + gerçek öğrenme + doğruluk ayrı, DM/NPC bağlamı ayrı, 7558–7563, 7701, 8301–8350 |
| K10 Kalıcılık | Tüm hafıza yazımı async, 7256–7259, 7330–7333 | Zar/HP/ölüm vb. senkron ACID, özet/index kalıcı async, 7565–7566, 7740, 7821–7853 |
| K11 Tekrar | Yakın dönem motiflerini yasakla, 7263–7266 | Esnek ağırlık ve gerekçeli canon istisnası, 7570–7572, 7701 |
| K12 Hız | Tüm prompt <1.500 ve ilk token/tam yanıt, 7348–7355 | 600–1.500 ek hafıza, <1,5 s ilk metin, <2 s ilk ses, <4 s tam normal metin, 7637–7683. <300 ms kesme ayrı ölçüm, 1059–1060. |
| K13 Kurtarma | Event sourcing önerisi, 1173–1174 | JSON/SQLite checkpoint ve mutasyon günlüğü, atomik yazım, kontrollü rollback, 8233, 8239–8248 |
| K14 Canon Guardian | Ağır olabilecek AI doğrulama | Deterministik P0, gerekirse semantik P1, 8234, 8249–8300. Yerel denetim süresi ölçülür. |
| K15 Dünya / kural | Dünya motoruna 5e doğrulama, 7714–7716 | Rules Engine ayrı, 7752–7781 |
| K16 Sahne ve izinler | Özel etkileşim ileri faz | Sözleşme P0, özellik P1 ve sunucu tarafında izolasyon, 8235, 8301–8352 |
| K17 Evren | İlk tasarım önerileri ve 4–5 çağ hedefi, 3942–4134 | Vaelthar V2, altı çağ/bölge, özgünlük ve ahlaki özgürlük, 4209–4224, 4917–5052, 5178–5399 |
| K18 Devir | Dosya ve özet, 3364–3425, 5838–5855 | Satır numaralı arşiv, ekler, matris, denetim ve temiz anahtarlar, 8414–8478 |
| K19 Uygulama | “Başlatıldı”, 8407–8411 | Tarihsel sohbet beyanı. Bu paketin kanıtı dosyalar ve kayıtlı denetimdir. |
| K20 Pakette alınan teknik karar | Kaynak 8233–8248, 8434–8478 ve bu sohbetin sıfır veri kaybı yönlendirmesi | Aktarım bütünlüğü ile oyun kurtarma ayrı. Disk kaybı RPO=0 ayrı arıza alanında dayanıklı onay gerektirir. Boş görünürlük dizisinin anlamı DM kapsamıdır. Her ikisi uygulama öncesi tasarım kararıdır. |

[Kaynak satır eşlemesi](REQUIREMENTS_MATRIX.md)

## 8 Aralık kapsam revizyonu

- **K21 · Tek Vaelthar.** E04, önceki çoklu dünya üretimi ve özgünlük karşılaştırmasını aktif kapsamdan çıkarır. Arşiv fikirleri ve world_id saklanır. Yaklaşık bir ay sonra, gerçek oyun deneyimi ve kullanıcı tercihiyle tekrar gündeme gelebilir.
- **K22 · Doğal konuşma ve yoldaş.** E01–E03 mevcut Voice, World, Memory, Rules ve DM modüllerinde. Yoldaş başına ayrı LLM çağrısı planlanmaz.
- **K23 · Geçmiş, diller, kalite.** E05–E07 kabul. Ek metindeki çoklu evren üretimi maddesi, doğrudan kullanıcı mesajındaki tek evren kararıyla ertelendi. Görseller stil ve davranış kaynaklarıdır.

[Revizyon kaynakları](PHASE_0_SCOPE_UPDATE.md)

## Onay sonrası kararlar

- **K24 · Yerel olasılık.** Normal d20 kontrolü ve saldırı için tam hesap kural motoruna ait; sonuç görünürlüğü sahne izinlerine bağlı. Uygulanan ilk dilim tek d20, sabit değiştirici, avantaj/dezavantaj ve temel kritik.
- **K25 · Proaktif DM.** Tıkanma, pasif uzmanlık, düşman morali, otomatik başarı, kanona uygun oyuncu teorisi, masa/karakter ayrımı, kamera ve bedel teklifleri otomatik değerlendirilir. Oyuncu söz hakkı ve kesinleşmiş kayıt korunur.

## 9 Aralık · TASK-002B

- **K26 · Oyuncu iradesi.** İfade soru, eylem, varsayım, plan, NPC konuşması, kararsızlık, düzeltme veya masa dışı konuşma olabilir. Tanımlı olmayan ifadeler için açık anlatım alanı vardır. Yalnız açıkça hedefi belirtilen geçerli hamle mekanik izin alabilir. Modelin önerisi sunucunun eylem ve hedef koşullarına tabidir. Serbest anlatımdaki anlam hataları gerçek üretim örnekleriyle de incelenir.
- **K27 · Sahne varlığı.** Karanlık Geçit'in sabit sahne kimlikleri ad, takma ad, konum ve durumu taşır. Selma, Haydut ve Darius ayrı kişiler. Mevcut mekanik yalnız Haydut'u çözebilir. Bir dosta açıkça saldırma girişimine o NPC yanıt verebilir. Sunucu bunun sonucunu Haydut'a taşıyamaz.
- **K28 · Sağlayıcı.** Gerçek DM karşılaştırmasının aktif sağlayıcısı Gemini. Önceki HTTP 403 nedeniyle Groq seçeneği geçici olarak devre dışı. Sağlayıcının ilk akış metni ve masada görünen doğrulanmış anlatım farklı ölçümlerdir. [Canlı regresyon](TASK-002B_REPORT.md)

## 2026-12-09 · Geliştirme yöntemi

Vertical Slice ve iteratif kalite yöntemiyle önce küçük, baştan sona oynanabilir Vaelthar macerası kurulur. TASK-003 hafıza ve kanon temeli kullanılır. Mevcut görev kimlikleri, 89 gereksinim, D/C/B/A/S/S+ ölçütleri ve 18/40 günlük hedefler geçerli. İhtiyaç duyulan dar altyapı erken alınabilir. Gerçek küçük prova geniş kapsamlı PLAYTEST aşamasını beklemez. [Kullanıcı kararı](SOURCE/POST_ARCHIVE_REQUESTS.md#vertical-slice-strategy)

## 2026-12-11 · Tabletop Authenticity Doctrine V1.0

Sahicilik doktrininin tek kaynağı [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md) dosyasıdır. Aşağıdaki maddeler dizin kaydıdır; ayrıntı ve madde numaraları o belgede tutulur.

- **K29 · Sahicilik doktrini kabul edildi.** D01–D30 maddeleri kayıtlı karar olarak yürürlükte. Çekirdek: Vaelthar sahici, ses öncelikli masaüstü D&D deneyimidir; arayüz rol yapmayı, hayal gücünü ve keşfi destekler, yerini almaz.
- **K30 · Etkileşim ve savaş bilgisi sınırı.** Doğal DM iletişimi birincil, manuel kontroller ikincil; önceden tanımlı diyalog seçenekleri ve otomatik en iyi hamle önerisi yok. Düşmanda sayısal HP, yüzde, öngörülen öldürücü hasar, AC, direnç, bağışıklık, tehdit derecesi ve gelecek eylem otomatik gösterilmez; sağlık sürekli animasyonlu yeşil–sarı–kırmızı çubukla temsil edilebilir. İç hesap standart 5e 2024 kurallarıyla korunur.
- **K31 · Bilgi ve keşif sınırı.** Zorluk zar öncesi belirlenir ve sonradan sonuç lehine değiştirilmez; otomatik başarı olasılığı gösterilmez. Kişisel pasif/aktif algı desteklenir, bir karakterin keşfi otomatik olarak herkese mal olmaz, özel teslim desteklenir. Eşya nadirliği, gerçek değer, gizli büyü, lanet ve anlatısal önem otomatik açılmaz; NPC aldatması meşrudur ve ifşa edilmez. Hedefler ana/yan görev olarak sınıflandırılmaz. Görsel, müzik, dosya adı, meta veri ve API yanıtları gizli bilgi sızdırmaz; meşru keşfedilen bilgi yapay olarak saklanmaz. Zero-Waste Critical korunur.
- **K32 · Araç ve sahiplik.** Bulut görsel geliştirme yeni bilgisayar gerektirmez; ComfyUI opsiyonel kalır; güncel görsel tasarım aracı Google Stitch'tir ve Accio arayüzü bağımsız yeniden tasarlamaz (ORCH-POLICY-VISUAL-001 ile uyumlu).

**Açık tasarım adayları** (uygulama değil): gizli 1–20 karşılaşma tehdit ölçeği, sağlık çubuğu renk eşikleri, özel keşif teslim yöntemi, karaktere uygun bilgi filtresi, eşya görünümü–nadirlik eşlemesi, NPC aldatma denetimi, bilgi sızıntısı denetim listesi. Ayrıntı: [AUTHENTICITY_DOCTRINE.md §4](AUTHENTICITY_DOCTRINE.md).

**Çelişki çözümleri:** DM anayasası §8 ve §24, MASTER_CONTEXT ana hikâye ifadesi, arayüzdeki sayısal can/zırh göstergeleri, "Macera hamleleri" listesi ve E08 olasılık hesabı için yürürlükteki yorum [AUTHENTICITY_DOCTRINE.md §3](AUTHENTICITY_DOCTRINE.md) içindedir. Eski metinler silinmedi.

**Uygulama durumu:** Bu kararlar kayıtlıdır; doktrin kapsamında arayüz veya uygulama kodu değiştirilmedi.

## 2026-12-11 · Oyuncu sahipliğinde karakter yaratma

Tek kaynak [CHARACTER_CREATION.md](CHARACTER_CREATION.md). Aşağıdakiler dizin kaydıdır.

- **K33 · Oyuncu sahipliği onaylandı.** Her oyuncu kampanyaya katılmadan önce kendi özgün karakterini yaratabilir. Gelecekte ayrı bir **Karakter Yaratma ekranı** açılır ve mevcut **Karakter Kâğıdı** arayüzünden ayrı kalır. Karakter kimliği, kişiliği, geçmişi ve kararları oyuncuya aittir, AI DM'e değil. Ad, tür, sınıf/alt sınıf, geçmiş, görünüm, kişilik, ilkeler, bağlar, kusurlar, inançlar, korkular, alışkanlıklar, hırslar, aile geçmişi, önceki ilişkiler ve kişisel geçmiş oyuncu tarafından yazılır; opsiyonel alanların tamamı zorunlu değildir ve serbest yazım önceden tanımlı seçeneklere tercih edilir.
- **K34 · Onaysız yeniden yazım yasağı.** Oyuncunun kimliği veya geçmişi onayı olmadan hiçbir ajan/model/DM tarafından yeniden yazılmaz. DM soru sorabilir, kural açıklayabilir, tutarsızlık bildirebilir; sahipliği devralamaz.
- **K35 · Yaratma yöntemleri.** Manuel yaratma, DM ile doğal sesli konuşma ve **opsiyonel** AI destekli yaratma birlikte değerlendirilir. AI yardımı zorunlu değildir; otomatik alan doldurup kilitleme yapamaz.
- **K36 · 5e 2024 uyumu.** Fiziksel zar, dijital zar, Point Buy ve Standard Array desteklenir; tür, geçmiş, sınıf, alt sınıf, yetkinlik, ekipman ve başlangıç kaynakları doğrulanır. Otomatik en güçlü yapı önerisi veya sınıf güç sıralaması yapılmaz (D03).
- **K37 · Dünya, gizlilik ve görsel.** Onaylı geçmiş yaşayan dünya, hafıza, NPC zekâsı, ilişki, bilgi görünürlüğü ve sonuç sistemleriyle entegre olur; her öğe kampanyaya zorlanmaz, kişisel sonuç garanti edilmez, kurulmuş geçmiş ile olası gelecek gelişmeler ayrılır. Gizlilik beş katmanda tutulur (kamu kimliği, oyuncuya özel, ortak grup, yalnız DM, doğrulanmamış inanç) ve D14–D15, D23–D26 ile uyumludur. Portre üretimi Visual Director Engine, Prompt Architect, Style Bible, Visual Memory ve Visual Quality Gate yeniden kullanımıyla planlanır; ComfyUI zorunlu değildir; ekranın görsel tasarımı Google Stitch'tedir ve Accio arayüz tasarlamaz (D29, D30).

**Tasarım adayları** (uygulama değil): yaratma sihirbazı, sesli rehberli yaratma, taslak kaydetme/devam, portre üretimi ve onayı, özel geçmiş yönetimi, DM dünya tutarlılık doğrulaması, karakter içe/dışa aktarma, kampanyaya özgü kısıtlar, kampanya öncesi opsiyonel yaratma oturumu. Ayrıntı: [CHARACTER_CREATION.md §8](CHARACTER_CREATION.md).

**Uygulama durumu:** gereksinim kaydı; bu kapsamda uygulama kodu ve arayüz tasarımı yok. Aktif görev `ANTIGRAVITY-005` ve MCP öncelikleri korunuyor.

## 2026-12-11 · Organik oynanış V1.1

Tek kaynak dağılımı: doktrin maddeleri [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md) §7 (D31–D40), DM davranışı [DM_CONSTITUTION.md](DM_CONSTITUTION.md) §27, dünya/düşman/söylenti [WORLD_ENGINE.md](WORLD_ENGINE.md) "Yaşayan dünya V1.1", mekanik ve karakter kaynakları [RULES_ENGINE.md](RULES_ENGINE.md) "V1.1", arayüz [CHARACTER_CREATION.md](CHARACTER_CREATION.md) §12, kapsam ve kabul senaryoları [ARCHITECTURE.md](ARCHITECTURE.md) "V1.1 · Oynanış yetenek kapsamı".

- **K38 · Oyuncu özgürlüğü.** Yaratıcı eylem doğal dille denebilir; çevresel etkileşim, doğaçlama savaş, yaratıcı çözüm, şiddetsiz çözüm, oyuncu tanımlı hedef ve beklenmedik ama mantıklı strateji desteklenir. Rule of Cool dünya gerçeğini, mekanik kısıtı veya anlamlı sonucu iptal etmez. Optimal eylem önerilmez, ana hikâyeye zorlama yok.
- **K39 · Organik sonuç.** Başarısızlık anlamlıdır; tam/kısmi başarı, kaynak kaybı, kaçırılan fırsat, artan tehlike, komplikasyon, yaralanma, ölüm, ilişki değişimi ve gerekçeli yeni fırsat mümkündür. Fail forward garanti değildir, katı kategoriler ve otomatik ödül yok; sonuç eylem+koşul+mekanikten çıkar. Oyuncular keşif ve olayları kalıcı kaçırabilir; hazır içerik zorla sokulmaz.
- **K40 · Masa dinamiği ve niyet–taahhüt.** DM ne zaman susacağını bilir; oyuncular arası sohbet, planlama ve rol yapma bölünmez. Uyanma sözcüğü gerekmez; hafif bağlam yönlendirmesi gereksiz model çağrısını önler. Tartışma/hipotetik/planlama kaynak tüketmez, zar atmaz, zamanı ilerletmez; yalnız doğrulanmış taahhüt mutasyon üretir. Ağır sonuçlu belirsizlikte tek netleştirme, sıradan eylemde gereksiz teyit yok. Sakin sahne ve duygusal an ek olay zorlamaz; zorlama mizah ve oyuncuya duygu atfı yok.
- **K41 · Yaşayan dünya, düşman ve söylenti.** NPC bağımsız hedef ve ilişki taşır, konuşma başlatıp bitirebilir, reddedebilir, ihanet edebilir; sabit arketip zorunlu değildir. Düşman yalnız meşru bilgiyle (gözlem, sağ kalma, tanıklık, casusluk) uyarlanır; karakter kâğıdı, gözlenmemiş büyü/ekipman, kalan yuva ve yalnız-DM bilgisi bilinemez; geriye dönük direnç uydurulmaz. Nesnel gerçek, tanıklık, söylenti, yalan, efsane ve itibar ayrıdır; evrensel itibar puanı yoktur, yanlış söylenti gerçeği ezmez. Fraksiyon ve olaylar mevcut zaman modeliyle ilerler, yapay duraklatma ve zorunlu kesişme yok.
- **K42 · Yetenek tabanlı arayüz ve otoriter karakter bilgisi.** Büyü Kitabı yalnız meşru büyü erişimi olan karakterde görünür (sınıf, alt sınıf, seviye, çok sınıflılık, feat, tür kaynaklı büyü); büyü yapamayan karakterde boş/kilitli girdi yok; keşfedilmemiş açılım gösterilmez; sınıf başına ayrı arayüz yazılmaz. DM karakter yeteneklerini yetkili durumdan alır; bilinen büyü ile kullanılabilir büyü ayrıdır, kaynak uydurulmaz veya haksız engellenmez, deterministik doğrulama tercih edilir, büyü inceleme icradan ayrıdır, yalnız doğrulanmış taahhüt kaynak tüketir, DM görünümü yetkisiz tarafa açılmaz, her turda tüm kâğıt enjekte edilmez.

**Uygulama durumu:** 20 gereksinim satırının tamamı en fazla PARTIALLY IMPLEMENTED; hiçbiri bu kayıtla uygulanmış sayılmaz. Ayrıntı ve 22 kabul senaryosu [ARCHITECTURE.md](ARCHITECTURE.md).

## 2026-12-11 · Ürün yönü ve orkestrasyon modeli

- **K43 · Birincil ürün hedefi.** Kullanıcı ve arkadaşları için üstün nitelikli AI Dungeon Master deneyimi birincil hedeftir. Öncelik sırası: uzman DM zekâsı, doğal sesli etkileşim, sahici masaüstü oynanışı, güvenilir çok oyunculu oturum, kalıcı kampanyalar, anlamlı oyuncu özgürlüğü, yaşayan dünya zekâsı, premium sunum. Bu başlıklar birbirine karşı değil, aynı hedefe hizmet eder; hiçbiri diğerini gerekçesiz bastırmaz.
- **K44 · Ertelenmiş modlar.** "İnsan Dungeon Master" ve "Yapay zekâ destekli İnsan Dungeon Master" modları onaylı ürün gereksinimleridir ancak **ertelenmiştir**. Şimdi uygulanmaz; birincil AI DM deneyimini geciktirmemeli, seyreltmemeli veya taviz vermemelidir. Genişletilebilirlik yalnız ek karmaşıklık getirmeden korunur: etkin olmayan mod seçicisi, yarım akış ve bu modlar için ek çalışma zamanı bağımlılığı eklenmez. Kayıt yeri: [ROADMAP.md](ROADMAP.md) "Ürün yönü" bölümü.
- **K45 · Orkestrasyon modeli.** Gemini Master, yetenekleri doğrulandıkça görev hazırlama ve koordinasyonu aşamalı devralabilir; otomatik ajan dağıtımı henüz uygulanmadı ve varsayılmaz. Mevcut manuel koordinasyon, yerine geçen yetenek doğrulanana kadar korunur. ChatGPT, özellikle sonuç doğuran görevlerde bağımsız stratejik ve kalite denetçisidir; denetimi görev gerekliliği, mimari alternatifler, ajan/model seçimi, kaynak verimliliği, kanıt kalitesi ve S+ hazırlığı üzerinden yapar.

**Uygulama durumu:** kayıt kararı. Bu maddelerle uygulama kodu, arayüz veya mod seçici eklenmedi; `ANTIGRAVITY-005` aktif uygulama görevi olarak korunur.

## 2026-12-11 · Yaratıcı zekâ, DM otoritesi ve evren vizyonu (CI V1.0)

Kullanıcı onaylı oynanış gereksinimleri. Teknik/davranışsal ayrıntı ve örnekler: [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md). İlgili bölümler: [DM_CONSTITUTION.md](DM_CONSTITUTION.md) §28, [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md) §8 (D41–D50), [WORLD_ENGINE.md](WORLD_ENGINE.md) V1.2, [CHARACTER_CREATION.md](CHARACTER_CREATION.md) §13, [MEMORY_ENGINE.md](MEMORY_ENGINE.md) V1.2, [ROADMAP.md](ROADMAP.md).

- **K46 · DM kişiliği ve otoritesi.** DM deneyimli bir insan DM gibi davranır: güçlü otorite, düşük oyuncu memnun etme eğilimi, tavizsiz ama adil hüküm, gerçek tehlike ve anlamlı sonuç, kısıtlı ödül, üstün doğaçlama, doğal ve kısa tepkiler, güçlü karakter oyunculuğu. Oyuncu hatasından yapay koruma, keyfî ceza ve zar manipülasyonu yoktur. İmkânsız eylem ile alışılmadık ama gerçekten yaratıcı eylem ayrı değerlendirilir.
- **K47 · İlerleme ve ödül bütünlüğü.** Seviye ilerlemesi anlamlı macera sonu, hikâye kilometre taşı ve gerçek başarımdan doğar; tekrarlanan oyuncu talebi gerekçe değildir. Erken ilerleme daha erişilebilir olabilir, geç ilerleme giderek daha çok hak edilir. Kazanılmış ilerleme keyfî tutulmaz. Heroic Inspiration D&D 2024 kuralları ve anlamlı oynanış koşullarıyla işletilir. Kesin takvim açık denge kararıdır.
- **K48 · Yüksek karakter eksantrikliği.** "On karakterin yaklaşık yedisi belirgin/tuhaf/çelişkili" bir yaratıcı yöndür, üretim kotası değildir. Eksantriklik komedyenlik değildir; yetkin, ayağı yere basan, duygusal olarak inandırıcı bireyler korunur. Aynı gimmick tekrar kullanılmaz.
- **K49 · Doğaçlama mizah.** Mizah yazılı şaka değil, inandırıcı karakter etkileşiminden doğan sonuçtur. NPC bilişi, hafızası ve çıkarıyla tutarlı hatalı akıl yürütme korunur; diyalogda otomatik düzeltilmez. Yetkili işlem defteri gerçek ödeme ve sözleşme borcunu NPC'nin inancından bağımsız tutar.
- **K50 · Konuşma ve immersiyon.** NPC konuşması eğitim, zekâ, bölge, kültür, konum, meslek, kişilik ve duyguya göre farklılaşır; evrensel teatral monolog yoktur. Destansı unvanın sıradan takma ada indirgenmesi karaktere bağlıdır. DM kontrollü roleplay'de modern referans ve evren dışı şaka yoktur. **Kampanya başına en fazla bir** Kazor benzeri abartılı kendini mitolojileştiren kahraman arketipi.
- **K51 · Duygusal ritim.** Ölüm, yas, ağır trajedi, kritik tehlike ve ciddi duygusal yüzleşmelerde ton kıran absürtlük bilinçli olarak sokulmaz; her etkileşime komedi zorlanmaz. Görmezden gelinen olay görmezden gelinmiş kalabilir.
- **K52 · Gizem koruma ve oyuncu defteri.** DM otomatik olarak önemli ifade çıkarmaz, keşif/ipucu/özet üretmez, teori onaylamaz, görev hedefi yaratmaz, arayüz meta verisiyle anlam sızdırmaz. Oyuncu defteri yalnız tarafsız kronolojik geçmiş, oyuncu notları, açıkça oluşturulmuş kişisel hedefler ve özel notları taşır. **Journal V5 bilgi mimarisi korunur.** DM özel hafızası ayrıdır; müzik gizli ipucu dedektörü değildir. *(Kanonik konum: yazılı Journal V5 spesifikasyonu [MEMORY_ENGINE.md](MEMORY_ENGINE.md) "Journal V5 — kanonik bilgi mimarisi" bölümündedir; dört bölüm dışında işlev eklenmez.)*
- **K53 · Görünüm–gerçeklik ve kanıta dayalı belirsizlik.** Görünüm, atmosfer ve itibar nesnel gerçeği açığa vurmaz; ters köşe her karşılaşmada yapılmaz; dünya gerçeği geriye dönük değişmez, tehdit karşılaşma zorlamak için taşınmaz. Yetenek kontrolü yalnız kanıtın desteklediği bilgiyi verir; optimal karar açıklanmaz; meşru kesin bilgi saklanmaz; sonucu açık durumda gereksiz zar istenmez (Zero-Waste Critical korunur).
- **K54 · Organik anlaşmazlık ve çatışan taahhütler.** Oyuncular kanıtı farklı yorumlayabilir, ayrışabilir, rakip teori kurabilir, partiyi meşru olduğunda bölebilir. DM anlaşmazlığı otomatik çözmez, konsensüs zorlamaz, tartışma sürüyor diye keyfî tehlike sokmaz. Karakterine tutarlı dezavantajlı seçim meşru sonuçlarının ötesinde cezalandırılmaz, sonuçları da silinmez.
- **K55 · Karakter geçmişi ve duygusal karmaşıklık.** Geçmiş (değerler, korkular, hassasiyetler, aile, ilişkiler, sözler, inançlar, hırslar) oynanışta anlamlı karşılık bulur. DM oyuncu karakterinin duygularını/kararlarını/kişilik gelişimini dikte etmez; her karşılaşma geçmişe bağlanmaz; aynı kırılganlık tekrar sömürülmez; hassas temalar için masa sınırları sürprizler açığa çıkarılmadan kurulur.
- **K56 · Tür, ekoloji, kültür ve dil çeşitliliği.** Biyolojik/ekolojik/kültürel çeşitlilik hedeflenir (toplu zihin ağları, koloni örgütlenmeleri, ağdan kopmuş bireyler, alışılmadık bireysellik/zaman/sahiplik kavramları, mantar hafıza ağları). Aynı türün bireyleri arasında bireysel farklılık korunur. Otomatik çeviri yoktur; Insight bilinmeyen dili çevirmez; ses/altyazı/transkript/defter karakter bilgi sınırına uyar. **Bu örnekler kanon değildir.**
- **K57 · Vaelthar birincil evren.** El yapımı birincil evren: kullanıcı ve arkadaşlarının ilk evreni, ürünleştirmede varsayılan önerilen evren, geniş ve tarihsel olarak tutarlı, kültür/dil/coğrafya/tür/ekosistem/uygarlık bakımından zengin, çoklu kampanyayı taşıyan, derin gizemli. Bu kayıt yeni kanon üretmez.
- **K58 · Ertelenen ürünleştirme (K44 genişletmesi).** Onaylı ama ertelenmiş: insan DM modu, yapay zekâ destekli insan DM modu, prosedürel evren üretimi, prosedürel kampanya üretimi, belirgin üretilmiş karakter/geçmişler, farklı dünya tarihleri ve ana hikâyeler, isteğe bağlı özel evrenler. Üretilen evrenler rastgele isim değil anlamlı farklılık taşımalıdır. Çekirdek DM mimarisi evrene özgü içerikten bağımsız tutulur, erken soyutlama yapılmaz.
- **K59 · Araştırma ve genelleme.** Önerilen inceleme kaynakları: Velutan/SwaggyBark masa dinamiği, Critical Role duygusal anlatım, Dimension 20 doğaçlama, deneyimli DM tartışmaları, resmî D&D 2024 mekanikleri. Araştırma yapılmış sayılmaz; sahne/karakter/diyalog kopyalanmaz, ilke çıkarılır. Gelecek benchmark'lar görülmemiş kombinasyonları sınamalı, ezber değil genelleme aramalıdır.
- **K60 · Sahiplik ve model ayrımı.** K45 korunur: kullanıcı+ChatGPT felsefe/yaratıcı gereksinim, Gemini araştırma/mimari/koordinasyon, Codex veya Antigravity gerekçelendirildiğinde karmaşık DM zekâsı uygulaması (**K92 ile güncellendi: Claude; Antigravity kullanılmıyor**), Accio dokümantasyon/rutin uygulama/doğrulama. Kodlayan modelin çalışma zamanı DM modeli olacağı varsayılmaz; runtime DM modelleri eşdeğer benchmark senaryolarıyla değerlendirilir. Bu görevde ajan görevi atanmadı.

### Yürürlükten kaldırılan / düzeltilen maddeler

- **Kısmi yürürlükten kaldırma:** DM_CONSTITUTION "Mizah ve örneklerin kabul ölçütleri" içindeki *"belirli aralıklarla rastgele komplikasyon ekleme"* yaklaşımı, K49'un karakter-bilişi temelli mizah ilkesi lehine geçersizdir. Rastgele komplikasyon yalnız dünya mantığı gerekçelendirdiğinde kullanılabilir.
- **Ek sınır:** Kazor tipi abartılı kendini mitolojileştiren kahraman arketipi için önceki sınırsız tekrar yerine **kampanya başına 1** üst sınırı geçerlidir (K50).
- **Genişletme (iptal değil):** D34 (otomatik optimal eylem önerilmez) K53 ile genişletildi; D36–D40 (anlamlı başarısızlık, kaçırılabilir içerik) K53–K54 ile uyumlu, değişmedi.

**Uygulama durumu:** kayıt kararı. Bu blokla oynanış kodu, arayüz, ses veya yeni motor eklenmedi; `ANTIGRAVITY-005` aktif uygulama görevi olarak korunur; G3 ve MASTER TASK 009 başlatılmadı.

## 2026-12-11 · Anlatı güdümlü sunum doktrini (NP V1.0)

Kullanıcı onaylı sunum ve etkileşim gereksinimleri. Teknik ayrıntı: [ARCHITECTURE.md](ARCHITECTURE.md) "Anlatı güdümlü sunum senkronizasyonu V1.0", [VOICE_ENGINE.md](VOICE_ENGINE.md) "Müzik kütüphanesi ve anlatı bütünlüğü V1.0", [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md) §21–§22, [MEMORY_ENGINE.md](MEMORY_ENGINE.md) "Journal V5 — kanonik bilgi mimarisi". İlgili doktrin maddeleri: AUTHENTICITY_DOCTRINE §9 (D51–D58).

- **K61 · Anlatı güdümlü görsel senkron.** DM dünyayı fiilen anlattığı sözle yönetir; görsel sunum anlatıyı izler, öncelemez. Bir yanıtın tamamı anlatı verilmeden görsel olarak açılmaz.
- **K62 · Yapısal sunum olayları.** Görsel, yetkili anlatı açığa çıkışından önce görünür olamaz; anahtar sözcük eşleşmesi veya sabit gecikme yerine gerçek ses çalmasıyla hizalanmış yapısal olaylar tercih edilir.
- **K63 · Sunum dayanıklılığı.** Kesilen/iptal edilen anlatı, oyuncu araya girmesi, geciken üretim, eksik varlık, ağ gecikmesi, yeniden bağlanma, özel bilgi, yinelenen ve bayat olaylar hesaba katılır; görsel yoksa anlatı bloklanmaz, açığa çıkış uydurulmaz.
- **K64 · Roleplay öncelikli tüccar.** Otomatik tüccar katalogları varsayılan değildir; tüccarın bildiği, sahip olduğu, sunduğu, sakladığı ve reddettiği DM tarafından belirlenir.
- **K65 · Bilgi görünürlüğü.** Yalnız gözlemlenebilir veya meşru biçimde iletilmiş bilgi gösterilir; gerçek nadirlik, değer, sahicilik, gizli özellik, lanet ve tüccar dürüstlüğü otomatik açığa çıkmaz. İnceleme satın alma taahhüdü değildir.
- **K66 · Zar–gerçek sınırı.** Zar bilgi keşfini, pazarlığı, erişimi ve rastlantısal fırsatları etkiler; yerleşik gerçeği geriye dönük değiştirmez, gizli DC'yi açıklamaz.
- **K67 · Dinamik çevresel kimlik.** Mekânlar coğrafya, kültür, mimari, yerel türler, ekonomi, hava, saat, nüfus ve önceki olaylara göre farklı görsel kimlik taşır; dönüşte görsel süreklilik korunur, tek genel mekân yeniden kullanılmaz.
- **K68 · Yaşayan meyhaneler.** Meyhane yaşanılan yerdir: çok masa, müşteri, personel, uygun yerde müzik, yeme-içme, oyun, sıradan sohbet ve bağımsız NPC etkinliği. Her müşteri/sohbet görev değildir; atmosfer dünya durumunu izler.
- **K69 · Premium zar sunumu.** Dairesel sayı göstergesi yerine çokyüzlü zarlar (D4–D100), avantaj/dezavantaj, fiziksel sonuç girişi, dijital atış, gerçekçi animasyon ve ses, isteğe bağlı kozmetik, ölçülü doğal-20 efekti; animasyon yetkili sonucu belirlemez, ağır 3B render zorunlu değildir.
- **K70 · Müzik kütüphanesi ve anlatı bütünlüğü.** Spotify Jam yönü korunur; çalma listesi seçimi, kategori tarama, kategori→liste eşlemesi, host yapılandırması ve yetkili manuel müdahale desteklenir. Müzik gizli bilgi sızdırmaz, yeni müzik üretilmez, doğrulanmamış entegrasyon iddia edilmez.
- **K71 · Journal V5 yazılı spesifikasyonu.** Dört bölüm (Konuşma Geçmişi, Kişisel Notlar, Kişisel Hedefler, Özel Notlar) kanonik olarak [MEMORY_ENGINE.md](MEMORY_ENGINE.md) içinde kayıtlıdır; otomatik çıkarım, NPC dosyası, özet, önerilen hedef, önem etiketi ve gizem yorumu yoktur; sesli dikte oyuncunun kendi sözlerini kaydedebilir.

### İlişki ve düzeltmeler

- **K52 güncellemesi:** Journal V5 için yazılı spesifikasyon eksikliği K71 ile kapatıldı; dört kalem sınırı değişmedi.
- **Genişletme (iptal değil):** D41–D46 (görünüm–gerçeklik, kanıt, Zero-Waste Critical) D51–D55 ile sunum katmanına genişletildi; K46–K56 davranış maddeleri korunur.
- **Yeni kısıt:** Otomatik tüccar kataloğu ve tam eşya açıklaması zorunluluğu varsayılan kabul edilmez (K64, D53, D57).
- **Yürürlük notu (çelişki):** ARCHITECTURE "Tur akışı" 5. adımındaki **bağımsız görsel/ses/müzik yayın bütçesi**, anlatı tamamlanmadan görsel gösterebildiği için NP V1.0 ile çelişir. Uygulamada NP V1.0 esas alınır; mevcut kod bu görevde değiştirilmedi.
- **Durum:** Bu maddeler **kayıtlı gereksinimdir**; arayüz, animasyon, görsel üretim, ses veya Spotify entegrasyonu uygulanmadı.

**Uygulama durumu:** kayıt kararı. `ANTIGRAVITY-005` aktif uygulama görevi olarak değişmeden korunur; G3 ve MASTER TASK 009 başlatılmadı.

## 2026-12-12 · Ürün hedefi, ertelenen modlar ve orkestrasyon modeli (K72–K74)

2026-12-12 tarihli kullanıcı onaylı ürün ve orkestrasyon kararları. K58'i genişletir; hiçbir eski maddeyi iptal etmez.

- **K72 · Birincil ürün hedefi.** Kullanıcı ve arkadaşları için **üstün bir YZ Dungeon Master deneyimi** teslim etmek. Öncelik sırası: uzman DM zekâsı, doğal sesli etkileşim, otantik masaüstü oynanış, güvenilir çok oyunculu, kalıcı kampanyalar, anlamlı oyuncu özgürlüğü, yaşayan dünya zekâsı, premium sunum. Bu öncelikler yeni özellik ekleme gerekçesi değil, mevcut kapsamın kalite ölçütüdür.
- **K73 · Ertelenen ürün modları (onaylı, uygulanmayacak).** İki mod gelecekteki ürünleştirme için onaylanmıştır: (1) **İnsan Dungeon Master**, (2) **YZ destekli İnsan Dungeon Master**. Şimdi uygulanmaz; birincil YZ DM deneyimini geciktirmemeli, seyreltmemeli veya zayıflatmamalıdır. Yalnızca bu modlar için pasif mod seçici, bitmemiş özellik veya ek çalışma zamanı bağımlılığı **eklenmez**; gereksiz karmaşıklık doğurmayan makul mimari genişletilebilirlik korunur.
- **K74 · Onaylı orkestrasyon modeli.** **Gemini Master**, yetenekleri doğrulandıkça görev hazırlama ve koordinasyonu kademeli olarak devralabilir. **ChatGPT bağımsız stratejik ve kalite gözden geçirici** olarak kalır; özellikle sonuç doğuran atamalarda. Bağımsız inceleme şunları değerlendirir: görev gerekliliği, mimari alternatifler, ajan ve model seçimi, kaynak verimliliği, kanıt kalitesi, S+ hazırlığına ilerleme. **Otomatik ajan dağıtımı uygulanmış sayılmaz**; yeterlilik doğrulanana kadar mevcut manuel koordinasyon korunur.
- **Yürürlük notu.** K72–K74 ürün yönü ve süreç kararlarıdır; hiçbiri kod, arayüz veya çalışma zamanı davranışı olarak uygulanmış değildir. G2 kapandı, G2.1 açık, G3 başlamadı; ANTIGRAVITY-005 aktif uygulama görevi olarak korunur.

## 2026-12-12 · Görsel yön — arayüz/sanat ayrımı, dinamik sahne, çeşitlilik, zar (K75–K78)

- **K75 Arayüz ve sanat eseri ayrımı:** Stitch öncelikle UI/UX tasarım aracıdır. Stitch'in ürettiği çevre ve karakter görselleri geçici ve değiştirilebilir referanstır. Nihai çevre görselleri, NPC portreleri, yaratıklar, ekipman ve sinematik illüstrasyonlar yüksek kaliteli görsel üretim modelleriyle üretilir. Yalnızca sanat kalitesini artırmak için ek Stitch iterasyonu istenmez. Premium frontend uygulaması Codex, Antigravity ve diğer yetkin uygulama ajanlarında kalır (**K92 ile güncellendi: Claude; Antigravity kullanılmıyor**); Accio yürürlükteki görsel tasarım sahipliği politikasına uyar (`Beyin/ORCHESTRATOR_POLITIKA.md`: görsel karar Gemini Master / Codex / Antigravity'de, Accio onaylanmış tasarımı uygular).
- **K76 Dinamik sahne görselleri:** Sahne görseli bir UI şablonuna kalıcı bağlanmaz; aynı oynanış arayüzü farklı mekân, hava, günün saati, nüfus ve anlatı durumlarını destekler. Gelecekte yetkilendirilmiş manuel sahne görseli içe aktarma/değiştirme kontrolü sağlanır; kampanya sahibi arayüzü yeniden tasarlamadan dışarıda üretilmiş görseli verebilir. Manuel değişim kanonik dünya durumunu değiştirmez, gizli bilgi açığa çıkarmaz ve anlatıyı kesmez; anlatı güdümlü sunum senkronizasyonu (K61–K63) korunur.
- **K77 Dünya tutarlı görsel çeşitlilik:** Çevre görselleri yerleşik bölgesel demografi, kültür, mimari, meslek, refah, hava ve güncel dünya durumunu yansıtır. Bir şehir meyhanesi otomatik olarak yalnız insan nüfusuyla açılmaz; aynı şekilde her fantastik tür her mekâna zorla yerleştirilmez. Tür dağılımı dünya mantığı, göç, ticaret, yerel tarih ve yerleşik nüfusa uyar. Tekrar eden yüzler, birbirinin aynı meyhane kompozisyonları ve jenerik fantastik klişeler kabul edilmez. K67 ve K56 yürürlükte kalır; K56'nın "kanon değil" kaydı korunur.
- **K78 Premium zar (K69'u rafine eder):** Stitch V7 zar görseli nihai kalite hedefi değildir. Nihai uygulama gerçek, hafif, animasyonlu 3B zarı desteklemelidir: fiziksel olarak inandırıcı kristal malzeme, okunabilir yüzler, doğru sonuç ve avantaj/dezavantaj için bağımsız zarlar. Görsel animasyon yetkili zar sonucunu asla değiştirmez. Fiziksel zar girişi ve sesle sonuç bildirme korunur. Render teknolojisi ölçülen performans ve uygulama fizibilitesine göre sonra seçilir; K69'un "ağır 3B zorunlu değil" kuralı yürürlükte kalır.
- **Kapsam:** Bu dört karar yalnız görsel yön ve varlık sahipliğini kaydeder; oynanış, arayüz veya render kodu uygulanmadı. Kanonik yerleşim: sahiplik + dinamik sahne + zar hedefi `ARCHITECTURE.md` "Görsel varlık sahipliği, dinamik sahne ve zar kalitesi V1.0"; dünya tutarlı çeşitlilik `CREATIVE_INTELLIGENCE.md` §23.
- **Durum:** kayıtlı karar, uygulama değil. `ANTIGRAVITY-005` aktif fiziksel ses kabul gereksinimi olarak korunur; G3 ve MASTER TASK 009 başlatılmadı.

## 2026-12-12 · Dünya özgürlüğü ve bölgesel kimlik (K79–K83)

- **K79 Derin bölgesel kimlik:** her büyük ülke kendi tarih, kültür, kurum, siyasi ilişki, ekonomi, inanç ve çatışma setine ve bağımsız kampanya potansiyeline sahiptir; nesiller/büyü/hastalık/bilim/toplumsal bölünme/kurumsal yozlaşma/uluslararası ilişki zincirleri birbirine bağlanabilir; tek tip anlatı şablonu yok; özgün lore, Velutan kopyası yok.
- **K80 Coğrafi özgürlük:** oyuncu kampanya boyunca tek ülke/şehir/yerleşimde kalabilir; DM hazır içerik gerekçesiyle keşfedilmemiş bölgeye asla zorlamaz.
- **K81 Kendi yönlendirdiği yaşam:** sıradan meslek, ilişki, siyasi hedef, kişisel proje, ticaret, araştırma veya bağımsız macera geçerli; ana hikâye ve efsanevi kahramanlık zorunlu değil; barışçıl yaşam geçerli seçim.
- **K82 Merkezî olmayan yaşayan dünya:** tarih ve hizipler kurulu dünya saatine göre ilerler, olaylar oyuncuyu beklemez, keşfedilmemiş içerik keşfedilmeden kalabilir, kaçırılan fırsat otomatik dönmez, yönlendirme için olay uydurulmaz, kaçırılan hikâye için meta uyarı yok, doğal sonuç ve meşru bilgi yayılımı korunur.
- **K83 Bağımsız kampanyalar:** tek bölge ana hikâyeye bulaşmadan ciddi kampanya taşır; oyuncu özgürlüğü doğal sonuçlardan bağışıklık değildir.
- **Kanonik yerleşim:** K79, K80, K82, K83 → `WORLD_ENGINE.md` "Bölgesel kimlik ve merkezî olmayan dünya V1.3"; K81 → `AUTHENTICITY_DOCTRINE.md` §10. Tek sahiplik korunur, aynı kural ikinci kez yazılmaz.
- **Yürürlükte kalanlar:** K13 (Vaelthar birincil evren), K56 (tür çeşitliliği; örnek ekoloji kanon değil), K59 (araştırma ilham, kopya değil), Yaşayan dünya V1.1/V1.2, DEPTH saat/nedensellik bölümü.
- **Durum:** kayıtlı gereksinim, uygulama değil. G2.1 kapandı (yeniden açılmaz); G3 ve MASTER TASK 009 başlatılmadı; `ANTIGRAVITY-005` aktif oynanış uygulama önceliği.

## 2026-12-12 · Kalıcı arayüz tasarım doktrini (U01–U06)

Kullanıcı onaylı görsel yön. Kanonik ayrıntı: [ARCHITECTURE.md](ARCHITECTURE.md) "Kalıcı arayüz tasarım doktrini V1.0". K75–K78'i genişletir; iptal yok.

- **U01 · Kalıcı arayüz bileşenleri birincil tasarım alanıdır.** Stitch yerleşim, tipografi, ikonografi, gezinme, DM madalyonu, portre çerçeveleri, diyalog sunumu, düğmeler, paneller, malzemeler, etkileşim durumları, duyarlı davranış, hareket dili ve erişilebilirlik üzerinde çalışır.
- **U02 · Sanat ve arayüz ayrı varlıklardır.** Çevre ve karakter sanatı bağımsız değiştirilebilir; kalıcı bileşenler arka plana uymak için yeniden tasarlanmaz.
- **U03 · Zanaat ve sanat ayrı değerlendirilir.** Arayüz kalitesi, arka plan sanatı kalitesinden bağımsız puanlanır.
- **U04 · Manuel sanat değişimi ve Visual Director açık kapısı.** Yetkilendirilmiş değişim kanonik durumu bozmaz, gizli bilgi sızdırmaz, anlatıyı kesmez; K61–K63 ve K76 yürürlükte.
- **U05 · V9 hedefli kalıcı arayüz iyileştirmesidir;** çıktıları kabul edilmedi, bağımsız inceleme bekler.
- **U06 · Sınır.** Kayıt kararı, uygulama değil. **Rezerve K84–K89 kimlikleri kullanılmadı ve içerikleri üretilmedi** (bu kimlikler 2026-12-12 taramasında hiçbir dokümanda bulunmuyor).

**Uygulama durumu:** kayıt kararı. Arayüz kodu, render, animasyon ve varlık üretimi yapılmadı; `ANTIGRAVITY-005` aktif uygulama gereksinimi olarak korunur; G3 ve MASTER TASK 009 başlatılmadı.

## 2026-12-24 · DM araya girip zar atar (K94)

- **K94 · DM sözü keser, kendi zarını atar, sonucu yaşatır.** Kullanıcı isteği (24.12). Zarın yüzü oyuncuya söylenir: gizli karşılaşma zarından farkı, masanın beklemeyi birlikte yaşamasıdır. Ne zaman ve kaç geldiği sunucunundur, soru ve sonuç modelindir. Tepki zar ile durumun ciddiyetinden çıkar. Sosyal sahnede oyuncu karakteri öldürülmez; kovulma, ceza, tutuklanma olur ve macera kapanmaz. Tek hamlede tek zar: DM araya girdiyse oyuncudan ayrıca zar istenmez, oyuncu kendi zarını istediyse DM girmez. Gerekçe: Critical Role masasında Matt Mercer'ın açık "bakalım ne olacak" zarları, 5e'nin karşılaşma ve komplikasyon tabloları.

## 2026-12-23 · Dağılmış masa (K93)

- **K93 · Parti ayrılabilir; bilgi kulakla taşınır.** Oyuncu yalnız bulunduğu yerde görüneni ve söyleneni alır; arkadaşı ona anlatmadıkça oyun başka yeri açık etmez. Kimse başka yerdekinin sırasını beklemez. Verilen söz ve yapılan zarar dünyaya kaydedilir, ahlak puanı olarak gösterilmez; yankısı bir kişinin davranışıyla gelir. Gerekçe: Baldur's Gate 3'te ayrılan partinin konuşmaları yalnız yakındakilerce duyulur; sözün bedeli sayı değil sahnedir.

## 2026-12-24 · Oturum kaydı (K95)

- **K95 · Masada söylenenler oyundan sonra okunmak için yazılır.** Kullanıcı isteği (24.12): kendisinin ve arkadaşının oyunu DM'i geliştirsin. YH09'un "oyuncu ve DM metni yazılmaz" sınırı yalnız ayrı bir dosya için değişir: `PLAYTEST_LOGS/transcript.jsonl` metin taşır, `dm_turns.jsonl` taşımamaya devam eder. Sınırlar: kayıt sunucunun bilgisayarında kalır ve depoya girmez; ses yok; açık olduğu lobide ve masada görünür; bir oyuncu kapatırsa bütün masanın kaydı durur ve yalnız o yeniden açar; secret, lines/veils konusuna değen ve masanın bir kısmının duyduğu sözlerin metni yazılmaz; oyuncu kendi sözlerini Verilerim'den indirir ve siler. Karakter hikâyesi ve değişiklikleri de yazılır (kullanıcı isteği, 24.12: gerçek oyuncunun hikâyeyi nasıl yazdığından öğrenilsin); secret'ın yalnız yazıldığı bilinir, hikâye metinleri ortak rapordan ayrı dosyada durur. Gerekçe: DM'in "anlamadım" dediği ya da unuttuğu an, iki tarafın sözü birlikte okunmadan düzeltilemiyor.

## 2026-12-20 · Ajan sahipliği güncellemesi (K92)

Kullanıcı kararı 19.12.2026, kanona işlenmesi onayı 20.12.2026.

- **K92 · Claude birincil geliştirici; Antigravity kullanılmıyor.** Claude (Claude Code) birincil geliştirici ve teknik liderdir: kod uygulama, karmaşık DM zekâsı uygulaması, premium frontend uygulaması, test ve kod incelemesi. Antigravity kullanılmaz; Codex yalnız kota açıldığında yedek uygulayıcıdır. K45/K60/K74/K75'teki diğer roller (kullanıcı+ChatGPT felsefe ve bağımsız denetim, Gemini araştırma/mimari/tasarım, Accio doküman/rutin/doğrulama) değişmez. Aktif görev kimliği `ANTIGRAVITY-005` geçmiş kayıtlarla bağ kopmasın diye **ad olarak korunur**; uygulayıcısı Claude'dur ve kimlik bir ajana atama anlamı taşımaz. Eski kayıtlardaki `ANTIGRAVITY-*` kimlikleri tarihsel kanıttır.

### İlişki

- **Daraltma (iptal değil):** K60 ve K75'teki "Codex/Antigravity" uygulama sahipliği Claude'a geçer. K45 ve K74'teki koordinasyon ve denetim modeli aynen geçerlidir. Ekip listesi: [AGENTS.md](../AGENTS.md).

## 2026-12-19 · Ücretsiz DM sağlayıcı zinciri (K91)

- **K91 · DM metni ücretsiz zincirle üretilir: Gemini → Groq → OpenRouter `:free`.** Gemini birincil kalır (Türkçe kabulü ve en yüksek günlük kota); Groq 8K TPM sınırı nedeniyle yedektir; OpenRouter günde 50 istekle son çaredir. Sağlayıcı ancak anahtar + `VAELTHAR_FREE_TIER` onayıyla çağrılır, ücretli modele asla düşülmez. K28'deki Groq kapatması kaldırıldı; 403 yine aşılmaz, yalnız atlanır. Ayrıntı: [API_REGISTRY](API_REGISTRY.md#ücretsiz-dm-zinciri).

## 2026-12-19 · Ses yayın sınırı (K90)

Kullanıcı onayı 19.12.2026. Kaynak: eski `Beyin\Vaelthar-Kararlari.md` (434 b sürüm, arşiv raporu `Beyin\gorevler\ANA-BEYIN\TEMIZLIK-RAPORU-20261219.md` §"Tek satıra indirilen"). Rezerve K84–K89 bloğuna dokunulmadı; kimlik bloğun ardından verildi.

- **K90 · Erken sesle yayın yok.** Doğrulanmamış kanon veya kesinleşmemiş mekanik sonuç (zar, DC, hasar, durum değişikliği) oyuncuya sesle yayınlanmaz. Ses, metin ve görsel aynı yetkili açığa çıkış kuralına bağlıdır: önce sunucuda doğrulama ve kalıcı yazım, sonra yayın.

### İlişki

- **Genişletme (iptal değil):** K61–K62 görsel için koyduğu "yetkili açığa çıkıştan önce görünmez" sınırı ses kanalına taşınır. ARCHITECTURE "Tur akışı" 4. adımındaki "kesinleşmiş sonuç ancak kalıcı yazımdan sonra ses/metin olarak bildirilir" mekanik sonuç için zaten bunu söyler; K90 doğrulanmamış kanonu da kapsar.
- **Durum:** kayıt kararı, uygulama değil. Ses hattı kodu bu görevde değiştirilmedi.

## 2026-12-26 · Eski sözler (K96)

- **K96 · Hangi eski sözün DM'e gideceğini kod seçer, model değil.** Kullanıcı şikâyeti (22.12, 26.12): DM hatırlamıyor, genel konuşuyor. Ayrı bir özet çağrısı kota ve bekleme isterdi, özetin yanlışı da kanon gibi yerleşirdi; oyuncunun kendi cümlesi olduğu gibi saklanır. Kendiliğinden geri dönüş sekiz sözde birdir: her cevapta anılan söz hafıza değil papağanlık gibi durur. Sıklık ilk gerçek oyunla ayarlanır.

## 2026-12-27 · Birlikte konuşan masa (K97)

- **K97 · DM ortalık durulunca hepsine tek cevap verir; yalnız hüküm isteyen söz ayrı tur alır.** Herkese ayrı cevap hem kotayı hem bekleyişi katlar. Bütün sözleri tek cevaba yığmak ise ikinci oyuncunun zarını yutar, çünkü bir DM cevabı tek zar açabilir. Bekleme yalnız masada bağlı başka biri varsa vardır ve konuşanın mikrofonuna bakar; sabit bir pencere tek kişiyi de yavaşlatırdı.

## 2026-12-27 · Konuşurken DM (K98)

- **K98 · Oyuncu konuşunca DM susmaz, yalnız kısılır.** Kullanıcı kararı (27.12, ilk gerçek oyun): 2-4 kişi mikrofonunu kapatıp DM'in cümlesini bekleyemez. Önceki "konuşma sesi anında keser" kuralının yerini alır. Susturan: düğmeler ve "DM dur". Söz, ses yüksekliğiyle değil insan sesi perdesiyle tanınır; bedeli, tam fısıltının (perdesiz) algılanmamasıdır.

## 2026-12-27 · İlk gerçek oyun (K99)

- **K99 · Sözün kime söylendiğini kod ayırır; kuşkuda söz oyunundur.** Kullanıcı (27.12): "dm anlamıyor onunla konuştuğumda", "dış masada konuşurken nasıl konuşacağız". Modele bırakılınca DM'e sorulan soruyu sahnedeki kişi cevapladı. DM'e giden soru sahnesiz, küçük bir istemle sorulur: kişisi olmayan istemde kişi konuşamaz. Yürüyüşte zar kod tarafından kapalıdır; "Dur" demek modelin yargısıdır, çünkü yolun açık olup olmadığını kod bilmez.

## 2026-12-27 · Sözün doğruluğu ve kişi sesleri (K102)

- **Yanlış yazılan söz oyuna girmez, ama soru seyrektir.** Whisper hızlı olduğu için ilk motor kalır; yalnız emin olmadığı kısa sözde Gemini Transcribe'a sorulur (dakikada 3 ücretsiz hak). Oyuncuya ancak iki yazım birbirini tutmuyorsa sorulur ve bunu DM değil ekran yapar; DM'in "anlamadım, tekrar söyle" demesi istenmiyor.
- **Ses kaydı Google'a da gider:** kuşkulu klip ücretsiz Gemini'ye yollanır; DM metni ve tarayıcının canlı yazısı zaten Google'a gidiyordu. Kapatmak için `VAELTHAR_FREE_TIER` içinden `gemini` çıkarılır (o zaman DM de kapanır).
- **Bir oyunda bir ses, bir kişi.** Karşılaşması mümkün olmayan iki kişi (başka açılışların insanları) aynı sesi paylaşabilir; bütün evrende benzersiz ses mümkün değil (30 Gemini sesi, 62 kişi).
- **Fish sesleri** adı ünlü, karakter ya da belli bir kişiye ait olmayanlardan seçilir.

## 2026-12-27 · Bilgisayarda çalışan yedek ses (K103)

- **K103 · Son yedek, internete ve kotaya bağlı olmayan Supertonic 3'tür; Windows sesi yalnız o da yoksa konuşur.** Fish'in ücretsiz dönemi bitince tek ses kalıyordu. Çalışma yetkisi MIT kod ve OpenRAIL-M model lisansından gelir (ücretsiz; kötüye kullanım yasak). Şirketi geliştirmeyi bıraktığı için sürüm ve özet sabittir, ağdan kendiliğinden güncellenmez. Oyun zorunlu bağımlılığı yapılmadı: kurulamazsa masa yine açılır.
- **Kişi sayısı ses sayısını aşınca iki hazır sesin ortası kullanılır.** İki kişiye aynı sesi vermek kullanıcının kuralına aykırı.

## 2026-12-27 · DM sesinin hızı (K100)

- **K100 · Hız, kaliteden ya da kotadan alınmaz: ses akar, metin beklenir.** DM'in cevabı denetimden geçmeden seslendirilmez (yarım cevabı seslendirmek, sonradan atılan cümleyi oyuncuya duyurur ve ses hakkını boşa harcar). İlk cümleyi daha küçük parçalara bölmek de reddedildi: dakikada üç ses hakkı var. Kazanç, aynı isteğin sesini geldikçe çalmaktan gelir.

## 2026-12-28 · Uzun oyun hafızası (K107)

- **K107 · Neyin hatırlanacağını kod seçer; bütün konuşma modele gönderilmez, özet için ek çağrı yapılmaz.** Ücretsiz günlük istek sınırlı, yedek modelin yeri dar ve küçük model uzun metinde ayrıntı kaçırır. DM'in cümleleri oyuncunun sözleriyle aynı süzgeçten geçer: ilk kez söylenen ad, sayı, borç, vaat ve yer kalır, gerisi konusu açılınca döner. Oyuncunun kalıcı isteği hiç düşmez ama kuralı, zarı ve sırrı değiştirmez. Seçilmeyen: konuşmayı modele özetletmek (kota ve uydurma riski).

## 2026-12-27 · Hikâyenin omurgası (K105)

- **K105 · Dönüm noktaları yazılıdır ve kod uygular; model aralarını oynar.** Ücretsiz model her turda baştan uydurunca olay örgüsü tutmuyor. Bu yüzden asıl karar, kişinin isteği, süre, sürpriz ve son `PLOT.json`'dadır; model yalnız o anın işini alır (`bu_an`). Geri dönüşü olmayan karar iki söz ister: mikrofon yanlış duyabilir ve bedeli önce duyulmalıdır. Kötü son bekleyene gelir ama bölümün kararını oyun kendiliğinden vermez.

## 2026-12-27 · Masa dışı söz ve kodun düzelttiği cümleler (K104)

- **K104 · Bilinen DM kusurunu yeniden sormak yerine kod düzeltir; masa dışı söz kuşkuda oyunundur.** Üçüncü gerçek oyunda yedek model ikilemi ters anlattı ve oyuncuya ne yapacağını sıraladı. İkinci çağrı oyuncuyu bekletir ve aynı hatayı yineleyebilir; doğru cümle zaten kayıttadır. Masa dışı ayrımı tek kişide de yapılır, ama yanlış ayrılan hamle oyunu bozacağı için kanıt ister (günlük hayat sözü ya da uzun, sahneye hiç değmeyen konuşma) ve yinelenen söz her zaman oyuna girer.

## 2026-12-27 · Olay örgüsü ve arama zarı (K101)

- **K101 · Sahnenin gidişatı kayıttadır ve saat koddadır; model yalnız anlatır.** Kullanıcı (27.12): "hâlâ bir olay örgüsü yok", "burada bir perception atabilmeliydi". Macera saati yalnız kurtarma hamlesinde ilerliyordu; konuşan oyuncunun önünde sahne duruyordu. Saat artık sözle de ilerler (`BEAT_EVERY`), gelişmeler yazılıdır ve ne yapılacağını söylemez. "Neler oluyor" cevabı eksikse yeniden sormak yerine kayıttan tamamlanır: oyuncu ikinci çağrıyı beklemez. Görünmeyen tehlikeyi arayan sözde zarı kod açar, çünkü model aynı cevapta hem sonucu söylüyor hem zarı atlıyordu.

## 2026-12-28 · Haritayı bilgi açar (K110)

- **K110 · Sis, DM'in söyledikleriyle açılır; oyuncunun kendi sözü yer açmaz.** Kullanıcı (28.12): "map ve bilgi ile açılmasını iyi ayarlaman gerek", "bildirim gelmedi". Bilgi ayrı kayda yazılmaz, oyuncunun gördüğü DM satırlarından okunur: iki anlatan cümle (soru ve beş sözcükten kısa cümle sayılmaz) yeri "anlatılmış" yapar. Oyuncunun andığı ad yer açsaydı wiki okuyan bütün haritayı açardı. Bilinmeyen yerin türü ve açıklaması tarayıcıya gitmez, resimde de şehir yoktur. K107-K109 başka işlere bırakıldı.

## 2026-12-27 · Yol olayları (K106)

- **K106 · Yürümek zar istemez, ama yol boş değildir.** Kullanıcı (27.12): "random gezerken event çıkma ihtimali daha yüksek olsun"; aynı gün "basit yürüyüşte zar atmasın". İkisi birlikte: olayın çıkıp çıkmayacağını sunucu sessizce belirler, DM onu zar demeden sahneye katar. Olay açık uçludur, ne yapılacağını söylemez, ödül ve savaş vermez. Birinin yanına giden, soru soran ya da zar bekleyen oyuncu bölünmez. Sıklık gerçek oyunla ayarlanır (`ODDS`).

## 2026-12-28 · Hikâyeli giriş (K111)

- **K111 · Bekleyiş sürerken DM olayı bilmez.** Buluşma `StoryState.hall` ile yürür; o sürede `TurnContext.adventure` boştur ve modele yalnız buluşma yerinin bilgisi gider. "Söyleme" demek yerine vermemek seçildi, çünkü model bildiğini er geç ele verir. Her buluşmanın olayı oranın düzeninden ve korkusundan doğar; zar kendiliğinden düşmez, oyuncu karışınca açılır, karışmazsa olay onsuz biter. Sonuç yazılı metindir, model çağrılmaz; envanteri ve HP'yi değiştirmez, çünkü oyuncunun daha ilk hamlesinden önce kalıcı kayıp haksız olur.

## 2026-12-27 · Aksiyon tuşları (K105)

- **K105 · Tuş, sözün kısayoludur; ayrı bir oyun yolu değildir.** Kullanıcı sırası gelenin sağ alttan basabileceği tuşlar istedi, ama gerçek masada böyle bir şey olmadığı için kararsızdı. Tuş yalnız oyuncunun kendi cümlesini masaya söyler; DM ve kural motoru konuşulan sözle aynı işi yapar. Sıra sabittir, hiçbir tuş önerilmez ya da öne çıkarılmaz (D03, K36); listede olmayan her şey söylenerek yapılabilir (D02). Dövüş dışında saldırı tuşu yoktur, çünkü kimin düşman olduğunu ele verirdi. K102-K104 başka işlerde kullanıldığı için atlandı.
