"""Masadaki haritayı mürekkeple çizilmiş eski bir harita gibi çizer: PROJECT/art/ink-map*.jpg

    python tools/render_ink_map.py                       # bütün kıta ve altı yakın çizim, yaklaşık iki dakika
    python tools/render_ink_map.py --yalniz veradan --cikti /tmp/deneme   # tek resim, hızlı deneme
    python tools/build_art_webp.py                       # ardından WebP kopyaları

Dış görsel ya da yapay zekâ çıktısı kullanmaz; kıyı, dağ, nehir ve yollar world_map_geometry.py'den,
ağaçlar 3B haritanın verisinden gelir. Şehirler, işaretler ve adlar resimde bilerek yoktur: oyuncunun bilmediği
yer sis incelince de görünmesin diye onları ekrana room-minimap.js, yalnız bilinenler için koyar.
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

import numpy as np
import world_map_geometry as geo
from PIL import Image, ImageChops, ImageDraw, ImageFilter

PROJECT = Path(__file__).resolve().parents[1] / "PROJECT"
ART = PROJECT / "art"
WIDE, TALL = 2400, 1500
FINE = 2  # resim iki kat büyük çizilip küçültülür

INK = (52, 32, 22)
SEA, SHOAL = (50, 62, 86), (72, 86, 108)
PAPER = {
    "Skarvheim": (186, 168, 146), "Caerwen": (142, 118, 84), "Asterion": (160, 130, 97),
    "Veradan": (163, 129, 92), "Mirzahar": (184, 142, 96), "Drael": (124, 99, 84),
}  # fmt: skip


def blend(low, high, share):
    return tuple(round(a + (b - a) * share) for a, b in zip(low, high, strict=True))


def curve(points, step=2.5):
    """Köşelerden geçen yumuşak çizgi (Catmull-Rom)."""
    ends = [points[0], *points, points[-1]]
    out = []
    for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:], strict=False):
        count = max(2, int(math.dist(b, c) / step))
        for k in range(count):
            t = k / count
            out.append(
                tuple(
                    0.5
                    * (2 * q + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t * t + (3 * q - p - 3 * r + s) * t * t * t)
                    for p, q, r, s in zip(a, b, c, d, strict=True)
                )
            )
    return [*out, points[-1]]


def rough(start, end, rng, depth, shift):
    """Elle çizilmiş gibi tırtıklı çizgi."""
    if not depth:
        return [start, end]
    k = rng.uniform(-shift, shift)
    middle = (
        (start[0] + end[0]) / 2 - (end[1] - start[1]) * k,
        (start[1] + end[1]) / 2 + (end[0] - start[0]) * k,
    )
    return rough(start, middle, rng, depth - 1, shift)[:-1] + rough(middle, end, rng, depth - 1, shift)


def along(line, share):
    """Çizginin ``share`` oranındaki noktası."""
    spot = share * (len(line) - 1)
    i = min(int(spot), len(line) - 2)
    return tuple(a + (b - a) * (spot - i) for a, b in zip(line[i], line[i + 1], strict=True))


def distance(point, line):
    return min(math.dist(point, other) for other in line)


class Chart:
    """Haritanın bir kutusu; bütün konumlar 1600 × 1000'lik düzlemdedir."""

    def __init__(self, box):
        self.box = box
        self.scale = WIDE * FINE / box[2]
        self.size = (WIDE * FINE, TALL * FINE)

    def at(self, points):
        return [((x - self.box[0]) * self.scale, (y - self.box[1]) * self.scale) for x, y in points]

    def oval(self, x, y, a, b):
        """Merkezi ve yarı boyları verilen elipsin kutusu."""
        (left, top), (right, low) = self.at([(x - a, y - b), (x + a, y + b)])
        return left, top, right, low

    def seen(self, x, y, reach=70):
        left, top, wide = self.box
        return left - reach < x < left + wide + reach and top - reach < y < top + wide * TALL / WIDE + reach

    def noise(self, cell, seed):
        """0-1 arası yumuşak gürültü; bütün resimlerde aynı yere aynı değer düşer."""
        rng = np.random.default_rng(seed)
        grid = Image.fromarray((rng.random((int(1000 / cell) + 6, int(1600 / cell) + 6)) * 255).astype(np.uint8))
        left, top, wide = self.box
        crop = (left / cell + 2, top / cell + 2, (left + wide) / cell + 2, (top + wide * TALL / WIDE) / cell + 2)
        return grid.resize((WIDE, TALL), Image.BICUBIC, box=crop).resize(self.size, Image.BILINEAR)

    def blur(self, image, reach):
        """Geniş bulanıklık küçük kopyada yapılır."""
        small = image.resize((WIDE // 2, TALL // 2), Image.BILINEAR)
        return small.filter(ImageFilter.GaussianBlur(reach * self.scale / FINE / 2)).resize(self.size, Image.BILINEAR)

    # ------------------------------------------------------------ zemin

    def land(self, lakes=True):
        mask = Image.new("L", self.size, 0)
        draw = ImageDraw.Draw(mask)
        for corners in geo.CORNERS.values():
            draw.polygon(self.at(geo.outline(corners)), fill=255)
        for x, y, r in geo.ISLES:
            draw.ellipse(self.oval(x, y, r, r * 0.62), fill=255)
        for x, y, a, b in geo.LAKES if lakes else ():
            draw.ellipse(self.oval(x, y, a, b), fill=0)
        # Kıyının girintisi: bulanık kenar gürültüyle kesilir.
        soft = np.asarray(self.blur(mask, 2.6), np.float32) / 255
        rough_edge = (np.asarray(self.noise(7, 3), np.float32) / 255 - 0.5) * 0.62
        rough_edge += (np.asarray(self.noise(2.6, 4), np.float32) / 255 - 0.5) * 0.34
        return Image.fromarray(((soft + rough_edge * (1 - np.abs(2 * soft - 1))) > 0.5).astype(np.uint8) * 255)

    def ground(self, land):
        tint = Image.new("RGB", self.size, PAPER["Asterion"])
        draw = ImageDraw.Draw(tint)
        for name, corners in geo.CORNERS.items():
            draw.polygon(self.at(geo.outline(corners)), fill=PAPER[name])
        tint = self.blur(tint, 16)
        stain = (
            np.asarray(self.noise(70, 11), np.float32) / 255 * 0.55
            + np.asarray(self.noise(19, 12), np.float32) / 255 * 0.45
        )
        grain = np.asarray(self.noise(1.1, 13), np.float32) / 255
        light = (0.8 + 0.36 * stain + 0.09 * (grain - 0.5))[..., None]
        shore = np.asarray(self.blur(land, 5), np.float32)[..., None] / 255
        paper = np.asarray(tint, np.float32) * light * (0.72 + 0.28 * shore)
        wave = np.asarray(self.noise(26, 21), np.float32)[..., None] / 255
        fleck = np.asarray(self.noise(1.6, 22), np.float32)[..., None] / 255
        near = np.asarray(self.blur(land, 9), np.float32)[..., None] / 255
        sea = (
            np.array(SEA, np.float32) * (0.76 + 0.34 * wave + 0.22 * (fleck - 0.5)) * (1 - near)
            + np.array(SHOAL, np.float32) * near
        )
        return Image.fromarray(np.where(np.asarray(land)[..., None] > 0, paper, sea).clip(0, 255).astype(np.uint8))

    def shores(self, page, land):
        """Kıyının mürekkebi ve suyun üstünde onu izleyen ince çizgiler."""
        thick = max(3, round(0.55 * self.scale) | 1)
        edge = ImageChops.subtract(land.filter(ImageFilter.MaxFilter(min(thick, 15))), land)
        page.paste(INK, mask=edge)
        coast = self.land(lakes=False)
        for reach, strength in ((4, 95), (8, 55)):
            wide = np.asarray(self.blur(coast, reach), np.float32) / 255
            step = 0.0135 * 4 / reach
            ring = ((np.abs(wide - 0.13) < step) & (np.asarray(coast) == 0)).astype(np.uint8) * strength
            page.paste((158, 172, 186), mask=Image.fromarray(ring))

    # ------------------------------------------------------------ mürekkep

    def stroke(self, points, wide, color=INK):
        self.pen.line(self.at(points), fill=color, width=max(1, round(wide * self.scale)), joint="curve")

    def fill(self, points, color):
        self.pen.polygon(self.at(points), fill=color)

    def tone(self, x, y):
        """Noktanın kâğıt rengi."""
        px, py = self.at([(x, y)])[0]
        return self.paper.getpixel((min(max(int(px), 0), self.size[0] - 1), min(max(int(py), 0), self.size[1] - 1)))

    def dry(self, x, y):
        px, py = self.at([(x, y)])[0]
        inside = 0 <= px < self.size[0] and 0 <= py < self.size[1]
        return not inside or self.solid.getpixel((int(px), int(py))) > 0

    def river(self, points, seed):
        rng = random.Random(seed)
        bends = [points[0]]
        for a, b in zip(points, points[1:], strict=False):
            bends += rough(a, b, rng, 2, 0.13)[1:]
        line = curve(bends, 1.5)
        for extra, color in ((1.1, INK), (0, blend(SEA, SHOAL, 0.6))):
            for i, (a, b) in enumerate(zip(line, line[1:], strict=False)):
                wide = 1 + 2.4 * i / len(line) + extra
                if not self.dry(*b) and not self.dry(*a):
                    continue
                self.pen.ellipse(self.oval(*a, wide / 2, wide / 2), fill=color)
                self.stroke([a, b], wide, color)

    def road(self, points):
        line = curve(points, 1)
        gone = 0.0
        for a, b in zip(line, line[1:], strict=False):
            gone += math.dist(a, b)
            if gone < 4.2:
                continue
            gone = 0.0
            if self.dry(*b):
                self.pen.ellipse(self.oval(*b, 0.62, 0.62), fill=INK)

    def peak(self, x, y, high, rng):
        half = high * rng.uniform(0.5, 0.66)
        top = (x + rng.uniform(-0.1, 0.1) * high, y - high)
        left, right = (x - half, y + rng.uniform(-1, 1)), (x + half * rng.uniform(0.9, 1.15), y + rng.uniform(-1, 1))
        west, east = rough(left, top, rng, 4, 0.1), rough(top, right, rng, 4, 0.1)
        ridge = rough(top, (x + half * rng.uniform(0.02, 0.3), y + 1), rng, 4, 0.17)
        paper = self.tone(x, y)
        lit, dark = blend(paper, (236, 208, 172), 0.34), blend(paper, (74, 46, 34), 0.5)
        self.fill([*west, *east[1:]], lit)
        self.fill([*ridge, *east[::-1]], dark)
        self.fade([*west, *east[1:]], y - high * 0.3, y + 1.5)
        # Gölgeli yamacın taramaları ve aydınlık yamacın birkaç yarığı.
        for k in range(2, int(high / 2.6)):
            share = k / (high / 2.6)
            a, b = along(east, share * 0.94), along(ridge, min(share + 0.2, 1))
            stop = rng.uniform(0.35, 0.95)
            self.stroke(rough(a, (a[0] + (b[0] - a[0]) * stop, a[1] + (b[1] - a[1]) * stop), rng, 2, 0.12), 0.3)
        for _ in range(int(high / 9)):
            a = along(west, rng.uniform(0.35, 0.95))
            down = high * rng.uniform(0.14, 0.34)
            self.stroke(rough(a, (a[0] + down * rng.uniform(0.1, 0.5), a[1] + down), rng, 3, 0.16), 0.34)
        self.stroke(ridge, 0.5)
        self.stroke([*west, *east[1:]], 0.85)

    def fade(self, shape, top, low):
        """Dağın eteği kâğıda karışır."""
        left, right = min(p[0] for p in shape), max(p[0] for p in shape)
        (x0, y0), (x1, y1) = self.at([(left, top), (right, low)])
        box = tuple(max(0, min(round(v), most)) for v, most in zip((x0, y0, x1, y1), self.size * 2, strict=True))
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        size = (box[2] - box[0], box[3] - box[1])
        body = Image.new("L", size, 0)
        ImageDraw.Draw(body).polygon([(x - box[0], y - box[1]) for x, y in self.at(shape)], fill=255)
        rows = (np.arange(box[1], box[3], dtype=np.float32) - y0) / (y1 - y0)
        fall = np.repeat((rows * 255).astype(np.uint8)[:, None], size[0], axis=1)
        self.page.paste(self.paper.crop(box), box, ImageChops.multiply(body, Image.fromarray(fall)))

    def hill(self, x, y, wide, rng):
        crest = curve(
            [
                (x - wide, y + wide * 0.16),
                (x - wide * 0.45, y - wide * rng.uniform(0.12, 0.26)),
                (x, y - wide * rng.uniform(0.2, 0.36)),
                (x + wide * 0.6, y - wide * rng.uniform(0.02, 0.2)),
                (x + wide, y + wide * 0.22),
            ],
            2,
        )
        line = [(px, py + rng.uniform(-0.25, 0.25)) for px, py in crest]
        self.stroke(line, 0.55)
        # Tepenin sırtından inen yarıklar ve eteğindeki ikinci çizgi.
        for share in (0.3, 0.52, 0.66, 0.8):
            a = along(line, share + rng.uniform(-0.05, 0.05))
            down = wide * rng.uniform(0.1, 0.24)
            self.stroke(rough(a, (a[0] + down * (share - 0.25) * 2, a[1] + down), rng, 2, 0.15), 0.32)
        shift = wide * rng.uniform(0.3, 0.6)
        self.stroke([(px * 0.55 + x * 0.45 + shift, py * 0.8 + y * 0.2 + wide * 0.26) for px, py in line], 0.4)

    def tree(self, x, y, kind, rng):
        high = rng.uniform(4.6, 6.4)
        paper = self.tone(x, y)
        leaf, shade = blend(paper, (92, 84, 48), 0.42), blend(paper, (48, 36, 24), 0.6)
        self.stroke([(x, y), (x, y - high * 0.4)], 0.5)
        if kind:  # yapraklı
            r = high * 0.33
            crown = [
                (
                    x + math.cos(t * math.tau / 14) * r * rng.uniform(0.88, 1.1),
                    y - high * 0.62 + math.sin(t * math.tau / 14) * r * 1.16,
                )
                for t in range(14)
            ]
        else:  # iğne yapraklı
            r = high * 0.27
            crown = [
                (x - r, y - high * 0.2),
                (x - r * 0.45, y - high * 0.6),
                (x, y - high),
                (x + r * 0.45, y - high * 0.6),
                (x + r, y - high * 0.2),
            ]
        middle = [(x, min(p[1] for p in crown)), *[p for p in crown if p[0] >= x], (x, max(p[1] for p in crown))]
        self.fill(crown, leaf)
        middle.sort(key=lambda p: math.atan2(p[1] - (y - high * 0.55), p[0] - x))
        self.fill(middle, shade)
        self.stroke([*crown, crown[0]], 0.42)

    def dead_tree(self, x, y, rng):
        self.stroke([(x, y), (x + rng.uniform(-0.6, 0.6), y - 5)], 0.6)
        for side in (-1, 1):
            low = y - rng.uniform(2, 3.6)
            self.stroke([(x, low), (x + side * 1.9, low - 1.8)], 0.42)

    def reeds(self, x, y, rng):
        for k in (-1.4, 0, 1.4):
            self.stroke([(x + k, y), (x + k * 1.5, y - rng.uniform(2, 3.4))], 0.36)
        self.stroke([(x - 3, y + 0.6), (x + 3, y + 0.6)], 0.32)

    def dune(self, x, y, rng):
        wide = rng.uniform(7, 14)
        self.stroke(
            curve(
                [
                    (x - wide, y),
                    (x - wide * 0.2, y - wide * 0.24),
                    (x + wide * 0.3, y - wide * 0.06),
                    (x + wide, y - wide * 0.2),
                ],
                2,
            ),
            0.4,
        )

    def crack(self, x, y, rng):
        turn = rng.uniform(0, math.pi)
        reach = rng.uniform(6, 13)
        line = rough((x, y), (x + math.cos(turn) * reach, y + math.sin(turn) * reach * 0.6), rng, 3, 0.3)
        self.stroke(line, 0.5)
        a = along(line, 0.5)
        self.stroke(rough(a, (a[0] + rng.uniform(-4, 4), a[1] + 3), rng, 2, 0.3), 0.34)

    def draw(self):
        self.solid = self.land()
        page = self.ground(self.solid)
        self.shores(page, self.solid)
        self.paper = page.copy()
        self.page, self.pen = page, ImageDraw.Draw(page)
        for i, points in enumerate(geo.RIVERS):
            self.river(points, i)
        for points in geo.ROADS:
            self.road(points)
        for x, y, what, args in SIGHTS:
            sides = (-args[0], 0, args[0] * 1.4) if what == "hill" else (0,)  # tepe denize taşmaz
            if self.seen(x, y) and (what == "peak" or all(self.dry(x + side, y) for side in sides)):
                getattr(self, what)(x, y, *args, random.Random(f"{x:.2f}{y:.2f}"))
        return page.resize((WIDE, TALL), Image.LANCZOS)


# ---------------------------------------------------------------- arazinin üstünde duranlar


def inside(point, corners):
    x, y = point
    hit = False
    for (ax, ay), (bx, by) in zip(corners, corners[1:] + corners[:1], strict=True):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
    return hit


def scenery():
    """Dağ, tepe, ağaç, kumul: kuzeyden güneye sıralı, öndeki arkadakini örter."""
    rng = random.Random(7)
    lands = {name: geo.outline(corners) for name, corners in geo.CORNERS.items()}
    water = [p for river in geo.RIVERS for p in curve(river, 6)] + [(x, y) for x, y, *_ in geo.LAKES]
    roads = [p for road in geo.ROADS for p in curve(road, 6)]
    where = json.loads((PROJECT / "harita" / "veri" / "yerler.json").read_text(encoding="utf-8"))["yerler"]
    towns = [(place["x"], place["y"]) for place in where if place["tur"] != "dag"]
    peaks, sights = [], []
    for line, wide, high in geo.RANGES:
        spine = curve(line, 1)
        for i in range(0, len(spine), 9):
            for _ in range(3):
                off = rng.uniform(-1, 1)
                x, y = spine[i][0] + rng.uniform(-6, 6), spine[i][1] + off * wide * 0.8 + 8
                tall = min(high, 62) * rng.uniform(0.55, 0.95) * (1 - abs(off) * 0.4)
                if distance((x, y), towns) < 13 or distance((x, y), water) < 9:
                    continue
                if all(math.dist((x, y), p[:2]) > 8 for p in peaks):
                    peaks.append((x, y, tall))
    sights += [(x, y, "peak", (tall,)) for x, y, tall in peaks]
    feet = [(x, y - tall * 0.3) for x, y, tall in peaks]

    def free(x, y, gap):
        return distance((x, y), feet) > 17 and distance((x, y), water) > gap and distance((x, y), towns) > 9

    grown = {}
    data = json.loads((PROJECT / "harita" / "veri" / "sahne.json").read_text(encoding="utf-8"))
    for x, y, _wide, _high, _turn, kind, _color in data["agaclar"]:
        cell = (int(x / 4.4), int(y / 3.8))
        if cell in grown or not free(x, y, 4) or distance((x, y), roads) < 3:
            continue
        grown[cell] = True
        sights.append((x, y, "dead_tree", ()) if inside((x, y), lands["Drael"]) else (x, y, "tree", (kind,)))
    trees = [(x, y) for x, y, what, _ in sights if what != "peak"]
    open_ground = {
        "Veradan": ("hill", 46), "Asterion": ("hill", 60), "Skarvheim": ("hill", 34), "Caerwen": ("hill", 8),
        "Mirzahar": ("dune", 150), "Drael": ("crack", 60),
    }  # fmt: skip
    for name, (what, count) in open_ground.items():
        xs, ys = zip(*lands[name], strict=True)
        put = []
        for _ in range(count * 14):
            x, y = rng.uniform(min(xs), max(xs)), rng.uniform(min(ys), max(ys))
            gap = 20 if what == "hill" else 13
            if len(put) == count or not inside((x, y), lands[name]) or not free(x, y, 12):
                continue
            if distance((x, y), trees) < 6 or (put and distance((x, y), put) < gap):
                continue
            put.append((x, y))
            sights.append((x, y, what, (rng.uniform(9, 19),) if what == "hill" else ()))
    for x, y, a, b in geo.MARSHES:
        for _ in range(46):
            turn, far = rng.uniform(0, math.tau), math.sqrt(rng.random())
            sights.append((x + math.cos(turn) * a * far, y + math.sin(turn) * b * far, "reeds", ()))
    return sorted(sights, key=lambda sight: sight[1])


SIGHTS = scenery()


def main():
    boxes = {"": (0, 0, geo.WIDTH), **{f"-{land.lower()}": box for land, box in geo.CLOSE_UPS.items()}}
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--yalniz", help="yalnız bu toprak (veradan) ya da 'butun'")
    parser.add_argument("--cikti", type=Path, default=ART)
    args = parser.parse_args()
    for name, box in boxes.items():
        if args.yalniz and (name.lstrip("-") or "butun") != args.yalniz:
            continue
        path = args.cikti / f"ink-map{name}.jpg"
        Chart(box).draw().save(path, quality=84, optimize=True, progressive=True)
        print(path)


if __name__ == "__main__":
    main()
