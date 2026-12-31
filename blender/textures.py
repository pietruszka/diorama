"""Wypala wszystkie tekstury do PNG. Czysta matematyka na tablicach, bez węzłów proceduralnych."""
import os
import numpy as np
import config as cfg
from common import (load_image, save_image, spectral_noise, normal_map, blur, sample, smoothstep)


def lerp(a, b, t):
    return np.asarray(a) * (1 - t[..., None]) + np.asarray(b) * t[..., None]


SANDSTONE_MEAN = None   # średnia barwa kafla, potrzebna do dopasowania koloru ścian do wierzchów


def _cells(n, count, seed, stretch=1.0):
    """Komórki Woronoja na kafelku bez szwów: odległość do najbliższego i drugiego punktu oraz nr komórki."""
    rng = np.random.default_rng(seed)
    pts = rng.random((count, 2))
    Y, X = np.mgrid[0:n, 0:n] / n
    f1, f2, idx = np.full((n, n), 9.0), np.full((n, n), 9.0), np.zeros((n, n), int)
    for i, (x, y) in enumerate(pts):
        dx, dy = np.abs(X - x), np.abs(Y - y)
        d = np.hypot(np.minimum(dx, 1 - dx), np.minimum(dy, 1 - dy) * stretch)
        near = d < f1
        f2 = np.where(near, f1, np.minimum(f2, d))
        f1, idx = np.where(near, d, f1), np.where(near, i, idx)
    return f1, f2, idx, pts


def _warp(a, dx, dy):
    """Przesuwa piksele o (dx, dy). Zaburza proste krawędzie, kafelek dalej się powtarza."""
    n = a.shape[0]
    Y, X = np.mgrid[0:n, 0:n]
    return a[(Y + dy).astype(int) % n, (X + dx).astype(int) % n]


def sandstone():
    """Piaskowiec 3 x 3 m: odłupane płytki, cienkie poziome warstewki, spękania, dziurki i ziarno.

    Zwraca kolor, mapę normalnych i mapę wysokości. Wysokość mówi shaderowi, gdzie są zagłębienia
    (tam zbiera się woda i mech). Barwa jest neutralna: odcień dają kolory wierzchołków.
    """
    n = 1024
    w1, w2 = spectral_noise(n, 3.4, 51, lo=2) - .5, spectral_noise(n, 3.4, 52, lo=2) - .5
    base = spectral_noise(n, 2.4, 1, lo=2)
    grain = spectral_noise(n, 0.3, 2, lo=110)
    fine = spectral_noise(n, 2.3, 3, lo=14)

    # odłupane płytki: każda komórka ma własną wysokość i lekkie pochylenie, brzegi są ostre
    def flakes(count, seed, stretch, amount):
        f1, f2, idx, pts = _cells(n, count, seed, stretch)
        rng = np.random.default_rng(seed + 1)
        Y, X = np.mgrid[0:n, 0:n] / n
        dx, dy = (X - pts[idx, 0] + .5) % 1 - .5, (Y - pts[idx, 1] + .5) % 1 - .5
        tilt = rng.normal(0, 1, (count, 2))
        h = rng.random(count)[idx] * .6 + (dx * tilt[idx, 0] + dy * tilt[idx, 1]) * np.sqrt(count) * .35
        edge = smoothstep(0, .010, f2 - f1)
        return _warp(h, w1 * amount, w2 * amount), _warp(edge, w1 * amount, w2 * amount)
    big, big_edge = flakes(26, 61, 1.9, 150)
    small, _ = flakes(260, 71, 2.6, 60)
    where = smoothstep(.40, .66, spectral_noise(n, 2.0, 81, lo=3))           # drobne odłupki tylko miejscami

    # warstewki: schodkowy profil w pionie, pofalowany i miejscami zatarty
    v = (np.mgrid[0:n, 0:n][0] / n * 22 + w1 * 5) % 22
    k = np.floor(v).astype(int) % 22
    lamina = np.random.default_rng(91).random(22)[k] + .5 * (v % 1)
    lam_on = smoothstep(.45, .75, spectral_noise(n, 2.0, 82, lo=2, stretch=(1, 2)))

    # rzadkie dziurki po wypłukanych ziarnach, różnej wielkości
    f1, _, idx, _ = _cells(n, 420, 101)
    size = np.random.default_rng(102).random(420) ** 3 * .011 + .002
    pits = (1 - smoothstep(.55, 1.0, _warp(f1, w2 * 14, w1 * 14) / _warp(size[idx], w2 * 14, w1 * 14))) * \
        smoothstep(.42, .62, spectral_noise(n, 1.9, 83, lo=2))
    crack = (1 - big_edge) * smoothstep(.45, .6, spectral_noise(n, 2.0, 84, lo=3))

    h = (base * 1.4 + big * 1.7 + small * where * .9 + lamina * lam_on * .55 + fine * .5
         + grain * .035 - pits * .8 - crack * .55)
    lo, hi = np.percentile(h, [.5, 99.5])
    height = np.clip((h - lo) / (hi - lo), 0, 1)
    cavity = smoothstep(.02, .30, blur(np.pad(height, 24, mode="wrap"), 7)[24:-24, 24:-24] - height + .06)

    rgb = lerp((0.72, 0.70, 0.66), (0.89, 0.87, 0.825), np.clip(base * .4 + small * where * .25 + fine * .35, 0, 1))
    rgb = lerp(rgb, rgb * np.array([1.05, .97, .84]), lam_on * lamina * .5)                    # ślad żelaza w warstewkach
    rgb = rgb * (0.94 + 0.12 * grain[..., None]) * (1 - .38 * cavity[..., None])
    rgb *= 1 - .35 * np.maximum(pits, crack)[..., None]
    crust = smoothstep(.66, .74, spectral_noise(n, 2.0, 85, lo=6)) * smoothstep(.35, .6, fine)  # jasne porosty
    rgb = lerp(rgb, np.array([.86, .88, .82]) * (.9 + .2 * grain[..., None]), crust * .6)
    # same ziarna dałyby szorstki papier, więc kształt bierzemy z lekko wygładzonej wysokości
    soft = blur(np.pad(height, 8, mode="wrap"), 1.6)[8:-8, 8:-8]
    global SANDSTONE_MEAN
    SANDSTONE_MEAN = rgb.mean((0, 1))
    save_image("piaskowiec_wysokosc", np.repeat(height[..., None], 3, 2), data=True)
    return save_image("piaskowiec", rgb), save_image("piaskowiec_normal", normal_map(soft * 34 * .55 + height * 34 * .05, 1.0), data=True)


def ground():
    """Ściółka 4 x 4 m w jasnych, neutralnych tonach. Barwę nadają kolory wierzchołków."""
    n = 1024
    a = spectral_noise(n, 1.6, 11, lo=3)
    b = spectral_noise(n, 0.6, 12, lo=40)
    blades = spectral_noise(n, 0.9, 13, lo=30, stretch=(1, 0.25)) * 0.5 + \
        spectral_noise(n, 0.9, 14, lo=30, stretch=(0.25, 1)) * 0.5
    v = 0.50 + 0.20 * a + 0.22 * (b - 0.5) + 0.42 * (blades - 0.5)
    rgb = v[..., None] * np.array([1.04, 1.0, 0.92])
    return save_image("sciolka", rgb), save_image("sciolka_normal", normal_map(a * 2 + blades * 3 + b, 1.1), data=True)


def wood():
    """Drewno wzdłuż osi U, 2 x 2 m."""
    n = 512
    fibre = spectral_noise(n, 1.4, 21, lo=2, stretch=(9, 1))
    fine = spectral_noise(n, 0.7, 22, lo=20, stretch=(12, 1))
    rgb = lerp((0.42, 0.34, 0.27), (0.70, 0.59, 0.47), fibre * 0.7 + fine * 0.3)
    return save_image("drewno", rgb), save_image("drewno_normal", normal_map(fibre * 2 + fine * 1.5, 0.35), data=True)


def rock_tops():
    """Zdjęcie z góry jako tekstura wierzchów skał (cała plansza, 2048 x 1536).

    Zdjęcie ma wpieczone cienie i jest chłodne, więc: wyrównujemy jasność w dużej skali,
    ocieplamy, wzmacniamy mech i dokładamy ziarno, którego nie ma w 13 cm pikselu zdjęcia.
    Zwraca też tablicę koloru (sRGB) do barwienia ścian.
    """
    x0, y0, x1, y1 = cfg.PHOTO_CROP
    photo = load_image(os.path.join(cfg.INPUT, "zdjecie-wzorcowe.jpg"))[y0:y1, x0:x1, :3].astype(float)
    w, h = 2048, 1536
    X, Y = np.meshgrid((np.arange(w) + .5) / w * cfg.W, (np.arange(h) + .5) / h * cfg.H)
    c = blur(sample(photo, X, Y), 1.0)
    lum = c @ np.array([.30, .59, .11])
    # zieleń mierzymy na oryginale, zanim ocieplimy barwy (inaczej ciepły piaskowiec udaje mech)
    greenish = smoothstep(0.04, 0.13, c[..., 1] - c[..., 2] - 0.8 * np.maximum(c[..., 0] - c[..., 1], 0))
    local = blur(lum, 45)
    c *= (0.60 / np.maximum(0.60 * local + 0.40 * 0.42, 0.18))[..., None] * 0.61   # wyrównanie światła
    c = 0.44 + (c - 0.44) * 1.25                                         # wyraźniejsze pęknięcia
    grey = (c @ np.array([.30, .59, .11]))[..., None] * np.array([1.05, 1.0, .92])
    c = (c * .35 + grey * .65) * 1.12                                    # neutralny, jasny piaskowiec
    # mech: tam, gdzie zdjęcie jest zielonkawożółte, plus trochę własnych plam
    noise = np.tile(spectral_noise(1024, 2.0, 31, lo=6), (2, 2))[:h, :w]
    fine = np.tile(spectral_noise(1024, 0.8, 32, lo=40), (2, 2))[:h, :w]
    moss = np.clip(greenish * 0.75 + smoothstep(0.70, 0.88, noise) * 0.7, 0, 0.9) * (0.65 + 0.5 * fine)
    mx, my, mr = cfg.MOSSY_SPOT
    spot = 1 - smoothstep(mr * .8, mr, np.hypot(X - mx, Y - my))
    moss = np.maximum(moss, spot * smoothstep(0.25, 0.55, noise) * (0.65 + 0.4 * fine))
    moss = np.clip(moss, 0, 0.92)
    c *= (0.84 + 0.32 * fine)[..., None]
    c = lerp(c, np.array([0.36, 0.40, 0.13]) * (0.65 + 0.7 * fine[..., None]), moss)
    c = np.clip(c, 0.10, 0.85)
    return save_image("skaly_z_gory", c), c


def _leaves(name, n, count, colors, seed, length, width, spread, stem=False):
    """Kępka liści: wiele elips z żyłką narysowanych jedna na drugiej."""
    rng = np.random.default_rng(seed)
    Y, X = np.mgrid[0:n, 0:n] / n - 0.5
    rgb = np.ones((n, n, 3)) * np.mean(colors, 0)
    alpha = np.zeros((n, n))
    for i in range(count):
        r = spread * np.sqrt(rng.random()) * (1 - 0.35 * i / count)
        a = rng.random() * 2 * np.pi
        cx, cy = r * np.cos(a), r * np.sin(a)
        ang = a + rng.normal(0, 0.7)
        u = (X - cx) * np.cos(ang) + (Y - cy) * np.sin(ang)
        v = -(X - cx) * np.sin(ang) + (Y - cy) * np.cos(ang)
        L = length * rng.uniform(0.75, 1.2)
        half = width * L / length * np.sqrt(np.clip(1 - (u / L) ** 2, 0, 1)) * (1 - 0.35 * u / L)
        m = (np.abs(v) < half) & (np.abs(u) < L)
        shade = rng.uniform(0.7, 1.1) * (0.85 + 0.25 * (v[m] > 0)) * (1 - 0.3 * (np.abs(v[m]) < 0.003))
        t = rng.random()
        rgb[m] = (np.array(colors[0]) * (1 - t) + np.array(colors[1]) * t) * shade[:, None]
        alpha[m] = 1
    return save_image(name, rgb, alpha)


def leaves():
    return _leaves("liscie", 512, 95, [(0.36, 0.47, 0.14), (0.60, 0.68, 0.25)], 41, 0.075, 0.036, 0.42)


def fern():
    """Liść paproci: oś i pary listków zwężające się ku końcowi (rośnie w górę obrazka)."""
    n = 256
    Y, X = np.mgrid[0:n, 0:n] / n
    rgb = np.ones((n, n, 3)) * (0.33, 0.46, 0.15)
    alpha = np.zeros((n, n))
    t = 1 - Y                                   # 0 przy ziemi, 1 na czubku
    half = 0.46 * np.sin(np.clip(t * 1.02, 0, 1) ** 0.6 * np.pi) ** 0.8
    d = np.abs(X - 0.5)
    phase = ((t - d * 0.45) * 17) % 1
    m = (d < half) & (np.abs(phase - 0.5) < 0.40 * (1 - 0.6 * d / np.maximum(half, 1e-3)))
    m |= (d < 0.012) & (t < 0.97)
    alpha[m] = 1
    rgb *= (0.72 + 0.5 * t + 0.25 * (np.abs(phase - 0.5) < 0.1))[..., None]
    return save_image("paproc", rgb, alpha)


def grass():
    """Kępka trawy: kilkadziesiąt wygiętych źdźbeł."""
    n = 256
    rng = np.random.default_rng(5)
    Y, X = np.mgrid[0:n, 0:n] / n
    t = 1 - Y
    rgb = np.ones((n, n, 3)) * (0.42, 0.48, 0.19)
    alpha = np.zeros((n, n))
    for _ in range(46):
        x0, bend, top = rng.uniform(.25, .75), rng.normal(0, .28), rng.uniform(.45, .98)
        m = (np.abs(X - x0 - bend * t * t) < 0.013 * (1 - t / top)) & (t < top)
        rgb[m] = np.array([0.45, 0.52, 0.19]) * rng.uniform(.65, 1.25) * (0.6 + 0.5 * t[m])[:, None]
        alpha[m] = 1
    return save_image("trawa", rgb, alpha)
