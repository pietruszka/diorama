"""Rendery kontrolne z zapisanej sceny: z góry, z ukosa, z poziomu oczu i porównanie ze zdjęciem.

    blender -b wynik/diorama.blend -P blender/render.py [-- gora ukos oczy ...]
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy                     # noqa: E402
import numpy as np             # noqa: E402
from mathutils import Vector   # noqa: E402
import config as cfg           # noqa: E402
from common import load_image  # noqa: E402

EYE = 1.7


def node(name, up=EYE):
    x, y, z = cfg.DECK_NODES[name]
    return (*cfg.to_blender(x, y), z + up)


def at(x, y, z):
    return (*cfg.to_blender(x, y), z)


VIEWS = {   # nazwa: (kamera, cel, ogniskowa w mm albo None dla rzutu z góry)
    "gora": ((0, 0, 120), (0, 0, 0), None),
    "ukos": ((-52, -92, 62), (0, -4, 0), 32),
    "oczy-start": (at(22.2, 21.2, 4.4 + EYE), at(34, 26.0, 5.4), 22),
    "oczy-srodek": (node("E"), at(69.6, 36, 5.6), 22),
    "oczy-wschod": (node("R"), at(90, 57.9, 5.8), 22),
    "oczy-las": (at(113.5, 32, 3.0), at(108, 20, 3.0), 22),
    "oczy-szczelina": (at(61.8, 70, 3.0), at(61.6, 58, 4.2), 22),
}


def setup():
    sc = bpy.context.scene
    sun = bpy.data.objects.new("slonce", bpy.data.lights.new("slonce", "SUN"))
    sun.data.energy, sun.data.color, sun.data.angle = 4.2, (1, .93, .82), .02
    sun.rotation_euler = (np.radians(42), 0, np.radians(-35))
    sc.collection.objects.link(sun)
    w = bpy.data.worlds.new("niebo")
    w.use_nodes = True
    bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (.66, .74, .86, 1)
    bg.inputs[1].default_value = .6
    sc.world = w
    cam = bpy.data.objects.new("kamera", bpy.data.cameras.new("kamera"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = .3
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 88
    sc.eevee.taa_render_samples = 32
    return sc, cam


def main():
    names = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    names = names or list(VIEWS)
    sc, cam = setup()
    for name in names:
        pos, target, lens = VIEWS[name]
        cam.location = pos
        cam.rotation_euler = (Vector(target) - Vector(pos)).to_track_quat("-Z", "Y").to_euler()
        sc.render.resolution_x, sc.render.resolution_y = (1600, 1000)
        if lens is None:
            cam.data.type, cam.data.ortho_scale = "ORTHO", cfg.W + 12
            cam.rotation_euler = (0, 0, 0)
            sc.render.resolution_x, sc.render.resolution_y = 1584, 1224
        else:
            cam.data.type, cam.data.lens = "PERSP", lens
        cam.data.clip_end = 600
        sc.render.filepath = os.path.join(cfg.OUT, f"render-{name}.jpg")
        bpy.ops.render.render(write_still=True)
    if "gora" in names:
        compare(sc)


def compare(sc):
    """Zdjęcie i render obok siebie, ten sam wycinek planszy."""
    x0, y0, x1, y1 = cfg.PHOTO_CROP
    photo = load_image(cfg.INPUT + "/zdjecie-wzorcowe.jpg")[y0:y1, x0:x1]
    ren = load_image(os.path.join(cfg.OUT, "render-gora.jpg"))[72:-72, 72:-72]   # 12 px na metr
    w, h = 960, 720

    def fit(a):
        yy = (np.arange(h) * a.shape[0] / h).astype(int)
        xx = (np.arange(w) * a.shape[1] / w).astype(int)
        return a[yy][:, xx]
    both = np.concatenate([fit(photo), np.ones((h, 12, 4), np.float32), fit(ren)], 1)
    im = bpy.data.images.new("por", both.shape[1], h)
    im.pixels.foreach_set(both[::-1].astype(np.float32).ravel())
    im.file_format = "JPEG"
    im.filepath_raw = os.path.join(cfg.OUT, "porownanie-ze-zdjeciem.jpg")
    im.save()


main()
