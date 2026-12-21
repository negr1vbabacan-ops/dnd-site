# Üçüncü taraf varlık ve lisans durumu

Tek kaynak: [asset-register.json](asset-register.json) (28 kayıt: font, görsel, ses, pip paketi, servis, yerel model, içerik). Kontrol: `python tools/check_asset_register.py` (CI'da "Asset lisans kaydı" işi, uyarı olarak). Yeni görsel/ses/font/paket eklenince kayıt girdisi eklenmezse kontrol uyarır.

Dışa açmadan önce ("sorunlu" listesi kapanmalı) aşağıdaki tablo boşalmalıdır.

## Sorunlu / belirsiz varlıklar

| Varlık | Lisans | Ticari | Not | Alternatif |
|---|---|---|---|---|
| Stitch V7+ ana ekran görselleri (img-04/06/09/11/13/16) | Google Stitch / Google Generative AI kullanım koşulları | belirsiz | Üretim istemi, tarih ve sürüm kaydı yok. Stitch çıktısının ticari kullanım hakkı kullanıcı koşullarına bağlı ve burada doğrulanmadı. Dışa açmadan önce koşul sayfası sürüm/tarihiyle kaydedilmeli. | Üretim aracı, istem (prompt) ve kullanım koşulunu kaydederek yeniden üret (ör. Gemini görsel üretimi, çıktı hakları Google şartlarında yazılı), ya da CC0 kaynaklardan (Wikimedia Commons CC0/PD, Openverse CC0 filtresi) seç ya da sanatçı sipariş et ve yazılı lisans al. |
| Sahne görselleri (scene-alley/hallwyn/korvath/saltholm/secret) | bilinmiyor | belirsiz | Kaynak, araç ve hak durumu hiçbir yerde yazılı değil. DEPO_KAPSAMI.md'deki 'emin değilsen dışarıda bırak' kuralı bu dosyalar için de geçerli. | Üretim aracı, istem (prompt) ve kullanım koşulunu kaydederek yeniden üret (ör. Gemini görsel üretimi, çıktı hakları Google şartlarında yazılı), ya da CC0 kaynaklardan (Wikimedia Commons CC0/PD, Openverse CC0 filtresi) seç ya da sanatçı sipariş et ve yazılı lisans al. |
| dm.wav ve darius.wav (test örnek sesleri) | bilinmiyor | belirsiz | Hangi motordan çıktığı kayıtlı değil. Windows SAPI/WinRT sesleri için yeniden dağıtım koşulları kısıtlı olabilir. Sunulmadığı sürece risk düşük, ama kayıt eksik. | Piper tr_TR Fahrettin/Fettah (CC0 model kartı) ile yeniden üretip kaynağını bu kayda yaz. |
| Stitch 3D kristal D20 referansı | Google Stitch koşulları | belirsiz | Stitch çıktısı; hak durumu görsellerle aynı belirsizlikte. | Zar geometrisini kendi koduyla yeniden yaz (standart çokyüzlü, telif konusu değil). |
| Google Gemini API (DM metni, Live, TTS 'Charon') | Gemini API Additional Terms of Service | kosullu | Çıktının ticari kullanımı genelde serbest. Ancak ÜCRETSİZ katmanda gönderilen istekler Google tarafından ürün iyileştirme için kullanılabilir: oyuncu verisi/ses içeriği dışarı açılırsa ücretli katmana geçilmeli ve gizlilik metni yazılmalı. Ücretsiz katman çocuklara/AB-İngiltere-İsviçre'de sunulan uygulamalarda kısıtlıdır. | Dışa açılmadan önce ücretli Gemini katmanı (veri eğitimde kullanılmaz) ya da yerel model. |
| Groq API (Whisper STT, yedek metin modelleri) | Groq Hizmet Şartları | kosullu | Ücretsiz katman geliştirme/kişisel kullanım hızı sınırlı; kamuya açık üründe geliştirici katmanı ve şartlar yeniden okunmalı. | Yerel faster-whisper (MIT). |
| OpenRouter ücretsiz modeller (Gemma, GLM) | OpenRouter şartları + her modelin kendi lisansı | belirsiz | Ücretsiz modellerde sağlayıcı istemleri kayda alıp eğitimde kullanabilir; model lisansları (Gemma Terms of Use, GLM) tek tek kaydedilmeli. | Ücretli OpenRouter modeli ya da kapalı bırak. |
| Fish Audio S3 Pro Free (TTS) | Fish Audio şartları (ücretsiz pencere 2026-12-31'e kadar) | belirsiz | Kodda FREE_THROUGH = 2026-12-31. Ücretsiz modelin ticari kullanım hakkı doğrulanmadı; pencere sonrası ücretli olur. Klonlanan seslerin sahibinden yazılı izin gerekir (Onur'un izni notlarda kayıtlı). | Piper (CC0 ses kartları) ya da Chatterbox (MIT) yerel. |
| Windows yerel Türkçe ses (SAPI/WinRT) | Microsoft hizmet/Windows lisansı | belirsiz | Sesi canlı üretip kullanıcıya çalmak sorun değil; ama üretilen kaydı paket içinde yeniden dağıtmak sistem sesinin koşullarına tabi. Kayıt dağıtılmıyor, ses yerelde sentezleniyor. | Piper tr_TR Fahrettin. |
| XTTS-v2 (yerel TTS adayı) | CPML (Coqui Public Model License) | hayir | Model ve çıktıları ticari olmayan kullanım için. Ticari kullanıma KAPALI. | Chatterbox Multilingual (MIT) ya da Piper. |
| F5-TR (yerel TTS adayı) | CC-BY-NC (taban model ağırlıkları ticari olmayan) | hayir | F5-TTS ağırlıkları CC-BY-NC; türevi de ticari kullanıma kapalı sayılmalı. Kaynak sayfası bu kayıtta sürümle doğrulanmadı. | Chatterbox Multilingual (MIT) ya da Piper. |
| Piper DFKI Türkçe sesi | CC-BY-NC-SA-4.0 | hayir | Kaynak veri ticari olmayan. Listelenmesinin nedeni yanlışlıkla seçilmesini önlemek. | Fahrettin/Fettah. |
| Ollama / llama.cpp yerel DM modelleri | Motor MIT; her modelin kendi lisansı | belirsiz | Model seçildiğinde adı, sürümü ve lisansı (Gemma Terms, Apache-2.0 Qwen, Llama Community License vb.) bu kayda eklenmeli; şimdilik model sabitlenmediği için belirsiz. | Apache-2.0/MIT lisanslı model (ör. Qwen, Mistral Apache) seç. |

## SRD 5.2.1 atfı (CC-BY-4.0)

Zorunlu metin (SRD_ATTRIBUTION.md ile aynı):

> This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Konum: şu an yalnız oda giriş sayfasında (`PROJECT/room.html`, `#srd-attribution`); masa görünümünde CSS ile gizli (`room.css`). Kamuya açık `PROJECT/site/*.html` sayfalarında (index, dunya, bolgeler, karakterler, oturumlar, wiki) altbilgide **yok**. Dışa açmadan önce bu sayfaların ortak altbilgisine aynı metin eklenmeli (`PROJECT/site/site.css` içinde `.srd-attribution` stili de gerekir; wiki sayfaları `tools/build_wiki_site.py` ile üretildiği için orada şablona eklenir). Arayüz dosyaları başka işlerde değiştiği için bu işte dokunulmadı. Ek kural: "D&D" adı/logosu kullanma, SRD dışı 2024 içerik adlarını kullanma.

## Notlar

- Fontlar kendi sunucumuzdan sunuluyor (Google Fonts'a canlı istek yok); OFL metinleri `PROJECT/fonts/` içinde.
- Görsellerin üretim aracı, istemi ve tarihi hiçbir yerde kayıtlı değil; bundan sonra eklenen her görsel için kayda bu bilgiler yazılmalı.
- Yerel TTS: XTTS-v2 ve F5-TR ticari kullanıma kapalı, DFKI sesi CC-BY-NC-SA; Chatterbox (MIT) ve Piper CC0 sesleri (Fahrettin, Fettah) aday. Kurulumdan önce model kartı lisansı sürümle yeniden doğrulanmalı.
- Bu kayıt hukuki görüş değildir; ticari açılıştan önce hizmet şartları (Gemini, Groq, OpenRouter, Fish, Stitch) güncel sürümleriyle okunmalı.
