from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from floodcast.operational import people
from floodcast.operational.site import build_site

from .make_demo_data import write_demo_operational_dir

IMP = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal" / "impact"
ALL_HOME = {"at_home": {p: {a: [1, 1] for a in people.AGES} for p in people.PERIODS}, "per_100_m2": {p: {} for p in people.PERIODS}}


def _b(block="A", use="homes", area=100, floors=1, **kw):
    return {"block": block, "use": use, "area_m2": area, "floors": floors, **kw}


def _pop(n, block="A"):
    return {block: {"0-14": 0, "15-24": 0, "25-64": n, "65+": 0}}


def test_period_in_lisbon_time():
    at = lambda *a: people.period(datetime(*a, tzinfo=UTC))  # noqa: E731
    assert at(2026, 1, 14, 12) == "weekday" and at(2026, 1, 17, 12) == "weekend" and at(2026, 1, 14, 3) == "night"
    assert at(2026, 7, 15, 7, 30) == "weekday"          # 08:30 in Lisbon in summer
    assert at(2026, 12, 8, 12) == "weekend"             # public holiday on a Tuesday


def test_every_resident_is_placed_once():
    b = [_b(area=100), _b(area=300), _b(use="industry", area=900), _b("B", "rural"), _b("C", "public")]
    pop = {**_pop(40), **_pop(5, "B"), **_pop(7, "C")}
    for table in people.allocate(b, pop):
        assert sum(sum(t.values()) for t in table) == pytest.approx(52) and not table[2]


def test_range_covers_both_ways_of_sharing():
    b = [_b(area=100), _b(area=300)]
    r = people.estimate(b, {0: {"depth": 0.2, "peak": None, "hazard": 1}}, _pop(40), ALL_HOME)
    assert r["periods"]["night"]["at_home"] == [10, 20]          # by area 10, equally 20
    assert r["periods"]["night"]["deep"] == [0, 0] and "at_peak" not in r


def test_ground_floor_deep_and_hazard():
    b = [_b(floors=4), _b(floors=4, ground="shops_services")]
    wet = {i: {"depth": 0.8, "peak": datetime(2026, 1, 14, 12, tzinfo=UTC), "hazard": 3} for i in (0, 1)}
    r = people.estimate(b, wet, _pop(80), ALL_HOME)
    n = r["periods"]["night"]
    assert n["at_home"] == n["deep"] == n["dangerous"] == [80, 80]
    assert n["ground_floor"] == [10, 20]                         # the home above a shop: 0 to a quarter
    assert r["peak_period"] == "weekday" and r["at_peak"]["at_home"] == [80, 80]


def test_flooding_everything_gives_the_census_total():
    b = [f["properties"] for f in json.loads((IMP / "buildings.geojson").read_text())["features"]]
    pop = json.loads((IMP / "population.json").read_text())["blocks"]
    total = sum(sum(v.values()) for v in pop.values())
    r = people.estimate(b, {i: {"depth": 1.0, "peak": None, "hazard": None} for i in range(len(b))}, pop, ALL_HOME)
    lo, hi = r["periods"]["night"]["at_home"]
    assert 0.97 * total < lo <= hi <= total + 5
    occ = json.loads((IMP / "occupancy.json").read_text())
    assert all(0 <= a <= b <= 1 for p in occ["at_home"].values() for a, b in p.values())


@pytest.mark.parametrize("show", [False, True])
def test_the_public_site_never_has_it(tmp_path, show):
    op, out = tmp_path / "op", tmp_path / "site"
    op.mkdir()
    write_demo_operational_dir(op, level="warning")
    secret = {"buildings": 1, "internal": True, "over_65": [987650, 987650], "under_15": [0, 0],
              "periods": {p: dict.fromkeys(("at_home", "ground_floor", "deep", "dangerous", "others"), [5, 10]) for p in people.PERIODS}}
    n = 0
    for f in op.glob("cycles/*/hydraulics/*/summary.json"):
        j = json.loads(f.read_text()); j["impacts"] = {"buildings_flooded": 1}; f.write_text(json.dumps(j))
        (f.parent / people.FILE).write_text(json.dumps(secret)); n += 1
    assert n
    build_site(op, out, **({"show_people": True} if show else {}))
    assert not list(out.rglob("*.private"))
    hits = [p for p in out.rglob("*") if p.is_file() and b"987650" in p.read_bytes()]
    assert [p.name for p in hits] == (["index.html"] if show else [])
