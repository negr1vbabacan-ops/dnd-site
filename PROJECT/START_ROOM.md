# Vaelthar tarayıcı masası

## Ana menüden oyun

Yerel masa sunucusu açıkken ana sayfada **Yeni macera başlat** seç. Hazır karakterle oynayabilir veya kendi karakterini oluşturabilirsin. **Yerel hamleler** paneli Karanlık Geçit’in mevcut macera hamlelerini sağlayıcı çağrısı yapmadan işler. Ev sahibi **Zar** panelinden mevcut karşılaşma kontrollerini kullanabilir.

Arkadaşın aynı sunucu adresini açıp **Oda kodu** alanına ev sahibinden aldığı kodu girer. Mobil veya ayrı fiziksel cihaz için aşağıdaki yerel ağ HTTPS ayarları geçerlidir. **Kayıtlı maceraya devam et** bu tarayıcıda son açılan masaya döner. Eski masayı veya başka tarayıcıdaki kaydı açmak için o masadaki kendi dönüş kodunu kullan. Ev sahibi arkadaş kodunu ve kendi dönüş kodunu masadaki **Oda kodları** panelinden alır. Dönüş kodunu kendine sakla.

Sunucuyu yerelde açmak için proje klasöründen **python -B room_app.py** çalıştır. Menüden açılan macera mevcut SQLite dosyasında ayrı kampanya olarak kaydedilir. Sunucuyu **--cloud-dm gemini** ile açtığında yeni ve kayıtlı menü masaları bu yapılandırmayı kullanır. Yapılandırılmış sağlayıcı olmadan menü masaları yerel anlatıcıyla çalışır.

## Türkçe sesli masa

Canlı masada **DM’ye yaz veya konuş** kutusunu kullan. **Son DM yanıtını dinle** son canlı anlatımı tekrar oynatır. **Darius’un hazır ses örneği** mevcut konuşmadan bağımsızdır. Diğer oyuncuyla aynı sahne için **Ortak masa** sekmesini seç. **Saldırı zarını at**, DM saldırıyı onaylayınca çıkar. [İki cihaz testi ve düzeltme](VOICE_USER_REGRESSION.md)

Chrome’da oda kodunla bağlan. **DM sesli yanıt versin** seçeneğini aç. **DM ile Türkçe konuş** modunda mikrofonu aç ve cümleni söyle. Cihaz içi Türkçe paketi yoksa tarayıcı onu kendiliğinden indirir; o sırada konuşmaya devam edebilirsin. Cümlen tamamlanınca masaya gönderilir. Uzun duraklamalı cümleleri kontrol etmek için **Türkçe ses taslağı** modunu kullan. Yazılı masa da açık kalır.

Çıkış için masa sunucusunda yerel Windows Türkçe sesi ve aynı Python ortamında `winrt-Windows.Media.SpeechSynthesis` ile `winrt-Windows.Storage.Streams` gerekir. Mikrofonu açmak veya **Sesi kes** düğmesine basmak çalan anlatımı durdurur. [Prova raporu](IMMERSION_VOICE_REPORT.md)

Yerel ses, anlatıcı ile açıkça adlandırılan Vaelthar NPC’lerine kalıcı okuma profili uygular. İsteğe bağlı Fish için mevcut güvenli yerel dosyada `FISH_AUDIO_API_KEY` ve `FISH_AUDIO_FREE_CONFIRMED=yes` kullan. Başlatma komutuna `--fish-env <yerel-dosya-yolu>` ekle. İsteğe bağlı `FISH_AUDIO_VOICE_IDS` JSON nesnesi `dm`, `guard_selma`, `companion_darius`, `opponent_bandit`, `worker_mill` ve tür anahtarlarını izinli Fish ses kimliklerine eşler. Varsayılan eşlemeler lisanslı Türkçe katalogdan gelir. Fish hata verirse yerel ses çalar. [Güncel ölçüm](IMMERSION_VOICE_PLAYTEST.md)

### İki cihazla yerel ağ provası

Her cihazın bağlandığı özel IP’yi içeren ve iki cihazın da güvendiği HTTPS sertifikası gerekir. Aynı Wi-Fi’da iki farklı oda koduyla bağlan. Mikrofona ve **DM sesli yanıt versin** seçeneğine izin ver. Sırayla konuşmayı, cümlenin ortasında araya girmeyi ve iki oyuncunun aynı anda konuşmayı denemesini karşılaştır. Mikrofon sesi cihazda kalır. Oyuncuların birbirine doğrudan ham ses aktarımı bu dilimin dışında. [Mikrofon ve HTTPS gereksinimi](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)

```powershell
python -B room_app.py --cloud-dm gemini --adventure --lan-ip <özel-ip> --tls-cert <sertifika.pem> --tls-key <anahtar.pem>
```

### Arkadaş başka evdeyse

Oyun internete açılmaz; arkadaş [Tailscale](https://tailscale.com/docs/features/sharing) özel ağından gelir.

1. Oyunu açan bilgisayara Tailscale kur ve oturum aç. Yönetim sayfasında bu bilgisayarı **Share** ile arkadaşına paylaş; o da Tailscale kurup daveti kabul eder.
2. Oyunu her zamanki dosyayla başlat. Tailscale açıksa pencerede ayrıca `Uzaktaki arkadas (Tailscale): https://100.…:8765/` satırı çıkar. Windows güvenlik duvarı sorarsa izin ver.
3. Arkadaş, aynı pencerede `CA:` satırında yazan sertifikayı kendi bilgisayarına kurar (yerel ağdaki ikinci cihazla aynı adım), sonra o adrese girip oda kodunu yazar. Oyunlar bitince sertifikayı kaldırabilir. `ca-key.pem` dosyasını kimseye gönderme.

Sunucu yalnız ev ağı ve Tailscale adresini dinler. İki ayrı evden henüz denenmedi. Elle başlatırken `--remote-ip <tailscale-adresi>` eklenir.

#### Gecikme ölçümü

`tools\Start-Vaelthar-Playtest.cmd` ile açılan provada sunucu ve tarayıcı olayları tek zaman çizgisinde kalıcı `PLAYTEST_LOGS\events.jsonl` kaydına eklenir (yol başlangıçta `Log:` satırında görünür; klasör `.gitignore` içindedir). Her açılış bir oturumdur: `session-start` / `session-end` satırlarıyla ayrılır ve her satırda aynı `session` kimliği bulunur. Prova kapanınca (Ctrl+C) başlatıcı o oturumun rapor komutunu yazar. Raporu depo kökünden al:

```powershell
python -B .\tools\voice_latency_report.py                       # en yeni prova oturumu
python -B .\tools\voice_latency_report.py --list-sessions       # kayıttaki oturumlar
python -B .\tools\voice_latency_report.py --session <kimlik>    # belirli oturum (kimliğin başı yeter)
python -B .\tools\voice_latency_report.py --session <kimlik> --json
```

Rapor her zaman tek oturumu hesaplar; eski provalar ve `--check` denemeleri karışmaz (anlatı kimlikleri her açılışta sıfırlandığı için bu zorunludur). Rapor her konuşulan tur için **ilk duyulabilir DM sesi** gecikmesini (oyuncunun cümlesi bittiği an → her cihazda ses başlangıcı; hedef `<2.000 ms`) ve her söz alma için **uzaktan kesme** gecikmesini (söz alma isteği → diğer cihazda sesin durması; hedef `<300 ms`) verir. Ayrıca DM yanıt süresi, ses sentezi süresi, engellenen otomatik oynatma ve WS yeniden bağlanma sayılarını listeler. Ölçüm tarayıcının oynatma başlangıcıdır; hoparlör çıkış gecikmesini içermez. Tarayıcı olaylarında sahne bilgisi yoktur: iki sahne aynı anda sesliyse eşleşme karışabilir, bu yüzden ölçüm provasında tek sahne kullan.

#### DM tur kaydı ve oturum sonu anketi

Her DM turu `PLAYTEST_LOGS\dm_turns.jsonl` dosyasına bir satır yazar: sağlayıcı/model, süre (ms), ilk metin süresi, token, deneme sayısı, zincir yedeğine veya yerel yedeğe düşme, hata türü, prompt sürümü ve bağlama giren hafıza/karar kimlikleri. Oyuncu ve DM metni, secret ve lines/veils yazılmaz. Kapatmak için `--no-dm-turn-log`, başka yol için `--dm-turn-log <dosya>`.

Masadaki **Anket** düğmesi oturum sonu anketini açar: 7 başlık 1–5 puan (mekanik doğruluk, evren uyumu, karakter devamlılığı, seçime saygı, anlatım, tempo, hata sonrası toparlanma), "Bir sonraki oturuma gelir misin?" ve isteğe bağlı en sevilen an. Macera bitince düğmede `•` belirir. Yanıtlar `PLAYTEST_LOGS\surveys.jsonl` dosyasında kalır (prova veritabanı silinse de); oyuncular birbirinin yanıtını görmez, DM masası yalnız ortalamayı görür.

```powershell
python -B .\tools\dm_turn_report.py --since 2026-12-20      # DM turu özeti
python -B .\tools\survey_report.py --show-comments          # son çalışmanın anket özeti ve B6
```

## D&D savaş provası

DM koltuğunda, Karanlık Geçit’i aç ve **D&D kuralları** bölümünden başlangıç uzaklığını seçerek savaşı başlat. Öncü ve Yol arkadaşı iki hazır prova karakteridir. Kimin sırasında olduğu panelde görünür. Oyuncu kendi sırasında hareket, saldırı, iyileştirme veya başka bir mekanik eylemi seçip sırasını bitirebilir. Alev Oku ve Yaraları İyileştir, Yol arkadaşı karakterinde bulunur.

Yaratıcı fikirleri sohbette anlat. Bir fikrin sonucu riskliyse DM koltuğu panelden bir yetenek kontrolü önerir. Zarı ilgili oyuncu çözer. [Kapsam ve sınırlar](DND_RULES_REPORT.md)

Proje klasöründe çalıştır:

```powershell
python -m pip install -r requirements.txt
python -B room_app.py
```

[Masayı aç](http://127.0.0.1:8765/). Öncü ve Yol arkadaşı için başlangıç konsolunda iki ayrı giriş kodu bulunur. İkinci oyuncu için ayrı tarayıcı profili veya gizli pencere kullan. Yerel uygulama yeni çalıştırıldığında giriş kodları değişir. SQLite oyun kaydı aynı dosyada kalır.

Öncü Karanlık Geçit'te d20 atabilir. Sonuç iki tarayıcıda ve sayfa yenilendikten sonra görünür. Özel Görüşme yalnız Öncü'ye açılır. Bu masa yerel test içindir. Otomatik sıra ilerlemesi, gerçek ses ve AI DM bağlantısı henüz yok.

Yerel kayıt varsayılan olarak `local-room.sqlite`. Bağımsız bir deneme kaydı için `python -B room_app.py --db deneme.sqlite --port 8766`.

```powershell
python -B -m unittest discover -s tests -v
```

## Türkçe refleks denemesi

Öncü olarak **DM’ye konuş** alanına “Hedefe saldır…” yazınca akış bekler. “Saldırsam?” yazınca teyit görünür. “Yok, vazgeçtim” veya **Vazgeç** seçeneği bekleyen saldırıyı kapatır. **Saldırıyı onayla** ile sunucu yetkili tek zarı kaydeder. **Masa dışı** seçilirse girdi oyun eylemine çevrilmez. Deneme tanınan az sayıda ifadeyle çalışır ve mikrofon kaydı yapmaz.

## Mikrofonla taslak

1. **Yerel Türkçe tanıma** seçip **Mikrofonu aç**. Türkçe dil paketi, tarayıcı izin veriyorsa **DM ile Türkçe konuş** modunda mikrofon ilk açıldığında kendiliğinden iner.
2. İzin verip konuş. **Dinlemeyi bitir** son metni düzenlenebilir kutuya alır. **İptal** dinlemeyi durdurur.
3. Metni gözden geçirip **Gönder**. Çelişkili tanıma seçeneklerinde saldırıdan önce teyit gelir.

**Mikrofon denemesi** ses aygıtını açar ve sabit bir örnek cümleyle izin akışını sınar. Ses kaydı veya dışarıya ses gönderimi yapılmaz. Yerel tanıma desteklenmiyorsa yazılı giriş kullanılabilir. [Cihaz içi tanımanın gereksinimleri](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition/available_static)

## Darius ve otomatik tempo

Ortak sahnede **Darius ile konuş** veya “Şu mağaraya girsek mi?” yaz. **Diyaloğu dinle** önce anlatıcıyı, sonra Darius’u oynatır. **Sesi durdur** veya mikrofonu açmak sırayı keser. Hazır Türkçe örnek sesler masa sunucusundan yerel olarak gelir.

Ortak sahne tıkandığında “Karar veremedim” ve “Ne yapacağımı bilmiyorum” gibi üç ayrı karakter içi ifade bir çevre ipucu açar. İki oyuncu da ipucunu görür. İpucu saldırı veya hasar kaydetmez.

## Ortak masa akışı

Başlangıç konsolundaki DM kodu anlatım ve NPC repliği için ayrı oturum açar. Oyuncular **Masa akışı** alanından hamle yazar. Mesaj yalnız yetkili sahnede görünür ve SQLite'ta kalır. Metin kendi başına zar atmaz. DM'nin oyuncuya özel zar isteği sonraki dilimdir.

## DM ve arka plan

Oda çalıştırıldığında oyuncu Masa akışı alanına hamlesini yazar. Arka plan yetkili sahne geçmişini, durumu ve gerekli olasılığı toplar. Yerel DM örneği “Bu duruma göre şu an ne yapılmalı?” üzerinden karar üretir. Saldırıyı uygun bulursa oyuncuya Hamleyi çöz düğmesi açılır. Zar ve HP sunucuda kalır. Oyuncu anlatılan sonucu görür. DM koltuğu ek anlatım gönderebilir.

Bu ilk dilim ayrı Python modülü ve yerel karar örneği kullanır. Harici modele bağlanmaz. Bekleyen çözüm izni geçicidir; tamamlanan sonuç kayıtlıdır.

## Gerçek DM bağlantısı

Ücretsiz olduğu sağlayıcı konsolunda doğrulanan yerel hesapla `python -B room_app.py --cloud-dm gemini` kullanılır. Ücretsiz yedek zinciri için `--cloud-dm chain` ve `VAELTHAR_FREE_TIER=gemini,groq,openrouter` (yalnız anahtarı olan ve listede adı geçen sağlayıcı çağrılır; [zincir](API_REGISTRY.md#ücretsiz-dm-zinciri)). Anahtarı sohbet veya proje dosyasına koyma. Hesap koşulları ve test komutu [TASK-002 raporunda](TASK-002_REPORT.md).

Gerçek DM oturumunda **Masa akışı** alanına kesin hamleyi ve hedefi yaz. İzin verilen saldırıda **Hamleyi çöz** sonucu sunucudan getirir. Oyuncular senaryo hakkında kendi aralarında plan yapabilir. Metin başında **OOC** veya **Oyun dışı** kullanınca mesaj masada görünür ve DM üretimine girmez. Soru ve teklif kesin hamle yaratamaz. Karanlık Geçit'te Haydut, Darius, Selma ve değirmen işçisi ayrı saldırı hedefleridir. Hamleyi çöz düğmesi hedefi yeniden seçmez. Sunucunun o oyuncu ve hedef için açtığı izni bir kez tüketir. [Canlı regresyon sonuçları](TASK-002B_REPORT.md)

## Oturumlar arasında hafıza

Aynı SQLite dosyası ve aynı dünya/kampanya ile başka oturuma geçmek için farklı oturum kimliği kullan. Oturum kimliği sabit kalırsa aynı oturum yeniden açılır.

~~~powershell
python -B room_app.py --db local-room.sqlite --world-id vaelthar --campaign-id kullerin-mirasi --session-id oturum-02
~~~

DM oturumu POST /api/scenes/alley/memory üzerinden kesinleşmiş olayı kaydeder. JSON içinde request_key, level, kind ve content zorunludur. subjects tür/kimlik dizisidir. audience oyuncu izinlerini, known_by olayı bilen NPC kimliklerini taşır. Boş izleyici listesi yerel DM erişimidir. null izleyici, açık paylaşım anlamına gelir. null known_by yalnız gerçekten herkesçe bilinen bilgiler için seçilir. İsteğe bağlı event_key, kampanya çapında tekrarın aynı kayda dönmesini sağlar. canon_key doğrulanmış bir kanon kaydını sabitler. Kullanıcılar GET /api/scenes/alley/memory?q=harita ile kendi izinli notlarını arayabilir. DM kayıt paneli bu dilimin dışında.

Örnek kayıt

~~~json
{"request_key":"kopru-sozu","level":3,"kind":"fact","content":"Darius mavi haritayı köprüye getireceğine söz verdi.","subjects":[{"kind":"npc","id":"companion_darius"}],"audience":["onur","guest"],"known_by":["companion_darius"],"event_key":"kopru-sozu"}
~~~

[Hafıza ve erişim modeli](MEMORY_ENGINE.md)

## Karanlık Geçit mini macerası

Yerelde ücretsiz Gemini yapılandırmasıyla yeni bir prova oturumu aç.

~~~powershell
python -B room_app.py --adventure --cloud-dm gemini --campaign-id karanlik-gecit-prova --session-id dost-masasi
~~~

Öncü ve Yol arkadaşı kodlarını iki ayrı tarayıcı oturumunda kullan. Masa akışına karakterinin ne dediğini ve yaptığını doğal biçimde yaz. Riskli çevre hamlesi için ayrı zar düğmesi açılır. Eksik ama anlaşılır bir eylem oyuncu onayına gelebilir. Güvenli teyitte zar gerekmez. Aynı oturum kimliği mevcut sonucu açar. Yeni oyun için ayrı oturum veya prova kampanyası seç. Yerel oda ayrı makineler üzerinden bağlantı sunmaz.

## Doğrulanmış NPC ilişki olayı

DM koltuğu mevcut hafıza uç noktasına 3. seviye fact kaydı yollar. İsteğe bağlı relationship alanı npc_id, player_id ve change alır. change değeri trust, strain, boundary veya repair olur. Olay özetini 240 karakterle sınırla. audience alanında olayın kimlere açık olduğunu belirt. Ortak masaya yalnız tüm izleyicilere açık ilişki olayı gönderilir. Çözülen gerçek saldırı kendi kaydını otomatik oluşturur. [Doğrulama](NPC_DEPTH_REPORT.md).

## Karanlık Geçit kapandıktan sonra

Masa akışı NPC'lere neler olduğunu sormak için açık kalır. DM koltuğu dünya saatini 15 dakika ilerletebilir. Daha uzun bir yolculuk süresi için 1–120 dakika aralığında kimliği benzersiz bir POST /api/world/advance isteği kullanılabilir. Saat ilerlediğinde zamanı gelen işler sunucuda tamamlanır. Bunlar oyuncuyu eski göreve geri döndürmez. [Dünya provası](LIVING_WORLD_REPORT.md)
