# Mimari

**Tasarım.** React + TypeScript, Python + FastAPI, WebSocket oyun kanalı, self-hosted LiveKit/WebRTC ses kanalı, SQLite + FTS5 ve takılabilir yerel vektör arama. Pytest ve Playwright aday test standardı. Docker taşınabilirlik hedefi. LiveKit altyapı bileşenidir. Uygulama modülleri tek backend içinde ortak durum sözleşmeleri kullanır.

## Tur akışı

1. Multiplayer Gateway üyeliği ve oyuncu/oda bağını doğrular. Ses hattı konuşmacı track kimliğini, konuşma sınırını ve niyetini çıkarır. Metin aynı oyun komutuna dönüşür. Sırası gelene ve hak sahibine özgü giriş yetkisi sunucuda denetlenir.
2. Hafif bağlam yönlendirici sahne, varlık, niyet ve güncel kural ihtiyacını çıkarır. Basit sorgu veya masa içi konuşma kodla çözülür. Erişim ve bilgi filtreleri aramadan ve modele vermeden önce işletilir.
3. DM Orchestrator mümkünse tek ana model çağrısında yapılandırılmış eylem önerisi ve anlatı üretir. Kurallar motoru ve Canon Guardian eylemi kontrol eder. Gereken yerde roll request açılır ve sonuç beklenir.
4. State Manager kesinleşen zar, değişiklik günlüğü, durum sürümü ve gerekiyorsa dağıtım kaydını aynı yerel işlemde yazar. Ardından Event Bus yetkili alıcılara yayınlar. Ön izleme ve teklif ayrı durumdur. Kesinleşmiş sonuç ancak kalıcı yazımdan sonra oyuncuya ses/metin olarak bildirilir.
5. İzinli metin öbekler halinde TTS'ye gider. Ses, görsel ve müzik kendi süre bütçeleriyle yayınlanır. Kalıcı kuyruk özet, index, görsel/NPC zenginleştirme ve benzerlik işlerini tekrar çalıştırabilir. Eski durum sürümünden türetilen çıktılar doğrulanır veya yeniden üretilir.

## Veri sözleşmesi

| Alan | Kullanım |
| --- | --- |
| `world_id`, `campaign_id`, `session_id`, `scene_id` | Evren, kampanya, oturum ve sahne izolasyonu |
| `visible_to_players` | Olay ve mesajlarda açık oyuncu kimliği JSON dizisi. Boş liste DM kapsamıdır. Grup paylaşımı yetkili kimlikleri açıkça listeler. |
| `event_id`, `parent_event_id` | Benzersiz kayıt ve isteğe bağlı nedensel üst kayıt |
| `world_time`, `schema_version` | Hikâye zamanı ve biçim sürümü |
| `idempotency_key` | Kampanya/aktör/komut kapsamında yeniden gönderimi bir kez uygulama. Aynı anahtar farklı veriyle gelirse reddet. |

Yetki WebSocket yayınında, tekrar oynatmada, geri bağlanma anlık görüntüsünde, ses, altyazı, harita, medya ve modele giden pakette ayrı ayrı uygulanır. İstemcinin gönderdiği alıcı listesini sunucu doğrular. Dünya zamanı, teknik kayıt sırası ve duvar saati farklı alanlardır. P0 sahne kimliği ileriye dönük şema temelidir. P1'de özel konuşma ve bölünmüş grup davranışları açılır.

## Modül sınırları

- World/NPC ve tarihsel nedensellik dünyayı simüle eder. Memory bilgi ve ilişkilerin depolanmasını/erişimini yönetir. Rules zar ve mekanik sonuçları hesaplar. DM anlatımı ve sınırlı öneriyi üretir.
- Canon Guardian P0 ölü NPC'nin konuşması, geçersiz konum/geçiş, envanter etkisi, yetkisiz bilgi ve geçersiz zaman sırasını deterministik olarak engeller. Açık kural istisnası kayıt altına alınır. Ek LLM çağrısı veya token harcaması yoktur. P1 semantik tarih/kişilik/neden-sonuç denetimi seçmeli ve bütçelidir.
- P0 hibrit checkpoint + mutasyon günlüğü. P1 Causality, Emotional Continuity, Player Understanding, Split Party ve Private Interaction. P2 Downtime ve Legacy. Self-Awareness ve DM Critic önemli kararlar/oturum değerlendirmesinde belirsizliği, kural kaynağını ve hataları ele alır.
- Geliştiriciye özel Development Lab, gecikme (ortalama, p95, en yavaş), bağlam tokenı, sızıntı, canon hatası, aktif model, kota ve gerçek maliyeti ölçer. Ölçüm loglarına sır veya ham özel içerik yazılmaz.
- Oda kodu ve sunucu tarafı erişim kontrolü. Güvenli uzak bağlantı için HTTPS, WebRTC ve NAT/TURN denenir. Tailscale veya uygun güvenli bağlantı geliştirici seçeneğidir. Oyuncular için normal giriş tarayıcıdır.
- Profil LITE eski laptopta (i5-8250U, 8 GB, UHD 620), BALANCED karma, HIGH donanım testinden sonra yerel ağırlıklı. Yeni PC hedefi Ryzen 5 7500F, RX 6600 8 GB ve 32 GB. Kurulum bağımlılıkları sürümlenecek. [Kurtarma ve taşıma](DATA_RECOVERY.md)

## Doğal konuşma ve yoldaş entegrasyonu

Gateway + Voice/Reflex, sahne ve son yetkili konuşma üzerinden aday niyet ve güven bilgisi çıkarır. Geri alınması zor komut belirsizse World veya Rules mutasyonuna geçmeden önce tek teyit beklenir. Oyuncunun düzeltmesi kesinleşmemiş aday komutu değiştirir. DM Orchestrator'ın mevcut tur çıktısı birden fazla konuşmacı için isteğe bağlı sıra, duygu ve kısa replik taşıyabilir. Companion davranışı World Engine'in mevcut NPC kararlarıdır; durum Memory'de, doğrulama Rules ve Canon Guardian'da, ses sırası Voice'tadır. Önemli NPC profili sağlayıcıdan bağımsız kimlik taşır. Geliştirme ölçümü LLM çağrısı, TTS isteği, gecikme ve ücretsiz kota etkisini ayrı kaydeder.

## DM inisiyatifi ve olasılık akışı

Her kararlı girdi veya güvenli anlatı aralığında mevcut tur yönlendiricisi ilerleme, pasif uzmanlık, moral, rutin eylem, açık kanon ayrıntısı, konuşmanın oyun içi olup olmadığı, oyuncu ilgisi ve önceden anlaşılmış bedeli değerlendirir. Ayrı ajan ya da ek zorunlu LLM turu planlanmaz. Pacing dünya saatlerinden ve mevcut nedenlerden olay önerir. Kural motoru uygun kesin oyun istatistikleriyle d20 olasılığı verir. Önerinin bilgi, eylem, canon ve kayıt sınırları mevcut Rules, World, Memory ve Canon Guardian hattında kalır. Canlı bağlama ve kayıt akışına entegrasyon bekliyor.

## Yerel kayıt dilimi

[game_store.py](game_store.py) bir Vaelthar sahnesi için dört parçalı kapsam, sabit oyuncu görünürlüğü ve saldırı yetkisi, sunucu tarafı d20, HP değişimi, tekil işlem kimliği ve yeniden bağlanma görünümü sağlar. DM sorgusu ile oyuncu görünümü ayrıdır. Bu prototipte oyuncu kimliği güvenilen çağırandan gelir. Tarayıcı karşısında kimlik doğrulama ve DM yetkisi Gateway'de kurulacak. Sınır tek hedef, sabit eylem profili ve sabit hasar. Tam sıra ilerlemesi ve hasar zarı bekliyor.

## Tarayıcı masası prototipi

[room_app.py](room_app.py) yerel FastAPI sunucusu, iki rastgele giriş kodu ve HttpOnly/SameSite çerezle oyuncu kimliğini eşler. Sahne listesi ve hareket yetkisi sunucu kayıtlarından gelir. Arayüz ayrı dosyalardan ve yalnız izin verilen tek görselden sunulur. DM'nin AC ve olasılık sorguları tarayıcı API'sinde yok. Prototip arayüzü durum görünümünü yaklaşık 800 ms aralıkla yeniler. WebSocket, TLS ve dış bağlantı sonraki ağ diliminde ele alınır.

## V1.1 · Oynanış yetenek kapsamı ve kabul senaryoları

2026-12-11 onaylı oynanış gereksinimlerinin **mevcut mimariye eşlemesi**. Sınıflandırma yalnız kod ve kanonik belge kanıtına dayanır; doküman tek başına "uygulandı" sayılmadı. Her satırda durum, kanıt ve en küçük sonraki adım var.

| # | Gereksinim | Durum | Kanıt | En küçük sonraki adım |
| --- | --- | --- | --- | --- |
| 1 | Doğal dille yaratıcı eylem | PARTIALLY IMPLEMENTED | `player_intent.py` INTENTS + serbest metin; `rules_room.py` eylem kümesi dar | Eylem sözlüğünü mekanik çözücüye genişlet (yeni motor değil) |
| 2 | Çevresel etkileşim | PARTIALLY IMPLEMENTED | `player_intent.py` `scene_entities` (çan, fener, dere, menteşe) | Sahne varlığına bağlı mekanik sonuç tablosu |
| 3 | Doğaçlama savaş eylemi | MISSING | `rules_room.py` tek hedef + sabit eylem profili | Mevcut saldırı çözücüsüne serbest eylem varyantı |
| 4 | Yaratıcı problem çözme / Rule of Cool | DOCUMENTED BUT NOT IMPLEMENTED | DM_CONSTITUTION §12; RULES_ENGINE "Rule of Cool için niyet, risk, adil test" | DM takdir çıktısını kayıtlı kural istisnasına bağla |
| 5 | Şiddetsiz çözüm | PARTIALLY IMPLEMENTED | RULES_ENGINE Persuasion örneği (D20+3, DC15); sosyal mekanik yok | İkna/aldatma için tek doğrulama yolu |
| 6 | Oyuncu tanımlı kişisel hedefler | DOCUMENTED BUT NOT IMPLEMENTED | CHARACTER_CREATION RC13; K25 | Karakter hedefini görev kaydına bağla (ana/yan etiketi olmadan) |
| 7 | Organik sonuçlar / anlamlı başarısızlık | PARTIALLY IMPLEMENTED | RULES_ENGINE nat 1 kuralı, ek ödül yasağı; sonuç kategorileri modellenmemiş | Sonuç türü alanı (tam/kısmi/kaynak/tehlike) |
| 8 | Kalıcı kaçırma, zorla içerik yok | PARTIALLY IMPLEMENTED | WORLD_ENGINE Dormant Story "zorunlu geri dönüş yok" | Durum makinesinin kodda karşılığı |
| 9 | Masa dinamiği, sessizlik, hafif yönlendirme | PARTIALLY IMPLEMENTED | `reflex.py` QUIET/CANCEL; ARCHITECTURE tur akışı 2. adım | Sessizlik/planlama tespitini mevcut yönlendiriciye ekle |
| 10 | Duygusal süreklilik, mizah disiplini | DOCUMENTED BUT NOT IMPLEMENTED | DM_CONSTITUTION §3; MEMORY_ENGINE P1 emotional continuity | Olay sonrası duygu durumu alanı |
| 11 | Niyet–taahhüt ayrımı | PARTIALLY IMPLEMENTED | `player_intent.py` INTENTS (question/action/hypothetical/planning/correction/ooc); taahhüt doğrulaması yalnız saldırıda (`game_store.py`) | Doğrulama kapısını tüm kaynak tüketen eylemlere genelle |
| 12 | NPC bağımsız yaşamı | PARTIALLY IMPLEMENTED | WORLD_ENGINE NPC DNA I–III, `NPC_PROFILES.json`; NPC–NPC etkileşimi yok | NPC inisiyatif/bitirme kararını mevcut tur çıktısına ekle |
| 13 | Düşman öğrenmesi + bilgi sınırı | PARTIALLY IMPLEMENTED | MEMORY_ENGINE `knowledge_facts` (öğrenen, kaynak); moral değerlendirmesi | Öğrenilmiş taktik kaydını düşman davranışına bağla |
| 14 | Söylenti / itibar ayrımı | PARTIALLY IMPLEMENTED | `memory_store.py` KINDS fact/rumor/belief/false; yayılım yok, evrensel itibar puanı yok | Söylenti taşıma kanalı (mevcut hafıza kuyruğu) |
| 15 | Bağımsız dünya ilerlemesi | PARTIALLY IMPLEMENTED | `world_clock.py` (kesinleşen hamlede +5 dk, oturum arası ev sahibi) | Fraksiyon saati kaydı |
| 16 | Karaktere uyarlanan arayüz (Büyü Kitabı) | MISSING | `room.js` "Büyü yuvası" sayısını her karakterde gösteriyor | Yetenek bayrağına bağlı gezinme girdisi |
| 17 | Otoriter DM karakter bilgisi | PARTIALLY IMPLEMENTED | Karakter kâğıdı SQLite'ta (`rules_room.py:142`), tur bağlamına ekleniyor | Alan seçimli yapısal erişim |
| 18 | Büyü kaynakları (bilinen/hazır/yuva) | PARTIALLY IMPLEMENTED | `rules_room.py:33` sınıf başına `slots`; `room.js:346` iki büyü (fire_bolt, cure_wounds) | Bilinen/hazır büyü listesi ve yuva tüketimi |
| 19 | Büyü inceleme ≠ büyü icrası | PARTIALLY IMPLEMENTED | `rules_room.py` salt okunur görünüm + eylem yolu ayrı | İnceleme uç noktasında kaynak tüketimi yasağının testi |
| 20 | Yetkisiz karakter bilgisi reddi | PARTIALLY IMPLEMENTED | `game_store.py` DM sorgusu/oyuncu görünümü ayrı; MEMORY_ENGINE yetki filtresi | Yetkisiz erişim negatif testi |

**Elenen gereksiz öneriler (mevcut bileşen yeterli):** ayrı "dünya motoru", ayrı "niyet motoru", ayrı "söylenti motoru", sınıf başına ayrı arayüz, karakter başına tam kâğıt enjeksiyonu, evrensel itibar puanı, sabit başarısızlık kategorileri. Bunlar mevcut World/Memory/Rules/Canon Guardian hattına eklenir; yeni motor kurulmaz.

**Kabul senaryoları (gelecekte çalıştırılacak — bu turda hiçbiri çalıştırılmadı, hiçbiri "geçti" sayılmaz):**

| # | Senaryo | Beklenen davranış |
| --- | --- | --- |
| S01 | Beklenmedik yaratıcı savaş eylemi (avizeden sallanma) | Fiziksel olarak mümkün yol ve bedel sunulur; kural çözümü çalışır |
| S02 | Başarısız eylem, gerçek sonuç | Kaynak/konum/tehlike değişir; ödül uydurulmaz |
| S03 | Oyuncular plan yapıyor | DM araya girmez, zar/çağrı üretmez |
| S04 | Uyanma sözcüğü olmadan taahhüt | Doğal cümle taahhüt olarak tanınır, mekanik çalışır |
| S05 | Hipotetik eylem | Kaynak, zar, zaman, dünya durumu değişmez |
| S06 | Belirsiz ve sonucu ağır eylem | Tek netleştirme sorusu; onaysız mutasyon yok |
| S07 | NPC–NPC etkileşimi | İki NPC birbiriyle konuşur, DM aracılık etmez |
| S08 | NPC konuşmayı kendisi bitirir | Konuşma kapanır, oyuncuya zorla devam ettirilmez |
| S09 | Ciddi duygusal sahne | Zorlama mizah yok, ton korunur |
| S10 | Kişilik çelişkisinden doğan mizah | Kendiliğinden, tekrar eden şaka olmadan |
| S11 | Düşman meşru bilgiyle uyarlanır | Gözlem/tanıklık sonrası karşı önlem mantıklı |
| S12 | Düşman gözlenmemiş yeteneği bilmez | Gizli büyü/ekipman kullanılmaz |
| S13 | Yanlış söylenti | Gerçek kanon ezilmez, inanç kaydı olarak kalır |
| S14 | Kalıcı kaçırılan fırsat | İçerik sonradan zorla sokulmaz |
| S15 | Bağımsız dünya ilerlemesi | Parti ilgisizken olaylar ilerler |
| S16 | Büyü yapamayan karakter | Büyü Kitabı girdisi görünmez |
| S17 | Alt sınıf/çok sınıf/feat kaynaklı büyü | Girdi görünür, erişim doğru |
| S18 | DM mevcut büyüleri tanır | Hazır büyü listesi doğru okunur |
| S19 | Olmayan kaynak reddedilir | Tükenmiş yuva ile büyü icra edilemez |
| S20 | Büyü inceleme | Kaynak tüketilmez |
| S21 | Güncel karakter durumu | Değişiklik aynı turda yansır |
| S22 | Yetkisiz karakter bilgisi | Erişim reddedilir, sızıntı yok |

Değerlendirme ölçütü anahtar sözcük eşleşmesi değil, gerçek davranış kalitesidir. Kanonik belgeler: [DM_CONSTITUTION.md](DM_CONSTITUTION.md) §27, [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md) §7, [WORLD_ENGINE.md](WORLD_ENGINE.md), [RULES_ENGINE.md](RULES_ENGINE.md), [CHARACTER_CREATION.md](CHARACTER_CREATION.md) §12.

## Anlatı güdümlü sunum senkronizasyonu V1.0 (NP V1.0) `[ONAYLI]`

**Durum:** Kayıtlı gereksinim. Bu bölüm **mimari gereksinimdir**; hiçbir parçası uygulanmış değildir. Teknik ayrıntının tek kaynağı bu bölümdür; diğer belgeler kısa atıf taşır.

### 1. Temel kural

DM dünyanın sunumunu **fiilen anlattığı sözle** yönetir. Görsel sunum anlatıyı **izler**, asla öncelemez.

- Bir yanıtın tamamı, karşılık gelen anlatı **verilmeden** görsel olarak açılmaz.
- Görsel öğe, yalnız anlatıda o öğenin oyuncuya görünür olduğu anda belirir.
- Ek bilgi, yalnız meşru biçimde iletilmişse görünür.
- Oyuncu inceleme, pazarlık, satın alma veya reddetme kararını **doğal konuşmayla** verir.

### 2. `[İLLÜSTRATİF]` Örnek etkileşim (senaryo şablonu değil)

Oyuncu sözlü olarak bir tüccardan iki elli kılıç ister → tüccar doğal biçimde yanıtlar → DM mekanik olarak uygunsa zar ister → oyuncu 3 atar → DM tüccarın yüksek rafa uzandığını anlatır → tüccar kılıcı alıp sunar → **kılıcın görseli ancak bu anlatı anında** belirir. Bu örnek yalnız senkronizasyon ilkesini gösterir; zorunlu karşılaşma, betik veya kanon değildir.

### 3. Aynı ilkenin geçerli olduğu alanlar

NPC görünümleri · yaratık karşılaşmaları · tüccar etkileşimleri · eşya keşifleri · çevresel değişimler · savaş olayları · belgeler ve mektuplar · hava geçişleri · duygusal sahneler · rüyalar ve doğaüstü görüler · oyuncuya özel keşifler.

### 4. Gelecek senkronizasyon mimarisi `[ONAYLI]` (uygulanmadı)

Koordineli ilişki şu katmanlar arasında kurulmalıdır:

1. Yetkili oyun durumu.
2. DM anlatı üretimi.
3. Ses çalma (playback).
4. Anlatı olayı zamanlaması.
5. Oyuncu bilgisi ve izleyici izinleri.
6. Görsel sunum.
7. Müzik ve ortam sesi.

- Görsel varlıklar **önceden ve özel olarak** hazırlanabilir veya önbelleğe alınabilir; ancak **yetkili anlatı açığa çıkışından önce görünür olamaz**.
- Anahtar sözcük eşleşmesi veya sabit gecikme yerine, **gerçek ses çalmasıyla hizalanmış yapısal sunum olayları** tercih edilir.
- Görsel katman yetkili durumu **değiştirmez**; yalnız onu sunar.

### 5. Dayanıklılık gereksinimleri

Kesilen DM anlatısı · iptal edilen veya düzeltilen anlatı · oyuncu araya girmesi · geciken görsel üretimi · eksik varlık · ağ gecikmesi · yeniden bağlanan oyuncular · özel bilgi · yinelenen olaylar · bayat (stale) sunum olayları.

- Görsel hazır değilse rol yapma deneyimi **anlatıyı bloklamadan** sürer.
- Görsel üretimi tamamlandı diye **tamamlanmış bir açığa çıkış uydurulmaz**.
- Bayat veya yinelenen olay, oyuncuya yanlış bilgi göstermek için kullanılmaz.

### 6. Zar sunumu

`[ONAYLI]` Dairesel sayı göstergeleri yerine **tanınabilir çokyüzlü zarlar**: D4, D6, D8, D10, D12, D20, D100; avantaj/dezavantaj; fiziksel zar sonucu girişi; dijital atış; gerçekçi yuvarlanma-sekme-durma animasyonu; uygun zar sesleri; isteğe bağlı kozmetik kişiselleştirme; ölçülü doğal-20 sunumu.

`[İLLÜSTRATİF]` Kullanıcının tercih ettiği görsel yön: premium yarı saydam mavi kristal zarlar, kabartmalı metalik altın rakamlar. Bu bir görsel yön tercihidir, bağlayıcı spesifikasyon değildir.

- Animasyon **yetkili mekanik sonucu belirlemez veya değiştirmez**; sonuç animasyondan bağımsız kesinleşir.
- Gizli DC açıklanmaz; bilinmeyen sonuç otomatik açığa çıkarılmaz.
- Zorunlu ağır gerçek zamanlı 3B render **gerekmez**; hafif bir sunum katmanı yeterlidir.

### 7. Mevcut mimariyle çelişki ve yürürlük `[KAYIT]`

- "Tur akışı" bölümünün 5. adımı ses, görsel ve müziğin **kendi süre bütçeleriyle** yayınlandığını tanımlar. Bu, anlatı tamamlanmadan görselin görünmesine izin verebildiği için NP V1.0 ile **çelişir**.
- NP V1.0 uygulanmaya başladığında **sunum açığa çıkışı anlatıya bağlanır**; mevcut bağımsız yayın davranışı bu kapsamda geçersiz sayılır. Çelişki kayıt altına alınmıştır; mevcut kod bu görevde değiştirilmedi.
- Uygulama sahipliği: sunum katmanı, fiziksel ses kabulü (`ANTIGRAVITY-005`) tamamlandıktan sonra ayrı görev olarak ele alınır.

**Sınır:** Bu bölüm gereksinim kaydıdır; oynanış kodu, arayüz, görsel üretim veya ses uygulaması yapılmadı. İlgili: [VOICE_ENGINE.md](VOICE_ENGINE.md) (müzik kütüphanesi), [CREATIVE_INTELLIGENCE.md](CREATIVE_INTELLIGENCE.md) §21–§22 (tüccar ve çevre), [AUTHENTICITY_DOCTRINE.md](AUTHENTICITY_DOCTRINE.md) §9 (D51–D58).

## Görsel varlık sahipliği, dinamik sahne ve zar kalitesi V1.0 (2026-12-12) `[ONAYLI]`

### 1. Sahiplik zinciri
Stitch birincil olarak UI/UX tasarım aracıdır. Stitch'in ürettiği çevre ve karakter görselleri geçici, değiştirilebilir referanstır; nihai çevre görselleri, NPC portreleri, yaratıklar, ekipman ve sinematik illüstrasyonlar yüksek kaliteli görsel üretim modelleriyle üretilir. Sanat kalitesini artırmak için tek başına ek Stitch iterasyonu istenmez. Premium frontend uygulaması Claude'un sorumluluğundadır (K92; Antigravity kullanılmıyor, Codex yalnız yedek); Accio `Beyin/ORCHESTRATOR_POLITIKA.md` görsel tasarım sahipliği politikasına uyar ve onaylanmış tasarımı uygular. Karar: **K75**.

### 2. Sahne görselinin arayüzden ayrılması
Sahne görseli bir oynanış ekranı şablonuna kalıcı bağlanmaz. Aynı arayüz farklı mekân, hava koşulu, günün saati, nüfus ve anlatı durumuyla çalışır. Görsel katman, arayüz bileşenlerinden bağımsız olarak değiştirilebilir olmalıdır. Karar: **K76**.

### 3. Manuel sahne görseli içe aktarma (gelecekte yetkilendirilecek, uygulanmadı)
Kampanya sahibi dışarıda üretilmiş sahne görselini arayüzü yeniden tasarlamadan verebilmelidir. Kısıtlar: kanonik dünya durumu değişmez, gizli bilgi açığa çıkmaz, anlatı kesilmez; anlatı güdümlü sunum senkronizasyonu (§ "Anlatı güdümlü sunum senkronizasyonu V1.0") aynen geçerlidir. Yetki kontrolü olmadan otomatik görsel değişimi yapılmaz. Karar: **K76**.

### 4. Zar sunumu kalite hedefi
Stitch V7 zar görseli nihai hedef değildir. Nihai uygulama hafif, animasyonlu 3B zarı desteklemelidir: inandırıcı kristal malzeme, okunabilir yüzler, doğru sonuç, avantaj/dezavantaj için bağımsız zarlar. Animasyon yetkili sonucu değiştirmez; fiziksel zar girişi ve sesle sonuç bildirme korunur. Render teknolojisi ölçülen performans ve uygulama fizibilitesine göre sonra seçilir. § "Zar sunumu" ve K69 yürürlükte kalır. Karar: **K78**.

### 5. Durum
Kayıtlı karar; oynanış, arayüz, animasyon veya render kodu bu maddelerle uygulanmadı. Dünya tutarlı görsel çeşitlilik `CREATIVE_INTELLIGENCE.md` §23'tedir.

## Kalıcı arayüz tasarım doktrini V1.0 `[ONAYLI]` (U01–U06, 2026-12-12)

Kullanıcı onaylı görsel yön. K75–K78'i genişletir, hiçbirini iptal etmez. Bu bölüm **kalıcı arayüz bileşenlerinin** sahipliğini ve değerlendirme ölçütünü tanımlar.

- **U01 · Stitch'in birincil işi kalıcı arayüz bileşenleridir.** Yerleşim, tipografi, ikonografi, gezinme, DM madalyonu, karakter portresi çerçeveleri, diyalog sunumu, düğmeler, paneller, malzemeler, etkileşim durumları, duyarlı davranış, hareket dili ve erişilebilirlik Stitch'in iyileştirme alanıdır.
- **U02 · Çevre ve karakter sanatı bağımsız değiştirilebilir varlıktır.** Bu varlıklar arayüz bileşenlerinden ayrı üretilir ve ayrı değiştirilir. Kalıcı bileşenler farklı arka planlara uymak için tekrar tekrar yeniden tasarlanmaz; her yeni sahne görseli yeni bir arayüz turu tetiklemez.
- **U03 · Arayüz zanaatı sanat kalitesinden bağımsız değerlendirilir.** Bileşen kalitesi (hiyerarşi, boşluk, tipografi, durum tutarlılığı, erişilebilirlik) ile arka plan sanatının kalitesi ayrı ölçütlerdir; biri diğerini geçersiz kılmaz ve puan ortalaması birbirine karıştırılmaz.
- **U04 · Manuel yetkilendirilmiş sanat değişimi ve Visual Director açık kapısı.** Kampanya sahibi dışarıda üretilmiş sahne/portre varlığını yetkili biçimde değiştirebilir; ileride otomatik **Visual Director** entegrasyonu için mimari açık bırakılır. Değişim kanonik dünya durumunu bozmaz, gizli bilgi açığa çıkarmaz, anlatıyı kesmez; anlatı güdümlü sunum (K61–K63) ve dinamik sahne (K76) yürürlükte kalır.
- **U05 · V9 = hedefli kalıcı arayüz iyileştirme görevi.** Stitch V9 çalışması bu bileşenlere odaklanır. V9 çıktıları **tamamlandı veya kabul edildi sayılmaz**; bağımsız inceleme bekler.
- **U06 · Sınır.** Bu bölüm kayıtlı bir tasarım doktrinidir; arayüz kodu, render, animasyon veya varlık üretimi yapılmadı. Rezerve **K84–K89** kimlikleri kullanılmadı ve içerikleri üretilmedi; bu doktrin kendi kimliklerini (U01–U06) taşır.

