# Veri kurtarma ve taşınabilirlik

## Sıfır kayıp hedefi

Kampanya için kabul koşulu, uygulama tarafından **onaylanmış oyun işlemlerinin** test edilen arızalarda eksiksiz kurtarılmasıdır. Aktarım için kabul koşulu kaynak satırlarının kapsanması, çıkarılan hassas değerlerin açıkça işaretlenmesi ve revizyonların izlenebilirliğidir. Ham ses, henüz kesinleşmemiş niyet ve arka plan türevleri aynı dayanıklılık sınıfında değildir.

- Durum + mutasyon + idempotency kaydı atomik SQLite işlemi. Üretimde dayanıklı SQLite ayarı ve gerçek disk arıza testi gereklidir. İstemciye onay başarılı commit sonrasında verilir. Commit sonrası bağlantı koparsa aynı anahtar aynı sonucu döndürür.
- Oturum başlangıcı, kritik sahne/tur öncesi hafif checkpoint. Checkpoint kampanya/sahne kapsamı, sıra numarası, sema sürümü, içerik özeti ve ilgili medya kimliklerini kapsar. Ardışık mutasyonlar checkpoint'ten sonraki farkı taşır. Zarlar olay olarak saklanır.
- Oturum öncesi otomatik tutarlı yedek. Canlı SQLite için SQLite Backup API veya tutarlı snapshot kullan. SQLite durumunu, dünyaları, ilişkileri, zarları, izinleri, kaynak/şema sürümünü ve varlık manifestini paketle. Kopyalama sırasında SQLite yan dosyalarını yanlışlıkla dışarıda bırakmaktan kaçın. Anahtarlar ayrıca yerel yönetilir.
- Geri alma ile arıza kurtarmayı ayrı işlemler olarak ele al. Kurtarma committed sırayı yeniden kurar. Geri alma, hatalı kararın bağımlı etkilerini gösterir, düzeltme kaydı ve yeni etkin durum üretir, geçerli zar sonuçlarını korur. Hatalı dalı kanıt olarak sakla. İlişki, hafıza, dünya, harita ve indekslerin tutarlılığını kontrol et.
- Günlük bütünlüğü, eksik sıra, kayıt özeti, yetkiler ve yeniden kurulan durum doğrulanmadan devam etme. Kayıt diski doluysa, yazım başarısızsa veya işlem sürümü uyumsuzsa paketin kurtarılabilir halini koru ve oturumu duraklat.
- Fiziksel disk kaybında RPO=0 ayrı arıza alanında **eşzamanlı dayanıklı onay** gerektirir. P0 tek disk için sıfır fiziksel kayıp iddiası yoktur. İkinci kopya çevrimdışı kalırsa RPO=0 şartını koruyan kip yeni kalıcı işlemleri duraklatır. Yalnızca dönemsel yedek kullanılırsa fiziksel disk kaybında RPO son doğrulanmış yedek aralığıdır. RTO ve yedek gecikmesi gerçek tatbikatta ölçülecek.
- Geri yüklemeyi temiz ikinci dizinde ve sonunda ikinci makinede dene. Veri özeti, son olay, envanter, HP, dünya saati, izinler, NPC ilişkileri, medya dosyaları ve sahne açılışını karşılaştır. Önceki kayıtları kontrol tamamlanana kadar koru.

## Windows taşıma planı

Planlanan komutlar `SYSTEM_CHECK.bat` (donanım ve önkoşul), `BACKUP.bat` (sürümlü paket), `SETUP.bat` (bağımlılıklar), `RESTORE.bat` (ayrı dizinde doğrulama), `START.bat` (başlatma). Proje kodu Git, dünya ve oturum taşınabilir veri, medya checksum manifestiyle hareket eder. Donanıma göre çalışma profili değişebilir. Büyük modellerin indirme süresi arşivdeki taşıma tahminine dâhil değildir.

Bu belge arıza modeli, kabul koşulları ve tasarım kararlarını kaydeder. Uygulama ve tatbikat kayıtları [TEST_REPORT.md](TEST_REPORT.md) dosyasına işlenecek.

## Bu dilimde doğrulanan kurtarma

Sahne kurulurken ilk checkpoint yazılır. Kritik checkpoint açıkça alınabilir. Geçerli kayıt olayı ve HP, FULL senkron kipinde aynı SQLite işleminde yazılır. Sonraki satırlar checkpoint sırasından doğrulanarak HP yeniden kurulur. Eksik mutasyon zincirinde kurtarma hata verir. Bu dilim yerel işlem kesintisini doğrular. Yedek makine, fiziksel disk arızası ve tam kampanya geri alma deneyi bekliyor.
