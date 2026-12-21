# Otomatik uçtan uca oyun testi

Tek komut, gerçek Chromium, iki sanal oyuncu. Kod: `tools/e2e_play.py` (testi: `tools/test_e2e_play.py`).

## Nasıl çalıştırılır

```bat
cd /d "C:\Users\negr1\Documents\ChatGPT\vaelthar-temiz"
tools\Vaelthar-Oyun-Testi.cmd
```

Çift tıklayınca hızlı mod koşar ve raporu açar. Elle: `python tools/e2e_play.py [--only dice,layout] [--headed]`.
İlk seferde `pip install -r tools/requirements-e2e.txt` ve `python -m playwright install chromium` gerekir (`.cmd` bunu kendisi yapar).
Rapor: `PLAYTEST_LOGS/e2e/<zaman>-<mod>/report.html` (+ `.md`, `.json`, `shots/`). Bu klasör commit edilmez.

## İki mod

| | Hızlı (varsayılan) | Yavaş (`--live`) |
|---|---|---|
| DM | `eval_scenarios` kayıtlı yanıtları / sabit cümleler | gerçek ücretsiz sağlayıcı zinciri |
| TTS, STT | sahte (sunucu tarafı taklit; mikrofon ses hattı gerçek) | TTS/STT yine sahte (kota korunur) |
| Ne zaman | her değişiklikten sonra, CI'da | yalnız elle; kota harcar |
| Sağlayıcı yoksa | gerekmez | adımlar "ölçülemedi" diye raporlanır |

## Senaryolar (hızlı)

lobby · yazılı tur (iki ekranda aynı anlatı, DM sırrı sızıntısı, tekrar) · zar (Insight, fırlat, sonuç, kapanış) ·
OOC ve "şamar attım" · DM sesi oynat/duraklat/devam/tekrar/sessiz · metin atlama (Space/Esc) ·
sesli girdi (temiz, bozuk STT yazımı, "insayt zarı") · söz kesme (ms ölçümü) · ekran sığma (6 çözünürlük, öncelik PC) · sekme ikonu, kırık görsel/yazı tipi · soak (`--soak-turns N`, varsayılan 30: gecikme kayması, tarayıcı/sunucu bellek ve DOM büyümesi, yenileyince masanın geri gelmesi) · konsol/HTTP hataları.

## Öncelik (kullanıcı kararı, 21.12.2026)

Önce PC'de oynanış. Telefon yalnız oturumu başlatıp hazır olmalı; mobil optimizasyon ve 390 px bulguları "en son". Zar, söz kesme ve DM sesi için gecikme/his iyileştirmesinde internetteki örneklerden (sesli sohbet ürünlerinin söz kesme ve gecikme ayarları) yararlanılacak.

## Ölçemedikleri (kullanıcı oynayarak bakacak)

Rapor her seferinde listeler: gerçek ses kalitesi, gerçek Türkçe STT, DM anlatı kalitesi ve hissi, gerçek iki cihaz/telefon,
zar/atmosfer zevki, söz kesmenin kulakla gecikmesi, uzun oturum dayanıklılığı.

## Puan kartı

Kategori başına ölçülen adımların geçme oranı (uyarı yarım puan; ölçülemedi paydaya girmez, puan uydurulmaz).
Öznel not yok.

---

# Faz 2 — Sistemin siteyi kendisi değerlendirip düzeltmesi (21.12.2026'dan itibaren çalışıyor)

Karar kodu `tools/e2e_loop.py` içindedir (testi `tools/test_e2e_loop.py`); düzeltmeyi Claude yapar, betik yalnız ölçer ve **dur/devam kararını kodla verir**.

```bat
cd /d "C:\Users\negr1\Documents\ChatGPT\vaelthar-temiz"
.venv\Scripts\python tools\e2e_loop.py start
.venv\Scripts\python tools\e2e_loop.py round --label "ne düzeltildi"
.venv\Scripts\python tools\e2e_loop.py status
```

Çıkış kodları: 0 devam · 3 gerileme (tur kabul edilmez, geri al) · 4 tur sınırı (5) · 5 hedef (kullanıcıya "oynayıp bak") · 6 iki tur iyileşme yok.
Kullanıcı izni (21.12.2026): Claude bu komutları ve PR birleştirmeyi kendisi yapabilir; her tur ayrı PR, CI yeşil olmadan birleştirme yok.

Amaç: "kalite çok yükselene kadar bul, düzelt, tekrarla" döngüsü. Önce neler gerektiği:

## 1. Ölçülebilir puan kartı (genişletme)

Faz 1'in kategorilerine eklenecekler (hepsi otomatik, nesnel):

- **Sığma:** 6 çözünürlük × 3 ekran (lobby, masa, karakter oluşturma): yatay taşma yok, kritik düğmeler görünür alanda, dokunma hedefi ≥ 44 px (mobil).
- **Gecikme:** DM yanıtı p50/p95, ses başlama süresi, söz kesme ms, sayfa yükleme (LCP) bütçeleri.
- **Zar/ses akışı:** her zar türü, kritik başarı/başarısızlık, ses sırası, kesme ve devam.
- **DM tekrar oranı:** aynı oturumda n-gram/Jaccard tekrar; `eval_adapter.check_dm_style` (slop kalıpları, seçenek listesi, "Ne yaparsınız?" kuyruğu).
- **Kural tutarlılığı:** `eval_scenarios` (DM-001..) + kural motoru oracle'ları (zar sonucu DC'ye uyuyor mu, HP/ saldırı izni sunucuda mı).
- **Görsel kontrol:** ekran görüntüsü piksel-regresyonu (onaylı referanslara karşı fark yüzdesi), kontrast (axe/WCAG AA), metin kırpılması, kırık görsel/font.
- **Sızıntı:** DM sırrı sözlüğü + gizli sahne izolasyonu.

## 2. Puanlama kuralları (kendini şişirmeyi önleme)

1. Puan yalnız **nesnel ölçümden** gelir (geçti/kaldı, ms, oran, piksel farkı). Modelin "bence güzel" yargısı puana girmez.
2. LLM yargıcı kullanılırsa yalnız **tavsiye**: ayrı bir "yargıç" çağrısı, sabit rubrik, kullanıcının daha önce verdiği notlardan oluşan **çıpa örnekleri**; sonucu tek başına puan artıramaz.
3. **Kullanıcı geri bildirimi çıpadır:** kullanıcı oynayıp not verince (örn. "ses kötü", "bu ekran sıkışık") bu kayıt kalıcı bir referans ölçüte dönüşür; otomatik puan yüksek ama kullanıcı notu düşükse **kullanıcı notu kazanır** ve ilgili ölçüt eksik sayılır.
4. Kanıt zorunlu: her puan bir ekran görüntüsü/log satırına bağlı; kanıtsız puan yok.
5. Eşikler önceden yazılır (`docs/`), döngü sırasında **eşik düşürülemez**; testi silmek/atlamak puan artırmaz (kaldıyı gizleyen değişiklik regresyon sayılır).

## 3. Düzeltme döngüsünün güvenlik sınırları

- Her tur **ayrı dal ve ayrı PR** (`feat/kamikaze-v10`'a); PR zinciri yok, `main`'e dokunulmaz.
- Birleştirme yalnız **CI yeşil** (pytest, node, yasak dosya, e2e) ve puan **gerilemediyse**.
- **Gerilemede dur:** herhangi kategori önceki turdan > 3 puan düşerse tur geri alınır, döngü durur, rapor yazılır.
- **Tur sınırı:** en çok 5 tur / oturum; her tur en çok 1 kategori ve küçük diff (≤ ~300 satır).
- Yasaklar: gizli dosya, `.env`, anahtar, `.sqlite/.db`, ses kaydı commit'i yok; DM sırrı sitede yok; ürün/kanon kararı gerektiren değişiklik otomatik yapılmaz, kullanıcı listesine düşer.
- Her tur sonunda kısa eleştiri (acil/sonra) ve "Elle yapman gereken".

## 4. Kota ve bütçe planı

- Her turda **hızlı mod** (kotasız). Canlı DM yalnız elle ya da günde en çok 1 kez, ≤ 3 tur.
- Canlı koşuda sağlayıcı kotası bitmişse "ölçülemedi" (puan düşürmez, puan da vermez).
- Ücretli API yok. LLM yargıç/ düzeltme işi zaten kullanıcının Claude oturum kotasında; tur başına ~1 oturum.
- CI süresi bütçesi: e2e işi ≤ 10 dk.

## 5. Durma koşulu

Şunlardan biri: (a) tüm kategoriler hedef eşikte (öneri: ≥ 90) **ve** son kullanıcı oynayış notu olumlu; (b) 2 tur üst üste iyileşme yok; (c) tur sınırı doldu; (d) gerileme; (e) ürün kararı gerekti. Sonra rapor + kullanıcıya "oynayıp bak" çağrısı.

## 6. Faz 2 için gerekenler (sırayla)

1. Faz 1'in CI'da kararlı çalışması (birkaç gün, flake oranı < %2).
2. Görsel regresyon referansları + onay akışı (kullanıcı onaylı ilk referans).
3. Kural/oracle ve DM tekrar metriklerinin puan kartına bağlanması.
4. Kullanıcı geri bildirimi kayıt biçimi (`PLAYTEST_LOGS` dışında, anonim özet repoya).
5. Döngü yöneticisi betiği: tur sayacı, regresyon karşılaştırma, otomatik PR açma/durdurma.
6. Kullanıcıdan: hedef eşik değerleri ve "bu ekran/ses benim için kabul" örnek notları.
