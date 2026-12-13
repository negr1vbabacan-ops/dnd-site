# Türkçe multiplayer D&D AI DM

**Durum · Phase 0 Final.** Bu klasör özel arkadaş oyununun tasarım ve devir paketidir. Uygulama, altyapı kurulumu, canlı API ve gerçek oyun henüz doğrulanmadı. [Durum ve kabul testleri](TEST_REPORT.md)

## Ürün

- Kendi evlerinden tarayıcı ve oda koduyla bağlanan 2–4 oyuncu + AI DM. Türkçe, ses öncelikli ve metin/altyazı destekli. Uygulama kaynaklı oturum süre tavanı hedeflenmiyor. Dört saatlik oyun kapasitesi test edilecek.
- Dengeli ve gerçek sonuçları olan 2024 D&D 5e temeli, uyumlu 2014 içeriği, fiziksel veya sırası yetkilendirilmiş animasyonlu dijital zar. DM ton, tempo, uygun zorluk ve Rule of Cool kararlarını yönetir.
- Açık dünya ve keşfedilebilir güçlü ana hikâye. Oyuncular hikâyeyi bırakabilir, kötü tarafı seçebilir veya aynı yaşayan dünyaya yeni karakterle dönebilir. Session 0'da ciddiyet, mizah, zorluk, içerik sınırları ve yokluk kuralı belirlenir.
- Tek büyük evren **Vaelthar — Küllerin Mirası**. Altı bölge ve yakınlaştırılabilir haritalar aynı dünyayı paylaşır. Tarih, büyü bedelleri, diller, kültürler, portreler, müzik ve bağımsız bilgi havuzu Vaelthar içinde derinleşir. Başka evren üretimi kullanıcının ilk ay deneyiminden sonra yeniden değerlendirilebilir.
- Oyun masasında DM anlatımı, ses, harita ve keşif, portreler ve karakter kartı, zar ve sıra, HP/etkiler, envanter, görevler, günlüğe ve açılmış dünya bilgilerine erişim, sohbet ve ortam müziği birlikte bulunur. İlk sürümde işlevsel masa ve ses öncelikli.
- Local-first ve doğrudan maliyetsiz AI hedefi. Ücretli API, sessiz ücretli geçiş ve anahtar paylaşımı kapsam dışı. Kapasite ve ses kalitesi prototiple ölçülecek.
- 18. geliştirme gününde ilk oyun ve 40. günde ölçülmüş kalite hedefi. Gerçek oturumlar geliştirmeyi besler. Önceki sohbetin 10. gün civarı AI değişimi ihtimali devir sisteminin gerekçesidir.

## Belgeler

| Konu | Dosya |
| --- | --- |
| DM davranışı, tempo ve mizah | [DM anayasası](DM_CONSTITUTION.md) |
| Dünya, NPC, görsel ve müzik | [Dünya motoru](WORLD_ENGINE.md), [evrenler](WORLDS/README.md), [müzik kaydı](MUSIC_REGISTRY.json) |
| Teknik sözleşme ve kurtarma | [Mimari](ARCHITECTURE.md), [hafıza](MEMORY_ENGINE.md), [veri kurtarma](DATA_RECOVERY.md) |
| Kurallar, ses, servisler | [Kurallar](RULES_ENGINE.md), [ses](VOICE_ENGINE.md), [API kaydı](API_REGISTRY.md) |
| Hedefler ve kanıt | [Yol haritası](ROADMAP.md), [kararlar](DECISIONS.md), [değişiklik kaydı](CHANGELOG.md), [test raporu](TEST_REPORT.md) |
| Devir ve denetim | [AI devri](AI_HANDOFF.md), [ajan çalışma kuralları](AGENTS.md), [sıradaki görev](NEXT_TASK.md), [matris](REQUIREMENTS_MATRIX.md), [aktarım denetimi](TRANSFER_AUDIT.md), [satır numaralı kaynak](FULL_CHAT_ARCHIVE.md) |

Kapsam ve tarihçe için matris satırları, uygulama kararları için ilgili konu belgesi geçerlidir. S+ bir kalite hedefidir. Sohbetteki 9/10 benzeri tahmini puanlar, eski kota sayıları ve arayüz maketlerindeki değerler kaynak arşivinde bağlamlarıyla durur.

## Güncel kapsam

[8 Aralık revizyonu](PHASE_0_SCOPE_UPDATE.md) doğal konuşma, özgün karakter geçmişi, Vaelthar dilleri, bağımsız yol arkadaşları ve kalıcı NPC sesi gereksinimlerini kaydeder. [Vaelthar bölge taslağı](WORLDS/vaelthar/REGIONAL_DESIGN.md) altı bölgeyi bir kıta ağına bağlar.
