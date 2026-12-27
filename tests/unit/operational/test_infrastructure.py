from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from pyproj import Transformer

from floodcast.operational import impacts, site
from floodcast.operational.site_es import ES

DOMAIN = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal" / "impact"
INFO = {"xllcorner": 500000, "yllcorner": 4200000, "cellsize": 10, "ncols": 20, "nrows": 20}
TF = Transformer.from_crs(32629, 4326, always_xy=True)


def _f(kind, pts, **props):
    c = [list(TF.transform(500000 + x, 4200000 + y)) for x, y in pts]
    return {"type": "Feature", "properties": props, "geometry": {"type": kind, "coordinates": c if kind != "Point" else c[0]}}


def _run(tmp_path, roads=None, facs=None):
    imp, scn = tmp_path / "impact", tmp_path / "scn"
    imp.mkdir(); scn.mkdir()

    def put(n, f):
        (imp / f"{n}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": f}))
    put("osm_buildings", []); put("osm_pois", [])
    put("osm_roads", [_f("LineString", [(5, 5), (105, 5)], highway="residential", name="Rua A")])
    if roads is not None:
        put("roads_added", roads); put("facilities_added", facs)
    np.save(scn / "max_depth.npy", np.full((20, 20), 0.5))
    return impacts.compute(scn, tmp_path, INFO, "EPSG:32629", datetime(2026, 1, 1, tzinfo=UTC))


def test_added_streets_count_and_tracks_are_apart(tmp_path):
    r = _run(tmp_path, [
        _f("LineString", [(5, 55), (55, 55)], highway="pedestrian", name="Rua B"),
        _f("LineString", [(5, 95), (25, 95), (25, 105), (5, 95)], highway="pedestrian", name="Largo C", area="yes"),
        _f("LineString", [(5, 155), (195, 155)], highway="track", name="Caminho D"),
    ], [_f("Point", [(50, 50)], power="transformer", name="PT 1"), _f("Point", [(60, 60)], tourism="museum")])
    assert r["roads_flooded_km"] == 0.15 and r["tracks_flooded_km"] == 0.19
    assert {x["road"] for x in r["roads_cut"]} == {"Rua A", "Rua B", "Largo C"}
    assert {(x["name"], x["type"]) for x in r["facilities"]} == {("PT 1", "transformer"), ("museum", "museum")}


def test_without_the_added_files(tmp_path):
    r = _run(tmp_path)
    assert r["roads_flooded_km"] == 0.1 and r["tracks_flooded_km"] is None and "E-REDES" not in r["source"]


def test_road_leaving_the_area_counts_only_inside(tmp_path):
    r = _run(tmp_path, [_f("LineString", [(100, 55), (300, 55)], highway="pedestrian")], [])
    assert abs(r["roads_flooded_km"] - 0.2) <= 0.01


def test_a_facility_is_wet_when_its_building_is(tmp_path):
    imp, scn = tmp_path / "impact", tmp_path / "scn"
    imp.mkdir(); scn.mkdir()
    house = _f("Polygon", [(22, 22), (58, 22), (58, 58), (22, 58), (22, 22)], building="yes")
    house["geometry"]["coordinates"] = [house["geometry"]["coordinates"]]
    pts = [_f("Point", [(45, 45)], amenity="library"), _f("Point", [(75, 45)], amenity="museum")]
    for n, f in (("osm_buildings", [house]), ("osm_roads", []), ("osm_pois", pts)):
        (imp / f"{n}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": f}))
    depth = np.zeros((20, 20)); depth[2, 2] = 0.4      # one corner of the house
    np.save(scn / "max_depth.npy", depth)
    r = impacts.compute(scn, tmp_path, INFO, "EPSG:32629", datetime(2026, 1, 1, tzinfo=UTC))
    assert r["buildings_flooded"] == 1 and [x["type"] for x in r["facilities"]] == ["library"]


def test_every_facility_type_has_a_name_in_three_languages():
    for n in ("osm_pois", "facilities_added"):
        for f in json.loads((DOMAIN / f"{n}.geojson").read_text())["features"]:
            p = f["properties"]
            kind = p.get("amenity") or p.get("tourism") or p.get("man_made") or p.get("power")
            assert f"ft_{kind}" in site.T and f"ft_{kind}" in ES, kind
