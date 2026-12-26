from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from floodcast.operational import impacts
from floodcast.operational.site import build_site

from .make_demo_data import write_demo_operational_dir

DOM = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal"
INFO = json.loads((DOM / "fluxos" / "dem_info.json").read_text())


def test_classes_follow_the_water_and_match_the_counts(tmp_path):
    ny, nx = int(INFO["nrows"]), int(INFO["ncols"])
    bf = impacts.BuildingFrames(DOM, INFO, "EPSG:32629")
    top = np.zeros((ny, nx))
    for t, d in enumerate((0.0, 0.05, 0.3, 0.7, 1.4, 0.2)):
        g = np.zeros((ny, nx)); g[:, nx // 2:] = d
        bf.add(t * 3600, g); np.maximum(top, g, out=top)
    assert bf.write(tmp_path / "b.json", top)
    doc = json.loads((tmp_path / "b.json").read_text())
    assert doc["t"] == [0, 3600, 7200, 10800, 14400, 18000]
    assert doc["b"] and set(map(tuple, doc["b"].values())) == {(3, "001231")}
    # as many buildings as the impact count for the same water
    np.save(tmp_path / "max_depth.npy", top)
    river = impacts.permanent_water(DOM)
    if river is not None:
        top = np.where(river, 0, top)
    n = np.count_nonzero(bf.classes(top))
    from datetime import UTC, datetime
    assert impacts.compute(tmp_path, DOM, INFO, "EPSG:32629", datetime(2026, 1, 1, tzinfo=UTC))["buildings_flooded"] == n


def test_outlines_match_the_frames(tmp_path):
    f = impacts.export_outlines(DOM, tmp_path / "geometry" / impacts.OUTLINES)
    doc = json.loads(f.read_text())
    bf = impacts.BuildingFrames(DOM, INFO, "EPSG:32629")
    assert doc["v"] == bf.version and len(doc["b"]) == bf.n
    lat, lon = doc["b"][0][1][:2]
    assert 38 < lat < 39 and -9 < lon < -8


def test_box_only_when_the_forecast_has_it(tmp_path):
    op = tmp_path / "op"; op.mkdir()
    write_demo_operational_dir(op, level="warning")
    build_site(op, tmp_path / "a")
    assert "geometry/buildings.json" not in (tmp_path / "a" / "index.html").read_text()
    for f in op.glob("cycles/*/hydraulics/*/summary.json"):
        f.write_text(json.dumps(json.loads(f.read_text()) | {"building_frames": impacts.BUILDING_FRAMES}))
    build_site(op, tmp_path / "b")
    assert "geometry/buildings.json" in (tmp_path / "b" / "index.html").read_text()
