#!/usr/bin/env python3
"""Land use on the FLUXOS grids, from DGT's COS 2025 (Carta de Uso e Ocupação do Solo, Série 2, v1).

Downloads the polygons around the 20 m grid from DGT's open OGC API (collection ``cos2025v1``) into
``_cache/cos2025v1.geojson`` and gives every cell of each grid the level-4 class at its centre:
``impact/landuse_<grid>.npz`` (``code`` = uint8 index into ``classes``, 0 = no data; rows south-first
like the result rasters). impacts.py only reads these files: no GIS library is needed on the server.

    python domains/alcacer_do_sal/build_landuse.py [--refresh]
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
API = "https://ogcapi.dgterritorio.gov.pt/collections/cos2025v1/items"
SOURCE = "DGT, COS 2025 v1 (Série 2)"
GRIDS = ("fluxos", "fluxos_2m")
CRS = 32629


def grid_info(name: str) -> dict:
    return json.loads((HERE / name / "dem_info.json").read_text())


def download(path: Path) -> None:
    from pyproj import Transformer

    g = grid_info("fluxos")
    x0, y0, cs = float(g["xllcorner"]), float(g["yllcorner"]), float(g["cellsize"])
    box = Transformer.from_crs(CRS, 4326, always_xy=True).transform_bounds(
        x0, y0, x0 + cs * int(g["ncols"]), y0 + cs * int(g["nrows"]), densify_pts=21)
    feats: dict[int, dict] = {}
    offset, total = 0, None
    while total is None or offset < total:
        url = f"{API}?f=json&limit=100&offset={offset}&bbox=" + ",".join(f"{v:.6f}" for v in box)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=90) as r:
            page = json.load(r)
        total = int(page["numberMatched"])
        if not page["features"]:
            break
        offset += len(page["features"])      # the server caps the page size: count what came
        feats.update({f["properties"]["ogc_fid"]: f for f in page["features"]})
    if len(feats) != total:
        raise SystemExit(f"COS download incomplete: {len(feats)} of {total} polygons")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": list(feats.values())}))


def main() -> None:
    import shapely
    from pyproj import Transformer
    from shapely.geometry import shape

    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="download again")
    cache = HERE / "_cache" / "cos2025v1.geojson"
    if ap.parse_args().refresh or not cache.is_file():
        download(cache)
    feats = json.loads(cache.read_text())["features"]
    tf = Transformer.from_crs(4326, CRS, always_xy=True)
    geoms = [shapely.make_valid(shapely.transform(shape(f["geometry"]), lambda a: np.column_stack(tf.transform(a[:, 0], a[:, 1]))))
             for f in feats]
    classes = sorted({(f["properties"]["cos25v1_n4_c"], f["properties"]["cos25v1_n4_l"]) for f in feats})
    index = {c: i + 1 for i, (c, _) in enumerate(classes)}
    for name in GRIDS:
        g = grid_info(name)
        nx, ny, cs = int(g["ncols"]), int(g["nrows"]), float(g["cellsize"])
        x = float(g["xllcorner"]) + (np.arange(nx) + 0.5) * cs
        y = float(g["yllcorner"]) + (np.arange(ny) + 0.5) * cs
        code = np.zeros((ny, nx), np.uint8)
        for f, geom in zip(feats, geoms):
            bx0, by0, bx1, by1 = geom.bounds
            i0, i1 = np.searchsorted(x, [bx0, bx1]); j0, j1 = np.searchsorted(y, [by0, by1])
            if i1 <= i0 or j1 <= j0:
                continue
            xx, yy = np.meshgrid(x[i0:i1], y[j0:j1])
            shapely.prepare(geom)
            code[j0:j1, i0:i1][shapely.contains_xy(geom, xx, yy)] = index[f["properties"]["cos25v1_n4_c"]]
        np.savez_compressed(HERE / "impact" / f"landuse_{name}.npz", code=code, source=SOURCE,
                            classes=np.array(classes), cellsize=cs)
        print(f"{name}: {nx}x{ny}, no data {100 * (code == 0).mean():.2f} %")


if __name__ == "__main__":
    main()
