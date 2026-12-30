"""Skały: każdy blok to osobna bryła z gładkim obrysem, pionową ścianą i zaokrąglonym wierzchem.

Budowa z "pierścieni": ten sam obrys powtarzamy od gruntu w górę (ściana), potem coraz
mniejszy ku środkowi (wierzch) i łączymy sąsiednie pierścienie czworokątami.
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


def outline(pts, step=0.48):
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


KEEP_CLEAR = []       # [(łamana, odstęp)], ustawia scene.py po zaplanowaniu kładki


def build(top_mat, wall_mat, photo_rgb):
    """Zwraca listę opisów skał (obrys, wysokość) i tworzy dwa obiekty: ściany i wierzchy."""
    V, F, UV0, UV1, COL, MAT, info = [], [], [], [], [], [], []
    base_index = 0
    photo_small = blur(photo_rgb[::4, ::4], 2)
    for k, pts in enumerate(ROCKS):
        dents = []       # jak głęboko cofnięta jest ściana w każdym punkcie (do przyciemnienia)
        o = outline(pts)
        n = len(o)
        c = o.mean(0)
        r = np.linalg.norm(o - c, axis=1)
        size = r.mean()
        # wysokość: z mapy w obrębie bloku; wierzch jest prawie płaski, lekko pochylony jak mapa
        inner = np.vstack([c + (o - c) * s for s in (0, .3, .6, .85)])
        h = sample(SMOOTH_H, inner[:, 0], inner[:, 1])
        peak = np.percentile(h, 88)
        ground = terrain.ground_z(o[:, 0], o[:, 1])
        peak = min(max(peak, ground.mean() + min(0.55 * size + 0.5, 2.6)), 10.0)
        wall = peak - ground.mean()
        shoulder = min(0.55, 0.25 * wall, 0.28 * size)     # promień zaokrąglenia krawędzi

        def top_z(q):
            z = 0.30 * np.minimum(sample(SMOOTH_H, q[:, 0], q[:, 1]), peak) + 0.70 * peak
            z = np.maximum(z, peak - 0.18 * wall)
            # odłupane płyty: szum zaokrąglony do kilku poziomów tworzy ostre uskoki
            slab = noise3(np.c_[q, np.full(len(q), k * 3.0)], 0.38) * 2.2
            slab = np.floor(slab) + smoothstep(.35, .65, slab % 1)
            rough = 0.17 * slab + 0.10 * noise3(np.c_[q, np.full(len(q), k)], 0.9)
            return np.minimum(z + rough * min(1, size / 2.2), 10.0)

        rings = []   # (punkty xyz, odległość po powierzchni od gruntu)
        nw = int(np.clip(wall / 0.55, 4, 13))
        edge_z = top_z(o) - shoulder
        for j in range(nw + 1):
            t = j / nw
            z = (ground - 0.5) * (1 - t) + edge_z * t
            q3 = np.c_[o, z]
            # wybrzuszenie, duże nierówności i poziome spękania, jak w ławicach piaskowca
            bulge = 0.16 * np.sin(np.pi * t) + 0.24 * noise3(q3 + k * 7, 0.45) + 0.10 * noise3(q3, 1.3)
            layer = np.floor(z * 0.75 + 0.5 * noise3(np.c_[o, np.full(n, k)], 0.3))
            strata = 0.17 * noise3(np.c_[o * .25, layer * 3.7 + k], 1.0)       # ławice wysunięte i cofnięte
            out = np.clip(bulge + strata, -0.45, 0.16) * smoothstep(0, .8, size)
            dents.append(out)
            rings.append(np.c_[o + (o - c) / r[:, None] * out[:, None], z])
        for a in (35, 65, 90):                             # zaokrąglona krawędź
            a = np.radians(a)
            q = o - (o - c) / r[:, None] * shoulder * (1 - np.cos(a))
            rings.append(np.c_[q, edge_z + (top_z(q) - edge_z) * np.sin(a)])
        q0 = rings[-1][:, :2]
        for s in ((.78, .52, .25) if size > 1.3 else (.5,)):
            q = c + (q0 - c) * s
            rings.append(np.c_[q, top_z(q)])
        m = len(rings)
        P = np.vstack(rings + [np.c_[c[None], top_z(c[None])]])

        # ściany: UV po obwodzie i wysokości; wierzchy: zdjęcie z góry
        per = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([o, o[:1]]), axis=0).T))]
        turns = max(1, round(per[-1] / 3))
        U = per / per[-1] * turns
        inside = c + (o - c) * 0.82
        rim = to_linear(np.clip(sample(photo_small, inside[:, 0], inside[:, 1]), .33, .8)) / to_linear(textures.SANDSTONE_MEAN)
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
                        uv0.append((u + k * .37, P[v, 2] / 3))
        for i in range(n):
            f = ((m - 1) * n + (i + 1) % n, (m - 1) * n + i, m * n)
            faces.append(f)
            mats.append(1)
            uv0 += [(P[v, 0] / 3, -P[v, 1] / 3) for v in f]
        # zdjęcie lekko ściągnięte do środka bloku, żeby ciemny cień szczeliny nie wszedł na krawędź
        S = c + (P[:, :2] - c) * .86
        uv1 = [(S[v, 0] / cfg.W, 1 - S[v, 1] / cfg.H) for f in faces for v in f]

        # kolor ścian: barwa krawędzi ze zdjęcia, ciemniej w głębi, mech przy ziemi i w plamach
        col = np.ones((len(P), 3))
        for j in range(nw + 2):
            q3 = rings[j]
            t = np.clip((q3[:, 2] - ground) / max(wall, .1), 0, 1)
            rock = rim * [1.0, 1.0, .98] * (1 + 0.25 * noise3(q3, 0.5))[:, None]
            if j <= nw:                       # wklęsłości ciemniejsze: tanie przybliżenie zacienienia
                rock = rock * np.clip(1 + 1.3 * dents[j], .5, 1.1)[:, None]
            mo = smoothstep(.66, .86, noise3(q3 + 31, 0.42) * .5 + .5) * .65
            mo = np.maximum(mo, (1 - smoothstep(0.0, 0.28, t)) * .8 * (noise3(q3 + 9, .8) * .5 + .6))
            if k == cfg.MOSSY_ROCK:
                mo = np.maximum(mo, smoothstep(.30, .55, noise3(q3 + 5, .9) * .5 + .5) * .8)
            mo = np.clip(mo, 0, .85)[:, None]
            colr = rock * (1 - mo) + np.array([.21, .27, .045]) * mo
            col[j * n:(j + 1) * n] = colr * (0.62 + 0.38 * smoothstep(0, .6, t))[:, None]
        bx, by = cfg.to_blender(P[:, 0], P[:, 1])
        V.append(np.c_[bx, by, P[:, 2]])
        F += [tuple(v + base_index for v in f) for f in faces]
        UV0 += uv0
        UV1 += uv1
        MAT += mats
        COL.append(np.clip(col, 0, 1))
        base_index += len(P)
        info.append(dict(outline=o, center=c, peak=float(peak), radius=float(r.max()),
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


def distance_fn(info):
    """Funkcja odległości do najbliższego obrysu skały (0 wewnątrz)."""
    def f(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        best = np.full(x.shape, 1e9)
        for r in info:
            m = np.hypot(x - r["center"][0], y - r["center"][1]) < r["radius"] + 4
            if not m.any():
                continue
            o = np.vstack([r["outline"], r["outline"][:1]])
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
    """Uproszczone skały do kolizji: graniastosłup o ok. 14 bokach z płaskim wierzchem."""
    V, F, n0 = [], [], 0
    for r in info:
        o = r["outline"]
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
