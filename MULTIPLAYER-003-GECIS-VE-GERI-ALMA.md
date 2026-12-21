# VAELTHAR-MULTIPLAYER-003 — Veri geçişi ve geri alma

Bu belge, 2 oyunculu doğrulanmış oda yapısının 2–4 koltuğa genişletilmesinin
**veri tarafını** anlatır: ne değişiyor, eski veri ne oluyor, nasıl geri dönülür.
Canlı kullanıcı verisine bu görevde dokunulmadı; tüm testler geçici SQLite
dosyalarında çalıştı.

## 1. Şema değişikliği (tek ve katmanlı)

Tek yeni tablo, hiçbir mevcut tablo/kolon değişmiyor veya silinmiyor:

```sql
CREATE TABLE IF NOT EXISTS local_room_seats (
    room_id   TEXT NOT NULL,
    seat      TEXT NOT NULL,
    code_hash TEXT NOT NULL UNIQUE,
    PRIMARY KEY (room_id, seat)
);
```

* `local_rooms` tablosu **aynen kalıyor** (`id, host_hash, guest_hash`). Eski
  odalar buradan okunmaya devam eder.
* `scenes.visible_to` (JSON dizi) yalnızca **genişletilir**; hiçbir satır
  silinmez, hiçbir koltuk çıkarılmaz (`GameStore.extend_scene_audience`).
* `scenes.active_player` üç-dört koltuklu masalarda `"*"` olur: sıra sabit bir
  koltukta değil, karşılaşmanın inisiyatifindedir. İki koltuklu masada değer
  `"onur"` kalır — mevcut davranış birebir korunur.
* Başka hiçbir tablo (`table_messages`, `rules_characters`, `mutations`,
  `adventure_runs`, bellek tabloları, `world_*`) değişmiyor. Mesajlar,
  karakterler ve zar kayıtları aynı `scope` altında duruyor.

Kod tarafında yeni modül: `PROJECT/seats.py` (koltuk listesi, etiketler,
sahne izleyici kitlesi, masa geneli sıra işareti).

## 2. Eski (2 koltuklu) oda ne olur?

Değişmeden çalışır:

| Durum | Davranış |
| --- | --- |
| Kodu olan eski oda (menüden açılmış) | `local_rooms` satırı bulunur, `host/guest` koltukları döner; oda 2 koltuklu kalır. |
| Eski oda kodu (host/guest) | Bugünkü değerle **aynı** (`digest("guest:" + host)[:24]`). Kullanıcı yeni bir kod öğrenmez. |
| Eski odanın `visible_to` değeri | Dokunulmaz. `extend_scene_audience` yalnızca yeni koltuk ekler, o da yalnızca oda gerçekten genişletilirse. |
| Eski odanın mesajları/karakterleri | Aynı `scope` anahtarı; kayıp yok. |
| İki koltuklu yeni oda | Varsayılan genişlik 2. Menüde "2 oyunculu" seçili gelir; alanlar, yetkiler, testler aynı. |

Dört koltuklu masa **yalnızca** açılışta `seats=3` veya `seats=4` seçilirse
oluşur. Böylece 2 → 4 geçişi bilinçli bir karar olur, sessiz bir davranış
değişikliği değil.

## 3. 2 → 4 genişletme (güvenli geçiş)

Bir odayı sonradan genişletmek gerekirse sıra şu:

1. **Yedek al** (ücretli sağlayıcı yok, yerel dosya kopyası yeterli):
   `python tools/backup.py` veya `cp -a DATA/local-room.sqlite{,.bak-$(date +%F)}`
   SQLite WAL modunda olduğu için dosyayı **kopyalamadan önce** sunucuyu durdur.
2. **Koltuk satırlarını ekle** (yalnızca yeni koltuklar; kod hash'leri host
   kodundan türetilir, düz metin saklanmaz):

   ```sql
   INSERT OR IGNORE INTO local_room_seats(room_id, seat, code_hash) VALUES
     ('<room_id>', 'p3', '<sha256 of seat_code(host_code, "p3")>'),
     ('<room_id>', 'p4', '<sha256 of seat_code(host_code, "p4")>');
   ```

   Pratik yol: oda koduyla `?menu=join` yerine, host kodu elindeyken yeni bir
   masa açmak; eski oda olduğu gibi kalır. Genişletme gerekiyorsa yukarıdaki iki
   satır yeterlidir — kod türetmek için `python -c "from local_rooms import
   seat_code; print(seat_code(input(), 'p3'))"`.
3. **Sahne kitlesini genişlet** — uygulama ilk açılışta kendisi yapar:
   `create_app` yeni koltukları görünce `extend_scene_audience` çağırır; bu
   yalnızca ekler. Özel sahne (`secret`) **genişlemez**, sahibi host olarak kalır.
4. **Doğrula:** `python -m pytest tests/test_multiplayer.py -q` — özellikle
   `test_a_two_seat_room_widens_to_four_without_losing_rows`.

## 4. Geri alma

Her adım tek başına geri alınabilir; hiçbiri veri silmez.

1. **Kod:** `git revert <commit>` veya baseline'a dön:
   `git checkout <baseline-sha> -- PROJECT` — paket baseline'ı
   `baseline: VAELTHAR-GENSPARK-GUNCEL as uploaded` commit'idir.
2. **Şema:** yeni tablo kullanılmıyorsa bırakılabilir (kod onu okumaz):
   `DROP TABLE local_room_seats;` — eski odalar `local_rooms`'tan okunmaya devam
   eder. Tabloyu bırakmak da zararsızdır (`CREATE TABLE IF NOT EXISTS`).
3. **Genişletilmiş oda:** `visible_to` eski değerine döndürülebilir, ama bu
   koltukları *daraltır*; bir koltuk oynamaya başladıysa mesajları görünmez olur.
   Bu yüzden genişletme geri alınırken yedekten dönmek daha doğrudur:
   `SELECT visible_to FROM scenes WHERE scope=...` değerini yedekten geri yaz.
4. **Tam geri dönüş:** SQLite dosyasını adım 1'deki yedekten geri kopyala
   (sunucu durdurulmuşken). Kayıp: yalnızca geri alma sonrası yazılan turlar.

## 5. Canlı veriye dokunulmadı

* Bu görevde hiçbir `DATA/*.sqlite`, `*.db`, `.env`, log veya sertifika
  okunmadı/yazılmadı; pakette zaten yoklar (bkz. `README.md` §5).
* Testler `TemporaryDirectory` içinde geçici veritabanları kullanır.
* Hiçbir `git push`, deploy veya yayın yapılmadı.

## 6. Bilinen sınırlar (dürüst notlar)

* **Özel sahne tek sahipli.** `secret` sahnesi host'a aittir. Diğer koltuklar
  bu sahneyi hiç görmez (HTTP 404, WebSocket filtresi, geçmiş filtresi). Her
  oyuncuya ayrı özel sahne **bu görevde yapılmadı**.
* **Kod = kimlik.** Koltuk kodu paylaşılabilir bir sırdır (bugünkü model gibi).
  Aynı kodu iki kişi bilirse ikisi de o koltuğa girebilir; farklı koltuklara
  geçemez. Koltuk başına cihaz parmak izi/kriptografik anahtar çifti yok.
* **Fiziksel cihaz kabulü yok.** Dört gerçek tarayıcı/cihaz ve gerçek mikrofon
  bu ortamda yok; ses döngüsü yalnızca sunucu tarafında (HTTP + WebSocket
  simülasyonu) test edildi.
