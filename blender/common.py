"""Małe narzędzia wspólne dla wszystkich skryptów: szum, próbkowanie, budowa siatek."""
import os
import bpy
import numpy as np
import config as cfg


FAR = {}                          # {model: uproszczona siatka na daleko}; scene.py dokłada je do pliku, a debris.ts podmienia


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def blur(a, sigma):
    """Rozmycie Gaussa w dwóch przebiegach (poziomo i pionowo)."""
    r = max(1, int(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    for ax in (0, 1):
        pad = [(0, 0)] * a.ndim
        pad[ax] = (r, r)
        p = np.pad(a, pad, mode="edge")
        n = a.shape[ax]
        a = sum(w * np.take(p, np.arange(i, i + n), axis=ax) for i, w in enumerate(k))
    return a


def sample(grid, x, y):
    """Odczyt z siatki obejmującej całą planszę (mapa, metry) z interpolacją dwuliniową."""
    rows, cols = grid.shape[:2]
    fx = np.clip(np.asarray(x, float) / cfg.W * cols - 0.5, 0, cols - 1.001)
    fy = np.clip(np.asarray(y, float) / cfg.H * rows - 0.5, 0, rows - 1.001)
    ix, iy = fx.astype(int), fy.astype(int)
    tx, ty = fx - ix, fy - iy
    if grid.ndim == 3:
        tx, ty = tx[..., None], ty[..., None]
    return ((grid[iy, ix] * (1 - tx) + grid[iy, ix + 1] * tx) * (1 - ty)
            + (grid[iy + 1, ix] * (1 - tx) + grid[iy + 1, ix + 1] * tx) * ty)


def spectral_noise(size, beta, seed, lo=0, hi=1e9, stretch=(1, 1)):
    """Szum 0..1 z widma Fouriera. Z natury jest okresowy, więc tekstura kafelkuje się bez szwu."""
    rng = np.random.default_rng(seed)
    f = np.fft.fft2(rng.standard_normal((size, size)))
    fy = np.fft.fftfreq(size)[:, None] * size * stretch[1]
    fx = np.fft.fftfreq(size)[None, :] * size * stretch[0]
    r = np.hypot(fx, fy)
    r[0, 0] = 1
    amp = r ** (-beta / 2) * (r >= lo) * (r <= hi)
    amp[0, 0] = 0
    n = np.fft.ifft2(f * amp).real
    a, b = np.percentile(n, [1, 99])
    return np.clip((n - a) / (b - a), 0, 1)


def _hash(ix, iy, iz):
    h = (ix * 374761393 + iy * 668265263 + iz * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def noise3(p, freq):
    """Szum wartości w 3D, zakres -1..1. Ten sam punkt daje zawsze ten sam wynik."""
    q = np.asarray(p, float) * freq + 1000
    i = np.floor(q).astype(np.int64)
    t = q - i
    t = t * t * (3 - 2 * t)
    out = 0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (np.where(dx, t[..., 0], 1 - t[..., 0]) * np.where(dy, t[..., 1], 1 - t[..., 1])
                     * np.where(dz, t[..., 2], 1 - t[..., 2]))
                out = out + w * _hash(i[..., 0] + dx, i[..., 1] + dy, i[..., 2] + dz)
    return out * 2 - 1


def polyline_distance(X, Y, pts):
    """Najbliższa odległość do łamanej oraz indeks odcinka i położenie t na nim."""
    best = np.full(np.shape(X), 1e9)
    seg = np.zeros(np.shape(X), int)
    tt = np.zeros(np.shape(X))
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])):
        vx, vy = x2 - x1, y2 - y1
        t = np.clip(((X - x1) * vx + (Y - y1) * vy) / (vx * vx + vy * vy + 1e-9), 0, 1)
        d = np.hypot(X - x1 - t * vx, Y - y1 - t * vy)
        m = d < best
        best, seg, tt = np.where(m, d, best), np.where(m, i, seg), np.where(m, t, tt)
    return best, seg, tt


def to_linear(c):
    """sRGB -> liniowe. Kolory wierzchołków w glTF są liniowe, a tekstury zapisujemy w sRGB."""
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


class MeshBuilder:
    """Zbiera ściany z wielu kawałków i na końcu robi z nich jeden obiekt Blendera.

    Jeden obiekt = jedno polecenie rysowania w przeglądarce, dlatego np. wszystkie deski
    kładki trafiają do wspólnej siatki.
    """

    def __init__(self):
        self.v, self.f, self.uv, self.col, self.n = [], [], [], [], 0

    def add(self, verts, faces, uvs=None, color=(1, 1, 1)):
        """uvs: lista UV dla każdego narożnika każdej ściany (w kolejności faces). color: jeden albo po jednym na wierzchołek."""
        verts = np.asarray(verts, float)
        self.v.append(verts)
        self.f += [tuple(i + self.n for i in f) for f in faces]
        self.n += len(verts)
        corners = sum(len(f) for f in faces)
        self.uv.append(np.zeros((corners, 2)) if uvs is None else np.asarray(uvs, float).reshape(-1, 2))
        color = np.asarray(color, float)
        self.col.append(np.tile(color, (corners, 1)) if color.ndim == 1 else color[[i for f in faces for i in f]])

    def box(self, a, b, width, height, uv_scale=1.0, color=(1, 1, 1), up=(0, 0, 1), shift=0.0):
        """Belka od punktu a do b. width w poziomie, height w pionie, a i b to środki końców."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = b - a
        L = np.linalg.norm(d)
        d = d / L
        side = np.cross(d, up)
        side /= np.linalg.norm(side)
        top = np.cross(side, d)
        s, t = side * width / 2, top * height / 2
        v = [a - s - t, a + s - t, a + s + t, a - s + t, b - s - t, b + s - t, b + s + t, b - s + t]
        f = [(3, 2, 6, 7), (1, 0, 4, 5), (2, 1, 5, 6), (0, 3, 7, 4), (0, 1, 2, 3), (5, 4, 7, 6)]
        u0, L2 = shift, L * uv_scale
        uv = []
        for wd in (width, width, height, height):
            w2 = wd * uv_scale
            uv += [(u0, u0), (u0, u0 + w2), (u0 + L2, u0 + w2), (u0 + L2, u0)]
        uv += [(u0, u0), (u0 + .1, u0), (u0 + .1, u0 + .1), (u0, u0 + .1)] * 2
        self.add(v, f, uv, color)

    def build(self, name, material=None, smooth=False, collection=None):
        me = bpy.data.meshes.new(name)
        me.from_pydata(np.vstack(self.v).tolist(), [], self.f)
        if material:
            me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.vstack(self.uv).ravel())
            c = np.vstack(self.col)
            c = np.hstack([c, np.ones((len(c), 1))])
            me.color_attributes.new("Color", "FLOAT_COLOR", "CORNER").data.foreach_set("color", c.ravel())
            me.materials.append(material)
        me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
        me.update()
        ob = bpy.data.objects.new(name, me)
        (collection or bpy.context.scene.collection).objects.link(ob)
        return ob


# --- Obrazy --------------------------------------------------------------------------
def load_image(path):
    """Obraz jako tablica (wiersze od góry, RGBA 0..1, wartości sRGB)."""
    im = bpy.data.images.load(path)
    a = np.empty(im.size[0] * im.size[1] * 4, np.float32)
    im.pixels.foreach_get(a)
    a = a.reshape(im.size[1], im.size[0], 4)[::-1].copy()
    bpy.data.images.remove(im)
    return a


def save_image(name, rgb, alpha=None, data=False):
    """Zapisuje PNG do build/tekstury i zwraca obraz Blendera. data=True: mapa normalnych itp."""
    os.makedirs(cfg.TEX, exist_ok=True)
    h, w = rgb.shape[:2]
    a = np.ones((h, w, 4), np.float32)
    a[..., :3] = np.clip(rgb, 0, 1)
    if alpha is not None:
        a[..., 3] = alpha
    im = bpy.data.images.new(name, w, h, alpha=alpha is not None)
    im.colorspace_settings.name = "Non-Color" if data else "sRGB"
    im.alpha_mode = "CHANNEL_PACKED"
    im.pixels.foreach_set(a[::-1].ravel())
    im.file_format = "PNG"
    im.filepath_raw = os.path.join(cfg.TEX, name + ".png")
    im.save()
    im.pack()
    return im


def normal_map(height, strength):
    """Mapa normalnych z mapy wysokości: nachylenie w x i y zapisane jako kolor."""
    gx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    gy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.dstack([-gx, gy, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return n * 0.5 + 0.5


# --- Materiały -----------------------------------------------------------------------
def material(name, image, normal=None, roughness=0.9, alpha=False, vertex_color=True,
             photo_uv=None, normal_strength=1.0):
    """Principled BSDF: tekstura x kolor wierzchołków. Tylko węzły, które rozumie eksport glTF."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = 0
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    if photo_uv:
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = photo_uv
        nt.links.new(uv.outputs[0], tex.inputs[0])
    if vertex_color:
        attr = nt.nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Color"
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs[0].default_value = 1
        nt.links.new(tex.outputs[0], mix.inputs[6])
        nt.links.new(attr.outputs[0], mix.inputs[7])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        nt.links.new(tex.outputs[0], bsdf.inputs["Base Color"])
    if normal:
        nt_tex = nt.nodes.new("ShaderNodeTexImage")
        nt_tex.image = normal
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        nt.links.new(nt_tex.outputs[0], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], bsdf.inputs["Normal"])
        if photo_uv:
            nm.uv_map = "UVMap"
            uv = nt.nodes.new("ShaderNodeUVMap")
            uv.uv_map = "UVMap"
            nt.links.new(uv.outputs[0], nt_tex.inputs[0])
    if alpha:
        # alpha test: przezroczystość 0 albo 1 (eksport zapisze alphaMode MASK)
        lt = nt.nodes.new("ShaderNodeMath")
        lt.operation = "LESS_THAN"
        lt.inputs[1].default_value = 0.45
        sub = nt.nodes.new("ShaderNodeMath")
        sub.operation = "SUBTRACT"
        sub.inputs[0].default_value = 1
        nt.links.new(tex.outputs["Alpha"], lt.inputs[0])
        nt.links.new(lt.outputs[0], sub.inputs[1])
        nt.links.new(sub.outputs[0], bsdf.inputs["Alpha"])
    m.use_backface_culling = not alpha
    return m


# --- Światło -------------------------------------------------------------------------
def daylight():
    """Słońce i niebo do podglądu w Blenderze i do renderów. Przeglądarka ma własne światło."""
    sc = bpy.context.scene
    sun = bpy.data.objects.new("slonce", bpy.data.lights.new("slonce", "SUN"))
    sun.data.energy, sun.data.color, sun.data.angle = 4.2, (1, .93, .82), .02
    sun.rotation_euler = (np.radians(42), 0, np.radians(-35))
    sc.collection.objects.link(sun)
    w = bpy.data.worlds.new("niebo")
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (.66, .74, .86, 1)
    bg.inputs[1].default_value = .6
    sc.world = w
