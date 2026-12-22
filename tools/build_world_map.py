"""Vaelthar haritasının yazılarını ve bağlantılarını (SVG) üretir, sayfalara yerleştirir.

    python tools/build_world_map.py

Arazi resmi PROJECT/art/world-map.jpg'dir (tools/render_world_map.py çizer); ikisi de köşeleri
world_map_geometry.py'den alır. Yalnız PUBLIC_LORE.md'deki adlar yazılır.
Çıktı room.html ve site/bolgeler.html içindeki "harita" işaretlerinin arasına girer.
"""

from __future__ import annotations

import re
from pathlib import Path

import world_map_geometry as geo

PROJECT = Path(__file__).resolve().parents[1] / "PROJECT"
PAGES = {PROJECT / "room.html": "/dunya/bolgeler.html", PROJECT / "site" / "bolgeler.html": ""}

# ad, tanım, ad yazısının yeri, [(kent, yeri, hizası)]
LANDS = [
    ("Skarvheim", "Sözlerin ve değişimin kuzeyi", (700, 214), [("Hrafnvik", (934, 196), "start")]),
    ("Caerwen", "Ormanın içindeki farklı yaşamlar", (660, 508), [("Lethariel", (640, 452), "middle")]),
    ("Asterion", "Bilginin güç olduğu yer", (978, 392), [("Astravel", (1112, 496), "middle")]),
    ("Veradan", "Görkemin ve yükün merkezi", (292, 572), [("Aurelion", (406, 530), "middle"), ("Korvath", (296, 706), "end")]),
    ("Mirzahar", "Yolların ve karşılaşmaların güneyi", (752, 716), [("Marhaal", (956, 852), "start")]),
    ("Drael", "Eski dünyanın ağırlığı", (1302, 768), [("Ashkeld", (1378, 700), "start")]),
]  # fmt: skip


def path(points: list[tuple[float, float]], closed: bool = True) -> str:
    return "M" + " ".join(f"{round(x)},{round(y)}" for x, y in points) + ("Z" if closed else "")


def borders() -> str:
    """Yalnız iç sınırlar; her kenar bir kez çizilir."""
    seen, out = set(), []
    for corners in geo.CORNERS.values():
        for i, first in enumerate(corners):
            second = corners[(i + 1) % len(corners)]
            key = frozenset((first, second))
            if key in seen or (first in geo.SHORE and second in geo.SHORE):
                continue
            seen.add(key)
            out.append(path([*geo.edge(first, second), geo.POINTS[second]], closed=False))
    return "".join(out)


def build(page: str) -> str:
    out = [
        '<div class="world-map">',
        f'<img src="/art/world-map.jpg" width="{geo.WIDTH}" height="{geo.HEIGHT}" alt="" loading="lazy">',
        f'<svg viewBox="0 0 {geo.WIDTH} {geo.HEIGHT}" role="group" aria-label="Vaelthar haritası, altı toprak">',
        f'<path class="map-border" d="{borders()}"/>',
    ]
    for name, about, (x, y), cities in LANDS:
        out.append(
            f'<a href="{page}#{name.lower()}" aria-label="{name}: {about}">'
            f'<path class="map-land" d="{path(geo.outline(geo.CORNERS[name]))}"/>'
            f'<text class="map-name" x="{x}" y="{y}">{name}</text>'
            f'<text class="map-about" x="{x}" y="{y + 28}">{about}</text>'
            + "".join(
                f'<text class="map-city" x="{cx}" y="{cy}" text-anchor="{anchor}">{city}</text>'
                for city, (cx, cy), anchor in cities
            )
            + "</a>"
        )
    out.append(
        '<g class="map-rose"><circle cx="1470" cy="176" r="40"/><circle cx="1470" cy="176" r="33"/>'
        '<path d="M1470,152l5,19l19,5l-19,5l-5,19l-5,-19l-19,-5l19,-5z" transform="rotate(45 1470 176)"/>'
        '<path class="map-needle" d="M1470,116l9,51l51,9l-51,9l-9,51l-9,-51l-51,-9l51,-9z"/>'
        '<text x="1470" y="106">K</text></g></svg></div>'
    )
    return "\n".join(out)


def main() -> None:
    for file, page in PAGES.items():
        text = file.read_text(encoding="utf-8")
        text, count = re.subn(
            r"(<!-- harita -->).*?(<!-- /harita -->)",
            lambda m, page=page: f"{m[1]}\n{build(page)}\n{m[2]}",
            text,
            flags=re.S,
        )
        if count != 1:
            raise SystemExit(f"{file.name}: harita işareti bulunamadı")
        file.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
