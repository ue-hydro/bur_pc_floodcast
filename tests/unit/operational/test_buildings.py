from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from floodcast.operational import impacts, site
from floodcast.operational.site_es import ES

DOMAIN = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal"
INFO = {"xllcorner": 500000, "yllcorner": 4200000, "cellsize": 10, "ncols": 20, "nrows": 20}


def _square(x, y, props, size=8):
    from pyproj import Transformer
    tf = Transformer.from_crs(32629, 4326, always_xy=True)
    pts = [tf.transform(500000 + x + dx, 4200000 + y + dy) for dx, dy in ((1, 1), (size, 1), (size, size), (1, size), (1, 1))]
    return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [pts]}}


def _run(tmp_path, merged):
    imp, scn = tmp_path / "impact", tmp_path / "scn"
    imp.mkdir(); scn.mkdir()
    fc = lambda f: json.dumps({"type": "FeatureCollection", "features": f})  # noqa: E731
    for n in ("osm_roads", "osm_pois"):
        (imp / f"{n}.geojson").write_text(fc([]))
    (imp / "osm_buildings.geojson").write_text(fc([_square(0, 0, {"building": "yes"})]))
    if merged:
        (imp / "buildings.geojson").write_text(fc([
            _square(0, 0, {"use": "homes", "floors_cls": "1-2", "ground": "shops_services"}),
            _square(50, 50, {"use": "homes", "floors_cls": "mixed"}),
            _square(100, 100, {"use": "industry", "floors_cls": "unknown"})]))     # stays dry
    depth = np.zeros((20, 20)); depth[0, 0], depth[5, 5] = 0.6, 0.2
    np.save(scn / "max_depth.npy", depth)
    return impacts.compute(scn, tmp_path, INFO, "EPSG:32629", datetime(2026, 1, 1, tzinfo=UTC))


def test_counts_by_use(tmp_path):
    r = _run(tmp_path, True)
    assert (r["buildings_flooded"], r["buildings_deep"]) == (2, 1)
    assert r["buildings_by_use"] == {"homes": {"flooded": 2, "deep": 1, "shop_below": 1, "floors": {"1-2": 1, "mixed": 1}}}


def test_without_the_merged_file_osm_is_used(tmp_path):
    r = _run(tmp_path, False)
    assert r["buildings_flooded"] == 1 and r["buildings_by_use"] is None


def test_domain_file_and_page_texts_agree():
    f = json.loads((DOMAIN / "impact" / "buildings.geojson").read_text())["features"]
    uses = {x["properties"]["use"] for x in f}
    assert uses <= set(site.BUILDING_USES)
    assert all(x["properties"]["floors_cls"] in {"1-2", "3+", "mixed", "unknown"} for x in f)
    assert all("bu_" + u in site.T and "bu_" + u in ES for u in site.BUILDING_USES)
    assert sum(x["properties"]["src"] == "osm" for x in f) == len(json.loads((DOMAIN / "impact" / "osm_buildings.geojson").read_text())["features"])
