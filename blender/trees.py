"""Drzewa i runo: kilka lekkich modeli rozmieszczonych jako instancje.

Dostarczone świerki i sosny mają po 14-28 tys. trójkątów. 260 takich drzew to ok. 5 mln,
czyli dziesięć razy za dużo. Większość to małe płaszczyzny z teksturą igieł, więc bierzemy
co którąś i ją powiększamy: sylwetka zostaje, a drzewo ma poniżej tysiąca trójkątów.
"""
import os
import numpy as np
import bpy
import config as cfg
from common import MeshBuilder, material, noise3
import terrain


def _import(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return sorted(set(bpy.data.objects) - before, key=lambda o: o.name)


def _trunk(mb, height, radius, sides=7, lean=0.0):
    """Stożkowy pień z rozszerzeniem przy korzeniach."""
    rings = [(-.4, 1.5), (.25, 1.05), (height * .5, .62), (height, .08)]
    v, f, uv = [], [], []
    for z, r in rings:
        for i in range(sides):
            a = 2 * np.pi * i / sides
            v.append((np.cos(a) * r * radius + lean * z * z, np.sin(a) * r * radius, z))
    for j in range(len(rings) - 1):
        for i in range(sides):
            i2 = (i + 1) % sides
            f.append((j * sides + i, j * sides + i2, (j + 1) * sides + i2, (j + 1) * sides + i))
            uv += [(i / sides * 2, rings[j][0] / 2), ((i + 1) / sides * 2, rings[j][0] / 2),
                   ((i + 1) / sides * 2, rings[j + 1][0] / 2), (i / sides * 2, rings[j + 1][0] / 2)]
    mb.add(v, f, uv)


def _card_mesh(name, verts, uvs, mat, center, colors=None):
    """Siatka z samych prostokątów. Normalne skierowane od osi korony dają miękkie światło."""
    n = len(verts)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts.reshape(-1, 3).tolist(), [], np.arange(n * 4).reshape(n, 4).tolist())
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uvs.reshape(-1).astype(np.float32))
    c = np.ones((n * 4, 4))
    if colors is not None:
        c[:, :3] = np.repeat(colors, 4, 0)
    me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set("color", c.ravel())
    me.materials.append(mat)
    me.polygons.foreach_set("use_smooth", [True] * n)
    p = verts.reshape(-1, 3) - center
    p[:, 2] *= .6
    p[:, 2] += .35 * np.linalg.norm(p[:, :2], axis=1) + .2
    me.normals_split_custom_set_from_vertices((p / np.linalg.norm(p, axis=1, keepdims=True)).tolist())
    return me


def _conifers(path, prefix, scale_fix, cards, grow, widen, leaf_mat, seed):
    """Przerzedza igły z dostarczonego pliku. Zwraca [(wysokość, siatka igieł)]."""
    rng = np.random.default_rng(seed)
    out = []
    objs = _import(path)
    for o in [o for o in objs if o.type == "MESH" and "Bark" not in o.name]:
        me = o.data
        needle = next(i for i, m in enumerate(me.materials) if "needle" in m.name)
        s = np.array(o.scale)
        if scale_fix:
            # W spruce_variants.glb skala węzłów jest podniesiona do kwadratu (drzewo miało
            # 0,2 mm). Pierwiastek daje wymiary ok. 3,4 x 4,0 x 10,3 m, czyli zwykły świerk.
            s = np.sqrt(s)
        P = np.array([v.co for v in me.vertices]) * s
        uv = np.array([l.uv for l in me.uv_layers[0].data])
        # każda gałązka to prostokąt z 2 trójkątów; składamy je z powrotem w czworokąty
        tris = [(tuple(p.vertices), tuple(p.loop_indices)) for p in me.polygons if p.material_index == needle]
        Q, T = [], []
        for (va, la), (vb, lb) in zip(tris[::2], tris[1::2]):
            extra = [i for i in range(3) if vb[i] not in va]
            shared = [i for i in range(3) if va[i] in vb]
            if len(extra) != 1 or len(shared) != 2:
                continue
            lone = ({0, 1, 2} - set(shared)).pop()
            order = [lone, (lone + 1) % 3, None, (lone + 2) % 3]
            Q.append([P[va[i]] if i is not None else P[vb[extra[0]]] for i in order])
            T.append([uv[la[i]] if i is not None else uv[lb[extra[0]]] for i in order])
        Q, T = np.array(Q), np.array(T)
        axis = np.r_[(Q.reshape(-1, 3).min(0) + Q.reshape(-1, 3).max(0))[:2] / 2, 0]
        Q = Q - axis
        # wybór równomierny po wysokości, a w każdym piętrze losowy
        order = np.argsort(Q.mean(1)[:, 2] + rng.normal(0, .12, len(Q)))
        pick = order[np.linspace(0, len(order) - 1, cards).astype(int)]
        q, t = Q[pick], T[pick]
        c = q.mean(1, keepdims=True)
        # gałęzie spłaszczone w poziomie i dłuższe u dołu: z góry gwiazda, z boku stożek
        q = c + (q - c) * [grow, grow, grow * .42]
        low = 1 - np.clip(c[..., 2:] / c[..., 2].max(), 0, 1)
        reach = np.linalg.norm(q[..., :2], axis=2, keepdims=True)
        q[..., :2] *= widen * (.62 + .62 * low)
        q[..., 2:] -= .10 * reach
        top = q[..., 2].max()
        shade = np.clip(np.linalg.norm(c[:, 0, :2], axis=1) / 2.2, 0, 1) * .45 + .40   # ciemniej przy pniu
        q[..., 2] += .5
        out.append((top + .3, _card_mesh(f"{prefix}{len(out) + 1}_igly", q, t, leaf_mat,
                                         np.array([0, 0, top * .35]), shade[:, None] * [.80, .95, .90])))
    for o in objs:
        bpy.data.objects.remove(o)
    return out


def _deciduous(k, leaf_mat):
    """Drzewo liściaste: korona z kilku kul, na których siedzą kępki liści."""
    rng = np.random.default_rng(90 + k)
    h = (8.0, 6.5, 9.0)[k]
    blobs = [(0, 0, h * .72, h * .25)]
    for i in range(6):
        a = i * 2 * np.pi / 6 + rng.uniform(-.3, .3)
        rr = h * rng.uniform(.15, .24)
        blobs.append((np.cos(a) * rr, np.sin(a) * rr, h * rng.uniform(.48, .75), h * rng.uniform(.15, .21)))
    verts, uvs, cols = [], [], []
    for bx, by, bz, br in blobs:
        for _ in range(int(48 * (br / (h * .2)) ** 2)):
            n = rng.normal(size=3)
            n /= np.linalg.norm(n)
            if n[2] < -.55:
                continue
            p = np.array([bx, by, bz]) + n * br * rng.uniform(.72, 1.05) * [1, 1, .85]
            nn = n + rng.normal(0, .45, 3)
            nn /= np.linalg.norm(nn)
            u = np.cross(nn, [.3, .2, 1])
            u /= np.linalg.norm(u)
            v = np.cross(nn, u)
            a = rng.random() * 6.28
            u, v = u * np.cos(a) + v * np.sin(a), v * np.cos(a) - u * np.sin(a)
            s = rng.uniform(.5, .78) * h / 8
            verts.append([p - u * s - v * s, p + u * s - v * s, p + u * s + v * s, p - u * s + v * s])
            uvs.append([(0, 0), (1, 0), (1, 1), (0, 1)])
            cols.append((.42 + .5 * np.clip((p[2] / h - .35) * 1.6, 0, 1)) * rng.uniform(.85, 1.1))
    return h, _card_mesh(f"lisciaste{k + 1}_liscie", np.array(verts), np.array(uvs), leaf_mat,
                         np.array([0, 0, h * .5]), np.repeat(np.array(cols)[:, None], 3, 1))


def build_models(tex):
    """Wczytuje i upraszcza modele. Zwraca słownik: gatunek -> [(wysokość, [siatki])]."""
    d = os.path.join(cfg.INPUT, "drzewa")
    probe = _import(os.path.join(d, "pine_variants.glb"))
    bark, needles = bpy.data.images["bark_diff"], bpy.data.images["needles"]
    normal = bpy.data.images["bark_nor"]
    for o in probe:
        bpy.data.objects.remove(o)
    bark_mat = material("kora", bark, normal, vertex_color=False)
    pine_mat = material("igly_sosny", needles, alpha=True, roughness=.75)
    dark = _import(os.path.join(d, "spruce_variants.glb"))
    shoot = bpy.data.images["spruce_needle_shoot"]
    for o in dark:
        bpy.data.objects.remove(o)
    spruce_mat = material("igly_swierka", shoot, alpha=True, roughness=.75)
    leaf_mat = material("liscie", tex["leaves"], alpha=True, roughness=.8)

    sets = {
        "swierk": _conifers(os.path.join(d, "spruce_variants.glb"), "swierk", True, 560, 2.2, 1.35, spruce_mat, 1),
        "sosna": _conifers(os.path.join(d, "pine_variants.glb"), "sosna", False, 500, 2.3, .95, pine_mat, 2)[:2],
        "lisciaste": [_deciduous(k, leaf_mat) for k in range(3)],
    }
    models = {}
    for kind, items in sets.items():
        models[kind] = []
        for i, (h, leaf) in enumerate(items):
            mb = MeshBuilder()
            top = h * (.62 if kind == "lisciaste" else .97)
            r = {"swierk": .16, "sosna": .2, "lisciaste": .17}[kind]
            _trunk(mb, top, r)
            if kind == "lisciaste":
                for a in np.arange(5) * 1.26 + i:
                    b0 = np.array([0, 0, h * .32])
                    mb.box(b0, b0 + [np.cos(a) * h * .2, np.sin(a) * h * .2, h * .28], .09, .09, .5)
            ob = mb.build(f"{kind}{i + 1}_pien", bark_mat, smooth=True)
            trunk = ob.data
            bpy.data.objects.remove(ob)
            models[kind].append((h, [trunk, leaf]))
    return models


# Drzewa odczytane ze zdjęcia: piksele zdjęcia -> pozycja na mapie
SPRUCE_PX = [(125,135),(135,197),(185,185),(255,135),(300,130),(277,165),(404,130),(577,150),(647,130),
    (853,138),(918,127),(966,160),(1022,135),(938,200),(975,232),(1025,243),(1040,283),(245,233),(145,333),
    (170,388),(120,510),(170,597),(795,225),(925,287),(1015,505),(1035,555),(1033,665),(985,695),(1030,740),
    (965,750),(835,738),(678,700),(650,740),(495,640),(180,693),(125,738),(218,745),(278,727),(318,673),
    (455,722),(365,610)]
LEAF_PX = [(190,127),(228,165),(212,262),(120,285),(118,437),(135,555),(303,603),(118,660),(243,683),
    (730,127),(885,203),(1005,300),(1020,358),(1033,430),(950,455),(1008,600),(890,740),(930,710),(718,738),
    (508,725),(1035,190),(455,120)]


def scatter(total, blocked):
    """Pozycje drzew: najpierw te ze zdjęcia, potem dogęszczanie w kępach.

    Las ma być nierówny, więc wolno siać tylko tam, gdzie duży szum jest wysoki, a połowa
    dosianych drzew to młode, niskie okazy. blocked(x, y, margines) pilnuje ścieżek i skał.
    """
    rng = np.random.default_rng(cfg.SEED)
    x0, y0, x1, y1 = cfg.PHOTO_CROP
    trees = []

    def try_add(kind, x, y, s, spacing):
        if blocked(x, y, (.6 + 1.5 * s) if kind != "lisciaste" else .6 + .9 * s) or any(np.hypot(x - t[1], y - t[2]) < spacing * (s + t[3]) for t in trees):
            return False
        trees.append((kind, x, y, s))
        return True

    for kind, px in (("swierk", SPRUCE_PX), ("lisciaste", LEAF_PX)):
        for u, v in px:
            x, y = (u - x0) / (x1 - x0) * cfg.W, (v - y0) / (y1 - y0) * cfg.H
            for _ in range(40):
                jx, jy = np.clip(x + rng.normal(0, .5), 1.5, cfg.W - 1.5), np.clip(y + rng.normal(0, .5), 1.5, cfg.H - 1.5)
                if try_add(kind, jx, jy, rng.uniform(.85, 1.15), 1.3):
                    break
    for _ in range(60000):
        if len(trees) >= total:
            break
        x, y = rng.uniform(1.3, cfg.W - 1.3), rng.uniform(1.3, cfg.H - 1.3)
        clump = noise3(np.array([x, y, 5.0]), .085) + .5 * noise3(np.array([x, y, 9.0]), .22)
        if clump < rng.uniform(-.25, .35) or terrain.ground_z(x, y) > 1.75:
            continue
        young = rng.random() < .55
        s = rng.uniform(.25, .55) if young else rng.uniform(.7, 1.1)
        kind = rng.choice(["swierk", "lisciaste", "sosna"], p=[.55, .27, .18])
        try_add(kind, x, y, s, 1.15 if not young else .9)
    return trees


def _instances(name, mesh_sets, places):
    """Wspólna siatka, wiele obiektów pod jednym pustym rodzicem (tak eksport robi instancje)."""
    rng = np.random.default_rng(len(places))
    for part, me in enumerate(mesh_sets):
        root = bpy.data.objects.new(f"{name}_{part}", None)
        bpy.context.scene.collection.objects.link(root)
        r2 = np.random.default_rng(len(places))
        for i, (x, y, s) in enumerate(places):
            ob = bpy.data.objects.new(f"{me.name}.{i:03d}", me)
            bx, by = cfg.to_blender(x, y)
            ob.location = (bx, by, float(terrain.ground_z(x, y)) - .05)
            ob.rotation_euler = (r2.normal(0, .025), r2.normal(0, .025), r2.random() * 6.283)
            k = r2.uniform(.92, 1.08)
            ob.scale = (s * k, s * k, s)
            ob.parent = root
            bpy.context.scene.collection.objects.link(ob)


def place(models, trees):
    rng = np.random.default_rng(12)
    groups = {}
    for kind, x, y, s in trees:
        groups.setdefault((kind, int(rng.integers(len(models[kind])))), []).append((x, y, s))
    for (kind, i), pl in groups.items():
        _instances(f"{kind}{i + 1}", models[kind][i][1], pl)


def undergrowth(tex, blocked, rock_mat):
    """Paprocie, trawa i kamienie. Bez kolizji, tylko dla oka."""
    rng = np.random.default_rng(33)
    fern_mat = material("paproc", tex["fern"], alpha=True)
    grass_mat = material("trawa", tex["grass"], alpha=True)

    def cards(name, mat, n, w, h, tilt):
        v, uv = [], []
        for i in range(n):
            a = 2 * np.pi * i / n + rng.uniform(-.2, .2)
            d, s = np.array([np.cos(a), np.sin(a), 0]), np.array([-np.sin(a), np.cos(a), 0]) * w / 2
            top = d * h * np.sin(tilt) + np.array([0, 0, h * np.cos(tilt)])
            base = d * .04
            v.append([base - s, base + s, base + top + s, base + top - s])
            uv.append([(0, 0.01), (1, 0.01), (1, 1), (0, 1)])
        me = _card_mesh(name, np.array(v), np.array(uv), mat, np.array([0, 0, -1.5]))
        return me

    fern, grass = cards("paproc", fern_mat, 7, .34, .85, .85), cards("trawa", grass_mat, 3, .8, .5, .15)
    # kamień: kula o małej liczbie ścian, lekko zgnieciona i odkształcona
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=.35)
    ob = bpy.context.object
    stone = ob.data
    stone.name = "kamien"
    P = np.array([v.co for v in stone.vertices])
    P *= (1 + .35 * noise3(P + 3, 2.2))[:, None] * [1, .8, .6]
    stone.vertices.foreach_set("co", P.ravel())
    if not stone.uv_layers:
        stone.uv_layers.new(name="UVMap")
    stone.uv_layers[0].name = "UVMap"
    lp = np.array([P[l.vertex_index][:2] for l in stone.loops])
    stone.uv_layers[0].data.foreach_set("uv", (lp / 1.2).ravel())
    stone.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.tile([.42, .40, .34, 1], len(P)))
    stone.materials.append(rock_mat)
    stone.polygons.foreach_set("use_smooth", [True] * len(stone.polygons))
    bpy.data.objects.remove(ob)

    def spots(n, margin, lo, hi, thr):
        out = []
        while len(out) < n:
            x, y = rng.uniform(1, cfg.W - 1), rng.uniform(1, cfg.H - 1)
            if noise3(np.array([x, y, 2.0]), .2) > thr and not blocked(x, y, margin):
                out.append((x, y, rng.uniform(lo, hi)))
        return out
    _instances("paproc", [fern], spots(560, .3, .45, .95, -.1))
    _instances("trawa", [grass], spots(1500, .05, .6, 1.3, -.45))
    _instances("kamien", [stone], spots(170, .1, .35, 1.5, -.5))
