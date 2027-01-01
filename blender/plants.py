"""Runo: paprocie, trawy, borówka, szczawik, konwalijka, płonnik, siewki i grzyby wilgotnego boru świerkowego.

Każdy gatunek ma kilka modeli, a każda sztuka własny rozmiar, obrót i odcień (web/src/debris.ts). Wszystkie mają
jeden materiał i jeden wspólny obrazek (atlas): liście są na nim szare, a barwę daje kolor wierzchołków.
Rozmiary modeli są prawdziwe, w metrach. Roślina stoi na z = 0. Bez kolizji.
"""
import bpy
import numpy as np
import config as cfg
import terrain
from common import material, noise3, sample, save_image

SIZE = 1024
# komórki atlasu: x, y, szerokość, wysokość w pikselach, od lewego górnego rogu
CELLS = dict(
    nerecznica=(0, 0, 256, 512), wietlica=(256, 0, 256, 512), podrzen=(512, 0, 160, 512), jarzebina=(672, 0, 192, 512), klos=(864, 0, 160, 512),
    borowka=(0, 512, 256, 384), swierk=(256, 512, 192, 384), plonnik=(448, 512, 96, 256), szczawik=(544, 512, 256, 256),
    konwalijka=(800, 512, 224, 320), gladkie=(560, 800, 200, 200))


# --- Atlas ---------------------------------------------------------------------------
class Canvas:
    """Rysuje wielokąty w jednej komórce, w podwójnej rozdzielczości (po zmniejszeniu brzegi są gładkie)."""

    def __init__(self, rgb, alpha, cell):
        x, y, w, h = (v * 2 for v in CELLS[cell])
        self.rgb, self.alpha, self.w, self.h = rgb[y:y + h, x:x + w], alpha[y:y + h, x:x + w], w, h

    def poly(self, pts, shade, tint=(1, 1, 1)):
        """pts: 0..1 w komórce, y w górę."""
        p = np.asarray(pts, float) * [self.w, -self.h] + [0, self.h]
        x0, y0 = np.maximum(np.floor(p.min(0)).astype(int), 2)
        x1, y1 = np.minimum(np.ceil(p.max(0)).astype(int) + 1, [self.w - 2, self.h - 2])
        if x1 <= x0 or y1 <= y0:
            return
        X, Y = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
        inside = np.zeros(X.shape, bool)
        for (ax, ay), (bx, by) in zip(p, np.roll(p, -1, 0)):
            if ay != by:
                inside ^= ((ay > Y) != (by > Y)) & (X < (bx - ax) * (Y - ay) / (by - ay) + ax)
        self.rgb[y0:y1, x0:x1][inside] = np.clip(np.array(tint) * shade, 0, 1)
        self.alpha[y0:y1, x0:x1][inside] = 1

    def leaf(self, root, tip, width, shade, fat=.4, vein=.82, tint=(1, 1, 1)):
        """Listek: dwie połówki o różnej jasności i ciemniejszy nerw. Proporcje komórki są uwzględnione."""
        ratio = self.w / self.h
        a, b = np.array(root, float) * [ratio, 1], np.array(tip, float) * [ratio, 1]
        d = b - a
        n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9) * width
        t = np.array([0, .15, fat, .75, 1])[:, None]
        half = np.array([.12, .72, 1, .62, 0])[:, None]
        mid = a + d * t
        for s, k in ((1, 1.0), (-1, .86)):
            self.poly(np.vstack([mid, (mid + n * half * s)[::-1]]) / [ratio, 1], shade * k, tint)
        if width * self.h > 7:
            self.line(a / [ratio, 1], b / [ratio, 1], width * .09, shade * vein, tint)

    def line(self, a, b, width, shade, tint=(1, 1, 1)):
        ratio = self.w / self.h
        a, b = np.array(a, float) * [ratio, 1], np.array(b, float) * [ratio, 1]
        d = b - a
        n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9) * width / 2
        self.poly(np.array([a + n, b + n * .5, b - n * .5, a - n]) / [ratio, 1], shade, tint)


def _frond(c, rng, half, pairs, double, slope, stalk):
    """Liść paproci: half(s) to połowa szerokości na wysokości s. double: każdy odcinek ma własne listki."""
    ratio = c.w / c.h
    for i in range(pairs):
        s = stalk + (1 - stalk) * ((i + .5) / pairs) ** .93
        for side in (-1, 1):
            L = half((s - stalk) / (1 - stalk)) * rng.uniform(.93, 1.05)
            root = np.array([.5, s])
            tip = root + [side * L, L * ratio * slope]
            shade = rng.uniform(.72, .95)
            gap = (1 - stalk) / pairs
            if not double:
                c.leaf(root, tip, gap * .44, shade, fat=.3)
                continue
            n = max(3, int(L * ratio / .0095))
            along = (tip - root)
            for k in range(n):
                u = (k + .4) / n
                small = gap * (.44 * (1 - u) ** .7 + .07)
                for q in (-1, 1):
                    at = root + along * u
                    c.leaf(at, at + [side * small / ratio * .42, q * small], small * .36, shade * (.78 + .3 * u), vein=.9)
            c.line(root, tip, .0045, shade * .7)
    c.line([.5, 0], [.5, .97], .011, .62, (1, .92, .75))


def atlas():
    rng = np.random.default_rng(77)
    N = SIZE * 2
    rgb, alpha = np.full((N, N, 3), .62), np.zeros((N, N))
    _frond(Canvas(rgb, alpha, "nerecznica"), rng, lambda t: .47 * (1 - t) ** .72 * min(1, .72 + t * 1.8), 17, True, .35, .17)
    _frond(Canvas(rgb, alpha, "wietlica"), rng, lambda t: .46 * np.sin(np.pi * min(1, .16 + .84 * t)) ** .85 + .01, 25, True, .25, .08)
    _frond(Canvas(rgb, alpha, "podrzen"), rng, lambda t: .46 * np.sin(np.pi * min(1, .10 + .90 * t)) ** .7 + .01, 34, False, .22, .06)

    c = Canvas(rgb, alpha, "jarzebina")                            # liść pierzasty: 6 par i jeden na końcu
    for i in range(6):
        for s in (-1, 1):
            y = .30 + i * .105
            c.leaf([.5, y], [.5 + s * .45 * (1 - .05 * abs(i - 2)), y + .075], .034, rng.uniform(.75, .95))
    c.leaf([.5, .86], [.5, .99], .034, .9)
    c.line([.5, 0], [.5, .9], .012, .6, (1, .85, .75))

    c = Canvas(rgb, alpha, "klos")                                 # wiecha śmiałka: cienkie gałązki z kłoskami
    c.line([.5, 0], [.5, .95], .010, .8)
    for i in range(20):
        y, s = .34 + .6 * i / 20, (-1) ** i
        L = .44 * (1 - i / 22) * rng.uniform(.7, 1)
        tip = np.array([.5 + s * L, y + .07])
        c.line([.5, y], tip, .0055, .8)
        for u in np.linspace(.4, 1, 4):
            p = np.array([.5, y]) + (tip - [.5, y]) * u
            c.leaf(p, p + [s * .05, .022], .0075, rng.uniform(.8, 1))

    c = Canvas(rgb, alpha, "borowka")                              # kanciasta łodyżka, listki na przemian
    def shoot(a, b, n, size):
        a, b = np.array(a), np.array(b)
        c.line(a, b, .016, .66, (.95, 1, .8))
        for i in range(n):
            u, s = (i + .8) / n, (-1) ** i
            p = a + (b - a) * u
            way = np.array([s * .9, .55]) + (b - a) * .7
            c.leaf(p, p + way * size * rng.uniform(.8, 1.1) * [1.4, 1], size * .36, rng.uniform(.68, 1), fat=.45)
    shoot([.5, 0], [.52, .9], 9, .125)
    shoot([.5, .22], [.20, .74], 6, .115)
    shoot([.51, .34], [.80, .82], 6, .115)

    c = Canvas(rgb, alpha, "swierk")                               # gałązka siewki z igłami
    c.line([.5, 0], [.5, .93], .022, .55, (1, .8, .6))
    for i in range(46):
        y = .03 + .9 * i / 46
        for s in (-1, 1):
            L = .42 * (1 - .55 * (i / 46) ** 2) * rng.uniform(.8, 1.1)
            c.line([.5, y], [.5 + s * L, min(.99, y + L * .42)], .015, rng.uniform(.62, 1))

    c = Canvas(rgb, alpha, "plonnik")                              # łodyżka płonnika z boku: gwiazdka sztywnych listków
    c.line([.5, 0], [.5, .8], .035, .5, (1, .85, .6))
    for i in range(15):
        y, k = .12 + .66 * i / 15, .5 + .5 * i / 15
        for s in (-1, 1):
            c.leaf([.5, y], [.5 + s * .44 * k * rng.uniform(.85, 1.05), y + .17], .021, rng.uniform(.6, 1) * k ** .4, fat=.25)

    c = Canvas(rgb, alpha, "szczawik")                             # trzy serduszka, widziane z góry
    for a in (90, 210, 330):
        a = np.radians(a)
        d, n = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
        for s, k in ((1, .98), (-1, .84)):
            out = [(0, 0), (.16, .10), (.30, .215), (.40, .235), (.46, .17), (.455, .07), (.40, .0)]
            c.poly([np.array([.5, .5]) + d * u + n * v * s for u, v in out], k)
        c.line(np.array([.5, .5]), np.array([.5, .5]) + d * .4, .009, .66)

    c = Canvas(rgb, alpha, "konwalijka")                           # sercowaty liść z równoległymi nerwami
    out = np.array([(.0, .10), (.16, .02), (.33, .05), (.44, .18), (.45, .34), (.36, .56), (.20, .79), (.0, .99)])
    for s, k in ((1, .95), (-1, .85)):
        c.poly(out * [s, 1] + [.5, 0], k)
        for m in (.28, .5, .72):
            pts = out * [s * m, 1] + [.5, 0]
            for a, b in zip(pts[1:-1], pts[2:]):
                c.line(a, b, .006, k * .84)
    c.line([.5, .08], [.5, .97], .010, .7)

    c = Canvas(rgb, alpha, "gladkie")                              # źdźbła, łodygi i grzyby: pełne, z delikatnymi włóknami
    c.alpha[:] = 1
    c.rgb[:] = (.90 + .10 * np.repeat(rng.random((1, c.w // 4)), 4, 1))[..., None]

    # przezroczyste piksele dostają barwę sąsiadów, więc w oddali brzeg liścia nie robi się jasny ani ciemny
    small = lambda a: a.reshape(SIZE, 2, SIZE, 2, -1).mean((1, 3))                  # noqa: E731
    cover = small(alpha)
    colour = small(rgb * alpha[..., None]) / np.maximum(cover, 1e-3)
    colour = np.where(cover > .02, colour, .74)
    return save_image("rosliny", colour, cover[..., 0])


# --- Budowa brył ---------------------------------------------------------------------
class Plant:
    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.v, self.f, self.uv, self.col, self.nor, self.n = [], [], [], [], [], 0

    def grid(self, pts, cell, us, vs, color, normals=None):
        """Siatka punktów pts[i][j]; us i vs: położenie w komórce atlasu (0..1). Normalne patrzą w górę: miękkie światło."""
        pts = np.asarray(pts, float)
        a, b = pts.shape[:2]
        if normals is None:
            du = np.gradient(pts, axis=1)
            dv = np.gradient(pts, axis=0)
            g = np.cross(du, dv)
            g /= np.maximum(np.linalg.norm(g, axis=2, keepdims=True), 1e-9)
            g *= np.where(g[..., 2:] < 0, -1, 1)
            normals = g * .6 + [0, 0, .75]
        normals = normals / np.linalg.norm(normals, axis=2, keepdims=True)
        x, y, w, h = CELLS[cell]
        U, V = np.meshgrid(us, vs)
        uv = np.stack([(x + 1 + U * (w - 2)) / SIZE, 1 - (y + h - 1 - V * (h - 2)) / SIZE], -1)
        color = np.broadcast_to(np.asarray(color, float), (a, b, 3)) if np.ndim(color) != 2 else np.repeat(np.asarray(color, float)[:, None], b, 1)
        k = self.n + np.arange(a * b).reshape(a, b)
        self.f.append(np.stack([k[:-1, :-1], k[:-1, 1:], k[1:, 1:], k[1:, :-1]], -1).reshape(-1, 4))
        for store, val in ((self.v, pts), (self.uv, uv), (self.col, color), (self.nor, normals)):
            store.append(val.reshape(a * b, -1))
        self.n += a * b

    def strip(self, root, way, length, width, cell, color, rise=1.2, droop=1.2, steps=5, fold=.25, roll=0.0, tip=1.0, dark=.35):
        """Liść wyrastający z root w stronę way: startuje pod kątem rise i opada o droop (radiany) ku końcowi."""
        u = np.linspace(0, 1, steps + 1)
        ang = rise - droop * u ** 1.3
        step = length / steps
        mid = (ang[1:] + ang[:-1]) / 2
        out, up = np.r_[0, np.cumsum(np.cos(mid) * step)], np.r_[0, np.cumsum(np.sin(mid) * step)]
        d, s = np.array([np.cos(way), np.sin(way), 0]), np.array([-np.sin(way), np.cos(way), 0])
        axis = np.asarray(root, float) + out[:, None] * d + up[:, None] * [0, 0, 1]
        normal = -np.sin(ang)[:, None] * d + np.cos(ang)[:, None] * [0, 0, 1]
        side = np.cos(roll) * s + np.sin(roll) * normal
        half = width / 2 * np.linspace(1, tip, steps + 1)[:, None]
        pts = np.stack([axis - side * half + normal * half * fold, axis, axis + side * half + normal * half * fold], 1)
        shade = np.linspace(dark, 1, steps + 1)[:, None] ** .8
        self.grid(pts, cell, [0, .5, 1], u, np.asarray(color) * shade)

    def blade(self, root, way, length, width, color, rise, droop, steps=3, dark=.3):
        """Źdźbło: wąski pasek zwężający się do zera."""
        u = np.linspace(0, 1, steps + 1)
        ang = rise - droop * u ** 1.5
        mid = (ang[1:] + ang[:-1]) / 2
        d, s = np.array([np.cos(way), np.sin(way), 0]), np.array([-np.sin(way), np.cos(way), 0])
        axis = np.asarray(root, float) + np.r_[0, np.cumsum(np.cos(mid))][:, None] * d * length / steps \
            + np.r_[0, np.cumsum(np.sin(mid))][:, None] * np.array([0, 0, 1]) * length / steps
        half = width / 2 * (1 - u ** 2.2)[:, None]
        self.grid(np.stack([axis - s * half, axis + s * half], 1), "gladkie", [.1, .9], u, np.asarray(color) * (dark + (1 - dark) * u[:, None]))

    def lathe(self, root, profile, colors, sides=9, lean=(0, 0), wobble=0.0):
        """Bryła obrotowa (grzyb). profile: [(promień, wysokość)] od dołu."""
        p = np.asarray(profile, float)
        a = np.linspace(0, 2 * np.pi, sides + 1)
        r = p[:, :1] * (1 + wobble * np.sin(a * 2 + self.rng.uniform(0, 6)))[None]
        pts = np.stack([r * np.cos(a) + lean[0] * p[:, 1:], r * np.sin(a) + lean[1] * p[:, 1:], np.repeat(p[:, 1:], sides + 1, 1)], -1)
        t = np.gradient(p, axis=0)
        nor = np.stack([t[:, 1:] * np.cos(a), t[:, 1:] * np.sin(a), np.repeat(-t[:, :1], sides + 1, 1)], -1) + [0, 0, 1e-4]
        self.grid(pts + root, "gladkie", np.linspace(.05, .95, sides + 1), np.linspace(.05, .95, len(p)), np.asarray(colors, float), nor)

    def build(self, name, mat):
        me = bpy.data.meshes.new(name)
        v, f = np.vstack(self.v), np.vstack(self.f)
        me.from_pydata(v.tolist(), [], f.tolist())
        me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.vstack(self.uv)[f.ravel()].astype(np.float32).ravel())
        c = np.clip(np.vstack(self.col) * 1.35, 0, 1)                            # liście na atlasie mają jasność ok. 0,7
        me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.c_[c, np.ones(len(c))].ravel())
        me.materials.append(mat)
        me.polygons.foreach_set("use_smooth", [True] * len(f))
        me.normals_split_custom_set_from_vertices(np.vstack(self.nor).tolist())
        return me


# prawdziwe barwy, liniowo
FERN, LADY, HARD = (.085, .150, .030), (.125, .205, .045), (.045, .095, .026)
RUST, STRAW = (.200, .110, .040), (.300, .235, .110)
BERRY, MOSS, NEEDLE = (.075, .135, .030), (.050, .095, .018), (.042, .085, .026)
SORREL, LILY, GRASS = (.120, .210, .040), (.095, .170, .035), (.110, .165, .040)


def _fern(name, mat, seed, cell, color, fronds, length, width, rise=1.25, droop=1.5, old=0.0, young=0):
    p = Plant(seed)
    for i in range(fronds):
        way = i * 2.399 + p.rng.normal(0, .25)
        L = length * p.rng.uniform(.68, 1.08)
        dead = p.rng.random() < old
        c = np.array(RUST if dead else color) * p.rng.uniform(.8, 1.2)
        d = np.array([np.cos(way), np.sin(way), 0]) * .03
        p.strip(d, way, L, width * L / length * (.8 if dead else 1), cell, c, rise=(.55 if dead else rise) + p.rng.normal(0, .12),
                droop=(.8 if dead else droop) * p.rng.uniform(.75, 1.2), steps=6, fold=.3 if not dead else .9, roll=p.rng.normal(0, .22))
    for i in range(young):                                         # zwinięty młody liść stoi prosto w środku
        p.strip([p.rng.normal(0, .02), p.rng.normal(0, .02), 0], p.rng.uniform(0, 6.28), length * .45, width * .3, cell, np.array(color) * 1.3, rise=1.5, droop=.5, steps=4, fold=1.3)
    return p.build(name, mat)


def _grass(name, mat, seed, color, blades, length, width, spread, droop, heads=0, dry=.15, lay=0.0):
    p = Plant(seed)
    for i in range(blades):
        way, r = p.rng.uniform(0, 6.28), spread * np.sqrt(p.rng.random())
        a = p.rng.uniform(0, 6.28)
        c = np.array(STRAW if p.rng.random() < dry else color) * p.rng.uniform(.75, 1.25)
        L = length * p.rng.uniform(.55, 1.1)
        p.blade([np.cos(a) * r, np.sin(a) * r, 0], way * .6 + a * .4 if lay == 0 else p.rng.normal(0, .7), L, width, c,
                rise=p.rng.uniform(1.0, 1.5) - lay, droop=droop * p.rng.uniform(.5, 1.3))
    for i in range(heads):
        a, r = p.rng.uniform(0, 6.28), spread * p.rng.random()
        p.strip([np.cos(a) * r, np.sin(a) * r, 0], a, length * p.rng.uniform(1.5, 1.9), length * .34, "klos", np.array(STRAW) * p.rng.uniform(.8, 1.1),
                rise=1.45, droop=p.rng.uniform(.15, .45), steps=4, fold=.0, roll=p.rng.uniform(0, 3.1), dark=.6)
    return p.build(name, mat)


def _bilberry(name, mat, seed, shoots, height, spread, turn=0.0):
    p = Plant(seed)
    for i in range(shoots):
        a, r = p.rng.uniform(0, 6.28), spread * np.sqrt(p.rng.random())
        h = height * p.rng.uniform(.6, 1.1) * (1 - .35 * r / spread)
        c = np.array(BERRY if p.rng.random() > turn else (.150, .062, .030)) * p.rng.uniform(.75, 1.3)
        p.strip([np.cos(a) * r, np.sin(a) * r, h * .05], a + p.rng.normal(0, .8), h, h * .70, "borowka", c,
                rise=p.rng.uniform(1.0, 1.5), droop=p.rng.uniform(.1, .7), steps=3, fold=.35, roll=p.rng.uniform(-.9, .9), dark=.45)
    return p.build(name, mat)


def _sorrel(name, mat, seed, leaves, spread):
    p = Plant(seed)
    for i in range(leaves):
        a, r = p.rng.uniform(0, 6.28), spread * np.sqrt(p.rng.random())
        size, h = p.rng.uniform(.032, .052), p.rng.uniform(.035, .085) * (1 - .4 * r / spread)
        at = np.array([np.cos(a) * r, np.sin(a) * r, h])
        t, tilt = p.rng.uniform(0, 6.28), p.rng.normal(0, .22, 2)
        e = np.linspace(-1, 1, 3)
        pts = [[at + size * np.array([x * np.cos(t) - y * np.sin(t), x * np.sin(t) + y * np.cos(t), tilt[0] * x + tilt[1] * y - .30 * (x * x + y * y)]) for x in e] for y in e]
        p.grid(pts, "szczawik", [0, .5, 1], [0, .5, 1], np.array(SORREL) * p.rng.uniform(.75, 1.25))
    return p.build(name, mat)


def _lily(name, mat, seed, leaves, spread):
    p = Plant(seed)
    for i in range(leaves):
        a, r = p.rng.uniform(0, 6.28), spread * np.sqrt(p.rng.random())
        h, way = p.rng.uniform(.05, .12), p.rng.uniform(0, 6.28)
        at = np.array([np.cos(a) * r, np.sin(a) * r, 0])
        c = np.array(LILY if p.rng.random() > .12 else STRAW) * p.rng.uniform(.8, 1.2)
        p.blade(at, way, h * 1.15, .005, c * .8, rise=1.5, droop=.2, steps=1, dark=.6)
        p.strip(at + [np.cos(way) * h * .06, np.sin(way) * h * .06, h], way, p.rng.uniform(.06, .10), p.rng.uniform(.05, .07), "konwalijka", c,
                rise=p.rng.uniform(.2, .8), droop=.7, steps=3, fold=.3, dark=.8)
    return p.build(name, mat)


def _haircap(name, mat, seed, stems, spread, height):
    """Kępa płonnika: gęsty jeż sztywnych łodyżek, na środku najwyższy."""
    p = Plant(seed)
    for i in range(stems):
        a, r = i * 2.399, spread * np.sqrt((i + .5) / stems)
        h = height * (1 - .45 * (r / spread) ** 2) * p.rng.uniform(.8, 1.15)
        c = np.array(MOSS) * p.rng.uniform(.75, 1.5) * [1 + .4 * p.rng.random(), 1, 1]
        for t in (0, 1.57):
            p.strip([np.cos(a) * r, np.sin(a) * r, -.005], a + t, h, h * .62, "plonnik", c, rise=1.5 - .5 * r / spread, droop=.1, steps=1, fold=.0, roll=t, dark=.3)
    return p.build(name, mat)


def _spruce(name, mat, seed, height, whorls):
    p = Plant(seed)
    p.blade([0, 0, 0], 0, height * .9, height * .035, (.11, .08, .05), rise=1.55, droop=.05, steps=2, dark=.8)
    p.blade([0, 0, 0], 1.57, height * .9, height * .035, (.11, .08, .05), rise=1.55, droop=.05, steps=2, dark=.8)
    for j in range(whorls):
        u = (j + .6) / whorls
        L = height * (.50 * (1 - u) + .12)
        for i in range(6 if u < .7 else 4):
            way = i * 2 * np.pi / (6 if u < .7 else 4) + j * .7 + p.rng.normal(0, .15)
            p.strip([0, 0, height * (.06 + .84 * u)], way, L * p.rng.uniform(.8, 1.1), L * .34, "swierk", np.array(NEEDLE) * p.rng.uniform(.8, 1.3) * (.8 + .5 * u),
                    rise=.35 + .5 * u, droop=.45, steps=2, fold=.25, roll=p.rng.normal(0, .2), dark=.6)
    p.strip([0, 0, height * .8], 0, height * .26, height * .09, "swierk", np.array(NEEDLE) * 1.5, rise=1.55, droop=0, steps=1, dark=.9)
    p.strip([0, 0, height * .8], 1.57, height * .26, height * .09, "swierk", np.array(NEEDLE) * 1.5, rise=1.55, droop=0, steps=1, dark=.9)
    return p.build(name, mat)


def _rowan(name, mat, seed, height, leaves, color):
    p = Plant(seed)
    p.blade([0, 0, 0], .4, height, height * .022, (.10, .085, .065), rise=1.52, droop=.12, steps=3, dark=.9)
    p.blade([0, 0, 0], 1.97, height, height * .022, (.10, .085, .065), rise=1.52, droop=.0, steps=3, dark=.9)
    for i in range(leaves):
        u = .35 + .62 * i / (leaves - 1)
        L = height * p.rng.uniform(.38, .5)
        p.strip([0, 0, height * u], i * 2.399, L, L * .42, "jarzebina", np.array(color) * p.rng.uniform(.8, 1.25), rise=.9, droop=1.1, steps=4, fold=.25,
                roll=p.rng.normal(0, .2), dark=.75)
    return p.build(name, mat)


def _mushrooms(name, mat, seed, group, cap, stem, radius, height, flat=.55, rim=.75, spots=False):
    p = Plant(seed)
    for i in range(group):
        k = p.rng.uniform(.6, 1.0) if i else 1.0
        a = i * 2.1 + p.rng.uniform(-.4, .4)
        root = np.array([np.cos(a), np.sin(a), 0]) * (0 if i == 0 else radius * p.rng.uniform(1.5, 2.4))
        R, H = radius * k, height * k * p.rng.uniform(.85, 1.1)
        lean, w = p.rng.normal(0, .12, 2), R * .30
        cap, stem = np.array(cap), np.array(stem)
        p.lathe(root, [(w * 1.25, -.01), (w, H * .4), (w * .85, H * .95)], [stem * .45, stem * .9, stem * .6], 7, lean)
        # kapelusz: od spodu ciemny, na brzegu jaśniejszy, na czubku najciemniejszy
        top = [(w * .7, H * .93), (R * .93, H * .86), (R, H * .90), (R * .93, H * .90 + R * flat * .45), (R * .62, H * .90 + R * flat * .85), (R * .01, H * .90 + R * flat)]
        p.lathe(root, top, [stem * .35, stem * .5, cap * 1.15, cap * 1.05, cap * .95, cap * rim], 11, lean, .05)
        if spots:
            for j in range(13):
                u, b = np.sqrt((j + .6) / 14), j * 2.399
                z = H * .90 + R * flat * (1 - u ** 2.6) + .0015
                at = root + [np.cos(b) * R * u * .95 + lean[0] * z, np.sin(b) * R * u * .95 + lean[1] * z, z]
                s = R * p.rng.uniform(.06, .11)
                n = np.array([np.cos(b) * u * .8, np.sin(b) * u * .8, 1.0])
                e1 = np.cross(n, [0, 1, .2])
                e1 /= np.linalg.norm(e1)
                e2 = np.cross(n, e1) / np.linalg.norm(n)
                p.grid([[at - e1 * s - e2 * s * .4, at + e1 * s * .5 - e2 * s], [at - e1 * s * .5 + e2 * s, at + e1 * s + e2 * s * .4]], "gladkie", [.2, .8], [.2, .8],
                       (.62, .58, .48), np.broadcast_to(n, (2, 2, 3)))
    return p.build(name, mat)


def models(mat):
    """{miejsce: [(siatka, udział, najmniejsza i największa skala)]}."""
    F, G = (lambda n, *a, **k: _fern(f"paproc{n:02d}", mat, n, *a, **k)), (lambda n, *a, **k: _grass(f"trawa{n:02d}", mat, n, *a, **k))
    return dict(
        paproc=[
            (F(1, "nerecznica", FERN, 8, .80, .40, young=1), 1.3, .75, 1.35),                # nerecznica szerokolistna
            (F(2, "nerecznica", FERN, 6, .62, .34, rise=1.05, droop=1.2, old=.35), 1.0, .75, 1.3),   # ta sama, część liści już zrudziała
            (F(3, "wietlica", LADY, 9, .90, .24, rise=1.35, droop=1.3, young=2), 1.1, .7, 1.25),     # wietlica: jasna, strzelista
            (F(4, "wietlica", LADY, 5, .55, .16, rise=1.15, droop=1.4), .9, .6, 1.15),         # młoda, kilka liści
        ],
        przyskalna=[
            (F(5, "podrzen", HARD, 11, .34, .062, rise=.75, droop=.95), 1.3, .6, 1.15),       # podrzeń żebrowiec: ciemna, niska rozeta
            (F(6, "nerecznica", FERN, 4, .30, .15, rise=.9, droop=1.2), 1.2, .5, 1.0),        # drobna paprotka w szczelinie
            (_haircap("mech1", mat, 31, 46, .11, .085), 1.6, .7, 1.5),
            (_haircap("mech2", mat, 32, 30, .075, .060), 1.4, .7, 1.5),
        ],
        uschla=[(F(7, "nerecznica", RUST, 6, .62, .30, rise=.7, droop=1.25), 1.0, .6, 1.1)],
        trawa=[
            (G(1, GRASS, 52, .34, .0050, .05, 1.3), 1.5, .6, 1.2),                            # śmiałek: cienkie, przewieszone źdźbła
            (G(2, GRASS, 40, .36, .0055, .05, 1.1, heads=5, dry=.25), 1.0, .6, 1.1),          # ten sam z wiechami
            (G(3, (.095, .150, .045), 26, .26, .0080, .06, .9), 1.1, .6, 1.2),                # kosmatka: szersze, krótsze liście
            (G(4, STRAW, 44, .40, .0050, .06, 1.7, dry=.7, lay=.35), .8, .6, 1.1),            # zeszłoroczna, położona
            (G(5, GRASS, 16, .22, .0050, .09, .9), 1.2, .6, 1.3),                             # rzadka
        ],
        borowka=[
            (_bilberry("borowka1", mat, 41, 34, .36, .24), 1.5, .75, 1.25),
            (_bilberry("borowka2", mat, 42, 22, .29, .19, turn=.06), 1.3, .7, 1.2),
            (_bilberry("borowka3", mat, 43, 26, .32, .26, turn=.22), .5, .7, 1.1),            # liście już czerwienieją
        ],
        cien=[
            (_sorrel("szczawik1", mat, 51, 34, .17), 1.4, .8, 1.4),
            (_sorrel("szczawik2", mat, 52, 20, .12), 1.2, .8, 1.4),
            (_lily("konwalijka1", mat, 53, 17, .17), 1.0, .8, 1.3),
        ],
        siewka=[
            (_spruce("siewka1", mat, 61, .42, 5), 1.0, .5, 1.3),
            (_spruce("siewka2", mat, 62, .22, 3), 1.2, .6, 1.3),
            (_rowan("siewka3", mat, 63, .55, 8, (.105, .165, .040)), .8, .6, 1.3),
            (_rowan("siewka4", mat, 64, .38, 6, (.260, .120, .035)), .5, .6, 1.2),            # jarzębina już w jesiennej barwie
        ],
        grzyb=[
            (_mushrooms("grzyb1", mat, 71, 1, (.125, .060, .025), (.40, .33, .22), .055, .095), 1.0, .7, 1.25),      # borowik
            (_mushrooms("grzyb2", mat, 72, 3, (.170, .080, .030), (.38, .28, .15), .036, .062), 1.2, .7, 1.2),       # podgrzybki
            (_mushrooms("grzyb3", mat, 73, 7, (.230, .135, .060), (.30, .22, .13), .015, .055, flat=.9), 1.1, .8, 1.3),   # drobne, w gromadzie
            (_mushrooms("grzyb4", mat, 74, 2, (.420, .030, .012), (.55, .52, .44), .050, .110, flat=.42, rim=.85, spots=True), .5, .7, 1.1),   # muchomor
        ])


# --- Rozmieszczenie ------------------------------------------------------------------
def _stand(me, places, rng, sink=.012, tilt=.05):
    """Rośliny rosną pionowo, nie prostopadle do stoku."""
    from mathutils import Matrix, Vector
    root = bpy.data.objects.new(f"{me.name}_grupa", None)
    bpy.context.scene.collection.objects.link(root)
    p = np.array(places)
    z = terrain.mesh_z(p[:, 0], p[:, 1])
    for i, (x, y, s) in enumerate(places):
        bx, by = cfg.to_blender(x, y)
        up = Vector((rng.normal(0, tilt), rng.normal(0, tilt), 1)).normalized()
        ob = bpy.data.objects.new(f"{me.name}.{i:04d}", me)
        ob.parent = root
        ob.matrix_local = Matrix.Translation((bx, by, z[i] - sink)) @ up.to_track_quat("Z", "Y").to_matrix().to_4x4() \
            @ Matrix.Rotation(rng.random() * 6.283, 4, "Z") @ Matrix.Diagonal((s, s * rng.uniform(.9, 1.1), s * rng.uniform(.85, 1.15), 1))
        bpy.context.scene.collection.objects.link(ob)


def scatter(f, trees, free):
    """f: dno z floor.shape. trees: [(gatunek, x, y, skala)]. free: metry do skały, ścieżki albo kładki (siatka gruntu 25 cm)."""
    import floor
    rng = np.random.default_rng(909)
    X, Y = floor.X, floor.Y
    P = np.stack([X, Y, np.zeros_like(X)], -1)
    noise = lambda seed, size: noise3(P.reshape(-1, 3) + [0, 0, seed], 1 / size).reshape(X.shape)         # noqa: E731
    near, room = f["near"], free[np.clip((Y * 4).astype(int), 0, 359), np.clip((X * 4).astype(int), 0, 479)]
    dry = f["depth"] < -.012
    edge = (X > .6) & (X < cfg.W - .6) & (Y > .6) & (Y < cfg.H - .6)
    crown = np.zeros_like(near)                                    # cień pod drzewami
    for k, x, y, s in trees:
        crown = np.maximum(crown, np.exp(-((np.hypot(X - x, Y - y) - 1.5 * s) / (1.1 * s)) ** 2))
    forest = edge & dry & (room > .12) & (near > .2)
    trodden = np.clip(1 - 2.5 * f["tracks"], 0, 1)
    # u stóp skał, także w przejściach: wąski pas przy ścianie, gdzie nikt nie stąpa
    foot = (edge & dry & (near > .06)) * np.exp(-((near - .16) / .13) ** 2) * (f["bare"] < .5) * trodden
    patch = lambda seed, size, thr: np.clip((noise(seed, size) - thr) * 5, 0, 1)                            # noqa: E731
    damp = np.exp(-np.maximum(near - .3, 0) / 2.5)                 # przy skałach wilgotniej
    sunny = np.exp(-np.maximum(room, 0) / 1.2)                     # skraj ścieżki i kładki: najwięcej światła
    where = dict(
        paproc=(forest * (room > .35) * (patch(3, 7, .14) * (.35 + damp) + .012), 900, 5, .55),
        uschla=(forest * (room > .35) * patch(3, 7, -.05) * .5, 90, 1, .3),
        przyskalna=(foot * (.25 + patch(8, 4, -.15)) + .10 * forest * f["moss"], 1300, 4, .13),
        trawa=(forest * (.25 + sunny) * (patch(12, 5, .05) + .03), 3400, 8, .30),
        borowka=(forest * (room > .25) * (patch(21, 9, .16) * (.5 + .5 * crown) + .004), 2100, 9, .42),
        cien=(forest * (.2 + crown) * (patch(33, 5, .05) + .02) * (.4 + damp), 1100, 6, .18),
        siewka=(forest * (room > .3) * (1 - .7 * crown) * (.1 + patch(41, 8, .0)), 190, 1, .3),
        grzyb=(forest * (.05 + crown) * (.15 + patch(52, 3, .1)), 260, 2, .12))
    count = {}
    mat = material("rosliny", atlas(), alpha=True)
    for kind, mine in models(mat).items():
        weight, total, group, spread = where[kind]
        w = (weight * 1.0).ravel()
        cells = rng.choice(w.size, total // group, p=w / w.sum())
        parts = np.array([m[1] for m in mine])
        chosen = [[] for _ in mine]
        limit = .05 if kind == "przyskalna" else .12
        for c in cells:
            main = rng.choice(len(mine), p=parts / parts.sum())    # w kępie przeważa jeden gatunek
            for _ in range(group):
                x, y = X.flat[c] + rng.normal(0, spread), Y.flat[c] + rng.normal(0, spread)
                if not (.5 < x < cfg.W - .5 and .5 < y < cfg.H - .5):
                    continue
                at = np.array([x]), np.array([y])
                if sample(near, *at)[0] < limit or sample(f["depth"], *at)[0] > -.008:
                    continue
                if kind != "przyskalna" and free[min(int(y * 4), 359), min(int(x * 4), 479)] < .05:
                    continue
                k = main if rng.random() < .7 else rng.choice(len(mine), p=parts / parts.sum())
                chosen[k].append((x, y, mine[k][2] + (mine[k][3] - mine[k][2]) * rng.random()))
        for (me, *_), places in zip(mine, chosen):
            if places:
                _stand(me, places, rng)
        count[kind] = sum(map(len, chosen))
    print("RUNO:", count, {m.name: len(m.polygons) * 2 for m in bpy.data.meshes if m.materials and m.materials[0] and m.materials[0].name.startswith("rosliny")})
