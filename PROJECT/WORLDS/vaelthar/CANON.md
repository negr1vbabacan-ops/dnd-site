# Vaelthar — oyuncuya açık kanon kaydı

Bu dosya `world_pack.json` paketinin **elle yazılan tek kaynak tablosudur** (YH12). Paket elle düzenlenmez; `python tools/build_world_pack.py` bu dosyayı, `PUBLIC_LORE.md`, `v4_world_lore.py`, `NPC_PROFILES.json` ve sahne kişileriyle birleştirip üretir. Kaynaklar birbiriyle çelişirse (aynı kimlikte farklı bölge, aynı ad iki kimlikte, emekli ad hard kayıtta) üretim durur.

**Yalnız oyuncuya açık bilgi.** DM sırları, Velutan adları ve sır olan kökenler buraya girmez; `secret` etiketli kayıtlar pakette yalnız yasak sözcük olarak (`eval_adapter` listelerinden) yer alır.

Sütunlar: `canon` = `hard` (değişmez, çelişen anlatı reddedilir) veya `soft` (esnek, DM serbestçe ayrıntı ekleyebilir). `reveal` = `public` (DM serbestçe anabilir) veya `clue` (yalnız bağlamda, yani hafıza, ipucu ya da oyuncu sözünde geçtiyse DM anar; kendiliğinden uydurulmuş sayılır).

## Bölgeler ve merkezler

| id | ad | takma ad | tür | canon | bölge | reveal | not |
|---|---|---|---|---|---|---|---|
| reg_veradan | Veradan | | region | hard | | public | Siyasi merkez: ordu, bürokrasi, taht. Coğrafi olarak batı-güneybatı kıyı ve iç kesim. |
| reg_skarvheim | Skarvheim | | region | hard | | public | Kuzeyin dağ kaleleri, demirci ve balıkçı adaları, klan meclisi. |
| reg_caerwen | Caerwen | | region | hard | | public | Batının kadim ormanları, halklar meclisi. |
| reg_asterion | Asterion | | region | hard | | public | Doğu: akademiler, gözlemevleri, soylular. |
| reg_mirzahar | Mirzahar | Altın Limanlar | region | hard | | public | Güneyin ticaret konseyleri ve limanları. |
| reg_drael | Drael | | region | hard | | public | Güneydoğu: savaş lordları, kalıntılar, kül soyu Ashkin'in yurdu. |
| loc_aurelion | Aurelion | | place | hard | Veradan | public | Veradan'ın siyasi merkezi, iç kesimde; Soy Tanıkları arşivleri ve Sealfast tasdikleri. |
| loc_caelmont | Caelmont | | place | hard | Veradan | public | Aurelion'daki taht kalesi ve saray semti; ayrı şehir değil. |
| loc_hrafnvik | Hrafnvik | | place | hard | Skarvheim | public | Skarvheim'ın dağ kalesi, klan meclisinin merkezi. |
| loc_tolmund | Tolmund | | place | soft | Skarvheim | public | Skarvheim'ın kış ambarı şehri. |
| loc_lethariel | Lethariel | | place | hard | Caerwen | public | Caerwen'in ormanında halklar meclisinin merkezi. |
| loc_astravel | Astravel | | place | hard | Asterion | public | Asterion'un merkezi; Halcyon Collegium burada. |
| loc_marhaal | Marhaal | | place | hard | Mirzahar | public | Mirzahar'ın merkezi, Altın Limanlar. |
| loc_ashkeld | Ashkeld | | place | hard | Drael | public | Drael'in yıkık eski başkenti. |

## Yerler

| id | ad | takma ad | tür | canon | bölge | reveal | not |
|---|---|---|---|---|---|---|---|
| loc_korvath | Korvath | | place | hard | Veradan | public | Güneybatı kıyı limanı; yüksek Crest ile sisli alt Slips ve Sump arasında asılı, çanlarıyla ünlü geçiş kenti. |
| loc_crest | Crest | Yüksek Crest | place | hard | Veradan | public | Korvath'ın yüksek üst semti. |
| loc_slips | Slips | | place | hard | Veradan | public | Korvath'ın sisli alt semti. |
| loc_sump | Sump | | place | hard | Veradan | public | Korvath'ın sisli alt semti; Sump borçlarının çoğu Severin Vask'ın defterine yazılıdır. |
| loc_draskeld | Draskeld | | place | hard | Wetholt Sırtı | public | Sözleşmeli asker loncasının yağmurlu sırttaki taş kalesi; imzası yağmur ve zincir halkaları. |
| loc_wetholt | Wetholt Sırtı | Wetholt | place | hard | | public | Draskeld'in üzerinde durduğu yağmurlu sırt. |
| loc_stillgard | Stillgard | | place | hard | Skarvheim | public | Cevap Bekleyenler manastırı; kışın Longquiet sessizliği. |
| loc_halcyon | Astravel · Halcyon Collegium | Halcyon Collegium, Halcyon | place | hard | Asterion | public | Astravel'deki akademi; Collegium kürsüleri ve kayıtlı büyü araştırmaları. |
| loc_saltholm | Saltholm | | place | hard | Veradan | public | Korvath'a dört saatlik yolda, Tuz Ortaklığı'nın vinç kuleleri ve tuz ocakları. |
| loc_hallwyn | Hallwyn Manastırı | Hallwyn | place | hard | Veradan | public | Korvath'a yarım günlük yolda, ölmek üzere olanları ve yolcuyu kabul eden manastır. |
| loc_defter_kapisi | Defter Kapısı | | place | soft | Veradan | public | Aurelion'da, taht kalesinin eteğindeki kayıt kapısı ve arkasındaki salon; kâğıtlar burada mühürlenir. |
| loc_kalloros | Kalloros | | place | soft | Asterion | public | Asterion'un rasathane şehri; beyaz kulelerinde gökyüzü her gece deftere yazılır. |
| loc_ilaurea | Ilaurea | | place | soft | Caerwen | public | Kimsenin yönetmediği nehir şehri; sır saklamak yasaktır, kapıdan giren bir sırrını Açık Defter'e yazdırır. |
| loc_karanlik_gecit | Karanlık Geçit | | place | soft | Veradan | public | Korvath'a yarım günlük yolda, dere kıyısındaki bir değirmenin altından geçen eski bakım geçidi; şehir dışı, yakınında birkaç ev var. |
| loc_marrowfen | Marrowfen | | place | hard | Veradan | public | Korvath'a bir günlük yolda bataklık kıyısı balıkçı ve kömürcü köyü; sazlık geçitleri ve sisli iskeleler. |
| loc_hollowspire | Hollowspire | | place | hard | Drael | public | Eski dünyanın rüzgârla oyulmuş kulesi ve çevresindeki kül düzlükleri. |
| loc_frelle | Frelle Vadisi | | place | soft | Veradan | public | Veradan'da buğday vadisi. |
| loc_hollowmere | Hollowmere | | place | soft | Veradan | public | Veradan'da bir köy. |
| loc_lyrae | Lyrae Panayırı | Lyrae | place | soft | Veradan | public | Gezici panayır. |
| loc_zincir_mahzeni | Zincir Mahzeni | | place | soft | Veradan | clue | Draskeld'in altındaki hücreler. |
| loc_tuz_suluk | tuz sülüğü galerisi | | place | soft | Veradan | clue | Saltholm'un en derin galerisi. |

## Gruplar, inançlar ve kavramlar

| id | ad | takma ad | tür | canon | bölge | reveal | not |
|---|---|---|---|---|---|---|---|
| fac_tuz | Tuz Ortaklığı | | faction | hard | Veradan | public | Saltholm tuz ocaklarını ve Korvath borç defterlerini elinde tutan ortaklık. |
| fac_draskeld | Draskeld Loncası | | faction | hard | | public | Sözleşmeli asker loncası. |
| fac_soy_taniklari | Soy Tanıkları | | faction | hard | Veradan | public | Aurelion arşivlerinin tanıkları. |
| fac_cevap_bekleyenler | Cevap Bekleyenler | | faction | hard | Skarvheim | public | Stillgard manastırının tarikatı. |
| fac_olu_tasiyicilari | Ölü Taşıyıcıları | | faction | hard | | public | Threnn'de Hollowtide'ı taşıyan taşıyıcılar. |
| loc_threnn | Threnn | | place | soft | | public | Hollowtide'ın kutlandığı yer. |
| fac_kesikler | Kesikler | | faction | soft | | public | Longquiet'te karşı gösteri yapan topluluk. |
| faith_altin_tac | Altın Taç Kilisesi | | faith | hard | | public | Tanrıların sınamak için sustuğunu öğretir. |
| faith_kokler | Köklerin Öğretisi | | faith | hard | | public | Doğayı daha eski ve kutsal görür. |
| faith_yildiz | Yıldız Gözlemcileri | | faith | hard | | public | Gerçekleri gökte arar. |
| faith_atalar | Ataların Yemini | | faith | hard | | public | Ölülerin yaşayanları izlediğini söyler. |
| faith_sessiz_yol | Sessiz Yol | | faith | hard | | public | Kişinin kendi kaderinden sorumlu olduğunu savunur. |
| cosmos_vaelthar | Vaelthar | | cosmos | hard | | public | Şehir değil, dünyanın adı. Krallıklar Büyük Kırılma'dan sonra eski kalıntıların çevresinde yükseldi; bilinen tek bir kurucusu yok, adın kökeni de bilinmiyor. |
| cosmos_ael | Ael | | cosmos | hard | | public | Gökteki beyaz ay. |
| cosmos_veyra | Veyra | | cosmos | hard | | public | Gökteki altın ay; 1328 yıl önce parçalandı. |
| era_kirilma | Büyük Kırılma | Kırılma | era | hard | | public | Yıl 0, Veyra'nın parçalanması. |
| era_sessiz | Sessiz Çağ | | era | hard | | public | Kırılma öncesi, birden fazla kayıp uygarlık. |
| era_kuller | Küller Çağı | | era | hard | | public | 1–287: yerleşimler ve yeni büyü gelenekleri. |
| era_taclar | Taçlar Çağı | | era | hard | | public | 288–914: krallıklar, ticaret, imparatorluk. |
| era_ayrilik | Ayrılık Çağı | | era | hard | | public | 915–1246: isyanlar ve bağımsızlık. |
| era_solan | Solan Taçlar Çağı | Solan Taçlar | era | hard | | public | 1247'de başladı; 1328 KS bu çağın 82. yılı. |
| term_ks | Kırılma Sonrası | KS | term | hard | | public | Yıl sayımı: Büyük Kırılma'dan sonraki yıllar. |
| cur_sovrel | sovrel | | currency | hard | | public | 1 sovrel = 10 mark. |
| cur_mark | mark | | currency | hard | | public | 1 mark = 10 chime. |
| cur_chime | chime | | currency | hard | | public | En küçük para birimi. |
| people_ashkin | Ashkin | | people | hard | Drael | public | Drael'in eski ailelerinden gelen insan soyu; "cinder-born" onlara söylenen hakarettir. |

## Kişiler

| id | ad | takma ad | tür | canon | bölge | reveal | not |
|---|---|---|---|---|---|---|---|
| npc_severin_vask | Severin Vask | Vask | npc | hard | Veradan | public | Tuz Ortaklığı'nın Defter Ustası, Korvath Crest'inde Vask hanesinden; borç defterlerini tutar. |
| npc_orrin_pike | Orrin Pike | | npc | hard | Veradan | public | Korvath kapı çancısı; ilk konuşulan kişi. |
| npc_orrell | Orrell | | npc | hard | Veradan | public | Tuz Ortaklığı delegesi. |
| npc_oren_vask | Oren Vask | | npc | soft | Veradan | clue | Vask hanesinin başı. |
| npc_maud_greer | Maud Greer | | npc | soft | Veradan | clue | Draskeld'in sözleşme arşivcisi ve duruşma hakemi. |
| npc_kelm_borric | Kelm Borric | | npc | soft | Veradan | clue | Saltholm borçlu kampının kâhyası. |
| npc_odd_brennick | Odd Brennick | | npc | soft | Skarvheim | clue | Skarvheim'ın kuzey adalarından. |
| npc_ivar_brek | Ivar Brek | | npc | soft | Skarvheim | clue | Skarvheim'ın kuzey adalarından. |
| npc_maro_ashek | Maro Ashek | | npc | soft | Drael | clue | Drael kökenli. |
| npc_corwin_thaxter | Corwin Thaxter | Esker | npc | soft | Veradan | clue | Adını sildirip Slips'te takma adla yaşıyor. |
| npc_hargate | Hargate | | npc | soft | | clue | Ad kanondur. |
| npc_dagan_darrow | Dagan Darrow | | npc | soft | | clue | Ad kanondur. |
| npc_osk_brandt | Osk Brandt | | npc | soft | | clue | Ad kanondur. |
