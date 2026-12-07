"""Flood model on a cluster (hires.py): input trimming, level series, gauge file without a local run."""
import json

from floodcast.operational import gauges, hires


def test_cut_keeps_header_and_rows_up_to_the_end():
    assert hires.cut("t,q\n0,1\n3600,2\n7200,3\n", 3600) == "t,q\n0,1\n3600,2\n"


def test_delay_moves_the_tide_later_and_holds_the_first_level():
    assert hires.delay("t,l\n0,1.0\n3600,2.0\n", 1.0) == "t,l\n0,1.0\n3600,1.0\n7200,2.0\n"
    assert hires.delay("t,l\n0,1.0\n", 0.0) == "t,l\n0,1.0\n"


def test_gauge_prediction_starts_at_the_forecast_start():
    lvl = {"forecast_start_utc": "2026-12-07T00:00:00Z", "p50": [0.1, 0.2, 0.3], "p10": [0.0, 0.1, 0.2],
           "times_utc": ["2026-12-06T23:00:00Z", "2026-12-07T00:00:00Z", "2026-12-07T01:00:00Z"]}
    pred = hires.gauge_prediction(lvl)
    assert pred["times_utc"] == lvl["times_utc"][1:] and pred["p50"] == [0.2, 0.3] and "p90" not in pred
    assert hires.gauge_prediction({}) is None


def test_gauge_file_is_written_from_an_outside_level_series(tmp_path, monkeypatch):
    monkeypatch.setattr(gauges, "gauge_config", lambda d: {"code": "X", "name": "X", "snirh_site": 1, "gauge_zero_m": 0.0})
    pred = {"times_utc": ["2026-12-07T00:00:00Z", "2026-12-07T01:00:00Z"], "p50": [0.2, 0.3]}
    assert gauges.update_cycle(tmp_path, None, refresh_observed=False) is None        # no flood run at all
    doc = gauges.update_cycle(tmp_path, None, refresh_observed=False, predicted=pred)
    assert doc["predicted"] == pred and doc["cells_wgs84"] == []
    again = gauges.update_cycle(tmp_path, None, refresh_observed=False)                 # hourly refresh, no hydraulics/
    assert again["predicted"] == pred
    assert json.loads((tmp_path / gauges.FILE).read_text())["gauge"]["code"] == "X"
