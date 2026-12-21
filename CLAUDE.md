# Vaelthar — Claude Talimatları

Kalıcı kurallar `AGENTS.md` içindedir; aynen geçerlidir:

@AGENTS.md

## Claude'a özgü notlar

### Rol
Claude bu projede **birincil geliştirici ve teknik lider**dir (19.12.2026 itibarıyla): kod
uygulama, kod inceleme, test, ölçüm/teşhis araçları ve belge tutarlılığı. Antigravity artık
kullanılmıyor. Tek aktif görev kuralı geçerlidir: aynı anda başka bir Claude oturumu aynı
dosyaları düzenliyorsa eşzamanlı düzenleme yapma.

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

### Proje kuralları (kullanıcının kalıcı kuralları)
- **Dal:** Kod işi `feat/kamikaze-v10`'dan dallanır; değişiklik o dala **PR** olarak gelir.
  `main`'e doğrudan push veya merge yok. Force push ve başkasının dalında rebase yok.
- **Dil:** Türkçe yaz; yerleşik D&D/oyun terimleri İngilizce kalır (hook, background, bond,
  session 0, DM, clock vb.; "kanca" değil "hook").
- **DM sırları:** Oyuncuya açık sayfalara, siteye veya bu public depoya girmez
  (`PROJECT/private/` bilerek yok; `tools/check_forbidden_files.py` denetler).
- **Commit edilmez:** `.env`, gerçek API anahtarı, `.sqlite`/`.db`, ses kayıtları,
  `PLAYTEST_LOGS/`.

### Komutlar (Linux/bulut oturumu)
Depo kökünden; CI'daki üç zorunlu kontrolle (`.github/workflows/tests.yml`) aynıdır:

```bash
python -m pytest -q -rs                      # Python (pytest): PROJECT/tests + tools (pytest.ini)
node --test PROJECT/tests/*.test.cjs         # JS (node --test)
python3 tools/check_forbidden_files.py       # Yasak dosya kontrolü
```

CI dış ağı `VAELTHAR_BLOCK_NETWORK=1` ile kapatır; yerelde de aynısını kullan.
Bağımlılıklar: `pip install -r PROJECT/requirements.txt pytest` (winrt yalnız Windows'ta kurulur;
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
