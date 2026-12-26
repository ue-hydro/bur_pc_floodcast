"""Configuration of the operational (continuously running) flood forecast system."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ForecastSettings(_Model):
    """Which IFS Open Data to pull, at what cost."""

    source: Literal["ecmwf", "aws", "google", "azure"] = "ecmwf"
    resolution: Literal["0p25"] = "0p25"
    # Cycles that are screened. Open Data provides 4 cycles/day; 06/18 only to +144 h.
    cycles: tuple[int, ...] = (0, 6, 12, 18)
    screening_max_lead_h: int = Field(default=120, ge=24, le=360)
    # Ensemble run only after screening triggers: control (0) plus perturbed 1..N-1.
    ensemble_members: int = Field(default=51, ge=1, le=51)
    # Multi-source PRECIPITATION ensemble (Open-Meteo, free): {model id: display name}. None = the
    # built-in lists in precip_ensemble.py (6 ensembles + 9 single-model forecasts); {} = none.
    # Every source is optional: failures are recorded on the site and skipped.
    precip_ensembles: dict[str, str] | None = None
    precip_deterministic: dict[str, str] | None = None
    precip_max_members_per_source: int = Field(default=60, ge=1)
    # Members are ranked by cumulative basin rain over this window (h) to pick lower/median/upper.
    precip_window_h: int = Field(default=72, ge=12, le=240)
    ensemble_max_lead_h: int = Field(default=120, ge=24, le=360)
    # Cycle must be this old (hours) before we consider it complete; ECMWF dissemination
    # of the full ensemble takes roughly 7-9 h after the nominal time.
    max_cycle_age_h: int = Field(default=30, ge=6)
    retries: int = Field(default=3, ge=1, le=10)


class PrecipLevel(_Model):
    """Areal-mean precipitation accumulations (mm) that mark a level."""

    mm_24h: float = Field(gt=0)
    mm_48h: float = Field(gt=0)
    mm_72h: float = Field(gt=0)
    # Any single HRU exceeding this in 24 h also counts (localized convection/orography).
    hru_mm_24h: float = Field(gt=0)


class ScreeningSettings(_Model):
    watch: PrecipLevel
    warning: PrecipLevel


class DischargeThresholds(_Model):
    watch: float = Field(gt=0)
    warning: float = Field(gt=0)
    alert: float = Field(gt=0)
    # True while the numbers are placeholders awaiting a return-period analysis.
    placeholder: bool = True

    @model_validator(mode="after")
    def ordered(self) -> DischargeThresholds:
        if not self.watch < self.warning < self.alert:
            raise ValueError("discharge thresholds must satisfy watch < warning < alert")
        return self


class HydrologySettings(_Model):
    thresholds_m3s: DischargeThresholds
    # Fraction of members that must exceed a threshold to declare that level.
    probability_to_declare: float = Field(default=0.2, gt=0, le=1)
    # Hydraulics runs when this level (or higher) is declared.
    hydraulics_from_level: Literal["watch", "warning", "alert"] = "warning"
    # Run the flow (SUMMA-mizuRoute) and flood (FLUXOS) stages on every forecast, whatever the
    # rain/flow levels: the levels then only grade the warning, they no longer gate the models.
    always_run: bool = False
    spinup_days: int = Field(default=60, ge=7)
    # Replay this many days of stored forcing before every forecast: the coupled build has no
    # mizuRoute restart, so river channels start empty and need ~5 days to fill.
    preroll_days: int = Field(default=5, ge=1, le=14)
    # Reservoirs as mizuRoute lakes (domain mizuroute/topology_lakes.nc from build_reservoirs.py).
    reservoirs: bool = False
    # Dam releases (ecological flow + irrigation return), L/s per km2 of dam catchment, constant in time.
    # The mizuRoute lakes are endorheic (no outflow), so without this the river below a dam has no summer
    # flow at all; added to the dam reach's downstream path when the routed discharge is read.
    dam_release_lps_km2: float = Field(default=0.0, ge=0.0, le=20.0)
    # Dams that fill up and spill (dams.py; needs mizuroute/dams.json and the storage read at SNIRH):
    # "off"; "show" = storage and release cases on the page, forecast flow unchanged; "spill" = the water a
    # full dam cannot hold is also added to the forecast flow at the outlet (and so to the flood maps).
    dams: Literal["off", "show", "spill"] = "off"
    max_state_age_h: int = Field(default=36, ge=6)
    summa_timeout_s: int = Field(default=1800, ge=60)
    parallel_members: int = Field(default=4, ge=1, le=64)


class RemoteHydraulicsSettings(_Model):
    """Flood model run on another machine (an HPC cluster with Slurm), reached over ssh. The loop
    writes the inputs here, submits one job per scenario, waits, fetches the results and builds the
    products. Logins and account names live in the server's own TOML, never in the repository."""
    enabled: bool = False
    ssh: tuple[str, ...] = ()            # full command prefix, e.g. ["ssh", "-i", key, "-o", "BatchMode=yes", "user@host"]
    root: str = ""                       # remote folder holding cycles/, grid/, scenario.sbatch, products.py
    account: str = ""                    # Slurm account charged
    # Slurm partition for the GPU jobs, passed as sbatch -p (overrides scenario.sbatch); "" = the script's.
    # The runs are short (40 min limit), so a dev- partition (4 h limit, short queue) fits.
    partition: str = ""
    grid_dir: str = "fluxos_2m"          # domain folder with the remote grid (dem_info.json, modset.template.json)
    layer: str = "hires_2m"              # results go to cycles/<id>/<layer>/ ([publish] main_model reads them)
    job_prefix: str = "fc2m_"
    forecast_hours: int = Field(default=72, ge=6, le=240)
    # The tide file is written for the local grid's sea edge, moved earlier by the domain's
    # tide_edge_lead_h; the remote grid's edge is next to the gauge, so the lead is taken back out.
    tide_delay_h: float = 0.0
    poll_s: int = Field(default=300, ge=10)              # each job is looked up this often
    # A job that left the queue without results (node failure, cancelled, failed run) is submitted
    # again, at most this many times per scenario and forecast.
    max_submissions: int = Field(default=3, ge=1, le=10)
    # Jobs still queued or running are waited for until the next forecast is due; then they are
    # cancelled, so the cluster is not left computing a forecast that has been replaced.
    timeout_s: int = Field(default=6 * 3600, ge=600)
    build_workers: int = Field(default=3, ge=1, le=8)     # scenarios whose products are built at the same time
    month_cap_gpuh: float = Field(default=90.0, gt=0)     # no submission once this month's use passes it
    keep_cycles: int = Field(default=16, ge=1)            # product folders kept on the remote machine
    # CPU backup: a GPU job still queued after cpu_backup_after_s because EVERY node of its partition
    # is unavailable (drained, down, in maintenance) or the partition is down, or queued for any reason
    # for cpu_backup_queued_s, is cancelled and the scenario runs on one whole CPU node (cpu_script,
    # charged to cpu_account). A running GPU job is never moved.
    cpu_backup: bool = False
    cpu_account: str = ""                                 # Slurm account for the CPU nodes
    cpu_script: str = "scenario_cpu.sbatch"
    cpu_partition: str = ""                               # sbatch -p for the CPU backup (e.g. dev-x86); "" = the script's
    cpu_backup_after_s: int = Field(default=900, ge=0)
    # Also move a GPU job to the CPU when it is still queued after this long for ANY reason
    # (GPUs busy with other users' jobs); 0 = only when the GPU nodes are out of service.
    # 2 h: with 1 h the CPU took most runs and its core-h add up fast.
    cpu_backup_queued_s: int = Field(default=7200, ge=0)
    month_cap_coreh: float = Field(default=30000.0, gt=0)  # no CPU submission once this month's use passes it


class HydraulicsSettings(_Model):
    remote: RemoteHydraulicsSettings = RemoteHydraulicsSettings()
    # Percentile of the ensemble (ranked by peak) driving each FLUXOS scenario.
    # Lower / central / upper bound: the real ensemble member whose peak sits at that percentile.
    scenarios: tuple[str, ...] = ("p10", "p50", "p90")
    # Scenarios that also get the 3-D WebGL animation (heavier to build and to download).
    webgl_scenarios: tuple[str, ...] = ("p10", "p50", "p90")
    # Depth snapshots for the time slider of the flood map, every N hours of simulation.
    snapshot_every_h: int = Field(default=3, ge=1, le=24)
    # Warm-up (h) at the forecast's initial flow before the hydrograph starts, so the main river is
    # already full through the whole domain (no "dry river" filling wave). Output of the warm-up is
    # discarded. The pinned FLUXOS build does not support RESTART, so this is done in-run.
    warmup_hours: float = Field(default=24.0, ge=0, le=48)   # river in equilibrium after ~18 h (Alcácer test)
    # Initial condition of the forecast run. "steady": first run FLUXOS with the forecast's starting
    # flow (and starting sea level) held constant until the water stops changing, then restart every
    # scenario from that state, so the river is full and in balance at the forecast start.
    # "warmup": the older fixed warm-up of warmup_hours inside the same run.
    # NOTE: "steady" needs FLUXOS RESTART, which the validated build profile (scripts/patch_fluxos.py)
    # rejects; keep "warmup" (long in-run warm-up at the starting flow) until that is allowed.
    initial_condition: Literal["steady", "warmup"] = "warmup"
    steady_tolerance_m: float = Field(default=0.005, gt=0)   # max depth change per print step
    steady_min_hours: float = Field(default=3.0, ge=0)
    steady_max_hours: float = Field(default=48.0, gt=1, le=96)
    # FLUXOS scenarios run at the same time (lower / central / upper).
    parallel_scenarios: int = Field(default=3, ge=1, le=8)
    simulated_hours: int = Field(default=72, ge=6, le=240)
    # "forecast_start": simulate from the forecast start to +simulated_hours (same 72 h window as the
    # site, so arrival times are lead times); "peak": a window placed around each scenario's peak.
    window: Literal["forecast_start", "peak"] = "forecast_start"
    timeout_s: int = Field(default=7200, ge=60)
    base_flow_m3s: float = Field(default=0.0, ge=0)
    # Tide / sea level at the Sado mouth (Open-Meteo marine) imposed by FLUXOS as a water-level
    # boundary on the domain's estuary edge ([fluxos] tide_edges in domain.toml). Needs a FLUXOS build
    # with BOUNDARY_CONDITIONS.WATER_LEVEL (FLUXOS_cpp feature/water-level-bc, afb60f4 or later).
    tide_boundary: bool = False
    # Delay of the tide from the mouth to the domain edge (h). Not calibrated: 0 = mouth series as is.
    tide_lag_h: float = Field(default=0.0, ge=0, le=12)
    # Added to the sea level (m) to convert MSL to the DEM datum; 0 if the DEM is in MSL (PT DTM: Cascais).
    tide_offset_m: float = 0.0
    # Ramp the tide boundary in over the first hours of the warm-up: from the lowest bed along the
    # tide edges up to the real sea level. Switching on full sea level next to a dry estuary is a
    # 156-cell dam break that splashed water over the whole domain (frozen puddles on hilltops) or,
    # in the emulated amd64 build, blew up to NaN (2026-11-20).
    tide_ramp_hours: float = Field(default=3.0, ge=0, le=12)
    # Convert the mouth sea level to the level at the town reach with the domain's calibrated
    # high/low-water transfer ([fluxos.tide_transfer] in domain.toml) before using it as the boundary.
    tide_transfer: bool = True
    # Manning bed friction (s m^-1/3) for the regular-mesh FLUXOS; None = key not written (no friction,
    # the FLUXOS default). Needs FLUXOS_cpp e7638ff or later (MANNING_N); CUDA builds refuse it.
    manning_n: float | None = Field(default=None, gt=0, le=1)


class ModelSettings(_Model):
    runtime: Literal["docker", "local"] = "docker"
    # Image tag/reference per model; resolved from the Floodcast installation registry
    # when left empty. Hydrology is ONE model: SUMMA with internally coupled mizuRoute.
    # Coupled SUMMA-mizuRoute (CH-Earth/summa develop built with USE_MIZUROUTE=ON).
    summa_image: str = ""
    fluxos_image: str = ""
    summa_executable: str = "/opt/floodcast/hydrology/bin/summa_sundials_mizuroute.exe"
    fluxos_executable: str = "/opt/floodcast/bin/fluxos"
    docker_platform: str = ""
    # Per-model override of docker_platform (e.g. FLUXOS as a native linux/arm64 image on Apple
    # silicon while the hydrology image stays linux/amd64). Empty = use docker_platform.
    summa_docker_platform: str = ""
    fluxos_docker_platform: str = ""


class WebcamSettings(_Model):
    """A live webcam image shown next to the flood forecast (loaded by the visitor's browser from
    the owner's server; ``refresh_s`` keeps the load on that server small)."""
    url: str
    name: str = ""
    credit: str = ""
    link: str = ""
    logo: str = ""   # owner's logo file in site_assets/logos/ (credit line + footer partners)
    refresh_s: int = Field(default=120, ge=60)
    # where the camera is (map inset next to the image); approx = position estimated, not surveyed
    lat: float | None = None
    lon: float | None = None
    approx: bool = False
    view_deg: float | None = None   # viewing direction (degrees from north), drawn as a short line


class PublishSettings(_Model):
    site_title: str = "Floodcast Alcácer do Sal"
    base_url: str = ""
    output_dir: Path | None = None
    # Optional shell command run (cwd = output_dir) after every successful site build, e.g.
    # "rsync -a --delete ./ user@host:/var/www/floodcast/" or
    # "npx wrangler pages deploy . --project-name floodcast". Empty = serve output_dir yourself.
    post_command: str = ""
    post_command_timeout_s: int = Field(default=1800, ge=10)   # a full-site push can take >5 min
    # Keep this many cycles of history on disk (older cycle folders are pruned, JSON kept).
    # forecasts kept on disk (older ones deleted); 0 = keep everything (manual clean-up)
    keep_cycles: int = Field(default=0, ge=0)
    # Optional Q&A chat (deploy/chat-worker): URL of the chat endpoint, e.g.
    # "https://floodcast-chat.<account>.workers.dev/chat" or "http://localhost:8787/chat".
    # Empty = no chat box on the site.
    chat_endpoint: str = ""
    # Live webcams shown beside the flood forecast (latest page only). Keep private until the owner agrees.
    webcams: list[WebcamSettings] = Field(default_factory=list)
    # Test layers drawn on the site, e.g. ["hires_2m"] (2 m model level at the town gauge, read from
    # cycles/<id>/hires_2m/level.json). Empty = none shown and none of their files published.
    test_layers: list[str] = Field(default_factory=list)
    # Test layers are shown for this many of the newest forecasts only (their files are large).
    test_layer_cycles: int = Field(default=4, ge=0)
    # "hires_2m" = the 2 m model is the forecast shown (level, maps, 3-D, impacts); a forecast without
    # 2 m results falls back to the 20 m model. "" = the 20 m model is shown.
    main_model: str = ""


class OperationalConfig(_Model):
    schema_version: Literal[1] = 1
    domain: Path
    data_root: Path = Path("data")
    poll_interval_minutes: int = Field(default=10, ge=1)
    forecast: ForecastSettings = ForecastSettings()
    screening: ScreeningSettings
    hydrology: HydrologySettings
    hydraulics: HydraulicsSettings = HydraulicsSettings()
    models: ModelSettings = ModelSettings()
    publish: PublishSettings = PublishSettings()

    @classmethod
    def from_file(cls, path: Path | str) -> OperationalConfig:
        path = Path(path).resolve()
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
        raw = dict(raw.get("operational", raw))
        for key in ("domain", "data_root"):
            if key in raw:
                raw[key] = (path.parent / raw[key]).resolve()
        publish = dict(raw.get("publish", {}))
        if publish.get("output_dir"):
            publish["output_dir"] = (path.parent / publish["output_dir"]).resolve()
            raw["publish"] = publish
        return cls.model_validate(raw)
