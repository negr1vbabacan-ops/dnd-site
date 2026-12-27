"""Haritaya yazılan adlar: çizim (SVG) ve 3B harita bu tek listeyi kullanır.

Yalnız oyuncuya açık bilgi. Yerler PROJECT/site/wiki/mekanlar sayfalarından, KN30'daki yeni adlar Beyin'den.
"""

# kimlik, ad, toprak, tür, (x, y), önem (1 başkent, 2 bilinen yer, 3 yakından), kısa anlatı
# kimlik "~" ile başlıyorsa wiki sayfası yoktur.
PLACES = [
    ("korvath", "Korvath", "Veradan", "liman", (336, 700), 1, "Zorlu bir liman kenti. Kapıdan her geçen çan çalar ve ücret öder."),
    ("aurelion", "Aurelion", "Veradan", "baskent", (406, 484), 1, "Eski krallığın başkenti. Kimin kim olduğu burada yazılır; kuyruklar gece de dağılmaz."),
    ("saltholm", "Saltholm", "Veradan", "ocak", (298, 636), 2, "Borçluların sürüldüğü tuz ocakları. Beyaz toz her şeyin üstündedir."),
    ("hallwyn-manastiri", "Hallwyn Manastırı", "Veradan", "manastir", (392, 728), 2, "Ölmek üzere olanı ve yolcuyu adını sormadan kabul eder."),
    ("marrowfen", "Marrowfen", "Veradan", "koy", (258, 692), 2, "Bataklıkta kazıklar üstünde bir köy. Sabah sisinde yirmi adım ötesi görünmez."),
    ("karanlik-gecit", "Karanlık Geçit", "Veradan", "gecit", (394, 684), 3, "Dere kıyısındaki değirmenin altından geçen eski bakım geçidi."),
    ("draskeld", "Draskeld", "Veradan", "kale", (428, 584), 2, "Yağmurlu sırtta lonca kalesi. Askerler zincire birer halka asar."),
    ("wetholt-sirti", "Wetholt Sırtı", "Veradan", "dag", (388, 604), 3, "Bodur çalı, ıslak kaya ve rüzgâr."),
    ("hargate", "Hargate", "Veradan", "gecit", (347, 562), 2, "İki tepe arasında Üç Kemerli Kapı. Her kemerin altında ayrı defter tutulur."),
    ("gravehold", "Gravehold", "Veradan", "sehir", (296, 516), 2, "Terk edilmiş cüce ocağının üstüne kurulmuş ork şehri."),
    ("ember-stacks", "Ember Stacks", "Veradan", "ocak", (453, 499), 3, "Aurelion'un ocak mahallesi. Bacalar gece de kızıl yanar."),
    ("threnn", "Threnn", "Veradan", "sehir", (528, 603), 2, "Üç toprağın buluştuğu tarafsız kavşak. Sınırları içinde silah çekilmez."),
    ("~hollowmere", "Hollowmere", "Veradan", "koy", (462, 760), 3, "Yol üstünde küçük bir Veradan köyü."),
    ("~frelle", "Frelle Vadisi", "Veradan", "ova", (222, 520), 3, "Veradan'ın buğday vadisi."),
    ("hrafnvik", "Hrafnvik", "Skarvheim", "baskent", (902, 200), 1, "Fiyortun başında klan meclisinin kalesi. Ölen reislerin adı kuzey duvarına kazınır."),
    ("stillgard", "Stillgard", "Skarvheim", "manastir", (640, 304), 2, "Çıplak yamaçta suskun bir manastır, dışında herkesin konuşabildiği bir kamp."),
    ("tolmund", "Tolmund", "Skarvheim", "sehir", (796, 304), 2, "Klanların ortak kış ambarı. Kış ortasında kapıları kapanır."),
    ("skaldholm", "Skaldholm", "Skarvheim", "liman", (604, 215), 2, "Uzun salonların şehri. Yalan söyleyen skaldın adı duvardan kazınır."),
    ("~esse", "Esse Adaları", "Skarvheim", "ada", (382, 112), 2, "Demirci adaları. Ocakların dumanı kıyıdan görünür."),
    ("~silden", "Silden Adaları", "Skarvheim", "ada", (1214, 98), 2, "Balıkçı adaları. Ağlar buzun altından çekilir."),
    ("~ruunfjell", "Ruunfjell", "Skarvheim", "dag", (690, 236), 3, "Klanların üstüne yemin ettiği sıradağ."),
    ("lethariel", "Lethariel", "Caerwen", "baskent", (640, 412), 1, "Dev ağaçların gövdesine ve dallarına kurulu şehir. Meclis uzlaşmayla karar verir."),
    ("brannoch-mill", "Brannoch Mill", "Caerwen", "koy", (572, 376), 2, "Nehir değirmenleri ve kereste yığınları."),
    ("cadryn-gecidi", "Cadryn Geçidi", "Caerwen", "gecit", (726, 434), 2, "“Yolu biz yapmadık, yol bizi bulmuş.”"),
    ("orlwyn-bataklik", "Orlwyn Bataklığı", "Caerwen", "bataklik", (702, 514), 2, "Yol her yağmurdan sonra değişir. Kılavuzsuz girilmez."),
    ("greywood-lodge", "Greywood Lodge", "Caerwen", "konak", (812, 420), 2, "Ormanda tek başına büyük bir ev. Levhasında “burs ve barınak” yazar."),
    ("ilaurea", "Ilaurea", "Caerwen", "sehir", (634, 530), 2, "Kimsenin yönetmediği nehir şehri. Burada sır saklamak yasaktır."),
    ("astravel", "Astravel", "Asterion", "baskent", (1100, 452), 1, "Akademi şehri. Halcyon Collegium burada, kütüphaneler gece de açık."),
    ("kalloros", "Kalloros", "Asterion", "rasathane", (706, 576), 2, "Gözlemevi şehri. Beyaz kulelerden gökyüzü her gece deftere geçer."),
    ("ismara", "Ismara", "Asterion", "sehir", (738, 594), 3, "Mürekkep kokulu dar sokaklar, basımevleri ve kâtip okulları."),
    ("memoria-vault", "Memoria Vault", "Asterion", "ada", (1462, 370), 2, "Kayalık adada dev arşiv. Neyi okuduğun da kayda geçer."),
    ("~rasat", "Rasat Dağları", "Asterion", "dag", (1214, 440), 3, "Gözlemcilerin ilk kulelerini diktiği dağlar."),
    ("marhaal", "Marhaal", "Mirzahar", "baskent", (912, 848), 1, "Altın Limanlar'ın kenti. Önce yük sayılır, sonra isim sorulur."),
    ("pacelia", "Pacelia", "Mirzahar", "sehir", (802, 812), 2, "Lagün kıyısında ak evler. Gün, sabah çanıyla başlar."),
    ("tessarim", "Tessarim", "Mirzahar", "vaha", (958, 688), 2, "Üç kanal ve iki kervan yolunun kesiştiği vaha."),
    ("anouvar", "Anouvar", "Mirzahar", "sehir", (1094, 704), 2, "Gündüz uyuyan, gece uyanan plato şehri."),
    ("~ibrevi", "Ibrevi Kumları", "Mirzahar", "ova", (1010, 780), 3, "Kervanların yıldızla geçtiği kum denizi."),
    ("ashkeld", "Ashkeld", "Drael", "harabe", (1330, 692), 1, "Yıkık eski başkent. Bir kısmına kimse girmez."),
    ("rothek", "Rothek", "Drael", "liman", (1262, 794), 2, "Kılavuz yerleşimi. Kül ovasına girecek herkes önce buraya uğrar."),
    ("hollowspire", "Hollowspire", "Drael", "harabe", (1424, 626), 2, "Kapısı olmayan kara kule. Geceleri yüksekteki pencerede ışık görüldüğü söylenir."),
    ("sunken-kethmar", "Sunken Kethmar", "Drael", "harabe", (1420, 824), 2, "Batık liman. Gelgit çekilince ıslak sokaklarında yürünür."),
    ("~kaburgalar", "Dev Kaburgaları", "Drael", "harabe", (1262, 640), 2, "Kırılma'dan kalan taşlaşmış kalıntı. Kimin kemikleri olduğu bilinmez."),
]  # fmt: skip

LANDS = {
    # tanım, 3B haritada ad yazısının kemeri (üç nokta), harf boyu, sahne resmi
    "Skarvheim": ("Karlı dağlar ve klanlar", ((470, 292), (720, 268), (1080, 286)), 40, "hrafnvik"),
    "Caerwen": ("Kadim orman ve halk meclisi", ((566, 470), (700, 392), (846, 400)), 30, "lethariel"),
    "Asterion": ("Akademiler ve gözlemevleri", ((830, 520), (980, 420), (1130, 370)), 36, "astravel"),
    "Veradan": ("Krallığın merkezi, limanlar ve borç", ((190, 580), (330, 610), (470, 690)), 36, "korvath"),
    "Mirzahar": ("Baharat limanları ve kervanlar", ((620, 740), (840, 742), (1090, 780)), 40, "marhaal"),
    "Drael": ("Kül ovası ve yıkık kaleler", ((1230, 720), (1330, 748), (1440, 716)), 34, "hollowspire"),
}
# sahne resmi olan yerler (PROJECT/art/scene-*.jpg)
SCENES = {
    "korvath": "korvath", "saltholm": "saltholm", "hallwyn-manastiri": "hallwyn", "karanlik-gecit": "alley",
    "hrafnvik": "hrafnvik", "lethariel": "lethariel", "astravel": "astravel", "marhaal": "marhaal", "hollowspire": "hollowspire",
}  # fmt: skip
KINDS = {
    "baskent": "Başkent", "sehir": "Şehir", "liman": "Liman", "koy": "Köy", "kale": "Kale", "manastir": "Manastır",
    "ocak": "Ocak", "gecit": "Geçit", "harabe": "Harabe ve kalıntı", "ada": "Ada", "bataklik": "Bataklık", "dag": "Dağ",
    "vaha": "Vaha", "konak": "Konak", "rasathane": "Rasathane", "ova": "Ova",
}  # fmt: skip
WATERS = [  # ad, kemer, harf boyu
    ("Buzyemin Denizi", ((640, 26), (900, 6), (1130, 34)), 20),
    ("Çan Körfezi", ((90, 800), (200, 826), (330, 850)), 20),
    ("Altın Deniz", ((760, 962), (900, 974), (1060, 1000)), 22),
    ("Kül Denizi", ((1490, 520), (1562, 610), (1570, 760)), 20),
]
# yürüyerek gün; yalnız site/bolgeler.html'deki yol süreleri
JOURNEYS = [
    ("korvath", "draskeld", 1), ("korvath", "marrowfen", 1), ("korvath", "hallwyn-manastiri", 0.5),
    ("korvath", "saltholm", 0.2), ("korvath", "karanlik-gecit", 0.5), ("korvath", "threnn", 5),
    ("korvath", "aurelion", 7), ("aurelion", "threnn", 3), ("threnn", "ilaurea", 3), ("ilaurea", "kalloros", 2),
    ("threnn", "stillgard", 8), ("threnn", "pacelia", 9), ("korvath", "rothek", 6),
]  # fmt: skip
