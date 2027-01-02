"""Rama: głęboka, dębowa skrzynka wokół planszy. Ścianka 3 cm, wysokość 9 cm, narożniki cięte pod kątem 45 stopni.

Blender daje kształt, kolizję i wypalone światło. Usłojenie, wilgotną stopę, mech i ślady ołówka rysuje
przeglądarka (web/src/frame.ts), bo słoje w skali 1 cm = 1 m mają być ostre z bliska na 420 metrach ramy.
"""
import bpy
import numpy as np
import config as cfg

WIDTH, TOP, BOTTOM = 3.0, 9.0, -3.0
EDGE = .22          # zaokrąglenie krawędzi, 2 mm papierem ściernym
STEP = .75          # oczko siatki: w wierzchołkach leży wypalone światło, więc ściana musi je mieć gęsto
# wood() jest szare; to daje jasny dąb w renderach i w świetle odbitym od ramy
OAK = (2.1, 1.9, 1.65)


def profile():
    """Przekrój od wewnętrznej stopy przez wierzch na zewnątrz: odsunięcie od planszy, wysokość i normalna."""
    rows = [(0, z, -1, 0) for z in np.linspace(0, TOP - EDGE, round((TOP - EDGE) / STEP) + 1)]
    turn = np.radians(np.linspace(0, 90, 6))
    inner = [(EDGE - EDGE * np.cos(a), TOP - EDGE + EDGE * np.sin(a), -np.cos(a), np.sin(a)) for a in turn[1:]]
    outer = [(WIDTH - EDGE + EDGE * np.sin(a), TOP - EDGE + EDGE * np.cos(a), np.sin(a), np.cos(a)) for a in turn]
    return np.array([(0, BOTTOM, -1, 0), *rows, *inner, *outer, (WIDTH, BOTTOM, 1, 0)])


def build(mat):
    prof = profile()
    length = np.r_[0, np.cumsum(np.hypot(*np.diff(prof[:, :2], axis=0).T))]
    V, N, F, UV, n = [], [], [], [], 0
    w, h = cfg.W / 2, cfg.H / 2
    # bok: kierunek wzdłuż deski, kierunek na zewnątrz, połowa długości, odległość od środka planszy
    for along, out, half, away in (((1, 0), (0, -1), w, h), ((0, 1), (1, 0), h, w), ((-1, 0), (0, 1), w, h), ((0, -1), (-1, 0), h, w)):
        along, out = np.array(along, float), np.array(out, float)
        t = np.linspace(-1, 1, round(2 * half / STEP) + 1)
        s = t[:, None] * (half + prof[None, :, 0])                      # ucios: im dalej od planszy, tym deska dłuższa
        xy = s[..., None] * along + (away + prof[None, :, 0])[..., None] * out
        z = np.broadcast_to(prof[:, 1], s.shape)
        normal = np.broadcast_to(np.c_[prof[:, 2:3] * out, prof[:, 3]], (*s.shape, 3))
        V.append(np.dstack([xy, z]).reshape(-1, 3))
        N.append(normal.reshape(-1, 3))
        UV.append(np.dstack([s, np.broadcast_to(length, s.shape)]).reshape(-1, 2) / 9)
        i = n + np.arange(s.size).reshape(s.shape)
        F.append(np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4))
        n += s.size
    V, N, F, UV = map(np.vstack, (V, N, F, UV))

    me = bpy.data.meshes.new("rama")
    me.from_pydata(V.tolist(), [], F.tolist())
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", UV[F.ravel()].ravel())
    me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.tile((*OAK, 1.0), len(V)))
    me.polygons.foreach_set("use_smooth", [True] * len(F))
    me.normals_split_custom_set_from_vertices(N.tolist())
    me.materials.append(mat)
    ob = bpy.data.objects.new("rama", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob
