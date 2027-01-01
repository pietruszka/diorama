"""Miejsca, z których kapie: krawędzie okapów nad przejściami. Zapis do krople.json (oś X i Z jak w przeglądarce).

Woda spływa po czapie i odrywa się na jej dolnej krawędzi, więc szukamy punktów, nad którymi wisi skała,
a krok dalej jest już niebo. Najchętniej nad kałużą, bo tam widać kręgi.
"""
import json
import os
import bpy
import numpy as np
import config as cfg
import floor
from mathutils import Vector
from mathutils.bvhtree import BVHTree

MIN_DROP, MAX_DROP, SPACING, LIMIT = 1.0, 9.0, 1.7, 90


def save(f):
    me = bpy.data.objects["skaly"].data
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    tree = BVHTree.FromPolygons(v.reshape(-1, 3).tolist(), [tuple(p.vertices) for p in me.polygons])
    up, n = Vector((0, 0, 1)), floor.X.shape

    def roof(i, j):
        """Wysokość skały nad komórką albo None, gdy nad nią jest niebo."""
        bx, by = cfg.to_blender(floor.X[i, j], floor.Y[i, j])
        hit = tree.ray_cast(Vector((bx, by, f["surface"][i, j] + .05)), up)
        return None if hit[0] is None else hit[0].z - f["surface"][i, j]
    free = (f["passage"] > .3) & (f["near"] > .08) & (f["near"] < 1.6)
    cells = np.argwhere(free)
    cells = cells[np.random.default_rng(91).permutation(len(cells))]
    wet = f["depth"][cells[:, 0], cells[:, 1]] > .004
    out = []
    for i, j in np.vstack([cells[wet], cells[~wet]]):            # najpierw nad wodą
        if len(out) >= LIMIT or any(np.hypot(floor.X[i, j] - p[0], floor.Y[i, j] - p[1]) < SPACING for p in out):
            continue
        h = roof(i, j)
        if h is None or not MIN_DROP < h < MAX_DROP:
            continue
        around = [(i + a, j + b) for a, b in ((0, 2), (0, -2), (2, 0), (-2, 0)) if 0 <= i + a < n[0] and 0 <= j + b < n[1]]
        if any(roof(*q) is None for q in around):
            out.append((floor.X[i, j], floor.Y[i, j], f["surface"][i, j], h, f["depth"][i, j] > .004))
    drips = [dict(x=round(float(x) - cfg.W / 2, 2), z=round(float(y) - cfg.H / 2, 2), y=round(float(z), 3),
                  top=round(float(z + h), 3), water=bool(w)) for x, y, z, h, w in out]
    json.dump(drips, open(os.path.join(cfg.TEX, "krople.json"), "w"))
    print("KROPLE:", len(drips), "nad wodą:", sum(d["water"] for d in drips), "wysokość:", np.percentile([d["top"] - d["y"] for d in drips], [0, 50, 100]).round(1))
