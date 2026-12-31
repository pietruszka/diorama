"""Wypala wszystkie tekstury do PNG. Czysta matematyka na tablicach, bez węzłów proceduralnych."""
import os
import numpy as np
import config as cfg
from common import (load_image, save_image, spectral_noise, normal_map, blur, sample, smoothstep)


def lerp(a, b, t):
    return np.asarray(a) * (1 - t[..., None]) + np.asarray(b) * t[..., None]


SANDSTONE_MEAN = None   # średnia barwa kafla, potrzebna do dopasowania koloru ścian do wierzchów


def sandstone():
    """Piaskowiec 3 x 3 m: jasny i neutralny, drobne ziarno, płytkie wgłębienia, kilka dziurek.

    Bez regularnych prążków: warstwy i bruzdy są w geometrii, a barwę dają kolory wierzchołków.
    Druga mapa normalnych (szorstka, wykruszona) jest dla odsłoniętych wierzchów.
    """
    n = 1024
    base = spectral_noise(n, 2.4, 1, lo=2)
    grain = spectral_noise(n, 0.2, 2, lo=90)
    beds = spectral_noise(n, 2.0, 6, lo=2, stretch=(5, 1))                  # ledwo widoczne warstwowanie
    pits = smoothstep(0.90, 1.0, spectral_noise(n, 1.2, 4, lo=14))
    rgb = lerp((0.74, 0.715, 0.665), (0.88, 0.855, 0.80), base * 0.6 + beds * 0.4)
    rgb = rgb * (0.91 + 0.18 * grain[..., None])
    rgb *= 1 - 0.28 * pits[..., None]
    h = base * 4 + beds * 1.5 + grain * 0.35 - pits * 1.6
    knobs = spectral_noise(n, 1.7, 7, lo=5)
    rough = base * 4 + knobs * 6 + grain * 0.5 - smoothstep(.7, .95, spectral_noise(n, 1.3, 8, lo=9)) * 3
    global SANDSTONE_MEAN
    SANDSTONE_MEAN = rgb.mean((0, 1))
    return (save_image("piaskowiec", rgb), save_image("piaskowiec_normal", normal_map(h, 0.75), data=True),
            save_image("piaskowiec_wierzch_normal", normal_map(rough, 0.75), data=True))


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
