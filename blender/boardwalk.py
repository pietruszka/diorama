"""Kładka: deski, legary, słupki, barierki, platformy i schody.

Kładka to graf: węzły (DECK_NODES) i odcinki (DECK_EDGES). W każdym węźle powstaje mały
podest, czyli otoczka wypukła końców wszystkich odcinków, które się tam schodzą. Barierka
stoi tylko na tych bokach podestu, do których nie dochodzi żaden odcinek, więc
skrzyżowanie nigdy nie jest zablokowane.
"""
import numpy as np
import config as cfg
from common import MeshBuilder
import terrain

HW = cfg.DECK_WIDTH / 2
RAIL_H = 1.1
STEP_H, STEP_D = 0.17, 0.32      # wysokość i głębokość stopnia


def _unit(v):
    return v / np.linalg.norm(v)


def _hull(pts):
    """Otoczka wypukła (algorytm Andrew)."""
    pts = sorted(set((round(float(x), 4), round(float(y), 4)) for x, y in pts))
    def half(ps):
        h = []
        for p in ps:
            while len(h) > 1 and ((h[-1][0] - h[-2][0]) * (p[1] - h[-2][1])
                                  - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0])) <= 0:
                h.pop()
            h.append(p)
        return h
    a, b = half(pts), half(pts[::-1])
    return np.array(a[:-1] + b[:-1])


class Boardwalk:
    """Najpierw plan (same liczby, na mapie), potem budowa siatek."""

    def __init__(self):
        self.N = {k: np.array(v, float) for k, v in cfg.DECK_NODES.items()}
        self.segments = []   # (początek xyz, koniec xyz), już skrócone o podesty
        self.pads = []       # (wielokąt xy, z, [indeksy otwartych krawędzi])
        self.rails = []      # (xyz, xyz) linie barierek na poziomie pokładu
        self.stairs = []     # (góra xyz, kierunek xy, liczba stopni, szerokość)
        self._plan()

    def _plan(self):
        ends = {k: [] for k in self.N}
        for a, b in cfg.DECK_EDGES:
            d = _unit(self.N[b][:2] - self.N[a][:2])
            ends[a].append(d)
            ends[b].append(-d)
        trim = {}
        terrace_nodes = {t["node"] for t in cfg.TERRACES}
        for k, dirs in ends.items():
            if len(dirs) == 1:
                trim[k] = -0.35 if k in terrace_nodes else 0.0
            elif len(dirs) == 2:
                turn = np.arccos(np.clip(-dirs[0] @ dirs[1], -1, 1))
                trim[k] = HW * np.tan(turn / 2) + 0.12
            else:
                trim[k] = 1.6
        for a, b in cfg.DECK_EDGES:
            A, B = self.N[a], self.N[b]
            d = _unit(B[:2] - A[:2])
            p = np.r_[A[:2] + d * trim[a], A[2]]
            q = np.r_[B[:2] - d * trim[b], B[2]]
            self.segments.append((p, q))
            n = np.array([-d[1], d[0]]) * HW
            for s in (1, -1):
                sa = 0.35 if a in terrace_nodes else 0
                sb = 0.35 if b in terrace_nodes else 0
                self.rails.append((np.r_[p[:2] + d * sa + n * s, A[2]], np.r_[q[:2] - d * sb + n * s, B[2]]))
        # podesty w zakrętach i na skrzyżowaniach
        for k, dirs in ends.items():
            if len(dirs) < 2:
                continue
            c, pts, gates = self.N[k], [], []
            for d in dirs:
                n = np.array([-d[1], d[0]]) * HW
                g = (c[:2] + d * trim[k] + n, c[:2] + d * trim[k] - n)
                gates.append(g)
                pts += g
            hull = _hull(pts)
            for i in range(len(hull)):
                a, b = hull[i], hull[(i + 1) % len(hull)]
                is_gate = any(min(np.hypot(*(a - g[0])) + np.hypot(*(b - g[1])),
                                  np.hypot(*(a - g[1])) + np.hypot(*(b - g[0]))) < 0.05 for g in gates)
                if not is_gate and np.hypot(*(b - a)) > 0.02:
                    self.rails.append((np.r_[a, c[2]], np.r_[b, c[2]]))
            self.pads.append((hull, c[2]))
        for k in cfg.DECK_EXITS:
            self._stairs(self.N[k], -ends[k][0], cfg.DECK_WIDTH)
        self.terraces = []
        for t in cfg.TERRACES:
            self._terrace(t, ends[t["node"]][0])

    def _terrace(self, t, deck_dir):
        a = np.radians(t["angle"])
        ex, ey = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
        c, (w, h), z = np.array(t["center"], float), t["size"], self.N[t["node"]][2]
        P = lambda u, v: c + ex * u * w / 2 + ey * v * h / 2
        poly = np.array([P(-1, -1), P(1, -1), P(1, 1), P(-1, 1)])
        names = ["N", "E", "S", "W"]
        gaps = {k: [] for k in names}
        for side, off in t["stairs"]:
            i = names.index(side)
            p, q = poly[i], poly[(i + 1) % 4]
            d = _unit(q - p)
            mid = (p + q) / 2 + d * off
            gaps[side].append((np.dot(mid - p, d) - HW, np.dot(mid - p, d) + HW))
            self._stairs(np.r_[mid, z], np.array([d[1], -d[0]]), cfg.DECK_WIDTH)
        # wejście z kładki: tam, gdzie jej oś przecina krawędź platformy
        node = self.N[t["node"]][:2]
        i = min(range(4), key=lambda i: abs(np.cross(_unit(poly[(i + 1) % 4] - poly[i]), node - poly[i])))
        p, q = poly[i], poly[(i + 1) % 4]
        d = _unit(q - p)
        half = HW / abs(np.cross(d, deck_dir)) + 0.03
        s = np.dot(node - p, d)
        gaps[names[i]].append((s - half, s + half))
        for i, k in enumerate(names):
            p, q = poly[i], poly[(i + 1) % 4]
            L, d, at = np.hypot(*(q - p)), _unit(q - p), 0.0
            for g0, g1 in sorted(gaps[k]) + [(L, L)]:
                if g0 - at > 0.1:
                    self.rails.append((np.r_[p + d * at, z], np.r_[p + d * g0, z]))
                at = max(at, g1)
        self.terraces.append((poly, z, ex, ey, w, h))

    def _stairs(self, top, direction, width):
        n = 3
        for _ in range(8):      # długość zależy od wysokości gruntu na dole, więc szukamy jej krok po kroku
            foot = top[:2] + direction * n * STEP_D
            n = max(2, int(np.ceil((top[2] - terrain.ground_z(*foot)) / STEP_H)))
        self.stairs.append((np.array(top, float), direction, n, width))
        side = np.array([-direction[1], direction[0]]) * width / 2
        end = top + np.r_[direction * n * STEP_D, -n * STEP_H]
        for s in (1, -1):
            self.rails.append((top + np.r_[side * s, 0], end + np.r_[side * s, 0]))

    def stair_end(self, s):
        top, d, n, _ = s
        return top + np.r_[d * n * STEP_D, -n * STEP_H]

    def axis_lines(self):
        """Osie pokładu i schodów, do obniżenia gruntu i odsunięcia skał oraz drzew."""
        deck = [[tuple(self.N[a]), tuple(self.N[b])] for a, b in cfg.DECK_EDGES]
        stairs = [[tuple(s[0]), tuple(self.stair_end(s))] for s in self.stairs]
        terr = []
        for poly, z, ex, ey, w, h in self.terraces:
            c = poly.mean(0)
            for off in (-1, 0, 1):
                o = c + ex * off * (w / 2 - .9)
                terr.append([(*(o - ey * (h / 2 - .8)), z), (*(o + ey * (h / 2 - .8)), z)])
        return deck, stairs, terr

    # --- siatki ---------------------------------------------------------------------
    def build(self, material):
        rng = np.random.default_rng(3)
        mb = MeshBuilder()
        B = lambda p: np.array([*cfg.to_blender(p[0], p[1]), p[2]])
        tint = lambda: np.array([1.0, .97, .93]) * rng.uniform(.62, 1.0)

        def beam(a, b, w, h, col=None, **k):
            mb.box(B(a), B(b), w, h, .5, tint() if col is None else col, shift=rng.random(), **k)

        def planks(p, q, width, pitch=0.24):
            """Deski w poprzek odcinka p-q, wierzch dokładnie na wysokości pokładu."""
            d = _unit(q[:2] - p[:2])
            n = np.array([-d[1], d[0]])
            count = max(1, round(np.hypot(*(q - p)[:2]) / pitch))
            for i in range(count):
                m = p + (q - p) * (i + .5) / count
                m = m - [0, 0, .03]
                w = width / 2 + rng.uniform(-.03, .05)
                gap = np.hypot(*(q - p)[:2]) / count - .025
                beam(np.r_[m[:2] - n * w, m[2]], np.r_[m[:2] + n * w, m[2]], gap, .06)

        def post(x, y, z_top):
            z0 = float(terrain.ground_z(x, y)) - .3
            beam((x, y, z0), (x, y, z_top), .12, .12, up=(0, 1, 0))

        dark = np.array([.5, .48, .46])
        for p, q in self.segments:
            planks(p, q, cfg.DECK_WIDTH)
            d = _unit(q[:2] - p[:2])
            n = np.array([-d[1], d[0]])
            for s in (-.7, .7):                                  # legary pod deskami
                off = np.r_[n * s * HW, -.16]
                beam(p + off, q + off, .1, .2, dark)
        for hull, z in self.pads:
            v = np.array([B((*p, z + .004)) for p in hull])
            v2 = v - [0, 0, .12]
            k = len(v)
            faces = [tuple(reversed(range(k)))] + [((i + 1) % k, i, i + k, (i + 1) % k + k) for i in range(k)]
            uv = [tuple(v[i][:2] * .5) for i in reversed(range(k))]
            for i in range(k):
                L = np.linalg.norm(v[(i + 1) % k] - v[i]) * .5
                uv += [(L, .06), (0, .06), (0, 0), (L, 0)]
            mb.add(np.vstack([v, v2]), faces, uv, np.array([.85, .82, .78]))
        for poly, z, ex, ey, w, h in self.terraces:
            c = poly.mean(0)
            planks(np.r_[c - ey * h / 2, z + .012], np.r_[c + ey * h / 2, z + .012], w)
            for u in (-.95, 0, .95):
                o = c + ex * u * w / 2
                beam((*(o - ey * h * .49), z - .17), (*(o + ey * h * .49), z - .17), .12, .22, dark)
                for v in (-.95, .95):
                    p = o + ey * v * h / 2
                    post(p[0], p[1], z - .1)
        for top, d, n, width in self.stairs:
            side = np.array([-d[1], d[0]])
            for i in range(n):
                m = top + np.r_[d * (i + .5) * STEP_D, -(i + 1) * STEP_H - .03]
                beam(m - np.r_[side * width / 2, 0], m + np.r_[side * width / 2, 0], STEP_D + .03, .06)
            end = top + np.r_[d * n * STEP_D, -n * STEP_H]
            for s in (1, -1):
                off = np.r_[side * s * (width / 2 - .05), -.16]
                beam(top + off, end + off, .07, .26, dark)
        for a, b in self.rails:                                  # barierki: słupki i dwie poręcze
            L = np.hypot(*(b - a)[:2])
            up = np.array([0, 0, 1])
            if L > .25:
                beam(a + up * RAIL_H, b + up * RAIL_H, .09, .07)
                beam(a + up * RAIL_H * .55, b + up * RAIL_H * .55, .05, .09)
            k = max(1, int(np.ceil(L / 1.9)))
            for i in range(k + 1):
                p = a + (b - a) * i / k
                post(p[0], p[1], p[2] + RAIL_H + .05)
        return mb.build("kladka", material)

    def collision(self):
        """Pokład jako gładkie płaszczyzny (schody = rampa), barierki jako pionowe ścianki."""
        V, F = [], []

        def poly(pts):
            n = len(V)
            V.extend([*cfg.to_blender(p[0], p[1]), p[2]] for p in pts)
            F.append(tuple(range(n, n + len(pts))))

        def ribbon(p, q, width):
            d = _unit(q[:2] - p[:2])
            s = np.r_[-d[1], d[0], 0] * width / 2
            poly([p + s, q + s, q - s, p - s])
        for p, q in self.segments:
            ribbon(p, q, cfg.DECK_WIDTH + .05)
        for hull, z in self.pads:
            poly([(*p, z) for p in hull[::-1]])
        for t, z, *_ in self.terraces:
            poly([(*p, z) for p in t[::-1]])
        for s in self.stairs:
            end = self.stair_end(s)
            ext = np.r_[s[1] * STEP_D, -STEP_H]                  # rampa wchodzi kawałek w ziemię
            ribbon(s[0], end + ext, s[3])
        for a, b in self.rails:
            up = np.array([0, 0, RAIL_H + .1])
            dn = np.array([0, 0, -.3])
            if np.hypot(*(b - a)[:2]) > .02:
                poly([a + dn, b + dn, b + up, a + up])
        return np.array(V), F
