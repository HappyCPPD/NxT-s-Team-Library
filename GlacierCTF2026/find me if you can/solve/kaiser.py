import itertools
import json
import multiprocessing as mp
import os
import numpy as np
import terrain as t
import search as s

box = (s.lats > 47.52) & (s.lats < 47.62), (s.lons > 12.20) & (s.lons < 12.45)
sub = s.dem[np.ix_(*box)]
i, j = np.unravel_index(np.argmax(sub), sub.shape)
A_LAT, A_LON, A_Z = s.lats[box[0]][i], s.lons[box[1]][j], float(sub[i, j])


def anchor_ok(c):
    lat, lon, heading, down, roll = c
    e = (A_LON - lon) * 111320 * np.cos(np.radians(lat))
    n = (A_LAT - lat) * 111320
    up = A_Z - s.ALT - (e**2 + n**2) / (2 * t.R_EFF)
    h, p, r = np.radians([heading, down, roll])
    fh = e * np.sin(h) + n * np.cos(h)
    right = e * np.cos(h) - n * np.sin(h)
    depth = fh * np.cos(p) - up * np.sin(p)
    if depth < 3000:
        return False
    cu = fh * np.sin(p) + up * np.cos(p)
    u0, v0 = right / depth, -cu / depth
    x = t.FOCAL * (u0 * np.cos(r) - v0 * np.sin(r)) + t.W / 2
    y = t.FOCAL * (u0 * np.sin(r) + v0 * np.cos(r)) + t.H / 2
    return 520 <= x <= 980 and 630 <= y <= 720


if __name__ == "__main__":
    print("anchor", round(A_LAT, 4), round(A_LON, 4), round(A_Z), flush=True)
    grid = [c for c in itertools.product(
        np.arange(47.66, 47.96, 0.01), np.arange(12.00, 12.81, 0.01),
        np.arange(160, 226, 2), np.arange(0, 9, 1.0), np.arange(-5, 0.5, 1.0)) if anchor_ok(c)]
    print("candidates", len(grid), flush=True)
    grid = grid[:: max(1, len(grid) // 120000)]
    with mp.Pool(max(1, os.cpu_count() - 1)) as pool:
        res = pool.map(s.score, grid, chunksize=40)
    res.sort(key=lambda x: -x[0])
    top = [[round(v, 4), *[round(float(a), 3) for a in c]] for v, c in res[:40]]
    json.dump(top, open(f"{t.BASE}/out/kaiser.json", "w"))
    print("evaluated", len(res))
    print("score lat lon heading down roll")
    for row in top[:12]:
        print(row)
    print("median", float(np.median([v for v, _ in res])))
