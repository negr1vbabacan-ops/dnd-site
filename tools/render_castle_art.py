"""Kale sahnesinin yer tutucu resimlerini çizer: PROJECT/art/scene-kale-<yer>.jpg (kendi modellerimiz, dış görsel yok).

    pip install bpy pillow opencv-python-headless     # Blender'ın Python paketi, Python 3.13
    python tools/render_castle_art.py                 # beş yer, üç karşılaşma
    python tools/render_castle_art.py sur             # yalnız adı verilen
    python tools/build_art_webp.py                    # ardından WebP kopyaları

Asıl resimler gelince aynı adla üstüne yazılır; kodda değişiklik gerekmez. Liste ve prompt'lar:
``docs/KALE-GORSEL-LISTESI.md``. Kompozisyon kuralı: ilgi solda ve ortada, sağ üçte bir sakin ve koyu
(konuşma sütunu orada durur).
"""

import math
import os
import random
import sys
import tempfile
from pathlib import Path

import bpy
import cv2
import numpy as np
from mathutils import Vector, noise

OUT = Path(__file__).resolve().parents[1] / "PROJECT" / "art"
WIDTH, HEIGHT = 1920, 1080
SAMPLES = int(os.environ.get("KALE_SAMPLES", "90"))
SCALE = int(os.environ.get("KALE_SCALE", "100"))
WARM, EMBER, MOON = (1.0, 0.52, 0.2), (1.0, 0.36, 0.1), (0.45, 0.62, 1.0)


# --------------------------------------------------------------------------- malzemeler
def material(name, light, dark, rough=0.85, scale=3.0, bump=0.35, wet=0.0, metal=0.0, stretch=(1, 1, 1)):
    """İki ton arasında gezinen lekeli yüzey. ``wet``: yer yer ıslak, parlak kısımların oranı."""
    found = bpy.data.materials.get(name)
    if found:
        return found
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    link, new = tree.links.new, tree.nodes.new
    shader = tree.nodes["Principled BSDF"]
    where = new("ShaderNodeNewGeometry")
    sized = new("ShaderNodeMapping")
    sized.inputs["Scale"].default_value = stretch
    link(where.outputs["Position"], sized.inputs["Vector"])
    stain, grain, each = new("ShaderNodeTexNoise"), new("ShaderNodeTexNoise"), new("ShaderNodeObjectInfo")
    stain.inputs["Scale"].default_value, stain.inputs["Detail"].default_value = scale, 9
    grain.inputs["Scale"].default_value, grain.inputs["Detail"].default_value = scale * 7, 8
    ramp = new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.32, 0.7
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*dark, 1), (*light, 1)
    tone = new("ShaderNodeHueSaturation")
    spread = new("ShaderNodeMapRange")
    spread.inputs["To Min"].default_value, spread.inputs["To Max"].default_value = 0.55, 1.3
    link(each.outputs["Random"], spread.inputs["Value"])
    link(spread.outputs["Result"], tone.inputs["Value"])
    dent = new("ShaderNodeBump")
    dent.inputs["Strength"].default_value, dent.inputs["Distance"].default_value = bump, 0.05
    for texture in (stain, grain):
        link(sized.outputs["Vector"], texture.inputs["Vector"])
    link(stain.outputs["Fac"], ramp.inputs["Fac"])
    link(ramp.outputs["Color"], tone.inputs["Color"])
    link(tone.outputs["Color"], shader.inputs["Base Color"])
    link(grain.outputs["Fac"], dent.inputs["Height"])
    link(dent.outputs["Normal"], shader.inputs["Normal"])
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = rough
    if wet:
        damp = new("ShaderNodeMapRange")
        damp.inputs["From Min"].default_value, damp.inputs["From Max"].default_value = wet - 0.08, wet + 0.08
        damp.inputs["To Min"].default_value, damp.inputs["To Max"].default_value = 0.1, rough
        link(stain.outputs["Fac"], damp.inputs["Value"])
        link(damp.outputs["Result"], shader.inputs["Roughness"])
    return mat


def stone(wet=0.0):
    return material(f"stone{wet}", (0.2, 0.185, 0.165), (0.06, 0.057, 0.055), wet=wet)


def wood():
    return material("wood", (0.2, 0.115, 0.06), (0.05, 0.028, 0.016), 0.75, 4, 0.4, stretch=(6, 6, 1))


def iron():
    return material("iron", (0.13, 0.11, 0.1), (0.05, 0.035, 0.03), 0.5, 6, 0.3, metal=0.9)


def cloth(name, color):
    return material(name, color, tuple(c * 0.4 for c in color), 0.95, 5, 0.25)


def straw():
    return material("straw", (0.36, 0.25, 0.1), (0.14, 0.09, 0.035), 0.95, 9, 0.6, stretch=(1, 9, 1))


def glow(name, color, strength):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes["Principled BSDF"]
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = strength
    shader.inputs["Base Color"].default_value = (0, 0, 0, 1)
    return mat


# --------------------------------------------------------------------------- parçalar
def mesh(name, verts, faces, mat, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(mat)
    if smooth:
        data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
    data.update()
    return data


def put(data, at=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    thing = bpy.data.objects.new(data.name, data)
    thing.location, thing.rotation_euler, thing.scale = at, rot, scale
    bpy.context.collection.objects.link(thing)
    return thing


_BLOCKS = {}


def rough_block(kind, mat):
    """Kenarı aşınmış birim küp; sekiz çeşidi var, duvarlar bunları tekrar kullanır."""
    key = (kind, mat.name)
    if key not in _BLOCKS:
        bpy.ops.mesh.primitive_cube_add(size=1)
        cube = bpy.context.object
        for modifier, values in (("BEVEL", {"width": 0.07, "segments": 2}), ("SUBSURF", {"levels": 2})):
            item = cube.modifiers.new(modifier, modifier)
            for name, value in values.items():
                setattr(item, name, value)
        cube.modifiers["SUBSURF"].subdivision_type = "SIMPLE"
        for modifier in ("BEVEL", "SUBSURF"):
            bpy.ops.object.modifier_apply(modifier=modifier)
        data = cube.data
        for vert in data.vertices:
            shift = noise.noise_vector(vert.co * 2.3 + Vector((kind * 7.1, 0, 0)))
            vert.co += shift * 0.055
        data.materials.append(mat)
        data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
        bpy.context.collection.objects.unlink(cube)
        _BLOCKS[key] = data
    return _BLOCKS[key]


def wall(start, along, length, height, mat, rng, thick=0.5, row=0.42, hole=None, brick=0.85):
    """``start`` noktasından ``along`` yönünde taş örgü. ``hole(u, z)`` doğruysa o taş konmaz."""
    along = Vector(along).normalized()
    turn = math.atan2(along.y, along.x)
    across = Vector((-along.y, along.x, 0))
    z = 0.0
    while z < height:
        tall = row * rng.uniform(0.85, 1.12)
        u = -rng.uniform(0, brick)
        while u < length:
            wide = brick * rng.uniform(0.6, 1.3)
            if not (hole and hole(u + wide / 2, z + tall / 2)):
                at = (
                    Vector(start)
                    + along * (u + wide / 2)
                    + across * rng.uniform(-0.05, 0.05)
                    + Vector((0, 0, z + tall / 2))
                )
                put(rough_block(rng.randrange(8), mat), at, (0, 0, turn), (wide * 0.985, thick, tall * 0.97))
            u += wide
        z += tall


def arch(center, along, radius, spring, mat, rng, thick=0.7, deep=0.45, stones=13, jambs=True):
    """Kapı kemeri: iki yanda söve, üstte kama taşlar."""
    along = Vector(along).normalized()
    turn = math.atan2(along.y, along.x)
    for i in range(stones):
        angle = math.pi * (i + 0.5) / stones
        at = (
            Vector(center)
            + along * math.cos(angle) * (radius + deep / 2)
            + Vector((0, 0, spring + math.sin(angle) * (radius + deep / 2)))
        )
        block = put(
            rough_block(rng.randrange(8), mat), at, scale=(deep, thick, math.pi * (radius + deep / 2) / stones * 0.96)
        )
        block.rotation_mode = "XYZ"
        block.rotation_euler = (0, -angle, turn)
    if jambs:
        for side in (-1, 1):
            z = 0.0
            while z < spring:
                tall = rng.uniform(0.35, 0.55)
                at = Vector(center) + along * side * (radius + deep / 2) + Vector((0, 0, z + tall / 2))
                put(rough_block(rng.randrange(8), mat), at, (0, 0, turn), (deep, thick, tall * 0.96))
                z += tall


def flags(x0, x1, y0, y1, mat, rng, size=0.9, z=0.0):
    """Taş döşeme."""
    y = y0
    while y < y1:
        deep = size * rng.uniform(0.75, 1.2)
        x = x0 - rng.uniform(0, size)
        while x < x1:
            wide = size * rng.uniform(0.7, 1.4)
            at = (x + wide / 2, y + deep / 2, z - 0.1 + rng.uniform(-0.018, 0.018))
            put(
                rough_block(rng.randrange(8), mat),
                at,
                (rng.uniform(-0.01, 0.01), 0, 0),
                (wide * 0.985, deep * 0.985, 0.2),
            )
            x += wide
        y += deep


def beam(a, b, thick, mat, rng=random):
    a, b = Vector(a), Vector(b)
    span = b - a
    block = put(rough_block(rng.randrange(8), mat), (a + b) / 2, scale=(thick, thick, span.length))
    block.rotation_mode = "QUATERNION"
    block.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(span)
    return block


def rod(a, b, radius, mat):
    a, b = Vector(a), Vector(b)
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=(b - a).length, vertices=10, location=(a + b) / 2)
    thing = bpy.context.object
    thing.rotation_mode = "QUATERNION"
    thing.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(b - a)
    thing.data.materials.append(mat)
    return thing


def lathe(profile, mat, folds=0, depth=0.0, squash=1.0, seed=0, rings=96):
    """(yarıçap, yükseklik) profilini döndürür; ``folds`` kumaş kıvrımı verir."""
    verts, faces = [], []
    for level, (radius, z) in enumerate(profile):
        sway = 1 - level / max(1, len(profile) - 1)
        for i in range(rings):
            a = 2 * math.pi * i / rings
            wave = math.sin(a * folds + seed) + 0.5 * math.sin(a * (folds * 1.7) + seed * 2 + z * 1.5)
            r = radius * (1 + depth * sway * wave)
            verts.append((math.cos(a) * r, math.sin(a) * r * squash, z))
    for level in range(len(profile) - 1):
        for i in range(rings):
            j = (i + 1) % rings
            faces.append((level * rings + i, level * rings + j, (level + 1) * rings + j, (level + 1) * rings + i))
    return mesh("lathe", verts, faces, mat, smooth=True)


def smooth_profile(points, steps=6):
    out = []
    for (r0, z0), (r1, z1) in zip(points, points[1:]):
        for i in range(steps):
            t = i / steps
            out.append((r0 + (r1 - r0) * (3 * t * t - 2 * t**3), z0 + (z1 - z0) * t))
    return [*out, points[-1]]


def cloaked(at, facing, color, tall=1.85, seed=1, name="cloak", armed=False):
    """Pelerinli, sırtı dönük kişi. Yüz çizilmez: oyuncu onu konuşunca tanır. Yüzü yerel -y yönüne bakar."""
    mat, size = cloth(name, color), tall / 1.87
    dark = cloth(f"{name}-hood", tuple(c * 0.7 for c in color))
    root = bpy.data.objects.new("figure", None)
    root.location, root.rotation_euler, root.scale = at, (0, 0, facing), (size, size, size)
    bpy.context.collection.objects.link(root)

    def part(data, *place, **how):
        thing = put(data, *place, **how)
        thing.parent = root
        return thing

    part(
        lathe(
            smooth_profile(
                [(0.43, 0.06), (0.36, 0.45), (0.27, 0.92), (0.25, 1.12), (0.3, 1.34), (0.27, 1.46), (0.12, 1.55)]
            ),
            mat,
            folds=8,
            depth=0.1,
            squash=0.6,
            seed=seed,
        )
    )
    part(
        lathe(
            smooth_profile([(0.24, 1.38), (0.2, 1.46), (0.13, 1.55), (0.1, 1.6)]),
            dark,
            folds=4,
            depth=0.1,
            squash=0.8,
            seed=seed,
        )
    )
    part(
        lathe(
            smooth_profile([(0.09, 1.52), (0.125, 1.6), (0.135, 1.7), (0.115, 1.79), (0.06, 1.86), (0.008, 1.885)]),
            dark,
            squash=1.15,
            seed=seed,
        ),
        (0, -0.02, 0),
    )
    leather = cloth("leather", (0.06, 0.04, 0.03))
    for side in (-1, 1):
        part(
            lathe(
                smooth_profile([(0.11, 0), (0.075, 0.25), (0.085, 0.45), (0.1, 0.6), (0.07, 0.68)]),
                mat,
                folds=3,
                depth=0.06,
            ),
            (side * 0.31, -0.05, 0.82),
            (0, -side * 0.12, 0),
        )
        part(lathe(smooth_profile([(0.075, 0), (0.08, 0.1), (0.06, 0.3)]), leather), (side * 0.13, -0.08, 0))
        if armed:
            steel = material("steel", (0.55, 0.55, 0.57), (0.25, 0.25, 0.27), 0.28, 5, 0.1, metal=1)
            part(
                lathe(smooth_profile([(0.15, 0), (0.15, 0.05), (0.11, 0.12), (0.01, 0.15)]), steel),
                (side * 0.3, 0, 1.4),
                (0, side * 0.5, 0),
            )


def tent(at, turn, color, rng, wide=2.6, deep=3.0, high=1.9):
    """Sığınmacı çadırı: iki direk, sarkık bez, içinde kısık ışık."""
    mat, rows, cols = cloth(f"tent{color}", color), 12, 14
    verts = []
    for i in range(rows):
        for j in range(cols):
            u, v = i / (rows - 1) * 2 - 1, j / (cols - 1)
            z = high * (1 - abs(u) ** 1.15) + 0.12 - 0.22 * math.sin(math.pi * v) * (1 - abs(u))
            verts.append((u * wide / 2 + rng.uniform(-0.03, 0.03), v * deep, z + rng.uniform(-0.03, 0.03)))
    faces = [
        (i * cols + j, i * cols + j + 1, (i + 1) * cols + j + 1, (i + 1) * cols + j)
        for i in range(rows - 1)
        for j in range(cols - 1)
    ]
    put(mesh("tent", verts, faces, mat, smooth=True), at, (0, 0, turn))
    at = Vector(at)
    for v in (0.05, deep - 0.05):
        ground = at + Vector((-math.sin(turn) * v, math.cos(turn) * v, 0))
        rod(ground, ground + Vector((0, 0, high + 0.25)), 0.035, wood())


def sleeper(at, turn, color, rng):
    """Battaniyenin altında uyuyan biri."""
    name = f"blanket{color}"
    data = lathe(
        smooth_profile([(0.02, 0), (0.24, 0.12), (0.3, 0.5), (0.27, 0.9), (0.24, 1.25), (0.12, 1.45), (0.02, 1.52)]),
        cloth(name, color),
        folds=5,
        depth=0.12,
        seed=rng.random() * 9,
    )
    put(data, at, (math.pi / 2, 0, turn), (1.15, 0.62, 1.08))
    head = lathe(
        smooth_profile([(0.02, 0), (0.1, 0.05), (0.12, 0.13), (0.09, 0.21), (0.01, 0.25)]),
        cloth("hair", (0.06, 0.04, 0.03)),
    )
    ahead = Vector((math.sin(turn), -math.cos(turn), 0)) * 1.62
    put(head, Vector(at) + ahead + Vector((0, 0, 0.02)))


def flame(at, size=1.0, color=WARM, strength=18, power=160, soft=0.12):
    data = lathe(
        smooth_profile([(0.012, 0), (0.05, 0.05), (0.058, 0.12), (0.03, 0.23), (0.003, 0.34)]),
        glow("flame", color, strength),
        folds=3,
        depth=0.2,
    )
    put(data, at, scale=(size, size, size))
    light(
        at + Vector((0, 0, 0.18 * size)) if isinstance(at, Vector) else (at[0], at[1], at[2] + 0.18 * size),
        power,
        color,
        soft,
    )


def light(at, power, color, size=0.15):
    data = bpy.data.lights.new("light", "POINT")
    data.energy, data.color, data.shadow_soft_size = power, color, size
    thing = bpy.data.objects.new("light", data)
    thing.location = at
    bpy.context.collection.objects.link(thing)


def panel(at, target, power, color, size):
    data = bpy.data.lights.new("panel", "AREA")
    data.energy, data.color, data.size = power, color, size
    thing = bpy.data.objects.new("panel", data)
    thing.location = at
    thing.rotation_euler = (Vector(target) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(thing)


def torch(at, out, power=150):
    """Duvara çakılı meşale. ``out``: duvardan dışarı yön."""
    at, out = Vector(at), Vector(out).normalized()
    tip = at + out * 0.28 + Vector((0, 0, 0.42))
    rod(at, tip, 0.03, wood())
    rod(at - out * 0.05, at + out * 0.18 + Vector((0, 0, 0.02)), 0.022, iron())
    flame(tip, 1.25, power=power)


def camera(at, target, lens):
    data = bpy.data.cameras.new("camera")
    data.lens = lens
    thing = bpy.data.objects.new("camera", data)
    thing.location = at
    thing.rotation_euler = (Vector(target) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(thing)
    bpy.context.scene.camera = thing


# --------------------------------------------------------------------------- yerler
def avlu(rng):
    """İç avlu: yağmur, kurulmakta olan darağacı, sola salonun ışıklı kapısı, sağa sur merdiveni."""
    gray, wet = stone(), stone(0.5)
    flags(-13, 13, -4, 17, wet, rng, 0.95)
    door = lambda u, z: (u - 5.2) ** 2 / 1.7 + max(0, z - 1.7) ** 2 / 2.3 < 1 and z < 3.4  # noqa: E731
    wall(
        (-9, -4, 0),
        (0, 1, 0),
        21,
        7.5,
        gray,
        rng,
        hole=lambda u, z: abs(u - 12.2) < 1.15 and z < 1.7 + math.sqrt(max(0, 1.32 - (u - 12.2) ** 2)),
    )
    wall((-9, 16, 0), (1, 0, 0), 22, 6.2, gray, rng, hole=door)
    wall((10.5, 16, 0), (0, -1, 0), 20, 6.2, gray, rng)
    arch((-9, 8.2, 0), (0, 1, 0), 1.15, 1.7, gray, rng, thick=0.8)
    arch((-3.8, 16, 0), (1, 0, 0), 1.3, 1.7, gray, rng, thick=0.9)
    for i in range(15):  # mazgallar
        put(rough_block(i % 8, gray), (-8.6 + i * 1.45, 16, 6.75), scale=(0.85, 0.6, 1.1))
    # kule
    for level in range(30):
        for k in range(14):
            a = 2 * math.pi * (k + (level % 2) / 2) / 14
            put(
                rough_block(rng.randrange(8), gray),
                (5.2 + math.cos(a) * 2.3, 18.5 + math.sin(a) * 2.3, level * 0.45 + 0.2),
                (0, 0, a + math.pi / 2),
                (1.04, 0.5, 0.44),
            )
    put(
        mesh(
            "slit",
            [(-0.13, 0, 0), (0.13, 0, 0), (0.13, 0, 0.95), (-0.13, 0, 0.95)],
            [(0, 1, 2, 3)],
            glow("window", WARM, 5),
        ),
        (4.7, 15.93, 9.2),
    )
    for i in range(16):  # sur merdiveni
        put(rough_block(i % 8, gray), (3.0 + i * 0.42, 14.7, 0.15 + i * 0.33), scale=(0.5, 1.7, 0.36))
        put(rough_block(i % 8, gray), (3.0 + i * 0.42, 14.9, (0.15 + i * 0.33) / 2), scale=(0.5, 1.3, 0.3 + i * 0.33))
    # darağacı: platform, dikmeler, bir ucu daha bağlanmamış kiriş
    timber = wood()
    for i in range(13):
        beam((-2.9 + i * 0.31, 6.1, 1.52), (-2.9 + i * 0.31, 9.0, 1.52), 0.27, timber, rng)
    for x in (-2.8, 0.8):
        for y in (6.3, 8.8):
            beam((x, y, 0), (x, y, 1.45), 0.22, timber, rng)
    beam((-2.8, 6.2, 0.1), (0.8, 6.2, 1.35), 0.13, timber, rng)
    beam((-2.3, 7.7, 1.5), (-2.3, 7.7, 5.1), 0.24, timber, rng)
    beam((0.5, 7.7, 1.5), (0.5, 7.7, 5.0), 0.24, timber, rng)
    beam((-2.7, 7.7, 5.0), (0.95, 7.7, 5.12), 0.24, timber, rng)
    beam((-2.3, 7.7, 4.1), (-1.4, 7.7, 5.0), 0.15, timber, rng)
    rope = cloth("rope", (0.4, 0.31, 0.18))
    rod((-1.25, 7.7, 5.0), (-1.25, 7.7, 3.95), 0.028, rope)
    bpy.ops.mesh.primitive_torus_add(
        major_radius=0.17, minor_radius=0.028, location=(-1.25, 7.7, 3.76), rotation=(math.pi / 2, 0, 0.25)
    )
    bpy.context.object.data.materials.append(rope)
    beam((-3.7, 5.4, 0.1), (-2.7, 6.3, 1.5), 0.09, timber, rng)
    beam((-3.2, 5.2, 0.1), (-2.2, 6.1, 1.5), 0.09, timber, rng)
    for i in range(5):
        beam(
            (-3.55 + i * 0.2, 5.55 + i * 0.18, 0.3 + i * 0.27),
            (-3.05 + i * 0.2, 5.35 + i * 0.18, 0.3 + i * 0.27),
            0.07,
            timber,
            rng,
        )
    for i in range(5):
        beam(
            (1.7, 5.2 + i * 0.14, 0.1 + 0.16 * (i % 2)), (4.6, 5.0 + i * 0.16, 0.12 + 0.16 * (i % 2)), 0.15, timber, rng
        )
    cloaked((0.0, 6.9, 1.66), 2.6, (0.16, 0.1, 0.06), 1.75, 3, "carpenter")
    # sığınmacılar: çadırlar, küçük ateş, ayakta duranlar
    tent((-6.9, 4.4, 0), -0.25, (0.3, 0.1, 0.07), rng)
    tent((-7.2, 11.6, 0), -0.5, (0.12, 0.17, 0.2), rng)
    tent((4.6, 9.6, 0), 0.5, (0.28, 0.2, 0.1), rng)
    for i, (x, y, face) in enumerate(
        [(-5.6, 9.0, 2.0), (-5.0, 9.5, 0.6), (-4.4, 12.6, 2.8), (3.3, 10.4, 1.2), (2.7, 11.0, 2.4), (-6.2, 3.2, 1.0)]
    ):
        cloaked(
            (x, y, 0),
            face,
            [(0.2, 0.13, 0.08), (0.12, 0.15, 0.17), (0.24, 0.1, 0.07)][i % 3],
            1.45 + 0.12 * (i % 4),
            i + 4,
            f"folk{i % 3}",
        )
    for k in range(5):
        beam((3.0 + 0.3 * math.cos(k), 9.3 + 0.3 * math.sin(k), 0.05), (3.0, 9.3, 0.3), 0.08, timber, rng)
    flame((3.0, 9.3, 0.15), 1.5, EMBER, 16, 260)
    # kapı ağzındaki demir parmaklık
    for i in range(8):
        rod((-5.0 + i * 0.34, 16, 0.0), (-5.0 + i * 0.34, 16, 3.0), 0.035, iron())
    for z in (0.7, 1.5, 2.3):
        rod((-5.1, 16, z), (-2.5, 16, z), 0.03, iron())
    torch((-8.7, 6.0, 2.5), (1, 0, 0), 260)
    torch((-8.7, 10.6, 2.5), (1, 0, 0), 200)
    torch((-1.6, 15.7, 2.7), (0, -1, 0), 260)
    flame((1.05, 6.35, 1.62), 1.1, power=120)
    light((-10.8, 8.2, 1.6), 650, WARM, 0.6)
    put(
        rough_block(4, material("inner", (0.5, 0.36, 0.22), (0.3, 0.2, 0.12))), (-12.6, 9.6, 1.8), scale=(0.4, 9, 5)
    )  # salonun ışık vuran duvarı
    panel((14, 26, 17), (-2, 8, 0), 9000, MOON, 5)
    panel((6, -8, 12), (-1, 8, 0), 1200, MOON, 8)
    camera((2.6, -4.6, 4.3), (-1.0, 8.6, 2.5), 25)
    return {
        "fog": (0.15, 0.19, 0.24),
        "near": 9,
        "far": 34,
        "amount": 0.62,
        "sky": (0.07, 0.095, 0.135),
        "exposure": 1.6,
    }


def salon(rng):
    """Uzun salon: ocağın közü, yerde uyuyan sığınmacılar, rüzgâra karşı devrilmiş masalar."""
    gray = stone()
    flags(-7, 7, -3, 17, stone(0.38), rng, 1.0)
    fire = lambda u, z: abs(u - 6.4) < 1.65 and z < 1.75 + math.sqrt(max(0, 1.65**2 - (u - 6.4) ** 2)) * 0.35  # noqa: E731
    # ocağın solunda, servis merdivenine inen alçak kapı
    low = lambda u, z: abs(u - 2.55) < 0.62 and z < 1.45 + math.sqrt(max(0, 0.62**2 - (u - 2.55) ** 2))  # noqa: E731
    wall((-6.6, 16, 0), (1, 0, 0), 13.5, 8, gray, rng, hole=lambda u, z: fire(u, z) or low(u, z))
    arch((-4.05, 16, 0), (1, 0, 0), 0.62, 1.45, gray, rng, thick=0.85, deep=0.36, stones=9)
    light((-4.0, 17.4, 0.5), 60, EMBER, 0.2)
    put(rough_block(6, gray), (-4.05, 18.6, 1.2), scale=(2.4, 0.4, 3.4))
    wall((-6.6, -4, 0), (0, 1, 0), 20, 8, gray, rng, hole=lambda u, z: (u % 5.2) < 0.95 and 3.2 < z < 6.1)
    wall((6.8, 16, 0), (0, -1, 0), 20, 8, gray, rng)
    for x in (-2.0, 1.6):
        put(rough_block(1, gray), (x, 15.7, 1.0), scale=(0.55, 1.0, 2.1))
    put(rough_block(2, gray), (-0.2, 15.55, 2.45), scale=(4.6, 1.3, 0.5))
    put(
        rough_block(3, material("soot", (0.03, 0.026, 0.024), (0.01, 0.01, 0.01))),
        (-0.2, 17.6, 1.5),
        scale=(4.4, 0.4, 3.4),
    )
    timber = wood()
    for y in (1.5, 5.5, 9.5, 13.5):  # çatı makasları
        beam((-6.5, y, 6.1), (6.7, y, 6.1), 0.36, timber, rng)
        beam((-6.5, y, 5.2), (-4.6, y, 6.1), 0.24, timber, rng)
        beam((6.7, y, 5.2), (4.8, y, 6.1), 0.24, timber, rng)
    for i in range(6):
        beam(
            (-1.2 + i * 0.4, 16.0, 0.28),
            (-0.9 + i * 0.32, 16.6, 0.5),
            0.17,
            material("char", (0.03, 0.02, 0.015), (0.01, 0.008, 0.006)),
            rng,
        )
    coal = glow("coal", EMBER, 14)
    for _ in range(46):
        put(
            rough_block(rng.randrange(8), coal),
            (rng.uniform(-1.4, 1.0), rng.uniform(15.9, 16.7), rng.uniform(0.12, 0.3)),
            (rng.random(), rng.random(), rng.random()),
            (0.13, 0.11, 0.09),
        )
    for x in (-0.7, -0.2, 0.35):
        flame((x, 16.3, 0.35), 1.9, EMBER, 16, 330, 0.3)
    colors = [(0.17, 0.08, 0.055), (0.11, 0.115, 0.13), (0.2, 0.155, 0.09), (0.085, 0.1, 0.075), (0.15, 0.12, 0.11)]
    straw_mat = straw()
    beds = [
        (-4.7, 4.1, 1.2),
        (-3.4, 6.6, 0.5),
        (-4.9, 9.2, 1.9),
        (-2.4, 9.9, 0.9),
        (-3.9, 12.4, 1.4),
        (-0.7, 11.9, 2.3),
        (1.7, 12.6, 1.1),
        (-1.3, 7.4, 2.6),
        (3.6, 10.6, 0.4),
        (2.4, 8.0, 1.9),
        (4.9, 13.0, 2.6),
    ]
    for i, (x, y, turn) in enumerate(beds):
        put(
            rough_block(i % 8, straw_mat),
            (x + 0.55 * math.sin(turn), y - 0.55 * math.cos(turn), 0.05),
            (0, 0, turn),
            (1.15, 2.2, 0.16),
        )
        sleeper((x, y, 0.27), turn, colors[i % 5], rng)
    for x, y, turn in ((-5.0, 2.0, 0.15), (3.9, 5.6, -0.35)):  # devrilmiş masalar
        for k in range(4):
            put(rough_block(k, timber), (x, y, 0.16 + k * 0.29), (0.12, 0, turn), (2.9, 0.09, 0.27))
    cloaked((-0.75, 13.6, 0), -2.7, (0.2, 0.13, 0.08), 1.62, 5, "soup")
    cloaked((-5.7, 11.2, 0), 0.8, (0.13, 0.16, 0.18), 1.7, 8, "folk")
    cloaked((2.6, 10.7, 0), -0.6, (0.24, 0.1, 0.07), 1.35, 9, "child")
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.34, location=(0.75, 14.4, 0.42))
    bpy.context.object.data.materials.append(iron())
    put(rough_block(4, timber), (-2.2, 3.4, 0.24), (0, 0, 0.5), (0.42, 0.42, 0.44))
    flame((-2.2, 3.4, 0.5), 0.6, power=26)
    panel((-10, 6, 8), (0, 8, 0), 5200, MOON, 3)
    panel((0, 13.5, 4.5), (0, 4, 0), 260, WARM, 5)
    camera((1.9, -2.2, 1.5), (-1.05, 11, 1.75), 28)
    return {
        "fog": (0.13, 0.085, 0.055),
        "near": 6,
        "far": 24,
        "amount": 0.42,
        "sky": (0.05, 0.075, 0.12),
        "exposure": 2.0,
    }


def sur(rng):
    """Sur yolu: mazgalların önünde pelerinli bir adam, mangal, aşağıda uzak ateşler."""
    gray = stone()
    flags(-2.2, 2.2, -3, 26, stone(0.46), rng, 0.8)
    wall((-2.3, -3, -0.1), (0, 1, 0), 29, 0.95, gray, rng, thick=0.65)
    wall((2.3, -3, -0.1), (0, 1, 0), 29, 0.65, gray, rng, thick=0.5)
    for i in range(16):
        put(rough_block(i % 8, gray), (-2.3, -2.2 + i * 1.75, 1.42), scale=(0.68, 1.0, 1.05))
    for level in range(26):  # yolun sonundaki kule
        for k in range(18):
            a = 2 * math.pi * (k + (level % 2) / 2) / 18
            put(
                rough_block(rng.randrange(8), gray),
                (0.3 + math.cos(a) * 3.1, 25.5 + math.sin(a) * 3.1, level * 0.45 - 0.4),
                (0, 0, a + math.pi / 2),
                (1.1, 0.5, 0.44),
            )
    for k in range(9):
        a = 2 * math.pi * k / 9
        put(
            rough_block(k % 8, gray),
            (0.3 + math.cos(a) * 3.2, 25.5 + math.sin(a) * 3.2, 11.7),
            (0, 0, a),
            (0.6, 1.0, 1.0),
        )
    put(
        mesh(
            "door",
            [(-0.5, 0, 0), (0.5, 0, 0), (0.5, 0, 1.9), (-0.5, 0, 1.9)],
            [(0, 1, 2, 3)],
            glow("doorlight", WARM, 0.6),
        ),
        (0.1, 22.1, 0),
    )
    # vadi: sırtlar ve küçük ateşler
    ridge = material("ridge", (0.05, 0.055, 0.06), (0.02, 0.022, 0.026))
    for depth, high, seed in ((60, 5, 1), (95, 12, 5), (150, 25, 9)):
        verts, faces = [], []
        for i in range(120):
            x = -230 + i * 3.4
            top = (
                high
                * (
                    0.6
                    + 0.8 * noise.noise(Vector((x * 0.02, seed, 0)))
                    + 0.25 * noise.noise(Vector((x * 0.09, seed, 3)))
                )
                - 9
            )
            verts += [(x, depth, -60), (x, depth, top)]
        faces = [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(119)]
        put(mesh("ridge", verts, faces, ridge))
    spark = glow("campfire", EMBER, 60)
    for _ in range(34):
        x, y = rng.uniform(-70, -9), rng.uniform(34, 58)
        put(rough_block(0, spark), (x, y, -9 + rng.uniform(-3, 2)), scale=(0.17, 0.17, 0.22))
    cloaked((-1.2, 6.2, 0), -math.pi / 2 - 0.55, (0.32, 0.06, 0.045), 1.95, 2, "knight", armed=True)
    steel = material("steel", (0.5, 0.5, 0.52), (0.2, 0.2, 0.22), 0.3, 5, 0.1, metal=1)
    rod((-0.95, 5.95, 0.2), (-0.72, 5.85, 1.1), 0.026, steel)  # pelerinin altından görünen kılıç
    metal = iron()
    for k in range(3):
        a = 2 * math.pi * k / 3
        rod(
            (0.75 + math.cos(a) * 0.36, 8.5 + math.sin(a) * 0.36, 0),
            (0.75 + math.cos(a) * 0.2, 8.5 + math.sin(a) * 0.2, 0.85),
            0.025,
            metal,
        )
    put(
        lathe(smooth_profile([(0.14, 0), (0.3, 0.1), (0.37, 0.27), (0.35, 0.28), (0.1, 0.12)]), metal), (0.75, 8.5, 0.8)
    )
    coal = glow("coal", EMBER, 18)
    for _ in range(34):
        a, r = rng.uniform(0, 6.28), rng.uniform(0, 0.27)
        put(
            rough_block(rng.randrange(8), coal),
            (0.75 + math.cos(a) * r, 8.5 + math.sin(a) * r, 1.02 + rng.uniform(0, 0.09)),
            (rng.random(), rng.random(), 0),
            (0.1, 0.09, 0.08),
        )
    for x in (0.66, 0.84):
        flame((x, 8.5, 1.06), 1.25, EMBER, 16, 150)
    panel((-16, 16, 13), (0, 7, 1), 11000, MOON, 4)
    camera((1.0, -0.6, 1.66), (-1.95, 13, 1.9), 30)
    return {
        "fog": (0.12, 0.15, 0.19),
        "near": 14,
        "far": 150,
        "amount": 0.8,
        "sky": (0.1, 0.125, 0.17),
        "dawn": True,
        "exposure": 1.5,
    }


def merdiven(rng):
    """Servis merdiveni: dar, dik inen basamaklar; nişte mum; dipte zindandan gelen ışık."""
    gray, damp = stone(), stone(0.48)
    steps, rise, run = 24, 0.23, 0.36
    for i in range(-3, steps):
        for x in (-0.75, 0.0, 0.75):
            put(
                rough_block(rng.randrange(8), damp),
                (x + rng.uniform(-0.06, 0.06), i * run, -i * rise - 0.15),
                scale=(0.84, run + 0.1, 0.32),
            )
    bottom = -steps * rise
    flags(-3.2, 1.3, steps * run - 0.2, steps * run + 3.2, damp, rng, 0.8, bottom)
    wall(
        (-1.35, -3, bottom),
        (0, 1, 0),
        3 + steps * run - 0.6,
        9.2,
        gray,
        rng,
        hole=lambda u, z: 5.4 < u < 6.1 and 5.75 < z < 6.7,
    )
    wall((1.35, steps * run + 3.2, bottom), (0, -1, 0), 6.2 + steps * run, 9.2, gray, rng)
    wall((-3.4, steps * run + 2.9, bottom), (1, 0, 0), 5, 4.6, gray, rng)
    put(rough_block(3, gray), (-1.85, 2.75, 0.6), scale=(0.3, 1.0, 1.3))
    for i in range(-3, steps + 6):  # basamakla birlikte inen tonoz
        y, z = i * run, -min(i, steps - 2) * rise + 2.05
        for k in range(7):
            a = math.pi * (k + 0.5) / 7
            block = put(
                rough_block(rng.randrange(8), gray),
                (math.cos(a) * 1.4, y, z + math.sin(a) * 0.85),
                scale=(0.4, run + 0.04, 0.58),
            )
            block.rotation_euler = (0, -a, 0)
    wax = cloth("wax", (0.75, 0.66, 0.48))
    for y, tall in ((2.55, 0.18), (2.7, 0.1), (2.82, 0.14)):
        rod((-1.45, y, 0.12), (-1.45, y, 0.12 + tall), 0.04, wax)
    flame((-1.45, 2.55, 0.31), 0.6, power=70, soft=0.06)
    flame((-1.45, 2.82, 0.27), 0.5, power=30, soft=0.06)
    cloaked((-0.35, 5.9, -3.55), math.pi, (0.2, 0.13, 0.08), 1.66, 6, "carrier")
    light((-1.9, steps * run + 1.6, bottom + 1.7), 900, EMBER, 0.4)
    panel((0.4, -3.2, 3.2), (0, 3, -0.6), 60, MOON, 1.2)
    camera((0.42, -1.0, 1.75), (-0.2, 5.4, -1.75), 24)
    return {"fog": (0.16, 0.1, 0.07), "near": 5, "far": 14, "amount": 0.4, "sky": (0.02, 0.02, 0.025), "exposure": 1.8}


def zindan(rng):
    """Zindan: tek dolu hücre, parmaklığın ardında oturan bir adam, taştan dizilmiş küçük bir sıra."""
    gray, damp = stone(0.3), stone(0.52)
    flags(-6, 6, -3, 12, damp, rng, 0.85)
    span = 1.75
    opening = lambda u, z: abs(u - 4.4) < span and z < 1.35 + math.sqrt(max(0, span**2 - (u - 4.4) ** 2)) * 0.72  # noqa: E731
    wall((-6, 5.2, 0), (1, 0, 0), 12.5, 4.2, gray, rng, thick=0.7, hole=opening)
    arch((-1.6, 5.2, 0), (1, 0, 0), span, 1.1, gray, rng, thick=0.95, deep=0.42, stones=15)
    wall((-5, 9.4, 0), (1, 0, 0), 8, 4.2, gray, rng, hole=lambda u, z: abs(u - 2.7) < 0.42 and 2.35 < z < 3.2)
    wall((-4.4, 5.4, 0), (0, 1, 0), 4.3, 4.2, gray, rng)
    wall((1.2, 9.6, 0), (0, -1, 0), 4.3, 4.2, gray, rng)
    wall((-5.2, -3, 0), (0, 1, 0), 8.5, 4.2, gray, rng)
    put(rough_block(5, gray), (0, 3.5, 4.35), scale=(14, 15, 0.5))
    metal = iron()
    for i in range(12):
        x = -3.2 + i * 0.292
        rod((x, 5.05, 0), (x, 5.05, 1.35 + math.sqrt(max(0.05, span**2 - (x + 1.6) ** 2)) * 0.95), 0.034, metal)
    for z in (0.35, 1.3, 2.15):
        put(rough_block(1, metal), (-1.6, 5.03, z), scale=(3.4, 0.05, 0.085))
    put(rough_block(2, metal), (-0.72, 4.97, 1.22), scale=(0.27, 0.13, 0.35))  # kilit
    straw_mat = straw()
    put(rough_block(3, straw_mat), (-2.5, 7.6, 0.06), (0, 0, 0.2), (2.0, 1.5, 0.2))
    # oturan mahkûm: dizlerini çekmiş, başı eğik
    rag, dark = cloth("rag", (0.13, 0.1, 0.07)), cloth("rag-hood", (0.07, 0.05, 0.035))
    put(
        lathe(
            smooth_profile([(0.47, 0), (0.45, 0.2), (0.37, 0.48), (0.31, 0.68), (0.13, 0.84)]),
            rag,
            folds=7,
            depth=0.1,
            squash=0.85,
            seed=4,
        ),
        (-2.35, 7.75, 0.14),
        (0.12, 0, 0),
    )
    for x in (-2.5, -2.2):  # battaniyenin altındaki dizler
        put(
            lathe(smooth_profile([(0.17, 0), (0.18, 0.3), (0.15, 0.5), (0.02, 0.6)]), rag, folds=4, depth=0.06, seed=x),
            (x, 7.38, 0.14),
            (0.1, 0, 0),
        )
    head = [(0.09, 0), (0.125, 0.08), (0.135, 0.18), (0.115, 0.27), (0.06, 0.34), (0.008, 0.365)]
    put(lathe(smooth_profile(head), dark, squash=1.15, seed=2), (-2.33, 7.62, 0.86), (0.5, 0, 0.12))
    skin = cloth("skin", (0.34, 0.22, 0.15))
    beam((-2.12, 7.3, 0.62), (-2.05, 6.85, 0.34), 0.08, rag, rng)  # taşa uzanan kol
    beam((-2.05, 6.86, 0.34), (-2.04, 6.72, 0.26), 0.07, skin, rng)
    pebble = material("pebble", (0.42, 0.4, 0.37), (0.24, 0.23, 0.21))
    for i in range(7):  # taş oyunu
        put(
            rough_block(i, pebble),
            (-2.75 + i * 0.17, 6.35 + 0.05 * math.sin(i * 2), 0.05),
            (0, 0, i),
            (0.1, 0.085, 0.075),
        )
    put(rough_block(6, wood()), (0.95, 3.7, 0.32), (0, 0, 0.35), (0.55, 0.5, 0.6))
    flame((0.95, 3.7, 0.68), 0.85, power=95)
    for k in range(4):
        a = math.pi / 2 * k + 0.35
        rod(
            (0.95 + math.cos(a) * 0.13, 3.7 + math.sin(a) * 0.13, 0.62),
            (0.95 + math.cos(a) * 0.13, 3.7 + math.sin(a) * 0.13, 1.04),
            0.011,
            metal,
        )
    rod((0.95, 3.7, 1.03), (0.95, 3.7, 1.06), 0.15, metal)
    torch((-4.9, 2.7, 2.0), (1, 0, 0), 60)
    panel((-2.3, 11.0, 4.6), (-2.2, 7.6, 0.4), 2000, MOON, 0.6)
    panel((-0.6, 7.0, 3.6), (-2.3, 7.8, 0.4), 130, MOON, 1.2)
    camera((0.95, -1.35, 1.5), (-1.05, 6, 1.35), 27)
    return {"fog": (0.06, 0.07, 0.085), "near": 4, "far": 14, "amount": 0.35, "sky": (0.1, 0.14, 0.2), "exposure": 1.8}


# --------------------------------------------------------------------------- karşılaşmalar
def close_up(rng, behind, power=420):
    """Yakın plan: kişi arkadan aydınlanır, yüzü karanlıkta kalır. Yer belli olmaz; her yerde kullanılır."""
    gray = stone(0.45)
    flags(-5, 5, -2, 6, gray, rng, 0.8)
    wall((-6, 5.6, 0), (1, 0, 0), 12, 5, gray, rng)
    light(behind, power, WARM, 0.25)
    panel((-3.6, 3.4, 3.2), (0, 0.5, 1.3), 420, MOON, 0.8)
    panel((2.6, 3.4, 3.4), (0, 0.5, 1.3), 240, MOON, 0.8)


def devriye(rng):
    """Köşeden dönen iki asker; öndeki feneri yüzünüze tutuyor."""
    close_up(rng, (0.9, 3.6, 1.2), 300)
    cloaked((-0.78, 0.55, 0), 0.35, (0.09, 0.07, 0.06), 1.95, 3, "guard", armed=True)
    cloaked((0.28, 1.75, 0), -0.2, (0.07, 0.08, 0.09), 1.8, 7, "young", armed=True)
    metal, lamp = iron(), Vector((-0.2, -0.15, 1.28))
    beam((-0.52, 0.42, 1.36), lamp + Vector((-0.02, 0.05, 0.36)), 0.1, cloth("sleeve", (0.09, 0.07, 0.06)), rng)
    flame(lamp, 0.62, power=16, soft=0.05)
    for k in range(4):
        a = math.pi / 2 * k + 0.4
        side = Vector((math.cos(a) * 0.075, math.sin(a) * 0.075, 0))
        rod(lamp + side + Vector((0, 0, -0.03)), lamp + side + Vector((0, 0, 0.24)), 0.007, metal)
    rod(lamp + Vector((0, 0, 0.23)), lamp + Vector((0, 0, 0.27)), 0.085, metal)
    rod(lamp + Vector((0, 0, -0.05)), lamp + Vector((0, 0, -0.02)), 0.085, metal)
    rod((0.72, 1.6, 0), (0.72, 1.6, 2.6), 0.022, wood())
    camera((0.1, -1.9, 1.42), (0.12, 1, 1.5), 34)
    return {
        "fog": (0.13, 0.085, 0.06),
        "near": 2,
        "far": 7,
        "amount": 0.75,
        "sky": (0.02, 0.025, 0.04),
        "exposure": 1.2,
    }


def cocuk(rng):
    """Pelerininizin ucunu çekiştiren küçük kız: onu göz hizanızdan, yukarıdan görürsünüz."""
    close_up(rng, (-1.5, 3.2, 0.7), 380)
    cloaked((-0.42, 0.35, 0), 0.15, (0.12, 0.08, 0.05), 1.08, 5, "girl")
    beam((-0.27, 0.2, 0.74), (0.12, -0.18, 0.8), 0.06, cloth("girl-arm", (0.12, 0.08, 0.05)), rng)
    put(
        lathe(
            smooth_profile([(0.5, 0), (0.42, 0.7), (0.34, 1.6)]),
            cloth("hem", (0.05, 0.03, 0.026)),
            folds=7,
            depth=0.14,
            seed=2,
        ),
        (0.5, -0.5, 0),
    )
    camera((-0.05, -1.95, 1.5), (-0.1, 0.6, 0.72), 36)
    return {"fog": (0.13, 0.085, 0.06), "near": 2, "far": 7, "amount": 0.6, "sky": (0.02, 0.025, 0.04), "exposure": 1.4}


def kardes(rng):
    """Kucağında katlanmış, bir kolu ıslak beyaz gömlekle duran genç kadın."""
    close_up(rng, (1.0, 3.4, 1.5), 380)
    cloaked((-0.3, 0.5, 0), 0.12, (0.06, 0.075, 0.1), 1.72, 9, "sister")
    linen = cloth("linen", (0.72, 0.7, 0.64))
    shirt = lathe(
        smooth_profile([(0.02, 0), (0.2, 0.03), (0.24, 0.08), (0.2, 0.14), (0.03, 0.17)]),
        linen,
        folds=5,
        depth=0.1,
        squash=0.6,
        seed=3,
    )
    put(shirt, (-0.3, 0.16, 1.02), (0.25, 0, 0.05))
    put(
        lathe(smooth_profile([(0.05, 0), (0.06, 0.25), (0.045, 0.52), (0.05, 0.6)]), linen, folds=4, depth=0.2, seed=6),
        (-0.12, 0.06, 0.52),
        (0.06, 0.05, 0),
    )
    for side in (-1, 1):
        beam(
            (-0.3 + side * 0.3, 0.42, 1.16),
            (-0.3 + side * 0.13, 0.08, 1.04),
            0.1,
            cloth("sister-arm", (0.06, 0.075, 0.1)),
            rng,
        )
    light((-0.9, -0.5, 0.8), 7, WARM, 0.2)
    camera((0.08, -1.9, 1.42), (0.05, 0.8, 1.3), 34)
    return {"fog": (0.1, 0.09, 0.09), "near": 2, "far": 7, "amount": 0.65, "sky": (0.02, 0.025, 0.04), "exposure": 1.3}


# --------------------------------------------------------------------------- çizim ve boya
def render(build, name):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _BLOCKS.clear()
    look = build(random.Random(f"varnesk-{name}"))
    scene = bpy.context.scene
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (*look["sky"], 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    scene.world = world
    scene.render.engine = "CYCLES"
    scene.cycles.samples, scene.cycles.use_denoising = SAMPLES, True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.max_bounces, scene.cycles.sample_clamp_indirect = 5, 4
    scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
    scene.render.resolution_percentage = SCALE
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = look.get("exposure", 0.9)
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "color.png")
        bpy.ops.render.render(write_still=True)
        color = cv2.imread(scene.render.filepath).astype(np.float32) / 255
    depth = distances(color.shape[1], color.shape[0])
    return paint(color, depth, look)


def distances(width, height):
    """Kameradan uzaklık: sis katmanı için çeyrek boyda ışın atılır."""
    scene, eye = bpy.context.scene, bpy.context.scene.camera
    graph = bpy.context.evaluated_depsgraph_get()
    corners = [eye.matrix_world.to_3x3() @ v for v in eye.data.view_frame(scene=scene)]
    right, down = corners[0] - corners[3], corners[2] - corners[3]
    origin, small = eye.matrix_world.translation, (height // 4, width // 4)
    found = np.full(small, 400.0, np.float32)
    for row in range(small[0]):
        for col in range(small[1]):
            ray = corners[3] + right * ((col + 0.5) / small[1]) + down * ((row + 0.5) / small[0])
            hit, place, *_ = scene.ray_cast(graph, origin, ray.normalized())
            if hit:
                found[row, col] = (place - origin).length
    return cv2.resize(found, (width, height), interpolation=cv2.INTER_LINEAR)


def kuwahara(image, radius):
    """Fırça izi: her noktada en sakin komşu bölgenin rengi alınır."""
    size = radius + 1
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    best, result = None, np.zeros_like(image)
    for ay in (0, radius):
        for ax in (0, radius):
            anchor = (ax, ay)
            mean = cv2.boxFilter(image, -1, (size, size), anchor=anchor)
            m = cv2.boxFilter(gray, -1, (size, size), anchor=anchor)
            spread = cv2.boxFilter(gray * gray, -1, (size, size), anchor=anchor) - m * m
            better = np.ones_like(spread, bool) if best is None else spread < best
            result[better] = mean[better]
            best = spread.copy() if best is None else np.minimum(best, spread)
    return result


def paint(color, depth, look):
    height, width = depth.shape
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    x, y = x / width, y / height
    rng = np.random.default_rng(7)
    veil = np.zeros((height, width), np.float32)
    for cells, weight in ((5, 0.5), (11, 0.3), (27, 0.2)):
        cloud = rng.random((cells, cells * 2), np.float32)
        veil += weight * cv2.resize(cloud, (width, height), interpolation=cv2.INTER_CUBIC)
    far = np.clip((depth - look["near"]) / (look["far"] - look["near"]), 0, 1)
    fog = np.clip(far**0.8 * look["amount"] * (0.6 + 0.8 * veil), 0, 0.95)[..., None]
    tint = np.array(look["fog"][::-1], np.float32) * (0.75 + 0.6 * veil[..., None])
    if look.get("dawn"):  # doğuda ilk ışık, ufka yakın
        band = np.exp(-(((y - 0.47) / 0.09) ** 2)) * np.exp(-(((x - 0.2) / 0.3) ** 2))
        tint = tint + band[..., None] * np.array([0.1, 0.17, 0.32], np.float32)
    image = color * (1 - fog) + tint * fog
    bright = np.clip(color - 0.55, 0, 1)
    for blur, amount in ((9, 0.35), (34, 0.45), (100, 0.6)):
        small = cv2.resize(bright, (width // 4, height // 4), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), blur / 4)
        image += amount * cv2.resize(small, (width, height))
    unit = max(1, round(width / 640))
    brushed = kuwahara(np.clip(image, 0, 1).astype(np.float32), unit + 1)
    image = brushed * 0.72 + np.clip(image, 0, 1) * 0.28
    grain = cv2.GaussianBlur(rng.normal(0, 1, (height, width)).astype(np.float32), (0, 0), 1.1)
    image *= 1 + 0.045 * grain[..., None]
    shade = 1 - 0.5 * np.clip((x - 0.52) / 0.48, 0, 1) ** 1.3 - 0.25 * np.clip((y - 0.72) / 0.28, 0, 1)
    edge = 1 - 0.35 * np.clip(np.hypot((x - 0.42) * 1.1, y - 0.5) - 0.42, 0, 1) * 1.6
    image = np.clip(image * (shade * edge)[..., None], 0, 1)
    return (image * 255).astype(np.uint8)


SCENES = {build.__name__: build for build in (avlu, salon, sur, merdiven, zindan, devriye, cocuk, kardes)}

if __name__ == "__main__":
    folder = Path(os.environ.get("KALE_OUT", OUT))
    for wanted in sys.argv[1:] or SCENES:
        target = folder / f"scene-kale-{wanted}.jpg"
        cv2.imwrite(str(target), render(SCENES[wanted], wanted), [cv2.IMWRITE_JPEG_QUALITY, 88])
        print(target)
