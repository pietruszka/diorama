"""Modele patyków i szyszek: po kilkanaście różnych brył, żeby wzrok nie trafiał w kółko na tę samą.

Każdy model ma długość około 1 i leży wzdłuż osi X, z ziemią na z = 0; rozmiar daje instancja (debris.py),
a odcień każdej sztuki przeglądarka (web/src/debris.ts). Szyszki i igły mają łuski i igły jako osobne trójkąty.
"""
import bpy
import numpy as np
from common import FAR, MeshBuilder, save_image, to_linear

# prawdziwe barwy (liniowo); faktura jest szara, o średniej jasności GREY_LEVEL
GREY, BROWN, WET = (.160, .145, .113), (.120, .090, .055), (.055, .042, .030)
BREAK = (.40, .29, .17)                                       # świeżo złamane drewno jest jaśniejsze od kory
MOSS = np.array([.075, .11, .022])
GREY_LEVEL = .5
LIFT = 1.5                                                    # przy prawdziwych barwach ginęły na ściółce


def fibres(image):
    """Szara wersja kory: barwę daje model, więc z jednej faktury wychodzi i brzoza, i ruda szyszka."""
    px = np.empty(image.size[0] * image.size[1] * 4, np.float32)
    image.pixels.foreach_get(px)
    grey = px.reshape(image.size[1], image.size[0], 4)[::2, ::2, :3].mean(2)
    light = to_linear(grey)
    light = np.clip(GREY_LEVEL * (light / light.mean()) ** .8, 0, 1)
    return save_image("patyki", np.repeat((np.where(light < .0031308, light * 12.92, 1.055 * light ** (1 / 2.4) - .055))[::-1, :, None], 3, 2))


def take(mb, name, mat, smooth=True):
    mb.col = [np.clip(c * LIFT / GREY_LEVEL, 0, 1) for c in mb.col]
    ob = mb.build(name, mat, smooth=smooth)
    me = ob.data
    bpy.data.objects.remove(ob)
    return me


def tube(mb, points, radii, sides, color, uv_len=.25, ends=(False, False)):
    """Rurka wzdłuż punktów (gałązka, korzeń). ends: końce złamane, zamknięte jasnym, skośnym przełomem."""
    p, n = np.asarray(points, float), len(points)
    d = np.gradient(p, axis=0)
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    side = np.cross(d, [.13, .09, 1.0])
    side /= np.linalg.norm(side, axis=1, keepdims=True)
    up = np.cross(d, side)                                    # ta kolejność, bo inaczej ściany patrzą do środka i widać gałąź na wylot
    a = np.arange(sides) * 2 * np.pi / sides
    v = (p[:, None] + np.asarray(radii)[:, None, None] * (np.cos(a)[None, :, None] * side[:, None] + np.sin(a)[None, :, None] * up[:, None])).reshape(-1, 3)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))] / uv_len
    f, uv = [], []
    for j in range(n - 1):
        for i in range(sides):
            k = (i + 1) % sides
            f.append((j * sides + i, j * sides + k, (j + 1) * sides + k, (j + 1) * sides + i))
            uv += [(i / sides, s[j]), ((i + 1) / sides, s[j]), ((i + 1) / sides, s[j + 1]), (i / sides, s[j + 1])]
    color = np.asarray(color, float)
    mb.add(v, f, uv, color if color.ndim == 1 else np.repeat(color, sides, 0))
    for j, on, way in ((0, ends[0], -1), (n - 1, ends[1], 1)):
        if on:                                                # drzazga: wierzchołek przełomu wystaje z jednej strony
            ring = v[j * sides:(j + 1) * sides]
            tip = ring.mean(0) + d[j] * way * radii[j] * .35 + up[j] * radii[j] * .55
            order = [(i, (i + 1) % sides, sides) if way > 0 else ((i + 1) % sides, i, sides) for i in range(sides)]
            mb.add(np.vstack([ring, tip]), order, np.tile([(0, 0), (.1, 0), (.05, .1)], (sides, 1)), BREAK)


def _axis(rng, n, bend, arch):
    """Oś patyka: łamana w węzłach, arch unosi środek nad ziemię."""
    x = np.linspace(-.5, .5, n) + np.r_[0, rng.uniform(-.25, .25, n - 2) / n, 0]
    y = np.cumsum(rng.normal(0, bend, n))
    y -= np.interp(x, [x[0], x[-1]], [y[0], y[-1]])
    z = arch * (1 - (2 * x) ** 2) + np.r_[0, rng.uniform(0, .018, n - 2), .01]
    return np.c_[x, y, z]


def _shoot(mb, root, way, length, r, color, rng, sides=3, droop=.0):
    """Boczny pęd: wychodzi pod kątem i lekko się wygina do przodu. Koniec leży blisko ziemi."""
    d = np.array([np.cos(way), np.sin(way), 0])
    mid = root + d * length * .5 + [length * .05, 0, rng.uniform(.0, .07) * length]
    end = root + d * length + [length * .18, 0, 0]
    end[2] = max(.008, root[2] + rng.uniform(-.02, .05) - droop)
    tube(mb, [root, mid, end], [r, r * .68, r * .15], sides, color)


def _twig(name, mat, seed, r=.018, n=6, bend=.03, arch=.0, shoots=0, length=(.12, .3), broken=(True, False), color=BROWN,
          tip=.15, moss=0.0, bands=False, comb=False):
    rng = np.random.default_rng(seed)
    r *= 1.45                                                 # cieńsze na ekranie byłyby kreską na jeden piksel
    p = _axis(rng, n, bend, arch)
    t = np.linspace(0, 1, n)
    radii = r * (1 - (1 - tip) * t ** 1.4) * rng.uniform(.9, 1.12, n)
    p[:, 2] += radii * .8
    col = np.tile(np.array(color, float), (n, 1)) * rng.uniform(.82, 1.15, (n, 1))
    if bands:
        col[::2] *= .35
    if moss:
        m = np.clip(moss + rng.uniform(-.55, .3, (n, 1)), 0, 1)       # kępami, miejscami widać korę
        col = col * (1 - m) + MOSS * m * rng.uniform(.5, 1.0, (n, 1))
    mb = MeshBuilder()
    tube(mb, p, radii, 5 if r > .024 else 4, col, ends=broken)
    for k in range(shoots):
        at = (.16 + .72 * (k + rng.uniform(.2, .8)) / shoots) if not comb else .1 + .82 * (k // 2 + .5) / ((shoots + 1) // 2)
        root = np.array([np.interp(at, t, p[:, c]) for c in range(3)])
        s = (-1) ** k
        taper = 1 - .6 * at if comb else 1
        _shoot(mb, root, s * rng.uniform(.6, 1.15), rng.uniform(*length) * taper, np.interp(at, t, radii) * .6,
               np.array(color) * (.9 if not moss else .8), rng)
    return take(mb, name, mat)


def _needle(mb, root, d, length, width, color):
    """Jedna igła: wąski trójkąt zwrócony ku górze. Spodu nie widać, bo leży na ziemi."""
    side = np.cross([0, 0, 1.0], d)
    side *= width / 2 / np.linalg.norm(side)
    mb.add([root + side, root - side, root + np.asarray(d) * length], [(0, 1, 2)], [(0, 0), (.02, 0), (.01, .1)], color)


def _sprig(name, mat, seed, green, bald):
    """Odłamana końcówka świerka: pędy obrośnięte krótkimi igłami. bald: jaka część igieł już opadła."""
    rng = np.random.default_rng(seed)
    mb = MeshBuilder()
    main = _axis(rng, 5, .025, .02) + [0, 0, .015]
    shoots = [(main, .011)]
    for k, at in enumerate((.25, .42, .58, .74)):
        root = np.array([np.interp(at, np.linspace(0, 1, 5), main[:, c]) for c in range(3)])
        a, L = (-1) ** k * rng.uniform(.65, .9), (.42 - .32 * at) * rng.uniform(.85, 1.15)
        u = np.linspace(0, 1, 3)[:, None]
        shoots.append((root + u * [np.cos(a) * L, np.sin(a) * L, 0] + u * u * [.05, 0, 0], .007))
    for p, r in shoots:
        n = len(p)
        tube(mb, p, r * np.linspace(1, .3, n), 3, BROWN)
        L = np.linalg.norm(p[-1] - p[0])
        for u in np.arange(.05 if r < .01 else .2, 1.0, .030 / L):
            for s in (-1, 1):
                if rng.random() < bald:
                    continue
                at = np.array([np.interp(u, np.linspace(0, 1, n), p[:, c]) for c in range(3)])
                way = np.arctan2(*(p[-1] - p[0])[[1, 0]]) + s * rng.uniform(.6, 1.1)
                d = np.array([np.cos(way), np.sin(way), rng.uniform(.0, .55)])
                _needle(mb, at, d, rng.uniform(.045, .07), .012, np.array(green) * rng.uniform(.7, 1.3))
    return take(mb, name, mat)


def _pine_needles(name, mat, seed, color):
    """Zeschły pęd sosny: pęczek długich igieł na krótkim kawałku gałązki, obok kilka luźnych par."""
    rng = np.random.default_rng(seed)
    mb = MeshBuilder()
    tube(mb, _axis(rng, 3, .02, 0) * [.5, 1, 1] + [-.25, 0, .02], [.020, .018, .012], 4, GREY, ends=(True, False))
    for k in range(34):
        u = rng.uniform(-.28, .02)
        way = rng.normal(0, .55) + (rng.random() < .15) * 2.6
        _needle(mb, np.array([u, 0, .03]), np.array([np.cos(way), np.sin(way), rng.uniform(-.03, .35)]), rng.uniform(.28, .5), .011,
                np.array(color) * rng.uniform(.65, 1.25))
    for k in range(6):
        root, way = np.array([rng.uniform(-.4, .5), rng.uniform(-.35, .35), .012]), rng.uniform(0, 6.28)
        for s in (-.09, .09):
            _needle(mb, root, np.array([np.cos(way + s), np.sin(way + s), .02]), rng.uniform(.25, .4), .010, color)
    return take(mb, name, mat)


def _bark(name, mat, seed, color, curl):
    """Płat kory: nierówna, wygięta płytka; zewnętrzna strona spękana, brzeg jaśniejszy."""
    rng = np.random.default_rng(seed)
    nx, ny = 6, 4
    x, y = np.meshgrid(np.linspace(-.5, .5, nx), np.linspace(-1, 1, ny), indexing="ij")
    half = (rng.uniform(.13, .19) + .09 * rng.random(nx))[:, None] * np.r_[rng.uniform(.3, .8), np.ones(nx - 2), rng.uniform(.3, .8)][:, None]
    px = x + (rng.normal(0, .045, (nx, ny)) * (np.abs(x) > .45))
    top = np.stack([px, y * half, curl * (1 - y ** 2) + .035 + rng.uniform(0, .022, (nx, ny))], -1).reshape(-1, 3)
    low = top - [0, 0, .032]
    q = [(i * ny + j, (i + 1) * ny + j, (i + 1) * ny + j + 1, i * ny + j + 1) for i in range(nx - 1) for j in range(ny - 1)]
    uv = [(top[i, 0], top[i, 1]) for f in q for i in f]
    rim = [i * ny for i in range(nx)] + [(nx - 1) * ny + j for j in range(1, ny)] + [i * ny + ny - 1 for i in range(nx - 2, -1, -1)] \
        + [j for j in range(ny - 2, 0, -1)]
    m, mb = len(rim), MeshBuilder()
    mb.add(top, q, uv, np.array(color) * rng.uniform(.7, 1.2, (len(top), 1)))
    mb.add(np.vstack([top[rim], low[rim]]), [(i, i + m, (i + 1) % m + m, (i + 1) % m) for i in range(m)], None, np.array(BROWN) * 1.3)
    return take(mb, name, mat, smooth=False)


def _cone(name, mat, seed, width, scales, opening, color, tip, shape=.9, size=1.0, bend=0.0, start=0.0, eaten=0.0, ragged=.1, far=False):
    """Szyszka z osobnych łusek ułożonych w spiralę (kąt 137,5 stopnia), leży na boku.

    opening: 0 zamknięta, 1 otwarta szeroko. shape: gdzie jest najgrubsza (mniej = bliżej szypułki). eaten: od czubka
    zjedzona przez wiewiórkę, zostaje trzpień z resztkami łusek. start: od tego miejsca jest odłamana.
    """
    if not far:
        FAR[name] = _cone(name + "_daleko", mat, seed, width, scales, opening, color, tip, shape, size, bend, start, eaten, ragged, True)
    rng = np.random.default_rng(seed)
    mb = MeshBuilder()

    def body(t):
        """Promień wrzeciona w miejscu t (0 = szypułka, 1 = czubek)."""
        return width * np.sin(np.pi * np.clip(t, .02, .985) ** shape) ** .62
    core_w = .62 - .34 * opening
    lift = width * (.62 + .30 * opening)
    t = np.linspace(start, 1, 6)
    axis = lambda u: np.stack([np.asarray(u) - .5, bend * (1 - (2 * np.asarray(u) - 1) ** 2), np.full(np.shape(u), lift)], -1)   # noqa: E731
    if far:                                                   # z daleka: zamknięte wrzeciono w jasne i ciemne pierścienie, bez osobnych łusek
        t = np.linspace(start, 1, 8)
        light = np.arange(8) % 2 == 1
        r = body(t) * (.90 + .10 * opening) * np.where(light, 1.08, .88) * np.where(t > 1 - eaten, .45, 1)
        tube(mb, axis(t), np.maximum(r, .012), 6, np.where(light[:, None], np.array(color) * .6 + np.array(tip) * .3, np.array(color) * .55), ends=(start > 0, False))
        mb.col[0] = mb.col[0] * (.25 + .85 * np.clip(mb.v[0][[i for q in mb.f[:42] for i in q], 2:] / (1.5 * lift), 0, 1))
        return take(mb, name, mat)
    gone = np.where(t > 1 - eaten, .45, 1)
    tube(mb, axis(t), np.maximum(body(t) * core_w * gone, .012), 6, np.array(color) * (.45 if not eaten else np.linspace(.5, 1.0, 6)[:, None]), ends=(start > 0, False))
    golden = np.pi * (3 - np.sqrt(5))
    for i in range(scales):
        u = start + (1 - start) * (i + .5) / scales * .97
        a = i * golden
        out = np.array([0, np.cos(a), np.sin(a)])
        if out[2] < -.62 or rng.random() < ragged or (u > 1 - eaten and rng.random() < .78):
            continue                                          # łuski od spodu siedzą w ziemi
        r, c = body(u), axis(u)
        side = np.cross([1.0, 0, 0], out)
        length = size * .17 * (.55 + .45 * np.sin(np.pi * u)) * rng.uniform(.88, 1.12)
        wide = length * rng.uniform(.50, .62)
        o = opening * rng.uniform(.75, 1.2)
        way = np.array([np.cos(.25 + 1.0 * o), 0, 0]) + out * np.sin(.25 + 1.0 * o)        # do czubka i na zewnątrz
        base = c + out * r * core_w * .9 - way * length * .1
        nose = base + way * length
        ridge = np.cross(side, way)                           # grzbiet łuski patrzy na zewnątrz
        ridge *= np.sign(ridge @ (out - way * .3)) or 1
        mid = base + way * length * .62
        v = np.array([base, mid + side * wide, nose, mid - side * wide, mid + ridge * length * .13])
        v[:, 2] = np.maximum(v[:, 2], .0)
        f = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
        if np.cross(v[1] - v[0], v[4] - v[0]) @ ridge < 0:
            f = [q[::-1] for q in f]
        if opening > .35:
            f += [(0, 3, 2), (0, 2, 1)] if f[0] == (0, 1, 4) else [(0, 2, 3), (0, 1, 2)]           # spód otwartej łuski
        shade = rng.uniform(.8, 1.2)
        col = np.array([np.array(color) * .35, np.array(color) * .9, np.array(tip), np.array(color) * .9, np.array(color) * 1.1]) * shade
        col = col * (.25 + .85 * np.clip(v[:, 2:] / (1.5 * lift), 0, 1))       # od spodu ciemno: cień styku z ziemią
        mb.add(v, f, [(v[k, 0] * .6, a + k * .03) for q in f for k in q], col)
    if start == 0:
        tube(mb, [axis(0.0) + [-.07, .015, .01], axis(0.03)], [.016, .022], 4, GREY)
    return take(mb, name, mat, smooth=False)


def twigs(mat):
    """(model, udział, najmniejszy i największy rozmiar w metrach, gdzie): las = wszędzie pod drzewami, reszta przy swoim drzewie."""
    T = lambda i, *a, **k: _twig(f"patyk{i:02d}", mat, *a, **k)                     # noqa: E731
    dry, old = (.165, .145, .108), (.090, .081, .060)
    return [
        (T(1, 1, r=.014, bend=.02, shoots=1), 1.3, .25, .8, "las"),                                        # prosty, cienki
        (T(2, 2, r=.018, n=8, bend=.055, shoots=1, color=GREY), 1.2, .35, 1.0, "las"),                     # powykręcany
        (T(3, 3, r=.017, shoots=1, length=(.45, .55), color=WET), 1.0, .3, .9, "las"),                     # rozwidlony
        (T(4, 4, r=.014, n=7, bend=.03, shoots=5, color=BROWN), 1.1, .5, 1.3, "las"),                      # gałąź z bocznymi pędami
        (T(5, 5, r=.012, n=5, bend=.015, shoots=14, length=(.16, .3), comb=True, color=dry), 1.0, .45, 1.1, "swierk"),   # goła gałązka świerka
        (T(6, 6, r=.045, n=5, bend=.018, tip=.8, broken=(True, True), color=old), .7, .35, 1.1, "las"),    # gruby, złamany z obu stron
        (T(7, 7, r=.016, n=8, bend=.02, arch=.085, shoots=2, color=GREY), .7, .5, 1.1, "las"),             # wygięty w łuk
        (T(8, 8, r=.040, n=4, bend=.03, tip=.85, broken=(True, True), color=BROWN), 1.3, .16, .36, "las"), # krótki ułamek
        (T(9, 9, r=.017, n=9, bend=.02, shoots=2, color=(.48, .46, .41), bands=True), .8, .3, .9, "lisciaste"),         # brzoza
        (T(10, 10, r=.034, n=9, bend=.03, tip=.6, shoots=1, broken=(True, True), color=old, moss=.7), .7, .4, 1.1, "las"),   # omszały
        (T(11, 11, r=.030, n=7, bend=.05, tip=.45, shoots=3, length=(.05, .1), broken=(True, True), color=dry), .7, .4, 1.2, "sosna"),  # suchy, z sękami
        (_sprig("patyk12", mat, 12, (.038, .068, .020), .10), .8, .4, .7, "swierk"),                         # świeżo strącona końcówka świerka
        (_sprig("patyk13", mat, 13, (.18, .100, .040), .45), .9, .4, .7, "swierk"),                         # ta sama po zimie: ruda, przerzedzona
        (_pine_needles("patyk14", mat, 14, (.22, .135, .055)), 1.2, .2, .34, "sosna"),
        (_bark("patyk15", mat, 15, (.155, .100, .060), .05), 1.0, .08, .26, "sosna"),
        (_bark("patyk16", mat, 16, GREY, .11), .8, .10, .35, "las"),
    ]


def cones(mat):
    """Świerk ma szyszki długie, sosna krótkie i jajowate. Trochę większe od prawdziwych (9-16 cm i 4-8 cm), bo z wysokości oczu byłyby kropkami."""
    C = lambda i, *a, **k: _cone(f"szyszka{i:02d}", mat, *a, **k)                   # noqa: E731
    fresh, rust, grey = (.175, .112, .055), (.118, .076, .040), (.115, .100, .076)
    pale = (.28, .20, .11)
    return [
        (C(1, 1, .125, 62, .02, fresh, pale, ragged=0), 1.0, 0.15, 0.22, "swierk"),  # zamknięta
        (C(2, 2, .120, 54, .50, rust, pale), 1.3, 0.15, 0.23, "swierk"),  # rozchylona
        (C(3, 3, .115, 56, .42, grey, GREY, bend=.06, ragged=.2), 1.0, 0.13, 0.22, "swierk"),  # stara, szara, wygięta
        (C(4, 4, .120, 56, .30, rust, pale, bend=-.05), 1.0, 0.16, 0.23, "swierk"),  
        (C(5, 5, .115, 58, .45, fresh, pale, eaten=.72), .9, 0.13, 0.20, "swierk"),  # obgryziona przez wiewiórkę
        (C(6, 6, .125, 46, .45, rust, BREAK, start=.45, ragged=.15), .5, 0.17, 0.25, "swierk"),  # odłamana połowa
        (C(7, 7, .270, 30, .02, (.13, .095, .06), (.21, .16, .11), shape=.62, size=1.5, ragged=0), .8, 0.07, 0.11, "sosna"),  # zamknięta
        (C(8, 8, .225, 40, .62, rust, pale, shape=.62, size=1.9), 1.4, 0.08, 0.14, "sosna"),  # szeroko otwarta
        (C(9, 9, .215, 40, .55, grey, GREY, shape=.60, size=1.9, ragged=.12), 1.1, 0.08, 0.13, "sosna"),  # stara, wyszczerbiona
        (C(10, 10, .240, 32, .50, fresh, pale, shape=.66, size=1.7, bend=.05), 1.0, 0.08, 0.13, "sosna"),  
    ]
