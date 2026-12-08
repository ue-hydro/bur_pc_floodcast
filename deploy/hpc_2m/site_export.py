#!/usr/bin/env python3
"""Write the site's 2 m test layer for one cycle from the Deucalion products.

    python3 site_export.py [cycle ...]      # default: every cycle already pulled into data/

Output: data/site/<cycle>/hires_2m/level.json, the file the site reads from
cycles/<cycle>/hires_2m/level.json when `[publish] test_layers = ["hires_2m"]`. Nothing is sent
anywhere: copying the file to the operational store is a separate, deliberate step.

    {"layer": "hires_2m", "test": true, "grid_m": 2, "cycle": "...Z", "forecast_start_utc": "...Z",
     "forecast_hours": 72, "tide_delay_h": 1.0, "times_utc": [...], "p10": [...], "p50": [...], "p90": [...]}

Levels are m above mean sea level at gauge 23F/01H, hourly, from 6 h after the model start (the
first hours only fill the channel) to the end of the forecast.
"""
import json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
UTC = timezone.utc
SCEN = ("p10", "p50", "p90")
FILL_H = 6
OLD_TIDE_TIMING = {"2026120612"}   # run before the 1 h tide delay was added to the driver
Z = "%Y-%m-%dT%H:%M:%SZ"


def export(cycle: str, tide_delay_h: float = 1.0) -> Path | None:
    series, fc0, hours = {}, None, None
    for s in SCEN:
        d = DATA / cycle / "m2" / s
        if not (d / "products.npz").is_file() or not (d / "modset.json").is_file():
            continue
        p = np.load(d / "products.npz")
        t0 = datetime.strptime(json.loads((d / "modset.json").read_text())["SIM_DATETIME_START"],
                               "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        warm = int(json.loads(str(p["meta"]))["warmup_s"])
        fc0 = t0 + timedelta(seconds=warm)
        lv = {t0 + timedelta(seconds=int(t)): float(v) for t, v in zip(p["t_s"], p["gauge_level_msl"])
              if np.isfinite(v) and int(t) >= FILL_H * 3600}
        series[s] = lv
        hours = round((max(lv) - fc0).total_seconds() / 3600)
    if "p50" not in series:
        return None
    times = sorted(series["p50"])
    doc = {"layer": "hires_2m", "test": False, "grid_m": 2, "engine": "FLUXOS v2, GPU (Deucalion)",
           "cycle": datetime.strptime(cycle[:10], "%Y%m%d%H").replace(tzinfo=UTC).strftime(Z),
           "forecast_start_utc": fc0.strftime(Z), "forecast_hours": hours, "tide_delay_h": 0.0 if cycle in OLD_TIDE_TIMING else tide_delay_h,
           "generated_utc": datetime.now(UTC).strftime(Z),
           "times_utc": [t.strftime(Z) for t in times]}
    for s, lv in series.items():
        doc[s] = [None if t not in lv else round(lv[t], 3) for t in times]
    out = DATA / "site" / cycle[:10] / "hires_2m" / "level.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, separators=(",", ":")))
    return out


def main():
    cycles = sys.argv[1:] or sorted(p.name for p in DATA.iterdir() if p.name.isdigit() and len(p.name) == 10)
    for c in cycles:
        out = export(c)
        print(c, "->", out if out else "no 2 m products pulled yet")


if __name__ == "__main__":
    main()
