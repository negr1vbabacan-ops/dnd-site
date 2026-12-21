# Kural motoru

## DEPTH · Uygulanan ilk oynanabilir dilim

Karanlık Geçit’in isteğe bağlı savaş paneli, sunucu taraflı sıra ve hareket, hedef menzili, 2024 saldırı ve kritik, iki büyü, tek tüketilebilir iksir, durum, ölüm ve önceden belirlenen yetenek kontrollerini birleştirir. İstek tekrar koruması, HP, kaynak ve anlatım aynı SQLite işlemi içinde yazılır. Savaş durumunu değiştirme yetkisi panel işlemlerindedir. Serbest DM anlatımı oynanabilir kalır. Ayrıntılı uygulama kapsamı, 2014 uyumluluk örneği ve kanıtlar raporda. [D&D kuralları raporu](DND_RULES_REPORT.md)

- 2024 D&D 5e temel kuralları. Uyumlu 2014 kitapları, sınıf/yaratık/maceralar girdi olabilir. Çakışma uyumluluk katmanında sürüm ve kaynakla çözülür. Grup ev kurallarını kayda alır. Rule of Cool için niyet, risk, adil test ve sonucu not et. SRD sürümü ve kullanım kapsamı uygulama öncesi kaynağında doğrulanır.
- Deterministik inisiyatif, sıra, eylem, zar/modifier, avantaj/dezavantaj, AC/DC, check/save, isabet/kritik, hasar/HP, büyü ve durum, dinlenme, ölüm, eşya ve ekonomi. Dünya motoru yerel büyü bedeli, ekoloji ve bağlamı sağlar. LLM olay önerisi ve anlatım üretir.
- DM roll request ile hak sahibi oyuncuyu, zar türünü ve bağlamı işaretler. Oyuncu zarı kendisi tetikler. Sunucu yetkiyi ve tekrar gönderimi kontrol eder, RNG sonucu üretir, saklar, aynı sonucu DM ve yetkili oyunculara animasyon için yayınlar. Savaş dışında açıkça birden fazla oyuncuya yetki verilebilir. Gizli DM zarı ve fiziksel zarı beyan etme modu korunur.
- Zorluk ve karşılaşma çeşitliliği hazırlıkta ve gerçek dünya koşulları değiştiğinde ayarlanabilir. Kesinleşmiş zar, HP ve istatistikler dramatik sonuç için gizlice değiştirilmez. Oyuncu ölümü mümkündür. Dramatik veda sonucun anlatımına aittir.
- Başarısızlık gerçek sonuç üretir. Saldırı nat 1 örneği isabetsizliktir. Silah kaybı, düşmanın sersemlemesi veya bedava isabet kendiliğinden eklenmez. Fiziksel olarak makul çevresel komplikasyon ayrı yetkili mekanikle ve önceden anlaşılmış sınırlarla değerlendirilir.
- Örnekler arşivdeki Persuasion D20+3, DC15, 10 altın rüşvet niyeti, çatıda nat 1, peynir/yağ taktiği ve beklenmedik büyüyü içerir. Arayüz maketindeki tarayıcı RNG'si yalnızca prototip gösterimidir. [Mekanik örnekler](SOURCE/0001-2751.md) · [Yaratıcı hamleler](SOURCE/2752-5158.md)

## SRD 5.2.1 karakter ve kontrol kuralları (19.12)

- Karakter yaratma tek kaynağı [srd52.py](srd52.py) (KR01). Kural metni yalnız SRD 5.2.1'den; atıf sayfanın altında ve [SRD_ATTRIBUTION.md](../SRD_ATTRIBUTION.md).
- Ability check ve saving throw: d20 + ability modifier + PB (proficient ise). DM teklifi `skill` taşırsa ya da saving throw ise oluşturulmuş kâğıtta proficiency'yi kâğıt belirler (KR07).
- Motorun uyguladıkları: Alert, Savage Attacker, Halfling Luck, Dwarven Toughness, Unarmored Defense, Speed (lineage ve heavy armor), class'ın spellcasting ability'si (KR08).
- 4d6 skorlar sunucuda bir kez atılır (KR09). Magic Initiate büyüleri ve ücretsiz cast (KR10). Breath Weapon, Relentless Endurance (KR11). Uzun dinlenme DM/Öncü düğmesi (KR12).
- Savaşta 60 sn bağlantısız kalan oyuncunun sırasını öncü geçer; karakter Dodge'da bekler, ölüm zarı onun yerine atılmaz (`rules_room.skip_turn`).

## Konuşma onayı, dil ve yoldaş kuralları

- Belirsiz önemli sesli saldırı, ölüm veya kaynak harcamasında niyet netleşene kadar zar ve durum mutasyonu bekler. Sesli self-correction yalnız açık niyeti günceller. Onaylı eylemin düzeltilmesi kayıtlı kurtarma yolunu kullanır.
- Karakter dili ve yetkili D&D çeviri büyüsü/etkisi kurala göre uygulanır. Tercüman, sözlük, beden dili ve öğrenme alternatifleri. Anlaşılır çeviri yalnız sahne yetkisi olan ve dili ya da geçerli çeviri etkisini kullanan oyuncuya açılır. Mikrofon/STT ile kurgudaki dil engeli ayrı değerlendirilir.
- Yoldaş kendi varlık ve karakter kimliğiyle inisiyatif, eylem, yetenek, eşya, HP ve ölüm kurallarına tabidir. DM dünya niyeti önerir, sunucu geçerli savaş eylemini çözer. Oyuncuların sırası ve kararları kendilerine kalır.

## Yerel d20 olasılık hesabı

[d20_odds.py](d20_odds.py) Python standart kütüphanesiyle tam kesir döndürür. Normal test ve kurtulma atışında sabit değiştiriciyle DC'ye ulaşma, saldırıda isabet ve kritik olasılığı ayrı verilir. Avantaj ve dezavantaj desteklenir. DC 15, +3 örneği sırayla %45, %69,75 ve %20,25. Özel kritik aralıkları, bonus zarları ve özel kurtulma kuralları sonraki entegrasyonda ayrı mekanikler olarak ele alınır.

Olasılık salt okunur hesaplanır. Zar atılması, durum değişikliği veya sağlayıcı çağrısı gerektirmez. İleride DM, izinli bağlamdan hesaplanan kesin olasılığı risk açıklamasında kullanır. Gizli DC/AC veya bunları ele verecek kesin yüzde oyuncuya gönderilmez. Oyun motoru zarı yalnız uygun yetki ve bağlayıcı eylemle çözer. Eylem rutin ve engelsizse DM otomatik başarıyı seçebilir. Düşman teslimi ve kaçışında sıra, hareket ve oyuncunun cevabı korunur.

## Karanlık Geçit · hedefe bağlı saldırı

Açık saldırının hedefi sahne kimliğinden çözülür. Tek kullanımlık saldırı izni oyuncuya ve hedefe bağlıdır. Sunucu zar, hasar, NPC tepkisi ve olay kaydını tek işlemde doğrular. Dostluk, açıkça seçilen geçerli hedefi koruyan bir mekanik muafiyet sağlamaz. Başarı/başarısızlık ve tepki oyuncuya sayısız anlatımla görünür.

Karanlık Geçit denemesinin geçici NPC profilleri kampanya karakter kâğıdından bağımsızdır. Darius, Selma, işçi ve özgün Haydut farklı kayıtlar kullanır. İsabet, ıskalama ve ölüm sahneye uygun tepkiler oluşturur. Saldıran oyuncunun kimliği daha sonraki DM bağlamında korunur. Ölü NPC yeniden tepki vermez. [Test kanıtı](TASK-002B_REPORT.md#final-npc-regression)

## V1.1 · Başarısızlık sonuçları ve otoriter karakter kaynakları

**Organik sonuç.** Başarısızlık anlamlıdır ve sonuç; denenen eylem, kurulmuş koşullar ve geçerli mekaniklerden çıkar. Mümkün sonuçlar: tam başarısızlık, kısmi başarı, kaynak kaybı, kaçırılan fırsat, artan tehlike, komplikasyon, yaralanma, ölüm, ilişki değişimi, mantıken gerekçeli yeni fırsat. "Fail forward" **garanti değildir**; katı başarısızlık kategorileri kullanılmaz; her başarısız zara ödül üretilmez. Mevcut kural ("nat 1 isabetsizliktir; silah kaybı/sersemleme/bedava isabet kendiliğinden eklenmez") bu çerçevenin parçasıdır.

**Otoriter karakter bilgisi.** DM, karakter yeteneklerini model hafızasından veya sınıf varsayımından değil **yetkili oyun durumundan** alır. Yapısal erişim kapsamı: bilinen büyüler, hazırlanmış büyüler, her zaman hazır büyüler, kullanılabilir büyü yuvaları, sınıfa özgü büyü kaynakları, sınırlı kullanımlı yetenekler, konsantrasyon, bileşenler ve geçerli kısıtlar, ekipman, durumlar, yetkinlikler, sınıf/alt sınıf özellikleri ve diğer geçerli yetenekler.

Kurallar:
- **Bilinen büyü ile şu anda kullanılabilir büyü ayrıdır.**
- Sistem yetenek uydurmaz, meşru yeteneği haksız yere engellemez, mevcut olmayan kaynağı yetkilendirmez.
- Deterministik kural doğrulaması tercih edilir; meşru yaratıcı istisnalar mevcut DM takdiri ve onaylı ev kurallarıyla yürür.
- **Büyü inceleme, büyü icrasından ayrıdır**; yalnız doğrulanmış taahhüt edilmiş eylem kaynak tüketir.
- DM'e özel yetkili karakter görünümü sağlanır; DM düzeyi karakter verisi yetkisiz oyunculara veya NPC'lere açılmaz.
- Her DM turunda tüm karakter kâğıdı prompt'a doldurulmaz; **ilgili karakter bilgisi seçilerek** getirilir (mevcut 600–1.500 token bağlam bütçesi korunur).

Uygulama durumu ve boşluklar [ARCHITECTURE.md](ARCHITECTURE.md) yetenek kapsamı tablosundadır; bu bölüm gereksinim kaydıdır.
