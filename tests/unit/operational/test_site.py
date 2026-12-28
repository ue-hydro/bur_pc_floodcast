from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import pytest

from floodcast.operational.site import DEPTH_CLASSES, build_site

from .make_demo_data import write_demo_operational_dir

EXTERNAL = re.compile(r'(?:src|href)="(https?://[^"]+)"')
ALLOWED_EXTERNAL = (
    "https://www.ipma.pt",
    "https://www.prociv.gov.pt",
    "https://snirh.apambiente.pt",
    # partner institutions (logo links)
    "https://www.uevora.pt",
    "https://www.med.uevora.pt",
    "https://www.create.uevora.pt",
    "https://github.com/",
)


def _build(tmp_path, **kwargs):
    op = tmp_path / "op"
    op.mkdir(exist_ok=True)
    if kwargs.pop("demo", True):
        write_demo_operational_dir(op, **kwargs)
    out = tmp_path / "site"
    files = build_site(op, out, site_title="Floodcast Alcácer do Sal")
    return out, files


def test_no_data_renders_starting_page(tmp_path):
    out, files = _build(tmp_path, demo=False)
    index = (out / "index.html").read_text()
    assert "O sistema está a iniciar" in index and "The system is starting" in index
    for name in ("history.html", "about.html", "assets/style.css", "assets/app.js"):
        assert (out / name).is_file()
    assert "112" in index and "prociv.gov.pt" in index
    assert out / "index.html" in files


def test_level_none(tmp_path):
    out, _ = _build(tmp_path, level="none", hydrology=False, hydraulics=False)
    index = (out / "index.html").read_text()
    assert "lvl-none" in index and "Sem alerta" in index
    assert "Neste momento a previsão não indica cheias" in index
    assert 'id="map"' not in index
    assert 'id="hydrology"' not in index
    assert "não foi necessária a simulação hidráulica" in index.lower()


def test_warning_with_hydrology_and_hydraulics(tmp_path):
    out, _ = _build(tmp_path, level="warning")
    index = (out / "index.html").read_text()
    assert "lvl-warning" in index and "Aviso" in index
    assert 'id="hydrology"' in index and "<polygon" in index and "polyline" in index
    assert 'id="precip"' in index
    assert 'id="map"' in index and 'id="map-data"' in index
    mapdata = json.loads(re.search(r'id="map-data">(.*?)</script>', index, re.S).group(1))
    scenario = mapdata["scenarios"][0]
    assert scenario["id"] == "p90" and scenario["west"] < scenario["east"]
    image = out / scenario["image"]
    assert image.is_file() and image.read_bytes().startswith(b"\x89PNG")
    for _low, _high, colour in DEPTH_CLASSES:
        assert colour in index
    assert "Probabilidade de exceder" in index
    assert (out / "api" / "latest.json").is_file()
    assert (out / "api" / "cycles").is_dir()


def test_failed_cycle_is_unknown_not_safe(tmp_path):
    out, _ = _build(tmp_path, failed=True)
    index = (out / "index.html").read_text()
    assert "lvl-unknown" in index and "Sem dados fiáveis" in index
    assert "Não assuma que não há risco" in index
    assert "IFS acquisition: 3 members incomplete" in index
    assert "lvl-none" not in index.split("<main")[1].split("</main>")[0].split("Etapas")[0]


def test_required_content_and_privacy(tmp_path):
    out, _ = _build(tmp_path, level="warning")
    for page in ("index.html", "history.html", "about.html"):
        text = (out / page).read_text()
        assert "não é um serviço oficial de avisos" in text.lower()
        assert "not an official warning service" in text.lower()
        assert "112" in text
        assert "ECMWF" in text and "CC-BY-4.0" in text
        assert "SUMMA" in text and "mizuRoute" in text and "FLUXOS" in text
        assert 'data-updated=' in text and 'id="stale"' in text
        assert 'lang="pt"' in text and 'lang="en"' in text
        assert "<iframe" not in text and "analytics" not in text.lower()
        for url in EXTERNAL.findall(text):
            assert url.startswith(ALLOWED_EXTERNAL), url
    index = (out / "index.html").read_text()
    assert "ainda não está calibrado" in index
    assert "uncalibrated" not in index  # human text, not a raw flag
    for asset in ("style.css", "app.js"):
        text = (out / "assets" / asset).read_text()
        assert "document.cookie" not in text
        assert "fonts.googleapis" not in text and "@import" not in text


def test_calibrated_hides_uncalibrated_notice(tmp_path):
    out, _ = _build(tmp_path, level="none", hydrology=False, hydraulics=False, uncalibrated=False)
    assert "ainda não está calibrado" not in (out / "index.html").read_text()


def test_staleness_attribute_carries_update_time(tmp_path):
    old = datetime.now(UTC) - timedelta(hours=30)
    out, _ = _build(tmp_path, level="none", hydrology=False, hydraulics=False, updated_at=old)
    index = (out / "index.html").read_text()
    assert f'data-updated="{old.strftime("%Y-%m-%dT%H:%M:%SZ")}"' in index
    assert "mais de 18 horas" in index and "more than 18 hours" in index


def test_history_and_cycle_pages(tmp_path):
    out, _ = _build(tmp_path, level="warning", previous_cycles=2)
    history = (out / "history.html").read_text()
    assert history.count("<tr>") == 1 + 3  # header + 3 cycles
    older = out / "cycles" / "2026111712" / "index.html"
    assert older.is_file()
    text = older.read_text()
    assert "../../assets/style.css" in text and "Está a ver um ciclo anterior" in text
    assert 'href="cycles/2026111712/index.html"' in history


def test_single_language_has_no_toggle(tmp_path):
    op = tmp_path / "op"
    write_demo_operational_dir(op, level="none", hydrology=False, hydraulics=False)
    out = tmp_path / "site"
    build_site(op, out, languages=("en",))
    index = (out / "index.html").read_text()
    assert "langtoggle" not in index.split("<main")[0].split("<body")[1]
    assert 'lang="pt"' not in index.split("<main")[1]
    assert "No alert" in index


def test_atomic_replacement_and_no_leftovers(tmp_path):
    op = tmp_path / "op"
    write_demo_operational_dir(op, level="none", hydrology=False, hydraulics=False)
    out = tmp_path / "site"
    out.mkdir()
    (out / "stale.txt").write_text("old")
    build_site(op, out)
    assert not (out / "stale.txt").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []
    with pytest.raises(ValueError):
        build_site(op, tmp_path / "bad", languages=("fr",))
    assert not (tmp_path / "bad").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_html_escapes_untrusted_text(tmp_path):
    op = tmp_path / "op"
    write_demo_operational_dir(op, level="none", hydrology=False, hydraulics=False)
    latest = json.loads((op / "latest.json").read_text())
    latest["message"] = "<script>alert(1)</script>"
    (op / "latest.json").write_text(json.dumps(latest))
    status_path = op / latest["path"]
    status = json.loads(status_path.read_text())
    status["message"] = "<script>alert(1)</script>"
    status_path.write_text(json.dumps(status))
    out = tmp_path / "site"
    build_site(op, out)
    assert "<script>alert(1)</script>" not in (out / "index.html").read_text()


def test_hires_2m_test_layer_is_off_unless_enabled(tmp_path):
    """The 2 m test level is drawn and published only with test_layers=["hires_2m"]."""
    op = tmp_path / "op"
    op.mkdir()
    write_demo_operational_dir(op)
    cdir = sorted(p for p in (op / "cycles").iterdir() if p.is_dir())[-1]
    t0 = datetime(2026, 12, 6, 18, tzinfo=UTC)
    times = [(t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(-12, 24)]
    wave = [round(0.1 * ((i % 12) - 6), 2) for i in range(len(times))]
    (cdir / "gauge_level.json").write_text(json.dumps({
        "gauge": {"name": "Alcácer do Sal", "code": "23F/01H"},
        "predicted": {"times_utc": times[12:], "p10": wave[12:], "p50": wave[12:], "p90": wave[12:]},
        "observed": {"times_utc": times[:16], "level_m": wave[:16], "fetched_utc": times[16]},
    }))
    (cdir / "hires_2m").mkdir()
    (cdir / "hires_2m" / "level.json").write_text(json.dumps({
        "layer": "hires_2m", "forecast_hours": 23, "tide_delay_h": 1.0,
        "times_utc": times, "p10": wave, "p50": [v + 0.05 for v in wave], "p90": wave}))

    off = tmp_path / "off"
    files = build_site(op, off)
    assert "hr2note" not in (off / "index.html").read_text(encoding="utf-8")
    assert not [f for f in files if "hires_2m" in f.parts]

    on = tmp_path / "on"
    files = build_site(op, on, test_layers=["hires_2m"])
    html = (on / "index.html").read_text(encoding="utf-8")
    assert html.count('class="hr2 ') == 3 and "hr2note" in html and "+0.05" in html
    assert [f for f in files if "hires_2m" in f.parts]


def test_test_layer_only_on_newest_cycles(tmp_path):
    op = tmp_path / "op"
    op.mkdir()
    write_demo_operational_dir(op)
    cycles = sorted(p for p in (op / "cycles").iterdir() if p.is_dir())
    for c in cycles:
        (c / "hires_2m").mkdir()
        (c / "hires_2m" / "level.json").write_text("{}")
    files = build_site(op, tmp_path / "site", test_layers=["hires_2m"], test_layer_cycles=1)
    with_layer = {f.parts[f.parts.index("hires_2m") - 1] for f in files if "hires_2m" in f.parts}
    assert with_layer == {cycles[-1].name}


def test_main_model_2m_replaces_the_20m_level(tmp_path):
    """main_model="hires_2m": the 2 m level is the forecast line (no test line, no TEST tag); a
    forecast without 2 m maps keeps the 20 m maps and says so."""
    from floodcast.operational.site import _load_cycle

    op = tmp_path / "op"
    cdir = op / "cycles" / "2026010100"
    (cdir / "hydraulics" / "p50").mkdir(parents=True)
    (cdir / "hydraulics" / "p50" / "summary.json").write_text(json.dumps({"scenario": "p50", "max_depth_m": 1.0}))
    hours = [f"2026-01-01T{h:02d}:00:00Z" for h in range(24)]
    (cdir / "gauge_level.json").write_text(json.dumps({
        "gauge": {"code": "23F/01H", "name": "Alcácer do Sal"},
        "predicted": {"times_utc": hours, "p10": [0.1] * 24, "p50": [0.2] * 24, "p90": [0.3] * 24}}))
    (cdir / "hires_2m").mkdir()
    (cdir / "hires_2m" / "level.json").write_text(json.dumps({
        "forecast_start_utc": hours[6], "forecast_hours": 17, "tide_delay_h": 1.0,
        "times_utc": hours, "p10": [1.1] * 24, "p50": [1.2] * 24, "p90": [1.3] * 24}))
    d = _load_cycle(op, "cycles/2026010100", ("hires_2m",), "hires_2m")
    assert d["_main_missing"] and d["gauge"]["predicted"]["p50"][0] == 0.2      # no 2 m maps: 20 m kept
    (cdir / "hires_2m" / "p50").mkdir()
    (cdir / "hires_2m" / "p50" / "summary.json").write_text(json.dumps({"scenario": "p50", "max_depth_m": 2.0}))
    d = _load_cycle(op, "cycles/2026010100", ("hires_2m",), "hires_2m")
    assert d["_sub"] == "hires_2m" and d["scenarios"][0]["max_depth_m"] == 2.0
    assert d["gauge"]["predicted"]["times_utc"][0] == hours[6] and set(d["gauge"]["predicted"]["p50"]) == {1.2}
    assert d["hires_2m"] is None and d["model_20m"]["scenarios"][0]["max_depth_m"] == 1.0
    assert "_sub" not in _load_cycle(op, "cycles/2026010100", ("hires_2m",), "")


def test_no_depth_map_beside_the_3d_view():
    """With a 3-D view the page has no flood depth map, but keeps the layer buttons' legends and the details."""
    from floodcast.operational import site
    i18n = site._I18n(("pt", "en"))
    b = {"west": -8.6, "south": 38.3, "east": -8.4, "north": 38.4}
    sc = {"scenario": "p50", "bounds_wgs84": b, "layers": {"hazard": "hazard.png"}, "frames": [], "webgl": "webgl/index.html"}
    parts: dict = {}
    html = site._hydraulics_block(i18n, [sc], {}, "", "x", ctl_out=[], parts=parts)
    assert 'id="map"' in html                      # still there for a forecast without a 3-D view
    assert "ly-hazard" in parts["legends"] and "<details" in parts["tech"] and 'id="map"' not in "".join(parts.values())


def test_3d_view_controls_are_open():
    """Every control of the 3-D view is visible from the start; only phones have the icon that folds them."""
    import re
    from pathlib import Path

    from floodcast.operational import site
    i18n = site._I18n(("pt", "en"))
    html = site._animation_block(i18n, [{"scenario": "p50", "webgl": "webgl/index.html"}], "", "x")
    assert '<div class="viewctl">' in html and 'aria-expanded="true"' in html
    for k in ("suntoggle", "raintoggle", 'data-id="btn-water"', 'data-id="btn-sat"', 'data-id="cam-top"', 'data-id="cam-drop"'):
        assert k in html
    css = (Path(site.__file__).parent / "site_assets/style.css").read_text()
    assert re.search(r"\.viewctl \.vc-toggle\{display:none", css)
