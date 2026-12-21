# Geri alma

Tek araç: `python tools/rollback.py` (yalnız stdlib + depo kodu; Windows ve Linux). Hiçbir komut
silme ya da `git reset --hard` yapmaz; geri alınan şeyin önceki hâli yanına saklanır.
**Kural:** geri almadan önce oyunu/sunucuyu kapat (`Vaelthar-Guncelle-Baslat` menüsünden Q).

Önce neyin çalıştığına bak:

```
cd /d "C:\Users\negr1\Documents\ChatGPT\vaelthar-prova"
python tools\rollback.py status
```
(`code_schema`, `ruleset_version`, `world_version`, `prompt_version`, git etiketi.)

## 1) Kod
Önceki etiketi **ayrı, boş bir klasöre** çıkarır; çalışan klasöre ve dallara dokunmaz.
```
python tools\rollback.py code --ref v0.3.0 --dir C:\Vaelthar\v0.3.0
```
Oyunu o klasörden başlat. Veritabanı şeması yeni koddan geldiyse önce (2)'yi yap, yoksa eski kod dosyayı `SchemaTooNew` ile reddeder (bilerek: veriyi bozmasın).

## 2) Veritabanı (kampanya .sqlite)
Her göçten önce `goc-yedekleri/` altına doğrulanmış yedek alınır (`schema.migrate`). Planı gör, sonra uygula:
```
python tools\rollback.py db --db C:\yol\kampanya.sqlite
python tools\rollback.py db --db C:\yol\kampanya.sqlite --apply
```
`--backup DOSYA` vermezsen en yeni göç öncesi yedek kullanılır (`tools/backup.py` / `db_backup.py` yedeği de verilebilir). `--apply` önce mevcut dosyanın doğrulanmış kopyasını `geri-alma-oncesi/` altına koyar: **geri almadan sonra oynanan hamleler kaybolmaz**, ileri almak için o kopyayı geri yükle:
```
python tools\rollback.py db --db C:\yol\kampanya.sqlite --backup C:\yol\geri-alma-oncesi\kampanya-ZAMAN.sqlite --apply
```
Yedek eski şemadaysa yeni kod açarken kendi göçünü çalıştırır (yine önce yedek alır).

## 3) World pack (kanon)
```
python tools\rollback.py world --ref v0.3.0            # yalnız ne değişeceğini gösterir
python tools\rollback.py world --ref v0.3.0 --apply    # PROJECT/WORLDS/vaelthar ve v4_world_lore.py'yi o etikete getirir
```
Sonra `python tools\build_world_pack.py` ile paketi doğrula; `world_version` değişir ve kayıtta görünür. Değişiklik çalışma ağacında kalır: `git diff` ile bak, commit etmek sana kalır.

## 4) Prompt
```
python tools\rollback.py prompt --ref v0.3.0 [--apply]   # PROJECT/ollama_dm.py (RULES, INJECTION_RULE)
```
`prompt_version` özeti değişir; hangi turun hangi promptla üretildiği `dm_turns.jsonl`'dan okunur.

## Hangi sürümle oynandı?
- Tur: `PLAYTEST_LOGS/dm_turns.jsonl` → `ruleset_version`, `world_version`, `prompt_version`.
- Kampanya: tablo `campaign_version_stamps` (`GameStore.version_stamps(scene)`).

## Prova
`python tools\rollback.py rehearse --old v0.3.0 --new HEAD` geçici klasörde tüm yolu dener: eski kodla oyna → yeni koda geç (göç) → eski kod yeni dosyayı reddeder → geri al → eski veri aynı → tekrar ileri → geri almadan önceki oyun aynen döner. Sonuç: [GERI-ALMA-PROVASI.md](GERI-ALMA-PROVASI.md). Her yeni şema göçü eklendiğinde ve her sürüm etiketinden önce yeniden çalıştır (`--report DOSYA.md` ile kaydedilir).

## Sınırlar
- Şema göçleri tek yönlüdür (aşağı göç yok); geri alma = göç öncesi yedeğe dönmektir.
- Gerçek oyun verisi üzerinde ilk provayı arkadaş oturumundan önce kendi kopyanla yap (`db` komutu plan modunda güvenli).
- `tools/backup.py` yalnız Windows'ta çalışır; bu araç çalışmaz.
