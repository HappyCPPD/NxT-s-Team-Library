import itertools
import json
import multiprocessing as mp
import os
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
import terrain as t

SW, SH = 252, 189
F = t.FOCAL / 4
DEC = 4
ALT = 11300

dem = t.load_dem()
lats, lons = t.grid(dem)
lit = t.shade(dem)
lo, la = np.meshgrid(lons[::DEC], lats[::DEC])
PLON, PLAT = lo.ravel(), la.ravel()
PELEV = dem[::DEC, ::DEC].ravel()
PVAL = (lit[::DEC, ::DEC].ravel() * 0.6 + 0.4) * np.clip((PELEV - 1500) / 500, 0, 1)

photo = np.asarray(Image.fromarray((t.photo_gray() * 255).astype(np.uint8)).resize((SW, SH), Image.BILINEAR), dtype=np.float32) / 255
MASK = np.zeros((SH, SW), bool)
MASK[int(SH * 0.62):, int(SW * 0.50):] = True


def band(img):
    return gaussian_filter(img, 0.8) - gaussian_filter(img, 7)


PB = band(photo)[MASK]
PB = (PB - PB.mean()) / (PB.std() + 1e-6)


def fast(lat, lon, heading, down, roll):
    east = (PLON - lon) * 111320 * np.cos(np.radians(lat))
    north = (PLAT - lat) * 111320
    near = east**2 + north**2 < 90000**2
    e, n, z, val = east[near], north[near], PELEV[near], PVAL[near]
    up = z - ALT - (e**2 + n**2) / (2 * t.R_EFF)
    h, p, r = np.radians([heading, down, roll])
    fh = e * np.sin(h) + n * np.cos(h)
    right = e * np.cos(h) - n * np.sin(h)
    depth = fh * np.cos(p) - up * np.sin(p)
    cu = fh * np.sin(p) + up * np.cos(p)
    ok = depth > 3000
    u0, v0 = right[ok] / depth[ok], -cu[ok] / depth[ok]
    u = F * (u0 * np.cos(r) - v0 * np.sin(r)) + SW / 2
    v = F * (u0 * np.sin(r) + v0 * np.cos(r)) + SH / 2
    in_frame = (u >= 0) & (u < SW - 1) & (v >= 0) & (v < SH - 1)
    ui, vi, d, w = u[in_frame].astype(int), v[in_frame].astype(int), depth[ok][in_frame], val[ok][in_frame]
    order = np.argsort(-d)
    ui, vi, w = ui[order], vi[order], w[order]
    img = np.zeros((SH, SW), np.float32)
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        img[vi + dy, ui + dx] = w
    return img


def score(args):
    img = fast(*args)
    if (img[MASK] > 0).mean() < 0.2:
        return -1.0, args
    b = band(img)[MASK]
    b = (b - b.mean()) / (b.std() + 1e-6)
    return float((b * PB).mean()), args


if __name__ == "__main__":
    grid = list(itertools.product(
        np.arange(47.70, 48.21, 0.05), np.arange(11.60, 13.01, 0.05),
        np.arange(160, 221, 6), (2, 4, 6), (-4, -2.5, -1)))
    print("candidates", len(grid), "cores", os.cpu_count(), flush=True)
    with mp.Pool(max(1, os.cpu_count() - 1)) as pool:
        res = pool.map(score, grid, chunksize=40)
    res.sort(key=lambda x: -x[0])
    top = [[round(s, 4), *[round(float(v), 3) for v in a]] for s, a in res[:40]]
    json.dump(top, open(f"{t.BASE}/out/coarse.json", "w"))
    print("score lat lon heading down roll")
    for row in top[:15]:
        print(row)
    print("median", np.median([s for s, _ in res]))
