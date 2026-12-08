#!/usr/bin/env python3
"""Reduce one FLUXOS 2 m run (hourly <t>.txt snapshots) to a small product file.

    python3 products.py OUT_DIR PRODUCT.npz WARMUP_S

Writes max depth and first-wetting time after the warm-up (float16 grids, row 0 = south), and the
hourly series of the water level at the town gauge (m MSL) and of the wet area. The raw snapshots are
then deleted by the job.

Beside PRODUCT.npz it also writes, for the forecast window (t = 0 at the end of the warm-up):
  series.npz  hourly depth and flow speed on the 2 m grid (float16), in the layout floodcast's
              post-processing reads (fluxos_series.npz): maps, flood timing, hazard, impacts
  view.npz    the frames on the full hours, thinned to VIEW_F x 2 m (depth, vx, vy) for the 3-D viewer

The run may print more often than hourly (PRINT_STEP 900 = every 15 min): series.npz and the level and
area series keep every snapshot; view.npz keeps the full hours only (the viewer's files are the
largest thing on the site).
"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import numpy as np
import pandas as pd

XLL, YLL, CS, N = 540725.0, 4245025.0, 2.0, 2015      # domains/alcacer_do_sal/fluxos_2m/dem_info.json
GAUGE_X, GAUGE_Y, GAUGE_R = 543068.2, 4246995.9, 60.0  # APA 23F/01H (38.370111 N, 8.506972 W)
DATUM = 10.0
WET_M = 0.10
VIEW_EVERY_S = 3600
VIEW_F = 1                                             # velocity for the 3-D viewer on the 2 m grid


def one(path):
    d = pd.read_csv(path, usecols=[2, 3, 4, 5, 8, 9, 10], header=0, names=["x", "y", "z", "h", "qx", "qy", "us"],
                    dtype=np.float64)
    ix = np.floor((d.x.values - XLL) / CS).astype(np.int32).clip(0, N - 1)
    iy = np.floor((d.y.values - YLL) / CS).astype(np.int32).clip(0, N - 1)
    near = np.hypot(d.x.values - GAUGE_X, d.y.values - GAUGE_Y) <= GAUGE_R
    lev = float(d.z.values[near & (d.h.values > 0.05)].mean() - DATUM) if (near & (d.h.values > 0.05)).any() else np.nan
    h = d.h.values
    hh = np.where(h > 1e-3, h * CS, np.inf)               # qx, qy are discharge x cell size
    return (int(Path(path).stem), iy, ix, h.astype(np.float32), lev, np.abs(d.us.values).astype(np.float32),
            (d.qx.values / hh).astype(np.float32), (d.qy.values / hh).astype(np.float32))


def thin(g):
    """Mean over VIEW_F x VIEW_F blocks (edge rows/columns that do not fill a block are dropped)."""
    m = (N // VIEW_F) * VIEW_F
    return g[:m, :m].reshape(m // VIEW_F, VIEW_F, m // VIEW_F, VIEW_F).mean(axis=(1, 3))


def main():
    out, prod, warm = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    files = sorted((p for p in out.glob("*.txt") if p.stem.isdigit()), key=lambda p: int(p.stem))
    mx = np.zeros((N, N), np.float32)
    arr = np.full((N, N), np.nan, np.float32)
    ts, lev, area = [], [], []
    st, sh, sv, vh, vx, vy = [], [], [], [], [], []
    with Pool(int(sys.argv[4]) if len(sys.argv) > 4 else 16) as pool:
        for t, iy, ix, h, lv, us, ux, uy in pool.imap(one, files, chunksize=2):
            ts.append(t); lev.append(lv); area.append(float((h >= WET_M).sum()) * CS * CS / 1e6)
            if t >= warm:                      # frames of the forecast window
                g = np.zeros((N, N), np.float32); g[iy, ix] = h
                gv = np.zeros((N, N), np.float32); gv[iy, ix] = us
                st.append(t - warm); sh.append(g.astype(np.float16)); sv.append(gv.astype(np.float16))
                if (t - warm) % VIEW_EVERY_S == 0:   # the 3-D viewer gets the full hours only
                    wet = (g > 0.01).astype(np.float32)
                    n = np.maximum(thin(wet), 1e-6)     # velocity: mean over the wet cells of the block
                    gx = np.zeros((N, N), np.float32); gx[iy, ix] = ux
                    gy = np.zeros((N, N), np.float32); gy[iy, ix] = uy
                    vh.append(thin(g).astype(np.float16))
                    vx.append((thin(gx * wet) / n).astype(np.float16)); vy.append((thin(gy * wet) / n).astype(np.float16))
            if t <= warm:
                continue
            np.maximum.at(mx, (iy, ix), h)
            wet = h >= WET_M
            first = np.isnan(arr[iy[wet], ix[wet]])
            arr[iy[wet][first], ix[wet][first]] = (t - warm) / 3600.0
    np.savez_compressed(prod, max_depth=mx.astype(np.float16), arrival_h=arr.astype(np.float16), t_s=np.array(ts),
                        gauge_level_msl=np.array(lev, np.float32), wet_area_km2=np.array(area, np.float32),
                        meta=json.dumps({"xll": XLL, "yll": YLL, "cellsize": CS, "warmup_s": warm, "wet_m": WET_M,
                                         "gauge": "23F/01H", "rows": "south first"}))
    if st:
        np.savez_compressed(prod.with_name("series.npz"), t=np.array(st, np.int64), h=np.stack(sh), v=np.stack(sv),
                            xll=XLL, yll=YLL, cs=CS, land_depth=False)
        np.savez_compressed(prod.with_name("view.npz"), t=np.array([x for x in st if x % VIEW_EVERY_S == 0], np.int64), h=np.stack(vh), vx=np.stack(vx),
                            vy=np.stack(vy), xll=XLL, yll=YLL, cs=CS * VIEW_F, factor=VIEW_F)
    ok = np.isfinite(lev)
    print(f"snapshots={len(files)} max_depth={mx.max():.2f}m wet_area_max={max(area):.3f}km2 "
          f"gauge_min={np.nanmin(lev):.2f} gauge_max={np.nanmax(lev):.2f}" if ok.any() else f"snapshots={len(files)} no gauge data")


if __name__ == "__main__":
    main()
