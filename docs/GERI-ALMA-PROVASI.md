# Geri alma provası: v0.4.0 (HEAD) → v0.3.0 → HEAD

Tarih: 2026-12-21 13:26  ·  Sonuç: **GEÇTİ**

- ✅ 1. Eski kodla oyun verisi yazıldı: şema v1, 34 tablo (hatasız)
- ✅ 2. Yeni koda geçildi: otomatik göç, göç öncesi yedek, oyun sürdü: şema v1 → v2, göç yedeği: vaelthar-campaign-20261221-132626.sqlite
- ✅ 3. Eski kod yeni dosyayı AÇMAZ (veri bozulmasın diye): SchemaTooNew
- ✅ 4. Geri alma: göç öncesi yedek yüklendi, eski kod açtı, eski oyun verisi aynı: şema v1, güvenlik kopyası: kampanya-20261221-132626.sqlite
- ✅ 5. Yeniden ileri: yeni kod eski veriyi göç ettirdi, hiçbir eski tablo değişmedi: şema v2
- ✅ 6. Geri almadan önceki oyun (yeni + eski hamleler) güvenlik kopyasından aynen döndü: 7 satır, geri alma öncesiyle aynı

Çalıştırıldı: Linux bulut oturumu (Python 3.13), commit dalı claude/project-thread-9u2owq. Windows makinede ve gerçek kampanya dosyasıyla çalıştırılmadı.
