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


def art_file(key) -> str | None:
    return f"{key}.jpg" if key in PORTRAITS else None
