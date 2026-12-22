"""Vaelthar haritasının yazılarını ve bağlantılarını (SVG) üretir, sayfalara yerleştirir.

    python tools/build_world_map.py

Arazi resmi PROJECT/art/world-map.jpg'dir (tools/render_world_map.py çizer); ikisi de köşeleri
world_map_geometry.py'den alır. Yer adları world_map_places.py'dedir; çizim ve 3B harita aynı listeyi okur.
Çıktı room.html ve site/bolgeler.html içindeki "harita" işaretlerinin arasına ve
PROJECT/harita/veri/yerler.json dosyasına (3B harita ile oyundaki yakın planlar) girer.
"""

from __future__ import annotations

import gzip
import json
import re
from array import array
from functools import lru_cache
from pathlib import Path

import world_map_geometry as geo
from world_map_places import JOURNEYS, LANDS, PLACES, SCENES, WATERS

PROJECT = Path(__file__).resolve().parents[1] / "PROJECT"
PAGES = {PROJECT / "room.html": "/dunya/bolgeler.html", PROJECT / "site" / "bolgeler.html": ""}

DATA = PROJECT / "harita" / "veri"

# toprak adının çizimdeki yeri: bütün kıtada
NAMES = {
    "Skarvheim": (700, 214), "Caerwen": (690, 496), "Asterion": (978, 392),
    "Veradan": (292, 606), "Mirzahar": (752, 716), "Drael": (1302, 768),
}  # fmt: skip


@lru_cache(maxsize=1)
def heights() -> array:
    """render_world_map.export_scene'in yazdığı kabartı: satır içi farklar, önce alt sonra üst baytlar."""
    raw = gzip.decompress((DATA / "yukseklik.bin.gz").read_bytes())
    half, grid = len(raw) // 2, array("H")
    for row in range(0, half, 1001):
        value = 0
        for i in range(row, row + 1001):
            value = (value + raw[i] + (raw[half + i] << 8)) & 0xFFFF
            grid.append(value)
    return grid


def drawn(x: float, y: float, grid: array) -> tuple[float, float]:
    """Yerin eğik çizimdeki noktası: yüksek yer yukarı kayar."""
    high = grid[round(y / geo.HEIGHT * 625) * 1001 + round(x / geo.WIDTH * 1000)] / 65535 * 120 - 8
    return x, y - max(high, 0) * geo.TILT


def labels(view: tuple[float, float, float], grid: array, reach: int, taken: list | None = None) -> list[dict]:
    """Adları çakışmadan yerleştirir; sığmayan, önemi en düşük olandan başlayarak düşer."""
    left, top, wide = view
    tall, unit = wide * geo.HEIGHT / geo.WIDTH, wide / geo.WIDTH
    boxes, out = list(taken or []), []
    inside = [p for p in PLACES if left < p[4][0] < left + wide and top < p[4][1] < top + tall and p[5] <= reach]
    spots = {p[0]: drawn(*p[4], grid) for p in inside}
    # yerin kendisi örtülmesin
    boxes += [(x - 13 * unit, y - 16 * unit, x + 13 * unit, y + 8 * unit) for x, y in spots.values()]
    for key, name, land, _kind, _at, rank, _about in sorted(inside, key=lambda p: p[5]):
        size = (27 if rank == 1 else 21) * unit
        long, (x, y) = len(name) * size * 0.56, spots[key]
        for dx, dy, anchor in (
            (0, 30, "middle"),
            (18, 7, "start"),
            (-18, 7, "end"),
            (0, -24, "middle"),
            (0, 48, "middle"),
        ):
            ax, ay = x + dx * unit, y + dy * unit + (size * 0.4 if dy > 7 else 0)
            start = ax - {"middle": long / 2, "start": 0, "end": long}[anchor]
            box = (start - 3 * unit, ay - size * 0.95, start + long + 3 * unit, ay + size * 0.3)
            if box[0] < left + 8 * unit or box[2] > left + wide - 8 * unit or box[1] < top or box[3] > top + tall:
                continue
            if all(box[0] > b[2] or box[2] < b[0] or box[1] > b[3] or box[3] < b[1] for b in boxes):
                boxes.append(box)
                out.append(dict(id=key, ad=name, toprak=land, onem=rank, x=round(ax, 1), y=round(ay, 1), hiza=anchor))
                break
    return out


def whole(grid: array) -> list[dict]:
    taken = []
    for name, (x, y) in NAMES.items():
        half = max(len(name) * 16, len(LANDS[name][0]) * 5)
        taken.append((x - half, y - 42, x + half, y + 36))
    return labels((0, 0, geo.WIDTH), grid, 2, taken)


def data() -> str:
    grid = heights()
    views = {
        "butun": dict(kutu=[0, 0, geo.WIDTH, geo.HEIGHT], resim="world-map.jpg", topraklar=NAMES, adlar=whole(grid))
    }
    for name, (left, top, wide) in geo.CLOSE_UPS.items():
        box = [left, top, wide, round(wide * geo.HEIGHT / geo.WIDTH, 1)]
        views[name.lower()] = dict(
            kutu=box, resim=f"world-map-{name.lower()}.jpg", adlar=labels((left, top, wide), grid, 3)
        )
    content = {
        "yerler": [
            dict(id=key, ad=name, toprak=land, tur=kind, x=x, y=y, onem=rank, metin=about)
            | ({"resim": SCENES[key]} if key in SCENES else {})
            for key, name, land, kind, (x, y), rank, about in PLACES
        ],
        "topraklar": [
            dict(ad=name, metin=about, kemer=arc, boy=size, resim=art,
                 sinir=[[round(x), round(y)] for x, y in geo.outline(geo.CORNERS[name])])
            for name, (about, arc, size, art) in LANDS.items()
        ],
        "sular": [dict(ad=name, kemer=arc, boy=size) for name, arc, size in WATERS],
        "yolculuk": JOURNEYS,
        "cizim": views,
    }  # fmt: skip
    return json.dumps(content, ensure_ascii=False, separators=(",", ":")) + "\n"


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
    cities = whole(heights())
    out = [
        '<div class="world-map">',
        f'<img src="/art/world-map.jpg" width="{geo.WIDTH}" height="{geo.HEIGHT}" alt="" loading="lazy">',
        f'<svg viewBox="0 0 {geo.WIDTH} {geo.HEIGHT}" role="group" aria-label="Vaelthar haritası, altı toprak">',
        f'<path class="map-border" d="{borders()}"/>',
    ]
    for name, (x, y) in NAMES.items():
        about = LANDS[name][0]
        out.append(
            f'<a href="{page}#{name.lower()}" aria-label="{name}: {about}">'
            f'<path class="map-land" d="{path(geo.outline(geo.CORNERS[name]))}"/>'
            f'<text class="map-name" x="{x}" y="{y}">{name}</text>'
            f'<text class="map-about" x="{x}" y="{y + 28}">{about}</text>'
            + "".join(
                f'<text class="map-city{" is-small" if c["onem"] > 1 else ""}" x="{c["x"]:g}" y="{c["y"]:g}" text-anchor="{c["hiza"]}">{c["ad"]}</text>'
                for c in cities
                if c["toprak"] == name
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
    (DATA / "yerler.json").write_text(data(), encoding="utf-8", newline="\n")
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
