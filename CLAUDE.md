# Vaelthar — Claude Talimatları

Kalıcı kurallar `AGENTS.md` içindedir; aynen geçerlidir:

@AGENTS.md

## Claude'a özgü notlar

### Rol
Claude bu projede **yardımcı ajan**dır: kod inceleme, test yazma, ölçüm/teşhis araçları ve
belge tutarlılığı. Birincil uygulama ajanı (Antigravity) başka bir görev üzerinde çalışırken
aynı dosyaları eşzamanlı düzenleme. Tek aktif görev kuralı Claude için de geçerlidir.

### Oturum başlangıcı
`AGENTS.md`'deki "Yalnız 3 Dosya" kuralını uygula: `AGENTS.md`, `CURRENT_STATE.md`,
`PROJECT/NEXT_TASK.md`. Hızlı özet için `/durum` komutunu kullan.

### Bu depoda OLMAYAN yollar
`AGENTS.md` bazı yerel (depo dışı) yollara işaret eder: `DOCS_ARCHIVE/`, `ACCIO_WORKSPACE/`,
`SOURCE_INDEX.md`, `BACKUPS/`, `DATA/`, `work/`. Bunlar public depoda **yoktur**; arama, onları
uydurma ya da yeniden oluşturma. Tam liste: `DEPO_KAPSAMI.md`.

Adı geçen skill'ler (`ponytail`, `karpathy-guidelines`, `context-engineering`, `caveman`)
bu depoda tanımlı değildir; yüklü değilse yokmuş gibi davran ve kurallardaki niyeti uygula
(sade kod, küçük değişiklik, bağlamı dar tut).

### Komutlar (Linux/bulut oturumu)
Testler `PROJECT/` dizininden çalışır:

```bash
cd PROJECT && python -B -m unittest discover -s tests
cd PROJECT && node --test tests/room-voice.test.cjs
```

Bağımlılıklar: `pip install -r PROJECT/requirements.txt` (winrt yalnız Windows'ta kurulur;
yerel Türkçe TTS Linux'ta çalışmaz, testler buna bağlı değildir).

### Yedekleme kuralı
`tools/backup.py` `msvcrt` kullanır ve **yalnız Windows'ta** çalışır. Bulut/Linux oturumunda
yedeği çalıştırmaya çalışma; görev raporunda "yedek: Windows makinede çalıştırılmalı" yaz.

### Doğrulama dürüstlüğü
- Birim testi geçmesi fiziksel cihaz veya oyuncu kabulü sayılmaz (`AGENTS.md`).
- Bulut oturumunda mikrofon, hoparlör, LAN HTTPS veya iki cihaz yoktur: bu kabulleri
  "doğrulanmadı" olarak raporla.
- Ücretli API çağrısı yapma; `.env` veya anahtar isteme/yazma.

### Görev bitişi
`/gorev-bitir` komutunu kullan: testler → `CURRENT_STATE.md` güncelle → `CHANGELOG.md`
girdisi → kısa Türkçe rapor. Sonraki görevi otomatik başlatma.
