from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from floodcast.operational import dams, gauges
from floodcast.operational.site import build_site

from .make_demo_data import write_demo_operational_dir

MIZU = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal" / "mizuroute"
CYCLE = datetime(2026, 2, 4, 12, tzinfo=UTC)


@pytest.mark.parametrize("case", dams.CASES)
def test_water_balance_closes(case):
    q_in = 80 * np.exp(-((np.arange(120) - 60) / 12.0) ** 2)
    q, s = dams.simulate(q_in, 58e6, 60e6, 1.0, case, 50, 1000)
    assert 58e6 + (q_in.sum() - q.sum()) * 3600 == pytest.approx(s[-1])
    assert (s.max() > 60e6 * 1.0001) == (case == "hold") and q.min() >= 0


def test_early_release_has_the_smaller_peak():
    q_in = 80 * np.exp(-((np.arange(120) - 60) / 12.0) ** 2)
    spill, early = (dams.simulate(q_in, 58e6, 60e6, 1.0, c, 50, 1000)[0] for c in ("spill", "preventive"))
    assert early.max() < 0.6 * spill.max()
    assert dams.simulate(q_in, 5e6, 60e6, 1.0, "spill")[0].max() == 1.0       # room to spare: nothing changes


def test_small_spillway_lets_the_level_rise_above_full():
    q, s = dams.simulate(np.full(48, 200.0), 96e6, 96e6, 0.5, "spill", 47, 64)   # Roxo, February 2026
    assert q.max() == pytest.approx(64.5) and s[-1] > 96e6


def test_empty_dam_releases_no_more_than_it_has():
    q, s = dams.simulate(np.zeros(10), 3600.0, 1e6, 1.0, "hold")
    assert q.sum() * 3600 == pytest.approx(3600.0) and s[-1] == 0


def test_travel_keeps_the_volume_and_delays_it():
    q = np.zeros(24 * 15); q[10:20] = 100
    r = dams.travel(q, [30000.0])
    assert r.sum() == pytest.approx(q.sum(), rel=1e-3) and r.argmax() > 15 and r.max() < 100


def _forecast(fill, used="show"):
    ds = dams.load(MIZU)
    hours = np.arange(-120, 120)
    ro = {int(s): np.stack([k * 40 * np.exp(-((hours - 50) / 12.0) ** 2) for k in (0.5, 1, 2)]) for d in ds for s in d["drains"]}
    read = {d["name"]: {"hm3": fill * d["capacity_hm3"], "time_utc": (CYCLE - timedelta(days=2)).isoformat()} for d in ds}
    return dams.forecast(MIZU, hours, ro, np.full((3, 120), 100.0) + np.array([[0], [1], [2]]), CYCLE, read, 1.62, used)


def test_forecast_full_and_half_full():
    doc, extra = _forecast(1.0)
    p = {c: doc["cases"][c]["central"]["peak_m3s"] for c in dams.CASES}
    assert p["hold"] == 101.0 < p["preventive"] < p["spill"] == pytest.approx(101 + extra[1].max(), abs=0.1)
    assert all(d["full_utc"]["central"] for d in doc["dams"])
    doc, extra = _forecast(0.5)
    assert not extra.any() and not any(d["full_utc"]["upper"] for d in doc["dams"])
    assert dams.forecast(MIZU, np.arange(-5, 5), {}, np.ones((3, 5)), CYCLE, {}, 1.62, "show") is None


def test_storage_page_and_cache(tmp_path, monkeypatch):
    page = "<tr><td>02/02/2026 23:00</td><td class='x'> 63000 </td></tr><tr><td>04/02/2026 23:00 </td><td>62100.5</td></tr>"
    assert dams.parse_volume(page)[-1][1] == 62.101 or dams.parse_volume(page)[-1][1] == 62.1
    calls = []
    monkeypatch.setattr(gauges, "_snirh_get", lambda url, t: calls.append(url) or page)
    ds = dams.load(MIZU); now = CYCLE + timedelta(hours=20)
    r = dams.measured_storage(ds, tmp_path / "s" / "c.json", now, CYCLE)
    assert len(calls) == len(ds) and all(v["hm3"] == 63.0 for v in r.values())      # not the reading after the start
    dams.measured_storage(ds, tmp_path / "s" / "c.json", now + timedelta(hours=6), CYCLE)
    assert len(calls) == len(ds)                                                    # once a day

    def down(url, t):
        calls.append(url); raise OSError("down")
    monkeypatch.setattr(gauges, "_snirh_get", down)
    late = now + timedelta(days=2)
    assert len(dams.measured_storage(ds, tmp_path / "s" / "c.json", late, late)) == len(ds)
    assert len(calls) == len(ds) + 1                                                # stops at the first failure
    assert not dams.measured_storage(ds, tmp_path / "s" / "c.json", late + timedelta(days=40), late + timedelta(days=40))


def test_panel_only_when_there_is_a_result(tmp_path):
    op = tmp_path / "op"; op.mkdir()
    write_demo_operational_dir(op, level="warning")
    build_site(op, tmp_path / "a")
    assert 'id="dams"' not in (tmp_path / "a" / "index.html").read_text()
    for h in op.glob("cycles/*/hydrology"):
        (h / "dams.json").write_text(json.dumps(_forecast(0.98)[0]))
    build_site(op, tmp_path / "b")
    t = (tmp_path / "b" / "index.html").read_text()
    assert 'id="dams"' in t and "Vale do Gaio" in t
