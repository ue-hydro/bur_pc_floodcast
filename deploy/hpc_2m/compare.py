#!/usr/bin/env python3
"""Compare the 2 m Deucalion runs with the 20 m operational forecast and the town gauge.

    python3 compare.py            # every cycle that has 2 m products
    python3 compare.py 2026120612 # one cycle

For each cycle: hourly level at gauge 23F/01H (2 m, 20 m, observed), flooded area and flooded
buildings inside the 2 m box. Writes report/levels_<cycle>.png, report/table.csv, report/README.md.
Observations come from SNIRH through floodcast's own (rate-limited) reader, at most once an hour.
"""
import csv, json, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "src"))
from floodcast.operational import gauges, impacts  # noqa: E402
from floodcast.operational.domain import Domain  # noqa: E402

sys.path.insert(0, str(HERE))
from hosts import KHROM, DEUC, ROOT, SERVER_DATA  # noqa: E402  (hosts.json, not in git)

K_CYC = f"{SERVER_DATA}/cycles"
D_CYC = f"{ROOT}/cycles"
SCEN = ("p10", "p50", "p90")
DATA, REPORT = HERE / "data", HERE / "report"
WET = 0.10
DOM_ROOT = REPO / "domains/alcacer_do_sal"
INFO2 = json.loads((DOM_ROOT / "fluxos_2m/dem_info.json").read_text())
UTC = timezone.utc


def sh(cmd, binary=False, timeout=300):
    r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[-1][:70]!r}: {r.stderr.decode(errors='ignore').strip().splitlines()[-1:]}")
    return r.stdout if binary else r.stdout.decode()


def pull(host, remote, local):
    if local.is_file() and local.stat().st_size > 0:
        return True
    local.parent.mkdir(parents=True, exist_ok=True)
    try:
        b = sh(host + [f"cat {remote}"], binary=True)
    except RuntimeError:
        return False
    local.write_bytes(b)
    return True


def iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def observed(start, end):
    """Gauge levels (m MSL) from the files the operational loop already publishes on khromeleque
    (cycles/<cycle>/gauge_level.json, "observed"): no extra request to SNIRH. Kept in data/observed.json."""
    f = DATA / "observed.json"
    old = json.loads(f.read_text()) if f.is_file() else {"fetched": 0, "obs": {}}
    if time.time() - old["fetched"] > 1200:
        try:
            txt = sh(KHROM + [f"cd {K_CYC} && for c in $(ls -d 20* | sort -r | head -8); do "
                              f"[ -f $c/gauge_level.json ] && cat $c/gauge_level.json && echo; done"])
            for line in txt.splitlines():
                if line.strip():
                    o = json.loads(line).get("observed") or {}
                    old["obs"].update(dict(zip(o.get("times_utc", []), o.get("level_m", []))))
            old["fetched"] = time.time()
            f.write_text(json.dumps(old))
        except Exception as e:  # noqa: BLE001
            print("observations not refreshed:", e)
    return {iso(t): v for t, v in old["obs"].items() if v is not None and start <= iso(t) <= end}


def rmse(a, b):
    k = [(x, y) for x, y in zip(a, b) if x is not None and y is not None and np.isfinite(x) and np.isfinite(y)]
    if len(k) < 3:
        return None, None, len(k)
    d = np.array([x - y for x, y in k])
    return float(np.sqrt((d ** 2).mean())), float(d.mean()), len(k)


def one_cycle(cycle, dom):
    cdir = DATA / cycle
    rows, series = [], {}
    for s in SCEN:
        ok2 = pull(DEUC, f"{D_CYC}/{cycle}/{s}/products.npz", cdir / "m2" / s / "products.npz") and \
            pull(DEUC, f"{D_CYC}/{cycle}/{s}/modset.json", cdir / "m2" / s / "modset.json")
        h20 = cdir / "hydraulics" / s
        ok20 = all(pull(KHROM, f"{K_CYC}/{cycle[:10]}/hydraulics/{s}/{n}", h20 / n)
                   for n in ("summary.json", "max_depth.npy", "fluxos_series.npz"))
        if not ok2:
            continue
        p = np.load(cdir / "m2" / s / "products.npz")
        t0 = datetime.strptime(json.loads((cdir / "m2" / s / "modset.json").read_text())["SIM_DATETIME_START"],
                               "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        warm = json.loads(str(p["meta"]))["warmup_s"]
        m2 = {t0 + timedelta(seconds=int(t)): float(v) for t, v in zip(p["t_s"], p["gauge_level_msl"])}
        fc0 = t0 + timedelta(seconds=warm)
        row = {"cycle": cycle, "scenario": s, "forecast_start": fc0.isoformat()}
        # flooded area + buildings, 2 m (river and its bank strip left out, as the site does)
        river = impacts.permanent_water(DOM_ROOT, fluxos_dir="fluxos_2m")
        md2 = np.asarray(p["max_depth"], np.float32)
        land2 = np.where(river, 0.0, md2) if river is not None and river.shape == md2.shape else md2
        row["flooded_km2_2m"] = round(float((land2 >= WET).sum()) * 4 / 1e6, 4)
        with tempfile.TemporaryDirectory() as td:
            np.save(Path(td) / "max_depth.npy", md2)
            imp = impacts.compute(Path(td), DOM_ROOT, INFO2, "EPSG:32629", fc0, fluxos_dir="fluxos_2m")
        row["buildings_2m"] = imp["buildings_flooded"] if imp else None
        row["roads_km_2m"] = imp["roads_flooded_km"] if imp else None
        m20 = {}
        if ok20:
            summ = json.loads((h20 / "summary.json").read_text())
            md20 = np.load(h20 / "max_depth.npy")
            r20 = impacts.permanent_water(DOM_ROOT)
            land20 = np.where(r20, 0.0, md20) if r20 is not None and r20.shape == md20.shape else md20
            fl = dom.fluxos
            x0, y0, cs = float(fl["xllcorner"]), float(fl["yllcorner"]), float(fl["cellsize_m"])
            ys, xs = np.mgrid[0:md20.shape[0], 0:md20.shape[1]]
            xc, yc = x0 + (xs + 0.5) * cs, y0 + (ys + 0.5) * cs
            box = (xc >= INFO2["xllcorner"]) & (xc < INFO2["xllcorner"] + INFO2["ncols"] * 2) & \
                  (yc >= INFO2["yllcorner"]) & (yc < INFO2["yllcorner"] + INFO2["nrows"] * 2)
            row["flooded_km2_20m_box"] = round(float(((land20 >= WET) & box).sum()) * cs * cs / 1e6, 4)
            row["buildings_20m_all"] = (summ.get("impacts") or {}).get("buildings_flooded")
            g = gauges.gauge_config(dom)
            pred = gauges.predicted_at_gauge(cdir, dom, g)
            if pred and s in pred:
                m20 = {iso(t): v for t, v in zip(pred["times_utc"], pred[s])}
        end = max(m2)
        obs = observed(t0, end)
        fc = sorted(t for t in m2 if t >= fc0)
        r, b, n = rmse([m2[t] for t in fc], [m20.get(t) for t in fc])
        row.update(rmse_2m_vs_20m=r and round(r, 3), bias_2m_minus_20m=b and round(b, 3), n_hours=n)
        spun = sorted(t for t in m2 if t >= t0 + timedelta(hours=6))      # after the model has filled
        r, b, n = rmse([m2[t] for t in spun], [obs.get(t) for t in spun])
        row.update(rmse_2m_vs_obs=r and round(r, 3), bias_2m_minus_obs=b and round(b, 3), n_obs_2m=n)
        r, b, n = rmse([m20.get(t) for t in fc], [obs.get(t) for t in fc])
        row.update(rmse_20m_vs_obs=r and round(r, 3), n_obs_20m=n)
        r, b, n = rmse([m2[t] for t in fc], [obs.get(t) for t in fc])
        row.update(rmse_2m_vs_obs_fc=r and round(r, 3), n_obs_fc=n)
        rows.append(row)
        series[s] = (m2, m20, obs, fc0)
    if "p50" in series:
        plot(cycle, *series["p50"])
    return rows


def plot(cycle, m2, m20, obs, fc0):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=130)
    t2 = sorted(m2)
    ax.plot(t2, [m2[t] for t in t2], color="#2a78d6", lw=2, label="2 m (Deucalion)")
    if m20:
        t = sorted(k for k, v in m20.items() if v is not None)
        ax.plot(t, [m20[k] for k in t], color="#eb6834", lw=2, label="20 m (operational)")
    if obs:
        t = sorted(obs)
        ax.plot(t, [obs[k] for k in t], color="#1c2330", lw=0, marker="o", ms=3.5, label="Observed (gauge 23F/01H)")
    ax.axvline(fc0, color="#6b7686", lw=1, ls="--")
    ax.text(fc0, ax.get_ylim()[1], " forecast start", va="top", fontsize=8, color="#6b7686")
    ax.set_ylabel("Water level at the town gauge (m MSL)")
    ax.set_title(f"Alcácer do Sal, cycle {cycle} UTC, scenario p50", loc="left", fontsize=11)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b\n%H:%M"))
    ax.grid(alpha=.25); ax.legend(frameon=False, ncol=3, loc="lower left", fontsize=9)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    REPORT.mkdir(exist_ok=True)
    fig.tight_layout(); fig.savefig(REPORT / f"levels_{cycle}.png"); plt.close(fig)


def main():
    DATA.mkdir(exist_ok=True); REPORT.mkdir(exist_ok=True)
    dom = Domain.load(DOM_ROOT / "domain.toml")
    cycles = sys.argv[1:] or sh(DEUC + [f"cd {D_CYC} && for c in 20*; do ls $c/*/done >/dev/null 2>&1 && echo $c; done; true"]).split()
    rows = []
    for c in sorted(cycles):
        try:
            rows += one_cycle(c, dom)
        except Exception as e:  # noqa: BLE001
            print(c, "failed:", e)
    if not rows:
        print("nothing to compare"); return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (REPORT / "table.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
    f = lambda v: "–" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))  # noqa: E731
    md = [f"# 2 m (Deucalion) vs 20 m (operational) vs gauge 23F/01H\n\nUpdated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC. "
          "Levels in m; RMSE over the forecast hours unless noted. `n` = hours compared.\n",
          "| Cycle | Scen. | 2 m vs 20 m RMSE (bias) | 2 m vs obs RMSE, bias (n, from +6 h) | 20 m vs obs RMSE (n) | Flooded km² 2 m / 20 m | Buildings 2 m / 20 m* |",
          "|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['cycle']} | {r['scenario']} | {f(r.get('rmse_2m_vs_20m'))} ({f(r.get('bias_2m_minus_20m'))}) | "
                  f"{f(r.get('rmse_2m_vs_obs'))}, {f(r.get('bias_2m_minus_obs'))} ({r.get('n_obs_2m')}) | "
                  f"{f(r.get('rmse_20m_vs_obs'))} ({r.get('n_obs_20m')}) | "
                  f"{f(r.get('flooded_km2_2m'))} / {f(r.get('flooded_km2_20m_box'))} | {f(r.get('buildings_2m'))} / {f(r.get('buildings_20m_all'))} |")
    md.append("\n\\* 20 m buildings are for the whole 6 x 6 km domain; 2 m for the 4 x 4 km town box.\n")
    (REPORT / "README.md").write_text("\n".join(md))
    print("\n".join(md))
    try:   # the site's 2 m test layer (local files only)
        import site_export
        for c in sorted({r["cycle"] for r in rows if len(r["cycle"]) == 10}):
            site_export.export(c)
        import site_products   # section-4 products, once per cycle, when the job saved the hourly frames
        for c in sorted({r["cycle"] for r in rows if len(r["cycle"]) == 10})[-2:]:
            if not (DATA / "site" / c / "hires_2m" / "p50" / "summary.json").is_file():
                site_products.one_cycle(c)
        if (HERE / "PUSH_SITE").is_file():   # switch: send the test layer to the operational store
            for c in sorted({r["cycle"] for r in rows if len(r["cycle"]) == 10})[-2:]:
                print("site push", c, "ok" if site_products.push(c) else "not sent")
    except Exception as e:  # noqa: BLE001
        print("site export failed:", e)


if __name__ == "__main__":
    main()
