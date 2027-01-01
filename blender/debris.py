"""Luźne drobiazgi na gruncie: kamyki, odłamki piaskowca, patyki, szyszki i korzenie.

Prawdziwe bryły, nie rysunek: rzucają światłocień i zasłaniają się nawzajem, gdy się przechodzi.
Każdy model to jedna siatka w dziesiątkach lub setkach instancji (patyki i szyszki: litter.py).
Nie mają kolizji, więc nie zahaczają stóp.
Leżą tam, gdzie zostawia je przyroda: odłamki pod ścianami, kamyki w żwirze i rynienkach, patyki
i szyszki pod drzewami, korzenie przy dużych pniach.
"""
import bpy
import numpy as np
from mathutils import Matrix, Vector
import config as cfg
import litter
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
    litter.tube(mb, np.c_[bx, by, terrain.mesh_z(*inside) + lift], r, 5, (.56, .54, .48), .5)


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


def _lay(name, me, places, rng, sink, tilt, reach=.12):
    """Układa instancje na siatce gruntu, zgodnie z jej nachyleniem w promieniu reach (m). places: (x, y, rozmiar)."""
    root = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(root)
    p = np.array(places)
    z, e = terrain.mesh_z(p[:, 0], p[:, 1]), reach
    sx = (terrain.mesh_z(p[:, 0] + e, p[:, 1]) - terrain.mesh_z(p[:, 0] - e, p[:, 1])) / (2 * e)
    sy = (terrain.mesh_z(p[:, 0], p[:, 1] - e) - terrain.mesh_z(p[:, 0], p[:, 1] + e)) / (2 * e)
    # na progu skalnym długi patyk stałby na sztorc, więc tam go nie kładziemy
    bend = [np.abs(terrain.mesh_z(p[:, 0] + a, p[:, 1] + b) + terrain.mesh_z(p[:, 0] - a, p[:, 1] - b) - 2 * z) for a, b in ((e, 0), (0, e))]
    odd = (np.max(bend, axis=0) > .35 * e) | (np.hypot(sx, sy) > .75)
    for i, q in enumerate(places):
        if odd[i] and tilt < .1:                                # dotyczy patyków; kamyki i szyszki mogą leżeć krzywo
            continue
        s = q[2]
        up = Vector((-sx[i] + rng.normal(0, tilt), -sy[i] + rng.normal(0, tilt), 1)).normalized()
        turn = rng.random() * 2 * np.pi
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
    under = {k: np.zeros_like(f["near"]) for k in ("swierk", "sosna", "lisciaste")}     # gdzie co spada z drzew
    # korony sięgają ziemi, więc pod samym drzewem nikt by nic nie zobaczył: drobiazgi leżą wieńcem wokół korony
    for k, x, y, s in big:
        under[k] = np.maximum(under[k], np.exp(-((np.hypot(floor.X - x, floor.Y - y) - 2.1 * s) / (.9 * s)) ** 2))
    under["las"] = np.max([under["swierk"], under["sosna"], .6 * under["lisciaste"]], axis=0)
    wood = litter.fibres(bpy.data.images["bark_diff"])
    wood = material("patyki", wood)

    def litter_of(models, total, weight, group, sink, tilt):
        """Miejsca losujemy wspólnie dla wszystkich modeli z jednego drzewa, więc w kupce leżą obok siebie różne."""
        share, n = sum(m[1] for m in models), 0
        for where in dict.fromkeys(m[4] for m in models):
            mine = [m for m in models if m[4] == where]
            parts = np.array([m[1] for m in mine])
            places = pick(weight(under[where]), int(total * parts.sum() / share), 0, 1, 1.5, group)
            which = rng.choice(len(mine), len(places), p=parts / parts.sum())
            for k, (me, _, lo, hi, _) in enumerate(mine):
                chosen = [(x, y, lo + (hi - lo) * u) for (x, y, u), w in zip(places, which) if w == k]
                _lay(me.name, me, chosen, rng, sink, tilt, max(.12, .35 * (lo + hi) / 2))
            n += len(places)
        return n
    twigs = litter_of(litter.twigs(wood), 2800, lambda u: (.5 * u + .03 + .55 * on) * (1 - f["moss"] * .5), 2, .0, .03)
    fallen = litter_of(litter.cones(wood), 1800, lambda u: u ** 1.5 + .008 + .22 * on, 3, .0, .12)

    mb, roots = MeshBuilder(), 0
    for k, x, y, s in big:
        start = rng.uniform(0, 6.28)
        for i in range(rng.integers(3, 6)):
            a = start + i * 1.35 + rng.normal(0, .25)
            if not blocked(np.clip(x + np.cos(a) * 1.5 * s, .3, cfg.W - .3), np.clip(y + np.sin(a) * 1.5 * s, .3, cfg.H - .3), -.9):
                _roots(mb, x, y, a, s, rng)
                roots += 1
    mb.build("korzenie", material("korzenie", bpy.data.images["bark_diff"]), smooth=True)
    print("DROBIAZGI kamyki, odłamki, patyki, szyszki, korzenie:", 1900, len(chips), twigs, fallen, roots)
