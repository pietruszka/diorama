"""Skały o przekroju z Błędnych Skał: stopa, wąska szyja, ciało w bruzdach i wystająca czapa.

Budowa z "pierścieni": obrys bloku powtarzamy od gruntu w górę, za każdym razem cofnięty o tyle,
ile każe PROFIL, potem zmniejszamy go ku środkowi (wierzch) i łączymy sąsiednie pierścienie
czworokątami. Obrys z rocks_data.py to krawędź czapy, więc kładka ma nad sobą wolne miejsce.
"""
import numpy as np
import bpy
import config as cfg
from common import noise3, sample, smoothstep, polyline_distance, to_linear, blur
from rocks_data import ROCKS
import terrain
import textures

SMOOTH_H = blur(terrain.HEIGHT, 1.5)
DECK_GAP = cfg.DECK_WIDTH / 2 + 0.42   # tyle miejsca od osi kładki zostawiamy skałom


def _order(pts):
    c = pts.mean(0)
    return pts[np.argsort(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0]))]


def outline(pts, step=0.52):
    """Obrys: 2 x ścięcie narożników (Chaikin), równe odstępy, lekka nieregularność."""
    p = _order(np.array(pts, float))
    for _ in range(2):
        q = np.roll(p, -1, 0)
        p = np.stack([p * .87 + q * .13, p * .13 + q * .87], 1).reshape(-1, 2)
    closed = np.vstack([p, p[:1]])
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(closed, axis=0).T))]
    n = int(np.clip(s[-1] / step, 14, 72))
    t = np.linspace(0, s[-1], n, endpoint=False)
    p = np.stack([np.interp(t, s, closed[:, 0]), np.interp(t, s, closed[:, 1])], 1)
    c = p.mean(0)
    d = p - c
    r = np.linalg.norm(d, axis=1, keepdims=True)
    wob = noise3(np.c_[p, np.zeros(n)], 0.7)[:, None] * 0.20
    p = c + d / r * (r + wob + 0.10)
    # odsuń od kładki i platform
    for line, gap in KEEP_CLEAR:
        for _ in range(3):
            dist, seg, tt = polyline_distance(p[:, 0], p[:, 1], line)
            a, b = np.array(line)[seg], np.array(line)[seg + 1]
            near = a + (b - a) * tt[:, None]
            away = c - near              # zawsze w stronę środka bloku
            away /= np.linalg.norm(away, axis=1, keepdims=True)
            p += away * np.clip(gap - dist, 0, None)[:, None]
    return p


LANDMARKS = (6, 61)        # numery bloków, które stają się skalnymi grzybami (jak Kurza Stopka)
KEEP_CLEAR = []       # [(łamana, odstęp)], ustawia scene.py po zaplanowaniu kładki


# Cofnięcie ściany względem krawędzi czapy, w metrach, dla ściany o wysokości 6 m.
# Wartości z opracowania przekroju Błędnych Skał (szacunki ze zdjęć).
PROFIL_T = [0.00, 0.10, 0.22, 0.33, 0.50, 0.655]
PROFIL_D = [0.50, 0.65, 1.15, 1.40, 1.00, 0.65]
HEADROOM = 2.1        # do tej wysokości nad ziemią kolizja uwzględnia każdy występ
# Granice ławic na stałych wysokościach w całej dioramie: sąsiednie ściany mają bruzdy na podobnym poziomie
_rng = np.random.default_rng(21)
BEDS = np.cumsum(_rng.uniform(.26, .62, 26))
BED_DEPTH = _rng.uniform(.12, .28, 26)


def srgb(hex_):
    return to_linear([int(hex_[i:i + 2], 16) / 255 for i in (0, 2, 4)])


DRY, SHADE, BUFF, SKIN = srgb("D8D0C2"), srgb("9C9586"), srgb("9A886D"), srgb("45413A")
OCHRE, WET, ALGAE = srgb("8A5F38"), srgb("35372D"), srgb("56633F")
MOSS, MOSS_DARK, CRUST = srgb("5F7030"), srgb("3A4020"), srgb("AEB8A6")


def ring_plan(wall, base, full, rng):
    """Lista pierścieni ściany: (t, cofnięcie w m, głębokość bruzdy, nr ławicy, zacienienie 0..1)."""
    if not full:             # mały głaz: zwykła, zaokrąglona bryła
        return [(t, d, 0, 0, a) for t, d, a in
                ((0, .20, .55), (.15, .16, .7), (.35, .22, .8), (.60, .06, .95), (.82, 0, 1), (1, .05, 1))]
    prof = lambda t: float(np.interp(t, PROFIL_T, PROFIL_D))     # noqa: E731
    plan = [(0, prof(0), 0, 0, .50), (.05, prof(.05), 0, 0, .62), (.10, prof(.10), 0, 0, .75), (.17, prof(.17), 0, 0, .7)]
    levels = [(i, (z - base) / wall) for i, z in enumerate(BEDS) if .23 < (z - base) / wall < .62]
    for j, (i, t) in enumerate(levels):
        up = levels[j + 1][1] if j + 1 < len(levels) else .655
        plan += [(t - .09 / wall, prof(t), .4 * BED_DEPTH[i], i, .55),        # łagodne ramię pod bruzdą
                 (t, prof(t), BED_DEPTH[i], i, .14),                          # dno bruzdy
                 (t + .05 / wall, prof(t) - .02, 0, i, .72),                  # ostra krawędź nad nią
                 ((t + up) / 2, prof((t + up) / 2) - .06, 0, i, .95)]         # brzuch "poduszki"
    slot = prof(.655) + rng.uniform(.2, .45)
    plan += [(.655, prof(.655), 0, 0, .55), (.675, slot, 0, 0, .12), (.700, slot * .92, 0, 0, .12),
             (.725, .22, 0, 0, .40), (.755, .02, 0, 0, .80), (.82, 0, 0, 0, 1)]
    if rng.random() < .55:                                                    # bruzda w czapie
        plan += [(.862, .02, 0, 0, .95), (.875, .10, 0, 0, .45), (.890, .02, 0, 0, .95)]
    return plan + [(1, .06, 0, 0, 1)]


def build(top_mat, wall_mat, photo_rgb):
    """Zwraca listę opisów skał (obrys, wysokość) i tworzy obiekt z materiałem ścian i wierzchów."""
    V, F, UV0, UV1, COL, MAT, info = [], [], [], [], [], [], []
    base_index = 0
    photo_small = blur(photo_rgb[::4, ::4], 2)
    outlines = [outline(p) for p in ROCKS]
    deck_line = [(line, gap) for line, gap in KEEP_CLEAR]
    for k, o in enumerate(outlines):
        rng = np.random.default_rng(500 + k)
        n = len(o)
        c = o.mean(0)
        r = np.linalg.norm(o - c, axis=1)
        size = r.mean()
        ray = (o - c) / r[:, None]
        tan = np.roll(o, -1, 0) - np.roll(o, 1, 0)
        tan /= np.linalg.norm(tan, axis=1, keepdims=True)
        # cofamy w stronę środka; dzielenie przez cosinus daje równą głębokość także na długich bokach
        slant = 1 / np.clip(np.abs(ray[:, 0] * tan[:, 1] - ray[:, 1] * tan[:, 0]), .6, 1)
        # wysokość: z mapy w obrębie bloku; wierzch jest prawie płaski, lekko pochylony jak mapa
        inner = np.vstack([c + (o - c) * s for s in (0, .3, .6, .85)])
        h = sample(SMOOTH_H, inner[:, 0], inner[:, 1])
        peak = np.percentile(h, 88)
        ground = terrain.ground_z(o[:, 0], o[:, 1])
        peak = min(max(peak, ground.mean() + min(0.55 * size + 0.5, 2.6)), 10.0)
        wall = peak - ground.mean()
        shoulder = min(0.45, 0.22 * wall, 0.28 * size)     # promień zaokrąglenia krawędzi

        full = size > 1.15 and wall > 1.9
        amp = np.clip(wall / 6, .4, 1.2) * rng.uniform(.8, 1.2) if full else np.clip(size, .3, 1)
        limit = .42                                         # szyja zostawia co najmniej 58% promienia
        if full and rng.random() < .12 and k != cfg.MOSSY_ROCK:
            amp *= .35                                      # niektóre bloki zostają zwykłymi głazami
        if k in LANDMARKS:
            amp, limit = amp * 1.5, .62                     # skalny grzyb na cienkiej nodze
        # czapa może się wysunąć ku sąsiadowi, ale nigdy nad kładkę ani dalej niż do połowy przejścia
        reach = np.full(n, .5 if full and wall > 3.5 else 0.0)
        for m, q in enumerate(outlines):
            if m != k and np.hypot(*(q.mean(0) - c)) < 16:
                d = polyline_distance(o[:, 0], o[:, 1], [tuple(p) for p in np.vstack([q, q[:1]])])[0]
                reach = np.minimum(reach, np.clip(d / 2 - .12, 0, None))
        for line, gap in deck_line:
            d = polyline_distance(o[:, 0], o[:, 1], line)[0]
            reach = np.minimum(reach, np.clip(d - gap - .6, 0, None))

        def top_z(q):
            z = 0.30 * np.minimum(sample(SMOOTH_H, q[:, 0], q[:, 1]), peak) + 0.70 * peak
            z = np.maximum(z, peak - 0.18 * wall)
            # odłupane płyty: szum zaokrąglony do kilku poziomów tworzy ostre uskoki
            slab = noise3(np.c_[q, np.full(len(q), k * 3.0)], 0.38) * 2.2
            slab = np.floor(slab) + smoothstep(.35, .65, slab % 1)
            rough = 0.17 * slab + 0.10 * noise3(np.c_[q, np.full(len(q), k)], 0.9)
            return np.minimum(z + rough * min(1, size / 2.2), 10.0)

        plan = ring_plan(wall, ground.mean(), full, rng)
        nw = len(plan) - 1
        edge_z = top_z(o) - shoulder
        wave = .13 * noise3(np.c_[o * [1, 1], np.full(n, 3.0)], .35) + .05 * noise3(np.c_[o, np.full(n, 8.0)], 1.1)
        rings, shade = [], []
        for t, back, groove, bed, dark in plan:
            z = ground * (1 - t) + edge_z * t + wave * np.sin(np.pi * t) * min(1, wall / 4)
            if t == 0:
                z = z - .5
            q3 = np.c_[o, z]
            # bruzda zanika i wraca wzdłuż ściany
            alive = smoothstep(-.45, .25, noise3(np.c_[o, np.full(n, bed * 5.0 + 2)], .40)) if groove else 0
            d = back * amp + groove * alive * min(1, wall / 4)
            d = d - reach * smoothstep(.70, .76, t)
            d = d + (.10 * noise3(q3 + k * 7, .45) + .05 * noise3(q3, 1.3)) * min(1, size) + .04
            d = np.minimum(d * slant, limit * r)
            rings.append(np.c_[o - ray * d[:, None], z])
            shade.append(1 - (1 - dark) * (alive if groove else 1))
        lip = rings[-1][:, :2]
        for a in (35, 65, 90):                             # zaokrąglona krawędź
            a = np.radians(a)
            q = lip - ray * shoulder * (1 - np.cos(a))
            rings.append(np.c_[q, edge_z + (top_z(q) - edge_z) * np.sin(a)])
        q0 = rings[-1][:, :2]
        for s in ((.78, .52, .25) if size > 1.3 else (.5,)):
            q = c + (q0 - c) * s
            rings.append(np.c_[q, top_z(q)])
        m = len(rings)
        P = np.vstack(rings + [np.c_[c[None], top_z(c[None])]])

        # UV ścian: po obwodzie i po długości przekroju (nie po wysokości, bo spód czapy by się rozciągnął)
        per = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([o, o[:1]]), axis=0).T))]
        U = per / per[-1] * max(1, round(per[-1] / 3))
        R = np.array(rings)
        along = np.vstack([np.zeros(n), np.cumsum(np.linalg.norm(np.diff(R, axis=0), axis=2), 0)]).ravel() / 3
        faces, uv0, uv1, mats = [], [], [], []
        for j in range(m - 1):
            is_top = j >= nw + 1
            for i in range(n):
                i2 = (i + 1) % n
                # na mapie y rośnie w dół, więc po odwróceniu osi ta kolejność patrzy na zewnątrz
                f = (j * n + i2, j * n + i, (j + 1) * n + i, (j + 1) * n + i2)
                faces.append(f)
                mats.append(1 if is_top else 0)
                if is_top:
                    uv0 += [(P[v, 0] / 3, -P[v, 1] / 3) for v in f]
                else:
                    for v, u in zip(f, (U[i + 1], U[i], U[i], U[i + 1])):
                        uv0.append((u + k * .37, along[v]))
        for i in range(n):
            f = ((m - 1) * n + (i + 1) % n, (m - 1) * n + i, m * n)
            faces.append(f)
            mats.append(1)
            uv0 += [(P[v, 0] / 3, -P[v, 1] / 3) for v in f]
        # zdjęcie lekko ściągnięte do środka bloku, żeby ciemny cień szczeliny nie wszedł na krawędź
        S = c + (P[:, :2] - c) * .86
        uv1 = [(S[v, 0] / cfg.W, 1 - S[v, 1] / cfg.H) for f in faces for v in f]

        col = np.ones((len(P), 3))
        for j in range(nw + 3):
            col[j * n:(j + 1) * n] = paint(rings[j], plan[j] if j <= nw else (1.05, 0, 0, 0, 1),
                                           shade[j] if j <= nw else 1.0, ground, wall, k, full)
        # zaokrąglona krawędź przechodzi płynnie w kolory zdjęcia, żeby nie było widać szwu
        for j, a in ((nw, .15), (nw + 1, .55), (nw + 2, .9)):
            q = c + (rings[j][:, :2] - c) * .86
            top = to_linear(sample(photo_small, q[:, 0], q[:, 1]))
            col[j * n:(j + 1) * n] = col[j * n:(j + 1) * n] * (1 - a) + top * a
        bx, by = cfg.to_blender(P[:, 0], P[:, 1])
        V.append(np.c_[bx, by, P[:, 2]])
        F += [tuple(v + base_index for v in f) for f in faces]
        UV0 += uv0
        UV1 += uv1
        MAT += mats
        COL.append(np.clip(col / to_linear(textures.SANDSTONE_MEAN), 0, 1))
        base_index += len(P)
        # foot: najdalszy występ w zasięgu idącej osoby. Z tego robimy kolizję i brzeg błota.
        reach_r = np.linalg.norm(R[:nw + 1, :, :2] - c, axis=2)
        low = R[:nw + 1, :, 2] < ground + HEADROOM
        foot = c + ray * np.where(low, reach_r, 0).max(0)[:, None]
        info.append(dict(outline=o, foot=foot, center=c, peak=float(peak), radius=float(r.max()),
                         ground=float(ground.min())))

    V, COL = np.vstack(V), np.vstack(COL)
    MAT = np.array(MAT)
    me = bpy.data.meshes.new("skaly")
    me.from_pydata(V.tolist(), [], F)
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.array(UV0).ravel())
    me.uv_layers.new(name="Zdjecie").data.foreach_set("uv", np.array(UV1).ravel())
    me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set(
        "color", np.hstack([COL, np.ones((len(COL), 1))]).ravel())
    me.materials.append(wall_mat)
    me.materials.append(top_mat)
    me.polygons.foreach_set("material_index", MAT)
    me.polygons.foreach_set("use_smooth", [True] * len(MAT))
    ob = bpy.data.objects.new("skaly", me)
    bpy.context.scene.collection.objects.link(ob)
    return info


def paint(q, ring, shade, ground, wall, k, full):
    """Barwa jednego pierścienia: szary kamień, a na nim osobno glony, mech, wilgoć i zacieki."""
    t = ring[0]
    up = q[:, 2] - ground                                   # metry nad ziemią
    xy = np.c_[q[:, :2], np.full(len(q), k * 1.7)]
    n1, n2, n3 = noise3(q + 5, .55), noise3(q + 40, 1.1), noise3(xy, 1.6)

    def over(c, tint, a):
        a = np.clip(a, 0, 1)[:, None]
        return c * (1 - a) + tint * a
    c = np.tile(SHADE * (1 - .4 * smoothstep(.8, 1.0, t)) + DRY * .4 * smoothstep(.8, 1.0, t), (len(q), 1))
    c = c * (1 + .16 * noise3(np.array([[ring[3] * 9.1, k * .3, 0]]), 1.0) + .14 * n1)[:, None]   # odcień ławicy
    c = over(c, SKIN, smoothstep(.15, .60, n1) * .55)
    c = over(c, OCHRE, smoothstep(.50, .80, n2) * .45)
    if full:
        c = over(c, BUFF, np.full(len(q), .7 * (.66 < t < .74)))                                  # sucho pod czapą
        c = over(c, CRUST, smoothstep(.35, .65, n3) * .5 * (.74 < t < 1))                         # pionowe zacieki
    # glony: cienki nalot na dole, z poszarpaną górną granicą
    top = min(1.7, .33 * wall) + .7 * n3 + .4 * n2
    c = over(c, ALGAE, (1 - smoothstep(top - .4, top + .7, up)) * (.72 + .25 * n1))
    if full and ring[4] > .9 and .3 < t < .64:                # ramiona poduszek
        c = over(c, ALGAE, smoothstep(.1, .5, n2) * .3)
    wet = min(.45, .12 * wall) + .25 * n3
    c = over(c, WET, (1 - smoothstep(wet, wet + .7, up)) * .9)
    # mech: tylko tam, gdzie ma na czym usiąść (rant wierzchu, brzeg stopy)
    if t > .98:
        c = over(c, MOSS, smoothstep(.12, .38, n1 * .6 + n2 * .6) * .9)
    elif t <= .11:
        c = over(c, MOSS_DARK * 1.3, smoothstep(.15, .4, n2) * .8)
    if k == cfg.MOSSY_ROCK:
        c = over(c, MOSS, smoothstep(-.1, .3, noise3(q + 5, .9)) * .8)
    return c * np.reshape(shade, (-1, 1))


def distance_fn(info, key="outline"):
    """Odległość do najbliższej skały (0 wewnątrz). key: "outline" = krawędź czapy, "foot" = przy ziemi."""
    def f(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        best = np.full(x.shape, 1e9)
        for r in info:
            m = np.hypot(x - r["center"][0], y - r["center"][1]) < r["radius"] + 4
            if not m.any():
                continue
            o = np.vstack([r[key], r[key][:1]])
            d = polyline_distance(x[m], y[m], [tuple(p) for p in o])[0]
            # test "punkt w wielokącie": liczba przecięć półprostej z krawędziami
            inside = np.zeros(d.shape, bool)
            for (x1, y1), (x2, y2) in zip(o, o[1:]):
                cond = (y1 > y[m]) != (y2 > y[m])
                inside ^= cond & (x[m] < (x2 - x1) * (y[m] - y1) / (y2 - y1 + 1e-12) + x1)
            best[m] = np.minimum(best[m], np.where(inside, 0, d))
        return best
    return f


def collision_prisms(info):
    """Uproszczone skały do kolizji: graniastosłup o ok. 14 bokach z płaskim wierzchem.

    Bok stoi na linii "foot", a nie na krawędzi czapy, więc na ziemi można wejść pod nawis.
    Osoba na kładce i tak nie dosięgnie skały, bo trzymają ją barierki.
    """
    V, F, n0 = [], [], 0
    for r in info:
        o = r["foot"]
        o = o[::max(1, len(o) // 14)]
        o = r["center"] + (o - r["center"]) * (1 + 0.06 / max(r["radius"], .5))
        n = len(o)
        bx, by = cfg.to_blender(o[:, 0], o[:, 1])
        V.append(np.c_[bx, by, np.full(n, r["ground"] - .6)])
        V.append(np.c_[bx, by, np.full(n, r["peak"])])
        F += [(n0 + (i + 1) % n, n0 + i, n0 + n + i, n0 + n + (i + 1) % n) for i in range(n)]
        F.append(tuple(n0 + n + i for i in reversed(range(n))))
        n0 += 2 * n
    return np.vstack(V), F
