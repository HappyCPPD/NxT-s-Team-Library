import os
import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = None
BASE = os.path.dirname(os.path.abspath(__file__))
PHOTO = os.path.join(BASE, "..", "2024.JPG")
CACHE = f"{BASE}/dem/mosaic_11_13_3s.npy"
STEP = 3  # 3 arcsec
W, H = 1008, 756
FOCAL = 2797 / 4  # 24 mm equivalent at quarter resolution
R_EFF = 6371000 * 7 / 6


def load_dem():
    if os.path.exists(CACHE):
        return np.load(CACHE)
    tiles = []
    for lon in (11, 12):
        path = f"{BASE}/dem/Copernicus_DSM_COG_10_N47_00_E0{lon}_00_DEM.tif"
        tiles.append(np.asarray(Image.open(path), dtype=np.float32)[::STEP, ::STEP])
    dem = np.hstack(tiles)
    np.save(CACHE, dem)
    return dem


def grid(dem):
    rows, cols = dem.shape
    lats = 48 - (np.arange(rows) + 0.5) / rows
    lons = 11 + 2 * (np.arange(cols) + 0.5) / cols
    return lats, lons


def shade(dem, sun_az=125, sun_el=40):
    dy = 111320 * STEP / 3600
    dx = dy * np.cos(np.radians(47.5))
    gy, gx = np.gradient(dem, dy, dx)
    # rows run south, so north-facing gradient flips sign
    nx, ny, nz = -gx, gy, np.ones_like(dem)
    norm = np.sqrt(nx**2 + ny**2 + nz**2)
    az, el = np.radians(sun_az), np.radians(sun_el)
    sx, sy, sz = np.sin(az) * np.cos(el), np.cos(az) * np.cos(el), np.sin(el)
    return np.clip((nx * sx + ny * sy + nz * sz) / norm, 0, 1)


def project(dem, lats, lons, lat, lon, alt, heading, down, roll):
    lon_grid, lat_grid = np.meshgrid(lons, lats)
    east = (lon_grid - lon) * 111320 * np.cos(np.radians(lat))
    north = (lat_grid - lat) * 111320
    up = dem - alt - (east**2 + north**2) / (2 * R_EFF)
    h, p, r = np.radians([heading, down, roll])
    fx, fy = np.sin(h), np.cos(h)
    rx, ry = np.cos(h), -np.sin(h)
    forward_h = east * fx + north * fy
    right = east * rx + north * ry
    depth = forward_h * np.cos(p) - up * np.sin(p)
    cam_up = forward_h * np.sin(p) + up * np.cos(p)
    u0 = right / np.maximum(depth, 1)
    v0 = -cam_up / np.maximum(depth, 1)
    u = FOCAL * (u0 * np.cos(r) - v0 * np.sin(r)) + W / 2
    v = FOCAL * (u0 * np.sin(r) + v0 * np.cos(r)) + H / 2
    return u, v, depth


def render(dem, lats, lons, lit, lat, lon, alt, heading, down, roll):
    u, v, depth = project(dem, lats, lons, lat, lon, alt, heading, down, roll)
    keep = (depth > 1000) & (u >= -2) & (u < W + 2) & (v >= -2) & (v < H + 2)
    ui, vi, d = u[keep].astype(int), v[keep].astype(int), depth[keep]
    snow = np.clip((dem[keep] - 1500) / 500, 0, 1)
    val = lit[keep] * (0.28 + 0.72 * snow)
    order = np.argsort(-d)
    ui, vi, val = ui[order], vi[order], val[order]
    img = np.zeros((H, W), np.float32)
    for dx in (0, 1):
        for dy in (0, 1):
            x, y = ui + dx, vi + dy
            ok = (x >= 0) & (x < W) & (y >= 0) & (y < H)
            img[y[ok], x[ok]] = val[ok]
    return img


def photo_gray():
    im = ImageOps.exif_transpose(Image.open(PHOTO).convert("L")).resize((W, H), Image.LANCZOS)
    return np.asarray(ImageOps.autocontrast(im, cutoff=1), dtype=np.float32) / 255


def save(img, path):
    Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(path)
