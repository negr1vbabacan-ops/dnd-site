"""Vaelthar kıtasını yüksekliği, ışığı ve gölgesiyle çizer: PROJECT/art/world-map.jpg

    pip install numpy scipy numba pillow
    python tools/render_world_map.py            # yaklaşık bir dakika, 2400 × 1500
    python tools/render_world_map.py --taslak   # hızlı deneme, dosyayı --cikti ile ver

Dış görsel ya da yapay zekâ çıktısı kullanmaz; her şey world_map_geometry.py'deki köşelerden hesaplanır.
Yazılar resimde yoktur, build_world_map.py onları SVG olarak üstüne koyar.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
from pathlib import Path

import numpy as np
import world_map_geometry as geo
from numba import njit, prange
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

OUTPUT = Path(__file__).resolve().parents[1] / "PROJECT" / "art" / "world-map.jpg"
SCENE = OUTPUT.parents[1] / "harita" / "veri"
W, H = geo.WIDTH, geo.HEIGHT
PAGE = np.array([13, 11, 10], np.float32) / 255  # sayfa zemini; resmin kenarı buna erir

RIVERS = [
    # kuzey dağlarından Caerwen'in içinden geçip Korvath körfezine
    [(716, 262), (700, 330), (668, 400), (676, 462), (630, 520), (556, 574), (492, 600), (452, 648), (396, 668), (340, 700), (318, 730)],
    [(560, 330), (598, 398), (636, 430), (674, 458)],
    # Aurelion'un nehri
    [(470, 318), (440, 372), (424, 432), (418, 486), (448, 540), (492, 600)],
    # Asterion yaylasından Marhaal deltasına
    [(1120, 420), (1064, 470), (1040, 520), (984, 566), (958, 668), (930, 730), (946, 790), (900, 850), (886, 924), (880, 968)],
    [(860, 470), (900, 530), (984, 566)],
    [(990, 256), (940, 236), (904, 222), (884, 196)],
    [(1220, 640), (1290, 668), (1352, 720), (1380, 806)],
]  # fmt: skip
LAKES = [
    (1062, 474, 26, 12),
    (676, 462, 15, 8),
    (424, 436, 9, 6),
    (946, 760, 13, 7),
    (800, 830, 36, 13),
]  # sonuncu Pacelia lagünü
# (x, y, yarı en, yarı boy)
MARSHES = [(700, 514, 46, 22), (256, 692, 40, 26)]
# (noktalar, genişlik, yükseklik)
RANGES = [
    ([(420, 280), (520, 236), (640, 250), (740, 226), (800, 250)], 40, 74),
    ([(930, 262), (1020, 222), (1110, 262), (1180, 252)], 38, 70),
    ([(700, 160), (780, 142)], 26, 40),
    ([(970, 130), (1040, 146)], 26, 44),
    ([(1130, 372), (1204, 408), (1220, 470), (1180, 530)], 34, 58),
    ([(1290, 330), (1310, 360)], 22, 34),
    ([(372, 604), (420, 584), (468, 556)], 17, 34),
    ([(318, 396), (346, 470)], 22, 26),
    ([(664, 700), (712, 736), (716, 786)], 21, 28),
    ([(1060, 740), (1118, 700)], 24, 32),
    ([(1250, 580), (1330, 604), (1386, 572)], 24, 40),
    ([(1400, 700), (1416, 750)], 20, 30),
]
ROADS = [
    [(330, 690), (350, 640), (346, 566), (376, 520), (410, 500)],  # Korvath, Hargate, Aurelion
    [(330, 690), (392, 676), (452, 640), (528, 602)],  # Korvath, Karanlık Geçit, Threnn
    [(362, 660), (392, 622), (424, 592)],  # Draskeld patikası
    [(330, 690), (300, 640)],
    [(330, 690), (290, 700), (262, 690)],
    [(338, 700), (392, 716), (462, 756), (540, 752), (600, 710), (680, 672), (800, 700), (955, 690)],
    [(346, 566), (300, 524)],
    [(420, 490), (460, 540), (528, 602)],
    [(528, 602), (586, 566), (634, 534), (672, 556), (706, 576), (780, 590), (900, 560), (1010, 500), (1080, 462)],
    [(634, 534), (640, 470), (640, 424)],
    [(676, 470), (722, 438), (770, 392), (800, 330), (796, 304)],  # Cadryn'in eski taş yolu
    [(640, 416), (604, 392), (574, 372)],
    [(420, 470), (440, 400), (530, 330), (640, 316), (796, 304), (850, 270), (900, 222)],
    [(640, 316), (590, 280), (604, 214)],
    [(900, 560), (910, 640), (955, 690), (940, 770), (900, 840)],
    [(955, 690), (800, 800), (850, 812), (900, 840)],
    [(955, 690), (1040, 716), (1094, 716), (1160, 690), (1330, 694)],
    [(1330, 694), (1300, 750), (1262, 796)],
    [(1330, 694), (1390, 660), (1420, 634)],
]


# ---------------------------------------------------------------- gürültü


def value_noise(shape, cell, seed):
    rng = np.random.default_rng(seed)
    rows, cols = int(shape[0] / cell) + 4, int(shape[1] / cell) + 4
    grid = rng.random((rows, cols), dtype=np.float32)
    ys = np.arange(shape[0], dtype=np.float32) / cell + 1
    xs = np.arange(shape[1], dtype=np.float32) / cell + 1
    return sample_grid(grid, ys, xs)


@njit(parallel=True, fastmath=True, cache=True)
def sample_grid(grid, ys, xs):
    out = np.empty((ys.size, xs.size), np.float32)
    for r in prange(ys.size):
        j = int(ys[r])
        v = ys[r] - j
        v = v * v * v * (v * (v * 6 - 15) + 10)
        for c in range(xs.size):
            i = int(xs[c])
            u = xs[c] - i
            u = u * u * u * (u * (u * 6 - 15) + 10)
            top = grid[j, i] * (1 - u) + grid[j, i + 1] * u
            low = grid[j + 1, i] * (1 - u) + grid[j + 1, i + 1] * u
            out[r, c] = top * (1 - v) + low * v
    return out


def fbm(shape, cell, seed, octaves=5, ridged=False):
    total, weight, scale = np.zeros(shape, np.float32), 1.0, 0.0
    gate = 1.0
    for k in range(octaves):
        n = value_noise(shape, max(cell / 2**k, 1.01), seed + k * 17)
        if ridged:
            n = (1 - np.abs(2 * n - 1)) ** 2 * gate
            gate = np.clip(n * 1.8, 0, 1)
        total += n * weight
        scale += weight
        weight *= 0.5
    return total / scale


def smooth(low, high, value):
    t = np.clip((value - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- arazi


@njit(cache=True, fastmath=True)
def erode(h, hard, drops, seed):
    """Damla damla su aşındırması; vadileri ve sırt çizgilerini bu oyar."""
    np.random.seed(seed)
    rows, cols = h.shape
    for _ in range(drops):
        x, y = np.random.random() * (cols - 3) + 1, np.random.random() * (rows - 3) + 1
        if hard[int(y), int(x)] < 0.04:
            continue
        dx = dy = 0.0
        speed, water, load = 1.0, 1.0, 0.0
        for _step in range(48):
            i, j = int(x), int(y)
            u, v = x - i, y - j
            a, b, c, d = h[j, i], h[j, i + 1], h[j + 1, i], h[j + 1, i + 1]
            gx = (b - a) * (1 - v) + (d - c) * v
            gy = (c - a) * (1 - u) + (d - b) * u
            here = a * (1 - u) * (1 - v) + b * u * (1 - v) + c * (1 - u) * v + d * u * v
            dx, dy = dx * 0.08 - gx * 0.92, dy * 0.08 - gy * 0.92
            size = math.sqrt(dx * dx + dy * dy)
            if size < 1e-6:
                break
            dx, dy = dx / size, dy / size
            nx, ny = x + dx, y + dy
            if nx < 1 or ny < 1 or nx >= cols - 2 or ny >= rows - 2:
                break
            i2, j2 = int(nx), int(ny)
            u2, v2 = nx - i2, ny - j2
            new = (h[j2, i2] * (1 - u2) + h[j2, i2 + 1] * u2) * (1 - v2) + (
                h[j2 + 1, i2] * (1 - u2) + h[j2 + 1, i2 + 1] * u2
            ) * v2
            drop = here - new
            limit = max(drop, 0.02) * speed * water * 5
            if load > limit or drop < 0:
                give = min(load, -drop) if drop < 0 else (load - limit) * 0.3
                load -= give
            else:
                give = -min((limit - load) * 0.32, drop) * hard[j, i]
                load -= give
            h[j, i] += give * (1 - u) * (1 - v)
            h[j, i + 1] += give * u * (1 - v)
            h[j + 1, i] += give * (1 - u) * v
            h[j + 1, i + 1] += give * u * v
            speed = math.sqrt(max(speed * speed + drop * 3, 0.01))
            water *= 0.975
            x, y = nx, ny


def polygon_mask(points, scale=1):
    image = Image.new("L", (W * scale, H * scale))
    ImageDraw.Draw(image).polygon([(x * scale, y * scale) for x, y in points], fill=255)
    return np.asarray(image) > 127


def curve(points, step=2.0):
    """Köşelerden geçen yumuşak çizgi (Catmull-Rom)."""
    p = np.array([points[0], *points, points[-1]], float)
    out = []
    for i in range(1, len(p) - 2):
        n = max(int(np.hypot(*(p[i + 1] - p[i])) / step), 2)
        t = np.linspace(0, 1, n, endpoint=False)[:, None]
        out.append(
            0.5 * (2 * p[i] + (p[i + 1] - p[i - 1]) * t + (2 * p[i - 1] - 5 * p[i] + 4 * p[i + 1] - p[i + 2]) * t**2
                   + (3 * p[i] - p[i - 1] - 3 * p[i + 1] + p[i + 2]) * t**3)
        )  # fmt: skip
    return np.vstack([*out, p[-2:-1]])


def meander(points, seed, amount):
    line = curve(points)
    rng = np.random.default_rng(seed)
    n = len(line)
    wave = sum(np.sin(np.arange(n) * f + rng.uniform(0, 6.3)) * a for f, a in ((0.09, 1), (0.21, 0.55), (0.047, 0.9)))
    normal = np.gradient(line, axis=0)[:, ::-1] * (1, -1)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True) + 1e-6
    fade = np.minimum(np.arange(n), np.arange(n)[::-1]) / 12
    return line + normal * (wave * np.clip(fade, 0, 1) * amount)[:, None]


def distance_to(lines, scale=1):
    image = Image.new("L", (W * scale, H * scale), 255)
    draw = ImageDraw.Draw(image)
    for line in lines:
        draw.line([(float(x * scale), float(y * scale)) for x, y in line], fill=0, width=1)
    return ndi.distance_transform_edt(np.asarray(image)).astype(np.float32) / scale


def build_terrain():
    """1 birim = 1 hücre; yükseklik de aynı birimde."""
    shape = (H, W)
    land = polygon_mask(geo.outline(geo.SHORE))
    for spec in geo.ISLES:
        land |= polygon_mask(geo.isle(*spec))
    inside = ndi.distance_transform_edt(land).astype(np.float32)
    outside = ndi.distance_transform_edt(~land).astype(np.float32)
    crinkle = (fbm(shape, 26, 5) - 0.5) * 11
    shore = inside - outside + crinkle * np.exp(-(((inside + outside) / 14) ** 2))

    weights = {}
    warp_x, warp_y = (fbm(shape, 60, 31) - 0.5) * 46, (fbm(shape, 60, 47) - 0.5) * 46
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for name, corners in geo.CORNERS.items():
        mask = polygon_mask(geo.outline(corners)).astype(np.float32)
        dist = ndi.distance_transform_edt(mask < 0.5)
        soft = (1 / (1 + (dist / 9.0) ** 4)).astype(np.float32)
        weights[name] = ndi.map_coordinates(soft, [yy + warp_y * 0.4, xx + warp_x * 0.4], order=1, mode="nearest")
    total = sum(weights.values()) + 1e-9
    weights = {name: w / total for name, w in weights.items()}

    hills = fbm(shape, 70, 101)
    height = smooth(0, 30, shore) * 3.2 + smooth(0, 60, shore) * (hills - 0.3) * 13
    ridge = fbm(shape, 58, 211, 6, ridged=True)
    ridge_warped = ndi.map_coordinates(ridge, [yy + warp_y * 0.5, xx + warp_x * 0.5], order=1, mode="reflect")
    rough = np.zeros(shape, np.float32)
    for points, width, tall in RANGES:
        d = distance_to([curve(points)])
        d = d * (0.75 + fbm(shape, 34, int(points[0][0])) * 0.55)
        body = np.exp(-((d / width) ** 2))
        rough = np.maximum(rough, body)
        height += tall * body * (0.16 + 1.5 * ridge_warped)
    height *= smooth(-2, 26, shore)
    # Mirzahar: teras teras kızıl kaya
    step = 5.0
    terraced = (np.floor(height / step) + smooth(0.55, 1.0, (height / step) % 1)) * step
    height += (terraced - height) * weights["Mirzahar"] * smooth(9, 15, height) * 0.85
    erode(height, np.clip(rough * 1.3 + 0.12, 0, 1) * (1 - 0.6 * weights["Mirzahar"]), 420_000, 7)

    rivers = [meander(points, i + 3, 3.4) for i, points in enumerate(RIVERS)]
    return dict(shore=shore, height=height, rough=rough, weights=weights, rivers=rivers, xx=xx, yy=yy)


# ---------------------------------------------------------------- nesneler (ağaç, yapı)


@njit(cache=True, fastmath=True)
def stamp_trees(h, color, kind_map, trees, scale):
    """trees: x, y, yarıçap, boy, r, g, b, tür (0 iğne yapraklı, 1 geniş yapraklı)"""
    rows, cols = h.shape
    ground = h.copy()
    for n in range(trees.shape[0]):
        x, y, radius, tall, r, g, b, kind, lift = trees[n]
        cx, cy, rr = x * scale, y * scale, radius * scale
        if not (0 <= int(cy) < rows and 0 <= int(cx) < cols):
            continue
        base = ground[int(cy), int(cx)] + lift
        for j in range(max(int(cy - rr), 0), min(int(cy + rr) + 2, rows)):
            for i in range(max(int(cx - rr), 0), min(int(cx + rr) + 2, cols)):
                q = math.sqrt((i - cx) ** 2 + (j - cy) ** 2) / rr
                if q >= 1:
                    continue
                if kind == 0:
                    top = base + tall * (1 - q) * (0.86 + 0.14 * math.cos(q * 16))
                    tone = 0.72 + 0.5 * (1 - q)
                else:
                    lump = 0.12 * math.sin(i * 2.1 / scale + n) * math.sin(j * 2.3 / scale + n * 2)
                    top = base + tall * (0.45 + 0.55 * math.sqrt(1 - q * q) + lump)
                    tone = 0.62 + 0.5 * math.sqrt(1 - q * q)
                if top > h[j, i]:
                    h[j, i] = top
                    color[j, i, 0], color[j, i, 1], color[j, i, 2] = r * tone, g * tone, b * tone
                    kind_map[j, i] = 1


@njit(cache=True, fastmath=True)
def stamp_box(h, color, kind_map, x, y, half_w, half_d, wall, roof, angle, base, tone, roof_tone, shape, scale):
    """shape: 0 beşik çatı, 1 düz dam, 2 yuvarlak kule + külah, 3 kubbe, 4 kırık kule"""
    rows, cols = h.shape
    cx, cy = x * scale, y * scale
    a, b = half_w * scale, half_d * scale
    reach = int(max(a, b) * 1.5) + 2
    ca, sa = math.cos(angle), math.sin(angle)
    for j in range(max(int(cy) - reach, 0), min(int(cy) + reach + 1, rows)):
        for i in range(max(int(cx) - reach, 0), min(int(cx) + reach + 1, cols)):
            u, v = (i - cx) * ca + (j - cy) * sa, -(i - cx) * sa + (j - cy) * ca
            t = roof_tone
            if shape >= 2:
                q = math.sqrt(u * u + v * v) / a
                if q > 1:
                    continue
                if shape == 2:
                    top = base + wall + roof * (1 - q)
                elif shape == 3:
                    top = base + wall + roof * math.sqrt(1 - q * q)
                else:
                    turn = math.atan2(v, u)
                    tooth = 0.10 if math.sin(turn * 7 + x) > 0 else 0.0
                    top = base + wall * (0.80 + tooth + 0.10 * math.sin(turn + x))
                    if q < 0.66:
                        top = base + wall * 0.55
            else:
                if abs(u) > a or abs(v) > b:
                    continue
                top = base + wall + (roof * (1 - abs(v) / b) if shape == 0 else 0.0)
            if top > h[j, i]:
                h[j, i] = top
                kind_map[j, i] = 2
                for k in range(3):
                    color[j, i, k] = t[k]
                    color[j, i, k + 3] = tone[k]


@njit(parallel=True, fastmath=True, cache=True)
def shadows(h, dx, dy, rise, steps):
    rows, cols = h.shape
    out = np.empty((rows, cols), np.float32)
    for j in prange(rows):
        for i in range(cols):
            x, y, z = float(i), float(j), h[j, i] + 0.15
            worst = -9.0
            for s in range(1, steps):
                stride = 1.0 + s * 0.03
                x += dx * stride
                y += dy * stride
                z += rise * stride
                a, b = int(x), int(y)
                if a < 0 or b < 0 or a >= cols or b >= rows or z > 130:
                    break
                worst = max(worst, (h[b, a] - z) / (1 + s * 0.05))
            t = min(max((worst + 0.25) / 1.3, 0.0), 1.0)
            out[j, i] = 1 - t
    return out


@njit(parallel=True, fastmath=True, cache=True)
def project(h, lit, wall, kind_map, tilt, scale):
    """Güneyden ve yukarıdan bakan eğik izdüşüm; önden arkaya, sütun sütun."""
    rows, cols = h.shape
    out = np.zeros((rows, cols, 3), np.float32)
    for i in prange(cols):
        edge = rows
        for j in range(rows - 1, -1, -1):
            top = int(j - h[j, i] * scale * tilt)
            if top >= edge:
                continue
            top = max(top, 0)
            is_wall = kind_map[j, i] == 2 and edge - top > 2
            for r in range(top, edge):
                if is_wall and r > top:
                    out[r, i] = wall[j, i]
                else:
                    out[r, i] = lit[j, i]
            edge = top
            if edge <= 0:
                break
    return out


# ---------------------------------------------------------------- kentler

STONE, SLATE, TIMBER, THATCH = (0.52, 0.46, 0.38), (0.25, 0.27, 0.31), (0.33, 0.24, 0.17), (0.40, 0.31, 0.19)
SAND, CLAY, ASH, MOSS = (0.72, 0.58, 0.40), (0.55, 0.30, 0.18), (0.34, 0.32, 0.31), (0.26, 0.30, 0.19)
WHITE, TILE, COPPER = (0.66, 0.63, 0.58), (0.44, 0.21, 0.14), (0.27, 0.42, 0.40)


def towns():
    """Yapılar (x, y, yarı en, yarı boy, duvar, çatı, açı, duvar rengi, çatı rengi, biçim) ve ışıklar (x, y, yükseklik, güç)."""
    rng = np.random.default_rng(12)
    boxes, lights, mounds, afloat = [], [], [], []

    def town(cx, cy, count, spread, wall, roof, shape=0, size=3.2, squash=0.6, lamp=0.5, avoid=0.0):
        for _ in range(count):
            r, a = spread * max(math.sqrt(rng.random()), avoid), rng.uniform(0, math.tau)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a) * squash
            s = size * rng.uniform(0.7, 1.25)
            shade = rng.uniform(0.8, 1.15)
            boxes.append((x, y, s, s * 0.68, s * rng.uniform(0.9, 1.5), s * 0.8, rng.choice([0, 0.25, -0.3, 1.45]),
                          [c * shade for c in wall], [c * shade for c in roof], shape))  # fmt: skip
            if rng.random() < lamp:
                lights.append((x + rng.uniform(-1, 1), y + s * 0.7, s * 0.5, rng.uniform(0.35, 0.8)))

    def tower(x, y, r, tall, cone, wall, roof, shape=2, lamp=1.0):
        boxes.append((x, y, r, r, tall, cone, 0.0, wall, roof, shape))
        if lamp:
            lights.append((x, y + r, tall * 0.72, lamp))

    def ring(cx, cy, rx, ry, wall, roof, count, tall=6):
        for k in range(count):
            a = math.tau * k / count
            x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
            along = math.atan2(ry * math.cos(a), -rx * math.sin(a))
            half = math.pi * (rx + ry) / 2 / count * 1.12
            boxes.append((x, y, half, 0.9, tall * 0.62, 0, along, wall, roof, 1))
            if k % 3 == 0:
                boxes.append((x, y, 1.9, 1.9, tall, 2.2, 0.0, wall, roof, 2))

    # Aurelion: tepede taht kalesi Caelmont, eteğinde surlu kent
    mounds.append((406, 474, 21, 13))
    ring(406, 484, 37, 22, STONE, SLATE, 18)
    town(406, 486, 54, 33, STONE, TILE, avoid=0.45)
    for x, y, r, t, c in ((406, 468, 5.2, 30, 15), (396, 471, 3.4, 22, 11), (417, 471, 3.4, 23, 11),
                          (390, 478, 2.6, 14, 8), (423, 479, 2.6, 14, 8), (402, 478, 2.4, 17, 9), (411, 478, 2.4, 18, 9)):  # fmt: skip
        tower(x, y, r, t, c, STONE, SLATE, lamp=0.9)
    # Korvath: nehir ağzında liman, çan kulesi
    ring(338, 696, 25, 13, STONE, SLATE, 12)
    town(338, 697, 34, 23, TIMBER, SLATE, lamp=0.7)
    town(322, 712, 12, 12, TIMBER, THATCH, lamp=0.7)
    tower(340, 689, 3.6, 24, 9, STONE, SLATE)
    tower(325, 700, 2.4, 14, 6, STONE, SLATE)
    # Hrafnvik: fiyordun başında uzun evler ve klan salonu
    mounds.append((902, 198, 15, 6))
    town(900, 206, 22, 26, TIMBER, (0.50, 0.50, 0.52), size=3.8, lamp=0.8)
    boxes.append((902, 194, 11, 5.4, 7, 10, 0.0, TIMBER, (0.36, 0.33, 0.31), 0))
    lights.extend([(896, 200, 3, 1.0), (902, 200, 4, 1.2), (908, 200, 3, 1.0)])
    tower(921, 199, 2.4, 13, 6, TIMBER, SLATE)
    # Lethariel: dev ağaçların arasında meclis
    town(640, 416, 20, 24, TIMBER, MOSS, size=2.7, lamp=0.9)
    for x, y in ((630, 404), (652, 408), (640, 422)):
        tower(x, y, 2.4, 13, 7, TIMBER, MOSS)
    # Astravel: göl kıyısında gözlemevi kubbeleri
    mounds.append((1100, 448, 20, 10))
    town(1100, 460, 34, 30, WHITE, SLATE, lamp=0.7)
    tower(1100, 442, 7.4, 13, 8, WHITE, COPPER, 3, 1.1)
    tower(1086, 450, 4.0, 15, 4.4, WHITE, COPPER, 3)
    tower(1114, 450, 4.0, 18, 4.4, WHITE, COPPER, 3)
    tower(1123, 443, 2.3, 27, 9, WHITE, SLATE)
    tower(1077, 443, 2.3, 23, 9, WHITE, SLATE)
    # Marhaal: deltada düz damlı liman, kubbeler ve ince kuleler
    town(912, 848, 60, 34, SAND, SAND, 1, 3.4, 0.55, lamp=0.6)
    town(868, 852, 18, 15, SAND, CLAY, 1, 3.0, lamp=0.6)
    tower(914, 838, 5.6, 8, 6.4, SAND, (0.72, 0.50, 0.24), 3)
    tower(932, 846, 3.6, 7, 4.2, SAND, COPPER, 3)
    for x, y in ((902, 836), (926, 836), (894, 850)):
        tower(x, y, 1.5, 21, 4, SAND, CLAY)
    # Ashkeld: yıkık eski başkent
    ring(1330, 694, 34, 18, ASH, ASH, 11, 5)
    town(1330, 694, 34, 30, ASH, (0.27, 0.25, 0.25), 1, 3.6, lamp=0.12)
    for x, y, r, t in ((1330, 684, 5.6, 30), (1316, 690, 3.6, 18), (1346, 692, 3.6, 23), (1354, 702, 2.8, 13)):
        tower(x, y, r, t, 0, ASH, ASH, 4, 0)

    def pier(x, y, length, angle, wide=0.9):
        """Suya uzanan ahşap iskele."""
        step = length / 2
        afloat.append(
            (x + math.cos(angle) * step, y + math.sin(angle) * step, step, wide, 1.3, 0, angle, TIMBER, THATCH, 1)
        )

    for x, y, length, angle in (
        (312, 731, 15, 2.0), (325, 737, 16, 1.7), (299, 738, 14, 2.4),
        (893, 196, 10, -2.0), (886, 204, 9, -2.6),
        (872, 884, 15, 2.0), (896, 890, 15, 1.6), (924, 886, 14, 1.3), (850, 872, 12, 2.4),
        (606, 198, 10, -1.7), (598, 202, 9, -2.2), (1262, 806, 13, 1.7), (1252, 802, 12, 2.2),
    ):  # fmt: skip
        pier(x, y, length, angle)

    # --- Veradan ---
    # Threnn: üç yolun kavşağı, surlu han kenti
    ring(528, 604, 20, 11, STONE, SLATE, 10, 5)
    town(528, 604, 26, 18, STONE, SLATE, size=2.8, lamp=0.7)
    tower(528, 598, 3.0, 15, 7, STONE, SLATE)
    # Hargate: iki tepe arasında Üç Kemerli Kapı
    mounds.extend([(330, 556, 9, 9), (364, 556, 9, 9)])
    for x in (338, 344, 350, 356):
        boxes.append((x, 560, 1.5, 1.7, 11, 0, 0.0, STONE, SLATE, 1))
    boxes.append((347, 559, 11, 1.4, 13, 3, 0.0, STONE, SLATE, 0))
    lights.extend([(341, 562, 3, 0.8), (347, 562, 3, 0.8), (353, 562, 3, 0.8)])
    town(347, 572, 14, 13, STONE, TILE, size=2.5, lamp=0.7)
    # Gravehold: eski cüce ocağının üstünde, tüten bacalar
    mounds.append((296, 510, 17, 9))
    town(296, 522, 22, 17, (0.36, 0.33, 0.31), (0.28, 0.25, 0.24), 1, 3.2, lamp=0.8)
    for x, y, t in ((286, 512, 17), (297, 508, 21), (308, 513, 16)):
        tower(x, y, 1.7, t, 0, (0.36, 0.31, 0.28), ASH, 2, 1.1)
    # Ember Stacks: Aurelion'un ocak mahallesi
    town(452, 500, 12, 10, TIMBER, (0.30, 0.22, 0.19), size=2.4, lamp=1.0)
    for x, y, t in ((446, 497, 13), (453, 494, 16), (460, 499, 12)):
        tower(x, y, 1.2, t, 0, (0.42, 0.27, 0.21), ASH, 2, 1.3)
    # Draskeld: Wetholt Sırtı'nda dağ kalesi
    mounds.append((428, 582, 15, 26))
    ring(428, 586, 11, 6, ASH, SLATE, 8, 8)
    for x, y, t in ((428, 580, 17), (421, 584, 12), (436, 584, 13)):
        tower(x, y, 2.5, t, 4, ASH, SLATE, lamp=1.2)
    # Saltholm: vinç kuleleri ve baraka sıraları
    for k in range(9):
        boxes.append((286 + (k % 3) * 7, 646 + (k // 3) * 5, 2.7, 1.3, 3, 1.6, 0.0, TIMBER, THATCH, 0))
    for x, y in ((282, 628), (300, 624), (316, 632)):
        tower(x, y, 1.1, 13, 0, TIMBER, TIMBER, 2, 0.9)
        boxes.append((x + 2.5, y, 4.2, 0.6, 14, 0, 0.3, TIMBER, TIMBER, 1))
    lights.extend([(288, 650, 1, 0.8), (296, 655, 1, 0.8)])
    # Hallwyn Manastırı: revaklı avlu ve çan kulesi
    for x, y, a, b in ((392, 722, 9, 2), (392, 734, 9, 2), (383, 728, 2, 6), (401, 728, 2, 6)):
        boxes.append((x, y, a, b, 5, 3, 0.0 if a > b else 0.0, STONE, SLATE, 0 if a > b else 1))
    tower(384, 721, 2.2, 15, 7, STONE, SLATE)
    lights.append((392, 736, 3, 0.8))
    # Marrowfen: kazıklar üstünde evler ve tahta köprüler
    for k in range(13):
        a, q = k * 2.4, 4.4 * math.sqrt(k + 0.5)
        x, y = 258 + q * math.cos(a) * 1.35, 692 + q * math.sin(a) * 0.8
        afloat.append((x, y, 2.3, 1.7, 4.2, 2.3, 0.3 * (k % 3 - 1), TIMBER, THATCH, 0))
        lights.append((x, y + 1.7, 2.6, 0.7))
    for x, y, a in ((250, 690, 0.1), (266, 694, -0.2), (258, 700, 1.4)):
        pier(x - 6, y, 13, a, 0.6)
    # Karanlık Geçit: dere kıyısında değirmen
    boxes.append((394, 684, 4.0, 2.7, 6, 4, 0.2, STONE, SLATE, 0))
    lights.append((394, 687, 2.5, 1.0))
    # Hollowmere
    town(462, 762, 11, 13, TIMBER, THATCH, size=2.6)

    # --- Skarvheim ---
    # Stillgard: çıplak yamaçta manastır, dışında çadır kampı
    mounds.append((640, 304, 12, 8))
    for x, y, a, b in ((640, 300, 8, 2.2), (633, 305, 2.4, 4.4), (647, 305, 2.4, 4.4)):
        boxes.append((x, y, a, b, 6, 3.4, 0.0, STONE, SLATE, 0 if a > b else 1))
    tower(640, 299, 2.6, 17, 8, STONE, SLATE)
    for k in range(9):
        boxes.append((618 + (k % 3) * 5, 318 + (k // 3) * 4, 1.9, 1.9, 0.4, 3.4, 0.0, THATCH, THATCH, 2))
    # Tolmund: dev ortak ambar ve sur
    ring(796, 306, 19, 11, TIMBER, SLATE, 10, 5)
    boxes.append((796, 302, 10, 5, 9, 8, 0.0, TIMBER, (0.42, 0.36, 0.30), 0))
    town(796, 311, 12, 13, TIMBER, SLATE, size=2.5, lamp=0.9)
    # Skaldholm: fiyort başında uzun salonlar
    for x, y, a in ((604, 212, 0.1), (590, 217, -0.25), (619, 217, 0.3), (606, 224, 0.0)):
        boxes.append((x, y, 7.2, 2.8, 4.5, 5, a, TIMBER, (0.38, 0.35, 0.32), 0))
        lights.extend([(x - 2, y + 2.8, 2, 0.8), (x + 2, y + 2.8, 2, 0.8)])
    town(606, 222, 14, 24, TIMBER, SLATE, size=2.2, lamp=0.6)
    # kuzey adaları: demirci ocakları ve balıkçı evleri
    for x, y, forge in ((356, 128, 1), (404, 92, 1), (520, 72, 1), (1196, 82, 0), (1238, 116, 0), (318, 172, 0)):
        town(x, y, 7, 11, TIMBER, SLATE, size=2.3, lamp=1.0)
        if forge:
            tower(x + 3, y - 2, 1.5, 10, 0, (0.36, 0.30, 0.27), ASH, 2, 1.6)

    # --- Caerwen ---
    # Brannoch Mill: nehir değirmenleri ve kereste yığınları
    town(574, 374, 10, 13, TIMBER, THATCH, size=3.0, lamp=0.8)
    for k in range(6):
        boxes.append(
            (558 + k * 3.2, 384 + (k % 2) * 3, 1.2, 3.4, 1.6, 0.8, 0.5, (0.46, 0.34, 0.20), (0.52, 0.38, 0.22), 0)
        )
    # Cadryn Geçidi: yosunlu taş kemerler
    for x, y in ((700, 453), (716, 442), (734, 428), (752, 410)):
        for side in (-3.6, 3.6):
            boxes.append((x + side, y, 1.3, 1.3, 12, 0, 0.5, (0.40, 0.42, 0.34), MOSS, 1))
        boxes.append((x, y, 5.2, 1.3, 14, 0, 0.0, (0.40, 0.42, 0.34), MOSS, 1))
    # Greywood Lodge: ormandaki tek büyük ev
    boxes.append((812, 420, 8, 3.2, 7, 5, 0.0, STONE, SLATE, 0))
    boxes.append((805, 424, 3, 4, 7, 4, 0.0, TIMBER, SLATE, 1))
    lights.extend([(808, 424, 3, 1.1), (814, 424, 3, 1.1), (818, 424, 3, 1.1)])
    # Ilaurea: nehrin iki yakasında, kimsenin yönetmediği şehir
    town(634, 530, 40, 24, STONE, (0.34, 0.33, 0.24), size=2.8, lamp=0.8)
    tower(640, 522, 4.2, 9, 5, WHITE, COPPER, 3)

    # --- Asterion ---
    # Kalloros: beyaz kuleler ve gözlemevi kubbeleri; Ismara yanı başında
    town(706, 578, 22, 18, WHITE, SLATE, size=2.6, lamp=0.8)
    for x, y, q, t in ((706, 570, 4.6, 12), (696, 575, 2.6, 15), (716, 575, 2.6, 18), (702, 582, 2.0, 11)):
        tower(x, y, q, t, q, WHITE, COPPER, 3)
    town(738, 594, 26, 13, (0.50, 0.44, 0.38), TILE, size=2.3, lamp=0.9)
    # Memoria Vault: kayalık adada dev arşiv
    mounds.append((1462, 370, 15, 9))
    for half, t in ((11, 7), (8, 14), (5, 21)):
        boxes.append((1462, 369, half, half * 0.62, t, 0, 0.0, (0.46, 0.44, 0.42), SLATE, 1))
    lights.extend([(1456, 376, 4, 0.9), (1462, 376, 4, 1.1), (1468, 376, 4, 0.9)])

    # --- Mirzahar ---
    # Pacelia: lagünün kıyısında ak evler, suyun içinde çan kulesi
    town(800, 806, 38, 28, WHITE, (0.62, 0.55, 0.46), 1, 3.0, 0.32, lamp=0.6)
    tower(786, 806, 3.0, 7, 3.6, WHITE, COPPER, 3)
    afloat.append((804, 828, 5.5, 3.8, 1.6, 0, 0.0, STONE, SAND, 1))
    afloat.append((804, 826, 2.2, 2.2, 24, 6, 0.0, WHITE, COPPER, 2))
    afloat.append((804, 819, 0.9, 6, 1.8, 0, 0.0, STONE, SAND, 1))
    lights.append((804, 828, 21, 1.4))
    # Tessarim: üç kanalın ortasında bahçeli vaha
    town(958, 688, 46, 28, SAND, CLAY, 1, 2.9, 0.6, lamp=0.6)
    tower(966, 682, 2.3, 17, 3, SAND, COPPER)
    tower(946, 684, 3.4, 6, 4, SAND, (0.72, 0.50, 0.24), 3)
    # Anouvar: kayalık platoda rüzgâr bacaları
    mounds.append((1094, 704, 24, 24))
    town(1094, 706, 30, 19, SAND, CLAY, 1, 2.9, lamp=0.9)
    for x, y in ((1082, 700), (1090, 697), (1099, 698), (1107, 702), (1094, 708)):
        boxes.append((x, y, 1.2, 1.2, 11, 0, 0.0, SAND, CLAY, 1))

    # --- Drael ---
    # Rothek: kıyıda küçük kılavuz yerleşimi, sis çanı
    town(1262, 794, 18, 15, TIMBER, (0.30, 0.27, 0.25), size=2.7, lamp=0.9)
    tower(1268, 788, 1.5, 13, 3, TIMBER, SLATE)
    # Sunken Kethmar: suyun üstünde kalan sütunlar ve çan kulesi
    for _ in range(34):
        a, q = rng.uniform(0, math.tau), 24 * math.sqrt(rng.random())
        x, y = 1420 + q * math.cos(a) * 1.3, 824 + q * math.sin(a) * 0.6
        if rng.random() < 0.6:
            afloat.append((x, y, 1.1, 1.1, rng.uniform(3, 9), 0, 0.0, (0.40, 0.42, 0.40), MOSS, 4))
        else:
            afloat.append((x, y, 3.2, 2.2, rng.uniform(1, 3), 0, rng.uniform(0, 1.5), (0.34, 0.37, 0.36), MOSS, 1))
    afloat.append((1424, 822, 2.7, 2.7, 20, 7, 0.0, (0.42, 0.43, 0.40), MOSS, 2))

    # yollardaki adsız köyler
    for x, y, wall, roof in (
        (230, 590, TIMBER, THATCH), (560, 192, TIMBER, SLATE), (1130, 214, TIMBER, SLATE), (780, 596, STONE, SLATE),
        (916, 556, WHITE, SLATE), (1290, 306, WHITE, SLATE), (1040, 838, SAND, CLAY), (1206, 684, ASH, ASH),
        (480, 440, TIMBER, THATCH), (690, 844, SAND, CLAY), (1010, 412, WHITE, SLATE), (250, 380, TIMBER, THATCH),
    ):  # fmt: skip
        town(x, y, 9, 11, wall, roof, 1 if wall in (SAND, ASH) else 0, 2.7, lamp=0.6)
    # Hollowspire: ovada tek başına, içi boş dev kule
    tower(1424, 626, 7.0, 84, 0, (0.42, 0.39, 0.37), ASH, 4, 0)
    for k in range(6):
        a = math.tau * k / 6 + 0.3
        tower(
            1424 + 8.6 * math.cos(a), 626 + 8.6 * math.sin(a), 2.2, 34 + 9 * (k % 2), 7, (0.36, 0.33, 0.32), ASH, 2, 0
        )
    # taşlaşmış kalıntılar: yarısı gömülü dev kaburga sıraları
    for cx, cy, n, tall in ((1262, 640, 6, 42), (1398, 742, 5, 30), (1090, 636, 4, 26)):
        for k in range(n):
            t = tall * (1 - 0.16 * abs(k - (n - 1) / 2))
            for side in (-1, 1):
                for part in range(12):
                    bend = part / 11
                    out = side * t * 0.40 * math.cos(bend * 1.35)
                    if side > 0 and (k * 7 + n) % 3 == 0 and part > 6:
                        continue  # ucu kırılmış kaburga
                    x = cx + (k - n / 2) * 11 + out * 0.35
                    boxes.append((x, cy + out, 1.9 - bend * 0.8, 1.9, t * math.sin(bend * 1.35), 1.0, 0.0,
                                  (0.44, 0.40, 0.35), (0.60, 0.55, 0.47), 3))  # fmt: skip
    return boxes, lights, mounds, afloat


# ---------------------------------------------------------------- boya


def paint(terrain, scale):
    zoom = lambda a, order=1: ndi.zoom(a, scale, order=order, mode="nearest", grid_mode=True)
    shape = (H * scale, W * scale)
    xx, yy = terrain["xx"], terrain["yy"]
    height, shore = terrain["height"].copy(), terrain["shore"]
    w = terrain["weights"]
    boxes, lights, mounds, afloat = towns()
    for x, y, radius, tall in mounds:
        bump = np.exp(-(((xx - x) / radius) ** 2 + ((yy - y) / (radius * 0.72)) ** 2))
        height = height * (1 - bump * 0.7) + bump * tall

    river = np.full((H, W), 99, np.float32)
    for line in terrain["rivers"]:
        grow = np.linspace(1.0, 2.9, len(line))
        image = distance_to([line])
        nearest = np.clip(((xx - line[0, 0]) ** 2 + (yy - line[0, 1]) ** 2) ** 0.5 / 380, 0, 1)
        river = np.minimum(river, image - (grow[0] + (grow[-1] - grow[0]) * nearest))
    for x, y, rx, ry in LAKES:
        lake = (np.sqrt(((xx - x) / rx) ** 2 + ((yy - y) / ry) ** 2) - 1) * ry + (fbm((H, W), 14, 71) - 0.5) * 5
        river = np.minimum(river, lake)
    wet = np.zeros((H, W), np.float32)
    pools = fbm((H, W), 11, 811, 3)
    for x, y, rx, ry in MARSHES:
        inside = 1 - np.sqrt(((xx - x) / rx) ** 2 + ((yy - y) / ry) ** 2)
        wet = np.maximum(wet, smooth(0, 0.35, inside))
        river = np.where(
            (inside > 0.02) & (shore > 1), np.minimum(river, (0.47 - pools) * 40 + 3 * (1 - inside)), river
        )
    pits = np.zeros((H, W), np.float32)
    for x, y, q in ((298, 632, 13), (278, 636, 8), (316, 640, 8)):  # Saltholm'un basamaklı tuz ocakları
        dig = np.clip(1 - np.sqrt((xx - x) ** 2 + ((yy - y) / 0.65) ** 2) / q, 0, 1)
        pits = np.maximum(pits, dig)
    valley = np.where(wet > 0, 0.12, smooth(0, 26, river))
    height = height * (0.12 + 0.88 * valley)
    height -= np.floor(np.clip(pits * 6, 0, 5)) * 0.9
    height = np.where(pits > 0, np.maximum(height, 0.2), height)
    slope = np.hypot(*np.gradient(ndi.gaussian_filter(height, 0.7)))

    detail = fbm(shape, 9 * scale, 301, 4)
    h = zoom(height, 3).astype(np.float32)
    rough = zoom(terrain["rough"])
    h += (detail - 0.5) * (1.2 + 5.5 * smooth(0.15, 0.7, rough))
    shore_big = zoom(shore, 1) + (fbm(shape, 7 * scale, 77, 3) - 0.5) * 3.2
    water = shore_big < 0
    river_big = zoom(ndi.gaussian_filter(river, 0.8)) + (fbm(shape, 5 * scale, 78, 2) - 0.5) * 0.9
    stream = (river_big < 0) & ~water
    h[water] = 0
    h = np.maximum(h, 0)
    h[stream] = np.maximum(h[stream] - 0.8, 0)

    # zemin renkleri
    mottled = fbm(shape, 46 * scale, 401, 5)[..., None]
    fine = fbm(shape, 5 * scale, 402, 3)[..., None]
    tones = {  # koyu, açık
        "Skarvheim": ((0.30, 0.31, 0.32), (0.62, 0.64, 0.67)),
        "Caerwen": ((0.10, 0.14, 0.08), (0.22, 0.27, 0.13)),
        "Asterion": ((0.23, 0.26, 0.27), (0.38, 0.40, 0.38)),
        "Veradan": ((0.24, 0.23, 0.13), (0.47, 0.40, 0.22)),
        "Mirzahar": ((0.52, 0.34, 0.18), (0.80, 0.60, 0.36)),
        "Drael": ((0.15, 0.14, 0.14), (0.31, 0.28, 0.26)),
    }
    color = np.zeros((*shape, 6), np.float32)
    mix = smooth(0.3, 0.7, mottled * 0.7 + fine * 0.3)
    big = {name: zoom(value)[..., None] for name, value in w.items()}
    for name, (dark, light) in tones.items():
        color[..., :3] += big[name] * (
            np.array(dark, np.float32) + (np.array(light) - np.array(dark)).astype(np.float32) * mix
        )

    # tarlalar: Veradan ovası ve Asterion vadileri
    rng = np.random.default_rng(4)
    seeds = np.stack([rng.uniform(0, H, 5200), rng.uniform(0, W, 5200)], 1)
    grid = np.stack(np.mgrid[0 : H * 2, 0 : W * 2], -1).reshape(-1, 2) / 2 + 0.25
    gap, which = cKDTree(seeds * (1, 1)).query(grid, k=2, workers=-1)
    plot = rng.random(5200)[which[:, 0]].reshape(H * 2, W * 2).astype(np.float32)
    hedge = (gap[:, 1] - gap[:, 0]).reshape(H * 2, W * 2).astype(np.float32)
    flat = smooth(0.42, 0.16, slope) * smooth(5, 16, shore) * smooth(1.5, 5, river)
    patchy = smooth(0.46, 0.6, fbm((H, W), 75, 55, 3))
    farm_small = (
        flat * patchy * np.clip(w["Veradan"] * 1.1 + w["Asterion"] * 0.55, 0, 1) * smooth(0.25, 0.1, terrain["rough"])
    )
    factor = scale / 2
    up = lambda a, order: ndi.zoom(a, factor, order=order, mode="nearest", grid_mode=True) if factor != 1 else a
    plot, hedge = up(plot, 0)[..., None], up(hedge, 1)[..., None]
    crop = np.array((0.36, 0.30, 0.13), np.float32) + plot * np.array((0.34, 0.24, 0.10), np.float32)
    crop = np.where((plot * 7) % 1 < 0.3, crop * np.array((0.55, 0.72, 0.6), np.float32), crop)
    turn = (plot * 53 % 1) * math.pi
    along = zoom(xx)[..., None] * np.cos(turn) + zoom(yy)[..., None] * np.sin(turn)
    crop *= 1 + 0.13 * np.sin(along * 4.2)  # saban izleri
    crop *= 0.62 + 0.38 * smooth(0.1, 0.9, hedge)
    farm = zoom(farm_small)[..., None] * 0.85
    color[..., :3] = color[..., :3] * (1 - farm) + crop * farm

    # kumul dalgaları
    dune = np.sin((zoom(yy) * 0.75 + zoom(xx) * 0.22 + (fbm(shape, 60 * scale, 91, 3) - 0.5) * 70) * 0.95)
    sandy = (
        big["Mirzahar"][..., 0]
        * smooth(0.3, 0.1, rough)
        * smooth(4, 22, zoom(river))
        * smooth(0.4, 0.6, mottled[..., 0])
    )
    h += dune * sandy * 0.5 * (~water)
    # kaya ve kar
    big_slope = zoom(slope)
    rock = (smooth(0.55, 1.25, big_slope + (detail - 0.5) * 0.6))[..., None]
    rock_color = (
        0.17 + 0.16 * fine + big["Mirzahar"] * np.array((0.30, 0.14, 0.03), np.float32) + big["Skarvheim"] * 0.05
    )
    color[..., :3] = color[..., :3] * (1 - rock) + rock_color * np.array((1.06, 1.0, 0.94), np.float32) * rock
    band = ((h / 2.6 + detail * 1.4) % 1 < 0.42)[..., None] * big["Mirzahar"] * rock * 0.22
    color[..., :3] *= 1 - band
    line_ = 40 - 37 * big["Skarvheim"][..., 0] + 40 * big["Mirzahar"][..., 0] + 30 * big["Drael"][..., 0]
    snow = smooth(0, 9, h - line_ + (detail - 0.5) * 16) * smooth(1.5, 0.75, big_slope) * smooth(0, 9, shore_big)
    snow = np.maximum(snow, smooth(30, 46, h) * big["Skarvheim"][..., 0] * smooth(2.4, 1.1, big_slope))[..., None]
    color[..., :3] = color[..., :3] * (1 - snow) + np.array((0.86, 0.88, 0.92), np.float32) * snow

    # nehir kıyısı yeşili, kumsal
    lush = smooth(13, 1, zoom(river))[..., None] * np.clip(big["Mirzahar"] * 1.2 + big["Veradan"] * 0.5, 0, 1)
    color[..., :3] = color[..., :3] * (1 - lush * 0.75) + np.array((0.17, 0.22, 0.09), np.float32) * lush * 0.75
    beach = smooth(5.5, 1.0, shore_big)[..., None] * (1 - rock) * 0.6
    beach_tone = np.array((0.50, 0.42, 0.30), np.float32) * (1 - 0.45 * big["Drael"]) * (1 - 0.15 * big["Skarvheim"])
    color[..., :3] = color[..., :3] * (1 - beach) + beach_tone * beach

    bog = zoom(wet)[..., None] * 0.7
    color[..., :3] = color[..., :3] * (1 - bog) + np.array((0.17, 0.18, 0.09), np.float32) * (0.7 + 0.7 * fine) * bog
    salt = smooth(0.02, 0.2, zoom(pits))[..., None] * 0.85
    color[..., :3] = color[..., :3] * (1 - salt) + np.array((0.80, 0.77, 0.72), np.float32) * (0.8 + 0.3 * fine) * salt
    roads = zoom(distance_to([meander(points, i + 40, 2.2) for i, points in enumerate(ROADS)]))
    road = (smooth(1.35, 0.5, roads) * (~water) * (~stream))[..., None] * 0.62
    color[..., :3] = color[..., :3] * (1 - road) + np.array((0.62, 0.52, 0.36), np.float32) * road

    # kor çatlakları (yalnız Drael)
    crack = fbm(shape, 40 * scale, 601, 4, ridged=True)
    ember = smooth(0.80, 0.90, crack) * smooth(0.55, 0.95, big["Drael"][..., 0]) * smooth(12, 30, shore_big)
    ember *= smooth(0.44, 0.6, fbm(shape, 90 * scale, 602, 2)) * smooth(0.5, 0.2, rough)
    h -= smooth(0.68, 0.88, crack) * smooth(0.5, 0.95, big["Drael"][..., 0]) * 1.6 * (~water)
    h = np.maximum(h, 0)

    kind_map = np.zeros(shape, np.uint8)
    farmsteads(boxes, lights, farm_small, height)
    trees = plant(terrain, height, slope, river, boxes)
    bare, bare_color = h.copy(), color[..., :3].copy()
    stamp_trees(h, color, kind_map, trees, scale)
    # yapıların altındaki zemini düzle, sonra kondur
    standing = []
    for x, y, half_w, half_d, wall, roof, angle, tone, roof_tone, kind in sorted(boxes, key=lambda b: b[1]):
        j, i = min(max(int(y), 0), H - 1), min(max(int(x), 0), W - 1)
        if shore[j, i] < 0.5 or river[j, i] < 0.3:
            continue
        standing.append((x, y, half_w, half_d, wall, roof, angle, tone, roof_tone, kind, float(height[j, i])))
        if roof_tone is MOSS and half_w > 4:
            continue  # Cadryn'in lentosu: yükseklik haritası altı boş taş çizemez, yalnız 3B'de durur
        stamp_box(h, color, kind_map, x, y, half_w, half_d, wall, roof, float(angle), float(height[j, i]),
                  np.array(tone, np.float32), np.array(roof_tone, np.float32), kind, scale)  # fmt: skip
    afloat += bridges(river, shore)
    standing += [(*box, 0.0) for box in afloat]
    for x, y, half_w, half_d, wall, roof, angle, tone, roof_tone, kind in afloat:
        stamp_box(h, color, kind_map, x, y, half_w, half_d, wall, roof, float(angle), 0.0,
                  np.array(tone, np.float32), np.array(roof_tone, np.float32), kind, scale)  # fmt: skip
    built = kind_map == 2
    water, stream = water & ~built, stream & ~built
    export = dict(h=bare, color=bare_color, trees=trees, boxes=standing, height=height)
    return dict(export=export, h=h, color=color, kind=kind_map, water=water, stream=stream, shore=shore_big, ember=ember,
                lights=[(x, y, z + float(height[int(y), int(x)]), p) for x, y, z, p in lights])  # fmt: skip


def farmsteads(boxes, lights, farm, height):
    """Tarlaların arasına tek tek çiftlikler."""
    rng = np.random.default_rng(31)
    for x, y in zip(rng.uniform(5, W - 5, 1500), rng.uniform(5, H - 5, 1500), strict=True):
        if farm[int(y), int(x)] > 0.5 and rng.random() < 0.55:
            s = rng.uniform(1.6, 2.3)
            boxes.append((x, y, s, s * 0.65, s, s * 0.8, rng.uniform(0, 1.5), TIMBER, THATCH, 0))
            if rng.random() < 0.6:
                lights.append((x, y + s, 1, 0.5))


def bridges(river, shore):
    """Yolun nehri kestiği her yere taş köprü."""
    out = []
    for index, points in enumerate(ROADS):
        line = meander(points, index + 40, 2.2)
        wet = [river[int(y), int(x)] < 0.5 and shore[int(y), int(x)] > 2 for x, y in line]
        start = None
        for i, over in enumerate([*wet, False]):
            if over and start is None:
                start = i
            elif not over and start is not None:
                a, b = line[max(start - 1, 0)], line[min(i, len(line) - 1)]
                half = math.hypot(*(b - a)) / 2
                if half < 14:
                    x, y = (a + b) / 2
                    angle = math.atan2(b[1] - a[1], b[0] - a[0])
                    out.append((x, y, half + 1.2, 1.4, 2.6, 0, angle, STONE, (0.50, 0.44, 0.36), 1))
                start = None
    return out


def plant(terrain, height, slope, river, boxes):
    rng = np.random.default_rng(77)
    w, shore = terrain["weights"], terrain["shore"]
    clump = fbm((H, W), 48, 501, 4)
    density = (
        w["Caerwen"] * smooth(0.28, 0.46, clump) * 1.0
        + w["Skarvheim"] * smooth(0.47, 0.58, clump) * 0.8
        + w["Veradan"] * smooth(0.55, 0.64, clump) * 0.75
        + w["Asterion"] * smooth(0.55, 0.65, clump) * 0.6
        + w["Mirzahar"] * smooth(12, 2, river) * 0.3
        + w["Drael"] * 0.012
    )
    density *= smooth(4, 10, shore) * smooth(1.0, 2.2, river) * smooth(0.95, 0.5, slope) * smooth(30, 18, height)
    for x, y, rx, ry in MARSHES:
        density *= (
            smooth(0.3, 1.15, np.sqrt(((terrain["xx"] - x) / rx) ** 2 + ((terrain["yy"] - y) / ry) ** 2)) * 0.9 + 0.1
        )
    for line in ROADS:
        density *= smooth(1.5, 4.5, distance_to([curve(line)]))
    keep = np.ones((H, W), np.float32)
    for box in boxes:
        x, y = int(box[0]), int(box[1])
        keep[max(y - 4, 0) : y + 8, max(x - 4, 0) : x + 5] = 0
    density *= keep
    xs, ys = rng.uniform(4, W - 4, 90_000), rng.uniform(4, H - 4, 90_000)
    chosen = rng.random(90_000) < density[ys.astype(int), xs.astype(int)]
    out = []
    for x, y in zip(xs[chosen], ys[chosen], strict=True):
        j, i = int(y), int(x)
        land = max(w, key=lambda name: w[name][j, i])
        s, t = rng.uniform(0.75, 1.25), rng.uniform(0.8, 1.2)
        if land == "Skarvheim":
            row = (2.3 * s, 8.2 * s, 0.15 * t, 0.19 * t, 0.17 * t, 0)
        elif land == "Caerwen":
            tone = (0.15, 0.21, 0.08) if rng.random() < 0.72 else (0.30, 0.25, 0.09)
            row = (3.5 * s, 9.5 * s, tone[0] * t, tone[1] * t, tone[2] * t, 1 if rng.random() < 0.7 else 0)
        elif land == "Mirzahar":
            row = (2.0 * s, 5.5 * s, 0.22 * t, 0.26 * t, 0.10 * t, 1)
        elif land == "Drael":
            row = (1.4 * s, 5.0 * s, 0.13, 0.12, 0.12, 0)
        else:
            row = (2.5 * s, 6.8 * s, 0.19 * t, 0.22 * t, 0.10 * t, 1 if rng.random() < 0.6 else 0)
        out.append((x, y, *row, 0))
    # Lethariel'in kadim ağaçları
    for x, y in ((618, 398), (662, 398), (640, 386), (612, 424), (668, 426)):
        for _ in range(26):
            r, a, t = 9.5 * math.sqrt(rng.random()), rng.uniform(0, math.tau), rng.uniform(0.75, 1.25)
            top = 20 * math.sqrt(1 - (r / 11) ** 2)
            out.append((x + r * math.cos(a), y + r * math.sin(a), 3.6, 6, 0.24 * t, 0.27 * t, 0.10 * t, 1, top))
    return np.array(sorted(out, key=lambda t: t[1]), np.float32)


def light(scene, scale):
    h, color = scene["h"], scene["color"]
    gy, gx = np.gradient(h, 1 / scale)
    size = np.sqrt(gx**2 + gy**2 + 1)
    # güneş batı-kuzeybatıda ve alçakta
    sx, sy, sz = -0.70, -0.30, 0.64
    sun = np.clip((-gx * sx - gy * sy + sz) / size, 0, None)
    flat_dir = math.hypot(sx, sy)
    cast = shadows(h.astype(np.float32), sx / flat_dir, sy / flat_dir, sz / flat_dir / scale, 46 * scale)
    cast = ndi.gaussian_filter(cast, 0.5 * scale / 2)
    small = ndi.zoom(h, 0.25, order=1)
    pit = ndi.zoom(ndi.gaussian_filter(small, 1.6 * scale / 2), 4, order=1, mode="nearest", grid_mode=True)[
        : h.shape[0], : h.shape[1]
    ]
    ambient = 0.86 / (1 + np.clip(pit - h, 0, None) * 0.22)
    sky = np.array((0.36, 0.40, 0.50), np.float32)
    gold = np.array((1.42, 1.16, 0.82), np.float32)
    lit = color[..., :3] * (sky * ambient[..., None] + gold * (sun * cast)[..., None])
    wall = color[..., 3:] * (sky * 0.9 + gold * 0.30 * (0.35 + 0.65 * cast)[..., None])

    # deniz ve tatlı su
    shape = h.shape
    depth = np.clip(-scene["shore"], 0, None)
    swell = fbm(shape, 18 * scale, 701, 4)
    deep, shelf = np.array((0.026, 0.044, 0.052), np.float32), np.array((0.085, 0.165, 0.170), np.float32)
    sea = deep + (shelf - deep) * np.exp(-depth / 26)[..., None]
    sea *= (0.72 + 0.56 * swell)[..., None]
    wobble = depth + (fbm(shape, 30 * scale, 702, 3) - 0.5) * 7
    contour = np.zeros(shape, np.float32)
    for at, power in ((7, 0.42), (15, 0.26), (26, 0.16), (40, 0.10)):
        contour += np.exp(-(((wobble - at) / 0.75) ** 2)) * power
    gilt = np.array((0.85, 0.667, 0.357), np.float32)
    sea += gilt * (contour * (0.55 + 0.6 * swell))[..., None] * 0.95
    foam = np.exp(-depth / 1.3) * 0.5
    sea = sea * (1 - foam[..., None]) + np.array((0.80, 0.68, 0.45), np.float32) * foam[..., None]
    sea *= (0.6 + 0.4 * cast)[..., None]
    lit[scene["water"]] = sea[scene["water"]]
    lit[scene["stream"]] = (np.array((0.17, 0.22, 0.24), np.float32) * (0.6 + 0.8 * swell)[..., None])[scene["stream"]]
    lit += (np.array((1.5, 0.52, 0.14), np.float32) * scene["ember"][..., None]) * (~scene["water"])[..., None]
    return lit, wall


def glow(image, points, scale):
    """Pencere ışıkları: küçük parlak çekirdek ve geniş sıcak hale."""
    rows, cols = image.shape[:2]
    core = np.zeros((rows, cols), np.float32)
    for x, y, z, power in points:
        j, i = int((y - z * geo.TILT) * scale), int(x * scale)
        if 1 <= j < rows - 1 and 1 <= i < cols - 1:
            core[j - 1 : j + 1, i - 1 : i + 1] += power
    near = ndi.gaussian_filter(core, 0.55 * scale)
    small = core.reshape(rows // 4, 4, cols // 4, 4).mean((1, 3))
    far = ndi.zoom(ndi.gaussian_filter(small, 5.5 * scale / 4), 4, order=1, mode="nearest", grid_mode=True)
    warm = np.array((1.0, 0.60, 0.24), np.float32)
    image += warm * np.clip(near * 15, 0, 2.2)[..., None] + warm * np.clip(far * 34, 0, 0.55)[..., None]
    return image


# x, y, boy, yön
SHIPS = [
    (236, 800, 1.25, -1), (150, 786, 0.9, -1), (806, 966, 1.2, 1), (1120, 938, 1.0, 1),
    (846, 62, 0.95, 1), (1420, 250, 1.0, -1), (96, 392, 1.0, 1),
    (286, 756, 0.42, 1), (322, 762, 0.5, -1), (346, 752, 0.38, 1),  # Korvath limanı
]  # fmt: skip


def ships(image, scale):
    """Kanonda gemi yolu olan kıyılara birkaç yelkenli."""
    layer = Image.new("RGBA", (W * scale, H * scale))
    draw = ImageDraw.Draw(layer)
    for x, y, s, way in SHIPS:
        p = lambda *pts: [((x + way * a * s) * scale, (y + b * s) * scale) for a, b in pts]
        draw.line(p((-22, 6), (-12, 5.4)), fill=(190, 168, 120, 60), width=scale)
        draw.line(p((-25, 8.6), (-11, 7.6)), fill=(190, 168, 120, 44), width=scale)
        draw.polygon(p((-11, 0), (-12, -3), (-8, -1), (8, -1), (13, -3.6), (9, 5), (-8, 5)), fill=(104, 72, 46, 255))
        draw.line(p((-11, 0), (10, 0)), fill=(150, 108, 62, 255), width=max(scale // 2, 1))
        for mast, tall in ((-5, 15), (4, 19)):
            draw.line(p((mast, 0), (mast, -tall)), fill=(74, 54, 36, 255), width=scale)
            draw.polygon(
                p(
                    (mast - 4.6, -tall + 1.5),
                    (mast + 3.4, -tall + 1),
                    (mast + 5.4, -tall * 0.5),
                    (mast + 3.6, -3),
                    (mast - 5, -3.4),
                    (mast - 3, -tall * 0.5),
                ),
                fill=(196, 168, 122, 255),
            )
            draw.polygon(
                p(
                    (mast - 4.6, -tall + 1.5),
                    (mast - 1, -tall + 1.3),
                    (mast + 0.6, -tall * 0.5),
                    (mast - 1.2, -3.2),
                    (mast - 5, -3.4),
                    (mast - 3, -tall * 0.5),
                ),
                fill=(140, 112, 78, 255),
            )
    over = np.asarray(layer, np.float32) / 255
    return image * (1 - over[..., 3:]) + over[..., :3] ** 1.6 * over[..., 3:]


def export_scene(scene, folder, scale):
    """Aynı araziyi tarayıcıdaki 3B harita (PROJECT/harita) için yazar."""
    folder.mkdir(parents=True, exist_ok=True)
    part, water = scene["export"], scene["water"]
    # kıyı altı: su yüzeyi 0'da, taban dışarı doğru alçalır
    bed = -7.5 * (1 - np.exp(-np.clip(-scene["shore"], 0, None) / 24))
    h = np.where(water, bed - 0.25, np.maximum(part["h"], 0.35))
    rows, cols = 626, 1001
    yy, xx = np.meshgrid(np.linspace(0, h.shape[0] - 1, rows), np.linspace(0, h.shape[1] - 1, cols), indexing="ij")
    grid = ndi.map_coordinates(ndi.gaussian_filter(h, 0.35 * scale), [yy, xx], order=1, mode="nearest")
    packed = np.clip((grid + 8) / 120 * 65535, 0, 65535).astype("<u2")
    # soldaki komşudan fark, önce alt sonra üst baytlar: aynı veri yarı boyda sıkışır
    steps = np.diff(packed, axis=1, prepend=np.uint16(0)).astype("<u2").tobytes()
    (folder / "yukseklik.bin.gz").write_bytes(gzip.compress(steps[::2] + steps[1::2], 9, mtime=0))

    small = ndi.zoom(h, 0.25, order=1)
    pit = np.clip(ndi.gaussian_filter(small, 0.8 * scale) - small, 0, None)
    shade = ndi.zoom(1 / (1 + pit * 0.10), 4, order=1, mode="nearest", grid_mode=True)[..., None]
    image = Image.fromarray((np.clip(part["color"] * shade, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
    image.resize((4096, 2560), Image.LANCZOS).save(folder / "zemin.webp", quality=82, method=6)
    image.resize((2048, 1280), Image.LANCZOS).save(folder / "zemin-kucuk.webp", quality=80, method=6)
    gy, gx = np.gradient(ndi.gaussian_filter(np.where(water, 0, h), 0.45 * scale), 1 / scale)
    size = np.sqrt(gx**2 + gy**2 + 1)
    normal = np.stack([-gx / size, 1 / size, -gy / size], -1) * 0.5 + 0.5
    image = Image.fromarray((normal * 255).astype(np.uint8))
    image.resize((2560, 1600), Image.LANCZOS).save(folder / "egim.jpg", quality=84, subsampling=0, optimize=True)
    masks = np.stack([scene["ember"], np.zeros_like(scene["ember"]), scene["stream"].astype(np.float32)], -1)
    image = Image.fromarray((np.clip(masks, 0, 1) * 255).astype(np.uint8))
    image.resize((2048, 1280), Image.LANCZOS).save(folder / "maske.jpg", quality=80, subsampling=0, optimize=True)

    def tone(c):
        return "".join(f"{round(min(max(v, 0), 1) ** (1 / 2.2) * 255):02x}" for v in c)

    def rounded(*values):
        return [round(float(v), 2) for v in values]

    data = {
        # x, y, yarıçap, boy, taban, tür, renk
        "agaclar": [[*rounded(t[0], t[1], t[2], t[3], part["height"][int(t[1]), int(t[0])] + t[8]), int(t[7]), tone(t[4:7])]
                    for t in part["trees"]],
        # x, y, yarı en, yarı boy, duvar, çatı, açı, taban, biçim, duvar rengi, çatı rengi
        "yapilar": [[*rounded(b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[10]), b[9], tone(b[7]), tone(b[8])]
                    for b in part["boxes"]],
        "isiklar": [rounded(*light_) for light_ in scene["lights"]],
        "gemiler": SHIPS,
        "yollar": [[rounded(*p) for p in meander(points, i + 40, 2.2)[::3]] for i, points in enumerate(ROADS)],
    }  # fmt: skip
    (folder / "sahne.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def finish(image):
    rows, cols = image.shape[:2]
    # sis: kıyıların dışında ve kenarlarda
    yy, xx = np.mgrid[0:rows, 0:cols].astype(np.float32)
    nx, ny = np.abs(xx / cols * 2 - 1), np.abs(yy / rows * 2 - 1)
    away = smooth(0.80, 1.0, (nx**7 + ny**7) ** (1 / 7))[..., None]
    # alçak güneş batıdan: doğuya ve kenarlara doğru koyulur
    dusk = 1.06 - 0.24 * (xx / cols) - 0.26 * smooth(0.45, 1.05, np.hypot(nx, ny))
    image = np.clip(image, 0, None) * dusk[..., None]
    # ton: parlaklığı sıkıştır, sıcak tut
    image = image * 0.86
    image = image * (1 + image / 2.2) / (1 + image)
    image = np.clip(image * 1.3, 0, 1) ** (1 / 1.5)
    grey = image @ np.array((0.3, 0.59, 0.11), np.float32)
    image = grey[..., None] + (image - grey[..., None]) * 0.96
    image *= np.array((1.04, 0.99, 0.92), np.float32)
    image = image * (1 - away) + PAGE * away
    return Image.fromarray((np.clip(image, 0, 1) * 255).astype(np.uint8))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--taslak", action="store_true")
    parser.add_argument("--cikti", type=Path, default=OUTPUT)
    args = parser.parse_args()
    scale = 2 if args.taslak else 4
    terrain = build_terrain()
    scene = paint(terrain, scale)
    export_scene(scene, SCENE if not args.taslak else args.cikti.with_suffix(""), scale)
    lit, wall = light(scene, scale)
    image = project(scene["h"], lit, wall, scene["kind"], geo.TILT, scale)
    image = ships(glow(image, scene["lights"], scale), scale)
    picture = finish(image)
    save = dict(quality=84, optimize=True, progressive=True)
    picture.resize((W, H) if args.taslak else (2400, 1500), Image.LANCZOS).save(args.cikti, **save)
    print(args.cikti)
    for name, (left, top, wide) in geo.CLOSE_UPS.items():
        box = [round(v * scale) for v in (left, top, left + wide, top + wide * H / W)]
        close = picture.crop(box).resize((1800, 1125), Image.LANCZOS)
        path = args.cikti.with_name(f"{args.cikti.stem}-{name.lower()}.jpg")
        close.save(path, **{**save, "quality": 80})
        print(path)


if __name__ == "__main__":
    main()
