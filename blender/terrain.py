"""Grunt: siatka punktów podniesionych na wysokość odczytaną z heightfield.npy.

Mapa wysokości jest wygładzona, więc szczeliny są w niej płytkie. Dlatego:
  * poza skałami grunt ma dokładnie wysokość z mapy,
  * między skałami bierzemy lokalne minimum i ściskamy je w dół, skały stoją jako osobne bryły,
  * pod kładką i schodami grunt jest obniżony, żeby nic nie przebijało desek.
"""
import numpy as np
import config as cfg
from common import blur, sample, smoothstep, polyline_distance, noise3, to_linear, MeshBuilder
import bpy

HEIGHT = np.load(cfg.INPUT + "/heightfield.npy").astype(float)  # [wiersz y, kolumna x], metry
ROWS, COLS = HEIGHT.shape
GX, GY = np.meshgrid((np.arange(COLS) + .5) / 4, (np.arange(ROWS) + .5) / 4)


def _local_min(a, r):
    """Minimum w kwadracie o boku 2r+1 (najpierw po wierszach, potem po kolumnach)."""
    for ax in (0, 1):
        a = np.min([np.roll(a, s, ax) for s in range(-r, r + 1)], axis=0)
    return a


def path_weight(x, y):
    """1 na środku ziemnej ścieżki, 0 poza nią."""
    d = np.min([polyline_distance(x, y, p)[0] for p in cfg.PATHS], axis=0)
    p = np.stack([x, y, np.zeros_like(x)], -1)
    return 1 - smoothstep(cfg.PATH_WIDTH * 0.32, cfg.PATH_WIDTH * 0.75, d + 0.35 * noise3(p, 0.6))


def base_ground():
    low = _local_min(HEIGHT, 6)
    squeezed = np.where(low > 1.3, 1.3 + (low - 1.3) * 0.28, low)
    rocky = smoothstep(1.5, 2.6, blur(HEIGHT, 3))
    g = HEIGHT * (1 - rocky) + squeezed * rocky
    g = np.minimum(g, HEIGHT + 0.1)
    p = np.stack([GX, GY, np.zeros_like(GX)], -1)
    g = blur(g, 4) + 0.10 * noise3(p, 0.35)
    return g - 0.08 * path_weight(GX, GY)     # ścieżka lekko wydeptana


GROUND = base_ground()


def carve(lines, clearance, reach):
    """Obniża grunt wzdłuż linii [(x, y, z), ...] tak, by był co najmniej clearance pod nimi."""
    global GROUND
    for pts in lines:
        d, seg, t = polyline_distance(GX, GY, [p[:2] for p in pts])
        z = np.array([p[2] for p in pts], float)
        limit = z[seg] * (1 - t) + z[seg + 1] * t - clearance
        w = 1 - smoothstep(reach, reach + 1.5, d)
        GROUND = np.where(w > 0, np.minimum(GROUND, GROUND * (1 - w) + np.minimum(GROUND, limit) * w), GROUND)


def ground_z(x, y):
    return sample(GROUND, x, y)


def build(material, rock_distance):
    """Siatka co 0,75 m. rock_distance(x, y): odległość do najbliższej skały (do barwienia)."""
    nx, ny = 161, 121
    X, Y = np.meshgrid(np.linspace(0, cfg.W, nx), np.linspace(0, cfg.H, ny))
    x, y = X.ravel(), Y.ravel()
    z = ground_z(x, y)
    bx, by = cfg.to_blender(x, y)
    i = np.arange(nx * ny).reshape(ny, nx)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    faces = np.stack([a, b, c, d], 1)

    # barwa: mech, igliwie, ziemia na ścieżkach, ciemne błoto przy skałach
    p = np.stack([x, y, np.zeros_like(x)], -1)
    n1, n2 = noise3(p, 0.13) * .5 + .5, noise3(p + 50, 0.45) * .5 + .5
    mix = np.clip(0.55 * n1 + 0.55 * n2, 0, 1)[:, None]
    col = np.array([0.46, 0.57, 0.27]) * mix + np.array([0.60, 0.50, 0.37]) * (1 - mix)
    w = path_weight(x, y)[:, None]
    col = col * (1 - w) + np.array([0.80, 0.66, 0.52]) * w
    # przy skałach jest najwilgotniej: ciemne błoto z igliwiem zamiast piasku, z poszarpanym brzegiem
    near = (1 - smoothstep(0.4, 2.8, rock_distance(x, y) + 0.9 * (n2 - .5)))[:, None]
    mud = np.array([0.27, 0.23, 0.165]) * (0.8 + 0.4 * n2)[:, None]
    col = col * (1 - .88 * near) + mud * .88 * near
    col = to_linear(np.clip(col * 1.22, 0, 1))

    me = bpy.data.meshes.new("grunt")
    me.from_pydata(np.stack([bx, by, z], 1).tolist(), [], faces.tolist())
    uv = np.stack([bx, by], 1)[faces.ravel()] / 4
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.ravel())
    me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set(
        "color", np.hstack([col, np.ones((len(col), 1))]).ravel())
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(material)
    ob = bpy.data.objects.new("grunt", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, np.stack([bx, by, z], 1), faces
