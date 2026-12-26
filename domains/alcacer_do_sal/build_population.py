#!/usr/bin/env python3
"""Residents per census block and age group (INE, Censos 2021, BGRI) for people.py -> impact/population.json.

Only blocks that reach the 20 m grid. A block cut by the edge of the grid keeps the share of its
residents that corresponds to the share of its area inside. Run build_buildings.py first (it downloads
the census file).

    python domains/alcacer_do_sal/build_population.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGES = {"0-14": "N_INDIVIDUOS_0_14", "15-24": "N_INDIVIDUOS_15_24", "25-64": "N_INDIVIDUOS_25_64", "65+": "N_INDIVIDUOS_65_OU_MAIS"}


def main() -> None:
    import geopandas as gpd
    from shapely.geometry import box

    g = json.loads((HERE / "fluxos" / "dem_info.json").read_text())
    x0, y0, cs = float(g["xllcorner"]), float(g["yllcorner"]), float(g["cellsize"])
    area = box(x0, y0, x0 + cs * int(g["ncols"]), y0 + cs * int(g["nrows"]))
    b = gpd.read_file(HERE / "_cache" / "BGRI2021_1501.gpkg").to_crs(32629)
    out = {}
    for _, r in b[b.intersects(area)].iterrows():
        inside = r.geometry.intersection(area).area / r.geometry.area
        ages = {a: round(float(r[c]) * (1 if inside > 0.99 else inside), 2) for a, c in AGES.items()}
        if sum(ages.values()) > 0:
            assert abs(sum(float(r[c]) for c in AGES.values()) - float(r["N_INDIVIDUOS"])) < 1, r["BGRI2021"]
            out[r["BGRI2021"]] = ages
    (HERE / "impact" / "population.json").write_text(json.dumps(
        {"source": "INE, Censos 2021 (BGRI 2021), residents per statistical block", "blocks": out}, separators=(",", ":")))
    print(len(out), "blocks,", round(sum(sum(v.values()) for v in out.values())), "residents")


if __name__ == "__main__":
    main()
