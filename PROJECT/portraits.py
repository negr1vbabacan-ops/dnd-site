"""Karakter yüzleri: oyuncu karakterini kurarken birini seçer; seçmeyen koltuğun resmini taşır.

Anahtar, ``art/`` içindeki dosyanın adıdır ve karakter kâğıdında ``portrait`` olarak durur. Kuralları etkilemez.
"""

PORTRAITS = {
    "pc-defterli": "Kitaplı, mürekkep lekeli bilgin",
    "pc-kisa-sac": "Kısa saçlı, deri zırhlı savaşçı",
    "pc-fenerli": "Beyaz pelerinli, buhurdanlı şifacı",
    "pc-yuzuklu": "Yüzüklü, mor şallı tercüman",
    "pc-orman": "Asalı orman yolcusu",
    "pc-gozluklu": "Gözlüklü ova rehberi",
    "pc-kurklu": "Kürklü kuzeyli",
    "pc-ocakci": "Kızıl örgülü ocak ustası",
    "pc-ork": "Boynu zincirli ork",
    "img-11": "Örgülü saçlı, plaka zırhlı elf",
    "img-09": "Gümüş saçlı, koyu tenli elf",
    "img-06": "Boynuzlu tiefling",
    "img-04": "Kukuletalı yaşlı avcı",
}

#: Yüzü hangi halk seçebilir. Listede olmayan yüz insandır: ork, elf ve tiefling resmi kendi halkınındır.
#: Resmi olmayan halklar (dragonborn, gnome, goliath, halfling) insan yüzlerini ödünç alır.
HUMAN_LOOK = ("human", "dragonborn", "gnome", "goliath", "halfling")
FACE_SPECIES = {key: HUMAN_LOOK for key in PORTRAITS} | {
    "pc-ork": ("orc",),
    "img-11": ("elf",),
    "img-09": ("elf",),
    "img-06": ("tiefling",),
    "pc-ocakci": ("dwarf", "human"),
    "pc-kurklu": (*HUMAN_LOOK, "dwarf"),
    "img-04": (*HUMAN_LOOK, "dwarf"),
}


def fits(key, species, custom="") -> bool:
    """Bu halk bu yüzü seçebilir mi? Nadir ya da uydurma halk, kural temeli ne olursa olsun insan yüzü alır."""
    return ("human" if custom.strip() else species) in FACE_SPECIES.get(key, ())


def art_file(key) -> str | None:
    return f"{key}.jpg" if key in PORTRAITS else None
