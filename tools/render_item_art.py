"""Envanterdeki eşya resimlerini çizer: PROJECT/art/item-<ad>.jpg (kendi modellerimiz, dış görsel yok).

    pip install bpy                                  # Blender'ın Python paketi, Python 3.13
    python tools/render_item_art.py                  # hepsi
    python tools/render_item_art.py lantern dagger   # yalnız adı verilenler
    python tools/build_art_webp.py                   # ardından WebP kopyaları

Her eşya aşağıda basit parçalardan kurulur, aynı koyu taşın üstünde aynı ışıkla resimlenir. Eşya eklemek için
``@item`` ile işaretli bir işlev yazıp ``PROJECT/room-pack.js`` içindeki eşlemeye adını ekle.
"""

import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector, noise

OUT = Path(__file__).resolve().parents[1] / "PROJECT" / "art"
SIZE = 512
SAMPLES = 96
ITEMS = {}


def item(view="flat", turn=0.0):
    """``flat``: taşın üstünde yatan eşya; ``stand``: ayakta duran eşya. ``turn``: tuvalde kaç derece dönük."""

    def add(build):
        ITEMS[build.__name__] = (build, view, turn)
        return build

    return add


# --------------------------------------------------------------------------- malzemeler
def material(name, color, rough=0.5, metal=0.0, dark=0.45, scale=8.0, bump=0.15, detail=8.0, glass=0.0, glow=0.0):
    """Lekeli, hafif pürüzlü yüzey: renk iki ton arasında gezinir, pürüz ışığı kırar."""
    found = bpy.data.materials.get(name)
    if found:
        return found
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes["Principled BSDF"]
    coord = tree.nodes.new("ShaderNodeTexCoord")
    stain = tree.nodes.new("ShaderNodeTexNoise")
    stain.inputs["Scale"].default_value = scale
    stain.inputs["Detail"].default_value = detail
    stain.inputs["Roughness"].default_value = 0.65
    ramp = tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.36
    ramp.color_ramp.elements[1].position = 0.64
    ramp.color_ramp.elements[0].color = (*(c * dark for c in color), 1)
    ramp.color_ramp.elements[1].color = (*color, 1)
    dent = tree.nodes.new("ShaderNodeBump")
    dent.inputs["Strength"].default_value = bump
    dent.inputs["Distance"].default_value = 0.04
    grain = tree.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = scale * 5
    grain.inputs["Detail"].default_value = 6
    link = tree.links.new
    link(coord.outputs["Object"], stain.inputs["Vector"])
    link(coord.outputs["Object"], grain.inputs["Vector"])
    link(stain.outputs["Fac"], ramp.inputs["Fac"])
    link(ramp.outputs["Color"], shader.inputs["Base Color"])
    link(grain.outputs["Fac"], dent.inputs["Height"])
    link(dent.outputs["Normal"], shader.inputs["Normal"])
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Transmission Weight"].default_value = glass
    if glow:
        shader.inputs["Emission Color"].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = glow
    return mat


STEEL = dict(color=(0.55, 0.56, 0.58), rough=0.3, metal=1.0, dark=0.5, scale=3, bump=0.06)
IRON = dict(color=(0.2, 0.19, 0.18), rough=0.5, metal=1.0, dark=0.4, scale=6, bump=0.3)
BRASS = dict(color=(0.75, 0.47, 0.17), rough=0.32, metal=1.0, dark=0.4, scale=5, bump=0.12)
GOLD = dict(color=(0.95, 0.62, 0.22), rough=0.25, metal=1.0, dark=0.6, scale=5, bump=0.08)
WOOD = dict(color=(0.24, 0.115, 0.05), rough=0.55, dark=0.45, scale=4, bump=0.25)
LEATHER = dict(color=(0.2, 0.085, 0.036), rough=0.55, dark=0.45, scale=5, bump=0.4)
DARK_LEATHER = dict(color=(0.075, 0.045, 0.03), rough=0.45, dark=0.5, scale=6, bump=0.45)
BONE = dict(color=(0.72, 0.6, 0.42), rough=0.45, dark=0.55, scale=5, bump=0.2)
CLOTH = dict(color=(0.34, 0.27, 0.19), rough=0.95, dark=0.6, scale=6, bump=0.6)
PAPER = dict(color=(0.7, 0.55, 0.34), rough=0.9, dark=0.65, scale=4, bump=0.2)
WAX = dict(color=(0.5, 0.05, 0.03), rough=0.35, dark=0.6, scale=4, bump=0.1)


def mat(name, preset, **change):
    return material(name, **{**preset, **change})


# --------------------------------------------------------------------------- parçalar
def finish(obj, surface, bevel=0.0, smooth=True, segments=3):
    obj.data.materials.append(surface)
    if bevel:
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = segments
        mod.limit_method = "ANGLE"
    if smooth and hasattr(obj.data, "polygons"):
        for face in obj.data.polygons:
            face.use_smooth = True
        mod = obj.modifiers.new("normals", "WEIGHTED_NORMAL")
        mod.keep_sharp = True
    return obj


def mesh(name, verts, faces):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return obj


def soften(points, parts=7):
    """Köşeli kesiti noktalardan geçen Catmull-Rom eğrisine çevirir (üflenmiş cam, dikilmiş kese)."""
    spread = [points[0], *points, points[-1]]
    curve = []
    for a, b, c, d in zip(spread, spread[1:], spread[2:], spread[3:]):
        for i in range(parts):
            t = i / parts
            r, h = (
                0.5 * (2 * q + (r - p) * t + (2 * p - 5 * q + 4 * r - s) * t**2 + (3 * q - p - 3 * r + s) * t**3)
                for p, q, r, s in zip(a, b, c, d)
            )
            curve.append((max(0.0, r), h))
    return [*curve, points[-1]]


def lathe(points, surface, at=(0, 0, 0), steps=72, axis="Z", wobble=0.0, soft=False):
    """(yarıçap, yükseklik) noktalarını eksen çevresinde döndürür."""
    points = soften(points) if soft else points
    verts, faces = [], []
    for radius, height in points:
        for i in range(steps):
            a = math.tau * i / steps
            r = radius * (1 + wobble * noise.noise(Vector((math.cos(a) * 1.5, math.sin(a) * 1.5, height * 2))))
            p = (r * math.cos(a), r * math.sin(a), height)
            if axis == "X":
                p = (p[2], p[0], p[1])
            elif axis == "Y":
                p = (p[0], p[2], p[1])
            verts.append(tuple(p[k] + at[k] for k in range(3)))
    for ring in range(len(points) - 1):
        for i in range(steps):
            j = (i + 1) % steps
            faces.append((ring * steps + i, ring * steps + j, (ring + 1) * steps + j, (ring + 1) * steps + i))
    obj = mesh("lathe", verts, faces)
    return finish(obj, surface)


def box(size, at, surface, bevel=0.03, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=at, rotation=rot)
    obj = bpy.context.object
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(obj, surface, bevel)


def ball(radius, at, surface, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=at, segments=48, ring_count=24)
    obj = bpy.context.object
    obj.scale = scale
    return finish(obj, surface)


def ring(radius, thick, at, surface, rot=(0, 0, 0), scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_torus_add(
        major_radius=radius, minor_radius=thick, location=at, rotation=rot, major_segments=64, minor_segments=16
    )
    obj = bpy.context.object
    obj.scale = scale
    return finish(obj, surface)


def tube(points, thick, surface, closed=False, taper=None):
    """Noktalardan geçen yumuşak boru: ip, sap, kiriş."""
    data = bpy.data.curves.new("tube", "CURVE")
    data.dimensions = "3D"
    data.bevel_depth = thick
    data.bevel_resolution = 6
    data.resolution_u = 16
    data.use_fill_caps = True
    line = data.splines.new("BEZIER")
    line.bezier_points.add(len(points) - 1)
    for i, (point, p) in enumerate(zip(line.bezier_points, points, strict=True)):
        point.co = p
        point.handle_left_type = point.handle_right_type = "AUTO"
        if taper:
            point.radius = taper[i]
    line.use_cyclic_u = closed
    obj = bpy.data.objects.new("tube", data)
    bpy.context.collection.objects.link(obj)
    data.materials.append(surface)
    return obj


def blade(outline, thick, surface, at=(0, 0, 0), spine=None):
    """Kenarı sıfıra inen, ortası kalın namlu. ``outline``: (x, üst y, alt y) kesitleri; ``spine``: sırtın oranı."""
    verts, faces = [], []
    for x, top, low in outline:
        mid = low + (top - low) * (0.5 if spine is None else spine)
        for y, z in ((top, 0), (mid, thick), (low, 0), (mid, -thick)):
            verts.append((x + at[0], y + at[1], z + at[2]))
    for s in range(len(outline) - 1):
        for k in range(4):
            a, b = s * 4 + k, s * 4 + (k + 1) % 4
            faces.append((a, b, b + 4, a + 4))
    faces += [(3, 2, 1, 0), tuple(len(verts) - 4 + k for k in range(4))]
    return finish(mesh("blade", verts, faces), surface, smooth=False)


def plate(outline, thick, surface, at=(0, 0, 0), bevel=0.03, dome=0.0):
    """2B dış çizgiden kalın levha. ``dome``: ortası ne kadar bombeli."""
    bpy.ops.object.select_all(action="DESELECT")
    n = len(outline)
    verts = [(x, y, 0) for x, y in outline] + [(x, y, thick) for x, y in outline]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    obj = mesh("plate", verts, faces)
    obj.location = at
    if dome:
        remesh = obj.modifiers.new("remesh", "REMESH")
        remesh.mode = "VOXEL"
        remesh.voxel_size = 0.035
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.modifier_apply(modifier="remesh")
        reach = max(math.hypot(x, y) for x, y in outline)
        for v in obj.data.vertices:
            v.co.z += dome * max(0, 1 - (math.hypot(v.co.x, v.co.y) / reach) ** 2)
        soft = obj.modifiers.new("soft", "SMOOTH")
        soft.iterations = 12
        return finish(obj, surface)
    return finish(obj, surface, bevel)


def sheet(width, depth, height, surface, at=(0, 0, 0), cells=110, thick=0.03):
    """Kumaş: ``height(x, y)`` yüksekliğiyle kıvrılan dokuma."""
    verts, faces = [], []
    for i in range(cells + 1):
        for j in range(cells + 1):
            x, y = width * (i / cells - 0.5), depth * (j / cells - 0.5)
            p = height(x, y)
            px, py, pz = p if isinstance(p, tuple) else (x, y, p)
            verts.append((px + at[0], py + at[1], pz + at[2]))
    for i in range(cells):
        for j in range(cells):
            a = i * (cells + 1) + j
            faces.append((a, a + 1, a + cells + 2, a + cells + 1))
    obj = mesh("sheet", verts, faces)
    solid = obj.modifiers.new("solid", "SOLIDIFY")
    solid.thickness = thick
    return finish(obj, surface)


def wrap(x0, x1, radius, surface, turns=9, at=(0, 0, 0)):
    """X ekseni boyunca sapa sarılmış deri şerit."""
    points = []
    for i in range(turns * 8 + 1):
        t = i / (turns * 8)
        a = math.tau * turns * t
        points.append((x0 + (x1 - x0) * t + at[0], math.cos(a) * radius + at[1], math.sin(a) * radius + at[2]))
    return tube(points, (x1 - x0) / turns * 0.42, surface)


def rod(x0, x1, radius, surface, at=(0, 0, 0)):
    return lathe([(0, x0), (radius, x0), (radius, x1), (0, x1)], surface, at=at, axis="X", steps=40)


# --------------------------------------------------------------------------- silahlar
def hilt(grip, guard, surface=BRASS, radius=0.075, pommel=0.13):
    rod(-grip, 0.02, radius * 0.8, mat("grip", DARK_LEATHER))
    wrap(-grip + 0.04, -0.03, radius, mat("grip2", LEATHER), turns=max(5, int(grip * 11)))
    ball(pommel, (-grip - pommel * 0.7, 0, 0), mat("hilt", surface), (0.9, 1, 0.75))
    tube(
        [(0.1, -guard, 0), (0.03, -guard * 0.5, 0), (0.02, 0, 0), (0.03, guard * 0.5, 0), (0.1, guard, 0)],
        0.06,
        mat("hilt", surface),
        taper=[1.3, 0.85, 1.15, 0.85, 1.3],
    )


def straight(length, half, tip=0.3):
    return [(0, half, -half), (length - tip, half * 0.82, -half * 0.82), (length, 0.004, -0.004)]


@item(turn=48)
def sword():
    blade(straight(2.5, 0.15), 0.05, mat("steel", STEEL))
    hilt(0.62, 0.42)


@item(turn=48)
def greatsword():
    blade(straight(3.3, 0.2, 0.42), 0.06, mat("steel", STEEL))
    blade([(0.02, 0.32, -0.32), (0.34, 0.2, -0.2)], 0.05, mat("steel", STEEL))
    hilt(1.05, 0.62, surface=IRON, pommel=0.15)


@item(turn=48)
def shortsword():
    blade(straight(1.55, 0.17, 0.38), 0.05, mat("steel", STEEL))
    hilt(0.5, 0.3)


@item(turn=48)
def dagger():
    blade(straight(1.15, 0.13, 0.45), 0.045, mat("steel", STEEL))
    hilt(0.46, 0.25, surface=IRON, pommel=0.1)


@item(turn=48)
def scimitar():
    cuts = []
    for i in range(25):
        t = i / 24
        mid = 0.42 * t * t
        half = 0.12 + 0.07 * math.sin(t * math.pi * 0.85)
        cuts.append((2.2 * t, mid + half * (1 - t**7), mid - half * (1 - t**3 * 0.9)))
    blade(cuts, 0.045, mat("steel", STEEL), spine=0.75)
    hilt(0.52, 0.28)


@item(turn=30)
def sickle():
    cuts = []
    steel = mat("steel", STEEL)
    for i in range(41):
        a = math.radians(-100 + 235 * i / 40)
        w = 0.17 * math.sin(math.pi * (0.12 + 0.88 * (1 - i / 40))) + 0.004
        cuts.append((a, 0.78 + w * 0.3, 0.78 - w))
    verts, faces = [], []
    for a, outer, inner in cuts:
        for r, z in ((outer, 0), ((outer + inner) / 2 + 0.03, 0.035), (inner, 0), ((outer + inner) / 2 + 0.03, -0.035)):
            verts.append((0.95 + r * math.cos(a), 0.78 + r * math.sin(a), z))
    for s in range(len(cuts) - 1):
        for k in range(4):
            p, q = s * 4 + k, s * 4 + (k + 1) % 4
            faces.append((p, q, q + 4, p + 4))
    finish(mesh("sickle", verts, faces), steel, smooth=False)
    rod(-0.35, 0.85, 0.085, mat("wood", WOOD))
    ring(0.09, 0.025, (0.78, 0, 0), mat("brass", BRASS), (0, math.pi / 2, 0))
    ball(0.1, (-0.36, 0, 0), mat("wood", WOOD))


def axe_head(reach, wide, x=0.0, side=1):
    outline = [
        (x - 0.14, 0.06 * side),
        (x - 0.17, reach * 0.42 * side),
        (x - wide * 0.72, reach * 0.8 * side),
        (x - wide, reach * 0.93 * side),
        (x - wide * 0.45, reach * 1.04 * side),
        (x + wide * 0.1, reach * 1.07 * side),
        (x + wide * 0.62, reach * 0.98 * side),
        (x + wide * 0.45, reach * 0.8 * side),
        (x + 0.15, reach * 0.4 * side),
        (x + 0.13, 0.06 * side),
    ]
    if side < 0:
        outline.reverse()
    verts, faces = [], []
    n = len(outline)
    for z in (-1, 1):
        for px, py in outline:
            edge = min(1, max(0.06, 1.25 - abs(py) / reach * 1.2))
            verts.append((px, py, z * 0.1 * edge))
    faces = [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
    faces += [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]
    finish(mesh("axe", verts, faces), mat("steel", STEEL), bevel=0.008, smooth=False)


@item(turn=52)
def handaxe():
    rod(-1.55, 0.3, 0.075, mat("wood", WOOD))
    axe_head(0.72, 0.42)
    box((0.3, 0.24, 0.24), (0, -0.02, 0), mat("iron", IRON), 0.04)
    wrap(-1.45, -0.85, 0.085, mat("grip2", LEATHER), turns=8)


@item(turn=52)
def greataxe():
    rod(-2.7, 0.42, 0.075, mat("wood", WOOD))
    axe_head(0.95, 0.66)
    axe_head(0.95, 0.66, side=-1)
    box((0.36, 0.28, 0.26), (0, 0, 0), mat("iron", IRON), 0.05)
    lathe([(0.0, 0.8), (0.09, 0.42), (0.0, 0.4)], mat("steel", STEEL), axis="X")
    wrap(-2.6, -1.5, 0.085, mat("grip2", LEATHER), turns=13)


@item(turn=52)
def mace():
    rod(-1.8, 0.2, 0.07, mat("wood", WOOD))
    wrap(-1.75, -1.05, 0.082, mat("grip2", LEATHER), turns=9)
    ball(0.27, (0.28, 0, 0), mat("iron", IRON), (1.15, 1, 1))
    for i in range(8):
        a = math.tau * i / 8
        bpy.ops.mesh.primitive_cube_add(
            size=1, location=(0.28, math.cos(a) * 0.3, math.sin(a) * 0.3), rotation=(a, 0, 0)
        )
        obj = bpy.context.object
        obj.scale = (0.46, 0.26, 0.05)
        finish(obj, mat("steel", STEEL), 0.03)
    ball(0.09, (0.68, 0, 0), mat("brass", BRASS))
    ball(0.1, (-1.85, 0, 0), mat("brass", BRASS))


@item(turn=52)
def flail():
    rod(-1.9, 0, 0.075, mat("wood", WOOD))
    wrap(-1.8, -1.1, 0.088, mat("grip2", LEATHER), turns=9)
    ring(0.09, 0.028, (-0.02, 0, 0), mat("iron", IRON), (0, math.pi / 2, 0))
    x, y = 0.1, 0.0
    for i in range(7):
        a = 0.15 + i * 0.27
        ring(0.075, 0.022, (x, y, 0.02), mat("iron", IRON), (math.pi / 2 * (i % 2), 0, a), (1.45, 1, 1))
        x, y = x + math.cos(a) * 0.14, y + math.sin(a) * 0.14
    core = Vector((x + 0.0, y + 0.3, 0.12))
    ball(0.3, core, mat("iron", IRON))
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(26):
        z = 1 - 2 * (i + 0.5) / 26
        r = math.sqrt(1 - z * z)
        d = Vector((r * math.cos(golden * i), r * math.sin(golden * i), z))
        bpy.ops.mesh.primitive_cone_add(
            radius1=0.06, depth=0.2, location=core + d * 0.36, rotation=d.to_track_quat("Z", "Y").to_euler()
        )
        finish(bpy.context.object, mat("steel", STEEL), smooth=False)


def leaf_point(size, x):
    blade(
        [(x, 0.05, -0.05), (x + size * 0.28, size * 0.2, -size * 0.2), (x + size, 0.003, -0.003)],
        0.05,
        mat("steel", STEEL),
    )
    lathe([(0.075, x - 0.3), (0.06, x), (0.03, x + size * 0.3)], mat("iron", IRON), axis="X")


@item(turn=52)
def spear():
    rod(-2.2, 1.2, 0.055, mat("wood", WOOD))
    leaf_point(0.95, 1.2)
    wrap(0.45, 0.9, 0.064, mat("red", WAX, rough=0.8, bump=0.4), turns=8)


@item(turn=52)
def javelin():
    for y, shift in ((-0.17, 0.0), (0.17, 0.16)):
        before = set(bpy.data.objects)
        rod(-1.6, 0.9, 0.04, mat("wood", WOOD))
        leaf_point(0.6, 0.9)
        for obj in set(bpy.data.objects) - before:
            obj.location = (shift, y, 0)


@item(turn=45)
def bow():
    points = [(-1.62, 0.05, 0), (-1.45, 0.02, 0), (-1.0, 0.34, 0), (-0.4, 0.62, 0), (0, 0.6, 0)]
    points += [(-x, y, z) for x, y, z in reversed(points[:-1])]
    tube(points, 0.062, mat("wood", WOOD), taper=[0.5, 0.6, 0.95, 1.1, 1.2, 1.1, 0.95, 0.6, 0.5])
    tube([(-1.5, 0.03, 0), (0, 0.03, 0), (1.5, 0.03, 0)], 0.011, mat("string", BONE))
    wrap(-0.2, 0.2, 0.085, mat("grip2", LEATHER), turns=7, at=(0, 0.61, 0))
    arrow_y = -0.22
    rod(-1.2, 1.1, 0.022, mat("wood2", WOOD, color=(0.4, 0.24, 0.12)), at=(0, arrow_y, 0))
    blade([(1.08, arrow_y + 0.07, arrow_y - 0.07), (1.36, arrow_y + 0.003, arrow_y - 0.003)], 0.02, mat("steel", STEEL))
    for side in (1, -1):
        plate(
            [(-1.18, 0), (-0.84, 0), (-0.92, 0.1), (-1.22, 0.12)][::1]
            if side > 0
            else [(-1.22, -0.12), (-0.92, -0.1), (-0.84, 0), (-1.18, 0)],
            0.012,
            mat("feather", BONE, color=(0.5, 0.42, 0.33), bump=0.6),
            at=(0, arrow_y, 0),
            bevel=0.003,
        )


@item(turn=52)
def staff():
    rng = random.Random(4)
    points = [(-2.3 + 0.46 * i, 0.05 * rng.uniform(-1, 1), 0.03 * rng.uniform(-1, 1)) for i in range(9)]
    tube(points, 0.075, mat("wood", WOOD, bump=0.6), taper=[0.75] + [rng.uniform(0.9, 1.15) for _ in range(8)])
    for k in range(3):
        a = math.tau * k / 3
        tube(
            [
                (1.35, 0.02 * math.cos(a), 0.02 * math.sin(a)),
                (1.62, 0.23 * math.cos(a), 0.23 * math.sin(a)),
                (1.95, 0.24 * math.cos(a), 0.24 * math.sin(a)),
                (2.2, 0.06 * math.cos(a), 0.06 * math.sin(a)),
            ],
            0.045,
            mat("wood", WOOD, bump=0.6),
            taper=[1.2, 1, 0.8, 0.4],
        )
    ball(0.17, (1.78, 0, 0), mat("ember", BRASS, color=(1.0, 0.3, 0.08), metal=0, glow=2.2, rough=0.15), (1.2, 1, 1))
    wrap(-0.3, 0.35, 0.088, mat("grip2", LEATHER), turns=9)


# --------------------------------------------------------------------------- zırh
SHIELD = [(0, -1.2), (0.42, -0.86), (0.78, -0.32), (0.92, 0.3), (0.9, 0.84), (0.46, 0.94), (0, 1.02)]
SHIELD = SHIELD + [(-x, y) for x, y in reversed(SHIELD[1:-1])]


@item()
def shield():
    plate(SHIELD, 0.1, mat("oxblood", LEATHER, color=(0.26, 0.05, 0.03)), dome=0.3)
    edge = [(x * 1.0, y * 1.0, 0.11) for x, y in SHIELD]
    tube(edge, 0.055, mat("iron", IRON), closed=True)
    lathe([(0.27, 0.36), (0.25, 0.42), (0.17, 0.52), (0, 0.57)], mat("brass", BRASS))
    ring(0.3, 0.035, (0, 0, 0.38), mat("brass", BRASS))
    for a in range(0, 360, 45):
        r = math.radians(a)
        ball(0.04, (0.55 * math.cos(r), 0.55 * math.sin(r), 0.3), mat("brass", BRASS))


TORSO = [(0, -1.02), (0.46, -1.0), (0.62, -0.92), (0.58, -0.4), (0.64, 0.1), (0.66, 0.42), (1.12, 0.36), (1.2, 0.72)]
TORSO += [(0.78, 0.98), (0.34, 1.08), (0.24, 0.9), (0, 0.82)]
TORSO = TORSO + [(-x, y) for x, y in reversed(TORSO[1:-1])]


def torso(surface):
    return plate(TORSO, 0.24, surface, dome=0.36)


def torso_top(x, y):
    """Göğsün yaklaşık yüksekliği: üstüne konan parça gömülmesin."""
    return 0.24 + 0.36 * max(0, 1 - (x * x + y * y) / 1.62)


@item()
def leather():
    torso(mat("leather", LEATHER))
    for y in (-0.62, -0.2, 0.22):
        half = 0.57 if y < 0 else 0.62
        tube(
            [
                (-half, y, 0.2),
                (-half * 0.6, y, torso_top(half * 0.6, y) + 0.01),
                (0, y, torso_top(0, y) + 0.01),
                (half * 0.6, y, torso_top(half * 0.6, y) + 0.01),
                (half, y, 0.2),
            ],
            0.045,
            mat("dark", DARK_LEATHER),
        )
        ring(0.09, 0.022, (0, y, torso_top(0, y) + 0.06), mat("brass", BRASS))
    tube([(-0.26, 0.92, 0.3), (0, 0.72, 0.5), (0.26, 0.92, 0.3)], 0.045, mat("dark", DARK_LEATHER))


@item()
def studded():
    torso(mat("dark", DARK_LEATHER, color=(0.12, 0.065, 0.04)))
    for row in range(8):
        for col in range(-3, 4):
            x, y = col * 0.18 + (row % 2) * 0.09, -0.82 + row * 0.2
            if abs(x) < 0.55:
                ball(0.036, (x, y, torso_top(x, y) + 0.005), mat("steel", STEEL), (1, 1, 0.8))
    tube(
        [(-0.6, -0.72, 0.18), (-0.3, -0.72, 0.42), (0, -0.72, 0.5), (0.3, -0.72, 0.42), (0.6, -0.72, 0.18)],
        0.05,
        mat("leather", LEATHER),
    )
    box((0.24, 0.2, 0.05), (0, -0.72, 0.56), mat("brass", BRASS), 0.02)


@item()
def chain():
    """Halkalar tek tek: gömlek biçimine dizilmiş zincir örgü."""
    torso(mat("under", CLOTH, color=(0.05, 0.045, 0.04)))
    steel = mat("ringsteel", STEEL, color=(0.42, 0.42, 0.44), rough=0.35)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.05, minor_radius=0.013, major_segments=16, minor_segments=6)
    link = finish(bpy.context.object, steel)
    link.location = (0, 0, -9)

    def inside(x, y):
        hit = False
        for i, (ax, ay) in enumerate(TORSO):
            bx, by = TORSO[i - 1]
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                hit = not hit
        return hit

    for row in range(36):
        for col in range(-17, 18):
            x, y = col * 0.072 + (row % 2) * 0.036, -1.02 + row * 0.06
            if inside(x * 1.03, y * 1.02):
                copy = link.copy()
                copy.location = (x, y, torso_top(x, y) + 0.015)
                copy.rotation_euler = (0.55 * (1 if row % 2 else -1) - y * 0.3, x * 0.5, 0)
                bpy.context.collection.objects.link(copy)
    link.hide_render = True
    link["skip"] = True
    tube([(-0.3, 0.98, 0.3), (0, 0.78, 0.5), (0.3, 0.98, 0.3)], 0.05, mat("leather", LEATHER))


# --------------------------------------------------------------------------- donanım
@item("stand")
def pack():
    body = mat("leather", LEATHER, color=(0.24, 0.12, 0.055))
    dark = mat("dark", DARK_LEATHER)
    obj = box((1.3, 0.72, 1.35), (0, 0, 0.7), body, 0.24)
    obj.modifiers["bevel"].segments = 8
    flap = box((1.34, 0.78, 0.62), (0, -0.03, 1.12), mat("flap", LEATHER, color=(0.18, 0.075, 0.03)), 0.2)
    flap.modifiers["bevel"].segments = 8
    for x in (-0.36, 0.36):
        box((0.12, 0.05, 0.95), (x, -0.42, 0.8), dark, 0.02)
        box((0.2, 0.06, 0.17), (x, -0.45, 0.62), mat("brass", BRASS), 0.025)
    pocket = box((0.78, 0.2, 0.42), (0, -0.42, 0.3), body, 0.08)
    pocket.modifiers["bevel"].segments = 6
    lathe(
        [(0, -0.82), (0.2, -0.82), (0.23, -0.6), (0.23, 0.6), (0.2, 0.82), (0, 0.82)],
        mat("roll", CLOTH),
        at=(0, 0, 1.68),
        axis="X",
    )
    for x in (-0.45, 0.45):
        ring(0.235, 0.03, (x, 0, 1.68), dark, (0, math.pi / 2, 0))


@item()
def symbol():
    gold = mat("gold", GOLD)
    ring(0.62, 0.06, (0, 0, 0.08), gold)
    lathe([(0, 0.0), (0.58, 0.0), (0.58, 0.07), (0, 0.1)], mat("iron", IRON))
    for i in range(12):
        a = math.tau * i / 12
        size = 0.55 if i % 3 == 0 else 0.34
        obj = blade([(0.16, 0.06, -0.06), (size, 0.002, -0.002)], 0.045, gold, at=(0, 0, 0))
        obj.rotation_euler = (0, 0, a)
        obj.location = (0, 0, 0.12)
    ball(0.17, (0, 0, 0.14), mat("ember", BRASS, color=(1.0, 0.3, 0.08), metal=0, glow=1.6, rough=0.15), (1, 1, 0.6))
    ring(0.09, 0.025, (0, 0.74, 0.08), gold)
    tube(
        [
            (0, 0.8, 0.05),
            (0.35, 1.05, 0.04),
            (0.8, 0.85, 0.04),
            (0.98, 0.3, 0.04),
            (0.8, -0.3, 0.04),
            (0.98, -0.75, 0.04),
        ],
        0.022,
        mat("cord", DARK_LEATHER),
    )


@item()
def focus():
    crystal = mat("crystal", BRASS, color=(0.55, 0.78, 0.9), metal=0, rough=0.06, glass=0.75, dark=0.7, bump=0.02)
    for length, radius, a, shift in ((1.5, 0.24, 0.0, 0), (1.0, 0.16, 0.5, -0.26), (0.85, 0.15, -0.55, 0.25)):
        obj = lathe(
            [(0, -0.1), (radius, 0.05), (radius * 0.92, length * 0.72), (0, length)], crystal, axis="Y", steps=6
        )
        for face in obj.data.polygons:
            face.use_smooth = False
        obj.modifiers.clear()
        obj.rotation_euler = (0, 0, a)
        obj.location = (shift, -0.35, 0.24)
    ball(0.02, (0, 0.2, 0.24), mat("cold", BRASS, color=(0.4, 0.75, 1), metal=0, glow=40))
    for i in range(6):
        ring(
            0.33 - i * 0.012,
            0.035,
            (0, -0.45 - i * 0.065, 0.24),
            mat("grip2", LEATHER),
            (math.pi / 2, 0, 0.05 * (i % 2)),
            (1.15, 1, 1),
        )
    lathe([(0.3, -0.95), (0.34, -0.8), (0.3, -0.42)], mat("iron", IRON), at=(0, 0, 0.24), axis="Y")


@item(turn=-14)
def book():
    cover = mat("cover", LEATHER, color=(0.13, 0.045, 0.03))
    box((1.42, 1.9, 0.07), (0, 0, 0.05), cover, 0.03)
    box((1.42, 1.9, 0.07), (0, 0, 0.47), cover, 0.03)
    lathe([(0, -0.95), (0.24, -0.95), (0.24, 0.95), (0, 0.95)], cover, at=(-0.68, 0, 0.26), axis="Y")
    for i in range(14):
        box((1.3, 1.78, 0.022), (0.03, 0, 0.1 + i * 0.025), mat("paper", PAPER), 0.004)
    brass = mat("brass", BRASS)
    for x in (-0.52, 0.6):
        for y in (-0.84, 0.84):
            box((0.24, 0.24, 0.05), (x, y, 0.5), brass, 0.02)
    ring(0.32, 0.035, (0.04, 0, 0.52), brass)
    ring(0.2, 0.02, (0.04, 0, 0.52), brass)
    ball(0.11, (0.04, 0, 0.52), mat("ember", BRASS, color=(1.0, 0.3, 0.08), metal=0, glow=1.6, rough=0.15), (1, 1, 0.5))
    for y in (-0.42, 0.42):
        box((0.3, 0.16, 0.5), (0.72, y, 0.27), brass, 0.03)


@item(turn=42)
def instrument():
    body = []
    for i in range(48):
        a = math.tau * i / 48
        r = 0.62 * (1 + 0.16 * math.cos(a))
        body.append((r * math.cos(a) * 1.18, r * math.sin(a)))
    plate(body, 0.3, mat("lute", WOOD, color=(0.34, 0.15, 0.055), rough=0.3), bevel=0.09)
    top = [(x * 0.93, y * 0.93) for x, y in body]
    plate(top, 0.02, mat("top", WOOD, color=(0.55, 0.31, 0.13), rough=0.35), at=(0, 0, 0.3), bevel=0.005)
    lathe(
        [(0, 0), (0.2, 0), (0.2, 0.012), (0, 0.012)],
        mat("hole", DARK_LEATHER, color=(0.012, 0.008, 0.006)),
        at=(0.2, 0, 0.322),
    )
    ring(0.215, 0.018, (0.2, 0, 0.33), mat("brass", BRASS))
    box((1.35, 0.19, 0.12), (1.3, 0, 0.32), mat("neck", WOOD, color=(0.1, 0.05, 0.03)), 0.03)
    box((0.5, 0.26, 0.1), (2.15, 0, 0.24), mat("neck", WOOD), 0.03, (0, 0.35, 0))
    box((0.07, 0.42, 0.06), (-0.4, 0, 0.35), mat("neck", WOOD), 0.02)
    for k in range(5):
        y = -0.07 + k * 0.035
        tube([(-0.4, y * 1.9, 0.39), (0.6, y * 1.4, 0.4), (1.98, y, 0.4)], 0.006, mat("string", BONE))
    for k in range(6):
        x, side = 2.0 + (k // 2) * 0.14, 1 if k % 2 else -1
        rod(-0.06, 0.06, 0.03, mat("brass", BRASS), at=(x, side * 0.2, 0.24 - (x - 2) * 0.3))


@item("stand")
def potion():
    glass = mat("glass", BRASS, color=(0.9, 0.95, 0.95), metal=0, rough=0.03, glass=1.0, dark=1.0, bump=0.0)
    lathe(
        [
            (0, 0.0),
            (0.42, 0.0),
            (0.6, 0.18),
            (0.66, 0.46),
            (0.56, 0.78),
            (0.24, 1.02),
            (0.19, 1.16),
            (0.19, 1.44),
            (0.27, 1.47),
            (0.27, 1.55),
            (0.2, 1.56),
        ],
        glass,
        soft=True,
    )
    lathe(
        [(0, 0.05), (0.4, 0.05), (0.56, 0.2), (0.61, 0.46), (0.53, 0.7), (0, 0.7)],
        mat("elixir", WAX, color=(0.5, 0.012, 0.012), glow=0.05, rough=0.2, dark=0.3, scale=3),
        soft=True,
    )
    lathe([(0, 1.36), (0.165, 1.36), (0.19, 1.72), (0, 1.74)], mat("cork", WOOD, color=(0.42, 0.26, 0.13), bump=0.6))
    for z in (1.2, 1.25, 1.3):
        ring(0.205, 0.022, (0, 0, z), mat("cord", CLOTH))
    tube([(0.2, -0.05, 1.24), (0.42, -0.35, 1.0), (0.38, -0.6, 0.72)], 0.014, mat("cord", CLOTH))
    box((0.3, 0.02, 0.36), (0.37, -0.64, 0.56), mat("paper", PAPER), 0.005, (0.2, 0.15, 0.2))


@item(turn=-14)
def tools():
    """Açılmış deri rulo, ceplerinde ince maymuncuklar."""
    hide = mat("roll", LEATHER, color=(0.24, 0.12, 0.06))
    sheet(2.3, 1.5, lambda x, y: (x, y, 0.05 + 0.02 * noise.noise(Vector((x * 2, y * 2, 3)))), hide)
    lathe([(0, -0.76), (0.17, -0.76), (0.19, 0), (0.17, 0.76), (0, 0.76)], hide, (1.24, 0, 0.2), axis="Y")
    band = mat("band", DARK_LEATHER)
    box((2.05, 0.34, 0.05), (-0.08, -0.36, 0.1), band, 0.02)
    steel = mat("pick", STEEL, rough=0.3)
    for i, bend in enumerate((0.16, -0.12, 0.05, 0.2, -0.18, 0.1)):
        x = -0.92 + i * 0.34
        top = 0.5 + 0.08 * math.sin(i * 2.1)
        tube([(x, -0.5, 0.15), (x, 0.0, 0.15), (x, top - 0.12, 0.15), (x + bend, top, 0.16)], 0.026, steel)
        box((0.11, 0.42, 0.06), (x, -0.36, 0.15), mat("grip", WOOD if i % 2 else BONE), 0.02)
    ring(0.12, 0.024, (0.85, -0.95, 0.04), steel)


@item(turn=-10)
def robe():
    """Katlanmış yün cüppe, üstünde kuşağı."""
    wool = mat("wool", CLOTH, color=(0.1, 0.095, 0.15), dark=0.45, bump=0.8)
    for k, (w, d) in enumerate(((1.95, 1.6), (1.88, 1.54), (1.9, 1.5), (1.8, 1.46))):

        def fold(x, y, w=w, d=d, k=k):
            edge = max(abs(x) / (w / 2), abs(y) / (d / 2))
            sag = 0.13 * max(0.0, edge - 0.82) / 0.18
            return (x, y, 0.13 + 0.15 * k - sag + 0.045 * noise.noise(Vector((x * 1.8, y * 1.8, k * 5))))

        sheet(w, d, fold, wool, thick=0.1)
    sash = mat("sash", CLOTH, color=(0.5, 0.33, 0.12), bump=0.5)
    for y in (-0.05, 0.05):
        tube(
            [(-0.98, y, 0.3), (-0.9, y, 0.66), (-0.4, y, 0.72), (0.3, y, 0.71), (0.9, y, 0.66), (0.98, y, 0.3)],
            0.045,
            sash,
        )
    ball(0.12, (0.1, 0, 0.75), sash, (1.1, 1, 0.8))
    tube([(0.1, -0.05, 0.76), (0.25, -0.4, 0.72), (0.18, -0.7, 0.66), (0.24, -0.86, 0.3)], 0.04, sash)
    tube([(0.05, -0.05, 0.76), (-0.08, -0.4, 0.72), (-0.02, -0.68, 0.68), (-0.1, -0.86, 0.32)], 0.04, sash)


@item("stand")
def purse():
    hide = mat("leather", LEATHER, color=(0.27, 0.13, 0.06))
    points = [
        (0, 0),
        (0.5, 0.0),
        (0.72, 0.16),
        (0.78, 0.4),
        (0.66, 0.68),
        (0.4, 0.9),
        (0.24, 1.0),
        (0.2, 1.06),
        (0.27, 1.16),
        (0.4, 1.3),
        (0.38, 1.31),
        (0.2, 1.12),
    ]
    obj = lathe(points, hide, steps=120, soft=True)
    for v in obj.data.vertices:
        a = math.atan2(v.co.y, v.co.x)
        if v.co.z > 0.5:
            k = 1 + 0.11 * math.sin(a * 11) * min(1, (v.co.z - 0.5) * 2)
            v.co.x *= k
            v.co.y *= k
    ring(0.25, 0.035, (0, 0, 1.04), mat("cord", DARK_LEATHER))
    tube(
        [(0.2, -0.16, 1.04), (0.34, -0.42, 0.86), (0.3, -0.7, 0.55), (0.42, -0.8, 0.3)],
        0.024,
        mat("cord", DARK_LEATHER),
    )
    gold = mat("gold", GOLD)
    rng = random.Random(7)
    for x, y, z in (
        (-0.55, -0.85, 0.03),
        (-0.2, -1.05, 0.03),
        (-0.4, -0.95, 0.09),
        (0.35, -1.0, 0.03),
        (0.85, -0.62, 0.03),
        (-0.95, -0.45, 0.03),
    ):
        coin = lathe(
            [(0, -0.028), (0.17, -0.028), (0.18, 0), (0.17, 0.028), (0.145, 0.028), (0.14, 0.016), (0, 0.016)],
            gold,
            at=(0, 0, 0),
        )
        coin.location = (x, y, z)
        coin.rotation_euler = (rng.uniform(-0.2, 0.2), rng.uniform(-0.2, 0.2), 0)


# --------------------------------------------------------------------------- bulunan eşyalar (WARES.json anahtarları)
@item("stand", turn=0)
def brass_box():
    brass = mat("brass", BRASS)
    box((1.5, 1.0, 0.62), (0, 0, 0.32), brass, 0.06)
    box((1.56, 1.06, 0.2), (0, 0, 0.72), mat("lid", BRASS, color=(0.6, 0.35, 0.12)), 0.06)
    wax = mat("wax", WAX, color=(0.2, 0.018, 0.012), rough=0.5, bump=0.35)
    lathe([(0, 0), (0.3, 0.0), (0.33, 0.04), (0.27, 0.09), (0.2, 0.06), (0, 0.06)], wax, at=(0, -0.0, 0.81), wobble=0.4)
    # Kapağın çevresi mühür mumuyla kapalı: dalgalı dikiş ve birkaç düzensiz akıntı.
    seam = [(-0.78 + i * 0.13, -0.53, 0.62 + 0.02 * math.sin(i * 1.9)) for i in range(13)]
    tube(seam, 0.045, wax)
    for x, drop, thick in ((-0.58, 0.1, 0.05), (-0.13, 0.26, 0.036), (-0.04, 0.12, 0.045), (0.49, 0.17, 0.04)):
        tube([(x, -0.535, 0.62), (x + 0.012, -0.545, 0.62 - drop)], thick, wax, taper=[1.2, 0.7])
    for x in (-0.68, 0.68):
        for y in (-0.44, 0.44):
            ball(0.07, (x, y, 0.03), mat("iron", IRON))


@item(turn=48)
def rusty_knife():
    rust = mat("rust", IRON, color=(0.4, 0.13, 0.045), rough=0.6, metal=0.7, dark=0.3, scale=9, bump=0.5)
    blade([(0, 0.13, -0.13), (0.9, 0.15, -0.12), (1.3, 0.1, -0.06), (1.62, 0.055, 0.05)], 0.045, rust, spine=0.72)
    rod(-0.62, 0.02, 0.085, mat("wood", WOOD))
    wrap(-0.58, -0.05, 0.092, mat("grip2", LEATHER), turns=8)
    box((0.09, 0.4, 0.17), (0, 0, 0), mat("iron", IRON), 0.03)


@item()
def compass():
    brass = mat("brass", BRASS)
    lathe([(0, 0), (0.86, 0), (0.94, 0.08), (0.94, 0.26), (0.86, 0.33), (0.8, 0.33), (0.78, 0.24), (0, 0.24)], brass)
    lathe([(0, 0.25), (0.76, 0.25)], mat("dial", PAPER, color=(0.5, 0.38, 0.22)))
    for i in range(24):
        a = math.tau * i / 24
        long = 0.13 if i % 6 == 0 else 0.07
        box(
            (long, 0.016, 0.008),
            ((0.7 - long / 2) * math.cos(a), (0.7 - long / 2) * math.sin(a), 0.256),
            mat("ink", DARK_LEATHER, color=(0.02, 0.015, 0.01)),
            0.001,
            (0, 0, a),
        )
    for direction, name, preset in ((1, "needle", dict(WAX, metal=0.4)), (-1, "steel", STEEL)):
        obj = blade([(0, 0.085, -0.085), (0.6, 0.004, -0.004)], 0.022, mat(name, preset))
        obj.location = (0, 0, 0.31)
        obj.rotation_euler = (0, 0, 0.95 + (0 if direction > 0 else math.pi))
    ball(0.05, (0, 0, 0.33), brass)
    ring(0.13, 0.03, (0, 1.06, 0.14), brass)
    tube(
        [(0, 1.16, 0.05), (0.3, 1.3, 0.04), (0.75, 1.1, 0.04), (1.12, 0.75, 0.04), (1.15, 0.2, 0.04)],
        0.024,
        mat("cord", DARK_LEATHER),
    )


@item("stand")
def clay_jar():
    clay = mat("clay", CLOTH, color=(0.42, 0.18, 0.09), rough=0.7, bump=0.3)
    lathe(
        [(0, 0), (0.46, 0), (0.64, 0.2), (0.68, 0.5), (0.56, 0.84), (0.42, 0.95), (0.46, 1.06), (0.4, 1.08), (0, 1.08)],
        clay,
        soft=True,
    )
    linen = mat("linen", CLOTH, color=(0.66, 0.56, 0.42))
    steps = 120
    verts, faces = [], []
    rows = [(0, 1.17), (0.2, 1.165), (0.38, 1.14), (0.47, 1.07), (0.47, 0.98), (0.55, 0.86), (0.66, 0.74)]
    for k, (r, z) in enumerate(rows):
        for i in range(steps):
            a = math.tau * i / steps
            fold = max(0, k - 3) * 0.035 * math.sin(a * 13 + math.sin(a * 3))
            verts.append(
                ((r + fold) * math.cos(a), (r + fold) * math.sin(a), z + max(0, k - 5) * 0.06 * math.sin(a * 4))
            )
    for k in range(len(rows) - 1):
        for i in range(steps):
            j = (i + 1) % steps
            faces.append((k * steps + i, k * steps + j, (k + 1) * steps + j, (k + 1) * steps + i))
    finish(mesh("linen", verts, faces), linen).modifiers.new("solid", "SOLIDIFY").thickness = 0.02
    for z in (0.97, 1.02):
        ring(0.485, 0.026, (0, 0, z), mat("cord", CLOTH))
    ink = mat("ink", DARK_LEATHER, color=(0.05, 0.02, 0.015))
    ring(0.17, 0.018, (0, -0.665, 0.46), ink, (math.pi / 2, 0, 0))
    box((0.025, 0.02, 0.3), (0, -0.67, 0.46), ink, 0.004)
    box((0.22, 0.02, 0.025), (0, -0.67, 0.5), ink, 0.004)


@item("stand")
def lantern():
    iron = mat("iron", IRON)
    lathe([(0, 0), (0.62, 0), (0.64, 0.08), (0.5, 0.16), (0.46, 0.2), (0, 0.2)], iron)
    lathe([(0.56, 1.32), (0.6, 1.36), (0.5, 1.48), (0.24, 1.72), (0.13, 1.76), (0.13, 1.86), (0, 1.88)], iron)
    for i in range(8):
        a = math.tau * (i + 0.5) / 8
        tube(
            [
                (0.48 * math.cos(a), 0.48 * math.sin(a), 0.16),
                (0.55 * math.cos(a), 0.55 * math.sin(a), 0.76),
                (0.48 * math.cos(a), 0.48 * math.sin(a), 1.36),
            ],
            0.026,
            iron,
        )
    ring(0.555, 0.024, (0, 0, 0.76), iron)
    lathe(
        [(0.4, 0.2), (0.42, 0.76), (0.4, 1.32)],
        mat("soot", BRASS, color=(0.8, 0.62, 0.42), metal=0, rough=0.25, glass=0.9, dark=0.5, bump=0.05),
    )
    lathe([(0, 0.2), (0.16, 0.2), (0.15, 0.5), (0, 0.52)], mat("candle", PAPER))
    lathe(
        [(0, 0.52), (0.075, 0.62), (0.085, 0.72), (0.04, 0.88), (0, 0.98)],
        mat("flame", BRASS, color=(1.0, 0.46, 0.12), metal=0, glow=26),
    )
    light = bpy.data.lights.new("inner", "POINT")
    light.energy = 34
    light.color = (1, 0.5, 0.2)
    light.shadow_soft_size = 0.1
    lamp = bpy.data.objects.new("inner", light)
    lamp.location = (0, 0, 0.75)
    bpy.context.collection.objects.link(lamp)
    tube([(-0.2, 0, 1.84), (-0.34, 0, 2.08), (0, 0, 2.3), (0.34, 0, 2.08), (0.2, 0, 1.84)], 0.03, iron)


@item(turn=30)
def bone_whistle():
    bone = mat("bone", BONE)
    lathe(
        [
            (0, -1.1),
            (0.11, -1.09),
            (0.13, -0.9),
            (0.12, -0.5),
            (0.1, 0.1),
            (0.12, 0.6),
            (0.19, 0.86),
            (0.16, 1.0),
            (0, 1.02),
        ],
        bone,
        axis="X",
        wobble=0.3,
        soft=True,
    )
    # Kemiğin iki başlı ucu: el feneri değil, kemik olduğu buradan okunur.
    for y in (-0.15, 0.15):
        ball(0.2, (0.98, y, 0.01), bone, (1.05, 0.95, 0.85))
    hole = mat("hole", DARK_LEATHER, color=(0.012, 0.008, 0.006))
    ball(0.075, (-0.6, 0, 0.1), hole, (1.6, 0.9, 0.5))
    for x in (-0.2, 0.08, 0.36):
        ball(0.042, (x, 0, 0.09), hole, (1, 1, 0.5))
    for x in (-0.86, -0.8, -0.74):
        ring(0.125, 0.012, (x, 0, 0), mat("ink", DARK_LEATHER), (0, math.pi / 2, 0))
    ring(0.15, 0.028, (0.7, 0, 0), mat("cord", LEATHER), (0, math.pi / 2, 0))
    tube(
        [
            (0.7, -0.15, 0),
            (1.0, -0.6, -0.12),
            (0.5, -0.95, -0.14),
            (-0.3, -0.8, -0.14),
            (-0.9, -0.6, -0.14),
            (-1.15, -0.1, -0.14),
        ],
        0.026,
        mat("cord", LEATHER),
    )
    for x, y in ((-0.3, -0.8), (-0.62, -0.7), (0.18, -0.92)):
        ball(0.075, (x, y, -0.1), mat("bead", BONE, color=(0.35, 0.13, 0.06)))


@item()
def lead_seal():
    lead = mat("lead", IRON, color=(0.3, 0.31, 0.33), rough=0.45, dark=0.5, bump=0.35)
    lathe([(0, 0), (0.9, 0), (0.98, 0.07), (0.95, 0.2), (0.84, 0.25), (0.76, 0.2), (0, 0.2)], lead, wobble=0.07)
    ring(0.7, 0.022, (0, 0, 0.21), lead)
    wing = [
        (-0.02, -0.5),
        (0.1, -0.2),
        (0.42, -0.32),
        (0.3, -0.1),
        (0.56, -0.1),
        (0.36, 0.08),
        (0.56, 0.2),
        (0.28, 0.24),
        (0.3, 0.44),
        (0.12, 0.36),
        (0.02, 0.52),
        (-0.08, 0.42),
        (-0.24, 0.4),
        (-0.09, 0.3),
        (-0.02, 0.1),
    ]
    plate(wing, 0.09, lead, at=(-0.08, 0, 0.18), bevel=0.03)
    box((0.02, 1.9, 0.012), (-0.2, 0, 0.215), mat("ink", DARK_LEATHER, color=(0.02, 0.015, 0.01)), 0.002, (0, 0, 0.12))
    tube([(0.5, -0.85, 0.06), (0.75, -1.15, 0.03), (0.55, -1.4, 0.03)], 0.03, mat("cord", CLOTH))
    tube([(0.35, -0.9, 0.06), (0.35, -1.2, 0.03), (0.1, -1.42, 0.03)], 0.03, mat("cord", CLOTH))


@item("stand", turn=0.2)
def bone_dice():
    bone, pit = mat("bone", BONE), mat("hole", DARK_LEATHER, color=(0.02, 0.012, 0.008))
    pips = {
        1: [(0, 0)],
        2: [(-1, 1), (1, -1)],
        3: [(-1, 1), (0, 0), (1, -1)],
        6: [(-1, -1), (-1, 0), (-1, 1), (1, -1), (1, 0), (1, 1)],
    }
    # İki zarın da üstü altı: Rusk'ın adı buradan.
    for at, turn in (((-0.62, 0.1), 0.35), ((0.66, -0.25), -0.5)):
        c, s = math.cos(turn), math.sin(turn)
        box((0.95, 0.95, 0.9), (at[0], at[1], 0.45), bone, 0.13, (0, 0, turn))
        for face, count in (("top", 6), ("front", 2), ("side", 3)):
            for u, v in pips[count]:
                u, v = u * 0.23, v * 0.23
                x, y, z = {"top": (u, v, 0.45), "front": (u, -0.475, v), "side": (0.475, u, v)}[face]
                flat = {"top": (1, 1, 0.3), "front": (1, 0.3, 1), "side": (0.3, 1, 1)}[face]
                pip = ball(0.075, (at[0] + x * c - y * s, at[1] + x * s + y * c, 0.45 + z), pit, flat)
                (pip or bpy.context.object).rotation_euler = (0, 0, turn)


SOLE = [
    (0, -1.15),
    (0.3, -1.05),
    (0.38, -0.75),
    (0.31, -0.25),
    (0.37, 0.25),
    (0.47, 0.72),
    (0.38, 1.08),
    (0.08, 1.26),
    (-0.24, 1.12),
    (-0.38, 0.7),
    (-0.33, 0.2),
    (-0.27, -0.3),
    (-0.33, -0.8),
    (-0.24, -1.07),
]


@item(turn=14)
def felt_soles():
    felt = mat("felt", CLOTH, color=(0.27, 0.22, 0.17))
    moss = mat("moss", CLOTH, color=(0.13, 0.18, 0.045), dark=0.4, bump=1.0)
    rng = random.Random(3)
    for side, x, turn in ((1, 0.5, -0.1), (-1, -0.5, 0.16)):
        before = set(bpy.data.objects)
        plate([(px * side, py) for px, py in (SOLE if side > 0 else list(reversed(SOLE)))], 0.13, felt, bevel=0.05)
        if side < 0:
            for _ in range(330):
                y = rng.uniform(-1.0, 1.08)
                half = 0.24 + 0.1 * max(0, y)
                lump = rng.uniform(0.035, 0.08)
                bpy.ops.mesh.primitive_ico_sphere_add(
                    radius=lump, subdivisions=2, location=(rng.uniform(-half, half) - 0.03, y, 0.15)
                )
                finish(bpy.context.object, moss)
        else:
            for i in range(40):
                a = SOLE[i * len(SOLE) // 40]
                b = SOLE[(i * len(SOLE) // 40 + 1) % len(SOLE)]
                t = (i * len(SOLE) / 40) % 1
                px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                ball(0.026, (px * 0.84, py * 0.92, 0.135), mat("stitch", BONE), (1, 1.6, 0.6))
            tube([(0.3, -0.35, 0.1), (0.1, -0.2, 0.36), (-0.27, -0.3, 0.1)], 0.05, mat("dark", DARK_LEATHER))
            tube([(0.4, 0.35, 0.1), (0.05, 0.45, 0.38), (-0.33, 0.3, 0.1)], 0.05, mat("dark", DARK_LEATHER))
        for obj in set(bpy.data.objects) - before:
            obj.location = Vector(
                (
                    x + math.cos(turn) * obj.location.x - math.sin(turn) * obj.location.y,
                    math.sin(turn) * obj.location.x + math.cos(turn) * obj.location.y,
                    obj.location.z,
                )
            )
            obj.rotation_euler[2] += turn


@item(turn=-20)
def smoked_glass():
    hide = mat("dark", DARK_LEATHER, color=(0.14, 0.07, 0.04))
    lathe([(0.66, 0), (0.95, 0), (1.0, 0.07), (0.96, 0.17), (0.68, 0.2), (0.64, 0.1), (0.66, 0)], hide)
    lathe(
        [(0, 0.07), (0.7, 0.07), (0.68, 0.13), (0.4, 0.17), (0, 0.19)],
        mat("smoke", STEEL, color=(0.09, 0.085, 0.085), metal=0.0, rough=0.04, glass=0.35, bump=0.0, dark=0.8),
    )
    for i in range(26):
        a = math.tau * i / 26
        box(
            (0.13, 0.035, 0.03),
            (0.83 * math.cos(a), 0.83 * math.sin(a), 0.2),
            mat("stitch", BONE),
            0.01,
            (0, 0, a + 0.3),
        )
    box((0.26, 1.0, 0.1), (0, -1.38, 0.07), hide, 0.04)
    for y in (-1.1, -1.7):
        ball(0.05, (0, y, 0.13), mat("brass", BRASS))


@item(turn=8)
def tarred_glove():
    hide = mat("glove", LEATHER, color=(0.3, 0.15, 0.07))
    tar = mat("tar", DARK_LEATHER, color=(0.012, 0.01, 0.009), rough=0.12, bump=0.25)
    data = bpy.data.metaballs.new("hand")
    data.resolution = data.render_resolution = 0.025
    data.threshold = 0.25
    hand = bpy.data.objects.new("hand", data)
    bpy.context.collection.objects.link(hand)

    def limb(a, b, r0, r1, steps=16):
        for i in range(steps + 1):
            t = i / steps
            dot = data.elements.new()
            dot.co = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
            dot.radius = (r0 + (r1 - r0) * t) * 1.55

    for x in (-0.3, -0.1, 0.1, 0.3):
        limb((x, -0.3, 0.17), (x * 0.95, 0.3, 0.17), 0.17, 0.17)
    limb((-0.33, 0.35, 0.17), (-0.46, 0.92, 0.14), 0.13, 0.1)
    limb((-0.11, 0.38, 0.17), (-0.16, 1.14, 0.17), 0.135, 0.105)
    limb((0.11, 0.38, 0.17), (0.13, 1.18, 0.15), 0.135, 0.105)
    limb((0.32, 0.32, 0.17), (0.42, 0.98, 0.18), 0.13, 0.1)
    limb((0.3, -0.25, 0.17), (0.78, 0.34, 0.16), 0.16, 0.12)
    data.materials.append(hide)
    cuff = lathe(
        [(0.36, -1.15), (0.42, -1.12), (0.36, -0.8), (0.33, -0.35), (0.3, -0.35), (0.38, -1.13)],
        hide,
        axis="Y",
        steps=60,
    )
    cuff.scale = (1.08, 1, 0.5)
    cuff.location = (0, 0, 0.17)
    for y in (-0.86, -0.78):
        ring(0.38, 0.018, (0, y, 0.17), mat("stitch", BONE), (math.pi / 2, 0, 0), (1.06, 0.53, 1))
    rng = random.Random(11)
    for _ in range(60):
        a, r = rng.uniform(0, math.tau), rng.uniform(0, 0.27)
        ball(rng.uniform(0.11, 0.2), (r * math.cos(a) * 1.05, 0.02 + r * math.sin(a), 0.385), tar, (1, 1, 0.22))


@item(turn=-8)
def ash_veil():
    linen = mat("veil", CLOTH, color=(0.5, 0.47, 0.43), dark=0.55, bump=0.5)

    def fold(x, y):
        t = (y + 1.1) / 2.2
        spread = 0.34 + 0.72 * (1 - t) ** 0.8
        ripple = 0.13 * math.sin(x * 13 + 2.4 * noise.noise(Vector((x * 2, y * 1.2, 1)))) * (0.35 + 0.65 * (1 - t))
        drape = 0.22 * noise.noise(Vector((x * 1.6, y * 1.7, 4)))
        return (x * spread * 1.15, y + 0.14 * noise.noise(Vector((x * 1.4, 2, y))), 0.24 + ripple + drape)

    sheet(2.6, 2.2, fold, linen, cells=150)
    band = mat("dark", DARK_LEATHER)
    tube([(-0.62, 1.06, 0.3), (-0.3, 1.12, 0.42), (0, 1.1, 0.42), (0.3, 1.12, 0.42), (0.62, 1.04, 0.3)], 0.075, band)
    tube([(-0.6, 1.06, 0.3), (-1.0, 0.95, 0.06), (-1.2, 0.45, 0.05), (-1.05, 0.0, 0.05)], 0.035, band)
    tube([(0.6, 1.04, 0.3), (1.02, 0.98, 0.06), (1.22, 0.5, 0.05), (1.02, 0.12, 0.05)], 0.035, band)
    for x in (-0.36, 0, 0.36):
        ball(0.055, (x, 1.1, 0.5), mat("brass", BRASS))


@item(turn=-9)
def road_map():
    """Dörde katlanıp açılmış harita: kat yerleri kabarık, yollar mürekkep, kenarda sayı çentikleri."""
    paper = mat("chart", PAPER, dark=0.72, bump=0.12)
    ink = material("ink", (0.05, 0.028, 0.018), rough=0.8, bump=0.0)
    red = material("red ink", (0.3, 0.03, 0.015), rough=0.7, bump=0.0)

    def height(x, y):
        fold = 0.2 * abs(math.sin(math.pi * x / 0.8)) + 0.09 * abs(math.sin(math.pi * y / 1.1))
        curl = 0.2 * max(0, abs(x) - 1.25) * (1 + y)
        return 0.3 - fold + curl + 0.05 * noise.noise(Vector((x * 1.3, y * 1.3, 2)))

    def edge(x, y):
        worn = 0.035 * noise.noise(Vector((x * 5, y * 5, 7)))
        return (x + worn, y + worn, height(x, y))

    def draw(points, surface=ink, thick=0.013):
        path = []
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            path += [(ax + (bx - ax) * i / 8, ay + (by - ay) * i / 8) for i in range(8)]
        path.append(points[-1])
        wander = [(x, y + 0.035 * noise.noise(Vector((x * 4, y * 4, 5)))) for x, y in path]
        tube([(x, y, height(x, y) + 0.02) for x, y in wander], thick, surface)

    sheet(3.2, 2.2, edge, paper, thick=0.018)
    draw([(-1.35, 0.5), (-0.95, 0.75), (-0.4, 0.62), (0.1, 0.82), (0.7, 0.6), (1.3, 0.78)])  # kıyı
    draw([(-1.2, -0.75), (-0.7, -0.35), (-0.15, -0.42), (0.35, 0.05), (0.95, 0.12)], red, 0.017)  # yol
    draw([(-0.15, -0.42), (0.3, -0.75), (0.9, -0.62)], red, 0.012)
    draw([(-0.55, 0.62), (-0.35, 0.2), (-0.5, -0.1), (-0.25, -0.85)], thick=0.01)  # dere
    for x, y in ((-1.2, -0.75), (-0.15, -0.42), (0.95, 0.12), (0.9, -0.62)):
        ring(0.065, 0.014, (x, y, height(x, y) + 0.02), ink)
    for x, y in ((0.55, 0.3), (0.72, 0.36), (0.9, 0.33), (-1.15, 0.12), (-0.98, 0.18)):  # dağlar
        draw([(x - 0.08, y - 0.06), (x, y + 0.08), (x + 0.08, y - 0.06)], thick=0.009)
    for i in range(13):  # adım sayıları
        x = -1.35 + i * 0.22
        for step in range(1 + i % 3):
            draw([(x + step * 0.035, -1.0), (x + step * 0.035, -0.93)], thick=0.007)


# --------------------------------------------------------------------------- sahne ve ışık
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.cycles.use_denoising = True
    scene.cycles.device = "CPU"
    scene.render.resolution_x = scene.render.resolution_y = SIZE
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.06, 0.08, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    scene.world = world
    return scene


def lamp(name, at, size, energy, color, target):
    data = bpy.data.lights.new(name, "AREA")
    data.size = size
    data.energy = energy
    data.color = color
    obj = bpy.data.objects.new(name, data)
    obj.location = at
    obj.rotation_euler = (Vector(target) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(obj)


def render(name):
    build, view, turn = ITEMS[name]
    scene = reset()
    build()
    pivot = bpy.data.objects.new("pivot", None)
    scene.collection.objects.link(pivot)
    for obj in list(scene.objects):
        if obj is not pivot and obj.parent is None:
            obj.parent = pivot
    pivot.rotation_euler = (0, 0, math.radians(turn))
    bpy.context.view_layer.update()

    graph = bpy.context.evaluated_depsgraph_get()
    points = []
    for obj in scene.objects:
        if obj.type in {"MESH", "CURVE", "META"} and not obj.get("skip"):
            shape = obj.evaluated_get(graph)
            points += (
                [shape.matrix_world @ Vector(corner) for corner in shape.bound_box]
                if obj.type == "META"
                else [shape.matrix_world @ v.co for v in shape.to_mesh().vertices]
            )
    low = min(p.z for p in points)
    reach = max(
        (p - q).length for p in points[:: max(1, len(points) // 300)] for q in points[:: max(1, len(points) // 300)]
    )

    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, low - 0.01))
    finish(
        bpy.context.object,
        material("slate", (0.05, 0.043, 0.038), rough=0.62, dark=0.35, scale=1.3 / reach * 2.4, bump=0.5),
    )

    pitch = math.radians(62 if view == "flat" else 20)
    away = Vector((0, -math.cos(pitch), math.sin(pitch)))
    camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    camera.data.type = "ORTHO"
    camera.rotation_euler = away.to_track_quat("Z", "Y").to_euler()
    scene.collection.objects.link(camera)
    scene.camera = camera
    turned = camera.rotation_euler.to_matrix()
    right, up = turned @ Vector((1, 0, 0)), turned @ Vector((0, 1, 0))
    xs, ys = [p.dot(right) for p in points], [p.dot(up) for p in points]
    camera.data.ortho_scale = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.2
    middle = right * (min(xs) + max(xs)) / 2 + up * (min(ys) + max(ys)) / 2
    camera.location = middle + away * 20

    unit = reach / 2.4
    heart = sum(points, Vector()) / len(points)
    lamp("key", heart + Vector((-2.4, 1.6, 3.4)) * unit, 1.1 * unit, 210 * unit**2, (1, 0.8, 0.56), heart)
    lamp("rim", heart + Vector((2.8, 2.2, 1.2)) * unit, 1.4 * unit, 95 * unit**2, (0.5, 0.68, 1), heart)
    lamp("fill", heart + Vector((0.8, -3.4, 2.0)) * unit, 2.6 * unit, 42 * unit**2, (1, 0.72, 0.5), heart)
    scene.render.filepath = str(OUT / f"item-{name}.jpg")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    for wanted in sys.argv[1:] or ITEMS:
        render(wanted)
        print(wanted, flush=True)
