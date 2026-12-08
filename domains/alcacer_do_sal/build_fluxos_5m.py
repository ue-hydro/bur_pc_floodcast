#!/usr/bin/env python3
"""Build the 5 m FLUXOS terrain of Alcácer do Sal from the DGT LiDAR MDT 0.5 m (folder fluxos_5m/).

The 20 m terrain (fluxos/, Copernicus GLO-30) cannot resolve the town reach: the Sado is 5-8 cells
wide there, so the carved channel reaches the riverside houses at every tide. The DGT LiDAR terrain
model (MDT 50 cm, survey May 2024, ETRS89/PT-TM06, orthometric heights ~ mean sea level) has the
quays, dikes and fields at sub-metre detail. This script:

1. resamples the LiDAR mosaic (``_cache/dgt_mdt50cm/town_utm29_0p5m.tif``, made with gdalbuildvrt +
   gdalwarp -t_srs EPSG:32629 from the 16 DGT tiles 165155..168158) to 5 m by averaging, on the
   4 km box the tiles cover;
2. fills the few LiDAR gaps from the 20 m GLO-30 terrain;
3. finds the river: the OpenStreetMap channel outline (fluxos/channel.geojson) where the LiDAR is
   the hydro-flattened water surface (< WATER_MAX_M; low banks above it are kept), keeping the part connected to the main river;
4. carves the river body (hydro-flattened cells only) connected to the estuary edge to BED_M (flat bed, as the 20 m grid; LiDAR has no bathymetry) and adds the
   DATUM_OFFSET_M (FLUXOS needs elevations > 0; the same offset is added to the tide levels);
5. writes fluxos_5m/dem.asc (LiDAR + datum), dem_channel.asc (carved: the terrain FLUXOS uses),
   channel_mask.asc (1 = river; impacts.permanent_water), dem_info.json (grid, inflow point where
   the river enters the box, tide edge where the estuary leaves it).

No bank raising (raise_banks.py): the LiDAR has the real quays and dikes.

    PATH=/opt/homebrew/anaconda3/bin:$PATH python domains/alcacer_do_sal/build_fluxos_5m.py
(needs gdalwarp on PATH and numpy, scipy, shapely, pyproj)
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy import ndimage as nd

HERE = Path(__file__).resolve().parent
SRC = HERE / "_cache" / "dgt_mdt50cm" / "town_utm29_0p5m.tif"
CS = 5.0                # cell size (m); `--cs 2` builds the 2 m grid in fluxos_2m/
OUT = HERE / "fluxos_5m"
X0, Y0, X1, Y1 = 540725.0, 4245025.0, 544755.0, 4249055.0   # inside the 16 tiles (UTM 29N)
BED_M = -3.0            # channel bed (m MSL), as the 20 m grid (tested against the town gauge)
WATER_MAX_M = 0.05      # LiDAR hydro-flattened water surface reads 0.00 m (edge averaging slightly
                        # below); anything higher inside the outline is ground the LiDAR saw (low
                        # banks, flats) and is kept. Sentinel-2 2017-2026 (188 scenes vs gauge 23F/01H):
                        # the flattened area is the low-water channel, the water edge moves ~1 pixel.
BRIDGE_M = 10.0         # half-width (m) of the corridors that join broken flattened water
WATER_BRIDGE_M = 0.6    # ... only through cells below this (m MSL)
EDGE_FILL_M = 40.0      # LiDAR gaps narrower than this are filled from the nearest LiDAR cell
# Openings in the river dikes that the LiDAR sees open but that hold the tide in reality (the outlet of
# a field ditch through the dike: a gated culvert). (x, y, radius in m): inside the circle, gaps in the
# ground narrower than GATE_SPAN_M are raised to the dike on either side. Without this one the tide tops
# a 1.63 m sill in a dike of 2.5 to 3 m and a film of water spreads over the field next to the IC1.
GATES = [(542030.0, 4246768.0, 30.0)]
GATE_SPAN_M = 22.0
UPSTREAM_MAX_M = 1.0    # upstream of where the OSM outline ends the river goes on to the box edge
                        # (LiDAR: water surface and bars below this, m MSL): river for the impact
                        # counts, terrain left as the LiDAR has it
UPSTREAM_REACH_M = 60.0 # ... looked for from this far downstream of the outline's end
DATUM_OFFSET_M = 10.0
NODATA = -9999.0


def read_asc(path: Path) -> tuple[np.ndarray, dict]:
    lines = path.read_text().splitlines()
    hdr = {ln.split()[0].lower(): float(ln.split()[1]) for ln in lines[:6]}
    return np.loadtxt(lines[6:]), hdr


def write_asc(path: Path, a: np.ndarray, fmt: str, nodata: float = NODATA) -> None:
    ny, nx = a.shape
    with path.open("w") as fh:
        fh.write(f"ncols {nx}\nnrows {ny}\nxllcorner {X0:.1f}\nyllcorner {Y0:.1f}\ncellsize {CS:g}\n"
                 f"NODATA_value {nodata:g}\n")
        np.savetxt(fh, a, fmt=fmt)


def _steps(seed: np.ndarray, allowed: np.ndarray, n: int) -> np.ndarray:
    """Number of 4-connected steps from ``seed`` through ``allowed`` cells (inf beyond ``n``)."""
    d = np.where(seed, 0.0, np.inf)
    cur = seed.copy()
    for k in range(1, n + 1):
        nxt = nd.binary_dilation(cur) & allowed & ~np.isfinite(d)
        if not nxt.any():
            break
        d[nxt] = k
        cur = nxt
    return d


def _connect(water: np.ndarray, low: np.ndarray) -> np.ndarray:
    """Join each water piece of >= min_cells to the piece touching the west edge by the shortest
    corridor through ``low`` cells (gap <= 400 m), widened by BRIDGE_M within ``low``."""
    min_cells, max_steps = int(round(2500.0 / CS ** 2)), int(round(400.0 / CS))
    bridge = max(1, int(round(BRIDGE_M / CS)))
    water = water.copy()
    allowed = low | water
    for _ in range(10):
        lab, n = nd.label(water)
        west = np.isin(lab, [k for k in np.unique(lab[:, 0]) if k > 0])
        sizes = nd.sum(water, lab, range(1, n + 1))
        others = [k + 1 for k in np.flatnonzero(sizes >= min_cells) if not west[lab == k + 1].any()]
        if not others or not west.any():
            break
        dw = _steps(west, allowed, max_steps)
        joined = False
        for k in others:
            dk = _steps(lab == k, allowed, max_steps)
            tot = dw + dk
            if not np.isfinite(tot).any():
                continue
            path = tot <= tot.min() + 1
            path = nd.binary_dilation(path, iterations=bridge) & allowed
            water |= path
            joined = True
        if not joined:
            break
    return water


def main() -> None:
    global CS, OUT
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cs", type=float, default=CS, help="cell size in m (default 5)")
    a = ap.parse_args()
    CS = a.cs
    OUT = HERE / f"fluxos_{CS:g}m"
    from pyproj import Transformer
    from shapely import contains_xy
    from shapely.geometry import shape

    OUT.mkdir(exist_ok=True)
    nx, ny = int(round((X1 - X0) / CS)), int(round((Y1 - Y0) / CS))
    with tempfile.TemporaryDirectory() as td:
        tif, tmp = Path(td) / "lidar_5m.tif", Path(td) / "lidar_5m.asc"
        subprocess.run(["gdalwarp", "-q", "-overwrite", "-te", str(X0), str(Y0), str(X1), str(Y1),
                        "-tr", str(CS), str(CS), "-r", "average", "-dstnodata", str(NODATA),
                        str(SRC), str(tif)], check=True)
        subprocess.run(["gdal_translate", "-q", "-of", "AAIGrid", str(tif), str(tmp)], check=True)
        z, _ = read_asc(tmp)                                   # row 0 = NORTH
    assert z.shape == (ny, nx), z.shape
    xs = X0 + CS * (np.arange(nx) + 0.5)
    ys = Y0 + CS * (np.arange(ny) + 0.5)[::-1]
    X, Y = np.meshgrid(xs, ys)

    # 2. gaps -> 20 m GLO-30 (bilinear on its cell centres; it is in m MSL, river clipped at 0.01)
    gap = (z == NODATA) | ~np.isfinite(z)
    if gap.any():
        # thin strips without LiDAR along the box edges (the tiles stop a few metres short): take the
        # nearest LiDAR cell, so dikes and the river run on to the edge. GLO-30 there is the 20 m river
        # smeared over the bank, which left a low corridor around the end of the river dike (the tide
        # went round it into the fields at every high water).
        dist, (ni, nj) = nd.distance_transform_edt(gap, return_indices=True)
        near = gap & (dist * CS <= EDGE_FILL_M)
        z[near] = z[ni[near], nj[near]]
        gap_far = gap & ~near
        print(f"gaps: {int(near.sum())} cells from the nearest LiDAR cell, {int(gap_far.sum())} from GLO-30")
        gap, gap_all = gap_far, gap
    else:
        gap_all = gap
    if gap.any():
        g, gh = read_asc(HERE / "fluxos" / "dem.asc")
        gx = (X[gap] - gh["xllcorner"]) / gh["cellsize"] - 0.5
        gy = (gh["yllcorner"] + gh["nrows"] * gh["cellsize"] - Y[gap]) / gh["cellsize"] - 0.5
        z[gap] = nd.map_coordinates(g, [gy, gx], order=1, mode="nearest")

    # gated openings in the dikes: closed (see GATES)
    span = int(round(GATE_SPAN_M / CS)) | 1
    shut = nd.grey_closing(z, size=(span, span)) if GATES else z
    gate_cells = 0
    for gx0, gy0, rad in GATES:
        disc = ((X - gx0) ** 2 + (Y - gy0) ** 2 <= rad ** 2) & (shut > z + 0.05)
        gate_cells += int(disc.sum())
        z[disc] = shut[disc]

    # 3. river = OSM outline where the LiDAR is the flattened water surface, main connected body
    chan_geom = shape(json.loads((HERE / "fluxos" / "channel.geojson").read_text())["features"][0]["geometry"])
    osm = contains_xy(chan_geom.buffer(CS), X, Y)
    water = osm & (z < WATER_MAX_M)
    # in the narrow upstream reach the flattened surface is broken by low ground (bars / outline
    # misfit, 0.05-0.6 m): join every sizeable piece to the estuary body through the shortest path of
    # low outline cells (< WATER_BRIDGE_M), widened to BRIDGE_M, never through banks or quays
    water = _connect(water, osm & (z < WATER_BRIDGE_M))
    lab, n = nd.label(water)
    if n:
        sizes = nd.sum(water, lab, range(1, n + 1))
        water = np.isin(lab, 1 + np.flatnonzero(sizes >= 0.02 * sizes.max()))
    water = nd.binary_closing(np.pad(water, 2, mode="edge"), iterations=1)[2:-2, 2:-2] & osm   # no edge erosion

    # only the river body that reaches the west (estuary) edge is carved and fed: a meander in the
    # south-east corner leaves and re-enters the box, so inside the box it is cut off from the town
    # reach (left at its LiDAR surface; still river for the impact counts)
    lab, n = nd.label(water)
    west_ids = [k for k in np.unique(lab[:, 0]) if k > 0]
    main = np.isin(lab, west_ids) if west_ids else water
    dem = z + DATUM_OFFSET_M
    carved = dem.copy()
    carved[main] = BED_M + DATUM_OFFSET_M
    # the OSM outline stops short of the box edge at the upstream end, but the river does not: the low
    # cells joined to the carved river there are river too (not carved: no change to the flow model)
    cols_main = np.flatnonzero(main.sum(0) >= 3)
    if cols_main.size and nx - 1 - cols_main.max() > 2:
        reach = np.zeros_like(main)
        reach[:, max(0, int(cols_main.max()) - int(round(UPSTREAM_REACH_M / CS))):] = True
        low = nd.binary_opening((z < UPSTREAM_MAX_M) & reach & ~water, iterations=2)   # no one-cell lines
        lab_u, _ = nd.label(low | (main & reach))
        ids = np.unique(lab_u[main & reach])
        water |= np.isin(lab_u, ids[ids > 0]) & low
    write_asc(OUT / "dem.asc", dem, "%.3f")
    write_asc(OUT / "dem_channel.asc", carved, "%.3f")
    write_asc(OUT / "channel_mask.asc", water.astype(int), "%d", nodata=-1)

    # 4. inflow: middle of the carved river at its easternmost (or southernmost) full section, 2 cells
    # in (the carved river may stop a few cells short of the edge where the LiDAR sees low ground)
    to_wgs = Transformer.from_crs(32629, 4326, always_xy=True)
    cols = np.flatnonzero(main.sum(0) >= 3)
    rows = np.flatnonzero(main.sum(1) >= 3)
    ce, rs = int(cols.max()), int(rows.max())
    if nx - 1 - ce <= ny - 1 - rs:
        ix = min(ce, nx - 1) - 2
        east = np.flatnonzero(main[:, ix]); iy = int(east[len(east) // 2])
    else:
        iy = rs - 2
        south = np.flatnonzero(main[iy, :]); ix = int(south[len(south) // 2])
    inflow = (X0 + (ix + 0.5) * CS, Y0 + (ny - iy - 0.5) * CS)
    # tide edge: the west boundary rows of the carved river only (1-based, from the south). Not the
    # low ground beside it: a field behind a dike that touches the box edge would take the tide level
    # straight from the boundary (seen at 2 m: 16 ha of rice field "flooded" at a 1.6 m high water).
    rows = np.flatnonzero(main[::-1, 0])
    tide_edges = [{"EDGE": "west", "FROM": int(rows.min()) + 1, "TO": int(rows.max()) + 1}] if rows.size else []

    lon, lat = to_wgs.transform(inflow[0], inflow[1])
    info = {"xllcorner": X0, "yllcorner": Y0, "ncols": nx, "nrows": ny, "cellsize": CS,
            "inflow_x": inflow[0], "inflow_y": inflow[1], "inflow_wgs84": [lon, lat],
            "tide_edges": tide_edges, "datum_offset_m": DATUM_OFFSET_M, "channel_bed_m_msl": BED_M,
            "source": f"DGT LiDAR MDT 0.5 m (May 2024) averaged to {CS:g} m; edge gaps from the nearest LiDAR cell",
            "lidar_gap_cells": int(gap_all.sum()),
            "dike_gates_closed": [{"x": g[0], "y": g[1], "radius_m": g[2]} for g in GATES], "dike_gate_cells": gate_cells}
    (OUT / "dem_info.json").write_text(json.dumps(info, indent=1))
    print(f"{OUT.name}: {nx}x{ny} cells of {CS:g} m; LiDAR gaps filled {int(gap_all.sum())}; river cells "
          f"{int(water.sum())} ({water.sum() * CS * CS / 1e6:.2f} km2), carved {int(main.sum())}; inflow ({inflow[0]:.0f}, {inflow[1]:.0f}); "
          f"tide edge {tide_edges}")


if __name__ == "__main__":
    main()
