#!/usr/bin/env python3
"""Build the site's 2 m test products (section 4: flood maps, timing, impacts, 3-D viewer).

    python3 site_products.py [cycle ...]     # default: the newest cycle with frames on Deucalion

For each scenario it pulls series.npz and view.npz (written by products.py on Deucalion) and runs
floodcast's own hydraulics post-processing on the 2 m grid, so the files have exactly the layout of
cycles/<cycle>/hydraulics/<scenario>/. Output: data/site/<cycle>/hires_2m/<scenario>/ (+ likelihood).
Nothing is sent anywhere.
"""
import contextlib, dataclasses, io, json, shutil, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(HERE))
from floodcast.operational import hydraulics as hy, impacts  # noqa: E402
from floodcast.operational.domain import Domain  # noqa: E402
from floodcast.operational.store import iso, write_json  # noqa: E402
import compare  # noqa: E402  (pull, hosts, paths)

UTC = timezone.utc
FDIR = "fluxos_2m"
DOM_ROOT = REPO / "domains/alcacer_do_sal"
INFO = json.loads((DOM_ROOT / FDIR / "dem_info.json").read_text())
SCEN = ("p10", "p50", "p90")
CAVEATS = [
    "FLUXOS on a 2 m LiDAR grid (DGT, May 2024), 4 km x 4 km box around the town.",
    "The river bed is a flat channel at -3 m; the river flow enters through a single cell.",
    "Hydrograph comes from an uncalibrated hydrological model.",
    "Experimental research output; not an official flood map.",
]


def domain_2m() -> Domain:
    dom = Domain.load(DOM_ROOT / "domain.toml")
    fl = {**dom.fluxos, "dir": FDIR, "dem": f"{FDIR}/dem_channel.asc", "cellsize_m": INFO["cellsize"],
          "xllcorner": INFO["xllcorner"], "yllcorner": INFO["yllcorner"], "ncols": INFO["ncols"], "nrows": INFO["nrows"]}
    return dataclasses.replace(dom, fluxos=fl)


def engine(dom: Domain) -> hy.FluxosEngine:
    """The operational engine without a model runner: only its post-processing is used."""
    eng = hy.FluxosEngine.__new__(hy.FluxosEngine)
    eng.domain, eng.fdir, eng.info = dom, FDIR, INFO
    eng.config = SimpleNamespace(hydraulics=SimpleNamespace(snapshot_every_h=3))
    return eng


_DEM = {}


def view_dem(f: int):
    """Terrain of the run averaged to the viewer grid (rows north-first) and its header."""
    if f not in _DEM:
        z = np.flipud(np.loadtxt(DOM_ROOT / FDIR / "dem_channel.asc", skiprows=6))      # south-first
        m = (z.shape[0] // f) * f
        zb = z[:m, :m].reshape(m // f, f, m // f, f).mean(axis=(1, 3))
        meta = {"ncols": m // f, "nrows": m // f, "xllcorner": float(INFO["xllcorner"]),
                "yllcorner": float(INFO["yllcorner"]), "cellsize": float(INFO["cellsize"]) * f}
        _DEM[f] = (np.flipud(zb), zb, meta)
    return _DEM[f]


def bridge_cells(tf, meta, buffer_m: float = 16.0) -> np.ndarray:
    """Cells (rows south-first) within ``buffer_m`` of an OpenStreetMap road tagged bridge or tunnel."""
    from scipy.ndimage import binary_dilation

    n, cs = meta["nrows"], meta["cellsize"]
    out = np.zeros((n, n), bool)
    f = DOM_ROOT / "impact" / "osm_roads.geojson"
    if not f.is_file():
        return out
    for ft in json.loads(f.read_text())["features"]:
        pr, g = ft.get("properties") or {}, ft.get("geometry") or {}
        if pr.get("bridge") in (None, "no") and pr.get("tunnel") in (None, "no"):
            continue
        lines = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates", []) if g.get("type") == "MultiLineString" else []
        for ln in lines:
            x, y = tf.inverse(np.array([c[0] for c in ln], float), np.array([c[1] for c in ln], float))
            x, y = np.atleast_1d(x), np.atleast_1d(y)
            for i in range(1, len(x)):
                k = max(2, int(np.hypot(x[i] - x[i - 1], y[i] - y[i - 1]) / (cs / 2)) + 1)
                jx = ((np.linspace(x[i - 1], x[i], k) - meta["xllcorner"]) / cs).astype(int)
                iy = ((np.linspace(y[i - 1], y[i], k) - meta["yllcorner"]) / cs).astype(int)
                ok = (jx >= 0) & (jx < n) & (iy >= 0) & (iy < n)
                out[iy[ok], jx[ok]] = True
    return binary_dilation(out, iterations=max(1, int(round(buffer_m / cs)))) if out.any() else out


def export_webgl(eng, series_file: Path, view_file: Path, dest: Path, max_depth: float) -> str | None:
    """3-D viewer on the full 2 m grid: depth from the 2 m frames, velocity from view.npz (2 m when
    the job wrote it at factor 1, else the thinned field repeated over its block)."""
    from floodcast.operational.vendor import add_city_layer as acl, fluxos_viewer as fv

    sr, v = np.load(series_file), np.load(view_file)
    f = 1
    dem_n, zb, meta = view_dem(f)
    cs, n = meta["cellsize"], meta["nrows"]
    vf = int(v["factor"])
    vt = {int(t): k for k, t in enumerate(v["t"])}

    def full(a):   # thinned (m, m) -> (n, n), edge block repeated
        if vf == 1:
            return a.astype(float)
        b = np.kron(a.astype(np.float32), np.ones((vf, vf), np.float32))
        return np.pad(b, ((0, n - b.shape[0]), (0, n - b.shape[1])), mode="edge")

    results = []
    for k, t in enumerate(sr["t"]):
        h = sr["h"][k].astype(float)
        w = h > 0.005
        ii, jj = np.nonzero(w)           # ii = row from the south
        d = np.zeros((ii.size, 12))
        d[:, 0], d[:, 1] = ii, jj
        d[:, 2], d[:, 3] = meta["xllcorner"] + jj * cs, meta["yllcorner"] + ii * cs
        d[:, 4], d[:, 5] = zb[w] + h[w], h[w]
        if int(t) in vt:
            d[:, 6], d[:, 7] = full(v["vx"][vt[int(t)]])[w], full(v["vy"][vt[int(t)]])[w]
        d[:, 11] = -1
        results.append({"time": float(t), "data": d})
    if dest.exists():
        shutil.rmtree(dest)
    crs = eng.domain.fluxos.get("crs", "EPSG:32629")
    tf = fv.make_crs_to_latlon(crs)
    with contextlib.redirect_stdout(io.StringIO()):
        fv.export_webgl(dem_n, meta, results, "regular", "h", (0.0, max(float(max_depth), 0.5)),
                        output_dir=str(dest), h_min=hy.MIN_FLOODED_DEPTH_M / 10, step=max(1, len(results) // 150),
                        n_particles=32768, utm_to_ll=tf, sat_resolution=3, city_layer=False)
    if not (dest / "index.html").is_file():
        return None
    try:   # streets, 3-D buildings and the street-by-street timeline, river left out as on the 20 m viewer
        river = impacts.permanent_water(DOM_ROOT, fluxos_dir=FDIR)
        # bridges and viaducts stand above the water (the terrain model shows the ground under them):
        # left out of the street timeline, as in the impact table
        mask = np.flipud(river | bridge_cells(tf, meta))
        x0, y0 = meta["xllcorner"], meta["yllcorner"]
        osm = DOM_ROOT / "impact" / "city_osm.xml"
        acl.MAX_CELL_FOR_BUILDINGS = max(acl.MAX_CELL_FOR_BUILDINGS, cs)
        with contextlib.redirect_stdout(io.StringIO()):
            acl.build_city_layer(str(dest), ll_to_xy=tf.inverse, extent=(x0, y0, x0 + n * cs, y0 + n * cs),
                                 osm_file=str(osm), ignore_mask=mask)
    except Exception as e:  # noqa: BLE001
        print("  street layer not produced:", e)
    hy.inject_operational_adapter(dest)
    return "webgl/index.html"


FILM_MARGIN_M = 0.01


def retained_depth(series: Path) -> float:
    """FLUXOS keeps water still below its roughness height (hdry = ROUGNESS_HEIGHT): every cell that
    was wet once keeps that film for the rest of the run. It is storage in the roughness layer, not
    water one would see, so the site products treat depths up to it as dry."""
    f = series.with_name("modset.json")
    try:
        return float(json.loads(f.read_text()).get("ROUGNESS_HEIGHT", 0.15))
    except (OSError, ValueError):
        return 0.15


def write_clean_series(series: Path, dest: Path) -> float:
    z = np.load(series)
    hd = retained_depth(series)
    h, v = z["h"].copy(), z["v"].copy()
    film = h <= np.float16(hd + FILM_MARGIN_M)
    h[film] = 0
    v[film] = 0
    np.savez_compressed(dest, **{k: z[k] for k in z.files if k not in ("h", "v")}, h=h, v=v)
    return hd


def build(scen: str, series: Path, view: Path | None, sim_start: datetime, outdir: Path, ref: dict | None = None,
          ref_forcing: Path | None = None) -> dict:
    """One scenario folder from the 2 m frames. ``ref`` = the 20 m summary of the same scenario
    (inflow and tide description are the same forcing)."""
    eng = engine(domain_2m())
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    clean = outdir / "fluxos_series.npz"             # frames without the retained film (see retained_depth)
    hd = write_clean_series(series, clean)
    summary = eng._postprocess(None, outdir, scen)
    hours = summary["window_hours"]
    summary.update({"test": False, "retained_film_removed_m": round(hd + FILM_MARGIN_M, 3), "grid_m": float(INFO["cellsize"]), "caveats": CAVEATS, "scenario": scen,
                    "simulated_hours": int(round(hours)), "window_start_utc": iso(sim_start),
                    "window_end_utc": iso(sim_start + timedelta(hours=hours))})
    for k in ("ensemble_member", "inflow_peak_m3s", "warmup_hours", "initial_condition", "manning_n"):
        if ref and k in ref:
            summary[k] = ref[k]
    try:
        summary["impacts"] = impacts.compute(outdir, DOM_ROOT, INFO, eng.domain.fluxos.get("crs", "EPSG:32629"),
                                             sim_start, fluxos_dir=FDIR)
    except Exception as e:  # noqa: BLE001
        print("  impacts not produced:", e)
    for fr in summary.get("frames", []):
        fr["time_utc"] = iso(sim_start + timedelta(seconds=fr["t_s"]))
    summary["webgl"] = None
    if view is not None and view.is_file():
        try:
            summary["webgl"] = export_webgl(eng, clean, view, outdir / "webgl", summary["max_depth_m"])
        except Exception as e:  # noqa: BLE001
            print("  3-D viewer not produced:", e)
            shutil.rmtree(outdir / "webgl", ignore_errors=True)
    if ref_forcing is not None and ref_forcing.is_file():
        fc = json.loads(ref_forcing.read_text())
        fc["inflow"] = [r for r in fc.get("inflow", []) if r["t_s"] <= hours * 3600]
        write_json(outdir / "forcing.json", fc)
        if summary["webgl"]:
            write_json(outdir / "webgl" / "forcing.json", fc)
    clean.unlink(missing_ok=True)                    # 2 m frames stay in data/, not in the site folder
    for npy in outdir.glob("*.npy"):                 # rasters only needed for the impact and likelihood steps
        if npy.name != "max_depth.npy":
            npy.unlink()
    write_json(outdir / "summary.json", summary)
    return summary


def one_cycle(cycle: str) -> bool:
    c10 = cycle[:10]
    sim_start = datetime.strptime(c10, "%Y%m%d%H").replace(tzinfo=UTC)
    root = compare.DATA / "site" / c10 / "hires_2m"
    done = []
    for s in SCEN:
        d = compare.DATA / cycle / "m2" / s
        if not compare.pull(compare.DEUC, f"{compare.D_CYC}/{cycle}/{s}/series.npz", d / "series.npz"):
            continue
        compare.pull(compare.DEUC, f"{compare.D_CYC}/{cycle}/{s}/view.npz", d / "view.npz")
        h20 = compare.DATA / cycle / "hydraulics" / s
        compare.pull(compare.KHROM, f"{compare.K_CYC}/{c10}/hydraulics/{s}/summary.json", h20 / "summary.json")
        compare.pull(compare.KHROM, f"{compare.K_CYC}/{c10}/hydraulics/{s}/forcing.json", h20 / "forcing.json")
        ref = json.loads((h20 / "summary.json").read_text()) if (h20 / "summary.json").is_file() else None
        summ = build(s, d / "series.npz", d / "view.npz", sim_start, root / s, ref, h20 / "forcing.json")
        print(f"{cycle} {s}: flooded {summ['flooded_area_km2']} km2, max depth on land {summ['max_flood_depth_m']} m, "
              f"buildings {(summ.get('impacts') or {}).get('buildings_flooded')}, 3-D {'yes' if summ['webgl'] else 'no'}")
        done.append(s)
    if len(done) == len(SCEN):
        hy.likelihood_map(root, float(INFO["cellsize"]))
    for s in done:
        (root / s / "max_depth.npy").unlink(missing_ok=True)
    return bool(done)


def finalise(cycle: str) -> None:
    """Products built before the 20 m forecast finished have no inflow record: add it (and the
    inflow fields of the summary) once the 20 m scenario is on khromeleque. No rebuild."""
    c10 = cycle[:10]
    root = compare.DATA / "site" / c10 / "hires_2m"
    for s in SCEN:
        out = root / s
        if not (out / "summary.json").is_file() or (out / "forcing.json").is_file():
            continue
        h20 = compare.DATA / cycle / "hydraulics" / s
        if not (compare.pull(compare.KHROM, f"{compare.K_CYC}/{c10}/hydraulics/{s}/forcing.json", h20 / "forcing.json")
                and compare.pull(compare.KHROM, f"{compare.K_CYC}/{c10}/hydraulics/{s}/summary.json", h20 / "summary.json")):
            continue
        summ, ref = json.loads((out / "summary.json").read_text()), json.loads((h20 / "summary.json").read_text())
        fc = json.loads((h20 / "forcing.json").read_text())
        fc["inflow"] = [r for r in fc.get("inflow", []) if r["t_s"] <= summ["window_hours"] * 3600]
        write_json(out / "forcing.json", fc)
        if summ.get("webgl"):
            write_json(out / "webgl" / "forcing.json", fc)
        for k in ("ensemble_member", "inflow_peak_m3s", "warmup_hours", "initial_condition", "manning_n"):
            if k in ref:
                summ[k] = ref[k]
        write_json(out / "summary.json", summ)


def push(cycle: str) -> bool:
    """Copy the cycle's hires_2m folder into the operational store on khromeleque (only when that
    forecast exists there). The site picks it up at its next build if the test layer is on."""
    import subprocess

    c10 = cycle[:10]
    src = compare.DATA / "site" / c10 / "hires_2m"
    if not src.is_dir():
        return False
    finalise(cycle)
    host, port = compare.KHROM[-1], compare.KHROM[compare.KHROM.index("-p") + 1]
    dest = f"{compare.K_CYC}/{c10}"
    if subprocess.run(compare.KHROM + [f"test -d {dest}"], capture_output=True).returncode != 0:
        return False
    r = subprocess.run(["rsync", "-a", "--delete", "-e", f"ssh -o BatchMode=yes -p {port}", f"{src}/",
                        f"{host}:{dest}/hires_2m/"], capture_output=True, timeout=1800)
    return r.returncode == 0


def main():
    cycles = sys.argv[1:]
    if not cycles:
        txt = compare.sh(compare.DEUC + [f"cd {compare.D_CYC} && ls -d 20*/p50/series.npz 2>/dev/null | tail -1; true"])
        cycles = [txt.split("/")[0]] if txt.strip() else []
    for c in cycles:
        if not one_cycle(c):
            print(c, "no 2 m frames on Deucalion yet")


if __name__ == "__main__":
    main()
