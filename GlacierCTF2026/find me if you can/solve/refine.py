import json
import multiprocessing as mp
import os
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter
from scipy.optimize import minimize
import terrain as t

SW, SH = 504, 378
DEC = 2
dem = t.load_dem()
lats, lons = t.grid(dem)
lit = t.shade(dem)
lo, la = np.meshgrid(lons[::DEC], lats[::DEC])
sel = (la > 47.05) & (la < 47.72) & (lo > 11.6) & (lo < 13.0)
PLON, PLAT, PELEV = lo[sel], la[sel], dem[::DEC, ::DEC][sel]
PVAL = (lit[::DEC, ::DEC][sel] * 0.6 + 0.4) * np.clip((PELEV - 1500) / 500, 0, 1)
photo = np.asarray(Image.fromarray((t.photo_gray() * 255).astype(np.uint8)).resize((SW, SH), Image.BILINEAR), dtype=np.float32) / 255
MASK = np.zeros((SH, SW), bool)
MASK[int(SH * 0.60):, int(SW * 0.50):] = True


def band(img):
    return gaussian_filter(img, 1.2) - gaussian_filter(img, 12)


PB = band(photo)[MASK]
PB = (PB - PB.mean()) / (PB.std() + 1e-6)


def draw(lat, lon, heading, down, roll, alt, focal):
    e = (PLON - lon) * 111320 * np.cos(np.radians(lat))
    n = (PLAT - lat) * 111320
    up = PELEV - alt - (e**2 + n**2) / (2 * t.R_EFF)
    h, p, r = np.radians([heading, down, roll])
    fh = e * np.sin(h) + n * np.cos(h)
    right = e * np.cos(h) - n * np.sin(h)
    depth = fh * np.cos(p) - up * np.sin(p)
    cu = fh * np.sin(p) + up * np.cos(p)
    ok = depth > 3000
    u0, v0 = right[ok] / depth[ok], -cu[ok] / depth[ok]
    u = focal * (u0 * np.cos(r) - v0 * np.sin(r)) + SW / 2
    v = focal * (u0 * np.sin(r) + v0 * np.cos(r)) + SH / 2
    f = (u >= 0) & (u < SW - 1) & (v >= 0) & (v < SH - 1)
    ui, vi, d, w = u[f].astype(int), v[f].astype(int), depth[ok][f], PVAL[ok][f]
    o = np.argsort(-d)
    ui, vi, w = ui[o], vi[o], w[o]
    img = np.zeros((SH, SW), np.float32)
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        img[vi + dy, ui + dx] = w
    return img


def ncc(x, alt, focal):
    img = draw(x[0], x[1], x[2], x[3], x[4], alt, focal)
    if (img[MASK] > 0).mean() < 0.2:
        return 1.0
    b = band(img)[MASK]
    b = (b - b.mean()) / (b.std() + 1e-6)
    return -float((b * PB).mean())


def fit(job):
    start, alt, focal_mm = job
    focal = SW * focal_mm / 34.6
    simplex = np.array([start] + [start + d for d in np.diag([0.015, 0.02, 2.0, 1.0, 1.0])])
    res = minimize(ncc, start, args=(alt, focal), method="Nelder-Mead",
                   options={"initial_simplex": simplex, "maxfev": 450, "xatol": 1e-3, "fatol": 1e-4})
    return [round(-res.fun, 4), *[round(float(v), 4) for v in res.x], alt, focal_mm]


if __name__ == "__main__":
    seeds = [np.array(r[1:6], float) for r in json.load(open(f"{t.BASE}/out/kaiser.json"))[:6]]
    for sd in seeds:
        sd[3] = -1.0
    jobs = [(sd, alt, fm) for sd in seeds for alt in (10058, 10668, 11278, 11887) for fm in (23, 24, 25)]
    print("fits", len(jobs), flush=True)
    with mp.Pool(max(1, os.cpu_count() - 1)) as pool:
        out = pool.map(fit, jobs, chunksize=1)
    out.sort(key=lambda r: -r[0])
    json.dump(out, open(f"{t.BASE}/out/refined.json", "w"))
    print("score lat lon heading down roll alt focal")
    for r in out[:15]:
        print(r)
    for alt in (10058, 10668, 11278, 11887):
        print("best at", alt, max((r for r in out if r[6] == alt), key=lambda r: r[0]))
    good = [r for r in out if r[0] >= out[0][0] - 0.02]
    print("within 0.02 of best:", len(good),
          "lat", min(r[1] for r in good), max(r[1] for r in good),
          "lon", min(r[2] for r in good), max(r[2] for r in good))
