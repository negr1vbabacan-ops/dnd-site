# Sürüm notları

`feat/kamikaze-v10` üzerindeki sürümler. Etiket `vMAJOR.MINOR.PATCH`; **etiket her zaman
`feat/kamikaze-v10` içindeki bir commite** konur, `main`'e değil. Yeni sürüm: şablonu kopyala,
en üste ekle, sonra `git tag vX.Y.Z <commit> && git push origin vX.Y.Z`.

Her sürüm oynanan oyuna şu damgaları bırakır (`PROJECT/versions.py`): `ruleset_version`,
`world_version`, `prompt_version`. Kampanya veritabanında `campaign_version_stamps`, DM tur
kaydında (`PLAYTEST_LOGS/dm_turns.jsonl`) her satırda görünür. Şema sürümü `PRAGMA user_version`.
Geri alma: [GERI-ALMA.md](GERI-ALMA.md).

## Şablon

```
## vX.Y.Z · YYYY-AA-GG
**Etiket commit:** <kısa sha> · **Şema:** vN · **ruleset:** … · **world:** … · **prompt:** …
(`python tools/rollback.py status` bu üç değeri yazar)

**Dahil PR'lar:** #a, #b …
**Göçler:** yok | şema vN → vM (ne ekler, geri alınabilir mi)
**Prompt/model değişiklikleri:** yok | …
**Bilinen sorunlar:** …
**Geri alma planı:** `python tools/rollback.py rehearse --old vX.Y-1 --new vX.Y.Z` sonucu + özel not
**QA sonucu:** pytest / node --test / e2e / geri alma provası; fiziksel kabul: yapıldı | yapılmadı
```

---

## v0.4.0 · 2026-12-21
**Şema:** v2 · **ruleset:** `srd5.2.1-e7519f9bfe` · **world:** `1328KS-7c3a135a89c8` · **prompt:** `798b6c842d69`
(değerler kod/pack değişince değişir; güncelini `python tools/rollback.py status` verir)

**Dahil:** sürüm damgası (ruleset/world/prompt) DM tur kaydında ve kampanya verisinde; tek komutlu geri alma aracı ve provası; bu belge.
**Göçler:** şema v1 → v2: yalnız yeni `campaign_version_stamps` tablosu eklenir, mevcut veriye dokunmaz. Göç öncesi `goc-yedekleri/` altına otomatik yedek alınır. Eski (v0.3.0) kod v2 dosyayı açmaz; geri alma `docs/GERI-ALMA.md`'deki yoldan.
**Prompt/model:** yok.
**Bilinen sorunlar:** aşağıdaki v0.3.0 listesi geçerli; gerçek arkadaş oturumu hâlâ yapılmadı.
**Geri alma planı:** prova GEÇTİ (v0.3.0 ↔ v0.4.0, bkz. `docs/GERI-ALMA-PROVASI.md`).
**QA:** pytest ve node CI'da; gerçek tarayıcı/mikrofon doğrulaması bu sürümde yapılmadı (değişiklik sunucu/veri katmanında).

## v0.3.0 · 2026-12-21 (commit `af442be`, PR #67)
**Dahil PR'lar:** #51–#67: karakter sihirbazı tutarlılığı (#51), sinematik/3B zar (#52, #58), DM sesi oynat/duraklat (#53), oyuncu niyetinden otomatik zar (#54, #59), masa düzeltmeleri (#55), başlatıcı ve tek tık güncelle (#56, #61, #62), DM başvuru paneli SRD 5.2.1 (#57), otomatik uçtan uca oyun testi (#60, #63), Türkçe STT ve söz kesme (#64), DM uydurma sayı/olay/isim denetimi + canonical world pack (#65), tek oyuncu masayı açabilir (#66), asset lisans kaydı (#67).
**Göçler:** yok (şema v1).
**Prompt/model:** DM çıktı denetimi ve yeniden üretme (#65); DM'e masa dışı/OOC ve zar mantığı kuralları (#59); Whisper prompt sözlüğü (#64).
**Bilinen sorunlar:** gerçek mikrofon, gerçek DM ve gerçek tarayıcıda uçtan uca doğrulama sürekli yapılmıyor; Türkçe STT bozuk yazınca niyet kayabiliyor; DM tekrar eden hava cümleleri; canavar verisi SRD'den tam doğrulanmadı.
**Geri alma planı:** kodu v0.2.0'a döndürmek veriyi değiştirmez (şema v1 ikisinde de).
**QA:** CI yeşil (pytest, node, e2e hızlı mod, yasak dosya). Fiziksel cihaz kabulü yok.

## v0.2.0 · 2026-12-20 (commit `69c282e`, PR #50)
**Dahil PR'lar:** #30–#50: kampanya şema sürümü ve göç zinciri (#37), karakter sihirbazı ve serbest bond (#33), hazır karakterler (#35), Charon DM sesi (#36), NPC başına ses (#50), görsel sahneler ve wiki (#38, #40–#42, #49), arayüz sadeleştirme ve söz kesme (#43, #44, #46–#48).
**Göçler:** şema v1 tabanı (`user_version` eklendi, #37).
**Prompt/model:** Gemini TTS Charon, NPC sesleri.
**Bilinen sorunlar:** v0.3.0 ile aynı sınıf.
**QA:** CI yeşil.

## v0.1.0 · 2026-12-19 (commit `96dff62`, PR #29)
**Dahil PR'lar:** #1–#29: ilk oturum öncesi taban: playtest ölçümü (#1), Gemini yeniden deneme (#2), kanon 1328 KS (#3), karakter geçmişi ve karar hafızası (#4), lobi ve 4 koltuk (#6, #7), SRD 5.2.1 karakter yaratma (#14), DM ekranı ve clock (#15), ücretsiz DM zinciri (#25), Kor Işığı görsel dili (#26, #27), oturum arası (#23, #28), DM tur kaydı, prompt injection savunması, anket (#29).
**Göçler:** yok (şema sürümü yok).
**Prompt/model:** Gemini → Groq → OpenRouter :free zinciri; prompt injection kuralı.
**Bilinen sorunlar:** şema sürümü yok; oyuncu verisi göçü korumasız.
**QA:** CI kuruldu (#5, #11).
