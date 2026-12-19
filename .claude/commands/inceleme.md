---
description: Yüksek riskli değişiklik için mimari değişmezlere göre bağımsız inceleme
---

Mevcut değişiklikleri (`git diff` ve gerekirse `git diff origin/feat/kamikaze-v10...HEAD`) incele. Kod yazma,
yalnız bulguları raporla.

Özellikle `AGENTS.md`'deki mimari değişmezleri kontrol et:
- **Sunucu otoriter durum:** zar, HP, saldırı izni, `idempotency_key` istemciye kaymış mı?
- **Epistemik izolasyon:** gizli sahne/DM bilgisi `visible_to_players` dışına sızıyor mu?
- **Taşıma/alan ayrımı:** `room_app.py` domain komutu yerine HTML/UI taşıyor mu?
- **Sağlayıcı adaptör sınırı:** DM/STT/TTS çağrıları adaptör dışına sızmış mı; yerel yedek
  ve Charon hattı korunuyor mu?
- **Ücretli API:** izinsiz ücretli çağrı veya otomatik ücretli yedek eklenmiş mi?
- **Depo sınırı:** DM sırrı, `.env`/anahtar, `.sqlite`/`.db`, ses kaydı veya `PLAYTEST_LOGS/` girmiş mi?
- **Ses döngüsü:** iptal, yarış durumu, sızan görev/obje URL'si, kilitlenen kontroller.

Her bulgu için: dosya:satır, sorun, somut başarısızlık senaryosu, önem (kritik/önemli/küçük).
Bulgu yoksa açıkça söyle. $ARGUMENTS
