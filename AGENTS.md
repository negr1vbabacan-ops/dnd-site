# Vaelthar — Kalıcı Kurallar

Türkçe, ses öncelikli, 1–4 oyunculu D&D 5e 2024 AI DM oyunu; kod `PROJECT/` altındadır.

## Kesin sınırlar
- Ücretli servis, ücretli API çağrısı, otomatik ücretli yedek veya abonelik yok.
- `.env`, anahtar, `.sqlite`/`.db`, ses kaydı, `PLAYTEST_LOGS/` ve DM sırları depoya girmez (`tools/check_forbidden_files.py`).
- Zar, HP, saldırı izni, sahne kuralı ve `idempotency_key` sonucunu yalnız sunucu belirler (`game_store.py`, `rules_room.py`).
- Gizli sahne ve DM bilgisi `visible_to_players` dışına, oyuncu ekranına veya siteye sızmaz.
- `main`'e doğrudan push veya merge, force push ve başkasının dalında rebase yok.

## Çalışma
- Kod işi `feat/kamikaze-v10`'dan dallanır ve PR olarak o dala döner.
- İki iş aynı dosyayı aynı anda düzenlemez.
- Kanon ve tasarım kararını sormadan ver; yalnız riskli, geri alınamaz işte ve veritabanında sor.
- Güncel durum `CURRENT_STATE.md`'dedir; önce onu oku, iş bitince onu ve `PROJECT/CHANGELOG.md`'yi güncelle.
- Türkçe yaz; hook, background, bond, session 0, DM, clock gibi oyun terimleri İngilizce kalır.

## Mimari
- `room_app.py` HTML değil, domain komutu ve projeksiyon taşır.
- DM, STT ve TTS sağlayıcıları adaptör arkasında kalır; Charon ve yerel yedekler korunur.
- Ölçülmüş darboğaz olmadan React/TypeScript, LiveKit veya Docker'a geçilmez.
- Oyuncuya istemeden seçenek veya en iyi hamle önerilmez (D03, K36).
- Ertelenen gereksinim iptal sayılmaz (`PROJECT/REQUIREMENTS_MATRIX.md`).

## Doğrulama
- PR öncesi: `python -m pytest -q -rs`, `node --test PROJECT/tests/*.test.cjs`, `python tools/check_forbidden_files.py`.
- Test geçmesi oyuncu veya fiziksel cihaz kabulü değildir; denenmeyeni "doğrulanmadı" yaz.
