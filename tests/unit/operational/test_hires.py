"""Flood model on a cluster (hires.py): input trimming, level series, gauge file without a local run."""
import json

from floodcast.operational import gauges, hires


def test_cut_keeps_header_and_rows_up_to_the_end():
    assert hires.cut("t,q\n0,1\n3600,2\n7200,3\n", 3600) == "t,q\n0,1\n3600,2\n"


def test_delay_moves_the_tide_later_and_holds_the_first_level():
    assert hires.delay("t,l\n0,1.0\n3600,2.0\n", 1.0) == "t,l\n0,1.0\n3600,1.0\n7200,2.0\n"
    assert hires.delay("t,l\n0,1.0\n", 0.0) == "t,l\n0,1.0\n"


def test_gauge_prediction_starts_at_the_forecast_start():
    lvl = {"forecast_start_utc": "2026-12-07T00:00:00Z", "p50": [0.1, 0.2, 0.3], "p10": [0.0, 0.1, 0.2],
           "times_utc": ["2026-12-06T23:00:00Z", "2026-12-07T00:00:00Z", "2026-12-07T01:00:00Z"]}
    pred = hires.gauge_prediction(lvl)
    assert pred["times_utc"] == lvl["times_utc"][1:] and pred["p50"] == [0.2, 0.3] and "p90" not in pred
    assert hires.gauge_prediction({}) is None


def test_gauge_file_is_written_from_an_outside_level_series(tmp_path, monkeypatch):
    monkeypatch.setattr(gauges, "gauge_config", lambda d: {"code": "X", "name": "X", "snirh_site": 1, "gauge_zero_m": 0.0})
    pred = {"times_utc": ["2026-12-07T00:00:00Z", "2026-12-07T01:00:00Z"], "p50": [0.2, 0.3]}
    assert gauges.update_cycle(tmp_path, None, refresh_observed=False) is None        # no flood run at all
    doc = gauges.update_cycle(tmp_path, None, refresh_observed=False, predicted=pred)
    assert doc["predicted"] == pred and doc["cells_wgs84"] == []
    again = gauges.update_cycle(tmp_path, None, refresh_observed=False)                 # hourly refresh, no hydraulics/
    assert again["predicted"] == pred
    assert json.loads((tmp_path / gauges.FILE).read_text())["gauge"]["code"] == "X"


class _Cluster(hires.Remote):
    """Scripted cluster: ``looks`` = what each 5-minute look returns ({job: state}, scenarios done)."""

    def __init__(self, rs, looks):
        super().__init__(rs)
        self.looks, self.n, self.submitted, self.cancelled = looks, 100, [], None
        self.scripts, self.cancels, self.sbatch = [], [], []

    def sh(self, script, inp=None, timeout=180):
        if "sbatch" in script:
            self.n += 1
            self.sbatch.append(script)
            self.submitted.append(script.split("-J fc2m_")[1].split()[0])
            self.scripts.append(script.split()[-1] + " " + script.split(" -A ")[1].split()[0])
            return f"{self.n}\n"
        if script.startswith("squeue -h -u ") and "'job|" in script:
            look = self.looks.pop(0)
            if isinstance(look, Exception):
                raise look
            queue, done = look
            rows = []
            for j, st in queue.items():
                st, part, why = (st, "normal-a100-40", "None") if isinstance(st, str) else st
                rows.append(f"job|{j}|{st}|{part}|{why}\n")
            return "".join(rows) + "---\n" + "\n".join(done) + "\n"
        if script.startswith("sinfo -h -p"):
            return "4\n6\n7\n"                       # 17 nodes in the GPU partition
        if script.startswith("scancel"):
            self.cancelled = script
            self.cancels.append(script)
        return "0\n"


def _prepared(tmp_path, domain_root):
    (domain_root / "g").mkdir(parents=True)
    (domain_root / "g" / "modset.template.json").write_text(json.dumps({"ROUGNESS_HEIGHT": 0.01}))
    prep = {}
    for s in ("p10", "p50", "p90"):
        w = tmp_path / "w" / s
        w.mkdir(parents=True)
        (w / "inflow.fluxos").write_text("t,q\n0,5\n86400,5\n")
        (w / "tide_level.csv").write_text("t,l\n0,10\n3600,10.5\n")
        (w / "modset.json").write_text(json.dumps({"SIM_DATETIME_START": "2026-12-06 00:00:00"}))
        prep[s] = {"workdir": str(w), "warmup_hours": 24.0}
    return prep


def _settings(**kw):
    from floodcast.operational.config import RemoteHydraulicsSettings

    return RemoteHydraulicsSettings(enabled=True, ssh=("ssh", "x"), root="/r", account="acc", grid_dir="g", **kw)


def test_lost_job_is_submitted_again_and_job_numbers_are_saved(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(hires.time, "sleep", lambda s: None)
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    looks = [
        ({}, []),                                                      # nothing yet: 101, 102, 103 submitted
        ({"101": "PENDING", "102": "RUNNING", "103": "RUNNING"}, []),  # all waiting
        RuntimeError("login node down"),                               # no answer: nothing is assumed
        ({"101": "RUNNING"}, ["p50"]),                                 # p50 done; 103 (p90) vanished -> 104
        ({"104": "PENDING"}, ["p50", "p10"]),
        ({}, ["p50", "p10", "p90"]),
    ]
    rem = _Cluster(_settings(), looks)
    book = tmp_path / "cache" / "jobs.json"
    done = hires.run_jobs(rem, dom, "2026120700", _prepared(tmp_path, dom.root), book)
    assert done == ["p10", "p50", "p90"] and rem.submitted == ["p10", "p50", "p90", "p90"]
    saved = json.loads(book.read_text())
    assert saved["p90"]["job"] == "104" and saved["p90"]["tries"] == 2 and saved["p10"]["tries"] == 1


def test_restart_follows_the_saved_jobs_and_gives_up_after_the_limit(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(hires.time, "sleep", lambda s: None)
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    prep = _prepared(tmp_path, dom.root)
    book = tmp_path / "cache" / "jobs.json"
    book.parent.mkdir()
    book.write_text(json.dumps({s: {"job": j, "tries": 1} for s, j in (("p10", "7"), ("p50", "8"), ("p90", "9"))}))
    looks = [
        ({"7": "RUNNING", "8": "RUNNING", "9": "RUNNING"}, []),        # restarted loop: same jobs, no new submission
        ({"9": "RUNNING"}, ["p10", "p50"]),
        ({}, ["p10", "p50"]),                                          # 9 lost -> 101
        ({}, ["p10", "p50"]),                                          # 101 lost -> limit of 2 reached
    ]
    rem = _Cluster(_settings(max_submissions=2), looks)
    assert hires.run_jobs(rem, dom, "2026120700", prep, book) == ["p10", "p50"]
    assert rem.submitted == ["p90"] and prep["p10"]["modset"]["SIM_DATETIME_START"] == "2026-12-06 00:00:00"


OUT = ("PENDING", "normal-a100-40", "ReqNodeNotAvail, UnavailableNodes:gnx[502-504,506,510-513,516,522,525-531]")
SOME_OUT = ("PENDING", "normal-a100-40", "ReqNodeNotAvail, UnavailableNodes:gnx[502-504]")
BUSY = ("PENDING", "normal-a100-40", "Resources")


def test_hostlist_count():
    assert hires.hostlist_count("gnx[502-504,506,510-513,516,522,525-531]") == 17
    assert hires.hostlist_count("gnx501") == 1 and hires.hostlist_count("a[1-2],b7,c[3,5]") == 5


def test_cpu_backup_only_when_every_gpu_node_is_out(tmp_path, monkeypatch):
    from types import SimpleNamespace

    clock = [0.0]
    monkeypatch.setattr(hires.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(hires.time, "time", lambda: 1e9 + clock[0])
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    looks = [
        ({}, []),                                                     # 101 p10, 102 p50, 103 p90 on GPU
        ({"101": OUT, "102": BUSY, "103": SOME_OUT}, []),             # p10: all 17 out -> clock starts
        ({"101": OUT, "102": BUSY, "103": SOME_OUT}, []),             # 5 min: not yet
        ({"101": OUT, "102": BUSY, "103": SOME_OUT}, []),             # 10 min
        ({"101": OUT, "102": BUSY, "103": SOME_OUT}, []),             # 15 min: p10 -> CPU job 104
        ({"104": "RUNNING", "102": "RUNNING", "103": "RUNNING"}, []),
        ({}, ["p10", "p50", "p90"]),
    ]
    rem = _Cluster(_settings(poll_s=300, cpu_backup=True, cpu_account="cacc"), looks)
    book = tmp_path / "cache" / "jobs.json"
    assert hires.run_jobs(rem, dom, "2026120700", _prepared(tmp_path, dom.root), book) == ["p10", "p50", "p90"]
    assert rem.cancels == ["scancel 101"]
    assert rem.scripts[-1] == "scenario_cpu.sbatch cacc" and rem.scripts[0] == "scenario.sbatch acc"
    saved = json.loads(book.read_text())
    assert saved["p10"] == {**saved["p10"], "job": "104", "backend": "cpu", "tries": 1}
    assert saved["p50"]["backend"] == "gpu" and "gpu_out_since" not in saved["p90"]


def test_no_cpu_backup_when_switched_off(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(hires.time, "sleep", lambda s: None)
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    looks = [({}, [])] + [({"101": OUT, "102": OUT, "103": OUT}, [])] * 3 + [({}, ["p10", "p50", "p90"])]
    rem = _Cluster(_settings(cpu_backup_after_s=0), looks)
    hires.run_jobs(rem, dom, "2026120700", _prepared(tmp_path, dom.root), tmp_path / "jobs.json")
    assert rem.cancels == [] and all(x.startswith("scenario.sbatch") for x in rem.scripts)


def test_gpu_job_queued_over_an_hour_moves_to_cpu(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import time as _t

    t0, clock = _t.time(), [0.0]
    monkeypatch.setattr(hires.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(hires.time, "time", lambda: t0 + clock[0])
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    looks = [({}, [])]                                                       # 101-103 submitted on GPU
    looks += [({"101": BUSY, "102": BUSY, "103": "RUNNING"}, [])] * 12      # 0..55 min: busy, keep waiting
    looks += [({"101": BUSY, "102": BUSY, "103": "RUNNING"}, [])]           # 60 min: 101, 102 -> CPU
    looks += [({"104": "RUNNING", "105": "RUNNING", "103": "RUNNING"}, []), ({}, ["p10", "p50", "p90"])]
    rem = _Cluster(_settings(poll_s=300, cpu_backup=True, cpu_account="cacc", cpu_backup_queued_s=3600), looks)
    book = tmp_path / "jobs.json"
    assert hires.run_jobs(rem, dom, "2026121106", _prepared(tmp_path, dom.root), book) == ["p10", "p50", "p90"]
    assert rem.cancels == ["scancel 101", "scancel 102"]                    # the running GPU job (103) stays
    saved = json.loads(book.read_text())
    assert saved["p10"]["backend"] == "cpu" and saved["p50"]["backend"] == "cpu" and saved["p90"]["backend"] == "gpu"


def test_queue_rule_off_keeps_waiting(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import time as _t

    t0, clock = _t.time(), [0.0]
    monkeypatch.setattr(hires.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(hires.time, "time", lambda: t0 + clock[0])
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    looks = [({}, [])] + [({"101": BUSY, "102": BUSY, "103": BUSY}, [])] * 20 + [({}, ["p10", "p50", "p90"])]
    rem = _Cluster(_settings(poll_s=300, cpu_backup=True, cpu_account="cacc", cpu_backup_queued_s=0), looks)
    hires.run_jobs(rem, dom, "2026121106", _prepared(tmp_path, dom.root), tmp_path / "jobs.json")
    assert rem.cancels == []


def test_default_waits_two_hours_and_partitions_are_passed_to_sbatch(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import time as _t

    t0, clock = _t.time(), [0.0]
    monkeypatch.setattr(hires.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(hires.time, "time", lambda: t0 + clock[0])
    dom = SimpleNamespace(root=tmp_path / "dom", domain_id="d")
    looks = [({}, [])]                                                       # 101-103 submitted on GPU
    looks += [({"101": BUSY, "102": "RUNNING", "103": "RUNNING"}, [])] * 24 # 0..115 min: keep waiting
    looks += [({"101": BUSY, "102": "RUNNING", "103": "RUNNING"}, [])]      # 120 min: 101 -> CPU
    looks += [({"104": "RUNNING"}, []), ({}, ["p10", "p50", "p90"])]
    rs = _settings(poll_s=300, cpu_backup=True, cpu_account="cacc", partition="dev-a100-40", cpu_partition="dev-x86")
    assert rs.cpu_backup_queued_s == 7200
    rem = _Cluster(rs, looks)
    hires.run_jobs(rem, dom, "2026121906", _prepared(tmp_path, dom.root), tmp_path / "jobs.json")
    assert rem.cancels == ["scancel 101"]
    assert all(" -p dev-a100-40 " in c for c in rem.sbatch[:3]) and " -p dev-x86 " in rem.sbatch[3]
