"""The "Models" page (models.html): equations, grids, data, calibration and funding, in PT, ES and EN.

Static text: it describes the INSTALLED set-up, so a change of model version, parameters, grid or
calibration must be repeated here (and in SETUP_DATE). Sources of every number:

* hydrology   domains/alcacer_do_sal/summa, mizuroute; scripts/calibration/README.md
* flood model domains/alcacer_do_sal/fluxos_2m, fluxos; FLUXOS_cpp src/fluxos/solver_core.h
* tide        domains/alcacer_do_sal/domain.toml [fluxos.tide_transfer]
* 3-D view    tools/build_realistic.py (scene meta.json: building/tree counts, heights), fluxos_web/realistic.js
* limits      server configuration ([operational.screening], thresholds_m3s), impacts.py, hydraulics.py

Equations: tools/build_models_eq.py (LaTeX) -> site_models_eq.py (MathML, drawn by the browser).
Calibration chart: site_assets/models/calibration_daily_flow.csv.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path

from .site_models_eq import MML

CSV_FILE = Path(__file__).resolve().parent / "site_assets" / "models" / "calibration_daily_flow.csv"
SETUP_DATE = "2026-12-26"

TITLE = {"pt": "Os modelos em detalhe", "en": "The models in detail", "es": "Los modelos en detalle"}

SUMMA_SRC = "https://github.com/CH-Earth/summa/tree/8d15bc366b3b91c7194e5bdd5514701585f1bb7b"
MIZU_SRC = "https://github.com/ESCOMP/mizuRoute/tree/28514dea3fd28a2f820c7ecaa9014f820c1bb220"
FLUXOS_SRC = "https://github.com/ue-hydro/FLUXOS_cpp"
FLUXOS_CORE = "https://github.com/ue-hydro/FLUXOS_cpp/blob/version_2_dev/src/fluxos/solver_core.h"
REPO = "https://github.com/ue-hydro/bur_pc_floodcast"
CALIB_SRC = REPO + "/tree/operational-alcacer/scripts/calibration"
BURPC_UE = "https://www.uevora.pt/investigar/projetos?id=7232"
POCTEP = "https://www.poctep.eu/"
DEUCALION = "https://rnca.fccn.pt/en/deucalion/"
DEUCALION_DOC = "https://docs.deucalion.acnca.pt/deucalion/"
EUROHPC = "https://www.eurohpc-ju.europa.eu/supercomputers/our-supercomputers_en"

_DOI = "https://doi.org/"
# key: (text in the page, full reference, link)
REFS = {
    "clark15a": ("Clark et al., 2015a", "Clark, M. P., Nijssen, B., Lundquist, J. D., et al. (2015a). A unified approach for process-based hydrologic modeling: 1. Modeling concept. <i>Water Resources Research</i>, 51, 2498–2514.", _DOI + "10.1002/2015WR017198"),
    "clark15b": ("Clark et al., 2015b", "Clark, M. P., Nijssen, B., Lundquist, J. D., et al. (2015b). A unified approach for process-based hydrologic modeling: 2. Model implementation and case studies. <i>Water Resources Research</i>, 51, 2515–2542.", _DOI + "10.1002/2015WR017200"),
    "clark21": ("Clark et al., 2021", "Clark, M. P., Zolfaghari, R., Green, K. R., et al. (2021). The numerical implementation of land models: Problem formulation and laugh tests. <i>Journal of Hydrometeorology</i>.", _DOI + "10.1175/JHM-D-20-0175.1"),
    "celia90": ("Celia et al., 1990", "Celia, M. A., Bouloutas, E. T., Zarba, R. L. (1990). A general mass-conservative numerical solution for the unsaturated flow equation. <i>Water Resources Research</i>, 26, 1483–1496.", _DOI + "10.1029/WR026i007p01483"),
    "vg80": ("van Genuchten, 1980", "van Genuchten, M. Th. (1980). A closed-form equation for predicting the hydraulic conductivity of unsaturated soils. <i>Soil Science Society of America Journal</i>, 44, 892–898.", _DOI + "10.2136/sssaj1980.03615995004400050002x"),
    "schaap01": ("Schaap et al., 2001", "Schaap, M. G., Leij, F. J., van Genuchten, M. Th. (2001). ROSETTA: a computer program for estimating soil hydraulic parameters with hierarchical pedotransfer functions. <i>Journal of Hydrology</i>, 251, 163–176.", _DOI + "10.1016/S0022-1694(01)00466-8"),
    "green11": ("Green &amp; Ampt, 1911", "Green, W. H., Ampt, G. A. (1911). Studies on soil physics. <i>The Journal of Agricultural Science</i>, 4, 1–24.", _DOI + "10.1017/S0021859600001441"),
    "ball87": ("Ball et al., 1987", "Ball, J. T., Woodrow, I. E., Berry, J. A. (1987). A model predicting stomatal conductance and its contribution to the control of photosynthesis under different environmental conditions. <i>Progress in Photosynthesis Research</i>, 221–224.", _DOI + "10.1007/978-94-017-0519-6_48"),
    "louis79": ("Louis, 1979", "Louis, J.-F. (1979). A parametric model of vertical eddy fluxes in the atmosphere. <i>Boundary-Layer Meteorology</i>, 17, 187–202.", _DOI + "10.1007/BF00117978"),
    "raupach94": ("Raupach, 1994", "Raupach, M. R. (1994). Simplified expressions for vegetation roughness length and zero-plane displacement as functions of canopy height and area index. <i>Boundary-Layer Meteorology</i>, 71, 211–216.", _DOI + "10.1007/BF00709229"),
    "mizu16": ("Mizukami et al., 2016", "Mizukami, N., Clark, M. P., Sampson, K., et al. (2016). mizuRoute version 1: a river network routing tool for a continental domain water resources applications. <i>Geoscientific Model Development</i>, 9, 2223–2238.", _DOI + "10.5194/gmd-9-2223-2016"),
    "mizu21": ("Mizukami et al., 2021", "Mizukami, N., Clark, M. P., Gharari, S., et al. (2021). A vector-based river routing model for Earth System Models: Parallelization and global applications. <i>Journal of Advances in Modeling Earth Systems</i>, 13.", _DOI + "10.1029/2020MS002434"),
    "gharari24": ("Gharari et al., 2024", "Gharari, S., Vanderkelen, I., Tefs, A., et al. (2024). A flexible framework for simulating the water balance of lakes and reservoirs from local to global scales: mizuRoute-Lake. <i>Water Resources Research</i>, 60.", _DOI + "10.1029/2022WR032400"),
    "cortes23": ("Cortés-Salazar et al., 2023", "Cortés-Salazar, N., Vásquez, N., Mizukami, N., et al. (2023). To what extent does river routing matter in hydrological modeling? <i>Hydrology and Earth System Sciences</i>, 27, 3505–3524.", _DOI + "10.5194/hess-27-3505-2023"),
    "tolson07": ("Tolson &amp; Shoemaker, 2007", "Tolson, B. A., Shoemaker, C. A. (2007). Dynamically dimensioned search algorithm for computationally efficient watershed model calibration. <i>Water Resources Research</i>, 43.", _DOI + "10.1029/2005WR004723"),
    "gupta09": ("Gupta et al., 2009", "Gupta, H. V., Kling, H., Yilmaz, K. K., Martinez, G. F. (2009). Decomposition of the mean squared error and NSE performance criteria: Implications for improving hydrological modelling. <i>Journal of Hydrology</i>, 377, 80–91.", _DOI + "10.1016/j.jhydrol.2009.08.003"),
    "costa16a": ("Costa et al., 2016a", "Costa, D., Burlando, P., Liong, S.-Y. (2016a). Coupling spatially distributed river and groundwater transport models to investigate contaminant dynamics at river corridor scales. <i>Environmental Modelling &amp; Software</i>, 86, 91–110.", _DOI + "10.1016/j.envsoft.2016.09.009"),
    "costa16b": ("Costa et al., 2016b", "Costa, D., Burlando, P., Priadi, C., Liong, S.-Y. (2016b). The nitrogen cycle in highly urbanized tropical regions and the effect of river–aquifer interactions: The case of Jakarta and the Ciliwung River. <i>Journal of Contaminant Hydrology</i>, 192, 87–100.", _DOI + "10.1016/j.jconhyd.2016.06.004"),
    "costa20": ("Costa et al., 2020", "Costa, D., Shook, K., Spence, C., et al. (2020). Predicting variable contributing areas, hydrological connectivity, and solute transport pathways for a Canadian Prairie basin. <i>Water Resources Research</i>, 56, e2020WR027984.", _DOI + "10.1029/2020WR027984"),
    "roe81": ("Roe, 1981", "Roe, P. L. (1981). Approximate Riemann solvers, parameter vectors, and difference schemes. <i>Journal of Computational Physics</i>, 43, 357–372.", _DOI + "10.1016/0021-9991(81)90128-5"),
    "audusse04": ("Audusse et al., 2004", "Audusse, E., Bouchut, F., Bristeau, M.-O., Klein, R., Perthame, B. (2004). A fast and stable well-balanced scheme with hydrostatic reconstruction for shallow water flows. <i>SIAM Journal on Scientific Computing</i>, 25, 2050–2065.", _DOI + "10.1137/S1064827503431090"),
    "kurganov07": ("Kurganov &amp; Petrova, 2007", "Kurganov, A., Petrova, G. (2007). A second-order well-balanced positivity preserving central-upwind scheme for the Saint-Venant system. <i>Communications in Mathematical Sciences</i>, 5, 133–160.", _DOI + "10.4310/CMS.2007.v5.n1.a6"),
    "era5": ("Hersbach et al., 2020", "Hersbach, H., Bell, B., Berrisford, P., et al. (2020). The ERA5 global reanalysis. <i>Quarterly Journal of the Royal Meteorological Society</i>, 146, 1999–2049.", _DOI + "10.1002/qj.3803"),
    "glofas": ("Harrigan et al., 2020", "Harrigan, S., Zsoter, E., Alfieri, L., et al. (2020). GloFAS-ERA5 operational global river discharge reanalysis 1979–present. <i>Earth System Science Data</i>, 12, 2043–2060.", _DOI + "10.5194/essd-12-2043-2020"),
    "soilgrids": ("Poggio et al., 2021", "Poggio, L., de Sousa, L. M., Batjes, N. H., et al. (2021). SoilGrids 2.0: producing soil information for the globe with quantified spatial uncertainty. <i>SOIL</i>, 7, 217–240.", _DOI + "10.5194/soil-7-217-2021"),
    "glo30": ("Copernicus GLO-30", "European Space Agency. Copernicus Global Digital Elevation Model GLO-30.", _DOI + "10.5270/ESA-c5d3d65"),
    "worldcover": ("ESA WorldCover 2021", "Zanaga, D., et al. (2022). ESA WorldCover 10 m 2021 v200. Zenodo.", _DOI + "10.5281/zenodo.7254221"),
    "aidr17": ("AIDR, 2017", "Australian Institute for Disaster Resilience (2017). Australian Disaster Resilience Guideline 7-3: Flood hazard.", "https://knowledge.aidr.org.au/media/3518/adr-guideline-7-3.pdf"),
}
REF_ORDER = sorted(REFS, key=lambda k: REFS[k][1].lower())


def _a(url: str, text: str) -> str:
    return f'<a href="{url}">{text}</a>'


def _r(*keys: str) -> str:
    return "; ".join(_a(REFS[k][2], REFS[k][0]) for k in keys)


def _v(sym: str, sub: str = "") -> str:
    return f"<i>{sym}</i>" + (f"<sub>{sub}</sub>" if sub else "")


def _n(txt: str) -> tuple[str, str, str]:
    """Numbers with a space every three digits (PT, ES), a comma in English."""
    en = re.sub(r"(?<=\d) (?=\d{3})", ",", txt)
    nb = re.sub(r"(?<=\d) (?=\d{3})", "\u202f", txt)
    return nb, en, nb


class _B:
    """Small HTML builder; every text is given once per language."""

    def __init__(self, langs) -> None:
        self.langs = tuple(langs)
        self.out: list[str] = []
        self.toc: list[tuple[str, str]] = []

    def t(self, pt: str, en: str, es: str) -> str:
        if pt == en == es:
            return pt
        d = {"pt": pt, "en": en, "es": es}
        return "".join(f'<span lang="{lang}">{d[lang]}</span>' for lang in self.langs)

    def plain(self, pt: str, en: str, es: str) -> str:
        """For attributes, where no element can be used: the languages side by side."""
        d = {"pt": pt, "en": en, "es": es}
        return " / ".join(dict.fromkeys(d[lang] for lang in self.langs))

    def cell(self, c) -> str:
        return self.t(*c) if isinstance(c, tuple) else str(c)

    def add(self, html: str) -> None:
        self.out.append(html)

    def open(self, sid: str, short: tuple, title: tuple) -> None:
        self.toc.append((sid, self.t(*short)))
        n = len(self.toc)
        self.add(f'<section class="card mdl" id="{sid}"><h2><span class="num">{n}</span>{self.t(*title)}</h2>')

    def close(self) -> None:
        self.add("</section>")

    def h(self, *txt: str) -> None:
        self.add(f"<h3>{self.t(*txt)}</h3>")

    def p(self, *txt: str) -> None:
        self.add(f"<p>{self.t(*txt)}</p>")

    def eq(self, *keys: str) -> None:
        self.add('<div class="eq">' + "".join(MML[k] for k in keys) + "</div>")

    def where(self, *txt: str) -> None:
        self.add(f'<p class="where">{self.t(*txt)}</p>')

    def ul(self, *items: tuple) -> None:
        self.add("<ul>" + "".join(f"<li>{self.t(*i)}</li>" for i in items) + "</ul>")

    def table(self, head, rows, cls: str = "") -> None:
        th = "".join(f'<th scope="col">{self.cell(c)}</th>' for c in head)
        tr = "".join("<tr>" + "".join(f"<td>{self.cell(c)}</td>" for c in r) + "</tr>" for r in rows)
        self.add(f'<div class="tablewrap" tabindex="0"><table class="mdltbl {cls}"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>')

    def details(self, title: tuple, body) -> None:
        self.add(f'<details class="tech"><summary>{self.t(*title)}</summary>')
        body()
        self.add("</details>")


# ------------------------------------------------------------------ calibration chart


def _series() -> dict:
    cols: dict[str, list] = {"d": [], "go": [], "gs": [], "ao": [], "as": []}
    with CSV_FILE.open(newline="", encoding="utf-8") as fh:
        rows = csv.reader(fh)
        next(rows)
        for d, *v in rows:
            cols["d"].append(d)
            for k, x in zip(("go", "gs", "ao", "as"), v, strict=True):
                cols[k].append(float(x) if x else None)
    return cols


def _path(vals: list, x, y) -> str:
    out, pen = [], False
    for i, v in enumerate(vals):
        if v is None:
            pen = False
            continue
        out.append(f"{'L' if pen else 'M'}{x(i):.1f} {y(v):.1f}")
        pen = True
    return "".join(out)


def _chart(b: _B, s: dict, ok: str, sk: str, ymax: float, ticks: tuple, title: tuple) -> str:
    """Measured and modelled daily flow of one gauge: static SVG, read out by the script of the page."""
    W, H, L, R, T, B = 960, 250, 46, 14, 14, 26
    n = len(s["d"])
    if max(v for k in (ok, sk) for v in s[k] if v is not None) > ymax:
        raise ValueError(f"calibration chart: a peak is above the axis ({ymax:g})")
    x = lambda i: L + (W - L - R) * i / (n - 1)  # noqa: E731
    y = lambda v: T + (H - T - B) * (1 - v / ymax)  # noqa: E731
    g = "".join(f'<line class="gridl" x1="{L}" x2="{W - R}" y1="{y(k):.1f}" y2="{y(k):.1f}"/>'
                f'<text x="{L - 7}" y="{y(k) + 4:.1f}" text-anchor="end">{k:g}</text>' for k in ticks)
    for i, d in enumerate(s["d"]):
        day = date.fromisoformat(d)
        if day.day == 1 and day.month in (1, 4, 7, 10):
            g += (f'<line class="tick" x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{H - B}" y2="{H - B + 5}"/>'
                  f'<text x="{x(i):.1f}" y="{H - 6}" text-anchor="middle">{day.month:02d}/{day.year}</text>')
    label = b.plain(*title)
    return (f'<figure class="calfig"><figcaption>{b.t(*title)}</figcaption><div class="calplot" tabindex="0" data-o="{ok}" data-s="{sk}" data-ymax="{ymax:g}">'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{label}">{g}'
            f'<path class="c-sim" d="{_path(s[sk], x, y)}"/><path class="c-obs" d="{_path(s[ok], x, y)}"/>'
            f'<line class="c-x" x1="0" x2="0" y1="{T}" y2="{H - B}" hidden/></svg><div class="c-tip" hidden></div></div></figure>')


# Crosshair of the calibration charts: pointer or arrow keys, one readout with both series.
_SCRIPT = """<script>(function(){
var el=document.getElementById("caldata");if(!el)return;var S=JSON.parse(el.textContent),n=S.d.length;
var W=960,L=46,R=14,NS="http://www.w3.org/2000/svg";
var TX={pt:["medido","modelo","sem medição"],en:["measured","model","no measurement"],es:["medido","modelo","sin medición"]};
document.querySelectorAll(".calplot").forEach(function(p){
 var svg=p.querySelector("svg"),ln=p.querySelector(".c-x"),tip=p.querySelector(".c-tip"),o=S[p.dataset.o],m=S[p.dataset.s],cur=-1;
 function show(i){cur=Math.max(0,Math.min(n-1,i));var x=L+(W-L-R)*cur/(n-1),r=svg.getBoundingClientRect(),k=r.width/W;
  var t=TX[document.documentElement.getAttribute("data-lang")]||TX.en;
  ln.setAttribute("x1",x);ln.setAttribute("x2",x);ln.removeAttribute("hidden");
  tip.textContent="";var h=document.createElement("div");h.className="c-d";h.textContent=S.d[cur];tip.appendChild(h);
  [["obs",o[cur],t[0]],["sim",m[cur],t[1]]].forEach(function(q){var d=document.createElement("div"),i=document.createElement("i"),b=document.createElement("b");
   i.className="k-"+q[0];b.textContent=q[1]==null?"–":q[1].toFixed(1)+" m³/s";d.appendChild(i);d.appendChild(b);d.appendChild(document.createTextNode(" "+(q[1]==null?t[2]:q[2])));tip.appendChild(d)});
  tip.hidden=false;var px=x*k;tip.style.left=(px+tip.offsetWidth+16>r.width?px-tip.offsetWidth-10:px+10)+"px"}
 function hide(){ln.setAttribute("hidden","");tip.hidden=true}
 svg.addEventListener("pointermove",function(e){var r=svg.getBoundingClientRect();show(Math.round(((e.clientX-r.left)*W/r.width-L)/(W-L-R)*(n-1)))});
 svg.addEventListener("pointerleave",hide);p.addEventListener("blur",hide);
 p.addEventListener("keydown",function(e){var s={ArrowLeft:-1,ArrowRight:1,PageUp:-30,PageDown:30}[e.key];if(!s)return;e.preventDefault();show(cur<0?0:cur+s)});
});})();</script>"""


# ------------------------------------------------------------------ sections


def _overview(b: _B) -> None:
    b.open("chain", ("Cadeia", "Chain", "Cadena"), ("Os modelos, da chuva às ruas", "The models, from rain to streets", "Los modelos, de la lluvia a las calles"))
    b.p("Quatro vezes por dia (00, 06, 12 e 18 UTC) cada passo entrega o seu resultado ao seguinte. Os três cenários (inferior, central e superior) percorrem a cadeia toda.",
        "Four times a day (00, 06, 12 and 18 UTC) each step hands its result to the next. The three scenarios (lower, central and upper) go through the whole chain.",
        "Cuatro veces al día (00, 06, 12 y 18 UTC) cada paso entrega su resultado al siguiente. Los tres escenarios (inferior, central y superior) recorren toda la cadena.")
    b.table(
        [("Passo", "Step", "Paso"), ("Modelo", "Model", "Modelo"), ("Resolução no espaço", "Resolution in space", "Resolución en el espacio"),
         ("Passo de tempo", "Time step", "Paso de tiempo"), ("Período", "Period", "Período"), ("Comparado com", "Compared with", "Comparado con")],
        [
            [("Chuva", "Rain", "Lluvia"),
             ("16 produtos de previsão, até 261 previsões", "16 forecast products, up to 261 forecasts", "16 productos de previsión, hasta 261 previsiones"),
             ("grelhas de 7 a 55 km, passadas para 29 sub-bacias", "7 to 55 km grids, mapped to 29 sub-basins", "mallas de 7 a 55 km, pasadas a 29 subcuencas"),
             "1 h", ("5 dias", "5 days", "5 días"), "–"],
            [("Solo, vegetação e escoamento", "Soil, vegetation and runoff", "Suelo, vegetación y escorrentía"), "SUMMA",
             ("29 sub-bacias, 6 056 km², 8 camadas de solo", "29 sub-basins, 6,056 km², 8 soil layers", "29 subcuencas, 6 056 km², 8 capas de suelo"),
             "1 h", ("5 dias antes + 5 de previsão", "5 days before + 5 of forecast", "5 días antes + 5 de previsión"),
             ("caudal diário em 2 estações", "daily flow at 2 gauges", "caudal diario en 2 estaciones")],
            [("Rede de rios", "River network", "Red de ríos"), "mizuRoute 3.1.1",
             ("29 troços, 413 km, 20 pontos de cálculo por troço", "29 reaches, 413 km, 20 computing points per reach", "29 tramos, 413 km, 20 puntos de cálculo por tramo"),
             "1 h", ("igual", "same", "igual"), ("igual", "same", "igual")],
            [("Maré", "Tide", "Marea"), ("Nível do mar na foz, convertido para Alcácer", "Sea level at the mouth, converted to Alcácer", "Nivel del mar en la boca, convertido a Alcácer"),
             ("1 ponto", "1 point", "1 punto"), "15 min", ("5 dias", "5 days", "5 días"),
             ("nível na estação da cidade", "level at the town gauge", "nivel en la estación de la ciudad")],
            [("Inundação, principal", "Flooding, main", "Inundación, principal"), "FLUXOS 2 m",
             ("2015 × 2015 células de 2 m (4 × 4 km)", "2015 × 2015 cells of 2 m (4 × 4 km)", "2015 × 2015 celdas de 2 m (4 × 4 km)"),
             ("variável, frações de segundo", "variable, fractions of a second", "variable, fracciones de segundo"),
             ("24 h de arranque + 72 h", "24 h warm-up + 72 h", "24 h de arranque + 72 h"),
             ("nível na estação da cidade", "level at the town gauge", "nivel en la estación de la ciudad")],
            [("Inundação, reserva", "Flooding, backup", "Inundación, reserva"), "FLUXOS 20 m",
             ("300 × 300 células de 20 m (6 × 6 km)", "300 × 300 cells of 20 m (6 × 6 km)", "300 × 300 celdas de 20 m (6 × 6 km)"),
             ("variável", "variable", "variable"), ("24 h de arranque + 120 h", "24 h warm-up + 120 h", "24 h de arranque + 120 h"),
             ("nível na estação da cidade", "level at the town gauge", "nivel en la estación de la ciudad")],
        ])
    b.p("O modelo de 20 m é usado quando não há resultados do de 2 m. A página da previsão diz sempre qual está a ser mostrado.",
        "The 20 m model is used when there are no 2 m results. The forecast page always says which one is shown.",
        "El modelo de 20 m se usa cuando no hay resultados del de 2 m. La página de la previsión siempre indica cuál se muestra.")
    b.close()


def _rain(b: _B, prefix: str) -> None:
    b.open("m-rain", ("Chuva", "Rain", "Lluvia"), ("Chuva: de 261 previsões a três cenários", "Rain: from 261 forecasts to three scenarios", "Lluvia: de 261 previsiones a tres escenarios"))
    link = f"{prefix}about.html#products"
    b.p(f"O sistema recolhe todas as previsões de chuva gratuitas para a bacia, do {_a('https://www.ecmwf.int/en/forecasts/datasets/open-data', 'ECMWF Open Data')} e da {_a('https://open-meteo.com/en/docs/ensemble-api', 'Open-Meteo')}. Os 16 produtos, com a grelha e o número de membros, estão na <a href=\"{link}\">tabela da página do método</a>.",
        f"The system collects every free rainfall forecast for the basin, from {_a('https://www.ecmwf.int/en/forecasts/datasets/open-data', 'ECMWF Open Data')} and {_a('https://open-meteo.com/en/docs/ensemble-api', 'Open-Meteo')}. The 16 products, with their grid and number of members, are in the <a href=\"{link}\">table on the method page</a>.",
        f"El sistema recoge todas las previsiones de lluvia gratuitas para la cuenca, de {_a('https://www.ecmwf.int/en/forecasts/datasets/open-data', 'ECMWF Open Data')} y {_a('https://open-meteo.com/en/docs/ensemble-api', 'Open-Meteo')}. Los 16 productos, con su malla y número de miembros, están en la <a href=\"{link}\">tabla de la página del método</a>.")
    b.h("Média por sub-bacia e na bacia", "Mean per sub-basin and over the basin", "Media por subcuenca y en la cuenca")
    b.eq("rain_hru")
    b.where(f"{_v('p', 'm,c')}: chuva da previsão {_v('m')} na célula {_v('c')}; {_v('w', 'ic')}: fração da sub-bacia {_v('i')} dentro da célula; {_v('A', 'i')}: área da sub-bacia. Os acumulados são repartidos por igual dentro de cada intervalo original, para conservar os totais.",
            f"{_v('p', 'm,c')}: rain of forecast {_v('m')} in grid cell {_v('c')}; {_v('w', 'ic')}: fraction of sub-basin {_v('i')} inside the cell; {_v('A', 'i')}: sub-basin area. Accumulated values are spread evenly within each original interval, so totals are conserved.",
            f"{_v('p', 'm,c')}: lluvia de la previsión {_v('m')} en la celda {_v('c')}; {_v('w', 'ic')}: fracción de la subcuenca {_v('i')} dentro de la celda; {_v('A', 'i')}: área de la subcuenca. Los acumulados se reparten por igual dentro de cada intervalo original, para conservar los totales.")
    b.h("Escolha dos cenários", "Choosing the scenarios", "Elección de los escenarios")
    b.eq("rain_total")
    b.p(f"As previsões são ordenadas pela chuva total em 5 dias, {_v('R', 'm')}. As que ficam nas posições de 10 %, 50 % e 90 % são os cenários inferior, central e superior. São previsões reais e não médias, por isso a hora e o local da chuva mantêm-se coerentes. Depois do modelo hidrológico, os três são reordenados pelo volume de caudal.",
        f"The forecasts are ranked by their total rain over 5 days, {_v('R', 'm')}. The ones at the 10 %, 50 % and 90 % positions become the lower, central and upper scenarios. They are real forecasts, not averages, so the timing and place of the rain stay consistent. After the hydrological model, the three are re-ordered by flow volume.",
        f"Las previsiones se ordenan por la lluvia total en 5 días, {_v('R', 'm')}. Las que ocupan las posiciones del 10 %, 50 % y 90 % son los escenarios inferior, central y superior. Son previsiones reales, no medias, así que la hora y el lugar de la lluvia siguen siendo coherentes. Después del modelo hidrológico, los tres se reordenan por volumen de caudal.")
    b.ul(("Temperatura, humidade, pressão, vento e radiação vêm da previsão de controlo do ECMWF (0.25°) nos três cenários.",
          "Temperature, humidity, pressure, wind and radiation come from the ECMWF control forecast (0.25°) in all three scenarios.",
          "Temperatura, humedad, presión, viento y radiación vienen de la previsión de control del ECMWF (0.25°) en los tres escenarios."),
         ("Um produto com menos de 5 dias é completado com a previsão de controlo do ECMWF.",
          "A product shorter than 5 days is completed with the ECMWF control forecast.",
          "Un producto de menos de 5 días se completa con la previsión de control del ECMWF."))
    b.close()


def _summa(b: _B) -> None:
    b.open("m-summa", ("Bacia", "Basin", "Cuenca"), ("Solo, vegetação e escoamento: SUMMA", "Soil, vegetation and runoff: SUMMA", "Suelo, vegetación y escorrentía: SUMMA"))
    b.p(f"O SUMMA ({_r('clark15a', 'clark15b', 'clark21')}) resolve os balanços de água e de energia da copa, da neve, do solo e do aquífero, em cada sub-bacia e em cada hora. Usa-se a versão <code>develop</code> {_a(SUMMA_SRC, '8d15bc36')}, com o mizuRoute compilado no mesmo programa.",
        f"SUMMA ({_r('clark15a', 'clark15b', 'clark21')}) solves the water and energy balances of canopy, snow, soil and aquifer, in every sub-basin and every hour. The version is <code>develop</code> {_a(SUMMA_SRC, '8d15bc36')}, with mizuRoute compiled into the same program.",
        f"SUMMA ({_r('clark15a', 'clark15b', 'clark21')}) resuelve los balances de agua y de energía de la copa, la nieve, el suelo y el acuífero, en cada subcuenca y cada hora. Se usa la versión <code>develop</code> {_a(SUMMA_SRC, '8d15bc36')}, con mizuRoute compilado en el mismo programa.")
    b.h("Dados da bacia", "Basin data", "Datos de la cuenca")
    b.table(
        [("O quê", "What", "Qué"), ("Fonte", "Source", "Fuente"), ("Como é usado", "How it is used", "Cómo se usa")],
        [
            [("Relevo, sub-bacias, rios", "Terrain, sub-basins, rivers", "Relieve, subcuencas, ríos"), _r("glo30") + " (30 m)",
             ("média a 100 m; 29 sub-bacias de 9 a 668 km² (mediana 161)", "averaged to 100 m; 29 sub-basins of 9 to 668 km² (median 161)", "media a 100 m; 29 subcuencas de 9 a 668 km² (mediana 161)")],
            [("Ocupação do solo", "Land cover", "Cobertura del suelo"), _r("worldcover") + " (10 m)",
             ("uma classe por sub-bacia: 23 savana (montado), 5 prado, 1 floresta perene", "one class per sub-basin: 23 savanna (<i>montado</i>), 5 grassland, 1 evergreen forest", "una clase por subcuenca: 23 sabana (dehesa), 5 pradera, 1 bosque perenne")],
            [("Textura do solo", "Soil texture", "Textura del suelo"), "SoilGrids 2.0 (" + _r("soilgrids") + ")",
             ("areia e argila a 5–15 cm; 25 sub-bacias franco-arenosas, 4 francas", "sand and clay at 5–15 cm; 25 sub-basins sandy loam, 4 loam", "arena y arcilla a 5–15 cm; 25 subcuencas franco-arenosas, 4 francas")],
            [("Profundidade do solo", "Soil depth", "Profundidad del suelo"), ("valor assumido", "assumed", "valor supuesto"),
             ("2.5 m em todo o lado; camadas de 2.5, 7.5, 15, 25 e 4 × 50 cm", "2.5 m everywhere; layers of 2.5, 7.5, 15, 25 and 4 × 50 cm", "2.5 m en todas partes; capas de 2.5, 7.5, 15, 25 y 4 × 50 cm")],
        ])
    b.h("Água no solo", "Water in the soil", "Agua en el suelo")
    b.p(f"Equação de Richards na forma mista ({_r('celia90')}), com {_v('z')} positivo para baixo:",
        f"Richards’ equation in its mixed form ({_r('celia90')}), with {_v('z')} positive downwards:",
        f"Ecuación de Richards en forma mixta ({_r('celia90')}), con {_v('z')} positivo hacia abajo:")
    b.eq("richards")
    b.p(f"As curvas de retenção e de condutividade são as de {_r('vg80')}:", f"The retention and conductivity curves are those of {_r('vg80')}:", f"Las curvas de retención y de conductividad son las de {_r('vg80')}:")
    b.eq("vg_theta", "vg_k")
    b.where(f"{_v('θ')}: teor de água; {_v('ψ')}: potencial matricial (m); {_v('q')}: fluxo vertical; {_v('E', 'r')}: extração pelas raízes; {_v('K', 's')}: condutividade saturada. Os parâmetros vêm da tabela ROSETTA ({_r('schaap01')}) para a classe de textura:",
            f"{_v('θ')}: water content; {_v('ψ')}: matric head (m); {_v('q')}: vertical flux; {_v('E', 'r')}: root uptake; {_v('K', 's')}: saturated conductivity. The parameters come from the ROSETTA table ({_r('schaap01')}) for the texture class:",
            f"{_v('θ')}: contenido de agua; {_v('ψ')}: potencial matricial (m); {_v('q')}: flujo vertical; {_v('E', 'r')}: extracción por las raíces; {_v('K', 's')}: conductividad saturada. Los parámetros vienen de la tabla ROSETTA ({_r('schaap01')}) para la clase de textura:")
    b.table([("Solo", "Soil", "Suelo"), _v("θ", "r"), _v("θ", "s"), _v("α") + " (1/m)", _v("n"), _v("K", "s") + " (m/s)", _v("K", "s") + " (mm/h)"],
            [[("Franco-arenoso", "Sandy loam", "Franco-arenoso"), "0.039", "0.387", "−2.667", "1.449", "4.43 × 10<sup>−6</sup>", "16.0"],
             [("Franco", "Loam", "Franco"), "0.061", "0.399", "−1.112", "1.472", "1.39 × 10<sup>−6</sup>", "5.0"]], "nums")
    b.h("Infiltração e escoamento superficial", "Infiltration and surface runoff", "Infiltración y escorrentía superficial")
    b.p("Há escoamento de duas maneiras: parte da área já está saturada, ou chove mais depressa do que o solo absorve. A parte que infiltra depende da água na zona das raízes:",
        "Runoff forms in two ways: part of the area is already saturated, or rain falls faster than the soil can take it. The infiltrating part depends on the water in the root zone:",
        "La escorrentía se forma de dos maneras: parte del área ya está saturada, o llueve más rápido de lo que el suelo absorbe. La parte que infiltra depende del agua en la zona de raíces:")
    b.eq("sat_area")
    b.p(f"A taxa máxima de infiltração segue Green–Ampt ({_r('green11')}):", f"The maximum infiltration rate follows Green–Ampt ({_r('green11')}):", f"La tasa máxima de infiltración sigue Green–Ampt ({_r('green11')}):")
    b.eq("green_ampt", "runoff")
    b.where(f"{_v('W', 'liq')}, {_v('W', 'ice')}: água e gelo na zona das raízes (m); {_v('z', 'r')}: profundidade das raízes; {_v('q', 's')}: fator de escala; {_v('d', 'f')}: profundidade da frente de humedecimento; {_v('ψ', 'f')} = 0.3 m: sucção na frente; {_v('D')} = 2.5 m; {_v('P')}: chuva que chega ao solo. O programa suaviza estas transições e desconta o solo gelado.",
            f"{_v('W', 'liq')}, {_v('W', 'ice')}: water and ice in the root zone (m); {_v('z', 'r')}: rooting depth; {_v('q', 's')}: scale factor; {_v('d', 'f')}: depth of the wetting front; {_v('ψ', 'f')} = 0.3 m: suction at the front; {_v('D')} = 2.5 m; {_v('P')}: rain reaching the ground. The program smooths these transitions and leaves out frozen soil.",
            f"{_v('W', 'liq')}, {_v('W', 'ice')}: agua y hielo en la zona de raíces (m); {_v('z', 'r')}: profundidad de raíces; {_v('q', 's')}: factor de escala; {_v('d', 'f')}: profundidad del frente de humectación; {_v('ψ', 'f')} = 0.3 m: succión en el frente; {_v('D')} = 2.5 m; {_v('P')}: lluvia que llega al suelo. El programa suaviza estas transiciones y descuenta el suelo helado.")
    b.h("Energia e evapotranspiração", "Energy and evapotranspiration", "Energía y evapotranspiración")
    b.eq("energy")
    b.p(f"A temperatura {_v('T')} da copa, da neve e de cada camada de solo resulta do fluxo de energia {_v('F')}: radiação, calor sensível e latente, e condução. A troca com o ar usa a estabilidade de {_r('louis79')} e a rugosidade de {_r('raupach94')}. A transpiração abre e fecha com a condutância dos estomas ({_r('ball87')}), reduzida quando o solo seca:",
        f"The temperature {_v('T')} of the canopy, the snow and each soil layer follows from the energy flux {_v('F')}: radiation, sensible and latent heat, and conduction. Exchange with the air uses the stability function of {_r('louis79')} and the roughness of {_r('raupach94')}. Transpiration opens and closes with stomatal conductance ({_r('ball87')}), reduced as the soil dries:",
        f"La temperatura {_v('T')} de la copa, la nieve y cada capa de suelo resulta del flujo de energía {_v('F')}: radiación, calor sensible y latente, y conducción. El intercambio con el aire usa la estabilidad de {_r('louis79')} y la rugosidad de {_r('raupach94')}. La transpiración se abre y se cierra con la conductancia de los estomas ({_r('ball87')}), reducida cuando el suelo se seca:")
    b.eq("ball_berry")
    b.where(f"{_v('A', 'n')}: fotossíntese; {_v('c', 's')}, {_v('h', 's')}: CO₂ e humidade à superfície da folha; {_v('f', 'j')}: fração de raízes na camada {_v('j')}; {_v('θ', 'w')}, {_v('θ', 'c')}: teor de água no emurchecimento e no início do stress.",
            f"{_v('A', 'n')}: photosynthesis; {_v('c', 's')}, {_v('h', 's')}: CO₂ and humidity at the leaf surface; {_v('f', 'j')}: fraction of roots in layer {_v('j')}; {_v('θ', 'w')}, {_v('θ', 'c')}: water content at wilting and at the onset of stress.",
            f"{_v('A', 'n')}: fotosíntesis; {_v('c', 's')}, {_v('h', 's')}: CO₂ y humedad en la superficie de la hoja; {_v('f', 'j')}: fracción de raíces en la capa {_v('j')}; {_v('θ', 'w')}, {_v('θ', 'c')}: contenido de agua en la marchitez y al inicio del estrés.")
    b.h("Aquífero e atraso até ao rio", "Aquifer and delay to the river", "Acuífero y retraso hasta el río")
    b.eq("aquifer", "gamma")
    b.where(f"{_v('S')}: água no aquífero, um reservatório por sub-bacia; {_v('q', 'b')}: caudal de base; {_v('w', 'j')}: parte do escoamento que chega ao rio na hora {_v('j')}; Γ<sub><i>k</i></sub>: distribuição gama acumulada. Com os valores calibrados ({_v('k')} = 8.43, {_v('τ')} = 9 976 s) o atraso médio é de 23 h.",
            f"{_v('S')}: water in the aquifer, one store per sub-basin; {_v('q', 'b')}: baseflow; {_v('w', 'j')}: share of the runoff that reaches the river in hour {_v('j')}; Γ<sub><i>k</i></sub>: cumulative gamma distribution. With the calibrated values ({_v('k')} = 8.43, {_v('τ')} = 9,976 s) the mean delay is 23 h.",
            f"{_v('S')}: agua en el acuífero, un depósito por subcuenca; {_v('q', 'b')}: caudal base; {_v('w', 'j')}: parte de la escorrentía que llega al río en la hora {_v('j')}; Γ<sub><i>k</i></sub>: distribución gamma acumulada. Con los valores calibrados ({_v('k')} = 8.43, {_v('τ')} = 9 976 s) el retraso medio es de 23 h.")

    def options() -> None:
        b.table([("Processo", "Process", "Proceso"), ("Opção do SUMMA", "SUMMA option", "Opción de SUMMA"), ("Significado", "Meaning", "Significado")], [
            [("Solução numérica", "Numerical solution", "Solución numérica"), "<code>homegrown</code>, <code>analytic</code>", ("Euler implícito, derivadas analíticas", "implicit Euler, analytical derivatives", "Euler implícito, derivadas analíticas")],
            [("Água no solo", "Soil water", "Agua en el suelo"), "<code>mixdform</code>, <code>constant</code>", (f"Richards misto; {_v('K', 's')} igual em profundidade", f"mixed-form Richards; {_v('K', 's')} uniform with depth", f"Richards mixto; {_v('K', 's')} uniforme en profundidad")],
            [("Infiltração", "Infiltration", "Infiltración"), "<code>GreenAmpt</code>, <code>homegrown_SE</code>", ("excesso de infiltração e de saturação", "infiltration excess and saturation excess", "exceso de infiltración y de saturación")],
            [("Água subterrânea", "Groundwater", "Agua subterránea"), "<code>bigBuckt</code>, <code>localColumn</code>, <code>drainage</code>", ("um aquífero por sub-bacia, drenagem livre no fundo do solo", "one aquifer per sub-basin, free drainage at the soil bottom", "un acuífero por subcuenca, drenaje libre en el fondo del suelo")],
            [("Atraso na sub-bacia", "Delay in the sub-basin", "Retraso en la subcuenca"), "<code>timeDlay</code>", ("distribuição gama", "gamma distribution", "distribución gamma")],
            [("Estomas e stress hídrico", "Stomata and water stress", "Estomas y estrés hídrico"), "<code>BallBerry</code>, <code>NoahType</code>", ("equações acima", "equations above", "ecuaciones de arriba")],
            [("Radiação na copa", "Canopy radiation", "Radiación en la copa"), "<code>BeersLaw</code>, <code>difTrans</code>", ("lei de Beer; emissividade por transmissão difusa", "Beer’s law; emissivity from diffuse transmission", "ley de Beer; emisividad por transmisión difusa")],
            [("Vento e estabilidade", "Wind and stability", "Viento y estabilidad"), "<code>louisinv</code>, <code>logBelowCanopy</code>, <code>Raupach_BLM1994</code>", ("Louis (1979); perfil logarítmico abaixo da copa", "Louis (1979); logarithmic profile below the canopy", "Louis (1979); perfil logarítmico bajo la copa")],
            [("Área foliar", "Leaf area", "Área foliar"), "<code>monTable</code>", ("valores mensais por classe de vegetação", "monthly values per vegetation class", "valores mensuales por clase de vegetación")],
            [("Calor no solo", "Soil heat", "Calor en el suelo"), "<code>funcSoilWet</code>, <code>zeroFlux</code>", ("condutividade em função da humidade; sem fluxo no fundo", "conductivity depends on wetness; no flux at the bottom", "conductividad según la humedad; sin flujo en el fondo")],
            [("Neve", "Snow", "Nieve"), "<code>CLM_2010</code>, <code>anderson</code>, <code>jrdn1991</code>, <code>conDecay</code>", ("quase sem efeito nesta bacia", "almost no effect in this basin", "casi sin efecto en esta cuenca")],
        ])
    b.details(("Todas as opções escolhidas no SUMMA", "All options chosen in SUMMA", "Todas las opciones elegidas en SUMMA"), options)
    b.close()


def _route(b: _B) -> None:
    b.open("m-route", ("Rios", "Rivers", "Ríos"), ("Rios e albufeiras: mizuRoute", "Rivers and reservoirs: mizuRoute", "Ríos y embalses: mizuRoute"))
    b.p(f"O mizuRoute ({_r('mizu16', 'mizu21')}), versão {_a(MIZU_SRC, '3.1.1')}, leva o escoamento das sub-bacias pelos 29 troços até Alcácer do Sal com uma onda cinemática. {_r('cortes23')} mostram quanto a escolha do método de propagação pode contar.",
        f"mizuRoute ({_r('mizu16', 'mizu21')}), version {_a(MIZU_SRC, '3.1.1')}, carries the runoff of the sub-basins through the 29 reaches to Alcácer do Sal with a kinematic wave. {_r('cortes23')} show how much the choice of routing method can matter.",
        f"mizuRoute ({_r('mizu16', 'mizu21')}), versión {_a(MIZU_SRC, '3.1.1')}, lleva la escorrentía de las subcuencas por los 29 tramos hasta Alcácer do Sal con una onda cinemática. {_r('cortes23')} muestran cuánto puede importar la elección del método de propagación.")
    b.eq("kw")
    b.where(f"{_v('Q')}: caudal; {_v('c', 'k')}: velocidade da onda; {_v('S', '0')}: declive (0.0001 a 0.0068); {_v('n')} = 0.035: rugosidade de Manning; {_v('B')} = 0.001 √{_v('A')}: largura, com {_v('A')} em m² (78 m em Alcácer). A solução é implícita, com 20 pontos por troço; o escoamento da sub-bacia entra no fim do troço.",
            f"{_v('Q')}: flow; {_v('c', 'k')}: wave speed; {_v('S', '0')}: slope (0.0001 to 0.0068); {_v('n')} = 0.035: Manning roughness; {_v('B')} = 0.001 √{_v('A')}: width, with {_v('A')} in m² (78 m at Alcácer). The solution is implicit, with 20 points per reach; the runoff of the sub-basin enters at the end of the reach.",
            f"{_v('Q')}: caudal; {_v('c', 'k')}: velocidad de la onda; {_v('S', '0')}: pendiente (0.0001 a 0.0068); {_v('n')} = 0.035: rugosidad de Manning; {_v('B')} = 0.001 √{_v('A')}: anchura, con {_v('A')} en m² (78 m en Alcácer). La solución es implícita, con 20 puntos por tramo; la escorrentía de la subcuenca entra al final del tramo.")
    b.p("Os rios começam vazios em cada execução. Por isso o cálculo arranca 5 dias antes da previsão, a partir do estado do solo guardado da previsão anterior, e só depois entra no período previsto.",
        "The rivers start empty in every run. The calculation therefore starts 5 days before the forecast, from the soil state saved by earlier forecasts, and only then enters the forecast period.",
        "Los ríos empiezan vacíos en cada ejecución. Por eso el cálculo arranca 5 días antes de la previsión, a partir del estado del suelo guardado de previsiones anteriores, y solo después entra en el período previsto.")
    b.h("Albufeiras", "Reservoirs", "Embalses")
    b.p(f"Cinco albufeiras são representadas como lagos ({_r('gharari24')}) que retêm toda a água que recebem. Aos troços a jusante soma-se uma descarga constante, calibrada:",
        f"Five reservoirs are represented as lakes ({_r('gharari24')}) that keep all the water they receive. A constant, calibrated release is added to the reaches downstream:",
        f"Cinco embalses se representan como lagos ({_r('gharari24')}) que retienen toda el agua que reciben. A los tramos aguas abajo se suma una descarga constante, calibrada:")
    b.eq("dam")
    b.where(f"{_v('r')} = 1.62 L/s por km²; {_v('A', 'd')}: área drenada por cada albufeira. Em Alcácer dá 3.1 m³/s (1 900 km²).",
            f"{_v('r')} = 1.62 L/s per km²; {_v('A', 'd')}: area drained by each reservoir. At Alcácer this gives 3.1 m³/s (1,900 km²).",
            f"{_v('r')} = 1.62 L/s por km²; {_v('A', 'd')}: área drenada por cada embalse. En Alcácer da 3.1 m³/s (1 900 km²).")
    b.table([("Albufeira", "Reservoir", "Embalse"), ("Área drenada no modelo (km²)", "Area drained in the model (km²)", "Área drenada en el modelo (km²)")],
            [["Vale do Gaio", "528"], ["Pego do Altar", "517"], ["Odivelas + Alvito", "502"], ["Roxo", "353"]], "nums narrow")
    b.p("<strong>Limite importante:</strong> neste caudal, uma albufeira que encha e descarregue numa cheia não é representada, por isso o caudal real pode ser maior. Monte da Rocha, Campilhas, Fonte Serne e Pisão não estão no modelo.",
        "<strong>Important limit:</strong> in this flow, a reservoir that fills up and spills during a flood is not represented, so the real flow can be higher. Monte da Rocha, Campilhas, Fonte Serne and Pisão are not in the model.",
        "<strong>Límite importante:</strong> en este caudal, un embalse que se llene y vierta durante una crecida no está representado, así que el caudal real puede ser mayor. Monte da Rocha, Campilhas, Fonte Serne y Pisão no están en el modelo.")
    b.p(f"O quadro «Barragens a montante» faz esse cálculo à parte. Parte do último volume medido em cada albufeira ({_a('https://snirh.apambiente.pt', 'SNIRH')}), soma a água prevista a entrar e compara três casos: guardar tudo, descarregar só depois de cheia, ou abrir mais cedo. A água descarregada chega a Alcácer com um tempo de viagem simplificado (1.1 m/s). <strong>O quadro é informativo: o caudal da previsão e os mapas de inundação não mudam com ele.</strong>",
        f"The panel “Dams upstream” makes that calculation separately. It starts from the last volume measured in each reservoir ({_a('https://snirh.apambiente.pt', 'SNIRH')}), adds the water forecast to come in and compares three cases: hold everything, release only once full, or open early. The released water reaches Alcácer with a simplified travel time (1.1 m/s). <strong>The panel is for information: it does not change the forecast flow or the flood maps.</strong>",
        f"El cuadro «Presas aguas arriba» hace ese cálculo aparte. Parte del último volumen medido en cada embalse ({_a('https://snirh.apambiente.pt', 'SNIRH')}), suma el agua prevista que entra y compara tres casos: retener todo, verter solo cuando está lleno, o abrir antes. El agua vertida llega a Alcácer con un tiempo de viaje simplificado (1.1 m/s). <strong>El cuadro es informativo: no cambia el caudal de la previsión ni los mapas de inundación.</strong>")
    b.table([("Albufeira", "Reservoir", "Embalse"), ("Capacidade (hm³)", "Capacity (hm³)", "Capacidad (hm³)"), ("Descarregador de cheias (m³/s)", "Spillway (m³/s)", "Aliviadero (m³/s)"), ("Descarga de fundo (m³/s)", "Bottom outlet (m³/s)", "Desagüe de fondo (m³/s)")],
            [["Alvito", "132.5", "56", "46"], ["Odivelas", "96.0", "650", "50"], ["Roxo", "96.3", "64", "47"], ["Vale do Gaio", "63.0", "1000", "70"], ["Pego do Altar", "94.0", "1200", "80"]], "nums narrow")
    b.close()


def _calib(b: _B, prefix: str) -> None:
    b.open("m-calib", ("Calibração", "Calibration", "Calibración"), ("Calibração do caudal", "Calibration of the river flow", "Calibración del caudal"))
    b.p(f"Os parâmetros foram ajustados ao caudal diário medido em duas estações da APA dentro da bacia ({_a('https://snirh.apambiente.pt', 'SNIRH')}). A meteorologia do passado é a reanálise ERA5 ({_r('era5')}), obtida na {_a('https://open-meteo.com/en/docs/historical-weather-api', 'Open-Meteo')}, de 1 de outubro de 2024 a 14 de novembro de 2026. Os dois primeiros meses servem só para o modelo estabilizar.",
        f"The parameters were fitted to the daily flow measured at two APA gauges inside the basin ({_a('https://snirh.apambiente.pt', 'SNIRH')}). Past weather is the ERA5 reanalysis ({_r('era5')}), obtained from {_a('https://open-meteo.com/en/docs/historical-weather-api', 'Open-Meteo')}, from 1 October 2024 to 14 November 2026. The first two months only let the model settle.",
        f"Los parámetros se ajustaron al caudal diario medido en dos estaciones de la APA dentro de la cuenca ({_a('https://snirh.apambiente.pt', 'SNIRH')}). La meteorología del pasado es el reanálisis ERA5 ({_r('era5')}), obtenido de {_a('https://open-meteo.com/en/docs/historical-weather-api', 'Open-Meteo')}, del 1 de octubre de 2024 al 14 de noviembre de 2026. Los dos primeros meses solo sirven para que el modelo se estabilice.")
    b.h("Resultado", "Result", "Resultado")
    b.table([("Estação", "Gauge", "Estación"), ("Bacia (km²)", "Basin (km²)", "Cuenca (km²)"), ("Dias", "Days", "Días"), "KGE", _v("r"), _v("α"), _v("β"), _v("H"),
             ("Média medida (m³/s)", "Measured mean (m³/s)", "Media medida (m³/s)"), ("Média do modelo (m³/s)", "Model mean (m³/s)", "Media del modelo (m³/s)")],
            [["25G/03H Moinho da Gamitinha", _n("2 713"), "430", "<b>0.41</b>", "0.77", "0.53", "0.72", "0.53", "11.3", "8.1"],
             ["26G/05H Ponte Alvalade", "670", "688", "<b>−0.02</b>", "0.37", "1.03", "1.80", "0.97", "0.67", "1.21"]], "nums")
    b.where(f"KGE: 1 é perfeito. {_v('r')}: correlação; {_v('α')}: razão das variabilidades; {_v('β')}: razão das médias; {_v('H')}: razão dos volumes nos dias de caudal alto. O ideal é 1 em todos.",
            f"KGE: 1 is perfect. {_v('r')}: correlation; {_v('α')}: ratio of variabilities; {_v('β')}: ratio of means; {_v('H')}: ratio of volumes on high-flow days. The ideal is 1 for all.",
            f"KGE: 1 es perfecto. {_v('r')}: correlación; {_v('α')}: razón de variabilidades; {_v('β')}: razón de medias; {_v('H')}: razón de volúmenes en los días de caudal alto. Lo ideal es 1 en todos.")
    b.ul(("<strong>As cheias são subestimadas.</strong> Em Gamitinha o modelo dá cerca de metade do volume medido nos dias de caudal alto. No maior dia, 28 de janeiro de 2026, mediram-se 345 m³/s e o modelo deu 149.",
          "<strong>Floods are underestimated.</strong> At Gamitinha the model gives about half of the measured volume on high-flow days. On the largest day, 28 January 2026, 345 m³/s were measured and the model gave 149.",
          "<strong>Las crecidas se subestiman.</strong> En Gamitinha el modelo da cerca de la mitad del volumen medido en los días de caudal alto. En el día mayor, el 28 de enero de 2026, se midieron 345 m³/s y el modelo dio 149."),
         ("<strong>Alvalade não é reproduzida.</strong> O rio está seco na maior parte dos dias, abaixo da barragem de Monte da Rocha, que o modelo não tem.",
          "<strong>Alvalade is not reproduced.</strong> The river is dry on most days, below the Monte da Rocha dam, which the model does not include.",
          "<strong>Alvalade no se reproduce.</strong> El río está seco la mayoría de los días, aguas abajo de la presa de Monte da Rocha, que el modelo no incluye."),
         ("<strong>Não há validação independente.</strong> Todos os dados disponíveis foram usados no ajuste. O caudal em Alcácer do Sal não é medido.",
          "<strong>There is no independent validation.</strong> All available data were used in the fit. The flow at Alcácer do Sal itself is not measured.",
          "<strong>No hay validación independiente.</strong> Todos los datos disponibles se usaron en el ajuste. El caudal en Alcácer do Sal no se mide."))
    s = _series()
    b.add(f'<div class="callegend"><span><i class="k-obs"></i>{b.t("Medido (APA)", "Measured (APA)", "Medido (APA)")}</span>'
          f'<span><i class="k-sim"></i>{b.t("Modelo", "Model", "Modelo")}</span><span class="muted">{b.t("Caudal médio diário, m³/s", "Daily mean flow, m³/s", "Caudal medio diario, m³/s")}</span></div>')
    b.add(_chart(b, s, "go", "gs", 400, (0, 100, 200, 300, 400),
                 ("Moinho da Gamitinha (medições até 3 de fevereiro de 2026)", "Moinho da Gamitinha (measurements until 3 February 2026)", "Moinho da Gamitinha (mediciones hasta el 3 de febrero de 2026)")))
    b.add(_chart(b, s, "ao", "as", 120, (0, 40, 80, 120), ("Ponte Alvalade", "Ponte Alvalade", "Ponte Alvalade")))
    b.add('<script type="application/json" id="caldata">' + json.dumps(s, separators=(",", ":")) + "</script>")
    csv_url = f"{prefix}assets/models/{CSV_FILE.name}"
    b.p(f"<a href=\"{csv_url}\">Descarregar os valores diários (CSV)</a>. Dados da APA provisórios, não validados.",
        f"<a href=\"{csv_url}\">Download the daily values (CSV)</a>. APA data are provisional and not validated.",
        f"<a href=\"{csv_url}\">Descargar los valores diarios (CSV)</a>. Datos de la APA provisionales, no validados.")
    b.h("O que se maximiza", "What is maximised", "Qué se maximiza")
    b.p(f"A base é a eficiência de Kling–Gupta ({_r('gupta09')}):", f"The basis is the Kling–Gupta efficiency ({_r('gupta09')}):", f"La base es la eficiencia de Kling–Gupta ({_r('gupta09')}):")
    b.eq("kge", "hfv", "low_rec")
    b.where(f"{_v('D', '90')}: dias com caudal medido acima do percentil 90; {_v('L')}: caudal médio nos 30 % de dias mais secos; {_v('R')}: forma da descida 3, 7 e 14 dias ({_v('ℓ')}) depois de cada ponta medida ({_v('t', 'p')}), em {_v('M')} casos. {_v('L')} e {_v('R')} não descem abaixo de −1.",
            f"{_v('D', '90')}: days with measured flow above the 90th percentile; {_v('L')}: mean flow on the driest 30 % of days; {_v('R')}: shape of the fall 3, 7 and 14 days ({_v('ℓ')}) after each measured peak ({_v('t', 'p')}), over {_v('M')} cases. {_v('L')} and {_v('R')} are not allowed below −1.",
            f"{_v('D', '90')}: días con caudal medido por encima del percentil 90; {_v('L')}: caudal medio en el 30 % de días más secos; {_v('R')}: forma del descenso 3, 7 y 14 días ({_v('ℓ')}) después de cada punta medida ({_v('t', 'p')}), en {_v('M')} casos. {_v('L')} y {_v('R')} no bajan de −1.")
    b.p("A nota de cada estação junta estas medidas. O último termo de Gamitinha impede que se ganhe caudal de verão à custa das cheias:",
        "The score of each gauge combines these measures. The last term for Gamitinha stops the search from buying summer flow at the cost of the floods:",
        "La nota de cada estación combina estas medidas. El último término de Gamitinha impide ganar caudal de verano a costa de las crecidas:")
    b.eq("obj_g", "obj_a", "obj")
    b.h("Como se procura", "How the search works", "Cómo se busca")
    b.p(f"Usa-se a procura DDS ({_r('tolson07')}), com {_v('N')} = 120 simulações por ronda. Na simulação {_v('k')}, cada parâmetro muda com probabilidade {_v('p', 'k')}: no início mudam quase todos, no fim só um ou dois. Fica sempre o melhor conjunto. Os scripts estão {_a(CALIB_SRC, 'no GitHub')}.",
        f"The DDS search ({_r('tolson07')}) is used, with {_v('N')} = 120 runs per round. In run {_v('k')} each parameter changes with probability {_v('p', 'k')}: almost all change at the start, only one or two at the end. The best set is always kept. The scripts are {_a(CALIB_SRC, 'on GitHub')}.",
        f"Se usa la búsqueda DDS ({_r('tolson07')}), con {_v('N')} = 120 simulaciones por ronda. En la simulación {_v('k')}, cada parámetro cambia con probabilidad {_v('p', 'k')}: al principio cambian casi todos, al final solo uno o dos. Siempre se conserva el mejor conjunto. Los scripts están {_a(CALIB_SRC, 'en GitHub')}.")
    b.eq("dds")
    b.h("Parâmetros instalados", "Installed parameters", "Parámetros instalados")
    b.table([("Parâmetro", "Parameter", "Parámetro"), ("Significado", "Meaning", "Significado"), ("Procurado entre", "Searched between", "Buscado entre"), ("Valor", "Value", "Valor")], [
        [_v("z", "r") + " <code>rootingDepth</code>", ("profundidade das raízes", "rooting depth", "profundidad de raíces"), "0.1 – 3 m", "0.444 m"],
        [_v("q", "s") + " <code>qSurfScale</code>", ("escala da área saturada", "scale of the saturated area", "escala del área saturada"), "1 – 20", "5.37"],
        [_v("k") + " <code>routingGammaShape</code>", ("forma do atraso", "shape of the delay", "forma del retraso"), "1 – 10", "8.43"],
        [_v("τ") + " <code>routingGammaScale</code>", ("escala do atraso", "scale of the delay", "escala del retraso"), _n("3 600 – 86 400 s"), _n("9 976 s")],
        [_v("q", "0") + " <code>aquiferBaseflowRate</code>", ("caudal de base de referência", "reference baseflow", "caudal base de referencia"), "10<sup>−12</sup> – 10<sup>−6</sup> m/s", "5.49 × 10<sup>−8</sup> m/s"],
        [_v("S", "0") + " <code>aquiferScaleFactor</code>", ("escala da água no aquífero", "scale of the aquifer storage", "escala del agua en el acuífero"), "0.1 – 100 m", "87.2 m"],
        [_v("b") + " <code>aquiferBaseflowExp</code>", ("expoente do caudal de base", "baseflow exponent", "exponente del caudal base"), "1 – 6", "5.94"],
        [_v("r") + " <code>damRelease</code>", ("descarga das albufeiras", "release from the reservoirs", "descarga de los embalses"), "0 – 3 L/s/km²", "1.62 L/s/km²"],
    ])
    b.p(f"A procura incluía mais quatro parâmetros que afinal não têm efeito no resultado: {_v('K', 's')}, que o SUMMA lê da tabela de solos, e três do escoamento por macroporos, que nunca começa porque o limiar (0.51) está acima da porosidade destes solos (0.39 a 0.40). O aquífero também pesa pouco: quase todo o resultado depende das raízes, da área saturada e do atraso.",
        f"The search included four more parameters that turned out to have no effect on the result: {_v('K', 's')}, which SUMMA reads from the soil table, and three for macropore flow, which never starts because its threshold (0.51) is above the porosity of these soils (0.39 to 0.40). The aquifer matters little too: nearly all of the result depends on the roots, the saturated area and the delay.",
        f"La búsqueda incluía otros cuatro parámetros que resultaron no tener efecto: {_v('K', 's')}, que SUMMA lee de la tabla de suelos, y tres del flujo por macroporos, que nunca empieza porque su umbral (0.51) está por encima de la porosidad de estos suelos (0.39 a 0.40). El acuífero también pesa poco: casi todo el resultado depende de las raíces, el área saturada y el retraso.")

    def history() -> None:
        b.table([("Data", "Date", "Fecha"), ("Ajuste", "Fit", "Ajuste"), ("Resultado", "Result", "Resultado"), ("Instalado", "Installed", "Instalado")], [
            ["19–20/11/2026", (f"ao GloFAS ({_r('glofas')}), que é um modelo e não uma medição", f"to GloFAS ({_r('glofas')}), which is a model, not a measurement", f"a GloFAS ({_r('glofas')}), que es un modelo, no una medición"),
             ("KGE 0.15 → 0.59 face ao GloFAS; em Gamitinha, 0.21 face à medição", "KGE 0.15 → 0.59 against GloFAS; at Gamitinha, 0.21 against measurements", "KGE 0.15 → 0.59 frente a GloFAS; en Gamitinha, 0.21 frente a la medición"), ("substituído", "replaced", "sustituido")],
            ["21/11/2026", ("rondas 1 a 3, às estações da APA, com mais peso nas cheias", "rounds 1 to 3, to the APA gauges, weighted towards floods", "rondas 1 a 3, a las estaciones de la APA, con peso en las crecidas"),
             ("Gamitinha 0.40; Alvalade −0.06; mas o rio secava em 55 % dos dias", "Gamitinha 0.40; Alvalade −0.06; but the river ran dry on 55 % of days", "Gamitinha 0.40; Alvalade −0.06; pero el río se secaba el 55 % de los días"), ("substituído", "replaced", "sustituido")],
            ["04/12/2026", ("ronda 5, com termos de caudal baixo", "round 5, with low-flow terms", "ronda 5, con términos de caudal bajo"),
             ("Gamitinha 0.50, mas Alvalade −0.76 e o rio ainda secava em 43 % dos dias", "Gamitinha 0.50, but Alvalade −0.76 and the river still ran dry on 43 % of days", "Gamitinha 0.50, pero Alvalade −0.76 y el río aún se secaba el 43 % de los días"), ("não", "no", "no")],
            ["04/12/2026", ("ronda 6, com a descarga das albufeiras", "round 6, with the reservoir release", "ronda 6, con la descarga de los embalses"),
             ("Gamitinha 0.41; Alvalade −0.02; o rio já não seca", "Gamitinha 0.41; Alvalade −0.02; the river no longer runs dry", "Gamitinha 0.41; Alvalade −0.02; el río ya no se seca"), ("<strong>sim</strong>", "<strong>yes</strong>", "<strong>sí</strong>")],
        ])
    b.details(("História das calibrações", "Calibration history", "Historia de las calibraciones"), history)
    b.close()


def _tide(b: _B, prefix: str) -> None:
    b.open("m-tide", ("Maré", "Tide", "Marea"), ("Maré em Alcácer do Sal", "Tide at Alcácer do Sal", "Marea en Alcácer do Sal"))
    b.p(f"A previsão do nível do mar na foz do Sado (38.47° N, 8.92° W), com maré e sobrelevação, vem da {_a('https://open-meteo.com/en/docs/marine-weather-api', 'Open-Meteo Marine')}. O estuário amplia e atrasa a maré até à cidade. Cada preia-mar (HW) e cada baixa-mar (LW) da foz é convertida, em metros acima do nível médio do mar:",
        f"The sea-level forecast at the mouth of the Sado (38.47° N, 8.92° W), with tide and surge, comes from {_a('https://open-meteo.com/en/docs/marine-weather-api', 'Open-Meteo Marine')}. The estuary amplifies and delays the tide on its way to the town. Every high water (HW) and low water (LW) at the mouth is converted, in metres above mean sea level:",
        f"La previsión del nivel del mar en la boca del Sado (38.47° N, 8.92° O), con marea y sobreelevación, viene de {_a('https://open-meteo.com/en/docs/marine-weather-api', 'Open-Meteo Marine')}. El estuario amplifica y retrasa la marea hasta la ciudad. Cada pleamar (HW) y cada bajamar (LW) de la boca se convierte, en metros sobre el nivel medio del mar:")
    b.eq("tide_hw")
    b.p("Entre uma preia-mar e uma baixa-mar o nível segue meia onda de cosseno:", "Between a high and a low water the level follows half a cosine wave:", "Entre una pleamar y una bajamar el nivel sigue media onda de coseno:")
    b.eq("tide_join")
    b.where(f"{_v('a')}, {_v('b')}: extremos seguidos; {_v('s')} = 0.611 na vazante e 1 na enchente.", f"{_v('a')}, {_v('b')}: consecutive extremes; {_v('s')} = 0.611 on the ebb and 1 on the flood.", f"{_v('a')}, {_v('b')}: extremos consecutivos; {_v('s')} = 0.611 en la vaciante y 1 en la creciente.")
    b.p("Os números acima são os do primeiro ajuste à estação 23F/01H da APA, em Alcácer do Sal:", "The numbers above are those of the first fit to APA gauge 23F/01H, in Alcácer do Sal:", "Los números de arriba son los del primer ajuste a la estación 23F/01H de la APA, en Alcácer do Sal:")
    b.table([("O quê", "What", "Qué"), ("Casos", "Cases", "Casos"), ("Erro (RMSE)", "Error (RMSE)", "Error (RMSE)")], [
        [("Preia-mares", "High waters", "Pleamares"), "174", "0.07 m"], [("Baixa-mares", "Low waters", "Bajamares"), "173", "0.11 m"],
        [("Nível de hora a hora, nos 30 % de dados não usados no ajuste", "Hourly level, on the 30 % of data not used in the fit", "Nivel hora a hora, en el 30 % de datos no usados en el ajuste"), "–", ("0.21 m (0.78 m sem conversão)", "0.21 m (0.78 m without conversion)", "0.21 m (0.78 m sin conversión)")]], "narrow")
    b.p(f"O ajuste é refeito todos os dias com os últimos 90 dias: 70 % para ajustar, 30 % para testar. O novo só é aceite se o erro no teste for até 0.35 m e até 70 % do erro sem conversão. O valor do dia está na <a href=\"{prefix}index.html#riverlevel\">secção do nível do rio</a>.",
        f"The fit is redone every day on the last 90 days: 70 % to fit, 30 % to test. The new one is accepted only if its test error is at most 0.35 m and at most 70 % of the error without conversion. Today’s value is in the <a href=\"{prefix}index.html#riverlevel\">river level section</a>.",
        f"El ajuste se rehace cada día con los últimos 90 días: 70 % para ajustar, 30 % para probar. El nuevo solo se acepta si su error en la prueba es de hasta 0.35 m y hasta el 70 % del error sin conversión. El valor del día está en la <a href=\"{prefix}index.html#riverlevel\">sección del nivel del río</a>.")
    b.close()


def _fluxos(b: _B) -> None:
    b.open("m-fluxos", ("Inundação", "Flooding", "Inundación"), ("Inundação: FLUXOS", "Flooding: FLUXOS", "Inundación: FLUXOS"))
    b.p(f"O {_a(FLUXOS_SRC, 'FLUXOS')} é um modelo hidrodinâmico a duas dimensões ({_r('costa16a', 'costa16b', 'costa20')}), de código aberto e mantido na Universidade de Évora. Resolve as equações de águas pouco profundas: conservação da massa e da quantidade de movimento.",
        f"{_a(FLUXOS_SRC, 'FLUXOS')} is a two-dimensional hydrodynamic model ({_r('costa16a', 'costa16b', 'costa20')}), open source and maintained at the University of Évora. It solves the shallow water equations: conservation of mass and of momentum.",
        f"{_a(FLUXOS_SRC, 'FLUXOS')} es un modelo hidrodinámico en dos dimensiones ({_r('costa16a', 'costa16b', 'costa20')}), de código abierto y mantenido en la Universidad de Évora. Resuelve las ecuaciones de aguas someras: conservación de la masa y de la cantidad de movimiento.")
    b.eq("swe_mass", "swe_x", "swe_y")
    b.where(f"{_v('h')}: profundidade; {_v('u')}, {_v('v')}: velocidades; {_v('z', 'b')}: cota do fundo; {_v('n')} = 0.03: rugosidade de Manning, valor de manual não calibrado para o Sado; {_v('q', 'in')}: entrada do rio. A tensão turbulenta é:",
            f"{_v('h')}: depth; {_v('u')}, {_v('v')}: velocities; {_v('z', 'b')}: bed elevation; {_v('n')} = 0.03: Manning roughness, a textbook value not calibrated for the Sado; {_v('q', 'in')}: river inflow. The turbulent stress is:",
            f"{_v('h')}: profundidad; {_v('u')}, {_v('v')}: velocidades; {_v('z', 'b')}: cota del fondo; {_v('n')} = 0.03: rugosidad de Manning, valor de manual no calibrado para el Sado; {_v('q', 'in')}: entrada del río. La tensión turbulenta es:")
    b.eq("turb")
    b.h("Solução numérica", "Numerical solution", "Solución numérica")
    b.p(f"O método é de volumes finitos, explícito. O fluxo entre duas células usa a dissipação de {_r('roe81')}, com reconstrução hidrostática do fundo ({_r('audusse04')}), que mantém a água parada sobre terreno irregular:",
        f"The method is explicit finite volumes. The flux between two cells uses the dissipation of {_r('roe81')}, with hydrostatic reconstruction of the bed ({_r('audusse04')}), which keeps still water still over uneven ground:",
        f"El método es de volúmenes finitos, explícito. El flujo entre dos celdas usa la disipación de {_r('roe81')}, con reconstrucción hidrostática del fondo ({_r('audusse04')}), que mantiene el agua quieta sobre terreno irregular:")
    b.eq("roe", "hydrostatic")
    b.p("Quando a água avança para uma célula seca (menos de 1 cm), o caudal na frente é o da rotura de barragem de Ritter, limitado à água disponível:",
        "When water moves into a dry cell (less than 1 cm), the flow at the front is that of Ritter’s dam break, limited to the water available:",
        "Cuando el agua avanza hacia una celda seca (menos de 1 cm), el caudal en el frente es el de la rotura de presa de Ritter, limitado al agua disponible:")
    b.eq("ritter")
    b.p("O atrito é tratado de forma implícita, para ser estável em água pouco profunda, e o passo de tempo segue a condição de Courant:",
        "Friction is treated implicitly, to be stable in shallow water, and the time step follows the Courant condition:",
        "El rozamiento se trata de forma implícita, para ser estable en agua poco profunda, y el paso de tiempo sigue la condición de Courant:")
    b.eq("friction", "cfl")
    b.where(f"{_v('η')} = {_v('h')} + {_v('z', 'b')}: nível da água; {_v('q')} = ({_v('hu')}, {_v('hv')}). Com 5 m de água e células de 2 m, o passo é de cerca de 0.14 s. As velocidades em água muito rasa seguem {_r('kurganov07')}, e em cada passo {_v('q')} é alisado com as faces vizinhas (pesos 0.1, 0.8, 0.1). As mesmas equações correm em CPU e GPU, a partir de {_a(FLUXOS_CORE, 'um único ficheiro de código')}.",
            f"{_v('η')} = {_v('h')} + {_v('z', 'b')}: water level; {_v('q')} = ({_v('hu')}, {_v('hv')}). With 5 m of water and 2 m cells, the step is about 0.14 s. Velocities in very shallow water follow {_r('kurganov07')}, and in each step {_v('q')} is smoothed with the neighbouring faces (weights 0.1, 0.8, 0.1). The same equations run on CPU and GPU, from {_a(FLUXOS_CORE, 'a single source file')}.",
            f"{_v('η')} = {_v('h')} + {_v('z', 'b')}: nivel del agua; {_v('q')} = ({_v('hu')}, {_v('hv')}). Con 5 m de agua y celdas de 2 m, el paso es de unos 0.14 s. Las velocidades en agua muy somera siguen {_r('kurganov07')}, y en cada paso {_v('q')} se suaviza con las caras vecinas (pesos 0.1, 0.8, 0.1). Las mismas ecuaciones corren en CPU y GPU, desde {_a(FLUXOS_CORE, 'un único archivo de código')}.")
    b.h("As duas malhas", "The two grids", "Las dos mallas")
    b.table(["", ("Principal: 2 m", "Main: 2 m", "Principal: 2 m"), ("Reserva: 20 m", "Backup: 20 m", "Reserva: 20 m")], [
        [("Terreno", "Terrain", "Terreno"),
         (f"LiDAR da {_a('https://cdd.dgterritorio.gov.pt', 'DGT')}, 0.5 m, maio de 2024, só terreno; média a 2 m", f"{_a('https://cdd.dgterritorio.gov.pt', 'DGT')} LiDAR, 0.5 m, May 2024, bare ground; averaged to 2 m", f"LiDAR de la {_a('https://cdd.dgterritorio.gov.pt', 'DGT')}, 0.5 m, mayo de 2024, solo terreno; media a 2 m"),
         (f"{_r('glo30')}, 30 m; inclui árvores e edifícios", f"{_r('glo30')}, 30 m; includes trees and buildings", f"{_r('glo30')}, 30 m; incluye árboles y edificios")],
        [("Células", "Cells", "Celdas"), _n("2015 × 2015 = 4 060 225"), _n("300 × 300 = 90 000")],
        [("Área", "Area", "Área"), "4.03 × 4.03 km", "6 × 6 km"],
        [("Projeção", "Projection", "Proyección"), "EPSG:32629 (UTM 29N)", "EPSG:32629 (UTM 29N)"],
        [("Leito do rio", "River bed", "Lecho del río"), ("plano, −3 m (não há levantamento)", "flat, −3 m (no survey exists)", "plano, −3 m (no hay levantamiento)"), ("plano, −3 m (não há levantamento)", "flat, −3 m (no survey exists)", "plano, −3 m (no hay levantamiento)")],
        [("Entrada do rio", "River inflow", "Entrada del río"), ("numa célula, a montante da cidade", "in one cell, upstream of the town", "en una celda, aguas arriba de la ciudad"), ("numa célula, a montante da cidade", "in one cell, upstream of the town", "en una celda, aguas arriba de la ciudad")],
        [("Lado do estuário", "Estuary side", "Lado del estuario"), ("nível da maré, 126 m do lado oeste", "tide level, 126 m of the west side", "nivel de la marea, 126 m del lado oeste"), ("nível da maré, no lado do estuário", "tide level, on the estuary side", "nivel de la marea, en el lado del estuario")],
        [("Outros lados", "Other sides", "Otros lados"), ("a água sai livremente", "water leaves freely", "el agua sale libremente"), ("a água sai livremente", "water leaves freely", "el agua sale libremente")],
        [("Período", "Period", "Período"), ("24 h de arranque + 72 h", "24 h warm-up + 72 h", "24 h de arranque + 72 h"), ("24 h de arranque + 120 h", "24 h warm-up + 120 h", "24 h de arranque + 120 h")],
        [("Resultados gravados", "Results saved", "Resultados guardados"), ("a cada 15 min", "every 15 min", "cada 15 min"), ("a cada 15 min", "every 15 min", "cada 15 min")],
        [("Onde corre", "Where it runs", "Dónde se ejecuta"), ("supercomputador Deucalion", "Deucalion supercomputer", "supercomputador Deucalion"), ("servidor da Universidade de Évora", "University of Évora server", "servidor de la Universidad de Évora")],
    ], "cmp")
    b.h("Comparação com a estação da cidade", "Comparison with the town gauge", "Comparación con la estación de la ciudad")
    b.p("O nível do modelo de 2 m foi comparado com o medido, de hora a hora, na estação 23F/01H da APA, nas 36 previsões feitas entre 8 e 20 de dezembro de 2026 (até 72 h cada):",
        "The level of the 2 m model was compared with the hourly level measured at APA gauge 23F/01H, in the 36 forecasts made between 8 and 20 December 2026 (up to 72 h each):",
        "El nivel del modelo de 2 m se comparó con el medido, hora a hora, en la estación 23F/01H de la APA, en las 36 previsiones hechas entre el 8 y el 20 de diciembre de 2026 (hasta 72 h cada una):")
    b.table([("O quê", "What", "Qué"), ("Erro (RMSE)", "Error (RMSE)", "Error (RMSE)"), ("Desvio médio", "Mean offset", "Desviación media")], [
        [("Nível de hora a hora, todas as previsões", "Hourly level, all forecasts", "Nivel hora a hora, todas las previsiones"), "0.14 m", "−0.06 m"],
        [("Melhor e pior previsão", "Best and worst forecast", "Mejor y peor previsión"), ("0.10 e 0.16 m", "0.10 and 0.16 m", "0.10 y 0.16 m"), ("−0.09 a −0.02 m", "−0.09 to −0.02 m", "−0.09 a −0.02 m")],
        [("Preia-mares", "High waters", "Pleamares"), "0.06 m", "+0.04 m"]], "narrow")
    b.p("<strong>Isto testa sobretudo a maré, não uma cheia.</strong> A ponta de caudal prevista ficou entre 3 e 188 m³/s, e nessa gama o nível na cidade segue a maré, cuja conversão é ajustada a esta mesma estação. Nenhuma cheia real foi ainda comparada com o modelo.",
        "<strong>This mostly tests the tide, not a flood.</strong> The forecast peak flow was between 3 and 188 m³/s, and in that range the level in the town follows the tide, whose conversion is fitted to this same gauge. No real flood has been compared with the model yet.",
        "<strong>Esto prueba sobre todo la marea, no una crecida.</strong> La punta de caudal prevista estuvo entre 3 y 188 m³/s, y en esa gama el nivel en la ciudad sigue la marea, cuya conversión se ajusta a esta misma estación. Todavía no se ha comparado ninguna crecida real con el modelo.")
    b.close()


def _view(b: _B) -> None:
    rjs = REPO + "/blob/operational-alcacer/src/floodcast/operational/fluxos_web/realistic.js"
    rpy = REPO + "/blob/operational-alcacer/tools/build_realistic.py"
    osm = _a("https://www.openstreetmap.org/copyright", "OpenStreetMap")
    esri = _a("https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9", "Esri World Imagery")
    b.open("m-view", ("Terreno e vista 3D", "Terrain and 3D view", "Terreno y vista 3D"),
           ("Terreno, edifícios e a vista 3D", "Terrain, buildings and the 3D view", "Terreno, edificios y la vista 3D"))
    b.p("Esta secção separa o que é calculado do que é desenhado. A água (profundidade, extensão e velocidade) vem do FLUXOS; o terreno vem do LiDAR; casas, fachadas, telhados e árvores da vista 3D são desenhados para ajudar a reconhecer o local.",
        "This section separates what is computed from what is drawn. The water (depth, extent and speed) comes from FLUXOS; the terrain comes from LiDAR; the houses, fronts, roofs and trees of the 3D view are drawn to help you recognise the place.",
        "Esta sección separa lo que se calcula de lo que se dibuja. El agua (profundidad, extensión y velocidad) viene de FLUXOS; el terreno viene del LiDAR; las casas, fachadas, tejados y árboles de la vista 3D se dibujan para ayudar a reconocer el lugar.")
    b.h("O terreno do modelo de 2 m", "The terrain of the 2 m model", "El terreno del modelo de 2 m")
    b.ul(("Modelo digital do terreno (MDT) LiDAR da DGT, 0.5 m, levantamento de maio de 2024: só o chão, sem edifícios nem vegetação. Média de 4 × 4 pontos para cada célula de 2 m; as poucas falhas nas bordas (cerca de 1.5 % das células) tomam o valor da célula LiDAR mais próxima.",
          "DGT LiDAR digital terrain model (DTM), 0.5 m, survey of May 2024: bare ground only, without buildings or vegetation. Each 2 m cell is the mean of 4 × 4 points; the few gaps at the edges (about 1.5 % of the cells) take the value of the nearest LiDAR cell.",
          "Modelo digital del terreno (MDT) LiDAR de la DGT, 0.5 m, levantamiento de mayo de 2024: solo el suelo, sin edificios ni vegetación. Cada celda de 2 m es la media de 4 × 4 puntos; los pocos huecos en los bordes (cerca del 1.5 % de las celdas) toman el valor de la celda LiDAR más cercana."),
         ("O LiDAR não mede debaixo de água: o leito do Sado é posto a −3 m, plano, porque não existe levantamento do fundo.",
          "LiDAR does not measure under water: the Sado bed is set flat at −3 m, because no survey of the bed exists.",
          "El LiDAR no mide bajo el agua: el lecho del Sado se pone a −3 m, plano, porque no existe levantamiento del fondo."),
         ("As cotas entram no modelo somadas de 10 m (o FLUXOS precisa de cotas positivas); os mapas e a vista mostram-nas já corrigidas.",
          "Elevations enter the model raised by 10 m (FLUXOS needs positive elevations); the maps and the view show them corrected.",
          "Las cotas entran en el modelo sumadas 10 m (FLUXOS necesita cotas positivas); los mapas y la vista las muestran ya corregidas."),
         ("<strong>Os edifícios não são obstáculos no modelo:</strong> a água pode passar onde há casas. Na vista 3D a parte das paredes abaixo da água fica escondida pela superfície da água calculada.",
          "<strong>Buildings are not obstacles in the model:</strong> water can pass where there are houses. In the 3D view the part of a wall below the water is hidden by the computed water surface.",
          "<strong>Los edificios no son obstáculos en el modelo:</strong> el agua puede pasar donde hay casas. En la vista 3D la parte de las paredes bajo el agua queda oculta por la superficie del agua calculada."))
    b.h("Como a água é mostrada", "How the water is shown", "Cómo se muestra el agua")
    b.ul(("A vista lê o resultado do FLUXOS de hora a hora (73 imagens para 72 h no modelo de 2 m): profundidade e velocidade em cada célula de 2 m. Entre duas horas a água é interpolada no tempo.",
          "The view reads the FLUXOS result every hour (73 frames for 72 h with the 2 m model): depth and speed in each 2 m cell. Between two hours the water is interpolated in time.",
          "La vista lee el resultado de FLUXOS cada hora (73 imágenes para 72 h con el modelo de 2 m): profundidad y velocidad en cada celda de 2 m. Entre dos horas el agua se interpola en el tiempo."),
         ("A profundidade é guardada em 256 níveis entre 0 e a profundidade máxima do cenário (com 4.7 m, um nível vale cerca de 2 cm).",
          "Depth is stored in 256 levels between 0 and the scenario’s maximum depth (with 4.7 m, one level is about 2 cm).",
          "La profundidad se guarda en 256 niveles entre 0 y la profundidad máxima del escenario (con 4.7 m, un nivel vale unos 2 cm)."),
         ("A superfície da água = terreno + profundidade, desenhada na malha do modelo mostrado (2 m, 6 m nos telemóveis; 20 m quando o site mostra o modelo de reserva, por exemplo durante a manutenção do Deucalion). Uma película com menos de 5 cm junto a água estável é desenhada seca e o nível da água vizinha é prolongado até à margem, para a água não parecer subir as margens ou as paredes.",
          "The water surface = terrain + depth, drawn on the mesh of the model shown (2 m, 6 m on phones; 20 m when the site shows the backup model, for example during Deucalion maintenance). A film of less than 5 cm next to steady water is drawn dry and the neighbouring water level is carried out to the bank, so the water does not seem to climb banks or walls.",
          "La superficie del agua = terreno + profundidad, dibujada en la malla del modelo mostrado (2 m, 6 m en los móviles; 20 m cuando el sitio muestra el modelo de reserva, por ejemplo durante el mantenimiento de Deucalion). Una película de menos de 5 cm junto a agua estable se dibuja seca y el nivel del agua vecina se prolonga hasta la orilla, para que el agua no parezca subir por las orillas o las paredes."),
         ("A ondulação da superfície anda na direção e à velocidade calculadas pelo FLUXOS. As gotas e os anéis de chuva só aparecem quando a previsão tem chuva sobre Alcácer do Sal.",
          "The ripples on the surface move in the direction and at the speed computed by FLUXOS. Raindrops and rain rings only appear when the forecast has rain over Alcácer do Sal.",
          "Las ondulaciones de la superficie se mueven en la dirección y a la velocidad calculadas por FLUXOS. Las gotas y los anillos de lluvia solo aparecen cuando la previsión tiene lluvia sobre Alcácer do Sal."),
         ("As paredes escurecem até ao nível da água calculado nesse ponto, como uma marca de molhado.",
          "Walls darken up to the water level computed at that point, like a wet mark.",
          "Las paredes se oscurecen hasta el nivel del agua calculado en ese punto, como una marca de mojado."))
    b.h("O que é desenhado", "What is drawn", "Qué se dibuja")
    b.table([("Elemento", "Element", "Elemento"), ("Fonte", "Source", "Fuente"), ("Medido ou desenhado", "Measured or drawn", "Medido o dibujado")], [
        [("Contorno dos edifícios", "Building outlines", "Contorno de los edificios"), (f"{osm}, 2\u202f544 edifícios", f"{osm}, 2,544 buildings", f"{osm}, 2\u202f544 edificios"), ("medido (mapeado)", "measured (mapped)", "medido (cartografiado)")],
        [("Altura dos edifícios", "Building heights", "Altura de los edificios"), ("11 com altura no OpenStreetMap; os outros estimados entre 4.2 e 10 m, mais altos nos edifícios grandes", "11 with a height in OpenStreetMap; the others estimated between 4.2 and 10 m, taller for large buildings", "11 con altura en OpenStreetMap; los demás estimados entre 4.2 y 10 m, más altos en los edificios grandes"), ("estimado", "estimated", "estimado")],
        [("Telhados", "Roofs", "Tejados"), ("telhado de quatro águas em telha (inclinação 0.40, beiral de 0.38 m); edifícios com mais de 900 m² com cobertura plana; cor tirada dos píxeis de telha da imagem de satélite", "hipped tiled roof (slope 0.40, 0.38 m eaves); buildings over 900 m² with a flat roof; colour taken from the tile-coloured pixels of the satellite picture", "tejado a cuatro aguas de teja (pendiente 0.40, alero de 0.38 m); edificios de más de 900 m² con cubierta plana; color tomado de los píxeles de teja de la imagen de satélite"), ("desenhado", "drawn", "dibujado")],
        [("Fachadas", "House fronts", "Fachadas"), ("estilo das fotografias da vila (Wikimedia Commons): reboco quase sempre branco, alguns em creme, ocre, rosa, lilás, verde ou cinzento; barras, cunhais e cornijas pintados (azul, amarelo, cinzento); janelas com molduras, caixilhos verdes, brancos ou castanhos e varandas de ferro; vãos a cada ~2.9 m, pisos de 3.05 m; a cor de cada casa é escolhida ao acaso nestas proporções; chaminés alentejanas brancas", "style of the photographs of the town (Wikimedia Commons): plaster nearly always white, some cream, ochre, pink, lilac, green or grey; painted bases, corner quoins and cornices (blue, yellow, grey); framed windows with green, white or brown joinery and iron balconies; a bay every ~2.9 m, 3.05 m floors; each house's colours are picked at random in these proportions; white Alentejo chimneys", "estilo de las fotografías de la villa (Wikimedia Commons): revoque casi siempre blanco, algunos crema, ocre, rosa, lila, verde o gris; zócalos, esquinas y cornisas pintados (azul, amarillo, gris); ventanas enmarcadas, carpintería verde, blanca o marrón y balcones de hierro; un vano cada ~2.9 m, pisos de 3.05 m; los colores de cada casa se eligen al azar en estas proporciones; chimeneas alentejanas blancas"), ("desenhado (estilo geral, não casa a casa)", "drawn (general style, not house by house)", "dibujado (estilo general, no casa por casa)")],
        [("Pontes", "Bridges", "Puentes"), ("ponte pedonal (2001, atirantada), ponte rodoviária basculante da EN 120, ponte ferroviária de 1925 (treliças), pontes do IC1 e da A2: traçado do OpenStreetMap, pilares, torres e mastros vistos na imagem de satélite, forma e cores de fotografias (Wikimedia Commons, Infraestruturas de Portugal, webcam da vila); o modelo de terreno LiDAR não tem pontes", "footbridge (2001, cable-stayed), EN 120 bascule road bridge, 1925 railway truss bridge, IC1 and A2 bridges: line from OpenStreetMap, piers, towers and masts seen on the satellite picture, shape and colours from photographs (Wikimedia Commons, Infraestruturas de Portugal, the town webcam); the LiDAR terrain has no bridges", "puente peatonal (2001, atirantado), puente basculante de la EN 120, puente ferroviario de 1925 (celosías), puentes del IC1 y de la A2: trazado de OpenStreetMap, pilas, torres y mástiles vistos en la imagen de satélite, forma y colores de fotografías (Wikimedia Commons, Infraestruturas de Portugal, la webcam de la villa); el terreno LiDAR no tiene puentes"), ("posição medida, forma desenhada; alturas do tabuleiro estimadas", "position measured, shape drawn; deck heights estimated", "posición medida, forma dibujada; alturas del tablero estimadas")],
        [("Monumentos", "Monuments", "Monumentos"), ("igrejas (Santiago com duas torres e coruchéus bolbosos; Santa Maria do Castelo com torre e coruchéu piramidal; cunhais de pedra), Torre do Relógio, muralhas do castelo em taipa com merlões e torres: contornos e linhas do OpenStreetMap, forma e cores de fotografias da Wikimedia Commons", "churches (Santiago with twin towers and bell-shaped caps; Santa Maria do Castelo with a tower and pyramid spire; stone quoins), the clock tower, the rammed-earth castle walls with merlons and towers: outlines and lines from OpenStreetMap, shape and colours from Wikimedia Commons photographs", "iglesias (Santiago con dos torres y chapiteles bulbosos; Santa Maria do Castelo con torre y chapitel piramidal; esquinas de piedra), Torre del Reloj, murallas del castillo de tapial con merlones y torres: contornos y líneas de OpenStreetMap, forma y colores de fotografías de Wikimedia Commons"), ("posição medida, forma desenhada", "position measured, shape drawn", "posición medida, forma dibujada")],
        [("Ruas", "Streets", "Calles"), ("linhas e tipos do OpenStreetMap (838 vias); pavimento pela etiqueta surface ou pelo tipo: asfalto com marcas nas estradas, cubos de granito no centro histórico, calçada branca nas ruas pedonais, escadas e passeios, terra nos caminhos; lancis e passeios nas ruas da vila", "lines and types from OpenStreetMap (838 ways); surface from the surface tag or the street type: asphalt with markings on roads, granite setts in the old town, white calçada on pedestrian streets, steps and pavements, earth on tracks; kerbs and pavements on town streets", "líneas y tipos de OpenStreetMap (838 vías); pavimento según la etiqueta surface o el tipo: asfalto con marcas en las carreteras, adoquín de granito en el centro histórico, calzada blanca en calles peatonales, escaleras y aceras, tierra en los caminos; bordillos y aceras en las calles de la villa"), ("traçado medido, largura e pavimento estimados", "line measured, width and surface estimated", "trazado medido, ancho y pavimento estimados")],
        [("Cor da água e do céu", "Water and sky colour", "Color del agua y del cielo"), ("calibradas pela webcam da vila: água verde-acinzentada e céu azul em tempo seco; céu encoberto quando a previsão tem chuva; água barrenta quando o caudal previsto do Sado sobe (de 40 a 400 m³/s)", "matched to the town webcam: grey-green water and blue sky in dry weather; overcast sky when the forecast has rain; muddy water when the forecast Sado flow rises (from 40 to 400 m³/s)", "ajustados con la webcam de la villa: agua verde grisácea y cielo azul con tiempo seco; cielo cubierto cuando la previsión tiene lluvia; agua turbia cuando sube el caudal previsto del Sado (de 40 a 400 m³/s)"), ("desenhado, guiado pela previsão", "drawn, driven by the forecast", "dibujado, guiado por la previsión")],
        [("Árvores", "Trees", "Árboles"), (f"posição e tamanho da copa a partir das manchas verde-escuras da imagem de satélite ({esri}, píxeis de 0.67 m), fora dos edifícios e do leito do rio; cerca de 66\u202f000", f"position and crown size from the dark-green patches of the satellite picture ({esri}, 0.67 m pixels), outside buildings and the river bed; about 66,000", f"posición y tamaño de la copa a partir de las manchas verde oscuro de la imagen de satélite ({esri}, píxeles de 0.67 m), fuera de los edificios y del lecho del río; unos 66\u202f000"), ("posição medida, forma desenhada", "position measured, shape drawn", "posición medida, forma dibujada")],
        [("Chão", "Ground", "Suelo"), (f"imagem de satélite ({esri}) sobre o relevo LiDAR, tons ajustados a um dia encoberto", f"satellite picture ({esri}) over the LiDAR relief, tones adjusted to an overcast day", f"imagen de satélite ({esri}) sobre el relieve LiDAR, tonos ajustados a un día nublado"), ("medido", "measured", "medido")],
        [("Céu, luz e reflexos", "Sky, light and reflections", "Cielo, luz y reflejos"), ("céu encoberto e neblina; a água reflete a cidade num espelho ao nível da água mais próxima do observador; a luz segue a hora da simulação", "overcast sky and haze; the water mirrors the town at the level of the water nearest the viewer; the light follows the time of the simulation", "cielo nublado y neblina; el agua refleja la ciudad en un espejo al nivel del agua más cercana al observador; la luz sigue la hora de la simulación"), ("desenhado", "drawn", "dibujado")],
    ])
    b.p("Por isso, <strong>não use a vista 3D para ler a altura da água numa porta</strong>: use o mapa de profundidade. Um aviso no canto da vista lembra isto o tempo todo.",
        "So <strong>do not use the 3D view to read the water height at a door</strong>: use the depth map. A note in the corner of the view says this the whole time.",
        "Por eso, <strong>no use la vista 3D para leer la altura del agua en una puerta</strong>: use el mapa de profundidad. Un aviso en la esquina de la vista lo recuerda todo el tiempo.")
    b.h("Desempenho", "Performance", "Rendimiento")
    b.p(f"A cena desenhada (edifícios em blocos de 200 m e posições das árvores) é preparada uma vez para cada malha (2 m e 20 m), não em cada previsão ({_a(rpy, 'build_realistic.py')}), e são cerca de 5 MB descarregados uma só vez. O desenho corre no navegador, em WebGL ({_a(rjs, 'realistic.js')}): as árvores têm quatro níveis de detalhe consoante a distância. As lojas, cafés, restaurantes, bancos, farmácias e o mercado estão onde o OpenStreetMap os coloca, com o seu nome verdadeiro na tabuleta; o aspeto das montras, toldos e esplanadas é desenhado, tal como os carros nos parques de estacionamento e os candeeiros. Na vila, o chão, as ruas e os telhados levam a imagem vista de cima da DGT (OrtoSat 2023, 25 cm). Nos computadores o sol projeta as sombras das casas e das árvores; a força do sol, as sombras das nuvens, a neblina e o piso molhado seguem a chuva prevista, e a margem da água é calculada em cada píxel, onde o nível da água previsto encontra o terreno. Nos telemóveis não há espelho nem sombras projetadas, e desenham-se menos árvores e edifícios. Se o aparelho ficar lento demais, a vista volta à forma simples, sem edifícios desenhados.",
        f"The drawn scene (buildings in 200 m blocks and tree positions) is prepared once for each grid (2 m and 20 m), not for each forecast ({_a(rpy, 'build_realistic.py')}), and is about 5 MB downloaded once. Drawing runs in the browser, in WebGL ({_a(rjs, 'realistic.js')}): trees have four levels of detail by distance. Shops, cafés, restaurants, banks, pharmacies and the market stand where OpenStreetMap places them, with their real names on the signs; the look of the shop windows, awnings and terraces is drawn, as are the cars in the car parks and the street lamps. In the town, the ground, streets and roofs carry the DGT picture from above (OrtoSat 2023, 25 cm). On computers the sun casts the shadows of houses and trees; the strength of the sun, cloud shadows, mist and wet ground follow the forecast rain, and the water's edge is worked out for every pixel, where the forecast water level meets the ground. Phones get no mirror and no cast shadows, and fewer trees and buildings. If the device becomes too slow, the view returns to the plain form, without drawn buildings.",
        f"La escena dibujada (edificios en bloques de 200 m y posiciones de los árboles) se prepara una vez para cada malla (2 m y 20 m), no en cada previsión ({_a(rpy, 'build_realistic.py')}), y son unos 5 MB descargados una sola vez. El dibujo se ejecuta en el navegador, en WebGL ({_a(rjs, 'realistic.js')}): los árboles tienen cuatro niveles de detalle según la distancia. Las tiendas, cafés, restaurantes, bancos, farmacias y el mercado están donde OpenStreetMap los sitúa, con su nombre real en el letrero; el aspecto de los escaparates, toldos y terrazas está dibujado, igual que los coches en los aparcamientos y las farolas. En la villa, el suelo, las calles y los tejados llevan la imagen vista desde arriba de la DGT (OrtoSat 2023, 25 cm). En los ordenadores el sol proyecta las sombras de las casas y los árboles; la fuerza del sol, las sombras de las nubes, la neblina y el suelo mojado siguen la lluvia prevista, y la orilla del agua se calcula en cada píxel, donde el nivel del agua previsto se encuentra con el terreno. En los móviles no hay espejo ni sombras proyectadas, y se dibujan menos árboles y edificios. Si el dispositivo se vuelve demasiado lento, la vista vuelve a la forma simple, sin edificios dibujados.")
    b.close()


def _impact(b: _B) -> None:
    b.open("m-impact", ("Níveis", "Levels", "Niveles"), ("Níveis de alerta, perigosidade e impactos", "Alert levels, hazard and impacts", "Niveles de alerta, peligrosidad e impactos"))
    b.p("O nível publicado é o do cenário central: a ponta do caudal em Alcácer do Sal comparada com três limites. A chuva é comparada à parte, como primeiro sinal.",
        "The published level is that of the central scenario: the peak flow at Alcácer do Sal against three limits. Rain is checked separately, as a first signal.",
        "El nivel publicado es el del escenario central: la punta del caudal en Alcácer do Sal frente a tres límites. La lluvia se compara aparte, como primera señal.")
    b.table([("Nível", "Level", "Nivel"), ("Caudal (m³/s)", "Flow (m³/s)", "Caudal (m³/s)"), ("Chuva 24 h (mm)", "Rain 24 h (mm)", "Lluvia 24 h (mm)"), "48 h (mm)", "72 h (mm)", ("24 h numa sub-bacia (mm)", "24 h in one sub-basin (mm)", "24 h en una subcuenca (mm)")], [
        [("Vigilância", "Watch", "Vigilancia"), "150", "15", "18", "20", "25"], [("Aviso", "Warning", "Aviso"), "400", "35", "45", "55", "50"], [("Alerta", "Alert", "Alerta"), "800", "–", "–", "–", "–"]], "nums")
    b.p("<strong>Todos estes limites são provisórios.</strong> Ainda não foram acertados com as autoridades nem com cheias passadas.",
        "<strong>All of these limits are provisional.</strong> They have not yet been agreed with the authorities or checked against past floods.",
        "<strong>Todos estos límites son provisionales.</strong> Aún no se han acordado con las autoridades ni contrastado con crecidas pasadas.")
    b.h("Perigosidade", "Hazard", "Peligrosidad")
    b.p(f"Em cada célula e a cada 15 min, a profundidade {_v('D')} e a velocidade {_v('V')} dão uma classe de H1 a H6 ({_r('aidr17')}, as mesmas do <i>Australian Rainfall and Runoff</i> 2019). O mapa mostra a mais alta do período.",
        f"In every cell and every 15 min, depth {_v('D')} and speed {_v('V')} give a class from H1 to H6 ({_r('aidr17')}, the same as in <i>Australian Rainfall and Runoff</i> 2019). The map shows the highest of the period.",
        f"En cada celda y cada 15 min, la profundidad {_v('D')} y la velocidad {_v('V')} dan una clase de H1 a H6 ({_r('aidr17')}, las mismas que en <i>Australian Rainfall and Runoff</i> 2019). El mapa muestra la más alta del período.")
    b.table([("Classe", "Class", "Clase"), _v("D") + " ≤ (m)", _v("V") + " ≤ (m/s)", _v("D") + " × " + _v("V") + " ≤ (m²/s)", ("Perigo para", "Dangerous for", "Peligroso para")], [
        ["H1", "0.3", "2.0", "0.3", ("seguro em geral", "generally safe", "seguro en general")],
        ["H2", "0.5", "2.0", "0.6", ("veículos pequenos", "small vehicles", "vehículos pequeños")],
        ["H3", "1.2", "2.0", "0.6", ("veículos, crianças e idosos", "vehicles, children and the elderly", "vehículos, niños y personas mayores")],
        ["H4", "2.0", "2.0", "1.0", ("pessoas e veículos", "people and vehicles", "personas y vehículos")],
        ["H5", "4.0", "4.0", "4.0", ("edifícios vulneráveis", "vulnerable buildings", "edificios vulnerables")],
        ["H6", ("acima", "above", "por encima"), ("acima", "above", "por encima"), ("acima", "above", "por encima"), ("todos os edifícios", "all buildings", "todos los edificios")]], "nums")
    b.h("Impactos", "Impacts", "Impactos")
    b.p(f"Edifícios, estradas e equipamentos do {_a('https://www.openstreetmap.org/copyright', 'OpenStreetMap')} são cruzados com a profundidade máxima: inundado a partir de 0.10 m, estrada intransitável a partir de 0.30 m, água funda a partir de 0.50 m. O rio e 20 m de margem não contam como inundação.",
        f"Buildings, roads and facilities from {_a('https://www.openstreetmap.org/copyright', 'OpenStreetMap')} are crossed with the maximum depth: flooded from 0.10 m, road impassable from 0.30 m, deep water from 0.50 m. The river and 20 m of bank do not count as flooding.",
        f"Edificios, carreteras y equipamientos de {_a('https://www.openstreetmap.org/copyright', 'OpenStreetMap')} se cruzan con la profundidad máxima: inundado desde 0.10 m, carretera intransitable desde 0.30 m, agua profunda desde 0.50 m. El río y 20 m de orilla no cuentan como inundación.")
    ms = _a("https://github.com/microsoft/GlobalMLBuildingFootprints", "Microsoft")
    b.p(f"Os edifícios que faltam no OpenStreetMap foram acrescentados a partir de contornos detetados em imagens de satélite ({ms}). A utilização provável vem do OpenStreetMap ou da carta de uso do solo.",
        f"Buildings missing from OpenStreetMap were added from outlines detected on satellite images ({ms}). The likely use comes from OpenStreetMap or the land-use map.",
        f"Los edificios que faltan en OpenStreetMap se añadieron a partir de contornos detectados en imágenes de satélite ({ms}). El uso probable viene de OpenStreetMap o del mapa de usos del suelo.")
    er = _a("https://e-redes.opendatasoft.com/", "E-REDES")
    b.p(f"Os postos de transformação elétrica vêm do Portal Open Data da {er} (CC BY 4.0). Os caminhos rurais são contados à parte das estradas. Os lares de idosos ainda não estão incluídos.",
        f"Electrical transformer stations come from the {er} Open Data Portal (CC BY 4.0). Farm tracks are counted apart from roads. Care homes are not included yet.",
        f"Los centros de transformación eléctrica vienen del Portal Open Data de {er} (CC BY 4.0). Los caminos rurales se cuentan aparte de las carreteras. Las residencias de mayores aún no están incluidas.")
    cos = _a("https://www.dgterritorio.gov.pt/", "DGT")
    b.p(f"A área com água é também repartida por uso do solo, com a carta COS 2025 da {cos}: cada célula do modelo recebe a classe do seu centro. Os arrozais têm linha própria, porque são alagados de propósito durante parte do ano.",
        f"The area with water is also split by land use, with the COS 2025 map of {cos}: each model cell takes the class at its centre. Rice fields have their own row, because they are flooded on purpose for part of the year.",
        f"La superficie con agua se reparte también por uso del suelo, con el mapa COS 2025 de la {cos}: cada celda del modelo toma la clase de su centro. Los arrozales tienen fila propia, porque se inundan a propósito durante parte del año.")
    b.close()


def _hpc(b: _B) -> None:
    b.open("m-hpc", ("Deucalion", "Deucalion", "Deucalion"), ("Computação: o supercomputador Deucalion", "Computing: the Deucalion supercomputer", "Computación: el supercomputador Deucalion"))
    b.p(f"O modelo de 2 m corre no {_a(DEUCALION, 'Deucalion')}, o supercomputador português da rede europeia {_a(EUROHPC, 'EuroHPC')}, instalado em Guimarães. Cada cenário usa uma GPU NVIDIA A100 de 40 GB ({_a(DEUCALION_DOC, 'características da máquina')}).",
        f"The 2 m model runs on {_a(DEUCALION, 'Deucalion')}, the Portuguese supercomputer of the European {_a(EUROHPC, 'EuroHPC')} network, installed in Guimarães. Each scenario uses one 40 GB NVIDIA A100 GPU ({_a(DEUCALION_DOC, 'technical description of the machine')}).",
        f"El modelo de 2 m se ejecuta en {_a(DEUCALION, 'Deucalion')}, el supercomputador portugués de la red europea {_a(EUROHPC, 'EuroHPC')}, instalado en Guimarães. Cada escenario usa una GPU NVIDIA A100 de 40 GB ({_a(DEUCALION_DOC, 'características de la máquina')}).")
    b.table([("Cálculo", "Calculation", "Cálculo"), ("Máquina", "Machine", "Máquina"), ("Tempo por cenário", "Time per scenario", "Tiempo por escenario")], [
        [("FLUXOS 2 m, 96 h simuladas", "FLUXOS 2 m, 96 h simulated", "FLUXOS 2 m, 96 h simuladas"), ("Deucalion, 1 GPU A100", "Deucalion, 1 A100 GPU", "Deucalion, 1 GPU A100"), ("cerca de 10 min", "about 10 min", "unos 10 min")],
        [("O mesmo, sem GPU livre", "The same, when no GPU is free", "Lo mismo, sin GPU libre"), ("Deucalion, 1 nó de 128 núcleos", "Deucalion, 1 node with 128 cores", "Deucalion, 1 nodo de 128 núcleos"), ("40 a 75 min", "40 to 75 min", "40 a 75 min")],
        [("FLUXOS 20 m, 144 h simuladas", "FLUXOS 20 m, 144 h simulated", "FLUXOS 20 m, 144 h simuladas"), ("servidor da Universidade de Évora", "University of Évora server", "servidor de la Universidad de Évora"), ("cerca de 1.5 h, os três em paralelo", "about 1.5 h, all three in parallel", "unas 1.5 h, los tres en paralelo")],
    ])
    b.p("O resto da cadeia (chuva, SUMMA, mizuRoute, maré, mapas e este site) corre sempre no servidor da universidade. Assim há previsão mesmo quando o Deucalion está em manutenção.",
        "The rest of the chain (rain, SUMMA, mizuRoute, tide, maps and this site) always runs on the university server, so there is a forecast even when Deucalion is under maintenance.",
        "El resto de la cadena (lluvia, SUMMA, mizuRoute, marea, mapas y este sitio) se ejecuta siempre en el servidor de la universidad. Así hay previsión incluso cuando Deucalion está en mantenimiento.")
    b.close()


def _funding(b: _B, prefix: str) -> None:
    b.open("m-funding", ("Financiamento", "Funding", "Financiación"), ("Financiamento", "Funding", "Financiación"))
    b.p(f"Este sistema é desenvolvido no projeto <strong>{_a(BURPC_UE, 'BUR_PC')}</strong> – <i>Urbanos Resilientes: Resiliencia y adaptación frente a las inundaciones y el cambio climático</i> (0384_BUR_PC_4_E), cofinanciado pela União Europeia através do programa {_a(POCTEP, 'Interreg VI-A España–Portugal (POCTEP) 2021–2027')}. Decorre de 2026 a 2028.",
        f"This system is developed in the project <strong>{_a(BURPC_UE, 'BUR_PC')}</strong> – <i>Urbanos Resilientes: Resiliencia y adaptación frente a las inundaciones y el cambio climático</i> (0384_BUR_PC_4_E), co-funded by the European Union through the {_a(POCTEP, 'Interreg VI-A España–Portugal (POCTEP) 2021–2027')} programme. It runs from 2026 to 2028.",
        f"Este sistema se desarrolla en el proyecto <strong>{_a(BURPC_UE, 'BUR_PC')}</strong> – <i>Urbanos Resilientes: Resiliencia y adaptación frente a las inundaciones y el cambio climático</i> (0384_BUR_PC_4_E), cofinanciado por la Unión Europea a través del programa {_a(POCTEP, 'Interreg VI-A España–Portugal (POCTEP) 2021–2027')}. Se desarrolla de 2026 a 2028.")
    b.p("É liderado pela Secretaría General de Interior, Emergencias y Protección Civil (Junta de Extremadura). São parceiros a Universidade de Évora, a APA, a ANEPC, a Cruz Roja Española, a Diputación de Cáceres, a Dirección General de Urbanismo, Ordenación del Territorio y Agenda Urbana, o Instituto Politécnico de Beja e a Universidad de Extremadura.",
        "It is led by the Secretaría General de Interior, Emergencias y Protección Civil (Junta de Extremadura). The partners are the University of Évora, APA, ANEPC, Cruz Roja Española, Diputación de Cáceres, Dirección General de Urbanismo, Ordenación del Territorio y Agenda Urbana, Instituto Politécnico de Beja and Universidad de Extremadura.",
        "Lo lidera la Secretaría General de Interior, Emergencias y Protección Civil (Junta de Extremadura). Son socios la Universidad de Évora, la APA, la ANEPC, Cruz Roja Española, la Diputación de Cáceres, la Dirección General de Urbanismo, Ordenación del Territorio y Agenda Urbana, el Instituto Politécnico de Beja y la Universidad de Extremadura.")
    b.p(f"O tempo de cálculo no Deucalion foi atribuído pela {_a('https://www.fct.pt/', 'FCT')}, no concurso de projetos de computação avançada, com a referência 2026.08177.CPCA.A2, através da {_a('https://rnca.fccn.pt/en/', 'Rede Nacional de Computação Avançada')}.",
        f"Computing time on Deucalion was granted by {_a('https://www.fct.pt/', 'FCT')}, in the call for advanced computing projects, under reference 2026.08177.CPCA.A2, through the {_a('https://rnca.fccn.pt/en/', 'National Advanced Computing Network')}.",
        f"El tiempo de cálculo en Deucalion fue concedido por la {_a('https://www.fct.pt/', 'FCT')}, en la convocatoria de proyectos de computación avanzada, con la referencia 2026.08177.CPCA.A2, a través de la {_a('https://rnca.fccn.pt/en/', 'Red Nacional de Computación Avanzada')}.")
    b.add(f'<p class="fundimg"><img src="{prefix}assets/logos/burpc_funding_banner.jpg" loading="lazy" '
          'alt="Interreg España–Portugal · Cofinanciado por la Unión Europea / pela União Europeia · BUR_PC"></p>')
    b.close()


def _refs(b: _B) -> None:
    b.open("m-refs", ("Referências", "References", "Referencias"), ("Código e referências", "Code and references", "Código y referencias"))
    b.ul((f"Este sistema, com a configuração e os scripts de calibração: {_a(REPO, 'ue-hydro/bur_pc_floodcast')}", f"This system, with its set-up and calibration scripts: {_a(REPO, 'ue-hydro/bur_pc_floodcast')}", f"Este sistema, con la configuración y los scripts de calibración: {_a(REPO, 'ue-hydro/bur_pc_floodcast')}"),
         (f"FLUXOS: {_a(FLUXOS_SRC, 'ue-hydro/FLUXOS_cpp')}",) * 3,
         (f"SUMMA: {_a(SUMMA_SRC, 'CH-Earth/summa')} · {_a('https://summa.readthedocs.io/en/latest/', 'documentação')}", f"SUMMA: {_a(SUMMA_SRC, 'CH-Earth/summa')} · {_a('https://summa.readthedocs.io/en/latest/', 'documentation')}", f"SUMMA: {_a(SUMMA_SRC, 'CH-Earth/summa')} · {_a('https://summa.readthedocs.io/en/latest/', 'documentación')}"),
         (f"mizuRoute: {_a(MIZU_SRC, 'ESCOMP/mizuRoute')} · {_a('https://mizuroute.readthedocs.io/en/latest/', 'documentação')}", f"mizuRoute: {_a(MIZU_SRC, 'ESCOMP/mizuRoute')} · {_a('https://mizuroute.readthedocs.io/en/latest/', 'documentation')}", f"mizuRoute: {_a(MIZU_SRC, 'ESCOMP/mizuRoute')} · {_a('https://mizuroute.readthedocs.io/en/latest/', 'documentación')}"))
    items = "".join(f'<li>{REFS[k][1]} {_a(REFS[k][2], REFS[k][2].removeprefix("https://doi.org/").removeprefix("https://"))}</li>' for k in REF_ORDER)
    b.add(f'<ol class="reflist">{items}</ol>')
    b.close()


def models_content(i18n, prefix: str = "") -> str:
    """Body of models.html. Starts with its own jump bar, so site._page() adds no wrapper."""
    b = _B(i18n.langs)
    _overview(b)
    _rain(b, prefix)
    _summa(b)
    _route(b)
    _calib(b, prefix)
    _tide(b, prefix)
    _fluxos(b)
    _view(b)
    _impact(b)
    _hpc(b)
    _funding(b, prefix)
    _refs(b)
    links = "".join(f'<a href="#{sid}" data-target="{sid}">{txt}</a>' for sid, txt in b.toc)
    d = date.fromisoformat(SETUP_DATE).strftime("%d/%m/%Y")
    intro = b.t(
        f'Como é calculada a previsão: as equações, as resoluções, os dados, a calibração e os resultados comparados com as medições. Descreve a configuração instalada em {d}. Para uma versão curta, veja <a href="{prefix}about.html">Método e limitações</a>.',
        f'How the forecast is computed: equations, resolutions, data, calibration and results against measurements. It describes the set-up installed on {d}. For a short version, see <a href="{prefix}about.html">Method and limitations</a>.',
        f'Cómo se calcula la previsión: las ecuaciones, las resoluciones, los datos, la calibración y los resultados frente a las mediciones. Describe la configuración instalada el {d}. Para una versión corta, vea <a href="{prefix}about.html">Método y limitaciones</a>.')
    keep = b.t(
        "O modelo de caudal foi calibrado mas não validado, e dá cerca de metade do volume medido nas cheias. O modelo de inundação só foi comparado com a maré, ainda não com uma cheia. Os limites de alerta são provisórios.",
        "The river-flow model has been calibrated but not validated, and gives about half of the measured flood volume. The flood model has only been compared with the tide, not yet with a flood. The alert limits are provisional.",
        "El modelo de caudal se ha calibrado pero no validado, y da cerca de la mitad del volumen medido en las crecidas. El modelo de inundación solo se ha comparado con la marea, aún no con una crecida. Los límites de alerta son provisionales.")
    head = (f'<h1>{b.t(TITLE["pt"], TITLE["en"], TITLE["es"])}</h1><p class="lead">{intro}</p>'
            f'<div class="notice" role="note"><strong>{b.t("O que ter em conta", "What to keep in mind", "Qué tener en cuenta")}</strong>{keep}</div>')
    label = b.plain("Nesta página", "On this page", "En esta página")
    return (f'<nav class="jumpbar" aria-label="{label}"><div class="wrap">{links}</div></nav>'
            f'<div class="wrap page models">{head}{"".join(b.out)}</div>{_SCRIPT}')
