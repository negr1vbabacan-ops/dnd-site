"""Lobideki dört kollu gotik şamdanı çizer: PROJECT/art/candelabrum.webp (kendi modelimiz, dış görsel yok).

    pip install numba pillow
    python tools/render_candelabrum.py        # yaklaşık bir dakika
    python tools/render_candelabrum.py .5     # hızlı yarı boy deneme; aynı dosyanın üstüne yazar

Mumlar resimde yoktur; onları ve alevleri ``PROJECT/room-candle.js`` çizer. Ölçü değişirse betiğin yazdığı mumluk
yerleri oradaki ``CANDLES`` satırına geçirilir.
"""

import sys
from math import atan2, cos, hypot, pi, sin, sqrt
from pathlib import Path

import numpy as np
from numba import njit, prange
from PIL import Image


# Birim: şamdanın kendi boyu; x sağ, y yukarı, z izleyiciye.
def chain(points, n=14):
    """Catmull-Rom: (x,y,z,r) noktalarından düzgün boru parçaları."""
    p = [np.array(q, float) for q in points]
    p = [2 * p[0] - p[1], *p, 2 * p[-1] - p[-2]]
    out = []
    for i in range(1, len(p) - 2):
        for t in np.linspace(0, 1, n, endpoint=False):
            a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
            out.append(
                0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t**3)
            )
    out.append(p[-2])
    return np.array(out)


def spiral(cx, cy, r0, r1, a0, a1, th0, th1, n=9):
    return [
        (
            cx + (r0 + (r1 - r0) * t) * cos(a0 + (a1 - a0) * t),
            cy + (r0 + (r1 - r0) * t) * sin(a0 + (a1 - a0) * t),
            0,
            th0 + (th1 - th0) * t,
        )
        for t in np.linspace(0, 1, n)
    ]


arms = [
    chain(
        [
            (0.10, 2.62, 0, 0.085),
            (0.34, 2.86, 0, 0.10),
            (0.66, 2.84, 0, 0.088),
            (0.86, 2.56, 0, 0.078),
            (1.12, 2.44, 0, 0.082),
            (1.36, 2.62, 0, 0.078),
            (1.40, 2.86, 0, 0.07),
        ]
    ),
    chain(spiral(0.60, 2.52, 0.30, 0.06, 1.75, 1.75 - 7.2, 0.055, 0.040)),  # kolun içine kıvrılan volüt
    chain(spiral(1.18, 2.68, 0.22, 0.05, -1.6, -1.6 - 6.4, 0.046, 0.034)),
    chain(  # iç kol: tepedeki sivri uçtan iki yana
        [
            (0.05, 3.32, 0, 0.07),
            (0.24, 3.18, 0, 0.078),
            (0.46, 3.17, 0, 0.07),
            (0.61, 3.30, 0, 0.066),
            (0.64, 3.52, 0, 0.06),
        ]
    ),
    chain([(0.12, 2.20, 0, 0.06), (0.40, 2.12, 0, 0.055), (0.62, 2.28, 0, 0.045), (0.86, 2.52, 0, 0.035)]),
]


# Kolun sırtındaki yaprak dikenleri.
def thorn(x, y, a, s):
    return chain(
        [
            (x, y, 0, 0.05 * s),
            (x + 0.09 * s * cos(a), y + 0.09 * s * sin(a), 0, 0.036 * s),
            (x + 0.19 * s * cos(a + 0.35), y + 0.19 * s * sin(a + 0.35), 0, 0.008),
        ],
        5,
    )


arms += [
    thorn(0.34, 2.93, 1.9, 1.0),
    thorn(0.60, 2.91, 1.5, 1.15),
    thorn(0.80, 2.70, 0.9, 1.0),
    thorn(1.08, 2.38, -1.5, 1.1),
    thorn(1.30, 2.50, -0.7, 1.0),
    thorn(1.44, 2.70, 0.1, 0.8),
    thorn(0.46, 2.10, -1.6, 1.0),
    thorn(0.52, 3.12, -0.9, 0.9),
]
feet = [
    chain(
        [
            (0.20, 0.62, 0, 0.15),
            (0.44, 0.60, 0, 0.15),
            (0.66, 0.40, 0, 0.12),
            (0.80, 0.17, 0, 0.11),
            (0.98, 0.10, 0, 0.12),
            (1.10, 0.15, 0, 0.06),
        ]
    ),
    chain([(0.42, 0.70, 0, 0.04), (0.58, 0.74, 0, 0.05), (0.68, 0.64, 0, 0.045), (0.60, 0.56, 0, 0.035)], 8),
]
feet += [
    chain([(0.88, 0.12, s * 0.07, 0.055), (1.02, 0.09, s * 0.10, 0.055), (1.13, 0.06, s * 0.115, 0.03)], 5)
    for s in (-1, 1)
]


def pack(cs):
    a = [np.hstack([c[:-1], c[1:]]) for c in cs]
    return np.vstack(a)


ARMS, FEET = pack(arms), pack(feet)

# Gövdenin torna profili: (y, yarıçap).
STEM = np.array(
    [
        (0.50, 0.0),
        (0.50, 0.50),
        (0.58, 0.54),
        (0.64, 0.46),
        (0.70, 0.47),
        (0.78, 0.36),
        (0.86, 0.30),
        (0.92, 0.33),
        (0.98, 0.22),
        (1.06, 0.17),
        (1.20, 0.25),
        (1.36, 0.30),
        (1.52, 0.25),
        (1.72, 0.15),
        (1.84, 0.13),
        (1.90, 0.20),
        (1.96, 0.20),
        (2.02, 0.13),
        (2.20, 0.15),
        (2.40, 0.21),
        (2.56, 0.23),
        (2.70, 0.17),
        (2.80, 0.12),
        (2.86, 0.17),
        (2.92, 0.17),
        (2.98, 0.10),
        (3.16, 0.085),
        (3.22, 0.13),
        (3.30, 0.15),
        (3.38, 0.10),
        (3.50, 0.075),
        (3.62, 0.15),
        (3.70, 0.17),
        (3.78, 0.13),
        (3.96, 0.065),
        (4.22, 0.0),
    ]
)
# Mumluk: tabaktan yukarı; 0 = tabağın altı.
CUP = np.array(
    [
        (-0.16, 0.0),
        (-0.12, 0.045),
        (-0.06, 0.06),
        (-0.02, 0.05),
        (0.02, 0.12),
        (0.07, 0.27),
        (0.10, 0.30),
        (0.125, 0.29),
        (0.13, 0.13),
        (0.18, 0.12),
        (0.24, 0.16),
        (0.32, 0.195),
        (0.40, 0.19),
        (0.43, 0.215),
        (0.46, 0.20),
    ]
)
CUPS = np.array([(0.64, 3.62), (1.40, 2.94)])


@njit(cache=False)
def lathe(rho, y, prof):
    """Profil çokgenine işaretli uzaklık."""
    best, inside = 1e9, False
    if prof[0, 0] < y < prof[-1, 0]:
        for i in range(len(prof) - 1):
            y0, y1 = prof[i, 0], prof[i + 1, 0]
            if y0 <= y < y1:
                inside = rho < prof[i, 1] + (prof[i + 1, 1] - prof[i, 1]) * (y - y0) / (y1 - y0)
                break
    for i in range(len(prof)):
        y0, r0, y1, r1 = prof[i, 0], prof[i, 1], prof[i, 0], 0.0
        if i + 1 < len(prof):
            y1, r1 = prof[i + 1, 0], prof[i + 1, 1]
        dy, dr, py, pr = y1 - y0, r1 - r0, y - y0, rho - r0
        l = dy * dy + dr * dr
        t = min(1.0, max(0.0, (py * dy + pr * dr) / l)) if l > 0 else 0.0
        d = hypot(py - dy * t, pr - dr * t)
        best = min(best, d)
    return -best if inside else best


@njit(cache=False)
def tubes(x, y, z, S, k):
    d = 1e9
    for i in range(S.shape[0]):
        ax, ay, az, ar, bx, by, bz, br = S[i]
        ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, x - ax, y - ay, z - az
        t = min(1.0, max(0.0, (ux * vx + uy * vy + uz * vz) / (ux * ux + uy * uy + uz * uz + 1e-12)))
        e = sqrt((vx - ux * t) ** 2 + (vy - uy * t) ** 2 + (vz - uz * t) ** 2) - (ar + (br - ar) * t)
        if e < d:
            d = e
    return d


@njit(cache=False)
def smin(a, b, k):
    h = max(k - abs(a - b), 0.0) / k
    return min(a, b) - h * h * k * 0.25


@njit(cache=False)
def scene(x, y, z, ARMS, FEET, STEM, CUP, CUPS):
    rho, th = hypot(x, z), atan2(z, x)
    # Gövde: alt karında dönen yivler, üst boğumda dilimler.
    flute = 0.0
    if 1.02 < y < 1.80:
        flute = 0.020 * abs(cos(3 * th + 5.5 * (y - 1.0))) * sin(pi * (y - 1.02) / 0.78)
    elif 2.02 < y < 2.80:
        flute = 0.022 * abs(cos(4 * th - 4.5 * (y - 2.0))) * sin(pi * (y - 2.02) / 0.78)
    elif 0.50 < y < 0.92:
        flute = 0.022 * abs(cos(6 * th))
    d = lathe(rho + flute * 1.6, y, STEM)
    # Boncuk halkaları.
    for by, br, n, s in ((1.93, 0.20, 14, 0.036), (2.89, 0.165, 12, 0.032), (0.72, 0.455, 26, 0.036)):
        if abs(y - by) < 0.25:
            a = th - round(th * n / (2 * pi)) * 2 * pi / n
            d = smin(d, sqrt((rho * cos(a) - br) ** 2 + (rho * sin(a)) ** 2 + (y - by) ** 2) - s, 0.015)
    ax = abs(x)
    if y > 1.9 and y < 3.7:
        # Kol ezik boru: öne doğru yassı, sırtında damar.
        e = tubes(ax, y, z * 1.25, ARMS, 0.05)
        d = smin(d, e * 0.85, 0.05)
    if y < 1.1:
        for k in range(3):
            a = pi / 2 + k * 2 * pi / 3
            fx, fz = x * cos(a) + z * sin(a), -x * sin(a) + z * cos(a)
            if fx > -0.1:
                d = smin(d, tubes(fx, y, fz * 0.85, FEET, 0.05) * 0.9, 0.06)
        # Alt bilezik ve rozet.
        q = sqrt((x) ** 2 + (y - 0.86) ** 2 + (z - 0.30) ** 2)
        d = smin(d, q - 0.07, 0.03)
    for cx, cy in CUPS:
        px = ax - cx if cx > 0 else x
        if abs(y - cy) < 1.1 and abs(px) < 0.8:
            r, t = hypot(px, z), atan2(z, px)
            lip = 0.0
            if y - cy > 0.30:
                lip = 0.022 * cos(8 * t)  # taç gibi dalgalı ağız
            elif 0.0 < y - cy < 0.14:
                lip = 0.016 * cos(12 * t)
            d = smin(d, lathe(r - lip, y - cy, CUP), 0.03)
            if cx > 0 and cy - 0.42 < y < cy:  # altından sarkan damla
                d = smin(d, sqrt(px * px + z * z + ((y - cy + 0.24) * 0.6) ** 2) - 0.055, 0.06)
    return d * 0.72


@njit(parallel=True, cache=False)
def render(W, H, x0, x1, y0, y1, tilt, ARMS, FEET, STEM, CUP, CUPS, LIGHTS):
    out = np.zeros((H, W, 4), np.float32)
    ct, st = cos(tilt), sin(tilt)
    dx, dy, dz = 0.0, -st, -ct  # bakış yönü (hafif yukarıdan)
    for j in prange(H):
        for i in range(W):
            sx, sy = x0 + (x1 - x0) * (i + 0.5) / W, y1 - (y1 - y0) * (j + 0.5) / H
            ox, oy, oz = sx, sy * ct + 4 * st, -sy * st + 4 * ct
            t, hit = 2.2, False
            for _ in range(150):
                d = scene(ox + dx * t, oy + dy * t, oz + dz * t, ARMS, FEET, STEM, CUP, CUPS)
                if d < 0.0012:
                    hit = True
                    break
                t += d
                if t > 6.0:
                    break
            if not hit:
                continue
            px, py, pz = ox + dx * t, oy + dy * t, oz + dz * t
            e = 0.003
            f = lambda a, b, c: scene(a, b, c, ARMS, FEET, STEM, CUP, CUPS)
            nx, ny, nz = (
                f(px + e, py, pz) - f(px - e, py, pz),
                f(px, py + e, pz) - f(px, py - e, pz),
                f(px, py, pz + e) - f(px, py, pz - e),
            )
            l = sqrt(nx * nx + ny * ny + nz * nz) + 1e-9
            nx /= l
            ny /= l
            nz /= l
            ao, cav = 0.0, 0.0
            for k in range(1, 6):
                h = 0.035 * k * k * 0.5
                ao += (h * 0.72 - f(px + nx * h, py + ny * h, pz + nz * h)) / (h * 0.72) / (1.5**k)
            ao = min(1.0, max(0.0, 1 - 0.62 * ao))
            cav = min(
                1.0, max(0.0, f(px - nx * 0.035, py - ny * 0.035, pz - nz * 0.035) / (0.035 * 0.72) + 1.0)
            )  # keskin sırt: aşınmış altın
            # Dövme yüzey pürüzü.
            b = 0.055 * sin(px * 61 + 3 * sin(py * 37)) * sin(py * 53 + 2 * sin(pz * 41)) + 0.03 * sin(
                px * 143 + py * 117
            )
            nx += b
            ny += b * 0.7
            l = sqrt(nx * nx + ny * ny + nz * nz)
            nx /= l
            ny /= l
            nz /= l
            cav = max(0.0, cav - 0.12) ** 1.6 * 1.3
            base = (0.020 + 0.13 * cav, 0.017 + 0.075 * cav, 0.016 + 0.030 * cav)
            spec = (0.34 + 0.5 * cav, 0.27 + 0.33 * cav, 0.20 + 0.14 * cav)
            cr = 0.055 * ao * (0.6 + 0.4 * ny) * base[0] * 6
            cg = 0.06 * ao * (0.6 + 0.4 * ny) * base[1] * 6
            cb = 0.075 * ao * (0.6 + 0.4 * ny) * base[2] * 6
            for k in range(LIGHTS.shape[0]):
                lx, ly, lz = LIGHTS[k, 0] - px, LIGHTS[k, 1] - py, LIGHTS[k, 2] - pz
                D = sqrt(lx * lx + ly * ly + lz * lz)
                lx /= D
                ly /= D
                lz /= D
                nl = nx * lx + ny * ly + nz * lz
                if nl <= 0:
                    continue
                sh, s = 1.0, 0.03
                while s < D and s < 3.2:
                    q = f(px + nx * 0.01 + lx * s, py + ny * 0.01 + ly * s, pz + nz * 0.01 + lz * s)
                    if q < 0.001:
                        sh = 0.0
                        break
                    sh = min(sh, 9 * q / s)
                    s += max(q, 0.02)
                hx, hy, hz = lx - dx, ly - dy, lz - dz
                q = sqrt(hx * hx + hy * hy + hz * hz)
                nh = max(0.0, (nx * hx + ny * hy + nz * hz) / q)
                p = LIGHTS[k, 3] * sh / (0.35 + D * D)
                g = 1.5 * nh**46 + 0.22 * nh**9
                cr += p * nl * (base[0] * 1.9 + spec[0] * g) * 1.0
                cg += p * nl * (base[1] * 1.9 + spec[1] * g) * 0.66
                cb += p * nl * (base[2] * 1.9 + spec[2] * g) * 0.34
            rim = max(0.0, 1 + nx * dx + ny * dy + nz * dz) ** 3 * ao
            cr += 0.05 * rim
            cg += 0.045 * rim
            cb += 0.042 * rim
            out[j, i, 0], out[j, i, 1], out[j, i, 2], out[j, i, 3] = cr, cg, cb, 1
    return out


S = float(sys.argv[1]) if len(sys.argv) > 1 else 1
X, Y0, Y1, PPU = 1.75, -0.35, 4.3, 200  # 1 birim = 200 piksel (2x ekran)
W, H = round(2 * X * PPU * S), round((Y1 - Y0) * PPU * S)
tilt = 0.16
L = np.array(
    [
        (0.64, 4.9, 0.25, 6.0),
        (-0.64, 4.9, 0.25, 6.0),
        (1.40, 4.2, 0.25, 6.0),
        (-1.40, 4.2, 0.25, 6.0),
        (-2.6, 2.6, 3.2, 3.6),
    ],
    float,
)
img = render(W * 2, H * 2, -X, X, Y0, Y1, tilt, ARMS, FEET, STEM, CUP, CUPS, L)
img = img.reshape(H, 2, W, 2, 4).mean((1, 3))
a = img[..., 3:]
rgb = np.where(a > 0, img[..., :3] / np.maximum(a, 1e-6), 0)
rgb = 1 - np.exp(-rgb * 0.95)
rgb = np.clip(rgb, 0, 1) ** (1 / 2.2)
im = Image.fromarray((np.concatenate([rgb, a], 2) * 255 + 0.5).astype(np.uint8), "RGBA")
im.save(Path(__file__).resolve().parents[1] / "PROJECT" / "art" / "candelabrum.webp", quality=88, method=6)
for cx, cy in CUPS:
    print("mum dibi", cx, "ekran y", (Y1 - ((cy + 0.30) * cos(tilt))) * PPU * S)
