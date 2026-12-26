from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from floodcast.operational import impacts, site

DOMAIN = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal"


def _domain(tmp_path, code):
    (tmp_path / "impact").mkdir(exist_ok=True)
    np.savez(tmp_path / "impact" / "landuse_g.npz", code=np.array(code, np.uint8), cellsize=100.0, source="test",
             classes=np.array([("1.1.1.2", "homes"), ("2.1.1.2", "rice"), ("2.2.1.1", "vines")]))
    return tmp_path


def test_hectares_per_group_without_the_river(tmp_path):
    root = _domain(tmp_path, [[1, 1, 2], [2, 3, 0]])          # cells of 1 ha
    depth = np.array([[0.09, 0.10, 0.60], [2.0, 0.5, 0.2]])
    river = np.array([[False, False, False], [True, False, False]])
    lu = impacts.landuse(depth, river, root, "g")
    got = {g["group"]: (g["area_ha"], g["flooded_ha"], g["deep_ha"]) for g in lu["groups"]}
    assert got == {"rice": (1.0, 1.0, 1.0), "crops": (1.0, 1.0, 1.0), "urban": (2.0, 1.0, 0.0)}
    assert lu["flooded_ha"] == 4.0 and lu["unclassified_ha"] == 1.0


def test_missing_file_and_wrong_grid(tmp_path):
    root = _domain(tmp_path, [[1, 2]])
    assert impacts.landuse(np.zeros((1, 2)), None, root, "other") is None
    with pytest.raises(ValueError, match="rebuild"):
        impacts.landuse(np.zeros((2, 2)), None, root, "g")


@pytest.mark.parametrize("grid", ["fluxos", "fluxos_2m"])
def test_domain_files_fit_the_grids(grid):
    info = json.loads((DOMAIN / grid / "dem_info.json").read_text())
    with np.load(DOMAIN / "impact" / f"landuse_{grid}.npz") as z:
        assert z["code"].shape == (int(info["nrows"]), int(info["ncols"]))
        assert float(z["cellsize"]) == float(info["cellsize"]) and (z["code"] > 0).all()
        assert all(impacts.landuse_group(c) for c, _ in z["classes"])


def test_groups_have_a_name_in_every_language():
    from floodcast.operational.site_es import ES
    for g, _ in impacts.LANDUSE_GROUPS:
        assert "lu_" + g in site.T and "lu_" + g in ES
