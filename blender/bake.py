"""Wypala światło nieba i światło odbite do wierzchołków skał, gruntu i ramy.

Wynik to atrybut _SWIATLO (liczby nieba i słońca: web/src/mood.json):
  rgb = pierwiastek(światło / bakeMax), a = jaka część nieba jest widoczna (0..1)

Pułapki:
  * dla Cycles niebo to światło BEZPOŚREDNIE, więc niebo wypalamy jako direct + indirect,
    a słońce tylko jako indirect (samo słońce świeci w przeglądarce na żywo, z cieniem),
  * Blender zapisuje światło podzielone przez pi, mnoży je z powrotem shader w przeglądarce,
  * wierzchołki schowane w innej bryle wychodzą czarne, więc bierzemy dla nich wartość od sąsiadów.
Drzewa zasłaniają niebo i słońce, bo są w scenie podczas wypalania.

W otwartym Blenderze: import bake; bake.run(). Ustawienia sceny wracają potem do poprzednich.
"""
import json
import os
import time
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import config as cfg

# Kładki tu nie ma: końce desek i poręczy tkwią w słupkach, więc wychodziłyby czarne. Przeglądarka
# oświetla ją niebem przyciemnionym tak jak grunt pod nią, podobnie jak rośliny.
OBJECTS = ("skaly", "grunt", "rama")
DATA = json.load(open(os.path.join(cfg.ROOT, "web", "src", "mood.json"), encoding="utf-8"))
CONTACT = .85     # przyciemnienie gruntu przy samej skale; resztę cienia styku rysuje gęsta siatka przejść
GREY = np.array([.2126, .7152, .0722])
TMP = "wypalanie"


def sky_colors(mood):
    """Ta sama formuła co skyColors() w web/src/light.ts."""
    h, z = np.array(mood["horizon"], float), np.array(mood["zenith"], float)
    share = 2 / (mood["power"] + 2)
    k = mood["skyLevel"] / float((h * (1 - share) + z * share) @ GREY)
    return h * k, z * k


def make_world(horizon, zenith, power, ground):
    w = bpy.data.worlds.new(TMP)
    w.use_nodes = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    geo, sep = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Generated"], sep.inputs[0])

    def math(op, a, b):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        nt.links.new(a, n.inputs[0])
        n.inputs[1].default_value = b
        return n.outputs[0]

    def mix(fac, a, b):
        n = nt.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        nt.links.new(fac, n.inputs[0])
        for i, c in ((6, a), (7, b)):
            if isinstance(c, bpy.types.NodeSocket):
                nt.links.new(c, n.inputs[i])
            else:
                n.inputs[i].default_value = (*c, 1)
        return n.outputs[2]
    z = sep.outputs[2]
    sky = mix(math("POWER", math("MAXIMUM", z, 0), power), horizon, zenith)
    nt.links.new(mix(math("GREATER_THAN", z, 0), ground, sky), bg.inputs[0])
    bg.inputs[1].default_value = 1
    return w


def bake_pass(ob, direct, indirect):
    """Jedno wypalenie światła bez koloru materiału. Zwraca (n, 3) w kolejności atrybutu."""
    me = ob.data
    domain = me.color_attributes["Color"].domain
    layer = me.color_attributes.new(TMP, "FLOAT_COLOR", domain)
    me.color_attributes.active_color = layer
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    passes = {n for n, on in (("DIRECT", direct), ("INDIRECT", indirect)) if on}
    bpy.ops.object.bake(type="DIFFUSE", pass_filter=passes, target="VERTEX_COLORS")
    layer = me.color_attributes[TMP]
    a = np.empty(len(layer.data) * 4, np.float32)
    layer.data.foreach_get("color", a)
    me.color_attributes.remove(layer)
    me.color_attributes.active_color = me.color_attributes["Color"]
    return a.reshape(-1, 4)[:, :3].copy()


def buried(ob, tree, visible):
    """Wierzchołki schowane w innej bryle: promienie z nich trafiają w ściany od środka."""
    me = ob.data
    n = len(me.vertices)
    P, N = np.empty(n * 3, np.float32), np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", P)
    me.vertex_normals.foreach_get("vector", N)
    P, N = P.reshape(-1, 3), N.reshape(-1, 3)
    rng = np.random.default_rng(3)
    dirs = rng.standard_normal((n, 12, 3))
    dirs = dirs / np.linalg.norm(dirs, axis=2, keepdims=True) + N[:, None] * 1.05     # rozkład cosinusowy
    dirs /= np.linalg.norm(dirs, axis=2, keepdims=True)
    out = np.zeros(n, bool)
    for i in np.flatnonzero(visible < .08):
        start, inside = Vector(P[i] + N[i] * .015), 0
        for d in dirs[i]:
            hit = tree.ray_cast(start, Vector(d))
            inside += hit[0] is not None and hit[1].dot(Vector(d)) > 0
        out[i] = inside >= 5
    return out


def patch(ob, values, bad):
    """Wartości w zakopanych wierzchołkach: średnia sąsiadów, krok po kroku w głąb plamy."""
    me = ob.data
    e = np.empty(len(me.edges) * 2, np.int32)
    me.edges.foreach_get("vertices", e)
    e = e.reshape(-1, 2)
    a, b = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
    good, values = ~bad, values.copy()
    for _ in range(60):
        use = good[b] & ~good[a]
        if not use.any():
            break
        total, count = np.zeros_like(values), np.zeros(len(values))
        np.add.at(total, a[use], values[b[use]])
        np.add.at(count, a[use], 1)
        new = count > 0
        values[new] = total[new] / count[new, None]
        good |= new
    return values


def smooth(ob, values, rounds=2):
    """Uśrednia z sąsiadami: ziarno próbek układa się na tafli kałuży w widoczne trójkąty."""
    me = ob.data
    e = np.empty(len(me.edges) * 2, np.int32)
    me.edges.foreach_get("vertices", e)
    e = e.reshape(-1, 2)
    a, b = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
    count = np.maximum(np.bincount(a, minlength=len(values)), 1)[:, None]
    for _ in range(rounds):
        around = np.stack([np.bincount(a, c[b], len(values)) for c in values.T], 1) / count
        values = values * .4 + around * .6
    return values


def joined_tree():
    V, F, n = [], [], 0
    for name in ("skaly", "grunt"):
        me = bpy.data.objects[name].data
        v = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", v)
        V.append(v.reshape(-1, 3))
        F += [tuple(i + n for i in p.vertices) for p in me.polygons]
        n += len(me.vertices)
    return BVHTree.FromPolygons(np.vstack(V).tolist(), F)


class Setup:
    """Przestawia scenę na wypalanie, a na końcu przywraca wszystko, co zmieniła."""

    def __enter__(self):
        sc = bpy.context.scene
        self.saved = [(o, k, getattr(o, k)) for o, keys in (
            (sc.render, ("engine",)), (sc, ("world",)),
            (sc.cycles, ("samples", "max_bounces", "diffuse_bounces", "use_adaptive_sampling", "device", "seed")),
            (sc.render.bake, ("use_pass_color", "use_pass_direct", "use_pass_indirect", "target")),
        ) for k in keys]
        self.selected = [o for o in bpy.context.view_layer.objects if o.select_get()]
        self.active = bpy.context.view_layer.objects.active
        self.lights = [(o, o.hide_render) for o in bpy.data.objects if o.type == "LIGHT"]
        # drobna faktura z mapy normalnych dałaby w wierzchołkach przypadkowe plamy
        self.bumps = [(n.inputs["Strength"], n.inputs["Strength"].default_value) for m in bpy.data.materials
                      if m.node_tree for n in m.node_tree.nodes if n.type == "NORMAL_MAP"]
        for o, _ in self.lights:
            o.hide_render = True
        for s, _ in self.bumps:
            s.default_value = 0
        sc.render.engine = "CYCLES"
        sc.cycles.max_bounces, sc.cycles.diffuse_bounces = 6, 5
        sc.cycles.use_adaptive_sampling = False
        sc.render.bake.use_pass_color = False
        sun = bpy.data.lights.new(TMP, "SUN")
        self.sun = bpy.data.objects.new(TMP, sun)
        x, y, z = DATA["sunDirection"]                 # three.js -> Blender: (x, -z, y)
        self.sun.rotation_mode = "QUATERNION"
        self.sun.rotation_quaternion = Vector((x, -z, y)).to_track_quat("Z", "Y")
        sun.angle = .02
        self.sun.hide_render = True
        sc.collection.objects.link(self.sun)
        return self

    def __exit__(self, *_):
        for o, k, v in self.saved:
            setattr(o, k, v)
        for o, v in self.lights:
            o.hide_render = v
        for s, v in self.bumps:
            s.default_value = v
        light = self.sun.data
        bpy.data.objects.remove(self.sun)
        bpy.data.lights.remove(light)
        for w in [w for w in bpy.data.worlds if w.name.startswith(TMP)]:
            bpy.data.worlds.remove(w)
        for name in OBJECTS:
            attrs = bpy.data.objects[name].data.color_attributes
            if TMP in attrs:
                attrs.remove(attrs[TMP])
            attrs.active_color = attrs["Color"]
        for o in bpy.context.view_layer.objects:
            o.select_set(o in self.selected)
        bpy.context.view_layer.objects.active = self.active


def bake_object(name, samples, seed=0):
    """Dwa wypalenia nieba i jedno odbitego słońca. Zwraca słownik surowych wyników."""
    ob, sc = bpy.data.objects[name], bpy.context.scene
    raw = {}
    with Setup() as s:
        sc.cycles.samples, sc.cycles.seed = samples, seed

        def light(world, direct, indirect):
            sc.world = world
            return bake_pass(ob, direct, indirect)
        raw["widok"] = light(make_world((1, 1, 1), (1, 1, 1), 1, (0, 0, 0)), True, False)[:, 0]
        h, z = sky_colors(DATA)
        raw["niebo"] = light(make_world(h, z, DATA["power"], np.array(DATA["ground"]) * (h[1] + z[1])), True, True)
        s.sun.data.energy, s.sun.data.color = DATA["sun"], DATA["sunColor"]
        s.sun.hide_render = False
        raw["odbite"] = light(make_world((0, 0, 0), (0, 0, 0), 1, (0, 0, 0)), False, True)
    return raw


def add(total, raw):
    """Sumuje kolejne partie próbek (każda z innym ziarnem), żeby okno Blendera nie stało długo."""
    return raw if total is None else {k: total[k] + raw[k] for k in raw}


def store(name, total, parts, tree):
    """Łata zakopane wierzchołki, dodaje odbite słońce i zapisuje atrybut _SWIATLO."""
    ob = bpy.data.objects[name]
    me = ob.data
    raw = {k: v / parts for k, v in total.items()}
    bad = buried(ob, tree, raw["widok"])
    v = np.c_[np.sqrt(np.clip((raw["niebo"] + raw["odbite"]) / DATA["bakeMax"], 0, 1)), np.clip(raw["widok"], 0, 1)]
    v = patch(ob, v, bad)
    if name != "skaly":      # punkt schowany pod skałą albo pod ściółką ciągnie światło w dół aż do linii styku
        v = smooth(ob, v)
        v[bad] *= CONTACT
    for old in ("_SWIATLO", "_SWIATLO_A", "_SWIATLO_B"):
        if old in me.color_attributes:
            me.color_attributes.remove(me.color_attributes[old])
    me.color_attributes.new("_SWIATLO", "FLOAT_COLOR", "POINT").data.foreach_set("color", v.astype(np.float32).ravel())
    me.color_attributes.active_color = me.color_attributes["Color"]
    me.update()
    q = [5, 50, 95]
    print(f"{name}: naprawione {int(bad.sum())} z {len(v)}, widok nieba {np.percentile(v[:, 3], q).round(3)}, "
          f"światło {np.percentile((v[:, :3] ** 2 * DATA['bakeMax']) @ GREY, q).round(3)}")


def run(parts=6, samples=128):
    """DIORAMA_WYPALANIE="1x12" (partie x próbki) skraca próbę; do gotowego modelu zostaw domyślne 6 x 128."""
    if "DIORAMA_WYPALANIE" in os.environ:
        parts, samples = map(int, os.environ["DIORAMA_WYPALANIE"].split("x"))
    tree = joined_tree()
    for name in OBJECTS:
        t, total = time.time(), None
        for seed in range(parts):
            total = add(total, bake_object(name, samples, seed))
        store(name, total, parts, tree)
        print(f"   {time.time() - t:.0f} s")
