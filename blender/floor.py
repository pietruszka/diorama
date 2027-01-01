"""Dno przejść między skałami: płaskie odcinki, wydeptany środek, zagłębienia z wodą i skalne półki.

Mapa wysokości jest za gładka i za stroma na kałuże (w przejściach ok. 6 stopni). Dlatego dokładamy
relief na siatce co 10 cm, a wody szukamy tak, jak robi to przyroda: zalewamy teren i patrzymy, co nie
ma odpływu. Błoto, brzeg wody i półki wynikają z tych samych liczb, więc zawsze do siebie pasują.
heightfield.npy zostaje bez zmian.
"""
import heapq
import numpy as np
import bpy
import config as cfg
import rocks
import terrain
import textures
from common import blur, noise3, polyline_distance, sample, save_image, smoothstep, to_linear

CELL = .10                               # rozmiar komórki w metrach
COLS, ROWS = round(cfg.W / CELL), round(cfg.H / CELL)
X, Y = np.meshgrid((np.arange(COLS) + .5) * CELL, (np.arange(ROWS) + .5) * CELL)
XY0 = np.stack([X, Y, np.zeros_like(X)], -1)
STEP, FLAT = .28, .55                    # różnica poziomów płaskich odcinków i ich udział w długości
MAX_DEPTH, DEEP = .07, .13               # zwykła kałuża i kilka głębszych, w metrach
RANGE = .15                              # zakres głębokości zapisany w masce: -15..+15 cm


def _window(points, margin):
    """Wycinek siatki wokół punktów, żeby nie liczyć całej planszy dla każdej skały."""
    lo, hi = points.min(0) - margin, points.max(0) + margin
    return (slice(max(0, int(lo[1] / CELL)), min(ROWS, int(hi[1] / CELL) + 1)),
            slice(max(0, int(lo[0] / CELL)), min(COLS, int(hi[0] / CELL) + 1)))


def _signed(poly, w):
    """Odległość od wielokąta w wycinku w: dodatnia na zewnątrz, ujemna w środku."""
    x, y = X[w], Y[w]
    o = np.vstack([poly, poly[:1]])
    d = polyline_distance(x, y, [tuple(p) for p in o])[0]
    inside = np.zeros(d.shape, bool)
    for (x1, y1), (x2, y2) in zip(o, o[1:]):
        cond = (y1 > y) != (y2 > y)
        inside ^= cond & (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1)
    return np.where(inside, -d, d)


def _flood(z, wall):
    """Priority-Flood: poziom, do którego podniosłaby się woda, zanim znajdzie odpływ."""
    f, done, queue = z.copy(), wall.copy(), []
    edge = np.zeros_like(wall)
    edge[[0, -1]] = edge[:, [0, -1]] = True
    for i, j in np.argwhere(edge & ~wall):
        heapq.heappush(queue, (f[i, j], int(i), int(j)))
        done[i, j] = True
    F, D = f.tolist(), done.tolist()     # listy są tu kilka razy szybsze od tablic
    near = [(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1) if a or b]
    while queue:
        h, i, j = heapq.heappop(queue)
        for a, b in near:
            k, l = i + a, j + b
            if 0 <= k < ROWS and 0 <= l < COLS and not D[k][l]:
                D[k][l] = True
                if F[k][l] < h:
                    F[k][l] = h
                heapq.heappush(queue, (F[k][l], k, l))
    return np.where(np.array(D), F, z)


def _pools(water):
    """Osobne kałuże: lista tablic indeksów komórek (sąsiedztwo także po skosie)."""
    todo, out = set(np.flatnonzero(water).tolist()), []
    while todo:
        stack, group = [todo.pop()], []
        while stack:
            c = stack.pop()
            group.append(c)
            for a in (-COLS, 0, COLS):
                for b in (-1, 0, 1):
                    if c + a + b in todo:
                        todo.remove(c + a + b)
                        stack.append(c + a + b)
        out.append(np.array(group))
    return out


def _ledges(info, near2, calm, z):
    """Niskie półki skalne u stóp ścian. Każda to pasek: wzdłuż ściany i od ściany ku przejściu."""
    rng = np.random.default_rng(404)
    out = []
    for r in info:
        if r["radius"] < 1.6:
            continue
        o = np.vstack([r["foot"], r["foot"][:1]])
        s = np.r_[0, np.cumsum(np.hypot(*np.diff(o, axis=0).T))]
        start = rng.uniform(0, 4)
        while start < s[-1] - 2:
            length = rng.uniform(1.6, 4.5)
            t = np.linspace(start, start + length, max(9, int(length / .16)))
            start += length + rng.uniform(2.5, 9)
            p = np.stack([np.interp(t % s[-1], s, o[:, i]) for i in (0, 1)], 1)
            p[1:-1] = (p[:-2] + p[1:-1] * 2 + p[2:]) / 4
            tan = np.gradient(p, axis=0)
            nor = np.stack([tan[:, 1], -tan[:, 0]], 1) / np.linalg.norm(tan, axis=1, keepdims=True)
            nor *= np.sign(((p - r["center"]) * nor).sum(1).mean())
            room = sample(near2, p[:, 0], p[:, 1]) - .95           # przejście ma zostać szersze niż 0,95 m
            width = min(rng.uniform(.4, 1.1), room.min())
            if width < .3 or sample(calm, p[:, 0], p[:, 1]).min() < .9:
                continue
            u = np.linspace(0, 1, len(t))
            w = width * np.sin(np.pi * u) ** .7 * (1 + .30 * noise3(np.c_[p, np.zeros(len(p))], 1.6))
            edge = p + nor * w[:, None]
            low = sample(z, edge[:, 0], edge[:, 1])
            top = np.median(low) + rng.uniform(.10, .26)
            if low.max() - low.min() > .3:
                continue
            # końce półki schodzą pod grunt, więc nigdzie nie widać jej otwartego boku
            top = low - .12 + (top - low + .12) * smoothstep(0, .16, np.minimum(u, 1 - u))
            out.append(dict(p=p, nor=nor, w=w, top=top, low=low, poly=np.vstack([edge, (p - nor * .4)[::-1]])))
    return out


def _channels(z, on, solid, near):
    """Drobne rynienki: woda po deszczu spływa najniższą drogą do kałuży. Zwraca 0..1, 1 = środek rynienki."""
    rng = np.random.default_rng(515)
    top = blur(_flood(z, solid), 1)
    out = np.zeros_like(z)
    starts = np.flatnonzero((on > .9) & (near > .35) & ~solid)
    for c in rng.choice(starts, 110, replace=False):
        i, j = divmod(int(c), COLS)
        way = []
        for _ in range(170):
            way.append((i, j))
            w = (slice(max(i - 2, 0), i + 3), slice(max(j - 2, 0), j + 3))      # krok do 20 cm: trasa nie idzie po schodkach siatki
            low = np.where(solid[w], 9e9, top[w])
            a, b = np.unravel_index(low.argmin(), low.shape)
            a, b = a + w[0].start, b + w[1].start
            if low.min() > top[i, j] - .0015 or on[a, b] < .5:
                break
            i, j = a, b
        if len(way) < 9:                                           # krótsze niż ok. 2 m to nie rynienka
            continue
        p = np.array(way, float)[:, ::-1] * CELL + CELL / 2
        for _ in range(3):
            p[1:-1] = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
        w = _window(p, .6)
        d, seg, t = polyline_distance(X[w], Y[w], [tuple(q) for q in p])
        along = (seg + t) / len(p)
        width = .07 + .09 * along + .03 * noise3(XY0[w] + 400, 1.9)  # niżej szersza, brzeg nierówny
        out[w] = np.maximum(out[w], np.exp(-(d / np.maximum(width, .05)) ** 2) * smoothstep(0, .15, along))
    return out


def _rounded(path, step, rounds):
    """Ścieżka z zaokrąglonymi zakrętami, punkty co step metrów."""
    o = np.array(path, float)
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(o, axis=0).T))]
    t = np.linspace(0, s[-1], max(3, round(s[-1] / step)))
    q = np.stack([np.interp(t, s, o[:, i]) for i in (0, 1)], 1)
    for _ in range(rounds):
        q[1:-1] = (q[:-2] + 2 * q[1:-1] + q[2:]) / 4
    return q


def _ruts(calm, on):
    """Koleiny po wozach na leśnych drogach. Zwraca (wysokość w metrach, siła 0..1)."""
    h, power = np.zeros_like(X), np.zeros_like(X)
    for path in cfg.PATHS[:-1]:                                    # ostatnia ścieżka prowadzi w szczelinę, tam wóz nie wjedzie
        o = _rounded(path, 1, 6)
        w = _window(o, 2)
        d = polyline_distance(X[w], Y[w], [tuple(q) for q in o])[0] + .10 * noise3(XY0[w] + 300, .35)
        k = smoothstep(-.35, .35, noise3(XY0[w] + 320, .16)) * (.75 + .25 * noise3(XY0[w] + 340, 1.4)) * calm[w] * (1 - on[w])
        groove = np.exp(-((d - .66) / .17) ** 2)
        ridge = np.exp(-((d - .40) / .09) ** 2) + np.exp(-((d - .93) / .09) ** 2)   # wyciśnięte błoto po obu stronach
        better = k * groove > power[w]
        h[w] = np.where(better | (k * ridge > np.abs(h[w]) / .02), k * (-.058 * groove + .020 * ridge), h[w])
        power[w] = np.maximum(power[w], k * groove)
    return h, power


def _walks(near1, middle, on, solid, water, calm):
    """Ślady butów: kilka osób przeszło przejściami i ścieżkami. Lista (x, y, kąt, 1 = lewy, 2 = prawy)."""
    rng = np.random.default_rng(616)
    gy, gx = np.gradient(blur(np.minimum(near1, 5), 3))
    at = lambda g, x, y: float(sample(g, np.array([x]), np.array([y]))[0])   # noqa: E731
    lines = []
    for c in rng.permutation(np.flatnonzero((on > .9) & (middle > .45) & ~solid))[:220]:   # środkiem przejść
        x, y = X.flat[c], Y.flat[c]
        turn, line = rng.choice([-1, 1]), []
        for _ in range(rng.integers(30, 110)):
            line.append((x, y))
            a, b = at(gx, x, y), at(gy, x, y)
            n = np.hypot(a, b) + 1e-6
            d1 = at(near1, x, y)
            pull = np.clip(.75 - d1, 0, .5)                        # nikt nie ociera się o skałę
            dx, dy = -b / n * turn + a / n * pull, a / n * turn + b / n * pull
            if len(line) > 1:                                      # kierunek zmienia się powoli
                px, py = line[-1][0] - line[-2][0], line[-1][1] - line[-2][1]
                if px * dx + py * dy < 0:
                    dx, dy = -dx, -dy
                dx, dy = dx * .35 + px / .1 * .65, dy * .35 + py / .1 * .65
            k = .1 / (np.hypot(dx, dy) + 1e-6)
            x, y = x + dx * k, y + dy * k
            if d1 < .3 or at(on, x, y) < .4:
                break
        lines.append(np.array(line))
    for path in cfg.PATHS:                                         # i dwie osoby na każdej ścieżce
        q = _rounded(path, .1, 600)
        for side in rng.uniform(-.35, .35, 2):
            tan = np.gradient(q, axis=0)
            tan /= np.linalg.norm(tan, axis=1, keepdims=True) + 1e-9
            lines.append(q + np.stack([-tan[:, 1], tan[:, 0]], 1) * side)
    prints = []
    for line in lines:
        if len(line) < 20:
            continue
        foot, k = rng.integers(0, 2), 0
        while k < len(line) - 2:
            d = line[k + 1] - line[k]
            d = d / (np.hypot(*d) + 1e-9)
            side = np.array([-d[1], d[0]]) * (1 if foot else -1)    # oś y w dół: to jest prawa strona
            x, y = line[k] + side * rng.uniform(.08, .13)
            k += int(rng.integers(6, 8))
            foot = 1 - foot
            i, j = int(y / CELL), int(x / CELL)
            if not (4 < i < ROWS - 4 and 4 < j < COLS - 4) or solid[i, j] or near1[i, j] < .22 or water[i, j] or calm[i, j] < .5:
                continue
            if rng.random() < .18 or any(np.hypot(x - a, y - b) < .46 for a, b, *_ in prints):   # część śladów już się zatarła
                continue
            prints.append((x, y, np.arctan2(d[1], d[0]) + (.16 if foot == 0 else -.16) + rng.normal(0, .07), 2 - foot))
    return prints


def _stamp(prints):
    """Mapa najbliższego śladu: r, g = jego środek względem komórki w cm (128 = 0), b = stopa * 64 + kąt / 64 obrotu.

    Środek leży na siatce co 1 cm, więc wszystkie komórki jednego śladu wskazują dokładnie ten sam punkt.
    """
    out, best = np.zeros((ROWS, COLS, 3)), np.full((ROWS, COLS), .36)
    for x, y, a, foot in prints:
        x, y = round(x * 100), round(y * 100)
        w = _window(np.array([[x / 100, y / 100]]), .5)
        d = np.hypot(X[w] - x / 100, Y[w] - y / 100)
        m = d < best[w]
        best[w] = np.where(m, d, best[w])
        v = np.dstack([x - np.round(X[w] * 100) + 128, y - np.round(Y[w] * 100) + 128,
                       np.full(d.shape, foot * 64 + round(a / (2 * np.pi) * 64) % 64)])
        out[w] = np.where(m[..., None], v, out[w])
    return out


def shape(info, stairs):
    """Liczy całe dno. Zwraca słownik tablic na siatce co 10 cm; terrain.GROUND wskazuje potem na nie."""
    near1, near2 = np.full(X.shape, 9.), np.full(X.shape, 9.)      # dwie najbliższe skały
    for r in info:
        w = _window(r["foot"], 5)
        d = _signed(r["foot"], w)
        a, b = near1[w], near2[w]
        near2[w] = np.where(d < a, a, np.minimum(b, d))
        near1[w] = np.minimum(a, d)
    gap = np.maximum(near1, 0) + near2                             # szerokość przejścia w tym miejscu
    passage = blur(1 - smoothstep(3.2, 5.2, gap), 3)
    # przy schodach, na brzegu planszy i na zejściach zostaje dokładnie dawny grunt
    calm = np.minimum(smoothstep(1.0, 2.2, np.min([polyline_distance(X, Y, [p[:2] for p in l])[0] for l in stairs], axis=0)),
                      smoothstep(.5, 2.5, np.minimum.reduce([X, Y, cfg.W - X, cfg.H - Y])))
    on = passage * calm

    macro = blur(sample(terrain.GROUND, X, Y), 2)
    # 1. płaskie odcinki połączone krótkimi progami
    q = (blur(macro, 6) + .07 * noise3(XY0 + 9, .22)) / STEP
    level = STEP * (np.floor(q) + smoothstep(FLAT, 1, q % 1) + .5 - (1 - FLAT) / 2)
    steep = np.hypot(*np.gradient(blur(macro, 6), CELL))           # na stromym zboczu wyszłyby gęste schodki
    z = macro + on * .8 * (1 - smoothstep(.09, .17, steep)) * np.clip(level - macro, -.25, .25)
    flat = blur(z, 3)
    slope = np.hypot(*np.gradient(flat, CELL))
    # 2. nierówności, wydeptany środek i błoto wypchnięte na boki
    middle = (near2 - np.maximum(near1, 0)) / 2
    bumps = .030 * noise3(XY0, .7) + .017 * noise3(XY0 + 31, 2.0) + .008 * noise3(XY0 + 77, 4.5)
    trail = -.05 * np.exp(-(middle / .42) ** 2) + .03 * np.exp(-((middle - .8) / .22) ** 2) * (noise3(XY0 + 5, .8) + .4)
    z = z + on * (bumps + trail)

    # 3. zagłębienia: wydłużone wzdłuż przejścia, na płaskich odcinkach, część przy samej ścianie
    rng = np.random.default_rng(77)
    gy, gx = np.gradient(blur(near1, 4))
    basin, spots = np.zeros_like(z), []
    ok = np.flatnonzero((slope < .05) & (near1 > .1) & (gap > 1.0) & (gap < 4.6) & (calm > .95))
    for c in rng.permutation(ok)[:6000]:
        i, j = divmod(int(c), COLS)
        x, y = X[i, j], Y[i, j]
        if len(spots) == 64:
            break
        if any(np.hypot(x - a, y - b) < 3.6 for a, b in spots):
            continue
        spots.append((x, y))
        a = np.arctan2(gx[i, j], -gy[i, j])                         # wzdłuż ściany
        la, lb = rng.uniform(.8, 2.6), min(rng.uniform(.35, .85), gap[i, j] * .42)
        w = _window(np.array([[x, y]]), 4)
        dx, dy = X[w] - x, Y[w] - y
        rr = np.hypot((dx * np.cos(a) + dy * np.sin(a)) / la, (dy * np.cos(a) - dx * np.sin(a)) / lb)
        rr = rr + .22 * noise3(XY0[w], 1.3) + .10 * noise3(XY0[w], 3.5)
        basin[w] = np.maximum(basin[w], rng.uniform(.07, .12) * (1 - smoothstep(.25, 1.15, rr)))
    z = z - on * basin
    # 4. piasek i ściółka usypane u stóp ścian, z przerwami tam, gdzie woda dochodzi do skały
    heap = smoothstep(-.35, .45, noise3(XY0 + 60, .45)) * (1 - smoothstep(0, .03, basin))
    z = z + on * .15 * np.exp(-np.maximum(near1, 0) / .28) * heap

    # 5. półki skalne, potem woda: ani skała, ani półka jej nie przepuszcza
    ledges = _ledges(info, near2, calm * smoothstep(.3, .6, passage), z)
    stone = np.zeros(z.shape, bool)
    for l in ledges:
        w = _window(l["poly"], .2)
        stone[w] |= _signed(l["poly"], w) < .02
    solid = (near1 < -.35) | stone
    rill = _channels(z, on, solid, near1)
    z = z - .035 * rill
    top = _flood(z, solid)
    level = np.full(z.shape, np.nan)
    pools = []
    for k, c in enumerate(_pools((top - z > .004) & (on > .35) & ~solid)):
        deepest = (top.flat[c] - z.flat[c]).max()
        limit = DEEP if len(c) > 900 and k % 3 == 0 else MAX_DEPTH
        line = top.flat[c].max() - max(0, deepest - limit)
        wet = np.zeros(z.shape, bool)
        wet.flat[c[z.flat[c] < line]] = True
        for g in _pools(wet):                                      # obniżona woda mogła się rozpaść
            if len(g) >= 35:                                       # mniejsze niż 0,35 m2 pomijamy
                level.flat[g] = line
                pools.append(len(g) * CELL ** 2)
    water = ~np.isnan(level)
    # poziom wody przedłużony na brzeg: mówi, jak wysoko nad kałużą leży każdy punkt
    line = np.where(water, level, -1e3)
    for _ in range(9):
        for ax in (0, 1):
            line = np.maximum.reduce([line, np.where(line < -1, np.roll(line, 1, ax), line),
                                      np.where(line < -1, np.roll(line, -1, ax), line)])
    depth = np.where(line > -1, line - z, -RANGE)
    depth = np.clip(np.where(water, np.maximum(depth, .001), np.where(depth > 0, -.02, np.minimum(depth, -.003))), -RANGE, RANGE)
    # 6. błoto: pas wokół wody i ciemne, rozjeżdżone miejsca w środku przejść
    patch = smoothstep(.15, .55, noise3(XY0 + 200, .5) * .7 + noise3(XY0 + 230, 1.7) * .4 + .25 * np.exp(-(middle / .6) ** 2))
    shore = smoothstep(-.075, -.015, depth) * smoothstep(.03, .3, blur(water.astype(float), 4))
    mud = np.clip(np.maximum(shore, .85 * patch * on), 0, 1)

    # 7. to, czego siatka co 15 cm nie pokaże: shader rysuje z tego koleiny, ślady i kępy innych materiałów
    rut, tracks = _ruts(calm, on)
    fine = rut - .022 * rill
    mud = np.maximum(mud, tracks * (.55 + .45 * smoothstep(-.3, .3, noise3(XY0 + 360, .5))))
    drip = np.exp(-((near1 - .75) / .28) ** 2) * smoothstep(-.1, .5, noise3(XY0 + 420, .6))     # krople spod czap wypłukują piasek
    road = np.exp(-((np.min([polyline_distance(X, Y, p)[0] for p in cfg.PATHS], axis=0)) / 1.3) ** 2) * (1 - on)
    gravel = np.maximum.reduce([.9 * rill, on * .85 * drip, (on + road * .8) * smoothstep(.30, .62, noise3(XY0 + 440, .42) + .3 * noise3(XY0 + 460, 1.6))])
    edge = blur(stone.astype(float), 2) * 1.3
    steps = smoothstep(.5, .8, near1) * smoothstep(.17, .30, np.hypot(*np.gradient(blur(z, 2), CELL))) * smoothstep(-.3, .2, noise3(XY0 + 480, .9))
    bare = on * np.maximum.reduce([edge, .95 * steps, smoothstep(.50, .70, noise3(XY0 + 500, .5) + .3 * noise3(XY0 + 520, 1.9))])
    wall = np.exp(-np.maximum(near1, 0) / .55)
    moss = smoothstep(.55, .95, wall + .55 * noise3(XY0 + 540, .5) + .25 * noise3(XY0 + 560, 1.8)) * smoothstep(.2, .7, middle + (1 - on) * 2)
    moss *= 1 - road
    moss *= 1 - np.exp(-(polyline_distance(X, Y, cfg.PATHS[-1])[0] / .6) ** 2)
    dry = 1 - smoothstep(-.03, .01, depth)
    gravel, bare, moss = (np.clip(m, 0, 1) for m in (gravel * (1 - .7 * tracks), bare, moss * dry * (1 - tracks)))
    prints = _walks(near1, middle, on, solid, water, calm)

    surface = np.where(water, level, z)
    terrain.GROUND = surface
    floor = dict(surface=surface, bed=z, water=water, depth=depth, mud=mud, near=near1, passage=on, gap=gap,
                 stone=stone, ledges=ledges, pools=pools,
                 fine=fine, gravel=gravel, bare=bare, moss=moss, rill=rill, tracks=tracks, prints=prints)
    report(floor)
    return floor


def report(f):
    seen = (f["passage"] > .5) & (f["near"] > 0)
    share = lambda m: 100 * (m & seen).sum() / seen.sum()          # noqa: E731
    print(f"DNO {seen.sum() * CELL ** 2:.0f} m2 | kałuże: {len(f['pools'])}, {sum(f['pools']):.0f} m2, "
          f"największa {max(f['pools']):.1f} m2 | woda {share(f['water']):.1f}%, błoto {share((f['mud'] > .5) & ~f['water']):.1f}%, "
          f"półki {share(f['stone']):.1f}% ({len(f['ledges'])}) | żwir {share(f['gravel'] > .5):.1f}%, goła skała {share(f['bare'] > .5):.1f}%, "
          f"mech {share(f['moss'] > .5):.1f}%, rynienki {share(f['rill'] > .3):.1f}%, ślady butów: {len(f['prints'])}")


def save_mask(f):
    """Maska dla shadera: r = głębokość wody (0,5 = brzeg), g = błoto, b = odległość od skały / 4 m."""
    rgb = np.dstack([f["depth"] / RANGE * .5 + .5, f["mud"], np.clip(f["near"] / 4, 0, 1)])
    bpy.data.images.remove(save_image("dno", rgb, data=True))
    # formy: r = drobna wysokość -8..+8 cm (0,5 = zero), g = żwir, b = goła skała (> 0,5) albo mech (< 0,5)
    rgb = np.dstack([f["fine"] / .16 + .5, f["gravel"], .5 + .5 * f["bare"] - .5 * f["moss"] * (1 - f["bare"])])
    bpy.data.images.remove(save_image("formy", rgb, data=True))
    bpy.data.images.remove(save_image("slady", _stamp(f["prints"]) / 255, data=True))


def build_ledges(f, wall_mat):
    """Dokleja półki do obiektu "skaly", więc dostają tę samą fakturę, wilgoć i wypalone światło."""
    V, F, COL, MASK, n0 = [], [], [], [], 0
    for k, l in enumerate(f["ledges"]):
        p, nor, w = l["p"], l["nor"], l["w"][:, None]
        n = len(p)
        ragged = .035 * noise3(np.c_[p * 3, np.full(n, k)], 1.0)[:, None]
        rise, top = l["top"] - l["low"], l["top"]
        rows = [(w * 1.05 + .03, l["low"] - .35), (w * 1.02 + .02 + ragged, l["low"] + rise * .45), (w + ragged, top - .035),
                (w * .96 - .02 + ragged, top - .006), (w * .55, top), (w * 0 - .9, top + .03)]
        for j, (out, z) in enumerate(rows):
            q = p + nor * out
            z = np.asarray(z, float) + (.018 * noise3(np.c_[q, np.full(n, k)], 1.2) if j > 1 else 0)
            V.append(np.c_[np.stack(cfg.to_blender(q[:, 0], q[:, 1]), 1), z])
            tone = (rocks.SHADE * .75 + rocks.DRY * .15) * (1 + .15 * noise3(np.c_[q, np.full(n, k)], .9))[:, None]
            COL.append(tone / to_linear(textures.SANDSTONE_MEAN))
            up = np.sqrt(np.clip(z - l["low"], 0, 9) / 10)
            MASK.append(np.c_[up, np.full(n, .3 if j < 2 else 0), np.zeros(n), np.zeros(n)])    # a = 0: tu mech nie rośnie
        for j in range(len(rows) - 1):
            F += [(n0 + j * n + i, n0 + j * n + i + 1, n0 + (j + 1) * n + i + 1, n0 + (j + 1) * n + i) for i in range(n - 1)]
        n0 += len(rows) * n
    V, F = np.vstack(V), np.array(F)
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 3]]
    turn = np.cross(b - a, c - a)
    out = np.vstack([np.c_[l["nor"][:, 0], -l["nor"][:, 1], np.full(len(l["nor"]), .5)][:-1] for l in f["ledges"] for _ in range(5)])
    F = np.where(((turn * out).sum(1) < 0)[:, None], F[:, ::-1], F)
    me = bpy.data.meshes.new("polki")
    me.from_pydata(V.tolist(), [], F.tolist())
    uv = (V[F.ravel()][:, :2] / 3).ravel()
    for name in ("UVMap", "Zdjecie"):
        me.uv_layers.new(name=name).data.foreach_set("uv", uv)
    me.color_attributes.new("Color", "FLOAT_COLOR", "POINT").data.foreach_set(
        "color", np.c_[np.clip(np.vstack(COL), 0, 1), np.ones(len(V))].ravel())
    me.color_attributes.new("_MASKI", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.vstack(MASK).ravel())
    me.materials.append(wall_mat)
    me.polygons.foreach_set("use_smooth", [True] * len(F))
    ob = bpy.data.objects.new("polki", me)
    bpy.context.scene.collection.objects.link(ob)
    rock = bpy.data.objects["skaly"]
    before = len(rock.data.vertices)
    bpy.context.view_layer.update()
    with bpy.context.temp_override(active_object=rock, object=rock, selected_objects=[ob, rock], selected_editable_objects=[ob, rock]):
        bpy.ops.object.join()
    assert len(rock.data.vertices) == before + len(V), "półki nie dołączyły do skał"
    rock.data.color_attributes.active_color = rock.data.color_attributes["Color"]
    return V, [tuple(q) for q in F.tolist()]
