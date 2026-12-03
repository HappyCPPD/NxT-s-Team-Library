"""Render the terrain view from the flag position (47.75 N, 12.35 E).

Steps:
  1. Lock lat/lon to the flag values and re-fit only the camera angles
     (heading, pitch, roll) against the photo, reusing refine.py's scorer.
  2. Render a full-resolution colour view from the 1-arcsec Copernicus DEM
     with sun shading, snow/rock/forest colours, a valley fog layer and haze.
  3. Write the render, a side-by-side, and a ridge-edge overlay on the photo.

Usage:  python3 render_exact.py [--alt 10668] [--focal 25] [--no-fit]
"""
import argparse
import json
import os

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy.ndimage import (binary_dilation, binary_erosion, binary_opening,
                           gaussian_filter, map_coordinates)
from scipy.optimize import minimize

import terrain as t

LAT, LON = 47.75, 12.35          # flag coordinates
SENSOR_MM = 34.6                 # matches refine.py: focal_px = W * focal_mm / 34.6
OUT = os.path.join(t.BASE, "out")
W, H = 2016, 1512                # half of the 4032x3024 photo
R_EFF = t.R_EFF


def fit_angles(alt, focal_mm, start):
    import refine as r  # reuses the photo, mask and NCC scorer from the solve
    focal = r.SW * focal_mm / SENSOR_MM

    def cost(x):
        return r.ncc([LAT, LON, *x], alt, focal)

    simplex = np.array([start] + [start + d for d in np.diag([2.0, 1.0, 1.0])])
    res = minimize(cost, start, method="Nelder-Mead",
                   options={"initial_simplex": simplex, "maxfev": 300, "xatol": 1e-3, "fatol": 1e-4})
    return res.x, -res.fun


def load_points():
    """Full-res DEM points south of the camera (what the camera can see)."""
    rows = []
    for lon in (11, 12):
        path = f"{t.BASE}/dem/Copernicus_DSM_COG_10_N47_00_E0{lon}_00_DEM.tif"
        rows.append(np.asarray(Image.open(path), dtype=np.float32))
    dem = np.hstack(rows)                       # 3600 x 7200, 1 arcsec
    n = dem.shape[0]
    lats = 48 - (np.arange(n) + 0.5) / n
    lons = 11 + 2 * (np.arange(dem.shape[1]) + 0.5) / dem.shape[1]
    r0, r1 = np.searchsorted(-lats, [-47.735, -47.0])
    dem, lats = dem[r0:r1], lats[r0:r1]

    # Sun shading (morning sun from the south-east) on the full grid
    dy = 111320 / 3600
    dx = dy * np.cos(np.radians(47.4))
    gy, gx = np.gradient(gaussian_filter(dem, 0.7), dy, dx)
    nx, ny, nz = -gx, gy, np.ones_like(dem)
    norm = np.sqrt(nx**2 + ny**2 + nz**2)
    az, el = np.radians(135), np.radians(38)
    lit = np.clip((nx * np.sin(az) * np.cos(el) + ny * np.cos(az) * np.cos(el) + nz * np.sin(el)) / norm, 0, 1)
    slope = 1 - nz / norm                       # 0 flat .. 1 vertical
    lon_g, lat_g = np.meshgrid(lons, lats)
    return lat_g.ravel(), lon_g.ravel(), dem.ravel(), lit.ravel(), slope.ravel()


def colourise(z, lit, slope, fog_level):
    rock = np.array([0.42, 0.39, 0.36])
    forest = np.array([0.16, 0.22, 0.15])
    snow = np.array([0.97, 0.98, 1.00])
    shadow_snow = np.array([0.55, 0.62, 0.75])

    snowiness = np.clip((z - 1700) / 400, 0, 1) * np.clip(1.25 - slope * 2.2, 0, 1)
    forestness = np.clip((1900 - z) / 300, 0, 1)
    base = rock * (1 - forestness[:, None]) + forest * forestness[:, None]
    light = (0.25 + 0.75 * lit)[:, None]
    snow_col = shadow_snow + (snow - shadow_snow) * lit[:, None] ** 1.5
    col = base * light * (1 - snowiness[:, None]) + snow_col * snowiness[:, None]

    fog = z < fog_level
    col[fog] = np.array([0.86, 0.86, 0.88])  # valley cloud deck
    return col


def patchy_fog(lat, lon, base, spread=450, seed=7):
    """Fog-top height that varies smoothly in space, so some valleys stay clear."""
    rng = np.random.default_rng(seed)
    noise = gaussian_filter(rng.standard_normal((160, 320)), 6)
    noise /= noise.std()
    i = ((47.735 - lat) / 0.735 * 159).clip(0, 159)
    j = ((lon - 11) / 2 * 319).clip(0, 319)
    return base + spread * map_coordinates(noise, [i, j], order=1).astype(np.float32)


def render(alt, focal_mm, heading, down, roll, fog_level=1150, snow_only=False):
    lat, lon, z, lit, slope = load_points()
    if snow_only:  # flat black below fog_level, lit terrain above: used for ridge outlines
        keep = z > fog_level
        lat, lon, z, lit = lat[keep], lon[keep], z[keep], lit[keep]
        zf = z
        col = np.repeat((0.3 + 0.7 * lit)[:, None], 3, 1)
    else:
        fog_top = patchy_fog(lat, lon, fog_level)
        zf = np.maximum(z, fog_top)  # fog deck hides some valley floors, as in the photo
        col = colourise(z, lit, slope, fog_top)

    focal = W * focal_mm / SENSOR_MM
    east = (lon - LON) * 111320 * np.cos(np.radians(LAT))
    north = (lat - LAT) * 111320
    up = zf - alt - (east**2 + north**2) / (2 * R_EFF)
    h, p, r = np.radians([heading, down, roll])
    fh = east * np.sin(h) + north * np.cos(h)
    right = east * np.cos(h) - north * np.sin(h)
    depth = fh * np.cos(p) - up * np.sin(p)
    cu = fh * np.sin(p) + up * np.cos(p)
    ok = depth > 2000
    u0, v0 = right[ok] / depth[ok], -cu[ok] / depth[ok]
    u = focal * (u0 * np.cos(r) - v0 * np.sin(r)) + W / 2
    v = focal * (u0 * np.sin(r) + v0 * np.cos(r)) + H / 2
    d, c = depth[ok], col[ok]
    inside = (u > -4) & (u < W + 4) & (v > -4) & (v < H + 4)
    u, v, d, c = u[inside], v[inside], d[inside], c[inside]

    # Aerial perspective: blend to haze with distance
    haze_col = np.array([0.80, 0.83, 0.88])
    k = (1 - np.exp(-d / 70000))[:, None] * 0.85
    c = c * (1 - k) + haze_col * k

    # Painter's algorithm, far to near; splat size grows as terrain gets closer
    order = np.argsort(-d)
    u, v, d, c = u[order], v[order], d[order], c[order]
    img = np.zeros((H, W, 3), np.float32)
    zbuf = np.zeros((H, W), bool)
    size = np.clip(np.ceil(31 * focal / d) + 1, 2, 6).astype(int)
    ui, vi = u.astype(int), v.astype(int)
    for dx in range(6):
        for dy in range(6):
            m = (size > dx) & (size > dy)
            x, y = ui[m] + dx, vi[m] + dy
            g = (x >= 0) & (x < W) & (y >= 0) & (y < H)
            img[y[g], x[g]] = c[m][g]
            zbuf[y[g], x[g]] = True

    # Sky gradient behind everything not covered by terrain
    yy = np.arange(H)[:, None] / H
    sky = np.stack([0.10 + 0.70 * yy, 0.17 + 0.66 * yy, 0.38 + 0.52 * yy], -1) * np.ones((1, W, 1))
    horizon = H / 2 + focal * np.tan(np.radians(-down + np.degrees(np.arccos(R_EFF / (R_EFF + alt)))))
    below = np.arange(H)[:, None] > horizon
    sky = np.where(below[..., None], haze_col, sky)
    img = np.where(zbuf[..., None], img, sky)
    return np.clip(img, 0, 1), zbuf


def outputs(img, mask, params, ridge_mask):
    os.makedirs(OUT, exist_ok=True)
    render_im = Image.fromarray((img * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    render_im.save(f"{OUT}/render_exact.png")

    photo = ImageOps.exif_transpose(Image.open(t.PHOTO).convert("RGB")).resize((W, H), Image.LANCZOS)

    side = Image.new("RGB", (W * 2, H))
    side.paste(photo, (0, 0))
    side.paste(render_im, (W, 0))
    side.resize((W, H // 2), Image.LANCZOS).save(f"{OUT}/side_by_side.png")

    # Ridge-line overlay: outline of the snow-covered terrain (fog-free pass) on the photo
    cover = binary_opening(ridge_mask, iterations=2)
    edge = binary_dilation(cover & ~binary_erosion(cover, iterations=2))
    ov = np.asarray(photo).copy()
    ov[edge] = (ov[edge] * 0.25 + np.array([255, 40, 200]) * 0.75).astype(np.uint8)
    Image.fromarray(ov).save(f"{OUT}/overlay_edges.png")

    blend = Image.blend(photo, render_im, 0.5)
    blend.save(f"{OUT}/blend_50.png")
    json.dump(params, open(f"{OUT}/render_exact.json", "w"), indent=2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--alt", type=float, default=10668)   # FL350
    ap.add_argument("--focal", type=float, default=25)
    ap.add_argument("--no-fit", action="store_true")
    a = ap.parse_args()

    # Best refine.py fit at FL350 (out/history/refine.log) as the starting pose
    angles = np.array([174.6023, -0.6636, -4.1881])
    score = None
    if not a.no_fit:
        angles, score = fit_angles(a.alt, a.focal, angles)
        print("fitted heading/down/roll", np.round(angles, 3), "ncc", round(score, 4))
    img, mask = render(a.alt, a.focal, *angles)
    _, ridge_mask = render(a.alt, a.focal, *angles, fog_level=1700, snow_only=True)
    outputs(img, mask, ridge_mask=ridge_mask, params={"lat": LAT, "lon": LON, "alt_m": a.alt, "focal_mm_35eq": a.focal,
                        "heading": float(angles[0]), "down": float(angles[1]), "roll": float(angles[2]),
                        "ncc": score})
    print("wrote", OUT)
