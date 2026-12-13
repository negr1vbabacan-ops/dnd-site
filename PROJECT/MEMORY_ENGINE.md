# Hafıza motoru

## Defterler ve kapsamlar

| Defter | İçerik |
| --- | --- |
| DM | Dünya gerçekleri ve sırları, önemli kararlar, çözülmemiş hikâyeler, olay geçmişi |
| NPC | Yaşananlar, algı, yanlış inanç, borç, ilişki ve tutum, korku ve öğrenilmiş bilgi |
| Oyuncu | Karaktere ait hatıra, keşif, yemin, tanışılan kişiler ve izinli özel not |
| Dünya | Tarih, ekosistem, siyasi/ekonomik değişim, ölüm, savaş ve bağımsız olaylar |
| AI çalışma hafızası | Aktif sahne/katılımcı, son yetkili konuşma, sıradaki işlem ve model geçişi için devam işareti |

Alternatif bağlam ölçeği L0 anlık, L1 sahne, L2 oturum, L3 kampanya, L4 dünya, L5 gizli DM. Bunlar beş defter üzerinde seçim kapsamlarıdır. SQLite kayıtları modelden bağımsız otoritedir. Oyun başlamadan ayrı World Knowledge Vault hazırlanır. Yerel veri ve izinli özetler taşıma/dışa aktarma paketine girer. Geçici model oturumu tek başına hafıza görevi görmez.

## Veri ve erişim

- Önerilen varlıklar `entities` (tür, ad, tier, durum, ilk gözlenen özellikler, DNA, görsel kimlik), `knowledge_facts` (içerik, gerçek/iddia, güven, görünürlük, kaynak olay, kim/ne zaman biliyor), `relationships` (yönlü tutum, etiket, son etkileşim), `session_events` (olay, yer, özet, motifler ve izinli konuşma). Kaynak SQL taslağı [7273–7318](SOURCE/6995-8484.md) aralığında. Nihai tasarıma evren, kampanya, oturum, sahne, görünürlük, sürüm ve idempotency eklenir. Bütün anahtar ve sorgu birleştirmeleri scope doğrular.
- Erişim yetkisi, öznenin gerçekten öğrenmiş olması ve bilginin doğruluğu ayrı niteliklerdir. Kamuya açık savaş ilanı, uzak köylünün bildiği bilgi sayılmaz. Kaynağı, bilindiği zaman/yer, tanık ve taşıma kanalı kaydedilir. Yalan veya dedikodu bir inanç kaydıdır.
- Sorguda önce evren/kampanya/sahne ve yetki, sonra karakterin bildiği kayıtlar seçilir ve yalnızca o kümede FTS/vektör sıralama yapılır. DM hazırlık bağlamı ve oyuncu/NPC diyaloğu için çıktı bağlamı ayrı tutulur. Yetkisiz sır arama snippet'i, prompt, embedding dışa aktarımı, ses, harita ve loga girmez.
- Hafif bağlam yönlendirici aktif sahne, anahtar sözcük, NPC durumu, ilişkiler ve kısa yakın geçmişten yararlanır. Varsayılan ek hafıza bütçesi normal sahnede 600–1.500 token. Yararlı bağlamı anlamsal benzerlik, güncellik, önem, kaynak ve tonla sınırla.
- Kritik mutasyon, zar, HP/durum, ölüm, para, envanter ve kesinleşmiş olaylar senkron yerel SQLite transaction'ında yazılır. İşlem başarıyla commit edildiğinde istemciye onay verilir. Özet, indeks, portre, motif analizi ve dedikodu **hesaplaması** kalıcı kuyrukta yürür. Gerçek öğrenme gibi bağlayıcı erişim değişikliği, uygulanırken commit edilir.
- İndeks ve özet kaybolursa kesinleşmiş veri üzerinden yeniden kurulur. İşler tekrar çalıştırılabilir ve checkpoint/rollback sürümüyle bağlıdır. Model geçişinde aktif sahne, katılımcılar, yetki, kural, bekleyen zar veya komut ve son kesinleşmiş sıra aynıdır.
- Anti-Cliché yakın tur/karşılaşma penceresinde diyalog, betimleme, motif, arketip ve mekanik olay tekrarlarını ağırlıklandırır. Kaynaktaki son 10 tur ve üç muhafız eşiği ayar örneğidir. Kanona uygun ısrarlı yerel davranış veya karakter alışkanlığı ağırlığa rağmen korunabilir.
- NPC yükseltme ilk gözlenen mizaç, meşguliyet ve olayları çıkış noktası olarak kullanır. Yeni alanlar geçmişi değiştirmeden tamamlanır. Sonraki korku, tutum veya alışkanlık değişimi nedenli ve yeni kayıtla gerçekleşir.

**Sessiz hafıza örnekleri.** Kurtarılan tüccar 25. oturumda borcunu hatırlayabilir. Patates tüccarı blöfü ancak tanık kervanla taşırsa başka şehirde anılabilir. Gorath'ın karınca korkusu 8. oturumda öğrenilebilir, 9–15 boyunca gündeme gelmeyebilir, 16'da mevcut güvene ve tehlikeye bağlı tepkiye dönüşebilir. [Orijinal örnekler](SOURCE/6995-8484.md)

## Kişisel geçmiş, dil, ses ve yoldaş hafızası

NPC kimliği varlık kaydına bağlı, erişimi filtrelenmiş geçmiş, dil/kültür ve kalıcı ses profiline bağlanır. Oyuncu kimliği bildiği diller ve onayladığı geçmiş sürümüyle takip edilir. Dil sözlüğünde gösterim, anlam, bölge, deyim ve bilinen varyantın kaynağı bulunur. Anlaşılmayan figür veya konuşma için yalnızca izinli dışa vurum kullanılır. Çeviri içeriği sahne yetkisi ve dil/çeviri yeteneğine göre daraltılır.

Yoldaşın katılma/ayrılma/ölüm ve savaş değişiklikleri bağlayıcı olay olarak saklanır. Kişisel eşya ve yükümlülük, taraf/konum, oyuncu başına ilişki, anı ve öğrenilen bilgi modelden bağımsızdır. Tekrar katılma geçmiş kaydı taşır. Oda bağlamına yalnızca sahneye gerekli ve o konuşmacının bildiği alanlar girer. Ham veya tereddütlü STT yorumları karakter geçmişine ve kanona işlenmez.

## TASK-003 çalışan temel

SQLite hafıza kayıtları içerik, kaynak oturum/sahne, kronolojik kayıt kimliği, gerçek/söylenti/inanç/yanlış türü, izleyici izni ve öğrenen NPC dizisini taşır. Karakter, NPC, yer, olay ve ilişki kimlikleri türü olan referanslardır. L0 ve L1 sahneye, L2 oturuma, L3 kampanyaya, L4 dünyaya veya kampanyanın dünya görünümüne bağlıdır. L5 yerel DM hafızasıdır. Bir L4 kaydı başka kampanyaya ancak aynı dünyada açıkça kamuya paylaşılmış doğrulanmış kayıt olarak görünür.

Masa yanıtının izleyicileri ve muhtemel konuşmacıları, seçimden önce kesişim filtresine girer. Doğrudan NPC konuşmasında muhatabın öğrenmiş olduğu kayıtlar kullanılır. Ortak masa yanıtında tek oyuncuya açık bilgiler sunucu dışına aktarılmaz. DM yetki alanında yerel arama mümkündür. Model hafıza yazarı değildir. Doğrulanmış kanon anahtarı yeni bir söylentiyle veya çelişen kayıtla değişmez. Ölü hedefin kayıtlı durumu sonraki oturumda geçerlidir. Ölüm kaynağı mevcut masaya açık değilse kayıt yalnız NPC'nin yokluğunu belirler.

Kritik yazım SQLite işleminde kesinleşir. İkincil sözcük normalizasyonu ve kısa çıkarım kuyruğu veritabanında durur ve arka planda tamamlanır. İndeks beklerken de kayıt okunabilir. Zar, hedef durumu ve ölüm aynı mutasyon işlemine bağlıdır. Eski ölüm olayları geçişte işlenir. İstek ve kampanya olay anahtarları tekrar yazımı önler. Mevcut checkpoint kurtarma bağı korunur.

Arama varsayılan olarak yaklaşık 1.050 token bütçesinde kalır. 600–1.500 normal hedefi korunur ve alakasız satırlarla doldurulmaz. Uzun sorgular daha büyük bütçe isteyebilir. Bu temel izinli kayıtlar üzerinde sözcük eşlemesi kullanır. Vektör arama, NPC'ler arası otomatik haber yayılımı, kanon revizyonu/diriltme işlemi ve genel hafıza için zaman noktasına dönüş ayrı kapsamda kalır. [Kod](memory_store.py) · [Doğrulama](TASK-003_REPORT.md)

## DEPTH · Haberin varışı

Dünya olayı bir zaman ve neden kaydı taşır. Uzak NPC için bilgi ancak aktarım olayı tamamlanınca yazılır. Görünürlük, öğrenen kimliği ve olgu/söylenti türü korunur. Habersiz NPC'ye diğer muhatabın kaydı aktarılmaz. Bildirilen söylenti kanon gerçeğini değiştiremez. Kaydın tekrar üretilmesi olay ve istek kimlikleriyle engellenir. [İlk canlı dilim](LIVING_WORLD_REPORT.md)

## Oyuncu defteri ve DM özel hafızası (V1.2)


2026-12-11 onaylı gereksinimler; ayrıntı [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md) §7, §8, §11.

- Oyuncuya dönük defter yalnız şunları içerir: (1) tarafsız kronolojik konuşma geçmişi, (2) oyuncunun yazdığı kişisel notlar, (3) açıkça oluşturulmuş kişisel hedefler, (4) oyuncuya ait özel notlar. Kabul edilmiş **Journal V5 bilgi mimarisi korunur**.
- **Kanonik konum:** Bu bölüm Journal V5 bilgi mimarisinin **yazılı spesifikasyonudur** (NP V1.0, 2026-12-11). 2026-12-11 denetiminde `PROJECT/` altında yazılı V5 belgesi yoktu; eksiklik bu bölümle kapatıldı. V5 arayüz görselleri ve bileşen tasarımı bu belgenin kapsamı dışındadır.
- DM otomatik olarak önemli ifade çıkarmaz, keşif kaydetmez, ipucu koleksiyonu veya oturum özeti üretmez, teorileri onaylamaz, görev hedefi yaratmaz, önemli NPC'yi vurgulamaz.
- Konuşma geçmişi önemli diyalogu seçici biçimde vurgulamaz; dil ve özel iletişim sınırlarına uyulur.
- **DM'nin özel hafızası oyuncu defterinden ayrıdır.** Gizli niyet, gerçek tarih ve dünya gerçeği DM tarafında tutulur; arayüz meta verisiyle sızdırılmaz.
- Ekonomik ve sözleşmesel gerçekler (ödeme, borç, sözleşme) NPC'nin inancından bağımsız **yetkili işlem defterinde** tutulur; NPC'nin hatalı hesabı bu kaydı değiştirmez.

**Sınır:** Kayıtlı gereksinim; uygulanmış sayılmaz.

## Journal V5 — kanonik bilgi mimarisi (NP V1.0)

## Journal V5 — kanonik bilgi mimarisi (NP V1.0) `[ONAYLI]`

**Durum:** Kabul edilmiş bilgi mimarisinin **yazılı spesifikasyonu**. Uygulanmış arayüz değildir; görsel/bileşen tasarımı bu belgenin kapsamı dışındadır.

Defter **tam olarak dört** işlevsel bölüm içerir; bunların dışında işlev eklenmez:

| Bölüm | İçerik | Kaynak |
| --- | --- | --- |
| **Konuşma Geçmişi** | Kronolojik, yalnız yetkili konuşma içeriği | Sistem (oturum kaydı) |
| **Kişisel Notlar** | Oyuncunun kendi yazdığı notlar | Oyuncu |
| **Kişisel Hedefler** | Oyuncunun açıkça oluşturduğu hedefler | Oyuncu |
| **Özel Notlar** | Oyuncuya ait özel notlar; özel kalır | Oyuncu |

Kurallar:

- Konuşma geçmişi **kronolojiktir** ve yalnız **yetkili** konuşma içeriğini taşır; önemli diyalogu seçici biçimde vurgulamaz.
- Notlar ve hedefler **oyuncu tarafından** yazılır; DM bunları üretmez, düzeltmez veya önceliklendirmez.
- **Özel notlar özel kalır**; başka oyuncuya, NPC'ye veya genel arayüze sızmaz.
- **Otomatik ipucu çıkarma, NPC dosyası, yapay zekâ özeti, önerilen hedef, önem etiketi veya gizem yorumu yoktur.**
- **Sesli dikte** oyuncunun kendi sözlerini kaydetmek için kullanılabilir; dikte edilen metin oyuncu içeriği sayılır.
- DM'nin özel hafızası bu defterden ayrıdır ve deftere yazılmaz.

**Sınır:** Kayıtlı spesifikasyon; defter arayüzü, dikte entegrasyonu veya veri şeması uygulanmadı.
