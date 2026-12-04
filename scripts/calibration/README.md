# SUMMA calibration against GloFAS (Sado above Alcácer)

No verified SNIRH gauge is available yet, so the SUMMA baseflow / quickflow parameters were
calibrated (2026-11-19/20) against GloFAS v4 daily discharge (Open-Meteo flood API, cell 38.325N
8.525W), Dec 2025-Nov 2026, ERA5 forcing (Open-Meteo archive), cold start 2025-10-01, reservoirs off.
Objective: 0.5 KGE + 0.5 KGE(log(Q+1)). Result written to domains/alcacer_do_sal/summa/*ParamInfo.txt.

    python scripts/calibration/era5_year_run.py <scratch> nodams          # fetches/caches ERA5 forcing
    python scripts/calibration/calibrate_summa_glofas.py <scratch> 45 3   # DDS, reads <scratch>/calib_best.json as start
    python scripts/calibration/compare_glofas.py <scratch> nodams         # monthly table vs GloFAS

| run | KGE | log-KGE | r | mean Q (GloFAS 70.2) | summer Q (GloFAS 0.1-2) |
|---|---|---|---|---|---|
| uncalibrated | 0.15 | -2.03 | 0.75 | 64.3 | 40-60 |
| calibrated | 0.59 | 0.85 | ~0.96 | 51.6 | ~1 |

GloFAS is a model, not a gauge (its runoff ratio, ~48 % of ERA5 rain, is high for the Alentejo).
These values were replaced on 2026-11-21 by the APA-gauge calibration below.

# SUMMA calibration against APA/SNIRH gauges (installed 2026-11-21)

`calibrate_summa_apa.py`: DDS on 11 parameters, ERA5 forcing 2024-10-01 → 2026-11-14, daily flow scored
from 2024-12-01 at 25G/03H Moinho da Gamitinha (seg 2022, weight 0.7) and 26G/05H Ponte Alvalade
(seg 2015, weight 0.3). Flood-weighted objective per gauge:
0.5 KGE + 0.2 KGE(√Q) + 0.15 KGE(log(Q+1)) + 0.15 (1 − |HFV − 1|), HFV = simulated / measured volume
on days ≥ the measured 90th percentile.

    python scripts/calibration/calibrate_summa_apa.py <scratch> 120 4                       # round 1
    python scripts/calibration/calibrate_summa_apa.py <scratch> 120 4 --peaks --seed <k>     # round 2 (apa2)
    python scripts/calibration/calibrate_summa_apa.py <scratch> 120 4 --peaks --round3 --seed 119  # round 3 (apa3)

| parameters | score | Gamitinha KGE / r / bias / HFV | Alvalade KGE / bias / HFV |
|---|---|---|---|
| GloFAS-calibrated (previous) | — | 0.21 / 0.61 / 1.68 / 1.01 | −3.23 / 4.96 / 2.05 |
| round 2 best | 0.353 | 0.39 / 0.77 / 0.69 / 0.53 | −0.08 / 1.87 / 1.00 |
| **round 3 best (installed)** | 0.356 | 0.39 / 0.78 / 0.69 / 0.53 | −0.06 / 1.86 / 1.00 |

Round 3 widened five ranges that round 2 had hit; no parameter ends at a bound, and the score barely
moved, so the calibration has converged for this model structure. Remaining errors: floods reach about half
their measured volume at Gamitinha, and Alvalade is too wet. The SUMMA min/max columns were widened
where an installed value lies outside them. After installing, re-spin the state:
`.venv/bin/python scripts/spinup_era5.py run/laptop.toml`.

## Round 5 (2026-12-04): low-flow terms — NOT installed

`python scripts/calibration/calibrate_summa_apa.py $PWD/run/calib_apa4 120 6 --round5` (absolute scratch path:
docker refuses relative bind mounts). Score in the script docstring (adds log(Q+0.05), dry-weather volume and
recession terms at Gamitinha; aquiferBaseflowExp ≤ 6). Best (k=105):

| | Gamitinha KGE | HFV | dry-weather mean (obs 0.45) | days at 0 | recession | Alvalade KGE |
|---|---|---|---|---|---|---|
| installed (round 3) | 0.40 | 0.53 | 0.07 | 55 % | −0.51 | −0.06 |
| round 5 best | 0.50 | 0.61 | 0.25 | 43 % | +0.12 | −0.76 |

Not installed: the river still falls to 0 m3/s every summer and within 2–4 weeks of spring floods (measured
Gamitinha 0.2–2 m3/s), autumn storms overshoot more (Nov 2025: measured 5.3, sim 47 vs 35), Alvalade got wetter,
and routingGammaScale went to its upper bound. The search turned the aquifer off (rate 8e-11, scale 41) instead
of using it: this model structure (endorheic dams, bigBuckt aquifer fed by k_soil ~7e-7) cannot hold the measured
baseflow, so the fix is structural (dam/irrigation releases, groundwater recharge), not more parameter search.

## Round 6 (2026-12-04): dam releases — INSTALLED

The dam lakes are endorheic in mizuRoute, so below them the river had no dry-weather flow at all. New:
`hydrology.dam_release_lps_km2` (config) adds a constant release, L/s per km2 of each lake's drainage area, to
every reach below the lake (`engines.dam_release_by_seg`, applied when routed discharge is read). Calibrated with
the round-5 score as a 12th parameter (`--round6`):

| | Gamitinha KGE | HFV | log(Q+0.05) KGE | dry-weather mean (obs 0.45) | days at 0 | recession | Alvalade KGE |
|---|---|---|---|---|---|---|---|
| round 3 (previous) | 0.40 | 0.53 | −1.62 | 0.07 | 55 % | −0.51 | −0.06 |
| **round 6 (installed)** | 0.41 | 0.53 | 0.72 | 0.64 | 0 % | −0.21 | −0.02 |

Release 1.62 L/s/km2: 0.57 m3/s at Gamitinha (Roxo only), 3.1 m3/s at the Alcácer outlet (Roxo, Odivelas+Alvito,
Pego do Altar, Vale do Gaio; 1900 km2). Constant all year: summer flow at Gamitinha is ~0.3 m3/s too high, and
in reality part of the Alvito/Odivelas water goes to irrigation, not the river. Monte da Rocha and Campilhas are
not modelled (not on a model reach). Flood peaks unchanged (still ~half the measured flood volume). State re-spun
on the server 2026-12-04 19:02-19:06 (`scripts/spinup_era5.py server.toml`).
