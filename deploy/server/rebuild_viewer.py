#!/usr/bin/env python3
"""Build the 3-D viewers of one published 2 m forecast again, with the current viewer code.

    python deploy/server/rebuild_viewer.py <server.toml> <cycle YYYYMMDDHH> [grid folder]

Uses the frames already in the cache; fetches the velocity file (view.npz) from the cluster again
if the cache no longer has it. Nothing else of the forecast changes. The running loop sees the new
files and rebuilds and uploads the page itself, so this script never publishes.
``grid folder``: the terrain the forecast ran on, when it is not the current one (a folder next to
the current grid folder, e.g. a link to a backup).
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from floodcast.operational import hires  # noqa: E402
from floodcast.operational.config import OperationalConfig  # noqa: E402
from floodcast.operational.domain import Domain  # noqa: E402
from floodcast.operational.store import OperationalStore  # noqa: E402


def main() -> int:
    cfg = OperationalConfig.from_file(sys.argv[1])
    cyc = sys.argv[2]
    domain = Domain.load(cfg.domain)
    store = OperationalStore(cfg.data_root, domain.domain_id, name=domain.name)
    rs = cfg.hydraulics.remote
    grid = sys.argv[3] if len(sys.argv) > 3 else rs.grid_dir
    dom2, info = hires.remote_domain(domain, grid)
    eng = hires._engine(dom2, grid, info, cfg.hydraulics.snapshot_every_h)
    rem = hires.Remote(rs)
    out, cache = store.root / "cycles" / cyc / rs.layer, store.root / "cache" / cyc / rs.layer
    done = 0
    for sdir in sorted(p for p in out.iterdir() if (p / "summary.json").is_file()):
        s = sdir.name
        series, view = cache / s / "series.npz", cache / s / "view.npz"
        if not series.is_file():
            print(f"{s}: no frames in the cache; skipped")
            continue
        if not view.is_file() and not rem.fetch(f"{rs.root}/cycles/{cyc}/{s}/view.npz", view):
            print(f"{s}: velocity file not on the cluster any more; skipped")
            continue
        summ = json.loads((sdir / "summary.json").read_text())
        modset = json.loads((cache / s / "modset.json").read_text()) if (cache / s / "modset.json").is_file() else {}
        with tempfile.TemporaryDirectory(dir=cache / s) as tmp:
            clean = Path(tmp) / "clean.npz"
            hires.write_clean_series(series, clean, float(modset.get("ROUGNESS_HEIGHT", 0.01)))
            new = sdir / "webgl.new"
            shutil.rmtree(new, ignore_errors=True)
            ok = hires.export_webgl(eng, clean, view, new, summ["max_depth_m"])
        view.unlink(missing_ok=True)
        if not ok:
            print(f"{s}: viewer not produced")
            shutil.rmtree(new, ignore_errors=True)
            continue
        old = sdir / "webgl"
        if (old / "forcing.json").is_file():
            shutil.copyfile(old / "forcing.json", new / "forcing.json")
        shutil.rmtree(sdir / "webgl.old", ignore_errors=True)
        if old.exists():
            old.rename(sdir / "webgl.old")
        new.rename(old)
        shutil.rmtree(sdir / "webgl.old", ignore_errors=True)
        os.utime(sdir / "summary.json")          # the loop rebuilds and uploads the page
        done += 1
        print(f"{s}: viewer rebuilt ({sum(f.stat().st_size for f in old.rglob('*') if f.is_file()) / 1e6:.0f} MB)")
    return 0 if done else 1


if __name__ == "__main__":
    raise SystemExit(main())
