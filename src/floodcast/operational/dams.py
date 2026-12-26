"""Water balance of the dams above Alcácer: what each one holds, and what it lets go in a flood.

mizuRoute runs the dams as lakes without outflow (build_reservoirs.py), plus a small constant release
(``hydrology.dam_release_lps_km2``). That is right while there is room behind the dam and wrong once it
is full: from then on what comes in must go down the river. This module does that part outside
mizuRoute, from the runoff of the reaches that drain to each dam, the official capacity (SNIRH) and
the last measured storage.

Three cases (``CASES``):
    hold        the dams keep everything but the constant release (what the forecast assumes today)
    spill       the same until the reservoir is full, then what comes in goes out
    preventive  water is let out early and evenly, just enough that the reservoir ends no more than full,
                never above the outlet capacity. The smallest possible peak, with the forecast inflow
                known in advance: a best case, not a prediction of what the operator will do

The real operating rules of the dams are not known here (APA, irrigators' associations). A dam
outflow reaches the outlet by a travel-time routing fitted to the mizuRoute run (CELERITY_MS,
DIFFUSION_M2S; r = 0.98 on two years of hourly flow).
"""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

CASES = ("hold", "spill", "preventive")
CELERITY_MS = 1.1
DIFFUSION_M2S = 1500.0
DT_S = 3600.0


def simulate(inflow: np.ndarray, storage0: float, capacity: float, base: float, case: str,
             max_outlet: float = np.inf, max_spill: float = np.inf) -> tuple[np.ndarray, np.ndarray]:
    """(outflow m3/s, storage m3) at each hour; inflow in m3/s, volumes in m3.

    ``max_outlet`` limits the preventive release (bottom outlet), ``max_spill`` the spillway; water the
    spillway cannot pass stays above the full level."""
    n = len(inflow)
    out, sto = np.zeros(n), np.zeros(n)
    s = float(storage0)
    early, until = 0.0, 0
    if case == "preventive":
        # even release that keeps the reservoir at or below full at every hour of the window
        need = (s - capacity) + np.cumsum(inflow) * DT_S
        rate = need / (np.arange(1, n + 1) * DT_S)
        early, until = float(min(max(0.0, rate.max()), max_outlet)), int(rate.argmax())   # then back to normal
    for k in range(n):
        q = max(base, early) if k <= until else base
        s += (inflow[k] - q) * DT_S
        if s < 0:                                   # empty: nothing left to release
            q, s = q + s / DT_S, 0.0
        if case != "hold" and s > capacity:
            extra = min((s - capacity) / DT_S, max_spill)
            q, s = q + extra, s - extra * DT_S
        out[k], sto[k] = q, s
    return out, sto


def _pulse(length_m: float, hours: int = 24 * 20, sub: int = 4) -> np.ndarray:
    """Hourly response at the end of a reach to one hour of inflow at its start (advection-dispersion)."""
    t = (np.arange(hours * sub) + 0.5) * DT_S / sub
    h = length_m / (2 * t * np.sqrt(np.pi * DIFFUSION_M2S * t)) * np.exp(
        -(CELERITY_MS * t - length_m) ** 2 / (4 * DIFFUSION_M2S * t))
    h = h.reshape(-1, sub).sum(axis=1)
    return h / h.sum()


def travel(q: np.ndarray, lengths_m: list[float]) -> np.ndarray:
    """Outflow of a dam after the reaches between it and the outlet (0 before the first value)."""
    for x in lengths_m:
        q = np.convolve(q, _pulse(x))[:len(q)]
    return q


def load(mizuroute_dir: Path) -> list[dict]:
    """The dams of the domain, upstream first, with the reaches they drain and those below them."""
    return json.loads((Path(mizuroute_dir) / "dams.json").read_text())["dams"]


def run(dams: list[dict], runoff: dict[int, np.ndarray], storage0: dict[str, float], case: str,
        lps_km2: float, now: int = 0) -> dict:
    """All dams in one case. ``runoff``: m3/s of each reach's own sub-basin; ``storage0``: hm3 at the first
    hour. Before hour ``now`` (the past) every case follows ``spill``; the choice only starts there.

    -> {"outlet": extra flow at the outlet above the constant release (m3/s), "dams": {name: {...}}}"""
    n = len(next(iter(runoff.values())))
    passed: dict[str, np.ndarray] = {}
    total, res = np.zeros(n), {}
    for d in dams:
        q_in = sum(runoff[int(s)] * w for s, w in d["drains"].items())
        for up in d.get("above", []):              # Alvito empties into Odivelas
            q_in = q_in + passed[up]
        cap, base = d["capacity_hm3"] * 1e6, lps_km2 * d["catchment_km2"] / 1000.0
        lim = (d["outlet_m3s"], d["spillway_m3s"])
        s0 = storage0[d["name"]] * 1e6
        q1, s1 = simulate(q_in[:now], s0, cap, base, "spill", *lim)
        q2, s2 = simulate(q_in[now:], s1[-1] if now else s0, cap, base, case, *lim)
        q, s = np.concatenate([q1, q2]), np.concatenate([s1, s2])
        passed[d["name"]] = q
        res[d["name"]] = {"inflow": q_in, "outflow": q, "storage_hm3": s / 1e6}
        if d["to_outlet_m"] is not None:
            total += travel(q - np.minimum(q, base), d["to_outlet_m"])
    return {"outlet": total, "dams": res}


# ---------------------------------------------------------------- measured storage (SNIRH)

SNIRH_VOLUME = 354895398        # "Volume armazenado na última hora" (dam3); a reading every few days
REFRESH_S = 20 * 3600           # ask SNIRH once a day
MAX_AGE_DAYS = 21               # an older reading says too little about the storage today


def measured_storage(dams: list[dict], cache: Path, now: datetime, before: datetime | None = None) -> dict[str, dict]:
    """Last reading of each dam at ``before`` (the forecast start): {name: {"hm3", "time_utc"}}. Readings
    are kept in ``cache``; when SNIRH does not answer the known ones stay in use, up to MAX_AGE_DAYS."""
    before = before or now
    from . import gauges

    doc = json.loads(cache.read_text()) if cache.is_file() else {}
    last = doc.get("readings", {})
    asked = datetime.fromisoformat(doc["asked_utc"]) if doc.get("asked_utc") else None
    if asked is None or (now - asked).total_seconds() > REFRESH_S:
        for d in dams:
            q = {"sites": d["snirh_site"], "pars": SNIRH_VOLUME, "tmin": f"{now - timedelta(days=MAX_AGE_DAYS):%d/%m/%Y}",
                 "tmax": f"{now + timedelta(days=1):%d/%m/%Y}"}
            try:
                rows = parse_volume(gauges._snirh_get(gauges.SNIRH_DATA + "?" + urllib.parse.urlencode(q), 45))
            except Exception as exc:  # noqa: BLE001  (SNIRH is often down: use what we have)
                log.warning("SNIRH storage of %s not read: %s", d["name"], exc)
                break
            if rows:
                last[d["name"]] = [{"hm3": v, "time_utc": t.isoformat()} for t, v in rows]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"asked_utc": now.isoformat(), "readings": last}, indent=1))
    age = lambda r: (before - datetime.fromisoformat(r["time_utc"])).total_seconds()  # noqa: E731
    ok = {k: [r for r in v if 0 <= age(r) <= MAX_AGE_DAYS * 86400] for k, v in last.items()}
    return {k: v[-1] for k, v in ok.items() if v}


def parse_volume(page: str) -> list[tuple[datetime, float]]:
    """(time UTC, hm3) of a SNIRH data page; its values are in dam3 with a dot for the decimals."""
    out = {}
    for t, v in re.findall(r"(\d{2}/\d{2}/\d{4} \d{2}:\d{2})\s*</td>\s*<td[^>]*>\s*([\d.,]+)\s*</td>", page):
        out[datetime.strptime(t, "%d/%m/%Y %H:%M").replace(tzinfo=timezone.utc)] = round(float(v.replace(",", ".")) / 1000, 3)
    return sorted(out.items())


# ---------------------------------------------------------------- forecast

SCENARIOS = ("lower", "central", "upper")


def forecast(mizuroute_dir: Path, hours: np.ndarray, runoff: dict[int, np.ndarray], q: np.ndarray,
             cycle: datetime, readings: dict[str, dict], lps_km2: float, used: str) -> tuple[dict, np.ndarray] | None:
    """``hydrology/dams.json`` and the extra flow of the ``spill`` case (3 x hours >= 0).

    hours: hours from the cycle time, negative = pre-roll; runoff: {reach: 3 x hours, m3/s}; q: outlet
    flow of the lower/central/upper rain without any dam outflow (3 x hours >= 0). None when a dam of the
    model has no recent reading."""
    from . import policies

    doc_in = json.loads((Path(mizuroute_dir) / "dams.json").read_text())
    dams = doc_in["dams"]
    if any(d["name"] not in readings for d in dams):
        return None
    now = int(np.searchsorted(hours, 0.0))
    when = lambda h: (cycle + timedelta(hours=float(h))).isoformat()  # noqa: E731
    # start each dam at its reading: storage at the first hour = reading less what came in until then
    cases = {c: {} for c in CASES}
    rows = {d["name"]: {"name": d["name"], "capacity_hm3": d["capacity_hm3"], "measured_hm3": readings[d["name"]]["hm3"],
                        "measured_utc": readings[d["name"]]["time_utc"], "inflow_hm3": {}, "full_utc": {}} for d in dams}
    extra = np.zeros_like(q)
    for m, scn in zip(policies.flow_order(q), SCENARIOS):   # named by flow, as on the page
        ro = {s: v[m] for s, v in runoff.items()}
        s0 = {}
        for d in dams:
            r = readings[d["name"]]
            k = int(np.clip(np.searchsorted(hours, (datetime.fromisoformat(r["time_utc"]) - cycle).total_seconds() / 3600), 0, now))
            own = sum(ro[int(s)][:k] * w for s, w in d["drains"].items()) - lps_km2 * d["catchment_km2"] / 1000.0
            s0[d["name"]] = max(0.0, r["hm3"] - float(np.sum(own)) * DT_S / 1e6)
        for c in CASES:
            res = run(dams, ro, s0, c, lps_km2, now)
            add = res["outlet"][now:] if c != "hold" else np.zeros(q.shape[1])
            tot = q[m] + add
            i = int(np.argmax(tot))
            cases[c][scn] = {"peak_m3s": round(float(tot[i]), 1), "peak_utc": when(hours[now + i]),
                             "from_dams_hm3": round(float(add.sum()) * DT_S / 1e6, 2)}
            if c == "spill":
                extra[m] = add
                for name, x in res["dams"].items():
                    s = x["storage_hm3"][now:]
                    cap = rows[name]["capacity_hm3"]
                    full = np.flatnonzero(s >= 0.999 * cap)
                    rows[name]["inflow_hm3"][scn] = round(float(x["inflow"][now:].sum()) * DT_S / 1e6, 2)
                    rows[name]["full_utc"][scn] = when(hours[now + full[0]]) if full.size else None
                    if scn == "central":
                        rows[name]["now_hm3"] = round(float(x["storage_hm3"][now]), 2)
    return {"used": used, "dams": list(rows.values()), "cases": cases,
            "hours": int(round(float(hours[-1]))) + 1,
            "not_modelled": [d["name"] for d in doc_in["not_modelled"]],
            "source": "SNIRH / APA (storage: provisional readings; capacity: reservoir sheets)"}, extra
