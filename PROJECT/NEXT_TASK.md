# Sıradaki Görev — Fiziksel Ses Döngüsü ve Kabul

**Aktif Hedef (`ANTIGRAVITY-005` fiziksel kabulü):**
*Uygulayıcı: Claude. Kimlik adı geçmiş kayıtlarla bağ için korunur (K92); Antigravity kullanılmıyor.*

WebSocket + cümle bazlı TTS ön-sentez + autoplay kilidi açma düzeltmeleri sonrası iki fiziksel cihazda (PC + telefon veya iki PC, geçerli LAN HTTPS + geçici SQLite + `DM sesli yanıt versin` açık) tam ses döngüsünü doğrulamak.

## Kabul Ölçütleri

1. **Otomatik ses:** Mikrofonla gönderilen Türkçe turdan sonra DM metniyle birlikte Charon sesi otomatik başlar ve arayüz kontrolleri kilitli kalmaz.
2. **İki cihaz & kesme:** İkinci cihaz sesi duyar; söz aldığında yerel ve uzak ses kesilir.
3. **Ölçüm:** Sunucu ve tarayıcı olayları ayrı toplanır; ilk duyulabilir ses ve uzaktan kesme gecikmesi ölçülür. Uzun vadeli hedefler `<2.000 ms` ses ve `<300 ms` kesmedir (erken testlerde geçici `3–5 sn` kararlı akış kabul edilebilir, ancak nihai hedef değiştirilmez). Ölçüm aracı: prova sonrası `python -B tools/voice_latency_report.py` ([kullanım](START_ROOM.md)).
4. **Kanon & tutarlılık:** Doğrudan NPC hitabı, cümle ortası düzeltme ve doğrulanmamış kanon/mekanik bilginin akışa sızmaması kontrol edilir.

## Yakın Yol Haritası Sırası

1. Fiziksel mikrofon $\rightarrow$ DM $\rightarrow$ otomatik ses doğrulaması.
2. Güvenilir yerel ve uzak söz kesme.
3. Gerçek duyulabilir ses gecikmesi ölçümü.
4. Kanıt gerektirirse WebSocket + sunucu doğrulamalı cümle bazlı TTS akışı.
5. Oyuncu arayüzünün sadeleştirilmesi.
6. İlk gerçek 20–30 dakikalık arkadaş oturumu.

*Not: Fiziksel kabul kapanmadan yeni ses motoruna (Piper/Chatterbox/Brian) veya mimari göçe geçilmez.*
