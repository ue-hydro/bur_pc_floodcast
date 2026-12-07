# Operational output contract

Everything the operational system publishes is plain files under
`<data_root>/operational/<domain_id>/`. The public website is generated **only**
from these files (`floodcast operate site`), so the engine and the site are
decoupled.

```
<data_root>/operational/<domain_id>/
  latest.json                 pointer to the newest completed cycle + current alert level
  history.json                list of past cycles (newest first), compact
  cycles/<YYYYmmddHH>/
    status.json               cycle summary (schema below)
    screening.json            precipitation screening (always present)
    hydrology/summary.json    only if hydrology was triggered
    hydrology/discharge.csv   time_utc,member_0,member_1,...  (m3/s at the outlet)
    hydraulics/<scenario>/    only if hydraulics was triggered
      summary.json
      max_depth.png           transparent PNG, depth colour ramp, georeferenced by bounds in summary.json
      max_depth.geojson       (optional) polygons by depth class
      depth_timeseries.csv    time_utc, wet_area_km2, max_depth_m, volume_m3
```

All timestamps are UTC ISO-8601 with `Z`. Discharge in m3/s, depth in m,
precipitation in mm (kg m-2).

## latest.json

```json
{
  "domain_id": "alcacer_do_sal",
  "name": "Alcácer do Sal (Sado)",
  "cycle": "2026-11-18T12:00:00Z",
  "updated_at": "2026-11-18T18:41:07Z",
  "level": "none",                      
  "level_label": "No action",           
  "message": "…short human sentence…",
  "path": "cycles/2026111812/status.json",
  "system": {"version": "…", "uncalibrated": true}
}
```

`level` is one of `none`, `watch`, `warning`, `alert`, `unknown` (data/model failure).

## status.json

```json
{
  "domain_id": "alcacer_do_sal",
  "cycle": "2026-11-18T12:00:00Z",
  "issued_at": "…Z", "finished_at": "…Z",
  "level": "watch",
  "message": "…",
  "stages": {
    "screening":  {"state": "done|skipped|failed", "triggered_hydrology": true,  "reasons": ["PRECIP_48H_ABOVE_WATCH"]},
    "hydrology":  {"state": "done|skipped|failed", "triggered_hydraulics": false, "reasons": []},
    "hydraulics": {"state": "done|skipped|failed", "scenarios": ["p90"]}
  },
  "errors": []
}
```

## screening.json

```json
{
  "forecast_cycle": "…Z", "member": 0, "product": "ifs control 0.25°",
  "areal_mean_precip_mm": {"times_utc": ["…Z"], "interval_mm": [0.0, …], "cumulative_mm": [0.0, …]},
  "windows": [{"hours": 24, "max_areal_mean_mm": 31.2, "max_hru_mm": 55.0, "start_utc": "…Z"}],
  "thresholds": {"watch": {"24": 30, "48": 50}, "warning": {"24": 60, "48": 90}},
  "decision": {"outcome": "activate|do_not_activate|indeterminate", "level": "none|watch|warning", "reasons": ["…"]}
}
```

## hydrology/summary.json

```json
{
  "outlet": {"seg_id": 123, "name": "Sado at Alcácer do Sal", "area_km2": 6200},
  "members": 11,
  "times_utc": ["…Z"],
  "quantiles_m3s": {"p10": [..], "p50": [..], "p90": [..], "min": [..], "max": [..]},
  "peak": {"p50_m3s": 0, "p90_m3s": 0, "max_m3s": 0, "time_of_p50_peak_utc": "…Z"},
  "thresholds_m3s": {"watch": 300, "warning": 600, "alert": 1000},
  "exceedance_probability": {"watch": 0.4, "warning": 0.1, "alert": 0.0},
  "decision": {"outcome": "activate|do_not_activate|indeterminate", "level": "none|watch|warning|alert", "reasons": ["…"]},
  "initial_state": {"valid_time_utc": "…Z", "age_hours": 6.0, "spinup": "…"}
}
```

## hydraulics/<scenario>/summary.json

```json
{
  "scenario": "p90",
  "bounds_wgs84": {"west": .., "south": .., "east": .., "north": ..},
  "crs": "EPSG:32629",
  "max_depth_m": 0.0, "flooded_area_km2": 0.0,
  "inflow_peak_m3s": 0.0, "simulated_hours": 72,
  "image": "max_depth.png",
  "caveats": ["DSM-based terrain, river bathymetry not resolved", "…"]
}
```

## Test layers (off by default)

A test layer is an extra product shown on the site for evaluation. It lives in its own folder
under the cycle and is drawn, and its files published, only when it is listed in the
configuration: `[publish] test_layers = ["hires_2m"]`. With the list empty the site is built
exactly as without the files.

### cycles/<YYYYmmddHH>/hires_2m/level.json

Level at the town gauge from the 2 m LiDAR model run on a GPU (Deucalion), written by
`deploy/hpc_2m/site_export.py`. Drawn as a dotted purple line on the river-level chart
(section 3), with its mean error against the gauge. It never enters the alert level.

```json
{
  "layer": "hires_2m", "test": true, "grid_m": 2,
  "cycle": "…Z", "forecast_start_utc": "…Z", "forecast_hours": 72, "tide_delay_h": 1.0,
  "times_utc": ["…Z"], "p10": [..], "p50": [..], "p90": [..]
}
```

Levels in m above mean sea level, hourly, from 6 h after the model start to the forecast end.

### cycles/<YYYYmmddHH>/hires_2m/<scenario>/ and hires_2m/likelihood.json

The same files as `hydraulics/<scenario>/` (summary.json, max_depth.png, frames/, arrival, hazard and
duration layers, impacts inside the summary, webgl/ viewer, forcing.json), computed from the 2 m run
by `deploy/hpc_2m/site_products.py` with the operational post-processing. `summary.json` adds
`"test": true` and `"grid_m": 2`. The 3-D viewer uses the frames thinned to 8 m. When the layer is
on, the site writes a second page, `hires_2m.html`, next to each forecast page: sections 4 and 5
(maps, animation, impacts) come from these files, everything else from the 20 m forecast, and a
switch at the top of section 4 links the two pages.
