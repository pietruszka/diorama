"""Grunt: siatka punktów podniesionych na wysokość odczytaną z heightfield.npy.

Mapa wysokości jest wygładzona, więc szczeliny są w niej płytkie. Dlatego:
  * poza skałami grunt ma dokładnie wysokość z mapy,
  * między skałami bierzemy lokalne minimum i ściskamy je w dół, skały stoją jako osobne bryły,
  * drobny relief przejść (kałuże, półki, wydeptany środek) dokłada floor.py,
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


COARSE, FINE = .75, 5             # oczko lasu w metrach i na ile części dzielimy je w przejściach


def lattice(dense):
    """Jedna siatka o dwóch gęstościach. dense[wiersz, kolumna]: czy oczko 0,75 m podzielić na 5 x 5.

    Na granicy gęstości wierzchołki leżą dokładnie na boku dużego oczka, więc nie ma szpar.
    Zwraca x, y, z na mapie i czworokąty.
    """
    ny, nx = dense.shape
    NX, NY = nx * FINE + 1, ny * FINE + 1
    x, y = np.meshgrid(np.linspace(0, cfg.W, NX), np.linspace(0, cfg.H, NY))
    z = ground_z(x, y)
    d = np.pad(dense, 1)
    f = np.arange(1, FINE) / FINE
    for r, c in np.argwhere(d[:-1, 1:-1] != d[1:, 1:-1]):         # poziome boki między gęstym a rzadkim
        a = z[r * FINE, [c * FINE, (c + 1) * FINE]]
        z[r * FINE, c * FINE + 1:(c + 1) * FINE] = a[0] * (1 - f) + a[1] * f
    for r, c in np.argwhere(d[1:-1, :-1] != d[1:-1, 1:]):         # pionowe
        a = z[[r * FINE, (r + 1) * FINE], c * FINE]
        z[r * FINE + 1:(r + 1) * FINE, c * FINE] = a[0] * (1 - f) + a[1] * f

    def quads(r, c, k):
        a = r * NX + c
        return np.stack([a, a + k * NX, a + k * NX + k, a + k], 1)
    r, c = np.argwhere(~dense).T
    q = [quads(r * FINE, c * FINE, FINE)]
    r, c = np.argwhere(np.kron(dense, np.ones((FINE, FINE), bool))).T
    q = np.vstack(q + [quads(r, c, 1)])
    used, q = np.unique(q, return_inverse=True)
    return x.ravel()[used], y.ravel()[used], z.ravel()[used], q.reshape(-1, 4)


DENSE = None                      # które oczka są gęste; ustawia build()


def mesh_z(x, y):
    """Wysokość na gotowej siatce. W lesie oczka są duże, więc ground_z() mija się z nią o kilka centymetrów."""
    def corner(step):
        i, j = np.floor(x / step), np.floor(y / step)
        u, v = x / step - i, y / step - j
        g = lambda a, b: ground_z(np.clip((i + a) * step, 0, cfg.W), np.clip((j + b) * step, 0, cfg.H))   # noqa: E731
        return (g(0, 0) * (1 - u) + g(1, 0) * u) * (1 - v) + (g(0, 1) * (1 - u) + g(1, 1) * u) * v
    row = np.clip((y / COARSE).astype(int), 0, DENSE.shape[0] - 1)
    col = np.clip((x / COARSE).astype(int), 0, DENSE.shape[1] - 1)
    return np.where(DENSE[row, col], corner(COARSE / FINE), corner(COARSE))


def dense_cells(needed, cell):
    """Które oczka 0,75 m dotykają miejsc, gdzie potrzebny jest drobny relief."""
    ny, nx = round(cfg.H / COARSE), round(cfg.W / COARSE)
    out = np.zeros((ny, nx), bool)
    i, j = np.argwhere(needed).T
    out[np.minimum((i + .5) * cell / COARSE, ny - 1).astype(int), np.minimum((j + .5) * cell / COARSE, nx - 1).astype(int)] = True
    return out


def collision():
    """Rzadsza podłoga (co 0,5 m) dla fizyki: stopy nie potrzebują drobnych nierówności."""
    nx, ny = round(cfg.W * 2) + 1, round(cfg.H * 2) + 1
    x, y = np.meshgrid(np.linspace(0, cfg.W, nx), np.linspace(0, cfg.H, ny))
    x, y = x.ravel(), y.ravel()
    i = np.arange(nx * ny).reshape(ny, nx)
    f = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
    return np.stack([*cfg.to_blender(x, y), ground_z(x, y)], 1), f


def build(material, rock_distance, dense):
    """Siatka gruntu: w lesie co 0,75 m, w przejściach co 15 cm. rock_distance(x, y) służy do barwienia."""
    global DENSE
    DENSE = dense
    x, y, z, faces = lattice(dense)
    bx, by = cfg.to_blender(x, y)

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
    return ob
