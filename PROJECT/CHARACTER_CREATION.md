# Vaelthar — Oyuncu Sahipliğinde Karakter Yaratma (RC V1.0)

**Durum:** Kullanıcı tarafından onaylanmış **gereksinim** kaydı. Uygulanmış özellik değildir; arayüz tasarımı yapılmamıştır.
**Tarih:** 2026-12-11
**Kanonik konum:** Oyuncu sahipliğinde karakter yaratma gereksinimlerinin **tek kaynağı** bu dosyadır. Karar dizini: [DECISIONS.md](DECISIONS.md) K33–K37. İlgili doktrin: [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md).
**Kural:** Bu belge niyeti ve sınırı kaydeder. Hiçbir madde, ilgili kod diliminde ayrı kanıt ve kabul testi üretilmedikçe "uygulandı" sayılmaz.

## 1. Çekirdek gereksinim

Her oyuncu, bir kampanyaya katılmadan önce **kendi özgün karakterini** yaratabilmelidir.

Gelecekte **ayrı bir Karakter Yaratma ekranı** açılacaktır. Bu ekran, mevcut **Karakter Kâğıdı** arayüzünden ayrı kalır: Karakter Kâğıdı oyun sırasında durumu gösterir, Karakter Yaratma ekranı kimliği kurar.

Karakter kimliği, kişiliği, geçmişi ve kararları **oyuncuya** aittir; AI Dungeon Master'a ait değildir.

## 2. Oyuncu sahipliği gereksinimleri (RC01–RC18)

| No | Gereksinim |
| --- | --- |
| RC01 | Oyuncu karakter adını kendisi yazar. |
| RC02 | Tür (species) seçimi oyuncuya aittir. |
| RC03 | Sınıf ve alt sınıf (class / subclass) seçimi oyuncuya aittir. |
| RC04 | Geçmiş (background) seçimi oyuncuya aittir. |
| RC05 | Fiziksel görünüm oyuncu tarafından tanımlanır. |
| RC06 | Kişilik oyuncu tarafından yazılır. |
| RC07 | İlkeler (ideals) oyuncu tarafından yazılır. |
| RC08 | Bağlar (bonds) oyuncu tarafından yazılır. |
| RC09 | Kusurlar (flaws) oyuncu tarafından yazılır. |
| RC10 | İnançlar oyuncu tarafından yazılır. |
| RC11 | Korkular oyuncu tarafından yazılır. |
| RC12 | Alışkanlıklar oyuncu tarafından yazılır. |
| RC13 | Kişisel hırslar oyuncu tarafından yazılır. |
| RC14 | Aile geçmişi oyuncu tarafından yazılır. |
| RC15 | Önceki ilişkiler oyuncu tarafından yazılır. |
| RC16 | Kişisel geçmiş oyuncu tarafından yazılır. |
| RC17 | İsteğe bağlı kişilik alanlarının tamamının doldurulması **zorunlu değildir**. |
| RC18 | Kişilik alanlarında serbest yazım desteklenir; önceden tanımlı kişilik seçeneklerine zorlama yapılmaz. |

**RC19 · Onaysız yeniden yazım yasağı.** Oyuncunun kimliği veya geçmişi, oyuncunun onayı olmadan hiçbir ajan, model veya DM tarafından yeniden yazılmaz. Düzeltme önerisi sunulabilir; uygulama oyuncu onayına bağlıdır.

**RC20 · Sahiplik sınırı.** DM; soru sorabilir, kural açıklayabilir ve tutarsızlık bildirebilir; ancak karakterin sahipliğini devralamaz, oyuncu adına kimlik veya geçmiş kararı veremez.

## 3. Yaratma yöntemleri

Üç tamamlayıcı yöntem değerlendirilir:

| Yöntem | Durum | Not |
| --- | --- | --- |
| M1 · Manuel yaratma | Onaylı gereksinim | Form tabanlı, tüm alanlar oyuncu girdisiyle. |
| M2 · DM ile doğal sesli konuşma | Onaylı gereksinim | DM sorular sorar, oyuncunun anlattığından alanları toplar; son söz oyuncunundur. |
| M3 · Opsiyonel AI destekli yaratma | Onaylı gereksinim, **opsiyonel** | Öneri üretebilir; zorunlu değildir, oyuncu kapatabilir. |

Ortak kural: hiçbir yöntem D03 ("otomatik en iyi hamle / en güçlü yapı önerisi") ve RC20 ile çelişemez. AI destekli akış, oyuncu onayı olmadan alan doldurup kilitleyemez.

## 4. D&D 5e 2024 uyumu

- Karakter yaratma kuralları D&D 5e 2024 temelinde korunur (bkz. K02).
- Kampanya tarafından onaylanmış özellik puanı yöntemleri desteklenir: **fiziksel zar, dijital zar, Point Buy, Standard Array**.
- Tür, geçmiş, sınıf, alt sınıf, yetkinlikler, ekipman ve geçerli başlangıç kaynakları **doğrulanır**.
- **Otomatik "en güçlü yapı" önerisi veya sınıf güç sıralaması yapılmaz** (D03 ile uyumlu).
- Çözülmemiş mekanik ayrıntılar §7'de tasarım adayı olarak tutulur; onaylanmış uygulama sayılmaz.

**SRD 5.2.1 hizalaması (19.12, KR01–KR08):** kurallar artık [srd52.py](srd52.py) içindedir: 9 species, 12 class, 4 SRD background + 10 Vaelthar background'u, 6 origin feat, Point Buy ve Standard Array, background bonusu +2/+1 ya da +1/+1/+1, class/species/Skilled skill seçimi. Atıf: [SRD_ATTRIBUTION.md](../SRD_ATTRIBUTION.md).

Mevcut durum: 1. seviye karakter oluşturma dilimi (tür/sınıf/geçmiş, 27 puanlık özellik havuzu, geçmiş +2/+1) daha önce uygulanmış ve test edilmiştir ([ACCIO_WORKSPACE/CURRENT_STATE.md](../ACCIO_WORKSPACE/CURRENT_STATE.md), "Karakter oluşturma · 1. seviye"). Bu belge o dilimi değiştirmez; **ayrı Karakter Yaratma ekranı** ve oyuncu sahipliği gereksinimlerini ekler.

## 5. Dünya entegrasyonu

Oyuncunun onayladığı geçmiş şu sistemlerle entegre olur: yaşayan dünya mimarisi, uzun vadeli hafıza, NPC zekâsı, ilişki sistemleri, bilgi görünürlüğü, anlatısal sonuç sistemleri.

- Kişisel geçmiş gelecekteki olayları **doğal biçimde** etkileyebilir.
- Her geçmiş öğesini kampanyaya zorla sokma yoktur.
- Önceden belirlenmiş kişisel hikâye sonucu **garanti edilmez**.
- **Kurulmuş karakter geçmişi** ile **olası gelecek anlatı gelişmeleri** ayrı tutulur: geçmiş kanondur, gelecek adaydır.

## 6. Karakter gizliliği

Karaktere özgü özel bilgi desteklenir. Oyuncunun gizli geçmişi otomatik olarak diğer oyunculara görünmez.

Beş katman ayrı tutulur:

| Katman | Kapsam |
| --- | --- |
| P1 · Kamu karakter kimliği | Diğer oyuncuların görebildiği ad, tür, sınıf, görünüm özeti. |
| P2 · Oyuncuya özel bilgi | Yalnız karakter sahibinin gördüğü geçmiş, korku, hırs, sır. |
| P3 · Ortak grup bilgisi | Parti tarafından meşru biçimde keşfedilmiş bilgi. |
| P4 · Yalnız DM dünya bilgisi | Dünya gerçekleri ve gizli kurgu; oyuncuya açılmaz. |
| P5 · Doğrulanmamış kişisel inanç | Karakterin inandığı ama doğrulanmamış iddia; gerçek sayılmaz. |

Bu katmanlar [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md) D14, D15, D23, D25, D26 ile birebir uyumludur; ayrı bir görünürlük doktrini oluşturmaz.

## 7. Görsel entegrasyon

- Gelecekte, oyuncunun onayladığı fiziksel tanıma dayanan **karakter portresi üretimi** planlanır.
- Planlanan Visual Director Engine, Prompt Architect, Style Bible, Visual Memory ve Visual Quality Gate bileşenleri uygun yerde yeniden kullanılır.
- Görünüm tutarlılığı gelecekteki sahnelerde korunur.
- Sanat eseri gizli karakter bilgisini açığa çıkarmaz (D24).
- ComfyUI veya donanım yükseltmesi **zorunlu bağımlılık değildir** (D29).
- Karakter Yaratma ekranının görsel tasarımı **Google Stitch** tarafından yapılacaktır; Accio arayüzü bağımsız tasarlamaz veya yeniden tasarlamaz (D30, ORCH-POLICY-VISUAL-001).

## 8. Tasarım adayları (onaylanmış uygulama değil)

| Aday | Durum | Not |
| --- | --- | --- |
| CC1 · Karakter yaratma sihirbazı (adım adım akış) | Aday | Adım sırası, zorunlu/opsiyonel ayrımı ve geri dönüş davranışı tanımlı değil. |
| CC2 · Sesli rehberli karakter yaratma | Aday | DM'in soru akışı, sesli alan toplama ve onay mekanizması tasarlanmadı. |
| CC3 · Taslak kaydetme ve devam etme | Aday | Yarıda bırakılan karakterin saklanması ve sürüm çakışması kuralı yok. |
| CC4 · Portre üretimi ve onay akışı | Aday | Üretim sayısı, revizyon hakkı, onay kapısı ve saklama politikası yok. |
| CC5 · Özel geçmiş yönetimi | Aday | P2 katmanının taşıma, erişim ve ifşa kuralları uygulama düzeyinde tanımlı değil. |
| CC6 · DM dünya tutarlılık doğrulaması | Aday | Geçmişin dünya kanonu ile çelişkisinin hangi otoriteyle çözüleceği belirsiz. |
| CC7 · Karakter içe/dışa aktarma | Aday | Format, uyumluluk ve doğrulama şeması yok. |
| CC8 · Kampanyaya özgü yaratma kısıtları | Aday | Kısıt tanımlama dili ve oyuncuya gösterimi tanımlı değil. |
| CC9 · Kampanya öncesi opsiyonel yaratma oturumu | Aday | Session 0 ile sınır paylaşımı netleşmedi. |

## 9. Yol haritası ve kapsam sınırı

- Ayrı **Karakter Yaratma ekranı**, gelecekteki arayüz kapsamına eklendi ([ROADMAP.md](ROADMAP.md) "Gelecek arayüz kapsamı").
- Aktif uygulama görevi **`ANTIGRAVITY-005` fiziksel iki cihaz ses kabulü** olarak korunur ([NEXT_TASK.md](NEXT_TASK.md)).
- Mevcut MCP entegrasyon öncelikleri ve görev sırası değiştirilmedi.
- Bu belge kapsamında **uygulama kodu yazılmadı, arayüz tasarlanmadı, MCP/tünel yapılandırması değiştirilmedi**.

## 10. Kayıtlı gereksinim – uygulanmış özellik ayrımı

- **Kayıtlı:** RC01–RC20 gereksinimleri, M1–M3 yöntemleri, P1–P5 gizlilik katmanları ve CC1–CC9 adayları bu belgeyle kaydedildi.
- **Uygulanmış (bu görevde):** hiçbir şey. Karakter yaratma ekranı, sesli akış, portre üretimi ve gizlilik katmanları **henüz kodlanmadı**.
- **Mevcut kısmi uygulama:** 1. seviye karakter oluşturma dilimi (tür/sınıf/geçmiş/özellik havuzu) daha önce çalışır durumda; bu belge onu genişletir, değiştirmez.

## 11. İlgili belgeler

- [Kararlar dizini](DECISIONS.md) — K33–K37
- [Sahicilik doktrini](AUTHENTICITY_DOCTRINE.md)
- [DM anayasası](DM_CONSTITUTION.md) — §26
- [Yol haritası](ROADMAP.md) — gelecek arayüz kapsamı
- [Gereksinim matrisi](REQUIREMENTS_MATRIX.md) — E05 (katmanlı kişisel geçmiş), R003, R028, R049–R050
- [Dünya motoru](WORLD_ENGINE.md), [Hafıza motoru](MEMORY_ENGINE.md)

## 12. Yetenek tabanlı gezinme ve karakter kimliği (V1.1)

**Karaktere uyarlanan arayüz.** Oyuncu arayüzü karakterin gerçek yeteneklerine uyarlanır.

- Büyü Kitabı (veya eşdeğer büyü referansı) gezinme girdisi **yalnız karakter meşru biçimde büyüye erişiyorsa** görünür.
- Yalnız sınıf adına bakılmaz; sınıf, alt sınıf, seviye, çok sınıflılık, feat'ler, tür kaynaklı büyüler ve diğer meşru büyü veren özellikler hesaba katılır.
- Büyü yapamayan karakterlerde boş, devre dışı veya kilitli Büyü Kitabı girdisi **görünmez**.
- Keşfedilmemiş gelecekteki açılımlar gösterilmez.
- Diğer sınıfa özgü kaynaklar için de yetenek tabanlı gezinme kullanılır; her sınıf için ayrı arayüz uygulaması **yazılmaz**.
- Bu ekranın görsel tasarımı Google Stitch ve ilgili ajanlardadır; Accio tasarlamaz (D30).

**DM'in yetkili karakter bilgisi.** DM, oyuncu karakterinin güncel yeteneklerini yetkili oyun durumundan alır; model hafızasına veya sınıf varsayımına dayanmaz. Ayrıntılı kaynak listesi ve kurallar [RULES_ENGINE.md](RULES_ENGINE.md) "V1.1 · otoriter karakter kaynakları" bölümündedir. Bu belge yalnız arayüz tarafını ve gizlilik sınırını kaydeder: DM düzeyi veri yetkisiz oyuncuya veya NPC'ye gösterilmez, karaktere özel bilgi P1–P5 katmanlarına tabidir.

**Durum:** kayıtlı gereksinim. Mevcut arayüzde büyü yuvası sayısı her karakterde gösteriliyor ve büyü listesi sabit iki büyüyle sınırlı ([ARCHITECTURE.md](ARCHITECTURE.md) tablosu: DÜZELTİLMESİ GEREKEN boşluk).

## 13. Geçmiş ve duygusal karmaşıklık (V1.2)


2026-12-11 onaylı gereksinimler; ayrıntı [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md) §10.

- Geçmiş oynanışta anlamlı karşılık bulur: kişisel değerler, korkular, hassasiyetler, aile geçmişi, önceki deneyimler, ilişkiler, verilmiş sözler, inançlar, kişisel hırslar, duygusal kırılganlıklar.
- DM oyuncu karakterinin duygularını, kararlarını veya kişilik gelişimini **dikte etmez**; oyuncu karakterinin sahibidir.
- Her karşılaşma geçmişe bağlanmaz; aynı duygusal kırılganlık tekrar tekrar sömürülmez.
- Hassas temalar için masa sınırları, anlatı sürprizleri açığa çıkarılmadan kurulur.
- Anlamlı roleplay Heroic Inspiration kazandırabilir; Inspiration meşru sonuçları silmez.

**Sınır:** Kayıtlı gereksinim; uygulanmış sayılmaz.
