"""Karakterin memleketi: altı bölge ve yersizler. Yalnız anlatı içindir, kurallara dokunmaz.

Ad ve tanımlar kamusal lore'dandır (``WORLDS/vaelthar/PUBLIC_LORE.md``). ``came``, DM'in açılış konuşmasında
karakterin adından sonra gelen cümledir (``intro.py``).
"""

HOMELANDS = {
    "veradan": {
        "land": "Veradan",
        "people": "Veradanlı",
        "about": "Krallığın merkezi: ordu, vergi, mühür ve borç defterleri. Başkent Aurelion, liman Korvath.",
        "came": "Veradan'dan geliyor; vergisi ekmeğinden önce sayılan topraklardan.",
    },
    "skarvheim": {
        "land": "Skarvheim",
        "people": "Skarvheimlı",
        "about": "Kuzeyin dağları ve adaları: klanlar, demirciler, uzun kış. Verilen söz yazıdan ağırdır.",
        "came": "Skarvheim'dan geliyor; kışın kapıyı, sözün insanı tuttuğu kuzeyden.",
    },
    "caerwen": {
        "land": "Caerwen",
        "people": "Caerwenli",
        "about": "Batının kadim ormanları. Pek çok halk aynı mecliste oturur; insan ormanda misafirdir.",
        "came": "Caerwen'den geliyor; ağaçların insanlardan önce söz aldığı ormanlardan.",
    },
    "asterion": {
        "land": "Asterion",
        "people": "Asterionlu",
        "about": "Doğunun akademileri ve gözlemevleri. Bilgi kilit altındadır, anahtarı soylulardadır.",
        "came": "Asterion'dan geliyor; gökyüzünün kitap gibi okunduğu doğudan.",
    },
    "mirzahar": {
        "land": "Mirzahar",
        "people": "Mirzaharlı",
        "about": "Güneyin Altın Limanları: baharat, tercümanlar, ticaret konseyleri ve korsanlar.",
        "came": "Mirzahar'dan geliyor; her dilin konuşulduğu, her sözün tartıldığı güney limanlarından.",
    },
    "drael": {
        "land": "Drael",
        "people": "Draelli",
        "about": "Güneydoğunun kül ovası: yıkık kaleler, savaş lordları. Eski ailelerin soyuna Ashkin denir.",
        "came": "Drael'den geliyor; yolların her rüzgârda yer değiştirdiği kül ovasından.",
    },
    "yersiz": {
        "land": "",
        "people": "Yersiz yurtsuz",
        "about": "Yolda doğdun ya da memleketini söylemiyorsun. Seni hiçbir toprak kendi defterine yazmadı.",
        "came": "nereli olduğunu sorana yalnız geldiği yolu gösteriyor.",
    },
}


def public_homelands() -> dict[str, list[str]]:
    """Karakter ekranına giden kısım: kimlik -> [ad, bölge, tanım]."""
    return {key: [value["people"], value["land"], value["about"]] for key, value in HOMELANDS.items()}
