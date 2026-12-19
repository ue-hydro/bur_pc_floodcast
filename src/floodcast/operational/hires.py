"""Flood model run on an HPC cluster, driven from the forecast loop.

``[operational.hydraulics.remote]`` (config.RemoteHydraulicsSettings) switches it on. For each
forecast the loop then:

1. writes the three scenarios' inputs as before (inflow hydrograph and tide series; FLUXOS is not
   run on this machine);
2. copies them to the cluster and submits one job per scenario (``scenario.sbatch`` there);
3. waits for the jobs, fetches their hourly frames;
4. builds the products of the site (maps, timing, hazard, impacts, 3-D viewer, level at the gauge)
   with floodcast's own post-processing on the remote grid, into ``cycles/<id>/<layer>/``.

Nothing here knows a host name or an account: they come from the server's TOML.
"""
from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import logging
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import hydraulics as hy
from . import impacts
from .store import iso, write_json

log = logging.getLogger("floodcast.hires")
UTC = timezone.utc
FILL_H = 6                 # first hours of the run only fill the channel: left out of the level series
FILM_MARGIN_M = 0.01
KEEP_SERIES_CYCLES = 8      # forecasts whose fetched frames stay in the cache (2 days)
Z = "%Y-%m-%dT%H:%M:%SZ"
CAVEATS = [
    "FLUXOS on a 2 m LiDAR grid (DGT, May 2024), 4 km x 4 km box around the town.",
    "The river bed is a flat channel at -3 m; the river flow enters through a single cell.",
    "Hydrograph comes from an uncalibrated hydrological model.",
    "Experimental research output; not an official flood map.",
]
REF_KEYS = ("ensemble_member", "inflow_peak_m3s", "warmup_hours", "initial_condition", "manning_n")


# ------------------------------------------------------------------ remote shell


class Remote:
    def __init__(self, rs) -> None:
        if not rs.ssh or not rs.root or not rs.account:
            raise RuntimeError("[operational.hydraulics.remote] needs ssh, root and account")
        self.rs, self.cmd = rs, list(rs.ssh)

    def sh(self, script: str, inp: str | None = None, timeout: int = 180) -> str:
        r = subprocess.run(self.cmd + [script], input=inp, capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            err = [ln for ln in r.stderr.splitlines() if ln and not ln.startswith("**")]
            raise RuntimeError(f"remote command failed ({r.returncode}): {err[-1] if err else script[:60]}")
        return r.stdout

    def fetch(self, remote: str, local: Path, timeout: int = 1800) -> bool:
        local.parent.mkdir(parents=True, exist_ok=True)
        tmp = local.with_suffix(local.suffix + ".part")
        with tmp.open("wb") as fh:
            r = subprocess.run(self.cmd + [f"cat {remote}"], stdout=fh, stderr=subprocess.PIPE, timeout=timeout)
        if r.returncode != 0 or tmp.stat().st_size == 0:
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(local)
        return True

    @property
    def accounts(self) -> str:
        """Slurm accounts our jobs run under (GPU, plus the CPU backup's)."""
        rs = self.rs
        return ",".join(a for a in dict.fromkeys((rs.account, rs.cpu_account if rs.cpu_backup else "")) if a)

    def coreh(self) -> float:
        """Core-hours our jobs used this month on the CPU backup account (billing = cores held)."""
        rs = self.rs
        if not rs.cpu_account:
            return 0.0
        out = self.sh(f"sacct -u ${{USER:-$(id -un)}} -A {rs.cpu_account} -X -n -P -S $(date +%Y-%m-01) -o JobName,ElapsedRaw,AllocTRES "
                      f"| grep '^{rs.job_prefix}' ; true")
        total = 0.0
        for ln in out.strip().splitlines():
            f = ln.split("|")
            if len(f) < 3 or not f[1].isdigit():
                continue
            b = [x for x in (f[2] if len(f) > 2 else "").split(",") if x.startswith("billing=")]
            total += (int(b[0].split("=")[1]) if b else 0) * int(f[1] or 0) / 3600
        return total

    def partition_nodes(self, partition: str) -> int:
        """Number of nodes in a Slurm partition (0 if unknown)."""
        out = self.sh(f"sinfo -h -p {partition} -o %D ; true", timeout=60)
        return sum(int(x) for x in out.split() if x.isdigit())

    def state(self) -> tuple[int, float]:
        """(jobs of ours queued or running, GPU-hours they used this month)."""
        rs = self.rs
        out = self.sh(f"squeue -h -u ${{USER:-$(id -un)}} -A {rs.account} -o %j | grep -c '^{rs.job_prefix}' ; "
                      f"sacct -u ${{USER:-$(id -un)}} -A {rs.account} -X -n -P -S $(date +%Y-%m-01) -o JobName,ElapsedRaw,AllocTRES "
                      f"| grep '^{rs.job_prefix}' ; true")
        lines = out.strip().splitlines()
        queued = int(lines[0]) if lines and lines[0].isdigit() else 0
        gpuh = 0.0
        for ln in lines[1:]:
            f = ln.split("|")
            b = [x for x in (f[2] if len(f) > 2 else "").split(",") if x.startswith("billing=")]
            gpuh += (int(b[0].split("=")[1]) if b else 0) / 32 * int(f[1] or 0) / 3600
        return queued, gpuh


# ------------------------------------------------------------------ inputs


def cut(text: str, end_s: float) -> str:
    """Rows with time <= end_s (the header line is kept)."""
    lines = text.splitlines()
    return "\n".join(lines[:1] + [ln for ln in lines[1:] if ln and float(ln.split(",")[0]) <= end_s]) + "\n"


def delay(text: str, hours: float) -> str:
    """Tide series moved ``hours`` later; the first level is held from t = 0."""
    if not hours:
        return text
    lines = text.strip().splitlines()
    rows = [ln.split(",") for ln in lines[1:]]
    out = [lines[0], f"0,{rows[0][1]}"] + [f"{int(float(t) + hours * 3600)},{v}" for t, v in rows]
    return "\n".join(out) + "\n"


def submit(rem: Remote, domain, cyc: str, scen: str, prep: dict, backend: str = "gpu") -> str:
    """Copy one scenario's inputs to the cluster and queue its job (``backend`` "gpu", or "cpu" for
    the backup on one CPU node). Returns the job number."""
    rs = rem.rs
    src = Path(prep["workdir"])
    warm_s = int(round(float(prep["warmup_hours"]) * 3600))
    end_s = warm_s + rs.forecast_hours * 3600
    if not (src / "tide_level.csv").is_file():
        raise RuntimeError(f"{scen}: no tide series for the run (sea-level forecast unavailable)")
    inflow = cut((src / "inflow.fluxos").read_text(), end_s)
    tide = cut(delay((src / "tide_level.csv").read_text(), rs.tide_delay_h), end_s)
    local = json.loads((src / "modset.json").read_text())
    modset = json.loads((domain.root / rs.grid_dir / "modset.template.json").read_text())
    modset["COMMENT"] = f"floodcast {domain.domain_id} {rs.layer} {cyc} {scen}"
    modset["SIM_DATETIME_START"] = local["SIM_DATETIME_START"]
    prep["modset"] = modset
    dst = f"{rs.root}/cycles/{cyc}/{scen}"
    rem.sh(f"mkdir -p {dst} && rm -f {dst}/done {dst}/failed")
    for name, body in (("inflow.fluxos", inflow), ("tide_level.csv", tide), ("modset.json", json.dumps(modset, indent=1))):
        rem.sh(f"cat > {dst}/{name}", inp=body)
    acc, script, part = ((rs.cpu_account, rs.cpu_script, rs.cpu_partition) if backend == "cpu"
                         else (rs.account, "scenario.sbatch", rs.partition))
    jid = rem.sh(f"cd {rs.root} && sbatch --parsable -A {acc} {f'-p {part} ' if part else ''}-J {rs.job_prefix}{scen} "
                 f"--export=ALL,CYCLE={cyc},SCEN={scen},WARMUP_S={warm_s} {script}").strip().split(";")[0]
    if not jid.isdigit():
        raise RuntimeError(f"{scen}: job not accepted by the cluster ({jid[:80]!r})")
    qmax = max(float(ln.split(",")[1]) for ln in inflow.splitlines()[1:])
    log.info("%s %s: job %s submitted%s (peak inflow %.1f m3/s)", cyc, scen, jid,
             " on the CPU nodes (backup)" if backend == "cpu" else "", qmax)
    return jid


def poll(rem: Remote, cyc: str, scenarios) -> tuple[dict[str, tuple[str, str, str]], set[str]]:
    """One look at the cluster: ({job number: (Slurm state, partition, pending reason)} of our queued
    or running jobs, scenarios with results). The queue is read BEFORE the result markers: a job
    writes its marker before it leaves the queue, so a job in neither list really ended without results."""
    rs = rem.rs
    out = rem.sh(f"squeue -h -u ${{USER:-$(id -un)}} -A {rem.accounts} -o 'job|%i|%T|%P|%r'; echo ---; cd {rs.root}/cycles/{cyc} 2>/dev/null && "
                 f"for s in {' '.join(scenarios)}; do [ -f $s/done ] && echo $s; done; true")
    head, _, tail = out.partition("---")
    jobs = {f[1]: (f[2], f[3], f[4]) for f in (ln.split("|", 4) for ln in head.splitlines()) if len(f) == 5 and f[0] == "job"}
    return jobs, set(tail.split()) & set(scenarios)


def hostlist_count(spec: str) -> int:
    """Number of hosts in a Slurm host list such as ``gnx[502-504,506],gnx601``."""
    n = 0
    for m in re.finditer(r"[^,\[]+(?:\[([^\]]*)\])?", spec):
        if m.group(1) is None:
            n += 1
            continue
        for part in m.group(1).split(","):
            a, _, b = part.partition("-")
            n += int(b) - int(a) + 1 if b else 1
    return n


def nodes_out(rem: Remote, partition: str, reason: str, sizes: dict) -> bool:
    """True when a pending job waits because its partition has no usable node at all (all nodes
    drained, down or reserved for maintenance, or the partition down), not because they are busy."""
    if re.search(r"PartitionDown|PartitionInactive", reason):
        return True
    m = re.search(r"UnavailableNodes:(\S+)", reason)
    if not reason.startswith("ReqNodeNotAvail") or not m:
        return False
    if partition not in sizes:
        sizes[partition] = rem.partition_nodes(partition)
    return sizes[partition] > 0 and hostlist_count(m.group(1)) >= sizes[partition]


def job_report(rem: Remote, job: str) -> str:
    """What the cluster wrote about one finished job (``run_<job>/summary.txt``), as one log line:
    state and wall time from Slurm, model run time, products step, snapshots, level range at the gauge."""
    rs = rem.rs
    out = rem.sh(f"sacct -j {job} -X -n -P -o State,Elapsed,NodeList 2>/dev/null | head -1; echo ---; "
                 f"cat {rs.root}/run_{job}/summary.txt 2>/dev/null; true", timeout=60)
    head, _, txt = out.partition("---")
    f = (head.strip().split("|") + ["", "", ""])[:3]

    def num(key: str) -> str | None:
        m = re.search(rf"{key}=?\s*(-?[\d.]+)", txt)
        return m.group(1) if m else None

    walls = re.findall(r"wall_s=(\d+)", txt)
    bits = [f"{f[0].lower() or 'state unknown'} in {f[1] or '?'} on {f[2] or '?'}"]
    if walls:
        bits.append(f"model run {int(walls[0]) / 60:.1f} min")
    if len(walls) > 1:
        bits.append(f"products {walls[1]} s")
    if num("snapshots"):
        bits.append(f"{num('snapshots')} snapshots")
    if num("gauge_min") and num("gauge_max"):
        bits.append(f"level at the gauge {num('gauge_min')} to {num('gauge_max')} m (whole run, with warm-up)")
    if num("wet_area_max"):
        bits.append(f"largest wet area {num('wet_area_max')} km2 (river included)")
    return "; ".join(bits)


def run_jobs(rem: Remote, domain, cyc: str, prepared: dict[str, dict], jobs_file: Path, on_progress=None) -> list[str]:
    """Submit the scenarios and follow them to the end. The job numbers are saved in ``jobs_file``, so
    a restarted loop picks the same jobs up again. Every ``poll_s`` each job is looked up: queued or
    running -> keep waiting; gone without results (node failure, cancelled, cluster restart, failed
    run) -> submitted again, up to ``max_submissions`` times per scenario. When the cluster does not
    answer, nothing is assumed: the next look decides. Returns the scenarios with results."""
    rs = rem.rs
    scenarios = list(prepared)
    book: dict = json.loads(jobs_file.read_text()) if jobs_file.is_file() else {}

    def save():
        jobs_file.parent.mkdir(parents=True, exist_ok=True)
        jobs_file.write_text(json.dumps(book, indent=1))

    for s in scenarios:                                 # a restarted loop: the inputs already sent
        if s in book and "modset" not in prepared[s]:
            prepared[s]["modset"] = json.loads((domain.root / rs.grid_dir / "modset.template.json").read_text())
            prepared[s]["modset"]["SIM_DATETIME_START"] = json.loads(
                (Path(prepared[s]["workdir"]) / "modset.json").read_text())["SIM_DATETIME_START"]
    first = [datetime.strptime(v["submitted_utc"], Z).replace(tzinfo=UTC).timestamp()
             for v in book.values() if v.get("submitted_utc")]
    t_end = (min(first) if first else time.time()) + rs.timeout_s   # a restarted loop keeps the same deadline
    gave_up: set[str] = set()
    reported: set[str] = set()
    cap_logged = False
    while True:
        try:
            queue, finished = poll(rem, cyc, scenarios)
            sizes: dict[str, int] = {}
            waiting = []
            for s in scenarios:
                if s in finished and s not in reported and s in book:
                    reported.add(s)                     # once per scenario; never stops the forecast
                    try:
                        log.info("%s %s: job %s on the cluster: %s", cyc, s, book[s]["job"], job_report(rem, str(book[s]["job"])))
                    except Exception as exc:  # noqa: BLE001
                        log.info("%s %s: job %s finished (no details: %s)", cyc, s, book[s]["job"], str(exc)[:80])
                if s in finished or s in gave_up:
                    continue
                b = book.get(s)
                if b and str(b["job"]) in queue:
                    st, part, why = queue[str(b["job"])]
                    gpu_wait = rs.cpu_backup and rs.cpu_account and b.get("backend", "gpu") == "gpu" and st == "PENDING"
                    out = gpu_wait and nodes_out(rem, part, why, sizes)
                    if out and "gpu_out_since" not in b:
                        b["gpu_out_since"] = time.time()
                        save()
                        log.warning("%s %s: job %s waits because every node of %s is out of service; "
                                    "moving it to the CPU nodes in %d min if they stay out", cyc, s, b["job"],
                                    part, rs.cpu_backup_after_s // 60)
                    elif not out and b.pop("gpu_out_since", None) is not None:
                        save()
                        log.info("%s %s: GPU nodes back; job %s stays on the GPU", cyc, s, b["job"])
                    queued_s = 0.0
                    if gpu_wait and b.get("submitted_utc"):
                        queued_s = time.time() - datetime.strptime(b["submitted_utc"], Z).replace(tzinfo=UTC).timestamp()
                    why_cpu = None
                    if out and time.time() - b["gpu_out_since"] >= rs.cpu_backup_after_s:
                        why_cpu = "GPU nodes still out of service"
                    elif gpu_wait and rs.cpu_backup_queued_s and queued_s >= rs.cpu_backup_queued_s:
                        why_cpu = f"GPU job still queued after {queued_s / 60:.0f} min ({why})"
                    if why_cpu:
                        used = rem.coreh()
                        if used >= rs.month_cap_coreh:
                            if not cap_logged:
                                log.error("%s: CPU backup not used: %.0f core-h this month (cap %g); "
                                          "waiting for the GPU", cyc, used, rs.month_cap_coreh)
                                cap_logged = True
                        else:
                            rem.sh(f"scancel {b['job']}")
                            old = b["job"]
                            book[s] = {"job": submit(rem, domain, cyc, s, prepared[s], backend="cpu"),
                                       "tries": b["tries"], "backend": "cpu",
                                       "submitted_utc": datetime.now(UTC).strftime(Z)}
                            save()
                            log.warning("%s %s: %s: GPU job %s cancelled, scenario moved to the CPU nodes "
                                        "as job %s (%.0f core-h used this month)", cyc, s, why_cpu, old,
                                        book[s]["job"], used)
                            waiting.append(f"{s} moved to CPU")
                            continue
                    where = " on CPU" if b.get("backend") == "cpu" else ""
                    waiting.append(f"{s} {st.lower()}{where}")
                    continue
                tries = b["tries"] if b else 0
                if tries >= rs.max_submissions:
                    log.error("%s %s: no results after %d submissions (last job %s); given up", cyc, s, tries, b["job"])
                    gave_up.add(s)
                    continue
                if b:
                    log.warning("%s %s: job %s left the queue without results; submitting again (%d of %d)",
                                cyc, s, b["job"], tries + 1, rs.max_submissions)
                else:
                    gpuh = rem.state()[1]
                    if gpuh >= rs.month_cap_gpuh:
                        raise RuntimeError(f"flood runs not submitted: {gpuh:.1f} GPU-h used this month "
                                           f"(cap {rs.month_cap_gpuh:g})")
                backend = b.get("backend", "gpu") if b else "gpu"
                book[s] = {"job": submit(rem, domain, cyc, s, prepared[s], backend=backend), "tries": tries + 1,
                           "backend": backend, "submitted_utc": datetime.now(UTC).strftime(Z)}
                save()
                waiting.append(f"{s} submitted")
            if on_progress:
                on_progress(len(finished) / len(scenarios))
            if not waiting:
                with contextlib.suppress(Exception):
                    log.info("%s flood runs ended; GPU use this month %.1f of %g GPU-h", cyc, rem.state()[1], rs.month_cap_gpuh)
                    if any(v.get("backend") == "cpu" for v in book.values()):
                        log.info("%s CPU backup use this month %.0f of %g core-h", cyc, rem.coreh(), rs.month_cap_coreh)
                return [s for s in scenarios if s in finished]
            log.info("%s flood runs: %s%s", cyc, ", ".join(waiting),
                     f"; done: {', '.join(sorted(finished))}" if finished else "")
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
            if "GPU-h used this month" in str(exc):
                raise
            log.warning("%s: cluster not answering (%s); trying again in %d s", cyc, str(exc)[:120], rs.poll_s)
        if time.time() > t_end:                         # a newer forecast is due: stop following this one
            ids = " ".join(str(b["job"]) for b in book.values())
            with contextlib.suppress(Exception):
                rem.sh(f"scancel {ids}")
            raise RuntimeError(f"flood runs not finished after {rs.timeout_s / 3600:.1f} h; jobs {ids} cancelled")
        time.sleep(rs.poll_s)


# ------------------------------------------------------------------ products


def remote_domain(domain, grid_dir: str):
    info = json.loads((domain.root / grid_dir / "dem_info.json").read_text())
    fl = {**domain.fluxos, "dir": grid_dir, "dem": f"{grid_dir}/dem_channel.asc", "cellsize_m": info["cellsize"],
          "xllcorner": info["xllcorner"], "yllcorner": info["yllcorner"], "ncols": info["ncols"], "nrows": info["nrows"]}
    return dataclasses.replace(domain, fluxos=fl), info


def _engine(dom, grid_dir: str, info: dict, snapshot_every_h: int) -> hy.FluxosEngine:
    """The engine without a model runner: only its post-processing is used."""
    eng = hy.FluxosEngine.__new__(hy.FluxosEngine)
    eng.domain, eng.fdir, eng.info = dom, grid_dir, info
    eng.config = SimpleNamespace(hydraulics=SimpleNamespace(snapshot_every_h=snapshot_every_h))
    return eng


def bridge_cells(root: Path, tf, meta, buffer_m: float = 16.0) -> np.ndarray:
    """Cells (rows south-first) within ``buffer_m`` of an OpenStreetMap road tagged bridge or tunnel."""
    from scipy.ndimage import binary_dilation

    n, cs = meta["nrows"], meta["cellsize"]
    out = np.zeros((n, n), bool)
    f = root / "impact" / "osm_roads.geojson"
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
    """3-D viewer on the full grid: depth from the hourly frames, velocity from view.npz."""
    from .vendor import add_city_layer as acl
    from .vendor import fluxos_viewer as fv

    root, info = eng.domain.root, eng.info
    sr, v = np.load(series_file), np.load(view_file)
    zb = np.flipud(np.loadtxt(root / eng.fdir / "dem_channel.asc", skiprows=6))      # south-first
    n, cs = zb.shape[0], float(info["cellsize"])
    meta = {"ncols": zb.shape[1], "nrows": n, "xllcorner": float(info["xllcorner"]),
            "yllcorner": float(info["yllcorner"]), "cellsize": cs}
    vf = int(v["factor"])
    vt = {int(t): k for k, t in enumerate(v["t"])}

    def full(a):   # thinned (m, m) -> (n, n), edge block repeated
        if vf == 1:
            return a.astype(float)
        b = np.kron(a.astype(np.float32), np.ones((vf, vf), np.float32))
        return np.pad(b, ((0, n - b.shape[0]), (0, n - b.shape[1])), mode="edge")

    results = []
    hs, vxs, vys = sr["h"], v["vx"], v["vy"]    # read once: every access to an .npz member unpacks all of it
    # On land the viewer shows water from the same depth as the maps and the flooded area (0.1 m):
    # a film of a few centimetres is not flooding and must not be drawn as flooding. The river is drawn whole.
    water = impacts.permanent_water(root, fluxos_dir=eng.fdir)
    for k, t in enumerate(sr["t"]):
        if vt and int(t) not in vt:      # frames between the hours: maps and timing only, not the viewer
            continue
        h = hs[k].astype(float)
        w = (h > 0.005) & (water | (h >= hy.MIN_FLOODED_DEPTH_M))
        ii, jj = np.nonzero(w)           # ii = row from the south
        d = np.zeros((ii.size, 12))
        d[:, 0], d[:, 1] = ii, jj
        d[:, 2], d[:, 3] = meta["xllcorner"] + jj * cs, meta["yllcorner"] + ii * cs
        d[:, 4], d[:, 5] = zb[w] + h[w], h[w]
        if int(t) in vt:
            d[:, 6], d[:, 7] = full(vxs[vt[int(t)]])[w], full(vys[vt[int(t)]])[w]
        d[:, 11] = -1
        results.append({"time": float(t), "data": d})
    if dest.exists():
        shutil.rmtree(dest)
    tf = fv.make_crs_to_latlon(eng.domain.fluxos.get("crs", "EPSG:32629"))
    with contextlib.redirect_stdout(io.StringIO()):
        fv.export_webgl(np.flipud(zb), meta, results, "regular", "h", (0.0, max(float(max_depth), 0.5)),
                        output_dir=str(dest), h_min=hy.MIN_FLOODED_DEPTH_M / 10, step=max(1, len(results) // 150),
                        n_particles=32768, utm_to_ll=tf, sat_resolution=3, city_layer=False,
                        mesh_step=1, mesh_step_mobile=3)    # terrain and water at the model's 2 m; lighter on phones
    if not (dest / "index.html").is_file():
        return None
    try:   # streets, 3-D buildings and the street-by-street timeline; river and bridges left out
        river = impacts.permanent_water(root, fluxos_dir=eng.fdir)
        mask = np.flipud(river | bridge_cells(root, tf, meta))
        x0, y0 = meta["xllcorner"], meta["yllcorner"]
        acl.MAX_CELL_FOR_BUILDINGS = max(acl.MAX_CELL_FOR_BUILDINGS, cs)
        with contextlib.redirect_stdout(io.StringIO()):
            acl.build_city_layer(str(dest), ll_to_xy=tf.inverse, extent=(x0, y0, x0 + n * cs, y0 + n * cs),
                                 osm_file=str(root / "impact" / "city_osm.xml"), ignore_mask=mask)
    except Exception as exc:  # noqa: BLE001
        log.warning("street layer of the 3-D viewer not produced: %s", exc)
    hy.inject_operational_adapter(dest)
    return "webgl/index.html"


def _build_job(args) -> dict:
    """``build`` in a worker process (arguments in one tuple so it can be sent to the pool)."""
    return build(*args)


def write_clean_series(series: Path, dest: Path, retained_m: float) -> None:
    """FLUXOS keeps water still below its roughness height (ROUGNESS_HEIGHT): a cell that was wet once
    keeps that film for the rest of the run. It is storage in the roughness layer, not water one
    would see, so depths up to it (plus a small margin) are treated as dry in the products."""
    z = np.load(series)
    h, v = z["h"].copy(), z["v"].copy()
    film = h <= np.float16(retained_m + FILM_MARGIN_M)
    h[film] = 0
    v[film] = 0
    np.savez_compressed(dest, **{k: z[k] for k in z.files if k not in ("h", "v")}, h=h, v=v)


def build(eng, scen: str, series: Path, view: Path | None, sim_start: datetime, outdir: Path, prep: dict,
          caveats: list[str]) -> dict:
    """One scenario folder (same layout as ``hydraulics/<scenario>``) from the hourly frames."""
    info = eng.info
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    retained = float((prep.get("modset") or {}).get("ROUGNESS_HEIGHT", 0.01))
    clean = outdir / "fluxos_series.npz"
    write_clean_series(series, clean, retained)
    summary = eng._postprocess(None, outdir, scen)
    hours = summary["window_hours"]
    summary.update({"test": False, "retained_film_removed_m": round(retained + FILM_MARGIN_M, 3),
                    "grid_m": float(info["cellsize"]), "caveats": caveats, "scenario": scen,
                    "simulated_hours": int(round(hours)), "window_start_utc": iso(sim_start),
                    "window_end_utc": iso(sim_start + timedelta(hours=hours)),
                    "tide_boundary": prep.get("tide_boundary")})
    summary.update({k: prep[k] for k in REF_KEYS if k in prep})
    try:
        summary["impacts"] = impacts.compute(outdir, eng.domain.root, info, eng.domain.fluxos.get("crs", "EPSG:32629"),
                                             sim_start, fluxos_dir=eng.fdir)
    except Exception as exc:  # noqa: BLE001
        log.warning("impact summary not produced: %s", exc)
    for fr in summary.get("frames", []):
        fr["time_utc"] = iso(sim_start + timedelta(seconds=fr["t_s"]))
    summary["webgl"] = None
    if view is not None and view.is_file():
        try:
            summary["webgl"] = export_webgl(eng, clean, view, outdir / "webgl", summary["max_depth_m"])
        except Exception as exc:  # noqa: BLE001
            log.warning("3-D viewer of %s not produced: %s", scen, exc)
            shutil.rmtree(outdir / "webgl", ignore_errors=True)
    fc = dict(prep.get("forcing") or {})
    if fc:
        fc["inflow"] = [r for r in fc.get("inflow", []) if r["t_s"] <= hours * 3600]
        write_json(outdir / "forcing.json", fc)
        if summary["webgl"]:
            write_json(outdir / "webgl" / "forcing.json", fc)
    clean.unlink(missing_ok=True)                    # the frames stay in the cache, not in the site folder
    for npy in outdir.glob("*.npy"):                 # rasters only needed for the impact and likelihood steps
        if npy.name != "max_depth.npy":
            npy.unlink()
    write_json(outdir / "summary.json", summary)
    return summary


def level_doc(cyc: str, raw: Path, scenarios, rs) -> dict | None:
    """Hourly level at the gauge (m above mean sea level) per scenario, from products.npz."""
    series, fc0, hours = {}, None, None
    for s in scenarios:
        d = raw / s
        if not (d / "products.npz").is_file():
            continue
        p = np.load(d / "products.npz")
        t0 = datetime.strptime(json.loads((d / "modset.json").read_text())["SIM_DATETIME_START"],
                               "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        fc0 = t0 + timedelta(seconds=int(json.loads(str(p["meta"]))["warmup_s"]))
        lv = {t0 + timedelta(seconds=int(t)): float(v) for t, v in zip(p["t_s"], p["gauge_level_msl"])
              if np.isfinite(v) and int(t) >= FILL_H * 3600}
        if lv:
            series[s] = lv
            hours = round((max(lv) - fc0).total_seconds() / 3600)
    if "p50" not in series:
        return None
    times = sorted(series["p50"])
    doc = {"layer": rs.layer, "test": False, "grid_m": 2, "engine": "FLUXOS v2, GPU",
           "cycle": datetime.strptime(cyc, "%Y%m%d%H").replace(tzinfo=UTC).strftime(Z),
           "forecast_start_utc": fc0.strftime(Z), "forecast_hours": hours, "tide_delay_h": rs.tide_delay_h,
           "generated_utc": datetime.now(UTC).strftime(Z), "times_utc": [t.strftime(Z) for t in times]}
    for s, lv in series.items():
        doc[s] = [None if t not in lv else round(lv[t], 3) for t in times]
    return doc


# ------------------------------------------------------------------ one forecast


def run_cycle(cfg, domain, cycle: datetime, out: Path, cache: Path, prepared: dict[str, dict],
              on_progress=None) -> list[str]:
    """Submit, wait, fetch and build. Returns the scenarios with products; raises when none has."""
    rs = cfg.hydraulics.remote
    rem = Remote(rs)
    cyc = f"{cycle:%Y%m%d%H}"
    scenarios = list(prepared)
    raw = cache / rs.layer
    ok = run_jobs(rem, domain, cyc, prepared, raw / "jobs.json", on_progress)
    for s in scenarios:
        if s not in ok:
            log.error("%s %s: remote flood run without results", cyc, s)
    if not ok:
        raise RuntimeError("no remote flood run produced results")
    with contextlib.suppress(Exception):               # old product folders on the cluster
        rem.sh(f"cd {rs.root}/cycles && ls -d 20* | sort -r | tail -n +{rs.keep_cycles + 1} | xargs -r rm -r --")
    dom2, info = remote_domain(domain, rs.grid_dir)
    eng = _engine(dom2, rs.grid_dir, info, cfg.hydraulics.snapshot_every_h)
    caveats = list(dom2.fluxos.get("remote_caveats") or CAVEATS)
    root = out / rs.layer
    jobs = []
    for s in ok:
        d = raw / s
        src = f"{rs.root}/cycles/{cyc}/{s}"
        if not (rem.fetch(f"{src}/products.npz", d / "products.npz") and rem.fetch(f"{src}/series.npz", d / "series.npz")):
            log.error("%s %s: results not fetched", cyc, s)
            continue
        rem.fetch(f"{src}/view.npz", d / "view.npz")
        (d / "modset.json").write_text(json.dumps(prepared[s].get("modset") or {}))
        sim_start = datetime.fromisoformat(prepared[s]["sim_start_utc"].replace("Z", "+00:00"))
        jobs.append((eng, s, d / "series.npz", d / "view.npz", sim_start, root / s, prepared[s], caveats))
    built = []

    def finished(s, summ):
        log.info("%s %s: flooded %s km2, max depth on land %s m, buildings %s, 3-D %s", cyc, s,
                 summ.get("flooded_area_km2"), summ.get("max_flood_depth_m"),
                 (summ.get("impacts") or {}).get("buildings_flooded"), "yes" if summ["webgl"] else "no")
        (raw / s / "view.npz").unlink(missing_ok=True)   # only the viewer needs it
        built.append(s)

    todo = list(jobs)
    if rs.build_workers > 1 and len(jobs) > 1:          # one process per scenario: the build is CPU-bound
        import multiprocessing as mp
        from concurrent.futures import ProcessPoolExecutor

        try:
            with ProcessPoolExecutor(max_workers=min(rs.build_workers, len(jobs)), mp_context=mp.get_context("spawn")) as pool:
                futs = [(a, pool.submit(_build_job, a)) for a in jobs]
                todo = []
                for a, fut in futs:
                    try:
                        finished(a[1], fut.result())
                    except Exception as exc:  # noqa: BLE001  (this scenario is tried again below)
                        log.warning("%s %s: parallel build failed (%s); building it alone", cyc, a[1], str(exc)[:160])
                        todo.append(a)
        except Exception as exc:  # noqa: BLE001
            log.warning("%s: parallel build not available (%s); building one at a time", cyc, str(exc)[:160])
            todo = [a for a in jobs if a[1] not in built]
    for a in todo:
        try:
            finished(a[1], build(*a))
        except Exception as exc:  # noqa: BLE001
            log.error("%s %s: products not built: %s", cyc, a[1], exc)
    built = [s for s in scenarios if s in built]
    if not built:
        raise RuntimeError("no remote flood results could be fetched")
    if len(built) == len(scenarios):
        try:
            hy.likelihood_map(root, float(info["cellsize"]))
        except Exception as exc:  # noqa: BLE001
            log.warning("likelihood map not produced: %s", exc)
    for s in built:
        (root / s / "max_depth.npy").unlink(missing_ok=True)
    old = sorted({f.parents[2] for f in cache.parent.glob(f"*/{rs.layer}/*/series.npz")})[:-KEEP_SERIES_CYCLES]
    for cdir in old:                                    # raw frames of older forecasts (~100 MB a scenario)
        for f in cdir.glob(f"{rs.layer}/*/series.npz"):
            f.unlink(missing_ok=True)
    doc = level_doc(cyc, raw, built, rs)
    if doc:
        write_json(root / "level.json", doc)
    return built


def gauge_prediction(level: dict) -> dict | None:
    """The level series from the forecast start on, in the layout of gauge_level.json ``predicted``."""
    if not level or not level.get("p50"):
        return None
    t0 = level.get("forecast_start_utc") or ""
    keep = [i for i, t in enumerate(level["times_utc"]) if t >= t0]
    pred = {"times_utc": [level["times_utc"][i] for i in keep],
            "method": "FLUXOS water surface, mean of the river cells within 60 m of the gauge"}
    for k in ("p10", "p50", "p90"):
        if level.get(k):
            pred[k] = [level[k][i] for i in keep]
    return pred
