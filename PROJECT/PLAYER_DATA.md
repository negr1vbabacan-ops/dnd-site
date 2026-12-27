# Oyuncu verisini dışa aktarma ve silme

Kod: `PROJECT/player_data.py`, rotalar `room_app.py` ("Oyuncu verisi" bölümü), arayüz `room-data.js`
(lobi ve masadaki **Verilerim** düğmesi). Testler: `tests/test_player_data.py`,
`tests/room-data.test.cjs`, e2e senaryosu `tools/e2e_play.py --only data`.

## Ne yapılabilir

| Kim | İşlem | Rota |
| --- | --- | --- |
| Her oyuncu | Kendi verisini JSON / Markdown indir | `GET /api/me/export?format=json\|md` |
| Her oyuncu | Kendi verisini sil (onay: `SİL`) | `POST /api/me/delete` |
| Masa sahibi (`onur`) | Kampanyayı indir (kendi görebildiği kadarı) | `GET /api/campaign/export` |
| Masa sahibi | Kampanyayı ve odayı sil (onay: `KAMPANYAYI SİL`) | `POST /api/campaign/delete` |

DM koltuğu bu rotaları kullanamaz (403). Silme `X-Vaelthar-Seat` başlığı ve aynı-origin ister.
Onay sözcüğü Türkçe İ/ı farkından etkilenmez (`sil`, `SIL`, `SİL` geçerli).

## Kapsam

**Oyuncu dışa aktarımı:** karakter kâğıdı ve atılan ability zarları, v4 karakter kartı, hook / secret /
NPC bond / story / traits, kişisel saat (ayrıntısız), bond'lar, kendi verdiği kararlar, oturum arası
seçimler, kendi mesajları, yalnız kendisine görünen hafıza, Session 0 lines/veils notları,
`PLAYTEST_LOGS/surveys.jsonl` anket satırları, `PLAYTEST_LOGS/transcript.jsonl` oturum kaydındaki kendi sözleri (mikrofonla söylenende tanıma motorlarının duyduğu metin de; ses kaydı yoktur), zarları ve karakterini yazarken kaydettikleri (secret metni hariç). Masadaki **Oturum kaydı** penceresinden yalnız bu kayıt da silinebilir.

**Hiçbir dışa aktarıma girmez:** DM'e özel kararlar, DM'in kişisel saat ayrıntısı, başka koltukların
hook/secret/lines/veils'i ve özel hafızası (testler tohumlanmış sırlarla sınar).

**Kapsam dışı (bilinçli):** `PLAYTEST_LOGS/dm_turns.jsonl` oyuncu metni, koltuk kimliği ya da ad taşımaz
(yalnız model, süre, token), bu yüzden bir oyuncuya bağlanamaz.

## Silme davranışı

1. Dosya tabanlı veritabanında önce `db_backup.yedek_al` ile doğrulanmış yedek alınır
   (`VAELTHAR_BACKUP_DIR`, varsayılan `~/Vaelthar-Backups/campaign`). Yedek alınamazsa 503 ve hiçbir şey silinmez.
2. Savaş sürerken silme reddedilir (409).
3. **Oyuncu silme:** karakter kâğıdı, hook/secret/bond/lines/veils, oturum arası ve saat kayıtları,
   v4 kart ve ekonomi günlüğü, yalnız ona görünen hafıza, anket satırları, oturum kaydındaki sözleri silinir; mesaj metinleri
   "[Oyuncu bu mesajı sildi]" olur. **Karar defteri ortak hikâye olduğu için silinmez**: kimlik emekli
   takma ada (`koltuk.rN`, ad saklanmaz) taşınır. Tam silme için masa sahibi kampanyayı siler.
4. **Kampanya silme:** kampanyanın bütün satırları, oda kimlikleri (kod geçersiz olur), lobi ve oda
   anketleri tek işlemde silinir; sonunda kampanya kimliği taşıyan tablo kalmadığı doğrulanır, kalırsa
   işlem geri sarılır. Bağlı WebSocket istemcileri ana menüye döner. Sabit (CLI) masada bu ekrandan
   kampanya silinmez (veritabanı dosyası sahibindedir).

## Bilinen sınırlar

- Yedek dosyaları silinen veriyi içerir (geri alma yolu). Kalıcı silme için yedek klasörünü sunucu
  sahibi elle temizler; otomatik yedek döndürme son 7 kopyayı tutar.
- Karar özetlerindeki serbest metin karakter adını içerebilir (takma ad yalnız kimliği değiştirir).
- Hafıza kayıtlarından yalnız "yalnızca bu koltuğa görünen" olanlar silinir; ortak kayıtlar masanındır.
