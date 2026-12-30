import os
import json
import numpy as np
from PIL import Image, ImageFilter

# Reads the photo next to this script and writes to build/ in the repo root, so
# a run never overwrites the saved wejscie/heightfield.npy
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(os.path.dirname(SRC_DIR), "build")
os.makedirs(OUT_DIR, exist_ok=True)

# Grid resolution: 480 x 360 (4 pixels per cm = 2.5 mm resolution)
GW, GH = 480, 360
# Board dimensions in cm
BW, BH = 120.0, 90.0

def box_blur_2d(arr, radius, passes=3):
    """Exact separable 2D Gaussian blur in pure numpy (float32)."""
    sigma = float(radius)
    if sigma <= 0.0:
        return arr.astype(np.float32)
    half = max(1, int(round(3.0 * sigma)))
    x = np.arange(-half, half + 1, dtype=np.float32)
    k = np.exp(-0.5 * (x / sigma) ** 2)
    k /= k.sum()
    # Convolve along axis 1 (X) with edge padding
    pad_x = np.pad(arr.astype(np.float32), ((0, 0), (half, half)), mode="edge")
    out_x = np.zeros_like(arr, dtype=np.float32)
    for i, w in enumerate(k):
        out_x += w * pad_x[:, i:i + arr.shape[1]]
    # Convolve along axis 0 (Y) with edge padding
    pad_y = np.pad(out_x, ((half, half), (0, 0)), mode="edge")
    out_y = np.zeros_like(arr, dtype=np.float32)
    for i, w in enumerate(k):
        out_y += w * pad_y[i:i + arr.shape[0], :]
    return out_y

def compute_heightfield():
    # 1. Load exact 4:3 cropped reference image matching generate_template.py
    im_full = Image.open(os.path.join(SRC_DIR, "zdjecie-wzorcowe.jpg")).convert("RGB")
    crop = im_full.crop((130, 99, 1022, 768))
    im_grid = crop.resize((GW, GH), Image.Resampling.LANCZOS)
    rgb = np.array(im_grid, dtype=np.float32) / 255.0
    R, G, B = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    # Luminance, saturation, and greenness
    lum = 0.299 * R + 0.587 * G + 0.114 * B
    cmax = np.maximum(np.maximum(R, G), B)
    cmin = np.minimum(np.minimum(R, G), B)
    sat = np.where(cmax > 1e-5, (cmax - cmin) / (cmax + 1e-5), 0.0)
    green_excess = G - 0.5 * (R + B)
    warm_excess = R - B

    # Coordinate grids in cm (x: 0..120, y: 0..90)
    xs = np.linspace(0.5 * BW / GW, BW - 0.5 * BW / GW, GW, dtype=np.float32)
    ys = np.linspace(0.5 * BH / GH, BH - 0.5 * BH / GH, GH, dtype=np.float32)
    X, Y = np.meshgrid(xs, ys)

    # 2. Pixel-level rock classification:
    # Sandstone rocks are bright-to-mid grey/warm-grey, low saturation, low greenness
    # Forest trees/moss have high green_excess or dark low lum
    # Dirt paths have warm_excess > 0.12 and moderate lum, located in outer ring
    rock_lum = np.clip((lum - 0.22) / 0.42, 0.0, 1.0)
    not_green = np.clip((0.038 - green_excess) / 0.045, 0.0, 1.0)
    not_saturated = np.clip((0.28 - sat) / 0.16, 0.0, 1.0)
    rock_raw = rock_lum * not_green * not_saturated

    # Suppress outer perimeter (forest + dirt paths) using a smooth spatial rock-zone mask
    # Define the rock massif footprint using smooth union of ellipses matching debug_grid.png
    def gauss2d(x0, y0, sx, sy, amp=1.0, angle_deg=0.0):
        th = np.deg2rad(angle_deg)
        dx = X - x0
        dy = Y - y0
        xr = dx * np.cos(th) + dy * np.sin(th)
        yr = -dx * np.sin(th) + dy * np.cos(th)
        return amp * np.exp(-0.5 * ((xr / sx) ** 2 + (yr / sy) ** 2))

    # Broad rock-massif envelope (defines max possible height in cm across the board)
    # Central core reaches 10 cm, East/NW/NE reach 8.5-9.5 cm, West reaches 7.5-8.5 cm, outer boulders 3-5 cm
    env = np.zeros((GH, GW), dtype=np.float32)
    # Central highest summit region (X=35..67, Y=24..64)
    env = np.maximum(env, gauss2d(56.0, 39.0, 18.0, 16.0, 10.2, -10))
    env = np.maximum(env, gauss2d(45.0, 44.0, 15.0, 16.0, 9.5, 10))
    env = np.maximum(env, gauss2d(53.0, 56.0, 13.0, 11.0, 9.2, 0))
    # NW upper massif (X=28..56, Y=13..27)
    env = np.maximum(env, gauss2d(43.0, 20.5, 15.0, 8.0, 9.0, -8))
    # NE detached peak (X=60..76, Y=10..21)
    env = np.maximum(env, gauss2d(68.5, 15.5, 9.0, 6.0, 9.3, -15))
    # West massif (X=10..33, Y=26..62)
    env = np.maximum(env, gauss2d(22.0, 40.0, 11.5, 14.0, 8.6, 8))
    env = np.maximum(env, gauss2d(19.0, 54.0, 10.0, 9.5, 7.6, -10))
    env = np.maximum(env, gauss2d(10.5, 58.0, 7.0, 7.5, 5.2, 0)) # outer SW boulders
    # East massif - north & middle (X=70..105, Y=22..58)
    env = np.maximum(env, gauss2d(85.0, 33.0, 15.0, 11.0, 9.6, 12))
    env = np.maximum(env, gauss2d(93.0, 48.0, 13.0, 11.0, 9.0, -10))
    env = np.maximum(env, gauss2d(107.0, 39.0, 6.5, 6.0, 6.4, 0)) # far-east outcrop
    # South-East massif below southern boardwalk (X=62..100, Y=58..75)
    env = np.maximum(env, gauss2d(77.0, 65.5, 12.0, 9.0, 8.5, 8))
    env = np.maximum(env, gauss2d(91.0, 68.5, 10.0, 7.5, 7.4, -10))
    env = np.maximum(env, gauss2d(66.5, 65.0, 7.5, 7.5, 7.8, 0))
    # Small northern scattered boulders
    env = np.maximum(env, gauss2d(48.0, 9.0, 5.5, 3.8, 4.2, 15))
    env = np.maximum(env, gauss2d(95.5, 18.5, 5.0, 3.5, 4.4, 25))
    env = np.maximum(env, gauss2d(57.5, 74.5, 4.5, 3.8, 3.8, 0))

    # Rock-zone spatial mask (0 in outer forest, 1 inside rock field)
    zone_mask = np.clip((env - 1.2) / 3.5, 0.0, 1.0)

    # 3. Extract multi-scale rock relief from the photo:
    # Fine rock blocks vs crevices:
    rock_clean = rock_raw * zone_mask
    rock_med = box_blur_2d(rock_clean, radius=3.5)
    rock_broad = box_blur_2d(rock_clean, radius=10.0)

    # Deep crevices inside rock massif have low luminance
    dark_crevice = np.clip((0.30 - lum) / 0.24, 0.0, 1.0) * zone_mask
    crevice_smooth = box_blur_2d(dark_crevice, radius=2.8)

    # Combine envelope + rock presence - crevice carving
    # Inside rock blocks: height approaches env * (0.65 + 0.35 * rock_med)
    # Inside crevices: height drops significantly (by ~3.5-4.5 cm)
    rock_support = np.clip(rock_med * 1.45 + rock_broad * 0.55, 0.0, 1.0)
    rock_support = box_blur_2d(rock_support, radius=2.2)

    # Base forest floor gentle undulation (0.2 to 1.4 cm)
    forest_base = (
        0.35
        + 0.45 * np.clip(env / 6.0, 0.0, 1.0)
        + 0.25 * np.sin(X * 0.08) * np.cos(Y * 0.09)
    )
    forest_base = np.clip(forest_base, 0.15, 1.4)

    # Combine into raw terrain height
    Z = forest_base + (env - forest_base) * np.power(rock_support, 0.72)

    # Carve crevices explicitly where photo is dark inside rock zone
    Z = Z - 3.6 * crevice_smooth * np.clip(env / 8.0, 0.3, 1.0)

    # Carve main boardwalk channels cleanly so contours follow the corridors!
    def carve_polyline(pts, half_width_cm, target_h_list):
        """Pull Z toward target_h along a polyline corridor (smooth canyon)."""
        nonlocal Z
        dist_min = np.full((GH, GW), 1e6, dtype=np.float32)
        h_near = np.zeros((GH, GW), dtype=np.float32)
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            h1, h2 = target_h_list[i], target_h_list[i + 1]
            vx, vy = x2 - x1, y2 - y1
            l2 = vx * vx + vy * vy + 1e-6
            t = np.clip(((X - x1) * vx + (Y - y1) * vy) / l2, 0.0, 1.0)
            px = x1 + t * vx
            py = y1 + t * vy
            d = np.sqrt((X - px) ** 2 + (Y - py) ** 2)
            mask = d < dist_min
            dist_min = np.where(mask, d, dist_min)
            h_near = np.where(mask, h1 + t * (h2 - h1), h_near)
        w = np.exp(-0.5 * (dist_min / half_width_cm) ** 2)
        # Only pull down if terrain is higher than boardwalk + margin, or gently blend
        Z = Z * (1.0 - 0.78 * w) + h_near * (0.78 * w)

    # Northern boardwalk (NW platform -> NE exit)
    carve_polyline(
        [(22.0, 21.5), (26.0, 24.0), (34.0, 26.5), (40.5, 28.0), (47.0, 26.0), (53.5, 27.0), (60.0, 21.5), (66.5, 22.5), (70.5, 24.0), (75.5, 19.0), (79.5, 14.0)],
        half_width_cm=2.1,
        target_h_list=[4.5, 4.3, 4.0, 3.8, 4.2, 4.2, 4.5, 4.2, 3.8, 2.8, 1.8],
    )
    # Western boardwalk (junction -> south exit)
    carve_polyline(
        [(40.5, 28.0), (38.0, 34.5), (32.0, 38.0), (30.0, 45.0), (28.5, 52.0), (30.0, 58.0), (31.0, 61.5), (36.0, 63.5), (38.5, 69.0), (40.5, 73.0)],
        half_width_cm=2.1,
        target_h_list=[3.8, 3.8, 3.6, 3.4, 3.2, 3.0, 2.8, 2.5, 2.0, 1.3],
    )
    # Central-East & Southern boardwalk (junction -> SE platform)
    carve_polyline(
        [(70.5, 24.0), (69.0, 32.0), (68.0, 40.0), (66.5, 48.0), (66.5, 51.5), (72.5, 54.5), (79.0, 56.5), (86.0, 58.0), (91.0, 59.5), (94.0, 63.0), (101.0, 65.0), (108.5, 66.5)],
        half_width_cm=2.0,
        target_h_list=[3.8, 3.6, 3.5, 3.4, 3.4, 3.5, 3.6, 3.7, 3.7, 3.6, 3.6, 3.5],
    )

    # Smooth for cartographic clarity (clean, readable contour lines without pixel noise!)
    Z = box_blur_2d(Z, radius=3.2)

    # Normalize so outer perimeter smoothly reaches 0.0-0.5 cm and highest summit reaches 10.0 cm
    # Taper very slightly near board edges (0..3 cm from border) so frame edge sits cleanly at 0-1 cm
    edge_dist = np.minimum(np.minimum(X, BW - X), np.minimum(Y, BH - Y))
    edge_factor = np.clip(edge_dist / 5.0, 0.2, 1.0)
    Z = Z * (0.35 + 0.65 * edge_factor)

    z_min = np.percentile(Z, 2)
    z_max = np.max(Z)
    Z = (Z - z_min) / (z_max - z_min) * 10.0
    Z = np.clip(Z, 0.0, 10.0)

    # Final very light polish blur so contours are silky smooth
    Z = box_blur_2d(Z, radius=1.5)
    Z = np.clip(Z / np.max(Z) * 10.0, 0.0, 10.0)

    np.save(os.path.join(OUT_DIR, "heightfield.npy"), Z)
    print(f"Heightfield saved: shape={Z.shape}, min={Z.min():.2f}, max={Z.max():.2f}, mean={Z.mean():.2f}")

    # Quick preview with hypsometric colors + hillshade + 1cm contour overlay
    # Hypsometric color ramp (0..10 cm):
    # 0-2 cm: lush forest greens (#d8ead0 -> #a8d098)
    # 2-4 cm: warm yellow-green / ochre (#dce29e -> #f2df9b)
    # 4-6 cm: warm sand / light tan (#f2c97d -> #e8a75d)
    # 6-8 cm: terracotta / rock brown (#d97e4a -> #b85838)
    # 8-10 cm: high peak umber / crisp pale summit (#8f3d2e -> #f7efe8)
    stops = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0])
    colors = np.array([
        [203, 227, 188],  # 0 cm: soft forest green
        [182, 217, 165],  # 1 cm: forest green
        [214, 228, 162],  # 2 cm: yellow-green (XPS layer 1 top)
        [240, 232, 160],  # 3 cm: pale yellow
        [246, 212, 134],  # 4 cm: warm sand (XPS layer 2 top)
        [240, 179, 102],  # 5 cm: amber
        [226, 138,  84],  # 6 cm: warm terracotta (XPS layer 3 top)
        [204,  98,  68],  # 7 cm: rust
        [174,  72,  58],  # 8 cm: deep rock red-brown (XPS layer 4 top)
        [146,  62,  60],  # 9 cm: dark peak
        [238, 228, 222],  # 10 cm: summit highlight
    ], dtype=np.float32)

    img_out = np.zeros((GH, GW, 3), dtype=np.float32)
    for c in range(3):
        img_out[:, :, c] = np.interp(Z, stops, colors[:, c])

    # Subtle NW hillshade
    gy, gx = np.gradient(Z, BH / GH, BW / GW)
    # Light from NW (azimuth 315 deg, altitude 45 deg)
    slope = np.arctan(np.hypot(gx, gy) * 1.4)
    aspect = np.arctan2(-gx, gy)
    az = np.deg2rad(315.0)
    alt = np.deg2rad(45.0)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(0.84 + 0.24 * (shade - 0.5), 0.72, 1.12)
    img_out = np.clip(img_out * shade[:, :, None], 0, 255).astype(np.uint8)

    # Draw simple pixel contours just for this debug check
    for level in range(1, 10):
        above = Z >= level
        edge = (
            (above != np.roll(above, 1, axis=0)) |
            (above != np.roll(above, 1, axis=1))
        )
        edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = False
        if level % 2 == 0:
            img_out[edge] = [55, 30, 20]
        else:
            img_out[edge] = [110, 80, 65]

    prev = Image.fromarray(img_out).resize((960, 720), Image.Resampling.LANCZOS)
    prev.save(os.path.join(OUT_DIR, "debug_heightfield.png"))
    print("Saved debug_heightfield.png")

if __name__ == "__main__":
    compute_heightfield()
