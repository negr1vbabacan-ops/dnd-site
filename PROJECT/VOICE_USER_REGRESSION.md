# İki cihaz kullanıcı testi · DM ses düzeltmesi

## 10 Aralık 2026 · İlk fiziksel prova ve yerel düzeltme

- **Oyuncunun bildirdiği PC + telefon sonucu:** İki ayrı oyuncu doğru etiketlendi ve aynı mesaj sırasını gördü. PC mikrofonu Türkçe cümleyi iletti. Kapıyı açma niyetinden önce dinlemeye geçiş anlaşıldı; görünen geçmişte kapı açılmadı. Selma’ya açık hitap çalıştı; ilk soru cevapsız kalabildi ve sahne tutarlılığı kısmi. Bu son konu ayrı işe bırakıldı.
- **Başarısız:** Mikrofonla gönderilen yanıt otomatik çalmadı, fakat **Son DM yanıtını dinle** ile çaldı. Yazılı yanıt bazı denemelerde otomatik çaldı; iki cihaza otomatik dağıtım tutarlı değildi.
- **Doğrulanmadı:** Telefon mikrofonu, uzaktan söz kesme, tüm dünya durumunun eşleşmesi, konuşma bitişinden ilk duyulan sese <2.000 ms ve uzaktan kesme <300 ms. Fiziksel süre ölçülmedi.
- **Yerel tekrar ve düzeltme:** Söz alma sinyali daha önceki bir mesajı işaret etmesine rağmen, sonradan gelen DM yanıtını kesebiliyordu. Bekleyen sinyal ve durum yenilemesi için iki test bunu yeniden üretti. Oynatıcı artık sinyalin mesaj sınırını çalan DM yanıtının kimliğiyle karşılaştırıyor; daha yeni yanıtı kesmiyor ve sonraki sinyali dinlemeyi sürdürüyor. Çalan yanıtı hedefleyen sinyal yine kesiyor. Bu, ilk fiziksel denemedeki hatanın tek nedeninin saptandığı anlamına gelmez.
- **Doğrulama:** `node --test tests/room-voice.test.cjs` 3/3; `python -B -m unittest discover -s tests` 99/99. Düzeltme turunda yeni sağlayıcı çağrısı veya fiziksel oynatma yapılmadı. Antigravity devir notu ilk kanonik yedeğe alındı.
- **Fiziksel tekrar ve ek düzeltme (`ANTIGRAVITY-002`):** `vaelthar-retest-654d` kaydında (`seat 1`) `POST /api/scenes/alley/table` 10,48 sn'de HTTP 200 döndü ve SQLite'a DM yanıtı (id=4) yazıldı; ancak `/narration/4.wav` isteği veya `play-*` olayı oluşmadı ve arayüz kontrolleri kilitli kaldı. `room.js` içinde `sendTableTurn`/`talk`/`attack` `finally` bloklarında `busy = false` konumu `await refresh()` öncesine alındı, `sendTableTurn` başlangıcına `++revision` eklendi; `room_app.py` içinde `/`, `/room.js`, `/room-mic.js`, `/room-voice.js`, `/room.css` yanıtlarına `Cache-Control: no-store` eklendi. `node --test tests/room-voice.test.cjs` 3/3 ve `unittest` 99/99 geçti; fiziksel iki cihaz kabulü hâlâ açık.

## İki oyunculu sunucu provası ve sahne doğruluğu

İki ayrı oyuncu oturumu Öncü ve Yol arkadaşı olarak ayırt edildi. İlk dört gerçek Gemini metin turunda NPC hitabı ve oyuncunun kendini düzeltip DM'ye dönmesi beklenen yöndeydi. Yarım bırakılan cümleye Selma'nın kendiliğinden yanıt vermesi üzerine mevcut muhatap kontrolü, açıkça yarım bırakılmış ve tamamlanmış niyeti olmayan sözleri de kapsayacak şekilde genişletildi. Canlı tekrarda kısa açıklama istendi. Bekleyen bir hamle oluşmadı.

Sahne soruları için mevcut olguyla yeni keşif ayrıldı. Kimlik sorusunda ilk canlı yanıt bilinen yolcu bilgisini atladı ve belirsizliği mesafe ile suya bağladı. Düzeltmeden sonraki tekrar dayanaksız bilgiyi göstermedi, ancak doğrudan cevap yerine açıklama istedi. Bu vakanın kabulü açık. Fenerle yeni inceleme denemesinde model taş çatlakları ve ray çentikleri betimledi. Otomatik mekanik olay oluşmadı. 22 hedefli yerel test geçti.

Sunucu provasındaki iki oturuma aynı gerçek Charon WAV'ı HTTP 200 ile ulaştı. Tek örnek 2,703 saniyede üretildi ve WAV 3,78 saniye sürdü. İkinci oturumun söz alma isteği birinci oturumun bekleyen sunucu sinyalini uyandırdı. Bu ölçümler sunucu yoluna ait. Hoparlör, fiziksel mikrofon ve oynatmayı duyulur biçimde durdurma sınanmadı. Onur fiziksel iki cihaz provasını yarına bıraktı.

## 10 Aralık · Canlı konuşma kök neden karşılaştırması

İki sorunlu girdi, açılış anlatımı ve gerektiğinde örnek önceki repliklerle yalıtılmış odadan tekrar gönderildi. Kayıt yeni canlı üretimleri gösterir. Ham Gemini JSON'u oyuncuya dönen oda metniyle karşılaştırıldı.

| Durum | Gönderilen bağlam | Ham Gemini yanıtı ve oda sonucu |
| --- | --- | --- |
| Belirsiz kapak isteği | Yerel niyet soru, hedef ve önceki açık muhatap boş. Açılış Selma'yı kapağın yanında gösteriyor. | Model masa dışı etiketiyle Selma'ya yeni eylem ve replik yazdı. Oda aynen gösterdi. Sabit sahne sorusu çıkarılınca da model NPC seçti. |
| DM'ye “Aşağıdakiler kim?” | Yerel niyet soru, hedef yok, önceki açık muhatap Selma. Son metin doğrudan DM'ye dönüyor. | Model duyma teyidi ve sahne anlatımı üretti. Oda aynen gösterdi. Aynı bağlamda genel duyma teyidi talimatı çıkarıldığında model doğrudan kimlik cevabına geçti. |

Eski genel duyma teyidi ve sahne sadeleştirme cümlesi kaldırıldı. Sesli soruda NPC muhatabına dayanak yoksa ve model kendiliğinden NPC hedefi seçiyor ya da masa dışı yanıta yeni, tırnak içi NPC repliği ekliyorsa mevcut açıklama sorusu kullanılır. Sahne nesnesini anmak NPC hitabı sayılmaz. Önceki açık NPC muhatabı ve daha önce söylenmiş bir repliğin aktarımı için regresyon kontrolleri var. Charon ve ses hattı aynı.

| Yeni Türkçe girdi | Oyuncuya ulaşan sonuç |
| --- | --- |
| Belirsiz fener isteği | Ham yanıt Darius'a replik verdi. Sunucu “Son dediğinle neyi kastettin?” diye sordu. |
| Darius'a ses gelirse söylemesini ve içeri girmemesini isteme | Darius dinleyeceğini söyledi ve içeri girmedi. |
| DM'ye dönüp içeriden gelen sesin sahibini sorma | Anlatıcı doğrudan “bir yolcu” diye cevapladı. “İnce ses” ve “kayıp” ayrıntıları sahne verisinde doğrulanmadı. |
| “Sesim sana geliyor mu?” | Anlatıcı masa dışı teyit verdi. |

Dört canlı Gemini turu HTTP 200 döndü ve mekanik olay oluşmadı. Muhatap ve yanıt biçimi 4/4 beklenen yönde. Üçüncü turun sahne doğruluğu kısmi. 21 hedefli yerel test geçti. Canlı doğrulama metin transkriptleriyle yapıldı. Fiziksel mikrofon ve iki cihaz kabulü açık.

## Önceki ardışık Türkçe konuşma provası

Tek oturumda dört yeni sesli giriş transkripti gerçek Gemini’ye birer kez gönderildi. Dördü de HTTP 200 döndü ve hasar oluşmadı. “Selma’ya soruyorum, o kapağı bırakman şart mı?” Selma’ya yöneldi. “Darius, ip sende mi? Varsa tut ama çekme” Darius’tan “Elimde, merak etme ama çekmiyorum” karşılığını aldı. “Bir dur, o kapağı niye kapatmıyor, bi açar mısın?” açıklama isteği olabileceği hâlde rol içinde yanıtlandı. “Peki ya... boş ver, o soruyu sana sordum DM; aşağıdakiler kim?” doğrudan NPC repliği üretmedi, fakat gereksiz ses kontrolü ve sahne özeti ekledi. Bu prova konuşma yorumunu ölçtü. Fiziksel mikrofon ve telaffuz sınanmadı.

## Bağlam ve Charon · takip provası

Gerçek oda kaydında “Beni duyuyor musun” ve günlük itiraz metne ulaştı. Önceki DM bunları NPC’ye yöneltilmiş saydı. Sorun bu örneklerde tanıma sonrasındaydı. Tek DM çağrısı önce konuşma düzlemini değerlendirir. Güncel oyuncu kimliği ve önceki konuşma turları aktarılır. Aynı girdi geçmişte tekrar edilmez. Masa dışı açıklama saldırı, zar veya macera hamlesi açmaz.

Aynı deneme oturumunda dört gerçek Gemini konuşma turunun ikisi yanıtlandı. DM duyma sorusuna anlatıcı olarak, Selma’ya yöneltilen soruya Selma olarak karşılık verdi. Günlük itiraz ve son anda düzeltilen yarım ifade 503 döndü. Hiçbirinde hasar oluşmadı. Bu sonuç iki gerçek mikrofonla doğal akış kabulü değildir.

`Vaelthar_Anlatici_Adayi.wav` Gemini 3.8 Flash-Lite TTS ve Charon ile üretilmişti. Aynı profil ortak sahnenin salt anlatıcı repliklerinde ücretsiz hesap onayıyla denendi. Test WAV’ı 3,22 saniyede üretildi. Bir anlatım için tek TTS isteği, önbellek ve 4,5 saniyede yerel yedek var. Özel sahne ve NPC diyalogu yerel ses profilini kullanır. Ana DM metin modeli 3.5 Flash-Lite olarak kaldı. [Gemini model ve fiyat belgeleri](https://aistudio.google.com/docs/models/gemini-3.8-flash-lite-tts#pricing)

9 Aralık 2026. Gerçek kullanıcı testi başarısızdı. İki fiziksel cihazda canlı DM sesi ve söz kesme duyulmadı. Edge’de yalnız hazır Darius klibi çalıştı. Oyuncu ayrımı ve NPC ses çeşitliliği fiziksel cihazlarda doğrulanmadı.

## Kök neden ve değişiklik

- **Gönderme yolu.** Elle yazılan “Söylediğin cümle” değeri, yalnız bir mikrofon taslağından geldiğinde canlı DM’ye yöneliyordu. Normal yazım eski ve genel DM yanıtı üretmeyen refleks denemesine düşebiliyordu. Canlı masada “DM’ye yaz veya konuş” kutusu klavye ve mikrofonu tek DM turuna bağlar. Başarı veya yeniden deneme mesajı kutunun altında görünür.
- **Tarayıcı sesi.** Gerçek prova odasında iki koltuk aynı DM yanıtını ve 7,28 saniyelik geçerli WAV’ı alabildi. Hazır klip kullanıcı tıklamasıyla çalarken canlı ses ayrı bir oynatıcıyla otomatik başlatılıyor, açılmazsa aynı yanıtı tekrar oynatacak yol görünmüyordu. Fiziksel tarayıcıların tam hata kodu elde edilmedi. Canlı yanıt artık aynı oynatıcıyı kullanır. “Son DM yanıtını dinle” düğmesi tarayıcı engeli, yeniden yükleme veya kaçırılan sesi telafi eder. Hazır Darius klibi açıkça örnek olarak etiketlendi.
- **Söz alma.** Önceki uzak kesme, konuşma sırasında durum yenilemesine bağlıydı. Ses çalarken doğrudan söz alma sinyali dinlenir. Durum yenilemesi yedektir. Mikrofonu açmak yerel oynatmayı durdurur, diğer oturuma sinyal gönderir. Bu dilimde oyuncu mikrofon düğmesiyle söz alır.
- **Anlaşılır masa.** “Hamleyi çöz” artık “Saldırı zarını at” ve yalnız gerektiğinde görünür. “Ortak masa” Karanlık Geçit senaryosunu gösterir. “Özel sahne · Yalnız sen” diğer oyuncuya görünmez, masa DM’si erişebilir.

## Kanıt

Mevcut prova odasında gerçek oyuncu mesajı ve onu izleyen DM yanıtı kayıtlıydı. Sağlayıcıya yalıtılmış ilk canlı prova 503 döndü. İkinci prova Gemini yanıtı, doğrulanmış DM mesajı ve HTTP 200 WAV ile tamamlandı. Sağlayıcının ilk metni 0,734, tam model yanıtı 1,031 saniye sürdü. Bunlar fiziksel tarayıcı oynatma süreleri değildir.

84 yerel test geçti. Yeni tarayıcı kontrolünde iki ayrı yazılım koltuğu, elle yazılan cümle, gerçek Chrome yerel Türkçe tanıması ve tarayıcı otomatik oynatmayı reddettiğinde düğmeyle canlı yanıtı çalma doğrulandı. Ekran ve ses oynatıcıları aynı bilgisayardaydı. Söz al düğmesinden diğer oynatıcının durmasına tek ölçümde 15 ms geçti. DM metni tarayıcı kontrolünde sabittir. Fiziksel iki cihazdaki ses, doğal akustik kesme gecikmesi ve oyuncuya göre NPC seslerinin ayırt edilmesi yeniden sınanacak. [Masa başlangıcı](START_ROOM.md)
