"""Vaelthar haritasının tek coğrafya kaydı: resmi çizen ve sayfaya yerleştiren araçlar aynı köşeleri kullanır.

Yerleşim KN02'ye uyar: kuzey Skarvheim, batı-güneybatı kıyısı Veradan, iç ve doğu Caerwen ile Asterion,
güney kıyısı Mirzahar, uzak doğu-güneydoğu Drael. Birim: 1600 × 1000'lik harita düzlemi.
"""

from __future__ import annotations

import math
import random

WIDTH, HEIGHT = 1600, 1000
TILT = 0.62  # resimde yükseklik bu oranla yukarı kayar

COAST_POINTS = [
    ("A", 318, 316), (None, 352, 250), (None, 430, 226), (None, 462, 152), (None, 548, 122), (None, 588, 150), (None, 604, 192), (None, 634, 150),
    (None, 664, 120), (None, 760, 84), (None, 846, 98), (None, 852, 150), (None, 886, 202), (None, 906, 136), (None, 912, 104), (None, 990, 76),
    (None, 1086, 104), (None, 1104, 190), (None, 1150, 200), (None, 1214, 168), ("F", 1246, 258),
    (None, 1330, 286), (None, 1392, 350), (None, 1318, 404), (None, 1382, 446), (None, 1366, 494), ("G", 1290, 520), (None, 1372, 556),
    (None, 1438, 530), (None, 1498, 598), (None, 1452, 668), (None, 1484, 744), (None, 1418, 806),
    (None, 1330, 794), (None, 1272, 852), (None, 1218, 806), ("K", 1172, 730),
    (None, 1128, 790), (None, 1134, 858), (None, 1052, 902), (None, 972, 872), (None, 930, 912), (None, 842, 920), (None, 806, 866),
    (None, 726, 896), (None, 650, 884), (None, 638, 816), ("O", 584, 742), (None, 562, 806),
    (None, 506, 852), (None, 412, 816), (None, 372, 752), (None, 318, 726), (None, 252, 744), (None, 196, 676),
    (None, 214, 604), (None, 150, 548), (None, 158, 470), (None, 222, 470), (None, 284, 436), (None, 214, 404), (None, 232, 346),
]  # fmt: skip
INNER_POINTS = {
    "a": (536, 366), "b": (792, 340), "e": (1012, 346), "f": (872, 452), "g": (742, 548), "c": (556, 574),
    "h": (1158, 586), "i": (958, 668), "j": (730, 676),
}  # fmt: skip
POINTS = {name or f"s{i}": (x, y) for i, (name, x, y) in enumerate(COAST_POINTS)} | INNER_POINTS
SHORE = [name or f"s{i}" for i, (name, _x, _y) in enumerate(COAST_POINTS)]

# yakın plan haritalarının kırpımı: sol, üst, en (boy her zaman en × 10/16)
CLOSE_UPS = {
    "Veradan": (110, 430, 660), "Skarvheim": (290, 20, 1000), "Caerwen": (490, 322, 430),
    "Asterion": (560, 240, 960), "Mirzahar": (520, 545, 720), "Drael": (1040, 500, 560),
}  # fmt: skip


def shore(first: str, last: str) -> list[str]:
    start, end = SHORE.index(first), SHORE.index(last)
    return SHORE[start:end] if start < end else SHORE[start:] + SHORE[:end]


CORNERS = {
    "Skarvheim": [*shore("A", "F"), "F", "e", "b", "a"],
    "Caerwen": ["a", "b", "f", "g", "c"],
    "Asterion": ["b", "e", *shore("F", "G"), "G", "h", "i", "j", "c", "g", "f"],
    "Veradan": [*shore("O", "A"), "A", "a", "c"],
    "Mirzahar": ["c", "j", "i", "h", *shore("K", "O"), "O"],
    "Drael": [*shore("G", "K"), "K", "h"],
}
ISLES = [
    (356, 128, 24), (404, 92, 13), (318, 172, 11), (520, 72, 17), (560, 50, 9), (1196, 82, 20), (1238, 116, 10),
    (1462, 372, 22), (1486, 408, 8), (120, 700, 18), (92, 660, 9), (1010, 954, 14), (1046, 938, 8), (700, 950, 11),
    (1536, 700, 15), (1512, 838, 20), (1556, 806, 9),
]  # fmt: skip


def edge(first: str, second: str) -> list[tuple[float, float]]:
    """İki köşe arasını tırtıklar; komşu topraklar aynı kenarı paylaşsın diye tohum kenardan gelir."""
    low, high = sorted((first, second))
    rng = random.Random(low + high)
    rough = 0.2 if first in SHORE and second in SHORE else 0.1

    def split(start, end, depth):
        if not depth:
            return [start]
        dx, dy = end[0] - start[0], end[1] - start[1]
        shift = rng.uniform(-rough, rough)
        middle = ((start[0] + end[0]) / 2 - dy * shift, (start[1] + end[1]) / 2 + dx * shift)
        return split(start, middle, depth - 1) + split(middle, end, depth - 1)

    line = [*split(POINTS[low], POINTS[high], 4), POINTS[high]]
    return (line if first == low else line[::-1])[:-1]


def outline(corners: list[str]) -> list[tuple[float, float]]:
    return [p for i, corner in enumerate(corners) for p in edge(corner, corners[(i + 1) % len(corners)])]


def isle(x: int, y: int, size: int) -> list[tuple[float, float]]:
    rng = random.Random(x)
    points = []
    for step in range(14):
        angle, radius = math.tau * step / 14, size * rng.uniform(0.6, 1.1)
        points.append((x + 1.35 * radius * math.cos(angle), y + 0.85 * radius * math.sin(angle)))
    return points
