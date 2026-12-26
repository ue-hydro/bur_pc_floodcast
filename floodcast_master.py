#!/usr/bin/env python3
"""FLOODCAST MASTER: the whole operational loop in one readable file.

    while True:
        if a NEW weather forecast exists:                 # IF 1
            screen its precipitation
            if rain exceeds the threshold:                # IF 2  -> run hydrology (SUMMA-mizuRoute)
                run the ensemble, get discharge at the outlet
                if discharge exceeds the threshold:       # IF 3  -> run hydraulics (FLUXOS)
                    run FLUXOS, write the flood map
        publish files; sleep; repeat

Everything else (building the domain, model inputs, calibration) is done separately.
This file only orchestrates; it calls the small modules in ``floodcast.operational``.

    python floodcast_master.py examples/operational/alcacer_do_sal.toml            # forever
    python floodcast_master.py examples/operational/alcacer_do_sal.toml --once     # one pass
    python floodcast_master.py examples/operational/alcacer_do_sal.toml --cycle 2026111812
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from floodcast.operational import OPERATIONAL_VERSION, ifs, policies, screening
from floodcast.operational.config import OperationalConfig
from floodcast.operational.cycle import MESSAGES, CycleProcessor
from floodcast.operational.daemon import setup_logging
from floodcast.operational.store import iso, max_level, now_utc, write_json
from floodcast.operational.system import build_processor, parse_cycle

log = logging.getLogger("floodcast.master")
STOP = False
PROG = None  # Progress (live progress.json for the site)
RESTART = {"now": False}


EARLY_CHECK_H = 1.0   # start asking ECMWF this long before a run's usual publication time


POLL = {"asked": [], "gate": None, "gate_cycle": None, "said": None}   # what the last pass asked ECMWF, when the next window opens


def new_cycles(cfg: OperationalConfig, store) -> list[datetime]:
    """Forecast cycles ECMWF has published and we have not processed yet (oldest first).

    ECMWF open data appear at fixed times (~7 h after the 06/18 UTC runs, ~8 h after 00/12 UTC):
    a cycle is not asked for before EARLY_CHECK_H ahead of that, so between runs the loop sends
    no requests to ECMWF. POLL["gate"] is when the next check window opens (the loop sleeps until
    then); POLL["asked"] lists the cycles actually requested in this pass."""
    from floodcast.operational.site import CYCLE_STEP_H, ecmwf_publish_delay_h

    fc = cfg.forecast
    out, asked, gates = [], [], []
    now = now_utc()
    cands = sorted(ifs.cycle_candidates(now, fc.cycles, max_age_h=fc.max_cycle_age_h))
    nxt = (cands[-1] if cands else now.replace(minute=0, second=0, microsecond=0)) + timedelta(hours=CYCLE_STEP_H)
    for cycle in cands + [nxt]:
        if cycle in cands and store.is_complete(cycle):
            continue
        gate = cycle + timedelta(hours=ecmwf_publish_delay_h(cycle.hour) - EARLY_CHECK_H)
        if now < gate:
            gates.append((gate, cycle))
            continue   # too early: not published yet, no request
        asked.append(cycle)
        if ifs.cycle_is_available(cycle, source=fc.source, resolution=fc.resolution,
                                  max_lead_h=fc.screening_max_lead_h, ensemble=False):
            out.append(cycle)
    POLL["asked"] = [c for c in asked if c not in out]
    first = None if POLL["asked"] or not gates else min(gates)
    POLL["gate"], POLL["gate_cycle"] = (first if first else (None, None))
    return out


def next_wait_s(cfg: OperationalConfig, started: datetime) -> float:
    """Inside a check window: every poll interval. Before it: sleep until it opens, waking at most
    hourly for the APA gauge levels."""
    if POLL["gate"] is not None:
        return max(30.0, min((POLL["gate"] - now_utc()).total_seconds(), GAUGE_REFRESH_S))
    return max(30.0, cfg.poll_interval_minutes * 60 - (now_utc() - started).total_seconds())


def export_map_geometry(domain, dest: Path) -> None:
    """Light (simplified) basin geometry for the website maps: sub-basins and river reaches."""
    import json

    from shapely.geometry import mapping, shape

    dest.mkdir(parents=True, exist_ok=True)
    geo = domain.root / "geometry"
    for src, out, idf, tol in ((domain.hrus_geojson, "hrus.geojson", domain.hru_id_field, 0.002),
                               (geo / "river_network.geojson", "rivers.geojson", "segId", 0.0005)):
        if not src.is_file():
            continue
        feats = []
        for f in json.loads(src.read_text())["features"]:
            g = shape(f["geometry"]).simplify(tol, preserve_topology=True)
            props = {k: f["properties"][k] for k in (idf, "ups_area_km2") if k in f["properties"]}
            feats.append({"type": "Feature", "properties": props, "geometry": mapping(g)})
        text = json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":"))
        import re
        text = re.sub(r"(-?\d+\.\d{5})\d+", r"\1", text)  # ~1 m precision is plenty
        (dest / out).write_text(text)
    # whole-basin outline (all sub-basins merged) for the default reference layer on the maps
    from floodcast.operational import impacts
    impacts.export_outlines(domain.root, dest / impacts.OUTLINES)   # building outlines of the flood map
    if domain.hrus_geojson.is_file():
        from shapely.ops import unary_union

        polys = [shape(f["geometry"]).buffer(0) for f in json.loads(domain.hrus_geojson.read_text())["features"]]
        basin = unary_union(polys).buffer(0.0003).buffer(-0.0003).simplify(0.001, preserve_topology=True)
        doc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": getattr(domain, "name", "basin")}, "geometry": mapping(basin)}]}
        import re
        (dest / "basin.geojson").write_text(re.sub(r"(-?\d+\.\d{5})\d+", r"\1", json.dumps(doc, separators=(",", ":"))))


def precip_grid(tp, cycle: datetime, max_h: float = 72.0) -> dict:
    """Interval rain (mm) per native IFS grid cell, cropped to the domain bbox."""
    import numpy as np

    acc = np.asarray(tp.data, dtype=float) * 1000.0  # m -> mm, accumulated from step 0
    steps = np.asarray(tp.steps_h, dtype=float)
    if steps[0] > 0:
        acc = np.concatenate([np.zeros((1, *acc.shape[1:])), acc])
        steps = np.concatenate([[0.0], steps])
    inc = np.clip(np.diff(acc, axis=0), 0.0, None)
    keep = steps[1:] <= max_h
    dlat = float(abs(tp.lats[1] - tp.lats[0])) if len(tp.lats) > 1 else 0.25
    dlon = float(abs(tp.lons[1] - tp.lons[0])) if len(tp.lons) > 1 else 0.25
    return {
        "cycle": iso(cycle), "lats": [float(v) for v in tp.lats], "lons": [float(v) for v in tp.lons],
        "dlat": dlat, "dlon": dlon, "end_hours": [float(h) for h in steps[1:][keep]],
        "mm": np.round(inc[keep], 2).tolist(),  # (T, Y, X), north first
    }


def rank_scenarios_by_flow(p, q):
    """Relabel the three rainfall scenarios lower/central/upper by the river flow they give
    (policies.flow_order) everywhere they appear: flow rows, rain maps, rain totals, reach flows and
    the rain fed to the 3-D view. Each scenario keeps its rain rank as ``rain_rank``."""
    import numpy as np

    if q is None or q.shape[0] != 3:
        return q
    order = policies.flow_order(q)
    names = ("lower", "central", "upper")
    src = getattr(p, "last_ensemble_source", None) or {}
    for k, name in enumerate(names):   # remember how each forecast ranked by rain
        if name in (src.get("scenarios") or {}):
            src["scenarios"][name].setdefault("rain_rank", name)
    if order == [0, 1, 2]:
        return q

    def remap(d):
        if isinstance(d, dict) and all(n in d for n in names):
            old = {n: d[n] for n in names}
            for k, n in enumerate(names):
                d[n] = old[names[order[k]]]

    remap(src.get("scenarios"))
    remap((getattr(p, "last_precip_scenarios", None) or {}).get("mm_h"))
    remap((getattr(p, "last_precip_stats", None) or {}).get("scenario_cum"))
    remap((getattr(p.hydrology, "last_reach_flow", None) or {}).get("scenarios"))
    mr = getattr(p.hydrology, "last_member_rain", None)
    if mr is not None and np.asarray(mr.get("mm_h")).shape[0] == 3:
        mr["mm_h"] = np.asarray(mr["mm_h"])[order]
    log.info("scenarios re-ranked by river flow: lower/central/upper = rain %s",
             "/".join(names[i] for i in order))
    return q[order]


def write_precip_scenarios(path: Path, cycle: datetime, data: dict | None, step_h: int = 3,
                           max_h: int = 72) -> None:
    """Rain of the lower / central / upper scenarios on 0.25° cells, 3-hourly, for the rain map."""
    import numpy as np

    if not data:
        return
    cells = data["cells"]
    lats = sorted({c[0] for c in cells}, reverse=True)
    lons = sorted({c[1] for c in cells})
    out = {"cycle": iso(cycle), "dlat": 0.25, "dlon": 0.25, "lats": lats, "lons": lons, "scenarios": {}}
    for name, mm_h in data["mm_h"].items():
        mm_h = np.asarray(mm_h)[:max_h]
        n = mm_h.shape[0] // step_h
        sums = mm_h[: n * step_h].reshape(n, step_h, -1).sum(axis=1)       # (T3, HRU)
        grid = [[[None] * len(lons) for _ in lats] for _ in range(n)]
        for c_idx, cell in enumerate(sorted(set(map(tuple, cells)))):
            cols = [h for h, c in enumerate(cells) if tuple(c) == cell]
            y, x = lats.index(cell[0]), lons.index(cell[1])
            vals = sums[:, cols].mean(axis=1)
            for t in range(n):
                grid[t][y][x] = round(float(vals[t]), 2)
        out["scenarios"][name] = {"mm": grid}
        out["end_hours"] = [float((t + 1) * step_h) for t in range(n)]
    write_json(path, out)


def scenario_rain(p, scenario: str):
    """Hourly rain (mm/h) of a rainfall scenario on the sub-basin holding the FLUXOS window."""
    import numpy as np

    d = getattr(p, "last_precip_scenarios", None)
    name = {"p10": "lower", "p50": "central", "p90": "upper"}.get(scenario)
    if not d or name not in d.get("mm_h", {}):
        return None
    ids = d.get("hru_ids") or []
    hru = int(p.domain.raw.get("outlet", {}).get("outlet_hru_id", ids[-1] if ids else 0))
    col = ids.index(hru) if hru in ids else -1
    return np.asarray(d["mm_h"][name])[:, col]


def add_rain_to_forcing(scn_dir: Path, tp, cycle: datetime, domain, scenario_rain=None) -> None:
    """Forecast rain (mm/h) on the animation's clock (t_s): the scenario's rain on the sub-basin of the
    FLUXOS window when available, else the ECMWF control at the IFS cell over the town."""
    import json

    import numpy as np

    try:
        if scenario_rain is not None:
            for f in (scn_dir / "forcing.json", scn_dir / "webgl" / "forcing.json"):
                if not f.is_file():
                    continue
                doc = json.loads(f.read_text())
                start = datetime.fromisoformat(doc["sim_start_utc"].replace("Z", "+00:00"))
                offset = (start - cycle).total_seconds()
                doc["rain"] = [{"t_s": round(h * 3600 - offset), "mm_h": round(float(r), 2)}
                               for h, r in enumerate(scenario_rain)]
                doc["rain_source"] = "rainfall scenario, sub-basin of the FLUXOS window"
                write_json(f, doc)
            return
        if tp is None:
            return
        town = (domain.raw.get("outlet", {}) if hasattr(domain, "raw") else {})
        lat = float(town.get("town_lat", 38.3735)); lon = float(town.get("town_lon", -8.5127))
        iy = int(np.argmin(np.abs(np.asarray(tp.lats) - lat))); ix = int(np.argmin(np.abs(np.asarray(tp.lons) - lon)))
        acc = np.asarray(tp.data, dtype=float)[:, iy, ix] * 1000.0
        steps = np.asarray(tp.steps_h, dtype=float)
        if steps[0] > 0:
            acc = np.concatenate([[0.0], acc]); steps = np.concatenate([[0.0], steps])
        mm_h = np.clip(np.diff(acc), 0, None) / np.diff(steps)
        for f in (scn_dir / "forcing.json", scn_dir / "webgl" / "forcing.json"):
            if not f.is_file():
                continue
            doc = json.loads(f.read_text())
            start = datetime.fromisoformat(doc["sim_start_utc"].replace("Z", "+00:00"))
            offset = (start - cycle).total_seconds()
            doc["rain"] = [{"t_s": round(float(h0) * 3600 - offset), "mm_h": round(float(r), 2)}
                           for h0, r in zip(steps[:-1], mm_h)]
            doc["rain_source"] = f"ECMWF IFS control, 0.25° cell at {lat:.3f}N {lon:.3f}E"
            write_json(f, doc)
    except Exception as exc:
        log.warning("rain not added to FLUXOS forcing: %s", exc)


def failed_stage(status: dict, stage: str) -> bool:
    key = {"precip": "screening", "hydrology": "hydrology", "hydraulics": "hydraulics"}[stage]
    return (status["stages"].get(key) or {}).get("state") == "failed"


def handle_cycle(cfg: OperationalConfig, p: CycleProcessor, cycle: datetime, *, newest: bool) -> dict:
    """The three decisions. Failure at any stage => level 'unknown', never a silent 'no risk'."""
    fc, store = cfg.forecast, p.store
    out = store.cycle_dir(cycle)
    out.mkdir(parents=True, exist_ok=True)
    cache = p.cache_root / f"{cycle:%Y%m%d%H}"
    bbox = p.domain.bbox_tuple()
    status = {
        "domain_id": p.domain.domain_id, "cycle": iso(cycle), "issued_at": iso(now_utc()),
        "finished_at": None, "level": "unknown", "message": "", "errors": [],
        "stages": {"screening": {"state": "skipped", "triggered_hydrology": False, "reasons": []},
                   "hydrology": {"state": "skipped", "triggered_hydraulics": False, "reasons": []},
                   "hydraulics": {"state": "skipped", "scenarios": []}},
    }
    level = "none"
    control: dict = {}

    def fail(stage: str, exc: Exception) -> None:
        log.error("%s failed: %s\n%s", stage, exc, traceback.format_exc())
        status["errors"].append({"stage": stage, "type": type(exc).__name__, "message": str(exc)[:500]})
        status["stages"].setdefault(stage, {}).update(state="failed", finished_at=iso(now_utc()))

    prog = PROG
    if prog:
        prog.begin(cycle)
        prog.start("precip")
        p.on_progress = lambda stage, frac, detail="": prog.update(stage, frac, detail)
    # ---- IF 1: weather. Fetch the new forecast and screen the rain ------------------------
    try:
        paths = ifs.fetch(cycle, members=[0], fields=[f for f in ifs.ALL_FIELDS if f != "tp"],
                          max_lead_h=6, workdir=cache, source=fc.source, resolution=fc.resolution,
                          retries=fc.retries, fallback_sources=ifs.mirrors_for(fc.source))
        paths += ifs.fetch(cycle, members=[0], fields=["tp"], max_lead_h=fc.screening_max_lead_h,
                           workdir=cache, source=fc.source, resolution=fc.resolution,
                           retries=fc.retries, fallback_sources=ifs.mirrors_for(fc.source))
        control = {k[0]: v for k, v in ifs.read_grib(paths, bbox).items() if k[1] == 0}
        weights = p._weights_for(control["tp"])
        screen = screening.screen_precipitation(
            control["tp"], weights, p._areas_m2(), cfg.screening, cycle=cycle,
            product="ECMWF IFS HRES (control) 0.25°", min_lead_h=min(72, fc.screening_max_lead_h))
        write_json(out / "screening.json", screen)
        try:  # sea level at the Sado mouth (tide + surge); optional
            from floodcast.operational import tide as _tide

            td = _tide.fetch(cycle, max(72, int(cfg.hydraulics.simulated_hours)), cache / f"tide_{int(cfg.hydraulics.simulated_hours)}h.json")
            if td:
                write_json(out / "tide.json", td)
        except Exception as exc:
            log.warning("tide forecast unavailable: %s", exc)
        if prog:
            prog.update("precip", 0.2, "ECMWF IFS")
        try:  # rain on the native IFS grid for the animated map (first 72 h)
            write_json(out / "precip_grid.json", precip_grid(control["tp"], cycle, max_h=float(cfg.hydraulics.simulated_hours)))
        except Exception as exc:
            log.warning("precip_grid.json not written: %s", exc)
        rain_trigger = screen["decision"]["outcome"] == "activate"
        unsure = screen["decision"]["outcome"] == "indeterminate"
        status["stages"]["screening"] = {"state": "done", "finished_at": iso(now_utc()),
                                         "triggered_hydrology": rain_trigger or cfg.hydrology.always_run,
                                         "reasons": screen["decision"]["reasons"]}
        try:  # bookkeeping: keep the hydrological state chain advancing every cycle
            p.hydrology.advance_state(cycle, control, weights)
        except Exception as exc:
            fail("state", exc)
    except Exception as exc:
        fail("screening", exc)
        rain_trigger = unsure = False

    # ---- IF 2: rain is high enough -> hydrology (only for the newest forecast) ------------
    q = hours = None
    if newest and (rain_trigger or unsure or cfg.hydrology.always_run):
        try:
            members = p._ensemble_fields(cycle, cache, bbox)      # lower / central / upper rain
            status["stages"]["screening"]["finished_at"] = iso(now_utc())   # all rain sources collected
            if prog:
                prog.finish("precip")
                prog.start("hydrology")
                done_members = {"n": 0}

                def _member_done():
                    done_members["n"] += 1
                    prog.update("hydrology", done_members["n"] / 3.0, f"{done_members['n']}/3")
                p.hydrology.on_member_done = _member_done
            weights = p._weights_for(control["tp"]) if control else p._weights
            hours, q, state_info = p.hydrology.run_ensemble(cycle, members, weights, cache / "run")
            q = rank_scenarios_by_flow(p, q)
            outlet = {"seg_id": p.domain.outlet_seg_id, "name": p.domain.name,
                      "area_km2": p.domain.area_km2}
            summary = policies.scenario_summary(cycle, hours, q, cfg.hydrology, outlet=outlet,
                                                initial_state=state_info, precip=p.last_ensemble_source)
            write_precip_scenarios(out / "precip_scenarios.json", cycle, getattr(p, "last_precip_scenarios", None),
                                   max_h=int(cfg.hydraulics.simulated_hours))
            write_json(out / "hydrology" / "precip_ensemble.json",
                       {"cycle": iso(cycle), **p.last_ensemble_source, **p.last_precip_stats})
            write_json(out / "hydrology" / "summary.json", summary)
            if prog:
                prog.finish("hydrology")
            reach = getattr(p.hydrology, "last_reach_flow", None)
            if reach:
                write_json(out / "hydrology" / "reach_flow.json", {"cycle": iso(cycle), **reach})
            if getattr(p.hydrology, "last_dams", None):
                write_json(out / "hydrology" / "dams.json", p.hydrology.last_dams)
            p._write_discharge_csv(out / "hydrology" / "discharge.csv", cycle, hours, q)
            level = summary["decision"]["level"]
            flow_trigger = cfg.hydrology.always_run or policies.hydraulics_triggered(level, cfg.hydrology)
            status["stages"]["hydrology"] = {"state": "done", "finished_at": iso(now_utc()),
                                             "triggered_hydraulics": flow_trigger,
                                             "reasons": summary["decision"]["reasons"]}

            # ---- IF 3: flow is high enough -> hydraulics (FLUXOS flood map) ----------------
            if flow_trigger:
                done = []
                watcher = None
                remote = cfg.hydraulics.remote.enabled     # flood model run on the HPC cluster (hires.py)
                prepared: dict = {}
                if prog and remote:
                    prog.start("hydraulics")
                elif prog:
                    from floodcast.operational.progress import FluxosWatcher

                    prog.start("hydraulics")
                    watcher = FluxosWatcher(prog, [cache / "fluxos" / s_ for s_ in cfg.hydraulics.scenarios],
                                            cfg.hydraulics.simulated_hours + cfg.hydraulics.warmup_hours)  # warm-up snapshots count too
                    watcher.start()
                try:
                    from concurrent.futures import ThreadPoolExecutor

                    tide_bc = None
                    if cfg.hydraulics.tide_boundary:  # sea level from before the warm-up to the end of the run
                        try:
                            from floodcast.operational import tide as _tide

                            hs_ = cfg.hydraulics
                            pre = hs_.steady_max_hours if hs_.initial_condition == "steady" else hs_.warmup_hours
                            # +18 h: the mouth -> town transfer starts at the first high/low water
                            # (up to one tidal cycle, ~12.4 h, after the first sample) plus its lag
                            # (~1-2.5 h); 6 h left the boundary uncovered whenever the tide phase
                            # put that point after the run start, and FLUXOS then ran without tide.
                            back = int(pre + hs_.tide_lag_h) + 18
                            span = back + cfg.hydraulics.simulated_hours + 24
                            tide_bc = _tide.fetch(cycle - timedelta(hours=back), span,   # window in the name:
                                                  cache / f"tide_bc_m{back}h_{span}h.json")  # never reuse a shorter one
                        except Exception as exc:
                            log.warning("tide boundary series unavailable: %s", exc)

                    def run_one(scenario):
                        if remote:     # inputs only: inflow hydrograph, tide series, run window
                            prepared[scenario] = p.hydraulics.run(
                                cycle, scenario, hours, q, cache / "fluxos" / scenario, out / "hydraulics" / scenario,
                                member={"p10": 0, "p50": 1, "p90": 2}.get(scenario), tide=tide_bc, prepare_only=True)
                            return scenario
                        res = p.hydraulics.run(cycle, scenario, hours, q, cache / "fluxos" / scenario,
                                               out / "hydraulics" / scenario,
                                               member={"p10": 0, "p50": 1, "p90": 2}.get(scenario), tide=tide_bc)
                        write_json(out / "hydraulics" / scenario / "summary.json", res)
                        add_rain_to_forcing(out / "hydraulics" / scenario, control.get("tp"), cycle, p.domain,
                                            scenario_rain=scenario_rain(p, scenario))
                        if watcher:
                            watcher.mark_done(list(cfg.hydraulics.scenarios).index(scenario))
                        return scenario

                    errors_h = []
                    with ThreadPoolExecutor(max_workers=cfg.hydraulics.parallel_scenarios) as pool:
                        futs = {pool.submit(run_one, sc): sc for sc in cfg.hydraulics.scenarios}
                        for fut in futs:
                            try:
                                done.append(fut.result())
                            except Exception as exc:  # one scenario failing does not drop the others
                                errors_h.append(exc)
                    if errors_h and not done:
                        raise errors_h[0]
                    for exc in errors_h:
                        fail("hydraulics", exc)
                    if remote:
                        from floodcast.operational import hires

                        rs = cfg.hydraulics.remote
                        prepared = {s_: prepared[s_] for s_ in cfg.hydraulics.scenarios if s_ in prepared}
                        done = hires.run_cycle(
                            cfg, p.domain, cycle, out, cache, prepared,
                            on_progress=(lambda f: prog.update("hydraulics", f, "HPC")) if prog else None)
                        for s_ in done:
                            add_rain_to_forcing(out / rs.layer / s_, control.get("tp"), cycle, p.domain,
                                                scenario_rain=scenario_rain(p, s_))
                        if len(done) < len(prepared):
                            fail("hydraulics", RuntimeError(f"flood runs without results: "
                                                            f"{sorted(set(prepared) - set(done))}"))
                    status["stages"]["hydraulics"] = {"state": "done", "scenarios": done,
                                                      "finished_at": iso(now_utc())}
                    if not remote:
                        try:
                            from floodcast.operational.hydraulics import likelihood_map

                            likelihood_map(out / "hydraulics", float(p.hydraulics.info["cellsize"]))
                        except Exception as exc:
                            log.warning("likelihood map not produced: %s", exc)
                    try:   # forecast river level at the APA gauge (+ the measurements so far)
                        from floodcast.operational import gauges

                        gauges.ACCESS_FILE = store.root / "state" / "snirh_access.json"
                        pred = None
                        if remote:
                            from floodcast.operational.store import read_json as _rj

                            pred = hires.gauge_prediction(_rj(out / cfg.hydraulics.remote.layer / "level.json"))
                        gauges.update_cycle(out, p.domain, predicted=pred)
                    except Exception as exc:
                        log.warning("gauge level comparison not produced: %s", exc)
                except Exception as exc:
                    status["stages"]["hydraulics"] = {"state": "failed", "scenarios": done}
                    fail("hydraulics", exc)
                finally:
                    if watcher:
                        watcher.stop()
                        prog.finish("hydraulics", "done" if status["stages"]["hydraulics"].get("state") == "done" else "failed")
        except Exception as exc:
            fail("hydrology", exc)

    # ---- publish -------------------------------------------------------------------------
    if "failed" in (status["stages"]["screening"]["state"], status["stages"]["hydrology"]["state"]):
        final = "unknown"
    elif status["stages"]["hydrology"]["state"] == "done":
        final = max_level(level)
    elif status["stages"]["screening"]["state"] == "done" and not (rain_trigger or unsure):
        final = "none"
    else:
        final = "unknown"  # triggered but hydrology not run (older catch-up cycle)
    status["level"] = final
    status["message_pt"], status["message"] = MESSAGES[final]
    # input data not out yet, or Docker down: transient, so the next poll tries this cycle again
    unavailable = any(e.get("type") in ("IfsUnavailable", "DockerUnavailable") for e in status["errors"])
    age_h = (now_utc() - cycle).total_seconds() / 3600
    if unavailable and age_h < cfg.forecast.max_cycle_age_h:
        status["retry_pending"] = True   # not "finished": the next poll tries this cycle again
    else:
        status["finished_at"] = iso(now_utc())
    store.write_cycle_status(cycle, status)
    if newest:
        store.publish_latest(cycle, status, version=OPERATIONAL_VERSION,
                             uncalibrated=cfg.hydrology.thresholds_m3s.placeholder,
                             keep_cycles=cfg.publish.keep_cycles)
    if prog:
        for st in ("precip", "hydrology", "hydraulics"):
            cur = prog.doc.get("stages", {}).get(st, {}).get("state")
            if cur == "running":
                prog.finish(st, "failed" if failed_stage(status, st) else "done")
            elif cur == "pending":
                prog.skip(st)
        # next forecast cycle (+6 h), published by ECMWF ~7 h after its nominal time, plus run time
        prog.end(next_expected=cycle + timedelta(hours=13))
    log.info("cycle %s -> %s", iso(cycle), final)
    return status


SERIES_KEEP_CYCLES = 0   # 0 = keep the compressed FLUXOS series of every forecast (manual clean-up)


def prune_series(store, keep: int = SERIES_KEEP_CYCLES) -> None:
    """Delete fluxos_series.npz of all but the newest ``keep`` forecasts; keep <= 0 keeps all."""
    if keep <= 0:
        return
    cycles = sorted({f.parents[2] for f in (store.root / "cycles").glob("*/hydraulics/*/fluxos_series.npz")})
    for cdir in cycles[:-keep]:
        for f in cdir.glob("hydraulics/*/fluxos_series.npz"):
            f.unlink(missing_ok=True)


def compact_cache(store, p, cycle: datetime) -> None:
    """Crop this forecast's ECMWF downloads to the basin (GB -> MB), keeping them reusable."""
    from floodcast.operational.cache_compact import compact_cycle

    try:
        res = compact_cycle(store.root / "cache" / f"{cycle:%Y%m%d%H}", p.domain.bbox_tuple())
        if "before_mb" in res:
            log.info("download cache of %s cropped to the basin: %.0f MB -> %.0f MB",
                     iso(cycle), res["before_mb"], res["after_mb"])
    except Exception as exc:  # never fatal
        log.warning("cache compaction of %s skipped: %s", iso(cycle), exc)


def forecast_complete(status: dict | None) -> bool:
    """True when the cycle produced a full, up-to-date set of results: rain screening done, and the
    flow (hydrology) and flood (hydraulics) stages done whenever they were triggered; nothing failed."""
    if not status or status.get("retry_pending") or status.get("errors"):
        return False
    st = status.get("stages") or {}
    scr, hyd, hdr = st.get("screening") or {}, st.get("hydrology") or {}, st.get("hydraulics") or {}
    if scr.get("state") != "done":
        return False
    if scr.get("triggered_hydrology") and hyd.get("state") != "done":
        return False
    if hyd.get("triggered_hydraulics") and hdr.get("state") != "done":
        return False
    return True


def publish_site(cfg: OperationalConfig, store, push: bool = False) -> None:
    """Rebuild the static website (local copy, always). ``push`` = also run ``[publish]
    post_command`` (GitHub -> Cloudflare): only after a complete forecast, so the public page never
    shows a half-updated set of results."""
    if cfg.publish.output_dir is None:
        return
    from floodcast.operational.hydraulics import inject_operational_adapter
    from floodcast.operational.site import build_site

    cyc_root = store.root / "cycles"
    for wd in (*cyc_root.glob("*/hydraulics/*/webgl"), *cyc_root.glob(f"*/{cfg.hydraulics.remote.layer}/*/webgl")):   # viewers get the current adapter
        try:
            inject_operational_adapter(wd)
        except OSError:
            pass
    build_site(store.root, cfg.publish.output_dir, site_title=cfg.publish.site_title,
               base_url=cfg.publish.base_url, chat_endpoint=cfg.publish.chat_endpoint,
               webcams=[w.model_dump() for w in cfg.publish.webcams], test_layers=cfg.publish.test_layers, test_layer_cycles=cfg.publish.test_layer_cycles, main_model=cfg.publish.main_model)
    if push and cfg.publish.post_command:
        import subprocess

        try:
            res = subprocess.run(cfg.publish.post_command, shell=True, cwd=cfg.publish.output_dir,
                                 check=True, timeout=cfg.publish.post_command_timeout_s,
                                 capture_output=True, text=True)
            for line in res.stdout.splitlines():   # "publish: GitHub: pushed ..." lines -> terminal
                if "publish:" in line and "no change" not in line:
                    log.info(line.split("publish:", 1)[1].strip())
        except (subprocess.SubprocessError, OSError) as exc:
            log.error("publish.post_command failed: %s", type(exc).__name__)


GAUGE_REFRESH_S = 3600   # APA real-time levels: re-fetched hourly while a forecast window is open
_gauge_last = {"t": 0.0}


def refresh_gauges(cfg: OperationalConfig, store, p, force: bool = False) -> bool:
    """Fetch new APA gauge measurements for the recent forecasts; True when any were added."""
    if not force and time.monotonic() - _gauge_last["t"] < GAUGE_REFRESH_S:
        return False
    _gauge_last["t"] = time.monotonic()
    from floodcast.operational import gauges

    gauge = gauges.gauge_config(p.domain)
    if gauge is None:
        return False
    # SNIRH is a public server: the last request time and any back-off survive restarts, and all
    # recent forecasts share ONE download (sliced per forecast) instead of one request each.
    gauges.ACCESS_FILE = store.root / "state" / "snirh_access.json"
    if gauges.snirh_paused() > 0 or (not force and gauges.last_request_age() < GAUGE_REFRESH_S - 60):
        return False
    changed = False
    cutoff = now_utc() - timedelta(days=7)
    todo = []
    cyc_root = store.root / "cycles"   # forecasts with a flood model run (here or on the cluster)
    for cdir in sorted({d.parent for d in cyc_root.glob("*/hydraulics")} | {f.parent for f in cyc_root.glob(f"*/{gauges.FILE}")}):
        try:
            if parse_cycle(cdir.name) < cutoff:
                continue
            f = cdir / gauges.FILE
            if f.is_file() and (json.loads(f.read_text()).get("observed") or {}).get("complete"):
                continue
            todo.append(cdir)
        except Exception:
            continue
    if not todo:
        return False
    try:
        gauges.prefetch_observed(gauge, cutoff - timedelta(hours=gauges.OBS_BEFORE_H),
                                 now_utc() + timedelta(hours=1))
    except Exception as exc:
        log.warning("APA gauge %s: measurements unavailable (%s); next try after the pause", gauge.get("code"), exc)
        return False
    for cdir in todo:
        try:
            if parse_cycle(cdir.name) < cutoff:
                continue
            f = cdir / gauges.FILE
            before = json.loads(f.read_text()) if f.is_file() else {}
            if (before.get("observed") or {}).get("complete"):
                continue
            n0 = len((before.get("observed") or {}).get("times_utc") or [])
            doc = gauges.update_cycle(cdir, p.domain)
            n1 = len(((doc or {}).get("observed") or {}).get("times_utc") or [])
            if n1 != n0 or (doc and not before):
                changed = True
                log.info("APA gauge: %s measurements now %d (forecast %s)", gauges.gauge_config(p.domain).get("code"),
                         n1, cdir.name)
        except Exception as exc:   # never fatal
            log.warning("APA gauge refresh for %s failed: %s", cdir.name, exc)
    return changed


HIRES_CHECK_S = 300      # 2 m results are copied in from the HPC driver: looked for every 5 min
HIRES_SETTLE_S = 180     # ... and used only once the copy has been quiet this long


def hires_arrived(cfg: OperationalConfig, store) -> bool:
    """New or changed 2 m results (cycles/<id>/hires_2m) in the newest forecasts: True once, when
    the files have stopped changing, so the page is rebuilt with them."""
    from floodcast.operational.store import read_json

    if "hires_2m" not in (*cfg.publish.test_layers, cfg.publish.main_model):
        return False
    sig, newest = {}, 0.0
    for d in sorted((store.root / "cycles").glob("*/hires_2m"))[-3:]:
        for f in (d / "level.json", d / "likelihood.json", *sorted(d.glob("*/summary.json"))):
            if f.is_file():
                sig[str(f.relative_to(store.root))] = int(f.stat().st_mtime)
        newest = max([newest] + [q.stat().st_mtime for q in d.rglob("*") if q.is_file()])
    state = store.root / "state" / "hires_seen.json"
    if not sig or sig == read_json(state, None) or time.time() - newest < HIRES_SETTLE_S:
        return False
    write_json(state, sig)
    return True


def latest_complete(store) -> bool:
    """The forecast on the site is complete (so a refreshed page may go online)."""
    from floodcast.operational.store import read_json

    latest = read_json(store.root / "latest.json", {}) or {}
    try:
        c = datetime.fromisoformat(latest["cycle"].replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return False
    return forecast_complete(read_json(store.root / "cycles" / f"{c:%Y%m%d%H}" / "status.json", {}))


def idle_status(store, wait_s: float, processed: int) -> None:
    """Log what the loop is waiting for: one line per real ECMWF check, and one line (not repeated)
    when it goes to sleep until the next check window."""
    from floodcast.operational.store import read_json

    if processed:
        POLL["said"] = None
        return
    nxt = (datetime.now() + timedelta(seconds=wait_s)).strftime("%H:%M")
    if POLL["asked"]:
        runs = ", ".join(f"{c:%d/%m %H} UTC" for c in POLL["asked"])
        log.info("checked ECMWF: %s not published yet | next check %s", runs, nxt)
        POLL["said"] = None
        return
    gate = POLL["gate"]
    if gate is None or POLL["said"] == gate:
        return   # already said; APA/tide refreshes run quietly
    POLL["said"] = gate
    from floodcast.operational.site import ecmwf_publish_delay_h

    latest = read_json(store.root / "latest.json", {}) or {}
    shown = latest.get("cycle", "none yet").replace("T", " ").replace(":00:00Z", " UTC")
    run = POLL["gate_cycle"]
    due = run + timedelta(hours=ecmwf_publish_delay_h(run.hour))
    log.info("idle until %s: next ECMWF run %s UTC expected ~%s; no ECMWF requests before then "
             "(APA level refreshed hourly) | on the site: %s (level %s)",
             gate.astimezone().strftime("%H:%M"), f"{run:%H}", due.astimezone().strftime("%H:%M"),
             shown, latest.get("level", "?"))


def git_update_available(repo: Path) -> bool:
    """True after fast-forwarding to new commits on the tracked GitHub branch (then we restart)."""
    import subprocess

    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, timeout=120)

    up = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if up.returncode != 0:
        return False  # branch not tracking a remote
    if git("fetch", "--quiet").returncode != 0:
        log.warning("auto-update: git fetch failed")
        return False
    behind = git("rev-list", "--count", "HEAD..@{u}").stdout.strip()
    if not behind or behind == "0":
        return False
    if git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        log.warning("auto-update: local changes present; not pulling")
        return False
    res = git("merge", "--ff-only", "@{u}")
    if res.returncode != 0:
        log.warning("auto-update: cannot fast-forward (%s)", res.stderr.strip()[:200])
        return False
    log.info("auto-update: pulled %s new commit(s); restarting on the new code", behind)
    return True


def main() -> int:
    global STOP
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("config", type=Path)
    ap.add_argument("--once", action="store_true", help="one pass, then exit")
    ap.add_argument("--cycle", help="process this cycle (e.g. 2026111812) instead of polling")
    ap.add_argument("--auto-update", action="store_true",
                    help="follow the GitHub branch: pull new commits between passes and restart on them "
                         "(code/design changes go online automatically)")
    ap.add_argument("--hindcast", metavar="CYCLE",
                    help="re-run a PAST cycle (e.g. 2025121800) from scratch in run/hindcasts/<CYCLE>: warm the model "
                         "state from archived IFS (AWS mirror) up to that time, then run the full chain")
    ap.add_argument("--spinup-days", type=int, default=30, help="hindcast state warm-up length (days)")
    args = ap.parse_args()

    cfg = OperationalConfig.from_file(args.config)
    if args.hindcast:
        # isolated data + site for the hindcast; the operational state is never touched
        root = Path(cfg.data_root).parent / "hindcasts" / args.hindcast
        cfg = cfg.model_copy(update={
            "data_root": root / "data",
            "publish": cfg.publish.model_copy(update={"output_dir": root / "site", "post_command": ""}),
        })
        from floodcast.operational.system import spinup

        setup_logging(cfg, "hindcast")
        log.info("hindcast %s: warming the state for %d days from archived IFS", args.hindcast, args.spinup_days)
        spinup(cfg, end=parse_cycle(args.hindcast), days=args.spinup_days, source="aws")
        args.cycle = args.hindcast
    domain, store, p = build_processor(cfg)
    global PROG
    from floodcast.operational.progress import Progress

    PROG = Progress(store.root, cfg.publish.output_dir)
    setup_logging(cfg, domain.domain_id)
    for noisy in ("ecmwf.opendata", "ecmwf.opendata.utils", "urllib3", "filelock"):
        logging.getLogger(noisy).setLevel(logging.ERROR)   # keep the terminal readable
    log.info("floodcast loop started (checks every %d min; progress shown below)", cfg.poll_interval_minutes)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: globals().update(STOP=True))

    from filelock import FileLock, Timeout

    lock = FileLock(str(store.root / "master.lock"))
    store.root.mkdir(parents=True, exist_ok=True)
    try:
        lock.acquire(timeout=0)
    except Timeout:
        sys.exit("another floodcast_master is already running")

    try:
        export_map_geometry(domain, store.root / "geometry")
    except Exception:
        log.exception("map geometry export failed")
    try:
        try:  # show a page ("no reliable data yet") immediately, not an empty folder
            publish_site(cfg, store)
        except Exception:
            log.exception("initial site build failed")
        while not STOP:
            started = now_utc()
            cycles = []
            try:   # tide boundary: recalibrated against the APA gauge once a day (keeps the last good one)
                from floodcast.operational import tide_calibration

                p.hydraulics.tide_transfer_override = tide_calibration.refit_if_due(domain, store.root / "state")
            except Exception:
                log.exception("tide calibration failed")
            try:
                cycles = [parse_cycle(args.cycle)] if args.cycle else new_cycles(cfg, store)
                for i, cycle in enumerate(cycles):
                    if STOP:
                        break
                    write_json(store.root / "health.json",
                               {"state": "processing", "cycle": iso(cycle), "time": iso(now_utc())})
                    try:  # show "computation in progress" on the site straight away
                        publish_site(cfg, store)
                    except Exception:
                        log.exception("site refresh failed")
                    status = None
                    try:
                        status = handle_cycle(cfg, p, cycle, newest=(i == len(cycles) - 1))
                    except Exception:  # one bad cycle must never kill the service
                        log.exception("cycle %s crashed", iso(cycle))
                    try:
                        prune_series(store)
                    except OSError:
                        log.warning("could not prune old FLUXOS series")
                    newest = i == len(cycles) - 1
                    if newest and forecast_complete(status):
                        log.info("forecast %s complete (rain, flow, flood): publishing online", iso(cycle))
                        publish_site(cfg, store, push=True)
                    if status and not status.get("retry_pending"):
                        compact_cache(store, p, cycle)
                    elif newest:
                        log.info("forecast %s not complete: online page left unchanged", iso(cycle))
                publish_site(cfg, store)
                write_json(store.root / "health.json",
                           {"state": "idle", "time": iso(now_utc()), "processed": len(cycles)})
            except Exception:
                log.exception("polling pass failed")
                write_json(store.root / "health.json", {"state": "error", "time": iso(now_utc())})
            if args.once or args.cycle:
                break
            if args.auto_update and git_update_available(Path(__file__).resolve().parent):
                RESTART["now"] = True
                break
            try:   # new APA measurements -> page refreshed (online only if its forecast is complete)
                if refresh_gauges(cfg, store, p):
                    publish_site(cfg, store, push=latest_complete(store))
            except Exception:
                log.exception("gauge refresh failed")
            wait = next_wait_s(cfg, started) if not args.cycle else 30.0
            idle_status(store, wait, processed=len(cycles))
            end = time.monotonic() + wait
            nxt = 0.0
            while not STOP and time.monotonic() < end:
                if time.monotonic() >= nxt:
                    nxt = time.monotonic() + HIRES_CHECK_S
                    try:
                        if hires_arrived(cfg, store):
                            log.info("2 m model results arrived: page refreshed")
                            publish_site(cfg, store, push=latest_complete(store))
                    except Exception:
                        log.exception("2 m results check failed")
                time.sleep(1)
    finally:
        lock.release()
    if RESTART["now"]:  # re-exec on the updated code (site is rebuilt and published at start-up)
        os.execv(sys.executable, [sys.executable, *sys.argv])
    return 0


if __name__ == "__main__":
    sys.exit(main())
