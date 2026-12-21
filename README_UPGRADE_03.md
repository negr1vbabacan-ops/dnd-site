# Vaelthar — Gemini S+ Leap 03

Bu paket, canlı 2 cihazlı ses testi geri bildirimleri ve Stitch ekranları doğrultusunda şu 4 yeniliği tek seferde getirir:

1. **Sürekli Açık Mikrofon + Tek Tuş Mute (`PROJECT/room-mic.js`, `PROJECT/room.html`)**: `Sürekli açık mikrofon` varsayılan açık gelir; cümle bitince mikrofon kapanmaz, otomatik dinlemeye devam eder. `Sessize al` / `Sesi aç` (`#mic-mute`) tuşuyla tek tıkla susturulup açılır.
2. **Konuşma Anında Gerçek Barge-in (`PROJECT/room-mic.js`)**: Sürekli açık modda `Mikrofonu aç` tuşuna basınca DM susmaz; yalnızca oyuncu gerçekten konuşmaya başladığında (`onspeechstart` veya canlı konuşma algılandığında) `room-mic-floor` tetiklenir ve DM sözünü keser.
3. **Otomatik DM Sesi & Canlı Altyazı (`PROJECT/room.html`, `PROJECT/room.css`)**: `DM sesli yanıt versin` kutucuğu varsayılan işaretli gelir; konuşurken algılanan metin `#mic-preview` alanında `Sen: ...` etiketiyle canlı görünür.
4. **Stitch 3D Kristal D20 & Çift Zar (`PROJECT/room-dice.js`, `PROJECT/room_app.py`)**: Stitch'ten alınan 3D poligon `<canvas>` zar tepsisi (`d4`–`d100`, `Normal / Avantaj / Dezavantaj`) eklendi ve `/room-dice.js` olarak sunuldu.
