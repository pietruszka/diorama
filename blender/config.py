"""Stałe całego projektu: wymiary, ścieżki plików, przebieg kładki i ścieżek.

UKŁADY WSPÓŁRZĘDNYCH (najczęstsze źródło pomyłek):
  mapa     x: 0..120 w prawo, y: 0..90 W DÓŁ   (jak piksele obrazka i heightfield.npy)
  Blender  X w prawo, Y w głąb (północ), Z w górę; środek dioramy = (0, 0)
  three.js x w prawo, y w górę, z do widza (południe)
Skala: 1 cm dioramy = 1 m = 1 jednostka.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT = os.path.join(ROOT, "wejscie")
# DIORAMA_WYNIK=folder: przebieg próbny do osobnego folderu, bez ruszania gotowych plików
TRIAL = os.environ.get("DIORAMA_WYNIK")
OUT = os.path.abspath(TRIAL) if TRIAL else os.path.join(ROOT, "wynik")                             # .blend, .glb i rendery
TEX = os.path.join(OUT, "tekstury") if TRIAL else os.path.join(ROOT, "build", "tekstury")          # PNG, poza gitem

W, H = 120.0, 90.0                 # rozmiar planszy w metrach
PHOTO_CROP = (130, 99, 1022, 768)  # ten sam kadr, z którego powstała mapa wysokości
SEED = 7


def to_blender(x, y):
    """Mapa -> Blender: środek planszy do zera, oś Y odwrócona."""
    return x - W / 2, H / 2 - y


# --- Kładka --------------------------------------------------------------------------
DECK_WIDTH = 1.8
# węzeł: (x, y, wysokość pokładu). Przebieg odczytany ze zdjęcia, wysokości z mapy.
DECK_NODES = {
    "NW": (24.2, 22.95, 4.4), "A": (39.3, 28.2, 3.9), "B": (46.5, 26.4, 4.1),
    "C": (53.6, 26.8, 4.2), "D": (60.0, 20.9, 4.4), "E": (70.8, 24.0, 3.8),
    "F": (78.6, 15.6, 2.6),
    "G": (37.2, 34.3, 3.8), "H": (31.6, 37.6, 3.6), "I": (30.3, 45.0, 3.4),
    "J": (28.7, 51.0, 3.2), "K": (30.6, 59.4, 2.9), "L": (35.6, 61.8, 2.6),
    "M": (39.6, 70.0, 2.1),
    "O": (69.6, 36.0, 3.6), "P": (67.2, 44.5, 3.5), "Q": (67.0, 50.6, 3.4),
    "R": (76.5, 55.3, 3.6), "S": (90.0, 57.9, 3.7), "T": (93.3, 61.9, 3.6),
    "SE": (106.9, 65.1, 3.5),
}
DECK_EDGES = [
    ("NW", "A"), ("A", "B"), ("B", "C"), ("C", "D"), ("D", "E"), ("E", "F"),
    ("A", "G"), ("G", "H"), ("H", "I"), ("I", "J"), ("J", "K"), ("K", "L"), ("L", "M"),
    ("E", "O"), ("O", "P"), ("P", "Q"), ("Q", "R"), ("R", "S"), ("S", "T"), ("T", "SE"),
]
# Platforma: środek, szerokość, długość, obrót w stopniach (na mapie, zgodnie z zegarem),
# węzeł kładki, który do niej dochodzi, i schody (krawędź, przesunięcie od jej środka).
TERRACES = [
    dict(center=(21.9, 20.8), size=(5.2, 6.8), angle=0, node="NW", stairs=[("N", 1.2)]),
    dict(center=(108.9, 66.6), size=(4.6, 5.8), angle=13, node="SE",
         stairs=[("N", 0.0), ("S", 0.0)]),
]
# Końce kładki, z których schodzi się schodami na ziemię.
DECK_EXITS = ["F", "M"]

# --- Ziemne ścieżki (szerokość ok. 2,4 m) ----------------------------------------------
PATHS = [
    [(0, 18.5), (7, 18.5), (14, 15.2), (22.9, 12.6), (27.5, 10.6), (36, 9), (41, 11), (45, 13.4)],
    [(88, 0), (87, 6), (84.5, 11), (80.8, 13.2)],
    [(84.5, 11), (91, 12.2), (98, 12), (104, 15.5), (107.5, 21), (111.5, 28), (114.3, 36),
     (115.2, 46), (113.8, 56), (110.5, 60.8), (112.6, 63.6), (113, 68), (108.5, 73.6)],
    [(40.6, 73), (38, 77), (31, 82), (27, 90)],
    [(40.6, 73), (48, 76.5), (55, 80), (60, 86), (61.5, 90)],
    [(55, 80), (62, 82), (68, 79.8), (77, 78.2), (82, 81.8), (92, 81.5), (101, 79.5), (108.5, 73.6)],
    [(0, 72), (8, 73.5), (16, 74), (26, 72), (33, 75.2), (40.6, 73)],
    [(101, 79.5), (95, 84), (90, 90)],
    # krótkie zejście do szczeliny między skałami (punkt widokowy "szczelina")
    [(62, 82), (62.8, 75), (61.6, 70), (61.7, 65), (62.4, 58)],
]
PATH_WIDTH = 2.4
# Głaz z punktu widokowego o mchu: numer na liście ROCKS, środek i promień plamy mchu
MOSSY_ROCK = 9
MOSSY_SPOT = (47.6, 9.2, 5.0)
