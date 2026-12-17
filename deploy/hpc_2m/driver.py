#!/usr/bin/env python3
"""Driver of the 2 m floodcast runs on Deucalion (TEST: runs on the Mac, shadow mode).

Every POLL_S it looks at the newest forecast cycle on khromeleque. For a cycle not yet sent it copies
the three scenarios' forcing (inflow.fluxos, tide_level.csv: the files the 20 m operational run used),
cut to WARMUP_H + FORECAST_H, to Deucalion and submits one 1-GPU job per scenario. Results stay on
Deucalion (floodcast_2m/cycles/<cycle>/<scenario>/products.npz); nothing is published.

Guards: never submits while an fc2m job is queued or running; stops submitting when this month's
fc2m GPU-hours pass MONTH_CAP_GPUH; one cycle = one submission (cycles/<cycle>/submitted).

    python3 driver.py            # loop for ever
    python3 driver.py --once     # one pass
    touch STOP (next to this file) to make the loop exit.
"""
import json, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

from hosts import KHROM, DEUC, ROOT, ACCOUNT, SERVER_DATA      # hosts.json (not in git)

CACHE = f"{SERVER_DATA}/cache"
SCENARIOS = ("p10", "p50", "p90")
WARMUP_H, FORECAST_H = 24, 72
POLL_S = 600
MONTH_CAP_GPUH = 90.0          # expected ~64 GPU-h a month at low flow (3 scenarios x 4 cycles a day)
KEEP_CYCLES = 16               # products kept on Deucalion (4 days)
# The operational tide file is the level at the town reach moved TIDE_LEAD_H earlier, because the 20 m
# domain's sea edge is ~3.5 km downstream of the gauge (domain.toml: tide_edge_lead_h). The 2 m box
# starts ~1.5 km from the gauge (minutes of travel), so the lead is taken back out here.
# Checked on cycle 2026120612: without it the 2 m level ran 1.0 h ahead of the gauge.
TIDE_LEAD_H = 1.0
HERE = Path(__file__).resolve().parent
LOG = HERE / "driver.log"


def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%SZ} {msg}"
    print(line, flush=True)
    with LOG.open("a") as fh:
        fh.write(line + "\n")


def run(cmd, inp=None, timeout=120):
    r = subprocess.run(cmd, input=inp, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        err = [l for l in r.stderr.splitlines() if l and not l.startswith("**")]
        raise RuntimeError(f"{cmd[-1][:60]!r} exit {r.returncode}: {err[-1] if err else ''}")
    return r.stdout


def newest_cycle():
    """Newest cycle on khromeleque whose three scenarios have both forcing files."""
    out = run(KHROM + [f"cd {CACHE} && for c in $(ls -d 20* | sort -r | head -6); do ok=1; "
                       f"for s in {' '.join(SCENARIOS)}; do [ -s $c/fluxos/$s/inflow.fluxos ] && "
                       f"[ -s $c/fluxos/$s/tide_level.csv ] && [ -s $c/fluxos/$s/modset.json ] || ok=0; done; "
                       f"[ $ok = 1 ] && {{ echo $c; break; }}; done; true"])
    return out.strip() or None


def cut(text, end_s, header_lines):
    """Rows with time <= end_s (the first header_lines lines are kept as they are)."""
    lines = text.splitlines()
    keep = lines[:header_lines] + [l for l in lines[header_lines:] if l and float(l.split(",")[0]) <= end_s]
    return "\n".join(keep) + "\n"


def delay(text, hours):
    """Tide series moved `hours` later; the first level is held from t = 0."""
    lines = text.strip().splitlines()
    rows = [l.split(",") for l in lines[1:]]
    out = [lines[0], f"0,{rows[0][1]}"] + [f"{int(float(t) + hours * 3600)},{v}" for t, v in rows]
    return "\n".join(out) + "\n"


def deuc_state():
    out = run(DEUC + [f"squeue -h -u ${{USER:-$(id -un)}} -A {ACCOUNT} -o %j | grep -c '^fc2m_' ; "
                      f"sacct -u ${{USER:-$(id -un)}} -A {ACCOUNT} -X -n -P -S $(date +%Y-%m-01) -o JobName,ElapsedRaw,AllocTRES | grep '^fc2m_' ; "
                      f"echo @@; ls {ROOT}/cycles 2>/dev/null"])
    head, cycles = out.split("@@")
    lines = head.strip().splitlines()
    queued = int(lines[0]) if lines else 0
    gpuh = 0.0
    for l in lines[1:]:
        f = l.split("|")
        b = [x for x in (f[2] if len(f) > 2 else "").split(",") if x.startswith("billing=")]
        gpuh += (int(b[0].split("=")[1]) if b else 0) / 32 * int(f[1] or 0) / 3600
    return queued, gpuh, cycles.split()


def submit(cycle):
    end_s = (WARMUP_H + FORECAST_H) * 3600
    ids = []
    for s in SCENARIOS:
        src = f"{CACHE}/{cycle}/fluxos/{s}"
        inflow = cut(run(KHROM + [f"cat {src}/inflow.fluxos"]), end_s, 1)
        tide = cut(delay(run(KHROM + [f"cat {src}/tide_level.csv"]), TIDE_LEAD_H), end_s, 1)
        op = json.loads(run(KHROM + [f"cat {src}/modset.json"]))
        last = float(inflow.strip().splitlines()[-1].split(",")[0])
        if last < end_s - 1800:
            log(f"{cycle} {s}: forcing ends at {last / 3600:.1f} h (< {end_s / 3600:.0f} h); running what there is")
        qmax = max(float(l.split(",")[1]) for l in inflow.splitlines()[1:])
        modset = json.loads((HERE / "modset.template.json").read_text())
        modset["COMMENT"] = f"floodcast alcacer_do_sal 2 m (shadow test) {cycle} {s}"
        modset["SIM_DATETIME_START"] = op["SIM_DATETIME_START"]
        dst = f"{ROOT}/cycles/{cycle}/{s}"
        run(DEUC + [f"mkdir -p {dst}"])
        for name, body in (("inflow.fluxos", inflow), ("tide_level.csv", tide), ("modset.json", json.dumps(modset, indent=1))):
            run(DEUC + [f"cat > {dst}/{name}"], inp=body)
        out = run(DEUC + [f"cd {ROOT} && sbatch --parsable -A {ACCOUNT} -J fc2m_{s} --export=ALL,CYCLE={cycle},SCEN={s},"
                          f"WARMUP_S={WARMUP_H * 3600} scenario.sbatch"])
        ids.append(out.strip())
        log(f"{cycle} {s}: job {out.strip()} submitted (Q max {qmax:.1f} m3/s, {last / 3600:.0f} h)")
    run(DEUC + [f"echo {' '.join(ids)} > {ROOT}/cycles/{cycle}/submitted; cd {ROOT}/cycles && "
                f"ls -d 20* | sort -r | tail -n +{KEEP_CYCLES + 1} | xargs -r rm -r --"])


def one_pass():
    cycle = newest_cycle()
    if not cycle:
        log("no complete cycle on khromeleque")
        return
    queued, gpuh, cycles = deuc_state()
    if cycle in cycles:
        return                      # already sent
    if queued:
        log(f"{cycle}: waiting, {queued} fc2m job(s) still queued or running")
        return
    if gpuh >= MONTH_CAP_GPUH:
        log(f"{cycle}: NOT submitted, month use {gpuh:.1f} GPU-h >= cap {MONTH_CAP_GPUH}")
        return
    log(f"{cycle}: new cycle, month use so far {gpuh:.1f} GPU-h")
    submit(cycle)


if __name__ == "__main__":
    once = "--once" in sys.argv
    last_cmp = time.time() - 1500
    while True:
        if (HERE / "STOP").exists():
            log("STOP file found, exiting")
            break
        try:
            one_pass()
        except Exception as e:  # noqa: BLE001  (network hiccups must not kill the loop)
            log(f"pass failed: {e}")
        if once:
            break
        if time.time() - last_cmp > 1800:        # refresh report/ (2 m vs 20 m vs gauge) every half hour
            last_cmp = time.time()
            try:
                r = subprocess.run([str(HERE.parents[1] / ".venv/bin/python"), str(HERE / "compare.py")],
                                   capture_output=True, text=True, timeout=900)
                log("report refreshed" if r.returncode == 0 else f"compare failed: {r.stderr.strip().splitlines()[-1:]}")
            except Exception as e:  # noqa: BLE001
                log(f"compare failed: {e}")
        time.sleep(POLL_S)
