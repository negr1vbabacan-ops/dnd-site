"""Altı toprağın oyuncuya açık haritasını (SVG) üretir ve sayfalara yerleştirir.

    python tools/build_world_map.py

Yerleşim KN02'ye uyar: kuzey Skarvheim, batı-güneybatı kıyısı Veradan, iç ve doğu Caerwen ile
Asterion, güney kıyısı Mirzahar, uzak doğu-güneydoğu Drael. Yalnız PUBLIC_LORE.md'deki adlar yazılır.
Çıktı room.html ve site/bolgeler.html içindeki "harita" işaretlerinin arasına girer.
"""

from __future__ import annotations

import math
import random
import re
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1] / "PROJECT"
PAGES = {PROJECT / "room.html": "/dunya/bolgeler.html", PROJECT / "site" / "bolgeler.html": ""}

POINTS = {
    "A": (262, 176), "B": (380, 92), "C": (545, 70), "D": (720, 62), "E": (880, 100), "F": (975, 190),
    "G": (1030, 285), "H": (1105, 365), "I": (1120, 480), "J": (1045, 580), "K": (925, 598),
    "L": (800, 630), "M": (640, 664), "N": (505, 622), "O": (392, 600), "P": (258, 566),
    "Q": (150, 480), "R": (118, 360), "S": (188, 262),
    "a": (440, 250), "b": (615, 232), "c": (462, 415), "e": (810, 240), "f": (712, 335), "g": (600, 405),
    "h": (920, 412), "i": (760, 490), "j": (580, 500),
}  # fmt: skip

# ad, köşeler, resim, tanım, ad yazısının yeri, başkent, başkentin yeri
LANDS = [
    ("Skarvheim", "ABCDEFeba", "hrafnvik", "Sözlerin ve değişimin kuzeyi", (560, 140), "Hrafnvik", (775, 160)),
    ("Caerwen", "abfgc", "lethariel", "Ormanın içindeki farklı yaşamlar", (570, 300), "Lethariel", (520, 372)),
    ("Asterion", "beFGhijcgf", "astravel", "Bilginin güç olduğu yer", (872, 320), "Astravel", (770, 405)),
    ("Veradan", "SAacOPQR", "alley", "Görkemin ve yükün merkezi", (285, 400), "Aurelion", (368, 300)),
    ("Mirzahar", "cjihKLMNO", "marhaal", "Yolların ve karşılaşmaların güneyi", (590, 558), "Marhaal", (725, 612)),
    ("Drael", "GHIJKh", "hollowspire", "Eski dünyanın ağırlığı", (1005, 440), "Ashkeld", (985, 528)),
]
COAST = "ABCDEFGHIJKLMNOPQRS"
ISLES = [(452, 38, 20), (498, 24, 11), (640, 24, 15), (930, 78, 13), (560, 706, 12), (92, 520, 14), (1160, 560, 15)]


def edge(first: str, second: str) -> list[tuple[int, int]]:
    """İki köşe arasını tırtıklar; komşu topraklar aynı kenarı paylaşsın diye tohum kenardan gelir."""
    low, high = sorted((first, second))
    rng = random.Random(low + high)
    rough = 0.17 if first in COAST and second in COAST else 0.09

    def split(start, end, depth):
        if not depth:
            return [start]
        dx, dy = end[0] - start[0], end[1] - start[1]
        shift = rng.uniform(-rough, rough)
        middle = ((start[0] + end[0]) / 2 - dy * shift, (start[1] + end[1]) / 2 + dx * shift)
        return split(start, middle, depth - 1) + split(middle, end, depth - 1)

    line = [*split(POINTS[low], POINTS[high], 5), POINTS[high]]
    line = [(round(x), round(y)) for x, y in line]
    return (line if first == low else line[::-1])[:-1]


def outline(corners: str) -> str:
    points = [p for i, corner in enumerate(corners) for p in edge(corner, corners[(i + 1) % len(corners)])]
    return "M" + " ".join(f"{x},{y}" for x, y in points) + "Z"


def isle(x: int, y: int, size: int) -> str:
    rng = random.Random(x)
    points = []
    for step in range(12):
        angle, radius = math.tau * step / 12, size * rng.uniform(0.65, 1.1)
        points.append(f"{round(x + 1.4 * radius * math.cos(angle))},{round(y + radius * math.sin(angle))}")
    return "M" + " ".join(points) + "Z"


def build(page: str) -> str:
    out = ['<svg class="world-map" viewBox="0 0 1240 730" role="group" aria-label="Vaelthar haritası, altı toprak">']
    out.append(f'<defs><path id="map-coast" d="{outline(COAST)}{"".join(isle(*i) for i in ISLES)}"/>')
    out += [f'<clipPath id="map-{name}"><path d="{outline(corners)}"/></clipPath>' for name, corners, *_ in LANDS]
    out.append("</defs>")
    out += [f'<use href="#map-coast" class="map-water w{i}"/>' for i in (3, 2, 1)]
    out.append('<use href="#map-coast" class="map-shore"/>')
    for name, corners, art, about, (x, y), capital, (cx, cy) in LANDS:
        xs, ys = zip(*(POINTS[c] for c in corners), strict=True)
        left, top = min(xs) - 25, min(ys) - 25
        width, height = max(xs) - left + 25, max(ys) - top + 25
        out.append(
            f'<a href="{page}#{name.lower()}" aria-label="{name}: {about}">'
            f'<image href="/art/scene-{art}.jpg" x="{left}" y="{top}" width="{width}" height="{height}"'
            f' preserveAspectRatio="xMidYMid slice" clip-path="url(#map-{name})"/>'
            f'<path class="map-land" d="{outline(corners)}"/>'
            f'<path class="map-mark" d="M{cx},{cy - 6}l6,6l-6,6l-6,-6z"/>'
            f'<text class="map-city" x="{cx + 12}" y="{cy + 5}">{capital}</text>'
            f'<text class="map-name" x="{x}" y="{y}">{name}</text>'
            f'<text class="map-about" x="{x}" y="{y + 24}">{about}</text></a>'
        )
    out.append(
        '<path class="map-mark" d="M205,515l5,5l-5,5l-5,-5z"/><text class="map-city" x="217" y="525">Korvath</text>'
    )
    out.append(
        '<g class="map-rose"><circle cx="1150" cy="130" r="34"/>'
        '<path d="M1150,84l8,38l38,8l-38,8l-8,38l-8,-38l-38,-8l38,-8z"/><text x="1150" y="74">K</text></g></svg>'
    )
    return "\n".join(out)


def main() -> None:
    for path, page in PAGES.items():
        text = path.read_text(encoding="utf-8")
        text, count = re.subn(
            r"(<!-- harita -->).*?(<!-- /harita -->)",
            lambda m, page=page: f"{m[1]}\n{build(page)}\n{m[2]}",
            text,
            flags=re.S,
        )
        if count != 1:
            raise SystemExit(f"{path.name}: harita işareti bulunamadı")
        path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
