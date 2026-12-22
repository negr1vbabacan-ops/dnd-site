"""PROJECT/art içindeki JPEG'lerin WebP kopyalarını üretir (sunucu destekleyen tarayıcıya onları yollar).

    pip install pillow
    python tools/build_art_webp.py            # eksik ya da kaynağı değişmiş kopyaları üretir
    python tools/build_art_webp.py --force    # hepsini yeniden üretir

Her ``x.jpg`` için tam boy ``x.webp``; sahne resimleri için ayrıca kartlarda kullanılan 640 px genişlikte
``x-640.webp``. JPEG'ler durur: WebP açamayan tarayıcı ve yeniden üretim için kaynak onlardır.
"""

import argparse
from pathlib import Path

ART = Path(__file__).resolve().parents[1] / "PROJECT" / "art"
QUALITY = 80
CARD_WIDTH = 640


def build(art: Path = ART, force: bool = False) -> list[Path]:
    from PIL import Image

    made = []
    for source in sorted(art.glob("*.jpg")):
        targets = {source.with_suffix(".webp"): None}
        if source.stem.startswith("scene-"):
            targets[source.with_name(f"{source.stem}-{CARD_WIDTH}.webp")] = CARD_WIDTH
        for target, width in targets.items():
            if not force and target.is_file() and target.stat().st_mtime >= source.stat().st_mtime:
                continue
            with Image.open(source) as image:
                picture = image.convert("RGB")
                if width:
                    picture = picture.resize((width, round(picture.height * width / picture.width)), Image.LANCZOS)
                picture.save(target, "WEBP", quality=QUALITY, method=6)
            made.append(target)
    return made


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true")
    for path in build(force=parser.parse_args().force):
        print(f"{path.name}  {path.stat().st_size // 1024} KB")
