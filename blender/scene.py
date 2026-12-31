"""Buduje całą dioramę od zera i zapisuje wynik/diorama.blend oraz wynik/diorama.glb.

    blender -b --factory-startup -P blender/scene.py
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy                      # noqa: E402
import numpy as np              # noqa: E402
import config as cfg            # noqa: E402
import textures                 # noqa: E402
import terrain                  # noqa: E402
import rocks                    # noqa: E402
import trees                    # noqa: E402
import bake                     # noqa: E402
from boardwalk import Boardwalk  # noqa: E402
from common import MeshBuilder, daylight, material, polyline_distance, to_linear  # noqa: E402

FRAME_W, FRAME_TOP, FRAME_BOTTOM = 5.0, 3.6, -3.0


def frame(mat):
    """Dębowa rama wokół planszy, narożniki cięte pod kątem 45 stopni."""
    mb = MeshBuilder()
    w, h, f = cfg.W / 2, cfg.H / 2, FRAME_W
    inner = [(-w, -h), (w, -h), (w, h), (-w, h)]
    outer = [(-w - f, -h - f), (w + f, -h - f), (w + f, h + f), (-w - f, h + f)]
    for i in range(4):
        j = (i + 1) % 4
        a, b, c, d = inner[i], inner[j], outer[j], outer[i]
        v = [(*p, z) for z in (FRAME_BOTTOM, FRAME_TOP) for p in (a, b, c, d)]
        faces = [(5, 4, 7, 6), (0, 4, 5, 1), (2, 6, 7, 3), (0, 1, 2, 3)]
        L = np.hypot(b[0] - a[0], b[1] - a[1]) / 9
        k, t = f / 9, (FRAME_TOP - FRAME_BOTTOM) / 9
        uv = [(L, 0), (0, 0), (-k, k), (L + k, k), (0, 0), (0, t), (L, t), (L, 0),
              (L + k, 0), (L + k, t), (-k, t), (-k, 0), (0, 0), (L, 0), (L + k, k), (-k, k)]
        mb.add(v, faces, uv, (1.0, .88, .70))
    return mb.build("rama", mat)


def benches(mat, spots):
    """Proste ławki przy ścieżkach (na zdjęciu stoją dwie)."""
    mb = MeshBuilder()
    for x, y, ang in spots:
        z = float(terrain.ground_z(x, y))
        c = np.array([*cfg.to_blender(x, y), z])
        d = np.array([np.cos(ang), np.sin(ang), 0])
        n = np.array([-d[1], d[0], 0])
        up = np.array([0, 0, 1.0])
        for o in (-.17, 0, .17):
            mb.box(c - d * .9 + n * o + up * .45, c + d * .9 + n * o + up * .45, .15, .05, .5)
        for o in (.62, .8):
            mb.box(c - d * .9 + n * .3 + up * o, c + d * .9 + n * .3 + up * o, .04, .13, .5)
        for s in (-.7, .7):
            mb.box(c + d * s - n * .2 + up * .2, c + d * s + n * .2 + up * .2, .08, .46, .5, (.6, .6, .6))
            mb.box(c + d * s + n * .27, c + d * s + n * .33 + up * .9, .07, .07, .5, (.6, .6, .6), up=(1, 0, 0))
    return mb.build("lawki", mat)


def triangles():
    """Trójkąty razem z instancjami: tyle naprawdę narysuje karta graficzna."""
    total, by = 0, {}
    for o in bpy.context.scene.objects:
        if o.type == "MESH" and o.name != "collision":
            n = sum(len(p.vertices) - 2 for p in o.data.polygons) if o.data.name not in by else by[o.data.name][0]
            c = by.get(o.data.name, (n, 0))[1]
            by[o.data.name] = (n, c + 1)
            total += n
    return total, by


def puddles(foot_dist):
    """Ciemne kałuże w korytarzach: płaskie, nieregularne tarcze tuż nad najniższym gruntem."""
    m = bpy.data.materials.new("kaluza")
    m.use_nodes = True
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (.012, .011, .007, 1)
    bsdf.inputs["Roughness"].default_value = .08
    m.use_backface_culling = True
    rng = np.random.default_rng(12)
    mb, placed = MeshBuilder(), []
    x, y = rng.uniform(4, cfg.W - 4, 9000), rng.uniform(4, cfg.H - 4, 9000)
    d = foot_dist(x, y)
    flat = np.max([np.abs(terrain.ground_z(x + a, y + b) - terrain.ground_z(x, y))
                   for a, b in ((.6, 0), (-.6, 0), (0, .6), (0, -.6))], axis=0)
    for i in np.flatnonzero((d > .5) & (d < 1.3) & (flat < .05)):
        if len(placed) == 16:
            break
        if any(np.hypot(x[i] - a, y[i] - b) < 7 for a, b in placed):
            continue
        placed.append((x[i], y[i]))
        a = np.arange(18) * 2 * np.pi / 18
        r = rng.uniform(.55, .95) * (1 + .22 * np.sin(2 * a + rng.uniform(0, 6)) + .12 * np.sin(5 * a + rng.uniform(0, 6)))
        px, py = x[i] + np.cos(a) * r, y[i] + np.sin(a) * r
        bx, by = cfg.to_blender(px, py)
        z = float(terrain.ground_z(x[i], y[i])) + .025
        mb.add(np.c_[bx, by, np.full(18, z)], [tuple(reversed(range(18)))])
    mb.build("kaluze", m)


def clear():
    """Pusta scena. W otwartym Blenderze usuwamy tylko obiekty, żeby nie ruszać okien i dodatków."""
    if bpy.app.background:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        return
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bpy.ops.outliner.orphans_purge(do_recursive=True)


def build_ground_and_rocks():
    """Etap 1: plan kładki, tekstury, skały, grunt i kładka. Zwraca dane potrzebne dalej."""
    os.makedirs(cfg.OUT, exist_ok=True)

    daylight()
    # 1. Plan kładki, a potem dopasowanie gruntu i skał do niej
    walk = Boardwalk()
    deck, stairs, terr = walk.axis_lines()
    terrain.carve(deck + terr, .75, 1.3)
    terrain.carve(stairs, .12, 1.0)
    rocks.KEEP_CLEAR = [([p[:2] for p in l], rocks.DECK_GAP) for l in deck] + \
        [([p[:2] for p in l], 1.5) for l in stairs] + [([p[:2] for p in l], 1.2) for l in terr]

    # 2. Tekstury i materiały
    rock, rock_n, rough_n = textures.sandstone()
    tops, tops_rgb = textures.rock_tops()
    soil, soil_n = textures.ground()
    wood, wood_n = textures.wood()
    tex = dict(leaves=textures.leaves(), fern=textures.fern(), grass=textures.grass())
    wall_mat = material("piaskowiec_sciany", rock, rock_n, .92)
    top_mat = material("piaskowiec_wierzchy", tops, rough_n, .92, vertex_color=False, photo_uv="Zdjecie")
    soil_mat = material("grunt", soil, soil_n, 1.0)
    wood_mat = material("drewno", wood, wood_n, .85)

    # 3. Geometria
    info = rocks.build(top_mat, wall_mat, tops_rgb)
    rock_dist = rocks.distance_fn(info)
    foot_dist = rocks.distance_fn(info, "foot")
    _, gv, gf = terrain.build(soil_mat, foot_dist)
    puddles(foot_dist)
    walk.build(wood_mat)
    frame(wood_mat)
    benches(wood_mat, [(25.4, 13.6, 2.7), (57.6, 83.6, .9), (114.9, 40.5, 1.5)])

    return dict(walk=walk, info=info, rock_dist=rock_dist, lines=deck + stairs + terr, tex=tex,
                wall_mat=wall_mat, gv=gv, gf=gf)


def build_plants(d):
    """Etap 2: drzewa, runo, kamienie i niewidoczna siatka kolizji."""
    rock_dist, info, walk, gv, gf = d["rock_dist"], d["info"], d["walk"], d["gv"], d["gf"]
    # 4. Drzewa i runo. Najpierw siatka "co jest zajęte", żeby nie liczyć tego w kółko.
    X, Y = terrain.GX, terrain.GY
    d_rock = rock_dist(X.ravel(), Y.ravel()).reshape(X.shape)
    d_path = np.min([polyline_distance(X, Y, p)[0] for p in cfg.PATHS], axis=0) - cfg.PATH_WIDTH / 2
    d_deck = np.min([polyline_distance(X, Y, [p[:2] for p in l])[0] for l in d["lines"]], axis=0) - 1.1
    free = np.minimum(np.minimum(d_rock, d_path), d_deck)

    def blocked(x, y, margin):
        return free[min(int(y * 4), 359), min(int(x * 4), 479)] < margin
    models = trees.build_models(d["tex"])
    spots = trees.scatter(260, blocked)
    trees.place(models, spots)
    trees.undergrowth(d["tex"], blocked, d["wall_mat"])

    # 5. Kolizja: grunt, pokład, a do tego to, przez co nie wolno przejść (skały, barierki, pnie, rama)
    V, F = [gv], [tuple(f) for f in gf.tolist()]
    n = len(gv)

    def add(v, f):
        nonlocal n
        V.append(np.asarray(v, float))
        F.extend(tuple(i + n for i in q) for q in f)
        n += len(v)
    add(*rocks.collision_prisms(info))
    add(*walk.collision())
    for kind, x, y, s in spots:
        bx, by = cfg.to_blender(x, y)
        z, r = float(terrain.ground_z(x, y)), .22 * s
        a = np.arange(5) * 2 * np.pi / 5
        ring = np.c_[bx + np.cos(a) * r, by + np.sin(a) * r]
        add(np.vstack([np.c_[ring, np.full(5, z - .2)], np.c_[ring, np.full(5, z + 2.2)]]),
            [(i, (i + 1) % 5, 5 + (i + 1) % 5, 5 + i) for i in range(5)])
    w, h = cfg.W / 2 - .15, cfg.H / 2 - .15
    c = [(-w, -h), (w, -h), (w, h), (-w, h)]
    add([(*p, z) for z in (-1, 9) for p in c], [(i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4)])
    me = bpy.data.meshes.new("collision")
    me.from_pydata(np.vstack(V).tolist(), [], F)
    col = bpy.data.objects.new("collision", me)
    bpy.context.scene.collection.objects.link(col)
    col.hide_render = True
    col.display_type = "WIRE"

    total, by = triangles()
    print("SREDNIA piaskowca (liniowo):", to_linear(textures.SANDSTONE_MEAN).round(2))
    print("TROJKATY z instancjami:", total, "| kolizja:", sum(len(f) - 2 for f in F), "| drzewa:", len(spots))
    for k, (a, b) in sorted(by.items(), key=lambda t: -t[1][0] * t[1][1])[:14]:
        print(f"   {k:22s} {a:6d} x {b}")
    # Puste, nieużywane dane (oryginalne ciężkie drzewa) nie trafiają do pliku
    bpy.ops.outliner.orphans_purge(do_recursive=True)


def export():
    """Etap 3: plik dla przeglądarki i plik Blendera."""
    # 6. Eksport. Instancje zapisuje rozszerzenie EXT_mesh_gpu_instancing.
    bpy.ops.export_scene.gltf(
        filepath=os.path.join(cfg.OUT, "diorama.glb"), export_format="GLB", export_yup=True,
        export_gpu_instances=True, export_apply=False, export_vertex_color="ACTIVE",
        export_all_vertex_colors=False, export_attributes=True, export_cameras=False, export_lights=False,
        export_animations=False)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(cfg.OUT, "diorama.blend"), compress=True)



def main():
    clear()
    build_plants(build_ground_and_rocks())
    bake.run()
    export()


if __name__ == "__main__":
    main()
