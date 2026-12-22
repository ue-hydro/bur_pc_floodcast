"""The Models page: complete in every language, and in step with the installed model files."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from floodcast.operational import site_models
from floodcast.operational.site import build_site
from floodcast.operational.site_models_eq import MML

from .make_demo_data import write_demo_operational_dir

DOMAIN = Path(__file__).resolve().parents[3] / "domains" / "alcacer_do_sal"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("models")
    write_demo_operational_dir(tmp / "op")
    build_site(tmp / "op", tmp / "site", site_title="Floodcast Alcácer do Sal")
    return tmp / "site"


def test_page_is_linked_from_every_page(built):
    assert '<a class="j-page" href="models.html">' in (built / "index.html").read_text()
    assert 'href="models.html"' in (built / "about.html").read_text()
    cycle = next((built / "cycles").glob("*/index.html")).read_text()
    assert '<a class="j-page" href="../../models.html">' in cycle


def test_page_is_complete(built):
    page = (built / "models.html").read_text()
    ids = re.findall(r'\bid="([^"]+)"', page)
    assert len(ids) == len(set(ids))
    assert not [a for a in re.findall(r'href="#([^"]+)"', page) if a not in ids]
    counts = {lang: len(re.findall(f'<span lang="{lang}">', page)) for lang in ("pt", "en", "es")}
    assert len(set(counts.values())) == 1 and counts["pt"] > 250
    assert not [k for k in MML if MML[k] not in page]                    # every equation is used
    assert not [k for k in site_models.REFS if page.count(site_models.REFS[k][2]) < 2]  # cited and listed
    assert "uevora.pt/investigar/projetos?id=7232" in page and "poctep.eu" in page and "rnca.fccn.pt/en/deucalion" in page
    assert (built / "assets/models/calibration_daily_flow.csv").is_file()
    data = json.loads(re.search(r'id="caldata">(.*?)</script>', page, re.S).group(1))
    assert len({len(v) for v in data.values()}) == 1


def _summa(name: str, file: str) -> float:
    for line in (DOMAIN / "summa" / file).read_text().splitlines():
        if line.split("|")[0].strip() == name:
            return float(line.split("|")[1].lower().replace("d", "e"))
    raise AssertionError(name)


@pytest.mark.parametrize(("name", "file", "shown"), [
    ("rootingDepth", "localParamInfo.txt", "0.444 m"),
    ("qSurfScale", "localParamInfo.txt", "5.37"),
    ("aquiferScaleFactor", "localParamInfo.txt", "87.2 m"),
    ("aquiferBaseflowExp", "localParamInfo.txt", "5.94"),
    ("aquiferBaseflowRate", "localParamInfo.txt", "5.49 × 10<sup>−8</sup> m/s"),
    ("routingGammaShape", "basinParamInfo.txt", "8.43"),
    ("routingGammaScale", "basinParamInfo.txt", "9 976 s"),
])
def test_installed_parameters_are_the_ones_shown(name, file, shown):
    """A new calibration must also be written on the page."""
    text = Path(site_models.__file__).read_text()
    row = next(ln for ln in text.splitlines() if f"<code>{name}</code>" in ln)
    assert f'"{shown}"' in row
    number = re.sub(r"<sup>−(\d+)</sup>", r"e-\1", shown).replace(" × 10", "").replace(" ", "")
    value = float(re.match(r"[\d.]+(?:e-\d+)?", number).group(0))
    assert value == pytest.approx(_summa(name, file), rel=2e-3)


def test_flood_model_settings_are_the_ones_shown():
    text = Path(site_models.__file__).read_text()
    modset = json.loads((DOMAIN / "fluxos_2m" / "modset.template.json").read_text())
    assert modset["MANNING_N"] == 0.03 and "= 0.03: Manning roughness" in text
    assert modset["OUTPUT"]["PRINT_STEP"] == 900 and "every 15 min" in text
