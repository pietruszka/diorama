"""Luźne drobiazgi na gruncie: kamyki, odłamki piaskowca, patyki, szyszki i korzenie.

Prawdziwe bryły, nie rysunek: rzucają światłocień i zasłaniają się nawzajem, gdy się przechodzi.
Każdy rodzaj to jeden lekki model w setkach instancji. Nie mają kolizji, więc nie zahaczają stóp.
Leżą tam, gdzie zostawia je przyroda: odłamki pod ścianami, kamyki w żwirze i rynienkach, patyki
i szyszki pod drzewami, korzenie przy dużych pniach.
"""
import bpy
import numpy as np
from mathutils import Matrix, Vector
import config as cfg
import terrain
from common import MeshBuilder, material, noise3, sample

PALE, DARK, GREY = (.66, .58, .45), (.40, .35, .28), (.52, .49, .43)     # świeży przełom piaskowca jest jaśniejszy od ścian


def _pebble(mat):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=.5)
    ob = bpy.context.object
    p = np.array([v.co for v in ob.data.vertices])
    f = [tuple(q.vertices) for q in ob.data.polygons]
    bpy.data.objects.remove(ob)
    p *= (1 + .28 * noise3(p + 7, 2.3))[:, None] * [1, .78, .55]
    return _mesh("kamyk", p, f, mat, True, GREY, .5)


def _chip(name, seed, mat, color):
    """Płaski, kanciasty odłamek: nieregularny wielokąt ze ściętym brzegiem. Spód leży w ziemi, więc go nie ma."""
    rng = np.random.default_rng(seed)
    n = 6
    a = np.sort(rng.uniform(-.35, .35, n) + np.arange(n) * 2 * np.pi / n)
    r = rng.uniform(.34, .56, n)
    ring = np.c_[np.cos(a) * r, np.sin(a) * r * .72]
    tilt = lambda q: .05 * q[:, 0] + .07 * q[:, 1]                 # noqa: E731
    low, mid, top = ring * 1.04, ring, ring * .84 + rng.normal(0, .015, ring.shape)
    v = np.vstack([np.c_[low, np.full(n, -.12)], np.c_[mid, .17 + tilt(mid)], np.c_[top, .25 + tilt(top)], [[0, 0, .265]]])
    f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(2) for i in range(n)]
    f += [(2 * n + i, 2 * n + (i + 1) % n, 3 * n) for i in range(n)]
    return _mesh(name, v, f, mat, False, color, .3)


def _tube(mb, points, radii, sides, color, uv_len=.25):
    """Rurka wzdłuż punktów (gałązka, korzeń). Końce zwężają się w szpic."""
    p, n = np.asarray(points, float), len(points)
    d = np.gradient(p, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    side = np.cross(d, [.13, .09, 1.0])
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    up = np.cross(side, d)
    a = np.arange(sides) * 2 * np.pi / sides
    v = (p[:, None] + np.asarray(radii)[:, None, None] * (np.cos(a)[None, :, None] * side[:, None] + np.sin(a)[None, :, None] * up[:, None])).reshape(-1, 3)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))] / uv_len
    f, uv = [], []
    for j in range(n - 1):
        for i in range(sides):
            k = (i + 1) % sides
            f.append((j * sides + i, j * sides + k, (j + 1) * sides + k, (j + 1) * sides + i))
            uv += [(i / sides, s[j]), ((i + 1) / sides, s[j]), ((i + 1) / sides, s[j + 1]), (i / sides, s[j + 1])]
    mb.add(v, f, uv, color)


def _take(mb, name, mat):
    ob = mb.build(name, mat, smooth=True)
    me = ob.data
    bpy.data.objects.remove(ob)
    return me


def _twig(name, seed, mat):
    """Gałązka długa na metr, z krótkim bocznym pędem. Łamana, nie falista."""
    rng = np.random.default_rng(seed)
    x = np.array([-.5, -.22, .08, .3, .5])
    p = np.c_[x, np.cumsum(rng.normal(0, .035, 5)), .018 + np.r_[0, rng.uniform(0, .02, 3), .035]]
    mb = MeshBuilder()
    _tube(mb, p, [.021, .019, .016, .011, .003], 4, (.85, .78, .68))
    s = rng.choice([-1, 1])
    _tube(mb, [p[2], p[2] + [.11, .07 * s, .02], p[2] + [.19, .16 * s, .015]], [.011, .007, .002], 3, (.85, .78, .68))
    return _take(mb, name, mat)


def _cone(mat):
    """Szyszka świerka: wrzeciono z wystającymi rzędami łusek, leży na boku. Długość 1, skalę daje instancja."""
    x = np.array([-.5, -.38, -.28, -.12, -.06, .12, .18, .34, .5])
    r = np.array([.03, .17, .13, .21, .16, .20, .14, .12, .02])
    v, f, uv, n = [], [], [], 6
    for j, (a, b) in enumerate(zip(x, r)):
        for i in range(n):
            t = 2 * np.pi * (i + j * .5) / n
            v.append((a, np.cos(t) * b, np.sin(t) * b + .14))
    for j in range(len(x) - 1):
        for i in range(n):
            k = (i + 1) % n
            f.append((j * n + i, j * n + k, (j + 1) * n + k, (j + 1) * n + i))
            uv += [(i / n, j / 4), ((i + 1) / n, j / 4), ((i + 1) / n, (j + 1) / 4), (i / n, (j + 1) / 4)]
    mb = MeshBuilder()
    mb.add(v, f, uv, (.95, .68, .46))
    return _take(mb, "szyszka", mat)


def _roots(mb, x, y, a, s, rng):
    """Korzeń od pnia na zewnątrz. Kładzie się na gruncie, miejscami chowa się pod nim. Wspólna siatka, bo każdy jest inny."""
    t = np.linspace(0, 1, 8)
    along = .08 * s + t * rng.uniform(1.0, 1.9) * s
    side = .20 * s * np.sin(t * 5 + rng.uniform(0, 6)) * t
    px, py = x + np.cos(a) * along - np.sin(a) * side, y + np.sin(a) * along + np.cos(a) * side
    r = s * (.085 * (1 - t) ** .8 + .012)
    lift = .06 * s * (1 - t) ** 3 + .030 * s * np.sin(t * 12 + rng.uniform(0, 6)) * np.minimum(t * 4, 1) - .25 * r - .02 * t
    inside = np.clip(px, .3, cfg.W - .3), np.clip(py, .3, cfg.H - .3)
    bx, by = cfg.to_blender(*inside)
    _tube(mb, np.c_[bx, by, terrain.mesh_z(*inside) + lift], r, 5, (.56, .54, .48), .5)


def _mesh(name, v, f, mat, smooth, color, height):
    """Dół bryły jest ciemniejszy: pod kamieniem jest wilgotno i nie dochodzi tam światło."""
    v = np.asarray(v, float)
    dark = .30 + .70 * np.clip((v[:, 2] + .12) / height, 0, 1)
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.asarray(v).tolist(), [], f)
    # faktura rzucona z tej strony, w którą patrzy ścianka: z samej góry boki miałyby pionowe smugi
    uv = []
    for q in me.polygons:
        side = np.abs(np.array(q.normal)).argmax()
        uv += [np.delete(v[i], side) for i in q.vertices]
    uv = np.array(uv)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", (uv * .08).ravel())
    me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.c_[dark[:, None] * color, np.ones(len(v))].astype(np.float32).ravel())
    me.materials.append(mat)
    me.polygons.foreach_set("use_smooth", [smooth] * len(f))
    return me


def _lay(name, me, places, rng, sink, tilt):
    """Układa instancje na siatce gruntu, zgodnie z jej nachyleniem. places: (x, y, rozmiar) albo (x, y, rozmiar, kąt)."""
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    p = np.array([q[:3] for q in places])
    z, e = terrain.mesh_z(p[:, 0], p[:, 1]), .12
    sx = (terrain.mesh_z(p[:, 0] + e, p[:, 1]) - terrain.mesh_z(p[:, 0] - e, p[:, 1])) / (2 * e)
    sy = (terrain.mesh_z(p[:, 0], p[:, 1] - e) - terrain.mesh_z(p[:, 0], p[:, 1] + e)) / (2 * e)
    for i, q in enumerate(places):
        s = q[2]
        up = Vector((-sx[i] + rng.normal(0, tilt), -sy[i] + rng.normal(0, tilt), 1)).normalized()
        turn = q[3] if len(q) > 3 else rng.random() * 2 * np.pi
        bx, by = cfg.to_blender(q[0], q[1])
        ob = bpy.data.objects.new(f"{name}.{i:04d}", me)
        ob.parent = root
        ob.matrix_local = Matrix.Translation((bx, by, z[i] - sink * s)) @ up.to_track_quat("Z", "Y").to_matrix().to_4x4() \
            @ Matrix.Rotation(turn, 4, "Z") @ Matrix.Diagonal((s, s * rng.uniform(.85, 1.15), s * rng.uniform(.8, 1.2), 1))
        bpy.context.scene.collection.objects.link(ob)


def scatter(f, trees, blocked, rock_mat):
    """f: dno z floor.shape. trees: [(gatunek, x, y, skala)]. blocked(x, y, margines) pilnuje skał i kładki."""
    import floor
    rng = np.random.default_rng(808)
    bark = material("patyki", bpy.data.images["bark_diff"])
    open_ = (f["near"] > .12) & (f["depth"] < -.004)               # poza skałą i wodą

    def pick(weight, n, lo, hi, power=1.0, group=1):
        """Losuje miejsca z prawdopodobieństwem weight. group > 1: kupki zamiast równego rozsypania."""
        w = (weight * open_).ravel()
        cells = rng.choice(w.size, n // group, p=w / w.sum())
        out = []
        for c in cells:
            x, y = floor.X.flat[c], floor.Y.flat[c]
            for _ in range(group):
                a, b = x + rng.normal(0, .05 + .11 * (group > 1)), y + rng.normal(0, .05 + .11 * (group > 1))
                if .5 < a < cfg.W - .5 and .5 < b < cfg.H - .5 and sample(f["near"], np.array([a]), np.array([b]))[0] > .05:
                    out.append((a, b, lo + (hi - lo) * rng.random() ** power))
        return out

    wall = np.exp(-((f["near"] - .35) / .3) ** 2)
    on, calm = f["passage"], np.clip(1 - 2 * f["tracks"], 0, 1)
    _lay("kamyk", _pebble(rock_mat), pick(f["gravel"] * (on + .25) * calm + .5 * f["rill"], 1900, .03, .17, 2.4, 5), rng, .10, .25)
    chips = pick(on * wall * (.25 + .4 * f["bare"] + .6 * f["gravel"]) + .08 * on, 1350, .08, .42, 2.0, 3)
    _lay("odlamek1", _chip("odlamek1", 3, rock_mat, PALE), chips[::2], rng, .05, .14)
    _lay("odlamek2", _chip("odlamek2", 8, rock_mat, DARK), chips[1::2], rng, .05, .14)

    big = [(k, x, y, s) for k, x, y, s in trees if s > .6]
    under = np.zeros_like(f["near"])                               # gdzie spada z drzew
    for k, x, y, s in big:
        under = np.maximum(under, np.exp(-((floor.X - x) ** 2 + (floor.Y - y) ** 2) / (1.9 * s) ** 2) * (1.0 if k != "lisciaste" else .6))
    twigs = pick((.5 * under + .03 + .10 * on) * (1 - f["moss"] * .5), 900, .25, .95, 1.6)
    _lay("patyk1", _twig("patyk1", 1, bark), twigs[::2], rng, .0, .03)
    _lay("patyk2", _twig("patyk2", 6, bark), twigs[1::2], rng, .0, .03)
    _lay("szyszka", _cone(bark), pick(under ** 1.5 + .01, 640, .09, .15, 1.0, 2), rng, .03, .12)

    mb, roots = MeshBuilder(), 0
    for k, x, y, s in big:
        start = rng.uniform(0, 6.28)
        for i in range(rng.integers(3, 6)):
            a = start + i * 1.35 + rng.normal(0, .25)
            if not blocked(np.clip(x + np.cos(a) * 1.5 * s, .3, cfg.W - .3), np.clip(y + np.sin(a) * 1.5 * s, .3, cfg.H - .3), -.9):
                _roots(mb, x, y, a, s, rng)
                roots += 1
    mb.build("korzenie", bark, smooth=True)
    print("DROBIAZGI kamyki, odłamki, patyki, szyszki, korzenie:", 1900, len(chips), len(twigs), 640, roots)
