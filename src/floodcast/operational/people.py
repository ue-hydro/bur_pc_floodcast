"""How many people a flood may reach: residents by depth and time of day, and other people present.

INTERNAL until ANEPC has reviewed it: the result is written as ``people.private`` (a suffix the site
never copies) and only ``build_site(show_people=True)`` shows it. No command that builds the public
site passes that; it is meant for a private copy.

Residents: INE Censos 2021 gives them per block (``impact/population.json``, build_population.py). They
are shared among the homes of the block in two ways, by floor area and equally per home; the two
results, with the low and high presence shares of ``impact/occupancy.json``, give the range. The shares
and the people per 100 m2 of shops, schools... are ASSUMPTIONS, not measurements. ``others`` (people in
shops, schools...) is so uncertain (a factor of about 6) that the page leaves it out.

Only totals are returned, widened to multiples of 5: a figure for a single building would be invented
precision about identifiable households.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = "people.private"
PERIODS = ("night", "weekday", "weekend")
AGES = ("0-14", "15-24", "25-64", "65+")
DEEP_M = 0.50
HAZARD_PEOPLE = 3        # ARR H3: dangerous for children and older people
FIXED_HOLIDAYS = {(1, 1), (4, 25), (5, 1), (6, 10), (8, 15), (10, 5), (11, 1), (12, 1), (12, 8), (12, 25)}
# floors (fewest, most) per class; the ground-floor share of the residents is 1 / floors
FLOORS = {"1-2": (1, 2), "3+": (3, 5), "unknown": (1, 2)}
# where to put the residents of a block: its homes, else country houses, else whatever stands there
HOME_ORDER = (("homes",), ("rural",), ("unknown", "farm"), ("public", "tourism", "shops_services", "industry", "annex"))


def period(when: datetime) -> str:
    t = when.astimezone(ZoneInfo("Europe/Lisbon"))
    if not 8 <= t.hour < 20:
        return "night"
    return "weekend" if t.weekday() >= 5 or (t.month, t.day) in FIXED_HOLIDAYS else "weekday"


def _floors(p: dict) -> tuple[float, float]:
    """(fewest, most) floors of a building; ``mixed`` blocks take the average of their two classes."""
    if p.get("floors"):
        return p["floors"], p["floors"]
    if p.get("floors_cls") == "mixed":
        a, b, w = FLOORS["1-2"], FLOORS["3+"], p.get("p3", 0.5)
        return a[0] * (1 - w) + b[0] * w, a[1] * (1 - w) + b[1] * w
    return FLOORS[p.get("floors_cls", "unknown")]


def _ground(p: dict) -> tuple[float, float]:
    """(low, high) share of the residents who live on the ground floor."""
    lo, hi = _floors(p)
    return (0.0, min(0.5, 1 / lo)) if p.get("ground") else (1 / hi, 1 / lo)


def allocate(buildings: list[dict], population: dict) -> tuple[list[dict], list[dict]]:
    """Residents per age group of every building, shared by floor area and equally."""
    by_block = defaultdict(list)
    for i, p in enumerate(buildings):
        if p.get("block"):
            by_block[p["block"]].append(i)
    area, equal = [{} for _ in buildings], [{} for _ in buildings]
    for block, ages in population.items():
        here = by_block.get(block, ())
        homes = next((h for uses in HOME_ORDER if (h := [i for i in here if buildings[i].get("use") in uses])), [])
        if not homes:
            continue
        w = [buildings[i].get("area_m2", 1) * sum(_floors(buildings[i])) / 2 for i in homes]
        for i, wi in zip(homes, w):
            area[i] = {a: n * wi / sum(w) for a, n in ages.items()}
            equal[i] = {a: n / len(homes) for a, n in ages.items()}
    return area, equal


def _span(lo: float, hi: float) -> list[int]:
    return [5 * math.floor(lo / 5 + 1e-9), 5 * math.ceil(hi / 5 - 1e-9)]


def estimate(buildings: list[dict], wet: dict[int, dict], population: dict, occupancy: dict) -> dict:
    """``wet``: building index -> {"depth", "peak" (datetime | None), "hazard" (int | None)}."""
    shares = allocate(buildings, population)

    def residents(per, keep=lambda w: True, ages=AGES, ground=False):
        """(low, high) residents at home in the flooded buildings; ``per(w)`` = the time of day there."""
        lows, highs = [], []
        for table in shares:
            lo = hi = 0.0
            for i, w in wet.items():
                if not keep(w):
                    continue
                g = _ground(buildings[i]) if ground else (1.0, 1.0)
                home = occupancy["at_home"][per(w)]
                lo += g[0] * sum(table[i].get(a, 0) * home[a][0] for a in ages)
                hi += g[1] * sum(table[i].get(a, 0) * home[a][1] for a in ages)
            lows.append(lo); highs.append(hi)
        return _span(min(lows), max(highs))

    def others(per):
        lo = hi = 0.0
        for i, w in wet.items():
            p = buildings[i]
            a, b = occupancy["per_100_m2"][per(w)].get(p.get("ground") or p.get("use"), (0, 0))
            lo += a * p.get("area_m2", 0) / 100; hi += b * p.get("area_m2", 0) / 100
        return _span(lo, hi)

    def deep(w):
        return w["depth"] >= DEEP_M

    def dangerous(w):
        return (w.get("hazard") or 0) >= HAZARD_PEOPLE

    def row(per):
        return {"at_home": residents(per), "ground_floor": residents(per, ground=True), "deep": residents(per, deep),
                "dangerous": residents(per, dangerous), "others": others(per)}
    out = {"internal": True, "buildings": len(wet), "periods": {k: row(lambda w, k=k: k) for k in PERIODS},
           "over_65": residents(lambda w: "night", ages=("65+",)), "under_15": residents(lambda w: "night", ages=("0-14",)),
           "source": "INE, Censos 2021; presence shares assumed"}
    if wet and all(w.get("peak") for w in wet.values()):
        out["at_peak"] = row(lambda w: period(w["peak"]))
        n = [period(w["peak"]) for w in wet.values()]
        out["peak_period"] = max(PERIODS, key=n.count)
    return out


def write(scn_dir: Path, domain_root: Path, buildings: list[dict], wet: dict[int, dict]) -> dict | None:
    """Writes ``people.private`` next to the flood maps; None when the domain has no census table."""
    imp = Path(domain_root) / "impact"
    if not (imp / "population.json").is_file() or not (imp / "occupancy.json").is_file():
        return None
    pop = json.loads((imp / "population.json").read_text())["blocks"]
    res = estimate(buildings, wet, pop, json.loads((imp / "occupancy.json").read_text()))
    (Path(scn_dir) / FILE).write_text(json.dumps(res, indent=1))
    return res
