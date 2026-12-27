"""Static public website for the operational flood forecast.

The site is generated only from the files described in
``docs/operational/outputs.md``. Output is plain HTML/CSS/JS with inline SVG
charts (no build step, no cookies, no trackers, no third-party fonts). The only
external requests are Leaflet (cdnjs, pinned + SRI) and OpenStreetMap tiles, and
only when a flood-depth map exists.
"""

from __future__ import annotations

import csv
import html
import json
import os
import re
import shutil
import uuid
from datetime import UTC, datetime
from pathlib import Path

__all__ = ["DEPTH_CLASSES", "LEVELS", "build_site"]

ASSET_DIR = Path(__file__).parent / "site_assets"
MAX_CYCLE_PAGES = 30
COPY_SUFFIXES = {".json", ".csv", ".png", ".geojson", ".html", ".jpg", ".js"}

LEVELS = ("none", "watch", "warning", "alert", "unknown")

# Depth classes (lower m, upper m or None, colour). The hydraulics step should
# render max_depth.png with this ramp so that the map legend is truthful.
DEPTH_CLASSES = (
    (0.1, 0.5, "#9ecae1"),
    (0.5, 1.0, "#4292c6"),
    (1.0, 2.0, "#2171b5"),
    (2.0, None, "#08306b"),
)

# key -> (pt, en)
T: dict[str, tuple[str, str]] = {
    "nav_forecast": ("Previsão", "Forecast"),
    "tagline": ("Previsão experimental de cheias · Rio Sado, Alcácer do Sal", "Experimental flood forecast · Sado river, Alcácer do Sal"),
    "jump": ("Ir para", "Jump to"),
    "j_summary": ("Resumo", "Summary"),
    "j_rain": ("Chuva", "Rainfall"),
    "j_flow": ("Caudal", "River flow"),
    "speed_l": ("Velocidade", "Speed"),
    "speed_pause": ("Pausa", "Pause"),
    "speed_p": ("Os gráficos, os mapas e a animação 3D abaixo mostram todo o período da previsão em movimento, todos sincronizados no mesmo instante "
                "(a linha vertical). Estes botões mudam a velocidade dessa animação: ❚❚ pára, ½× mais devagar, 1× normal (toda a previsão em 30 s), "
                "2× e 4× mais depressa. Para ir a um instante concreto, carregue num gráfico e arraste para a frente ou para trás.",
                "The charts, maps and the 3-D animation below play the whole forecast period, all synchronised on the same moment (the vertical line). "
                "These buttons set the speed of that animation: ❚❚ pauses, ½× slower, 1× normal (whole forecast in 30 s), 2× and 4× faster. "
                "To go to a given moment, press on a chart and drag forwards or backwards."),
    "j_flood": ("Áreas inundadas", "Flooded areas"),
    "j_anim": ("Animação 3D", "3-D animation"),
    "j_official": ("Fontes oficiais", "Official sources"),
    "j_data": ("Dados", "Data"),
    "j_models": ("Modelos", "Models"),
    "kpi_rain": ("Chuva máxima em 72 h (média da bacia)", "Max 72-h rainfall (basin mean)"),
    "kpi_flow": ("Caudal de pico previsto (mediana)", "Forecast peak flow (median)"),
    "kpi_prob": ("Probabilidade de exceder o nível de aviso", "Chance of exceeding the warning flow"),
    "kpi_flood": ("Área inundada (cenário P90)", "Flooded area (P90 scenario)"),
    "kpi_depth": ("profundidade máx. {d} m", "max depth {d} m"),
    "kpi_range": ("intervalo {lo}–{hi} {u}", "range {lo}–{hi} {u}"),
    "kpi_worst": ("Cenário superior (pior plausível)", "Upper scenario (plausible worst)"),
    "ens_band": ("Conjunto multi-fonte P10–P90 (acumulada)", "Multi-source ensemble P10–P90 (cumulative)"),
    "ens_members": ("{n} previsões usadas (acumulada)", "{n} forecasts used (cumulative)"),
    "scn_sel": ("Cenário selecionado", "Selected scenario"),
    "scn_oth": ("Outros cenários", "Other scenarios"),
    "scn_lower": ("Inferior", "Lower"),
    "scn_central": ("Central", "Central"),
    "scn_median": ("Mediana", "Median"),
    "scn_upper": ("Superior", "Upper"),
    "scn_h": ("Cenários de chuva e caudal de ponta", "Rainfall scenarios and peak flow"),
    "scn_col": ("Cenário", "Scenario"),
    "scn_peak_txt": ("Cenário central: pico às {t}. A faixa mostra os cenários inferior e superior.",
                     "Central scenario: peak at {t}. The band spans the lower and upper scenarios."),
    "hydro_p_scn": ("Caudal simulado com três previsões de chuva reais, escolhidas entre todas as disponíveis (P10, P50 e P90 da chuva acumulada) e ordenadas pelo caudal que produzem: inferior, central e superior.",
                    "Flow simulated with three real rainfall forecasts, picked from all available ones (P10, P50 and P90 of cumulative rain) and ranked by the flow they produce: lower, central and upper."),
    "src_tbl_h": ("Estado de cada fonte de previsão de chuva", "Status of each rainfall forecast source"),
    "s12_ctl": ("Cenário mostrado nos gráficos e mapas 1 a 3:", "Scenario shown in charts and maps 1 to 3:"),
    "peak_more": ("Pico previsto e caudal de ponta por cenário", "Forecast peak and peak flow by scenario"),
    "src_h": ("Previsões de chuva utilizadas", "Rainfall forecasts used"),
    "src_p": ("{n} previsões de vários centros meteorológicos, ordenadas pela chuva acumulada na bacia. Os três cenários são previsões reais:",
              "{n} forecasts from several weather centres, ranked by cumulative basin rain. The three scenarios are real forecasts:"),
    "lk_btn": ("Probabilidade", "Likelihood"),
    "lk_vl": ("Muito provável", "Very likely"),
    "lk_l": ("Provável", "Likely"),
    "lk_p": ("Possível", "Possible"),
    "lk_note": ("Muito provável: inundado mesmo no cenário inferior · Provável: no central · Possível: só no superior.",
                "Very likely: flooded even in the lower scenario · Likely: in the central · Possible: only in the upper."),
    "tide_h": ("Nível do mar na foz do Sado (maré + sobrelevação)", "Sea level at the Sado mouth (tide + surge)"),
    "tide_lvl": ("Nível do mar", "Sea level"),
    "j_level": ("Nível do rio", "River level"),
    "wc_h": ("Webcam em direto", "Live webcam"),
    "wc_big": ("Ampliar imagem", "Enlarge image"),
    "wc_close": ("Fechar", "Close"),
    "wc_credit": ("Imagem: webcam {c}", "Image: webcam {c}"),
    "wc_partner": ("em parceria com a Universidade de Évora", "in partnership with the University of Évora"),
    "wc_badge": ("© {c}", "© {c}"),
    "credits_partner": ("Webcam de Alcácer do Sal: {c}, em parceria com o projeto.",
                        "Alcácer do Sal webcam: {c}, in partnership with the project."),
    "wc_upd": ("atualizada às", "updated at"),
    "wc_err": ("imagem indisponível de momento", "image unavailable at the moment"),
    "wc_where": ("Localização da câmara", "Camera location"),
    "wc_where_approx": ("Localização da câmara (aproximada)", "Camera location (approximate)"),
    "lvl_h": ("Nível do rio em Alcácer do Sal: previsto e medido", "River level at Alcácer do Sal: forecast and measured"),
    "lvl_p": ("Nível da água no Sado junto à estação da APA {code}, previsto pelo modelo de inundação (FLUXOS) e medido pela "
              "estação em tempo real. Metros acima do nível médio do mar. Serve para verificar se a previsão está certa.",
              "Water level of the Sado at the APA gauge {code}, forecast by the flood model (FLUXOS) and measured by the gauge in "
              "real time. Metres above mean sea level. It shows whether the forecast is right."),
    "lvl_obs": ("Medido (APA)", "Measured (APA)"),
    "lvl_pred": ("Previsto", "Forecast"),
    "lvl_start": ("início da previsão", "forecast start"),
    "lvl_msl": ("nível médio do mar", "mean sea level"),
    "lvl_last": ("Última medição", "Latest measurement"),
    "lvl_last_txt": ("{t}: medido <b>{o} m</b>, previsto <b>{p} m</b> (diferença {d} m)",
                     "{t}: measured <b>{o} m</b>, forecast <b>{p} m</b> (difference {d} m)"),
    "lvl_noobs": ("Ainda não há medições da APA dentro do período da previsão.",
                  "No APA measurements inside the forecast period yet."),
    "lvl_noobs_any": ("Medições da APA indisponíveis neste momento.", "APA measurements unavailable at the moment."),
    "lvl_stats": ("Desde o início da previsão ({n} h com medição): erro médio {b} m, erro absoluto médio {m} m. "
                  "Variação medida {o0} a {o1} m; prevista {p0} a {p1} m.",
                  "Since the forecast start ({n} h with measurements): mean error {b} m, mean absolute error {m} m. "
                  "Measured range {o0} to {o1} m; forecast {p0} to {p1} m."),
    "hr2_sw_l": ("Modelo usado nos mapas, na animação e nos impactos:", "Model used in the maps, the animation and the impacts:"),
    "hr2_sw_20": ("20 m (operacional)", "20 m (operational)"),
    "hr2_sw_2": ("2 m <b class=\"testtag\">TESTE</b>", "2 m <b class=\"testtag\">TEST</b>"),
    "hr2_page": ("<b class=\"testtag\">TESTE</b> Nesta página, os mapas de inundação, a animação 3-D e os impactos vêm do modelo de 2 m "
                 "(LiDAR da DGT, caixa de 4 km × 4 km em torno da vila, {h} h de previsão). O nível de alerta, a chuva e o caudal são os "
                 "da previsão operacional de 20 m. Produto em avaliação.",
                 "<b class=\"testtag\">TEST</b> On this page the flood maps, the 3-D animation and the impacts come from the 2 m model "
                 "(DGT LiDAR, a 4 km × 4 km box around the town, {h} h of forecast). The alert level, rainfall and river flow are those "
                 "of the operational 20 m forecast. Product under evaluation."),
    "hr2_cav_dem": ("Terreno: MDT LiDAR de 2 m da DGT (maio de 2024). O leito do rio é um canal plano a −3 m, sem batimetria medida.",
                    "Terrain: DGT 2 m LiDAR (May 2024). The river bed is a flat channel at −3 m, with no surveyed bathymetry."),
    "hr2_cav_in": ("O caudal do rio entra numa única célula, o que não está validado para cheias.",
                   "The river flow enters through a single cell, which is not validated for floods."),
    "hr2_cav_box": ("Só a caixa de 4 km × 4 km em torno da vila é simulada; fora dela não há resultado de 2 m.",
                    "Only the 4 km × 4 km box around the town is simulated; outside it there is no 2 m result."),
    "m2_fallback": ("Esta previsão é mostrada com o modelo de reserva de 20 m: os resultados do modelo de 2 m não estão disponíveis para ela.",
                    "This forecast is shown with the 20 m backup model: the 2 m model results are not available for it."),
    "m2_method": ("Modelo de inundação: FLUXOS em GPU (supercomputador Deucalion) sobre o modelo digital do terreno LiDAR de 2 m da DGT "
                  "(maio de 2024), numa caixa de 4 km × 4 km em torno da vila; {h} h de previsão; a maré entra com {d} h de atraso "
                  "em relação ao nível previsto para o troço de Alcácer.",
                  "Flood model: FLUXOS on a GPU (Deucalion supercomputer) over the DGT 2 m LiDAR digital terrain model (May 2024), "
                  "in a 4 km × 4 km box around the town; {h} h of forecast; the tide enters {d} h later than the level forecast "
                  "for the Alcácer reach."),
    "lvl_m_pred2": ("Previsto: superfície da água do FLUXOS (terreno + profundidade) junto à estação, na malha de 2 m. "
                    "O leito do rio não está medido (canal plano a −3 m), por isso a baixa-mar prevista pode ficar acima da medida.",
                    "Forecast: FLUXOS water surface (terrain + depth) at the gauge, on the 2 m grid. "
                    "The river bed is not surveyed (flat channel at −3 m), so the forecast low water can stay above the measured one."),
    "imp_m_lim2": ("<b>Limitações:</b> terreno LiDAR de 2 m com o leito do rio simplificado (canal plano, sem batimetria medida), só a caixa de 4 km × 4 km em torno da vila, modelo hidrológico não calibrado e incerteza da chuva prevista. Os números são indicativos e são recalculados automaticamente a cada nova previsão.",
                   "<b>Limitations:</b> 2 m LiDAR terrain with a simplified river bed (flat channel, no surveyed bathymetry), only the 4 km × 4 km box around the town, uncalibrated hydrological model and uncertain rainfall forecast. Figures are indicative and recomputed automatically at every new forecast."),
    "hr2_leg": ("Modelo de 2 m <b class=\"testtag\">TESTE</b>", "2 m model <b class=\"testtag\">TEST</b>"),
    "hr2_tip": ("Modelo de 2 m (teste)", "2 m model (test)"),
    "hr2_note": ("<b class=\"testtag\">TESTE</b> A linha roxa é o mesmo nível calculado numa malha de 2 m (LiDAR) em GPU, "
                 "no supercomputador Deucalion. Está em avaliação e não entra no nível de alerta.",
                 "<b class=\"testtag\">TEST</b> The purple line is the same level computed on a 2 m (LiDAR) grid on a GPU, "
                 "on the Deucalion supercomputer. It is under evaluation and does not enter the alert level."),
    "hr2_stats": ("Modelo de 2 m contra a estação ({n} h com medição): erro médio {b} m, erro absoluto médio {m} m.",
                  "2 m model against the gauge ({n} h with measurements): mean error {b} m, mean absolute error {m} m."),
    "hr2_method": ("Modelo de 2 m (teste): FLUXOS em GPU sobre o MDT LiDAR de 2 m da DGT, caixa de 4 km × 4 km em torno da vila, "
                   "{h} h de previsão, maré atrasada {d} h em relação à do modelo de 20 m.",
                   "2 m model (test): FLUXOS on a GPU over the DGT 2 m LiDAR terrain, a 4 km × 4 km box around the town, "
                   "{h} h of forecast, tide delayed {d} h relative to the 20 m model."),
    "lvl_more": ("Estação, conversão e método", "Gauge, conversion and method"),
    "lvl_map_h": ("Estação da APA e células do modelo", "APA gauge and model cells"),
    "lvl_map_st": ("Estação APA {name} ({code})", "APA gauge {name} ({code})"),
    "lvl_map_lst": ("Estação da APA (medido)", "APA gauge (measured)"),
    "lvl_map_lcell": ("Células do rio no modelo (previsto)", "Model river cells (forecast)"),
    "lvl_map_ldom": ("Área do modelo de inundação", "Flood model area"),
    "lvl_m_tide": ("Maré na fronteira do modelo: nível do mar previsto na foz do Sado convertido para o troço de Alcácer "
                   "(preia-mar e baixa-mar com atraso e amplificação próprios), recalibrado automaticamente todos os dias com "
                   "{n} dias desta estação — última calibração {d}; erro horário {e} m (sem conversão: {e0} m).",
                   "Tide at the model boundary: forecast sea level at the Sado mouth converted to the Alcácer reach "
                   "(high and low water with their own delay and amplification), recalibrated automatically every day on "
                   "{n} days of this gauge — last calibration {d}; hourly error {e} m (without conversion: {e0} m)."),
    "lvl_m_st": ("Estação {name} ({code}), rede hidrométrica da APA, sensor de nível com telemetria — "
                 "<a href=\"{url}\" rel=\"noopener\">ficha no SNIRH</a>.",
                 "Gauge {name} ({code}), APA hydrometric network, level sensor with telemetry — "
                 "<a href=\"{url}\" rel=\"noopener\">SNIRH station sheet</a>."),
    "lvl_m_zero": ("A estação mede a altura acima do zero da escala; somamos a cota desse zero ({z} m) para obter metros acima do nível médio do mar.",
                   "The gauge measures height above its staff-gauge zero; we add that zero's elevation ({z} m) to get metres above mean sea level."),
    "lvl_m_prov": ("Dados da APA em tempo real, provisórios e não validados. Atualizados no site de hora a hora a partir do SNIRH.",
                   "APA real-time data, provisional and not validated. Refreshed on the site hourly from SNIRH."),
    "lvl_m_pred": ("Previsto: superfície da água do FLUXOS (terreno + profundidade), mediana das células do rio a menos de {r} m da estação. "
                   "O leito do rio não está medido (modelo de terreno de superfície), por isso a diferença absoluta conta menos que a forma e o momento das subidas.",
                   "Forecast: FLUXOS water surface (terrain + depth), median of the river cells within {r} m of the gauge. "
                   "The river bed is not surveyed (surface terrain model), so the absolute offset matters less than the shape and timing of the rises."),
    "tide_ref": ("relativo ao nível médio", "relative to mean sea level"),
    "tide_hw": ("preia-mar", "high tide"),
    "dec_h": ("Resumo para decisão", "Decision summary"),
    "dec_same": ("Todos os cenários (inferior, central e superior)", "All scenarios (lower, central and upper)"),
    "dec_why_start": ("<b>Porque são iguais:</b> o caudal máximo ({q} m³/s) acontece logo no início da previsão ({t}) — o rio ainda vem cheio da chuva anterior e está a descer. A chuva prevista é pouca ({lo}–{hi} mm em 72 h, conforme o cenário) e só aumenta ligeiramente o caudal mais tarde, sem chegar a esse valor. Como os mapas e os impactos usam a água mais alta das 72 h, os três cenários dão a mesma inundação.",
                      "<b>Why they are the same:</b> the highest flow ({q} m³/s) happens right at the start of the forecast ({t}) — the river is still high from earlier rain and falling. The forecast rain is small ({lo}–{hi} mm in 72 h, depending on the scenario) and only raises the flow slightly later on, never reaching that value. Since the maps and impacts use the highest water of the 72 h, all three scenarios give the same flood."),
    "dec_why_gen": ("<b>Porque são iguais:</b> os três cenários de chuva ({lo}–{hi} mm em 72 h) dão caudais máximos praticamente iguais (≈ {q} m³/s), por isso a inundação máxima é a mesma.",
                    "<b>Why they are the same:</b> the three rainfall scenarios ({lo}–{hi} mm in 72 h) give practically the same peak flow (≈ {q} m³/s), so the maximum flood is the same."),
    "dec_why_min": ("Os três cenários dão o mesmo resultado nesta previsão.", "The three scenarios give the same result in this forecast."),
    "dec_central": ("Cenário central", "Central scenario"),
    "dec_upper": ("Pior cenário plausível", "Plausible worst case"),
    "dec_lower": ("Cenário inferior", "Lower scenario"),
    "dec_line": ("{b} edifícios com água e {r} km de estrada intransitável.", "{b} buildings with water and {r} km of road impassable."),
    "dec_roads": ("Cortes: {roads}.", "Cut: {roads}."),
    "dec_from": ("Primeira inundação: {t}.", "First flooding: {t}."),
    "dec_fields": ("Sem edifícios nem estradas afetados; água apenas em campos e várzea ({a} km²).",
                   "No buildings or roads affected; water only on fields and floodplain ({a} km²)."),
    "dec_dry": ("Sem edifícios nem estradas afetados.", "No buildings or roads affected."),
    "dec_tide": ("Preia-mar na foz do Sado: {t}. Na preia-mar, o estuário dificulta o escoamento do rio em Alcácer.",
                 "High tide at the Sado mouth: {t}. At high tide the estuary slows the river's drainage at Alcácer."),
    "dec_note_tide": ("Indicativo: modelo não calibrado; a maré prevista na foz do Sado entra no modelo hidrodinâmico como nível do mar no limite do estuário, sem atraso nem amplificação até Alcácer. Siga sempre a Proteção Civil.",
                      "Indicative: uncalibrated model; the forecast sea level at the Sado mouth enters the hydrodynamic model at the estuary edge, with no delay or amplification up to Alcácer. Always follow Civil Protection."),
    "dec_note": ("Indicativo: modelo não calibrado; a maré ainda não entra no modelo hidrodinâmico. Siga sempre a Proteção Civil.",
                 "Indicative: uncalibrated model; the tide is not yet in the hydrodynamic model. Always follow Civil Protection."),
    "imp_h": ("Impactos previstos (cenário selecionado)", "Expected impacts (selected scenario)"),
    "imp_p": ("Edifícios, estradas e equipamentos do OpenStreetMap atingidos pela água simulada, com as horas previstas de chegada, pico e secagem. Indicativo: modelo não calibrado.",
              "Buildings, roads and facilities from OpenStreetMap reached by the simulated water, with the expected arrival, peak and drying times. Indicative: model not calibrated."),
    "imp_bld": ("edifícios com água", "buildings with water"),
    "imp_bld_deep": ("com mais de 0,5 m", "deeper than 0.5 m"),
    "imp_road": ("de estrada inundada", "of road flooded"),
    "imp_road_imp": ("intransitável (> 0,3 m)", "impassable (> 0.3 m)"),
    "imp_cut": ("Estradas e arruamentos cortados", "Roads and streets cut"),
    "imp_fac": ("Equipamentos afetados", "Facilities affected"),
    "imp_from": ("a partir de", "from"),
    "j_imp": ("Impactos", "Impacts"),
    "dec_more": ("Ver detalhes ↓", "Full details ↓"),
    "imp_k_road": ("estrada / arruamento", "road / street"),
    "imp_k_bld": ("edifício", "building"),
    "imp_track": ("de caminhos rurais inundados", "of farm tracks flooded"),
    "ft_clinic": ("centro de saúde / clínica", "clinic"),
    "ft_pharmacy": ("farmácia", "pharmacy"),
    "ft_fire_station": ("bombeiros", "fire station"),
    "ft_police": ("polícia / GNR", "police"),
    "ft_townhall": ("câmara municipal", "town hall"),
    "ft_marketplace": ("mercado", "market"),
    "ft_fuel": ("posto de combustível", "fuel station"),
    "ft_school": ("escola", "school"),
    "ft_kindergarten": ("jardim de infância", "kindergarten"),
    "ft_place_of_worship": ("local de culto", "place of worship"),
    "ft_substation": ("subestação / posto de transformação", "electrical substation"),
    "ft_transformer": ("posto de transformação elétrica", "transformer station"),
    "ft_wastewater_plant": ("ETAR", "wastewater treatment plant"),
    "ft_pumping_station": ("estação elevatória", "pumping station"),
    "ft_library": ("biblioteca", "library"),
    "ft_museum": ("museu", "museum"),
    "ft_post_office": ("correios", "post office"),
    "ft_courthouse": ("tribunal", "court"),
    "ft_bus_station": ("terminal rodoviário", "bus station"),
    "ft_theatre": ("teatro", "theatre"),
    "ft_cinema": ("cinema / auditório", "cinema / auditorium"),
    "imp_c_place": ("Local", "Place"),
    "imp_c_depth": ("Profundidade máx.", "Max. depth"),
    "imp_c_wet": ("Começa a ter água", "Water arrives"),
    "imp_c_peak": ("Água mais alta", "Highest water"),
    "imp_c_dry": ("Fica seco", "Dry again"),
    "imp_c_snap": ("Imagem", "Snapshot"),
    "imp_snap": ("Ver a inundação simulada neste local", "Show the simulated flood at this place"),
    "imp_stillwet": ("ainda com água no fim da previsão", "still wet at the end of the forecast"),
    "imp_none": ("Nenhum local identificado com nome neste cenário.", "No named place identified in this scenario."),
    "imp_notiming": ("As horas de chegada, pico e secagem por local aparecem a partir da próxima previsão (esta simulação foi feita antes de serem calculadas).",
                     "Arrival, peak and drying times per place appear from the next forecast (this simulation ran before they were computed)."),
    "imp_m_h": ("Como foram determinados os locais afetados", "How the affected places were determined"),
    "imp_m_src": ("<b>Fonte:</b> edifícios, estradas/arruamentos e equipamentos do OpenStreetMap (© contribuidores OSM, ODbL), extraídos uma vez para a área do modelo; postos de transformação do Portal Open Data da E-REDES (CC BY 4.0). Não é o cadastro oficial: podem faltar elementos ou nomes.",
                  "<b>Source:</b> buildings, roads/streets and facilities from OpenStreetMap (© OSM contributors, ODbL), extracted once for the model area; transformer stations from the E-REDES Open Data Portal (CC BY 4.0). It is not the official register: features or names may be missing."),
    "imp_m_depth": ("<b>Água:</b> para cada célula de {g} m do modelo FLUXOS usa-se a profundidade máxima simulada em todo o período da previsão do cenário selecionado.",
                    "<b>Water:</b> for each {g} m cell of the FLUXOS model the maximum simulated depth over the whole forecast period of the selected scenario is used."),
    "imp_m_bld": ("<b>Edifícios:</b> verifica-se a água nos vértices e no centro de cada edifício; conta como «com água» se algum desses pontos tiver ≥ 0,10 m, e «com mais de 0,5 m» se tiver ≥ 0,50 m. Os edifícios não existem no terreno do modelo (a água pode ocupar a célula onde estão), por isso isto indica exposição, não água dentro de casa.",
                  "<b>Buildings:</b> water is checked at each building's corners and centre; it counts as «with water» if any of those points has ≥ 0.10 m, and «deeper than 0.5 m» if ≥ 0.50 m. Buildings are not in the model terrain (water can occupy their cell), so this means exposure, not water inside."),
    "imp_m_road": ("<b>Estradas:</b> pontos a cada 10 m ao longo do eixo de cada estrada; comprimento «inundado» com ≥ 0,10 m e «intransitável» com ≥ 0,30 m (limite da norma australiana ARR 2019 para veículos ligeiros). Uma estrada com nome ou número aparece como «cortada» se algum troço estiver intransitável. As ruas pedonais estão incluídas; os caminhos rurais são contados à parte e não aparecem na lista. Pontes e túneis são excluídos (o terreno do modelo não os representa).",
                   "<b>Roads:</b> points every 10 m along each road's centre line; length «flooded» with ≥ 0.10 m and «impassable» with ≥ 0.30 m (Australian ARR 2019 limit for small vehicles). A named or numbered road is listed as «cut» if any stretch is impassable. Pedestrian streets are included; farm tracks are counted separately and are not listed. Bridges and tunnels are excluded (the model terrain does not represent them)."),
    "imp_m_fac": ("<b>Equipamentos:</b> os conhecidos nesta área — escolas e jardins de infância, centros de saúde, farmácias, bombeiros, polícia, câmara municipal, mercados, postos de combustível, locais de culto, subestações e postos de transformação elétrica, ETAR e estações elevatórias, biblioteca, museus, correios, tribunal e terminal rodoviário — com ≥ 0,10 m em algum ponto; indica-se a perigosidade ARR máxima (H1–H6). Os lares de idosos ainda não estão incluídos.",
                  "<b>Facilities:</b> those known in this area — schools and kindergartens, clinics, pharmacies, fire and police stations, town hall, markets, fuel stations, places of worship, electrical substations and transformer stations, wastewater and pumping stations, library, museums, post offices, court and bus station — with ≥ 0.10 m at any point; the maximum ARR hazard (H1–H6) is shown. Care homes are not included yet."),
    "bu_h": ('Edifícios com água por utilização',
        'Buildings with water by use'),
    "bu_c_use": ('Utilização provável',
        'Likely use'),
    "bu_c_wet": ('Com água',
        'With water'),
    "bu_c_deep": ('Com mais de 0,5 m',
        'Deeper than 0.5 m'),
    "bu_homes": ('Habitação',
        'Homes'),
    "bu_shops_services": ('Comércio e serviços',
        'Shops and services'),
    "bu_public": ('Escolas, saúde, culto e outros equipamentos',
        'Schools, health, worship and other public buildings'),
    "bu_industry": ('Indústria e armazéns',
        'Industry and warehouses'),
    "bu_tourism": ('Turismo',
        'Tourism'),
    "bu_farm": ('Instalações agrícolas',
        'Farm buildings'),
    "bu_rural": ('Isolados em zona rural (casa ou apoio agrícola)',
        'Isolated in the countryside (house or farm building)'),
    "bu_annex": ('Anexos e garagens',
        'Garages and sheds'),
    "bu_unknown": ('Sem informação',
        'Not known'),
    "bu_shop": ('Em {n} dos edifícios de habitação há comércio ou serviços no mesmo edifício.',
        '{n} of the homes have a shop or service in the same building.'),
    "bu_note": ('A utilização é uma estimativa feita com mapas, não um registo oficial, e não foi verificada no local.',
        'The use is an estimate made from maps, not an official register, and has not been checked on site.'),
    "imp_m_bldsrc": ('<b>Edifícios em falta e utilização:</b> as falhas do OpenStreetMap foram preenchidas com contornos detetados em imagens de satélite (Microsoft Global ML Building Footprints, ODbL). A utilização vem do OpenStreetMap quando existe, senão da carta COS 2025. Continuam a faltar alguns edifícios, sobretudo no centro histórico.',
        "<b>Missing buildings and use:</b> gaps in OpenStreetMap were filled with outlines detected on satellite images (Microsoft Global ML Building Footprints, ODbL). The use comes from OpenStreetMap where recorded, otherwise from the COS 2025 map. Some buildings are still missing, above all in the old town."),
    "bo_box": ('Edifícios',
        'Buildings'),
    "bo_0": ('sem água',
        'no water'),
    "bo_1": ('0,1–0,5 m',
        '0.1–0.5 m'),
    "bo_2": ('0,5–1 m',
        '0.5–1 m'),
    "bo_3": ('> 1 m',
        '> 1 m'),
    "imp_m_out": ('<strong>Edifícios no mapa 4.2.</strong> A caixa «Edifícios» desenha os contornos. Cada um muda de cor à hora em que o modelo põe pelo menos 0,1 m de água num dos seus vértices ou no centro.',
        '<strong>Buildings on map 4.2.</strong> The “Buildings” box draws the outlines. Each one changes colour at the hour the model puts at least 0.1 m of water at one of its corners or its centre.'),
    "dm_h": ('Barragens a montante',
        'Dams upstream'),
    "dm_p": ('Água guardada em cada barragem e o que muda em Alcácer se encherem.',
        'Water held behind each dam, and what changes at Alcácer if they fill up.'),
    "dm_c_dam": ('Barragem',
        'Dam'),
    "dm_c_fill": ('Cheia a',
        'Full to'),
    "dm_c_free": ('Espaço livre (hm³)',
        'Free space (hm³)'),
    "dm_c_in": ('Água prevista a entrar (hm³)',
        'Water forecast to come in (hm³)'),
    "dm_c_full": ('Enche?',
        'Fills up?'),
    "dm_no": ('Não',
        'No'),
    "dm_now": ('Já está cheia',
        'Already full'),
    "dm_yes": ('Sim, {t}',
        'Yes, {t}'),
    "dm_maybe": ('Só com a chuva superior, {t}',
        'Only with the upper rain, {t}'),
    "dm_date": ('lida a {t}',
        'read on {t}'),
    "dm_c_case": ('Se as barragens…',
        'If the dams…'),
    "dm_c_peak": ('Caudal máximo em Alcácer (m³/s)',
        'Peak flow at Alcácer (m³/s)'),
    "dm_hold": ('guardarem toda a água',
        'hold all the water'),
    "dm_spill": ('descarregarem só depois de cheias',
        'release only once full'),
    "dm_preventive": ('abrirem mais cedo, aos poucos',
        'open early, a little at a time'),
    "dm_used": ('usado na previsão',
        'used in the forecast'),
    "dm_note": ('Não são decisões das entidades que gerem as barragens. As regras reais de descarga não estão no modelo; abrir mais cedo é o melhor caso possível, com a chuva conhecida de antemão. Fora do modelo: {n}. Fonte: SNIRH/APA, leituras provisórias.',
        'These are not decisions by the dam operators. The real release rules are not in the model; opening early is the best possible case, with the rain known in advance. Not in the model: {n}. Source: SNIRH/APA, provisional readings.'),
    "lu_h": ('Área com água por uso do solo',
        'Area with water by land use'),
    "lu_c_use": ('Uso do solo',
        'Land use'),
    "lu_c_wet": ('Com água',
        'With water'),
    "lu_c_deep": ('Com mais de 0,5 m',
        'Deeper than 0.5 m'),
    "lu_c_share": ('Parte da classe no mapa',
        'Share of the class on the map'),
    "lu_total": ('Total',
        'Total'),
    "lu_none": ('Sem água fora do rio neste cenário.',
        'No water outside the river in this scenario.'),
    "lu_rice": ('Arrozais',
        'Rice fields'),
    "lu_crops": ('Culturas, vinha, pomares e olival',
        'Crops, vineyards, orchards and olive groves'),
    "lu_pasture": ('Pastagens',
        'Pasture'),
    "lu_farm_buildings": ('Instalações agrícolas e pecuárias',
        'Farm buildings and yards'),
    "lu_urban": ('Habitação, comércio, serviços e espaços verdes',
        'Housing, businesses, services and parks'),
    "lu_infrastructure": ('Estradas, caminho de ferro e outras infraestruturas',
        'Roads, railway and other infrastructure'),
    "lu_agroforestry": ('Montado e outras áreas agroflorestais',
        'Montado and other agroforestry'),
    "lu_forest": ('Floresta e matos',
        'Forest and scrub'),
    "lu_wetland": ('Sapais, pauis e águas interiores',
        'Marshes and inland waters'),
    "lu_note": ('Os arrozais são alagados de propósito durante parte do ano: água ali não significa, por si só, prejuízo. A conta é só para o mapa do modelo ({km} km × {km} km); há mais terrenos agrícolas fora dele.',
        'Rice fields are flooded on purpose for part of the year: water there does not by itself mean damage. The figures cover only the model map ({km} km × {km} km); there is more farmland outside it.'),
    "lu_coarse": ("<b>Atenção:</b> esta previsão usa o terreno de 20 m, que não representa os diques dos campos. A área com água, sobretudo nos arrozais, está provavelmente exagerada.",
        "<b>Caution:</b> this forecast uses the 20 m terrain, which does not represent the field dikes. The area with water, above all in the rice fields, is probably too large."),
    "imp_m_land": ('<b>Uso do solo:</b> Carta de Uso e Ocupação do Solo COS 2025 da Direção-Geral do Território. Cada célula do modelo recebe a classe do seu centro e conta como «com água» com ≥ 0,10 m. O rio e 20 m de margem ficam de fora.',
        '<b>Land use:</b> the COS 2025 land-use map of the Portuguese Directorate-General for Territory (DGT). Each model cell takes the class at its centre and counts as «with water» with ≥ 0.10 m. The river and 20 m of bank are left out.'),
    "imp_m_time": ("<b>Horas:</b> o FLUXOS grava a água a cada 15 min. «Começa a ter água» = primeira gravação com ≥ 0,10 m em algum ponto do local; «Água mais alta» = instante da profundidade máxima no ponto mais fundo; «Fica seco» = primeira gravação depois da última com água em todos os pontos do local; se ainda houver água no fim da previsão, indica-se «ainda com água no fim da previsão». Horas de Lisboa; precisão ±15 min.",
                   "<b>Times:</b> FLUXOS saves the water every 15 min. «Water arrives» = first save with ≥ 0.10 m at any point of the place; «Highest water» = time of the maximum depth at the deepest point; «Dry again» = first save after the last one with water at all points of the place; if there is still water at the end of the forecast, «still wet at the end of the forecast» is shown. Lisbon time; ±15 min."),
    "imp_m_snap": ("<b>Imagem:</b> o botão 📷 abre o mapa de satélite centrado no ponto mais fundo do local, com a profundidade máxima simulada por cima.",
                   "<b>Snapshot:</b> the 📷 button opens the satellite map centred on the deepest point of the place, with the maximum simulated depth on top."),
    "imp_m_lim": ("<b>Limitações:</b> terreno de 20 m sem leito do rio nem diques, modelo hidrológico não calibrado e incerteza da chuva prevista. Os números são indicativos e são recalculados automaticamente a cada nova previsão.",
                  "<b>Limitations:</b> 20 m terrain without river bed or levees, uncalibrated hydrological model and uncertain rainfall forecast. Figures are indicative and recomputed automatically at every new forecast."),
    "ly_depth": ("Profundidade", "Depth"),
    "ly_arrival": ("Chegada da água", "Water arrival"),
    "ly_hazard": ("Perigosidade", "Hazard"),
    "ly_duration": ("Duração", "Duration"),
    "ly_arrival_l": ("Tempo até a água chegar (desde o início da previsão)", "Time until the water arrives (from the forecast start)"),
    "ly_duration_l": ("Tempo inundado", "Time flooded"),
    "ly_hazard_l": ("Perigosidade máxima (ARR 2019)", "Maximum hazard (ARR 2019)"),
    "ly_hazard_note": ("H1 seguro em geral · H2 perigoso p/ veículos pequenos · H3 p/ veículos, crianças e idosos · H4 p/ pessoas e veículos · H5 edifícios vulneráveis · H6 todos os edifícios vulneráveis",
                       "H1 generally safe · H2 unsafe for small vehicles · H3 for vehicles, children, elderly · H4 for people and vehicles · H5 buildings vulnerable · H6 all buildings vulnerable"),
    "t_max_btn": ("Profundidade máxima", "Maximum depth"),
    "t_max": ("máximo", "maximum"),
    "kpi_na": ("não calculado neste ciclo", "not computed this cycle"),
    "kpi_at": ("às", "at"),
    "how_h": ("Como foi feita esta previsão", "How this forecast was made"),
    "step1_t": ("Chuva prevista", "Forecast rainfall"),
    "step1_d": ("ECMWF IFS, 4 vezes por dia", "ECMWF IFS, 4 times a day"),
    "step2_t": ("Caudal no rio", "River flow"),
    "step2_d": ("SUMMA–mizuRoute, conjunto de membros", "SUMMA–mizuRoute ensemble"),
    "step3_t": ("Zonas inundadas", "Flooded areas"),
    "step3_d": ("FLUXOS 2D, só se o caudal o justificar", "FLUXOS 2-D, only if the flow warrants it"),
    "details": ("Detalhes técnicos", "Technical details"),
    "mesh_h": ("Malha de cálculo", "Computational mesh"),
    "mesh_p": ("Cada quadrado amarelo é uma célula do modelo: {g} m × {g} m no terreno. A caixa simulada tem "
               "{w} km × {h} km, ou seja, {n} células; o contorno branco é o seu limite. Afaste o mapa para ver a "
               "caixa inteira.",
               "Each yellow square is one model cell: {g} m × {g} m on the ground. The simulated box is "
               "{w} km × {h} km, that is, {n} cells; the white outline is its limit. Zoom out to see the whole box."),
    "mesh_close": ("Fechar", "Close"),
    "mesh_far": ("Aproxime o mapa para ver as células (a esta escala ficam demasiado pequenas para desenhar).",
                 "Zoom in to see the cells (at this scale they are too small to draw)."),
    "official_btn": ("Avisos oficiais (ANEPC)", "Official warnings (ANEPC)"),
    "foot_contact": ("Contacto", "Contact"),
    "foot_contact_org": ("Universidade de Évora · MED / CREATE", "University of Évora · MED / CREATE"),
    "foot_contact_note": ("Para dúvidas, comentários ou erros neste protótipo (versão beta). Em emergência ligue 112; avisos oficiais: ANEPC, IPMA e APA.",
                          "For questions, feedback or errors in this prototype (beta version). In an emergency call 112; official warnings: ANEPC, IPMA and APA."),
    "foot_about": ("Protótipo de investigação do projeto BUR_PC (INTERREG-POCTEP) desenvolvido na Universidade de Évora (MED e CREATE). Não substitui os avisos oficiais.",
                   "Research prototype of the BUR_PC project (INTERREG-POCTEP), developed at the University of Évora (MED and CREATE). It does not replace official warnings."),
    "foot_links": ("Navegação", "Navigation"),
    "foot_partners": ("Instituições", "Institutions"),
    "nav_history": ("Histórico", "History"),
    "nav_about": ("Método e limitações", "Method and limitations"),
    "lvl_none": ("Sem alerta", "No alert"),
    "lvl_watch": ("Vigilância", "Watch"),
    "lvl_warning": ("Aviso", "Warning"),
    "lvl_alert": ("Alerta", "Alert"),
    "lvl_unknown": ("Sem dados fiáveis", "No reliable data"),
    "lvl_none_d": (
        "Neste momento a previsão não indica cheias no rio Sado em Alcácer do Sal.",
        "The forecast currently does not indicate flooding on the Sado river at Alcácer do Sal.",
    ),
    "lvl_watch_d": (
        "A previsão indica chuva ou caudais acima do normal. Acompanhe a situação.",
        "The forecast indicates above-normal rain or flows. Keep following the situation.",
    ),
    "lvl_warning_d": (
        "A previsão indica um risco significativo de cheia. Siga as indicações da Proteção Civil.",
        "The forecast indicates a significant flood risk. Follow Civil Protection instructions.",
    ),
    "lvl_alert_d": (
        "A previsão indica um risco elevado de cheia. Siga de imediato as indicações da Proteção Civil.",
        "The forecast indicates a high flood risk. Follow Civil Protection instructions immediately.",
    ),
    "lvl_unknown_d": (
        "O sistema não conseguiu produzir uma previsão fiável. Não assuma que não há risco: consulte as fontes oficiais.",
        "The system could not produce a reliable forecast. Do not assume there is no risk: check the official sources.",
    ),
    "updated": ("Última atualização", "Last update"),
    "grp_h": ("Previsão de áreas inundadas", "Flooded area forecast"),
    "ctl_l": ("Mostrar na vista 3D 4.1 e no mapa 4.2:", "Show on 3D view 4.1 and map 4.2:"),
    "strips_h": ("Chuva, caudal e maré em todo o período da previsão", "Rain, river flow and tide over the whole forecast period"),
    "strips_p": ("— a linha vertical marca o instante mostrado no mapa e na animação.",
                 "— the vertical line marks the moment shown on the map and in the animation."),
    "tl_h": ("Atualizações da previsão", "Forecast updates"),
    "tl_run": ("Previsão meteorológica usada ({h} UTC)", "Weather forecast used ({h} UTC)"),
    "tl_done": ("Resultados publicados", "Results published"),
    "tl_nextpub": ("Próxima previsão disponível ({h} UTC)", "Next forecast available ({h} UTC)"),
    "tl_nextres": ("Novos resultados", "New results"),
    "fc_last": ("<strong>Previsão de chuva usada:</strong> previsão das {t} (ECMWF IFS + {s} fontes, {n} previsões).",
                "<strong>Rain forecast used:</strong> {t} forecast (ECMWF IFS + {s} sources, {n} forecasts)."),
    "fc_next": ("<strong>Próxima previsão:</strong> previsão das {t}; publicação esperada por volta de {p}, resultados atualizados cerca de {r}.",
                "<strong>Next forecast:</strong> {t} forecast; expected to be published around {p}, updated results around {r}."),
    "cycle": ("Ciclo de previsão (ECMWF)", "Forecast cycle (ECMWF)"),
    "stale": (
        "A previsão está desatualizada (mais de 18 horas). Não a use para decisões; consulte as fontes oficiais.",
        "This forecast is out of date (more than 18 hours old). Do not use it for decisions; check the official sources.",
    ),
    "noscript": (
        "Ative o JavaScript para ver o mapa, a alternância de idioma e o aviso de dados desatualizados.",
        "Enable JavaScript to see the map, the language toggle and the out-of-date warning.",
    ),
    "disc_short": (
        'Emergência: <b>112</b> · Avisos oficiais: <a href="https://www.prociv.gov.pt">ANEPC</a>, <a href="https://www.ipma.pt">IPMA</a>, <a href="https://snirh.apambiente.pt">APA</a>',
        'Emergency: <b>112</b> · Official warnings: <a href="https://www.prociv.gov.pt">ANEPC</a>, <a href="https://www.ipma.pt">IPMA</a>, <a href="https://snirh.apambiente.pt">APA</a>',
    ),
    "run_h": ("Cálculo em curso", "Computation in progress"),
    "run_p": ("Este ciclo está a ser recalculado desde {t}. Os resultados abaixo são do cálculo anterior e serão substituídos quando terminar.",
              "This cycle has been recomputing since {t}. The results below are from the previous computation and will be replaced when it finishes."),
    "err_h": ("O que correu mal neste ciclo", "What went wrong in this cycle"),
    "err_data": ("não foi possível descarregar a previsão meteorológica do ECMWF (servidor indisponível ou sobrecarregado).",
                 "the ECMWF weather forecast could not be downloaded (server unavailable or overloaded)."),
    "err_model": ("o modelo não terminou corretamente.", "the model did not finish correctly."),
    "err_other": ("ocorreu um erro inesperado.", "an unexpected error occurred."),
    "err_retry": ("O sistema volta a tentar automaticamente dentro de minutos. Até lá, não assuma que não há risco.",
                  "The system will try again automatically within minutes. Until then, do not assume there is no risk."),
    "legal_h": ("Aviso legal", "Legal notice"),
    "legal": ('Informação meramente indicativa, produzida para fins de investigação. Não substitui as comunicações e avisos oficiais das autoridades (Proteção Civil/ANEPC, IPMA, APA), que prevalecem sempre. A Universidade de Évora e os parceiros do projeto BUR_PC não assumem qualquer responsabilidade por decisões tomadas, ou por danos resultantes, da utilização desta informação.', 'This information is for guidance only and is produced for research purposes. It does not replace the official communications and warnings of the authorities (Civil Protection/ANEPC, IPMA, APA), which always prevail. The University of Évora and the BUR_PC project partners accept no liability for any decision taken, or any damage arising, from the use of this information.'),
    "disc_title": (
        "Protótipo de investigação, não é um serviço oficial de avisos: informação indicativa que não substitui as comunicações oficiais das autoridades.",
        "Research prototype, not an official warning service: for guidance only, it does not replace official communications from the authorities.",
    ),
    "disc_body": (
        "Desenvolvido no projeto BUR_PC (INTERREG-POCTEP) pela Universidade de Évora e parceiros. Em caso de emergência ligue 112. "
        "Para avisos oficiais consulte a Proteção Civil (ANEPC), o IPMA e a APA.",
        "Developed in the BUR_PC project (INTERREG-POCTEP) by the University of Évora and partners. In an emergency call 112. "
        "For official warnings use Civil Protection (ANEPC), IPMA and APA.",
    ),
    "uncal": (
        "O modelo ainda não está calibrado nem validado: os valores podem estar muito errados.",
        "The model is not yet calibrated or validated: values can be very wrong.",
    ),
    "stages": ("Etapas deste ciclo", "Stages of this cycle"),
    "st_screening": ("Triagem da precipitação", "Rainfall screening"),
    "st_hydrology": ("Hidrologia (SUMMA + mizuRoute)", "Hydrology (SUMMA + mizuRoute)"),
    "st_hydraulics": ("Hidráulica (FLUXOS)", "Hydraulics (FLUXOS)"),
    "s_done": ("concluída", "done"),
    "s_skipped": ("não necessária", "not needed"),
    "s_failed": ("falhou", "failed"),
    "s_unknown": ("sem informação", "no information"),
    "precip_h": ("Previsão de precipitação na bacia", "Rainfall outlook for the basin"),
    "precip_p": (
        "Precipitação média na bacia a montante de Alcácer do Sal, de todas as previsões usadas (conjuntos e modelos "
        "determinísticos). Em cima: chuva em cada 3 h, mediana das previsões (azul) e intervalo P10–P90 (cinzento). "
        "Em baixo: chuva acumulada, cada previsão a cinzento, o controlo do ECMWF IFS a laranja e os três cenários "
        "corridos nos modelos a cores.",
        "Mean rainfall over the basin upstream of Alcácer do Sal, from every forecast used (ensembles and "
        "deterministic models). Top: rain in each 3 h, median of the forecasts (blue) and P10–P90 range (grey). "
        "Bottom: accumulated rain, each forecast in grey, the ECMWF IFS control in orange and the three scenarios "
        "run through the models in colour.",
    ),
    "interval": ("Por intervalo (mm)", "Per interval (mm)"),
    "cumul": ("Acumulada (mm)", "Cumulative (mm)"),
    "pnl_int": ("Chuva em cada 3 h (mm)", "Rain in each 3 h (mm)"),
    "pnl_cum": ("Chuva acumulada (mm)", "Accumulated rain (mm)"),
    "int_med": ("Mediana das previsões (3 h)", "Median of the forecasts (3 h)"),
    "int_rng": ("P10–P90 das previsões (3 h)", "Forecast P10–P90 (3 h)"),
    "int_p90": ("P90 das previsões (3 h)", "Forecast P90 (3 h)"),
    "cum_ctl": ("Acumulada, controlo ECMWF IFS", "Accumulated, ECMWF IFS control"),
    "win_h": ("Janelas de acumulação", "Accumulation windows"),
    "win_hours": ("Janela", "Window"),
    "win_basin": ("Máx. média na bacia (mm)", "Max basin mean (mm)"),
    "win_hru": ("Máx. numa sub-bacia (mm)", "Max in a sub-basin (mm)"),
    "win_start": ("Início", "Start"),
    "win_limits": ("Limiares", "Thresholds"),
    "hydro_h": ("Previsão do caudal no Sado em Alcácer do Sal", "Sado river flow forecast at Alcácer do Sal"),
    "hydro_p": (
        "Previsão por conjunto: a faixa mostra o intervalo entre os percentis 10 e 90 dos membros; a linha é a mediana.",
        "Ensemble forecast: the band spans the 10th to 90th percentile of members; the line is the median.",
    ),
    "band": ("P10 a P90", "P10 to P90"),
    "median": ("Mediana", "Median"),
    "minmax": ("Mínimo e máximo", "Minimum and maximum"),
    "thr": ("Limiar", "Threshold"),
    "exc_h": ("Probabilidade de exceder os limiares", "Probability of exceeding thresholds"),
    "exc_level": ("Nível", "Level"),
    "exc_thr": ("Caudal limiar (m³/s)", "Threshold flow (m³/s)"),
    "exc_prob": ("Probabilidade", "Probability"),
    "peak": ("Pico previsto", "Forecast peak"),
    "peak_txt": (
        "Mediana {p50} m³/s (hora do pico: {t}); P90 {p90} m³/s; máximo dos membros {mx} m³/s. Membros: {n}.",
        "Median {p50} m³/s (peak time: {t}); P90 {p90} m³/s; ensemble maximum {mx} m³/s. Members: {n}.",
    ),
    "state0": ("Estado inicial do modelo", "Model initial state"),
    "state0_txt": ("válido em {t} (idade {a} h)", "valid at {t} (age {a} h)"),
    "rainmap_h": ("Precipitação prevista, grelha ECMWF IFS 0,25°", "Forecast rainfall, ECMWF IFS 0.25° grid"),
    "rainmap_scn_h": ("Chuva prevista por cenário, células de 0,25°", "Forecast rain by scenario, 0.25° cells"),
    "lg_rivers": ("Rede hidrográfica do modelo (troços do mizuRoute)", "Model river network (mizuRoute reaches)"),
    "lg_toggle": ("Camadas de referência (bacia, sub-bacias, rede hidrográfica): caixas à direita do mapa · ⌖ recentra o mapa · fundo: botão de camadas (satélite por omissão).",
                  "Reference layers (basin, sub-basins, river network): tick boxes on the right of the map · ⌖ recentres the map · background: layer button (satellite by default)."),
    "lg_basins": ("Limites das sub-bacias do modelo hidrológico (SUMMA–mizuRoute)", "Sub-basin boundaries of the hydrological model (SUMMA–mizuRoute)"),
    "rainmap_unit": ("mm por intervalo de 3 h", "mm per 3-hour interval"),
    "flowmap_h": ("Caudal previsto nos troços do rio (mediana do conjunto)", "Forecast flow along the river reaches (ensemble median)"),
    "flowmap_scn_h": ("Caudal previsto nos troços do rio, por cenário", "Forecast flow along the river reaches, by scenario"),
    "flowmap_unit": ("m³/s", "m³/s"),
    "play": ("Reproduzir / pausar", "Play / pause"),
    "anim_h": ("Vista 3D interativa da dinâmica da inundação nas ruas", "Interactive 3D street flood dynamics view"),
    "anim_p": ("Simulação hidrodinâmica 2D forçada pelo hidrograma previsto à entrada de Alcácer do Sal. A água (profundidade e extensão) é a da previsão; casas, fachadas, telhados e árvores são desenhados para ajudar a reconhecer o local, não são medidos. Desbloqueie a vista para rodar (arrastar) e aproximar (roda do rato).",
               "2-D hydrodynamic simulation driven by the forecast hydrograph entering Alcácer do Sal. The water (depth and extent) is the forecast's; houses, fronts, roofs and trees are drawn to help you recognise the place, not measured. Unlock the view to rotate (drag) and zoom (scroll)."),
    "anim_hyd": ("Caudal de entrada no modelo FLUXOS e chuva prevista sobre Alcácer do Sal", "FLUXOS inflow discharge and forecast rain over Alcácer do Sal"),
    "anim_hyd2": ("Caudal previsto à entrada de Alcácer do Sal", "Forecast flow entering Alcácer do Sal"),
    "anim_rain": ("Chuva prevista na bacia (cenário selecionado)", "Forecast basin rain (selected scenario)"),
    "out_sim": ("Fora do período simulado pelo FLUXOS", "Outside the period simulated by FLUXOS"),
    "anim_simwin": ("período simulado pelo FLUXOS", "period simulated by FLUXOS"),
    "anim_q": ("Caudal de entrada (m³/s)", "Inflow (m³/s)"),
    "anim_r": ("Chuva (mm/h)", "Rain (mm/h)"),
    "anim_now": ("Instante da animação", "Animation time"),
    "lock_on": ("Vista bloqueada — clique para explorar", "View locked — click to explore"),
    "wg_hint": ("🖱 Arraste para deslocar o mapa · Shift + arrastar para rodar e inclinar · Ctrl + roda do rato para aproximar · clique para parar a rotação",
                "🖱 Drag to move the map · Shift + drag to rotate and tilt · Ctrl + scroll to zoom · click to stop the rotation"),
    "rain_lbl": ("Chuva prevista", "Forecast rain"),
    "exag_lbl": ("Exagero vertical", "Vertical exaggeration"),
    "vc_tip": ("Controlos da animação 3D", "3-D animation controls"),
    "fs_tip": ("Ecrã inteiro", "Full screen"),
    "wg_explore": ("Explorar em 3D", "Explore in 3D"),
    "inset_open": ("Ampliar o mapa", "Expand the map"),
    "inset_close": ("Reduzir o mapa", "Shrink the map"),
    "vc_show": ("Mostrar", "Show"),
    "vc_water": ("Água", "Water"),
    "vc_sat": ("Satélite", "Satellite"),
    "vc_view": ("Vista", "View"),
    "vc_cam_top": ("Cima", "Top"),
    "vc_cam_front": ("Frente", "Front"),
    "vc_cam_side": ("Lado", "Side"),
    "vc_cam_low": ("Baixa", "Low"),
    "vc_cam_3d": ("3D", "3D"),
    "vc_drop": ("Aproximar", "Drop"),
    "vc_drop_tip": ("Depois clique no terreno para aproximar a câmara desse ponto",
                    "Then click on the terrain to swoop the camera down to that point"),
    "exag_tip": ("Exagero do relevo na animação 3D: 0 = nenhum (terreno, água e edifícios nas proporções reais); cada unidade soma mais uma vez o relevo real (2 = relevo 3 vezes maior)",
                 "Relief exaggeration in the 3-D animation: 0 = none (terrain, water and buildings at their real proportions); each unit adds the real relief once more (2 = relief 3 times higher)"),
    "rain_tip": ("Mostra a chuva na animação 3D quando e com a intensidade prevista (sem chuva prevista, não chove)",
                 "Shows rain in the 3-D animation when and as hard as forecast (no forecast rain, no rain)"),
    "sun_lbl": ("Condições de luz locais", "Local light conditions"),
    "lock_off": ("Bloquear vista", "Lock view"),
    "anim_open": ("Abrir numa janela própria", "Open in its own window"),
    "anim_open_p": ("(fica sincronizada com esta página)", "(stays in sync with this page)"),
    "cav_dem": ("O terreno vem de um modelo de superfície (Copernicus GLO-30); a batimetria do rio não está resolvida, por isso a inundação está provavelmente sobrestimada.",
                "Terrain is a surface model (Copernicus GLO-30); river bathymetry is not resolved, so flooding is likely overestimated."),
    "cav_hyd": ("O hidrograma vem de um modelo hidrológico não calibrado.", "The hydrograph comes from a hydrological model that is not yet calibrated."),
    "cav_notide": ("Edifícios, diques, barragens e o efeito da maré não estão representados.",
                   "No buildings, levees, dams or tidal backwater are represented."),
    "cav_tide": ("Edifícios, diques e barragens não estão representados; a maré entra como o nível do mar previsto na foz do Sado, aplicado no limite do estuário sem calibração.",
                 "No buildings, levees or dams are represented; the tide enters as the forecast sea level at the Sado mouth, applied at the estuary edge without calibration."),
    "cav_exp": ("Resultado experimental de investigação; não é um mapa oficial de inundação.", "Experimental research output; not an official flood map."),
    "map_h": ("Mapa de profundidade da inundação", "Flood depth map"),
    "map_scn": ("Cenário", "Scenario"),
    "map_none": (
        "Não foi necessária a simulação hidráulica neste ciclo, por isso não há mapa de inundação.",
        "The hydraulic simulation was not needed in this cycle, so there is no flood map.",
    ),
    "map_info": (
        "Profundidade máxima {d} m, área inundada {a} km², caudal de entrada máximo {q} m³/s, {h} h simuladas.",
        "Maximum depth {d} m, flooded area {a} km², peak inflow {q} m³/s, {h} h simulated.",
    ),
    "depth_legend": ("Profundidade máxima (m)", "Maximum depth (m)"),
    "caveats": ("Limitações desta simulação", "Limitations of this simulation"),
    "reasons": ("Razões técnicas", "Technical reasons"),
    "errors": ("Erros registados", "Recorded errors"),
    "no_data_t": ("O sistema está a iniciar", "The system is starting"),
    "no_data_p": (
        "Ainda não existe nenhuma previsão publicada. Esta página será atualizada automaticamente quando o primeiro ciclo terminar.",
        "No forecast has been published yet. This page will update automatically once the first cycle finishes.",
    ),
    "hist_h": ("Histórico de ciclos", "Cycle history"),
    "hist_cycle": ("Ciclo", "Cycle"),
    "hist_level": ("Nível", "Level"),
    "hist_msg": ("Mensagem", "Message"),
    "hist_empty": ("Sem ciclos anteriores.", "No previous cycles."),
    "back_latest": ("Ver a previsão mais recente", "See the latest forecast"),
    "older_cycle": (
        "Está a ver um ciclo anterior ({c}).",
        "You are viewing an earlier cycle ({c}).",
    ),
    "api": ("Dados em formato aberto", "Open data"),
    "api_p": (
        "Os ficheiros JSON e CSV usados nesta página estão em",
        "The JSON and CSV files behind this page are in",
    ),
    "emerg_h": ("Fontes oficiais e emergência", "Official sources and emergency"),
    "emerg_112": ("Emergência: ligue 112.", "Emergency: call 112."),
    "emerg_prociv": (
        "Proteção Civil (ANEPC): avisos e conselhos de autoproteção",
        "Civil Protection (ANEPC): warnings and self-protection advice",
    ),
    "emerg_ipma": ("IPMA: avisos meteorológicos", "IPMA: weather warnings"),
    "emerg_apa": ("APA / SNIRH: dados hidrológicos oficiais", "APA / SNIRH: official hydrological data"),
    "about_h": ("Método e limitações", "Method and limitations"),
    "about_what_h": ("O que é este sítio", "What this site is"),
    "about_what": (
        "É um protótipo experimental, desenvolvido no projeto BUR_PC (INTERREG-POCTEP) pela Universidade de Évora e parceiros, "
        "que testa um sistema operacional de previsão de cheias para o rio Sado em Alcácer do Sal. "
        "<strong>Não é um serviço oficial de avisos</strong> e não substitui a Proteção Civil, o IPMA ou a APA.",
        "It is an experimental prototype developed in the BUR_PC project (INTERREG-POCTEP) by the University of Évora and partners "
        "that tests an operational flood forecasting system for the Sado river at Alcácer do Sal. "
        "<strong>It is not an official warning service</strong> and does not replace Civil Protection, IPMA or APA.",
    ),
    "about_how_h": ("Como funciona", "How it works"),
    "about_how": (
        'Quatro vezes por dia, a cadeia de modelos corre para três cenários de chuva (inferior, central e superior): (1) recolhem-se todas as previsões de chuva gratuitas para a bacia do Sado; (2) os modelos SUMMA e mizuRoute transformam essa chuva no caudal do rio em Alcácer do Sal; (3) o modelo FLUXOS calcula onde e quanto a água sobe na vila, com a maré do estuário; (4) a ponta do caudal do cenário central dá o nível (Vigilância, Aviso, Alerta), e os resultados são cruzados com ruas e edifícios. As equações, as malhas, os dados e a calibração estão em <a href="models.html">Os modelos em detalhe</a>.',
        'Four times a day the chain of models runs for three rain scenarios (lower, central and upper): (1) every free rainfall forecast for the Sado basin is collected; (2) the SUMMA and mizuRoute models turn that rain into the river flow at Alcácer do Sal; (3) the FLUXOS model computes where and how high the water rises in the town, with the estuary tide; (4) the peak flow of the central scenario sets the level (Watch, Warning, Alert), and the results are crossed with streets and buildings. Equations, grids, data and calibration are in <a href="models.html">The models in detail</a>.',
    ),
    "about_lim_h": ("Limitações importantes", "Important limitations"),
    "about_lim": (
        (
            'O modelo de caudal foi calibrado mas não validado e dá cerca de metade do volume medido nas cheias: os caudais podem estar muito errados. <a href="models.html#m-calib">Calibração</a>',
            'A chuva prevista é incerta, sobretudo a chuva forte e local. <a href="models.html#m-rain">Chuva</a>',
            'O modelo de inundação ainda só foi comparado com a maré, não com uma cheia real. O leito do rio não está medido e os edifícios não são obstáculos no modelo. Quando o modelo de 2 m falta (por exemplo, com o supercomputador em manutenção), mostra-se o de reserva de 20 m, mais grosseiro. <a href="models.html#m-fluxos">Inundação</a>',
            'Os limites de Vigilância, Aviso e Alerta são provisórios, ainda não acertados com as autoridades. <a href="models.html#m-impact">Níveis</a>',
            'O mapa de profundidade mostra a profundidade máxima de todo o período, não a hora a que a água chega, e não indica locais seguros.',
            'Na vista 3D, a água é a da previsão, mas casas, fachadas, telhados e árvores são desenhados e a maioria das alturas é estimada: para ler a profundidade num local, use o mapa. <a href="models.html#m-view">Vista 3D</a>',
            'Falhas de dados ou de modelos podem deixar previsões em falta ou desatualizadas; nesse caso o sítio mostra «Sem dados fiáveis».',
        ),
        (
            'The river-flow model has been calibrated but not validated and gives about half of the measured flood volume: flows can be very wrong. <a href="models.html#m-calib">Calibration</a>',
            'Forecast rain is uncertain, especially heavy, local rain. <a href="models.html#m-rain">Rain</a>',
            'The flood model has only been compared with the tide, not yet with a real flood. The river bed is not surveyed and buildings are not obstacles in the model. When the 2 m model is missing (for example, while the supercomputer is in maintenance), the coarser 20 m backup is shown. <a href="models.html#m-fluxos">Flooding</a>',
            'The Watch, Warning and Alert limits are provisional, not yet agreed with the authorities. <a href="models.html#m-impact">Levels</a>',
            'The depth map shows the maximum depth of the whole period, not when the water arrives, and does not indicate safe places.',
            'In the 3D view the water is the forecast\'s, but houses, fronts, roofs and trees are drawn and most heights are estimated: to read the depth at a place, use the map. <a href="models.html#m-view">3D view</a>',
            'Data or model failures can leave forecasts missing or outdated; in that case the site shows “No reliable data”.',
        ),
    ),
    "prod_h": ("Produtos de previsão de chuva utilizados", "Rainfall forecast products used"),
    "prod_p": ("Todas as previsões de chuva gratuitas disponíveis para a bacia são recolhidas a cada ciclo e ordenadas pela chuva "
               "acumulada; os três cenários (inferior, central, superior) são previsões reais escolhidas nos totais P10, P50 e P90. "
               "Estado na previsão mais recente ({c}): {n} previsões.",
               "Every free rainfall forecast available for the basin is collected each cycle and ranked by cumulative rain; "
               "the three scenarios (lower, central, upper) are real forecasts picked at the P10, P50 and P90 totals. "
               "Status in the latest forecast ({c}): {n} forecasts."),
    "prod_p0": ("Todas as previsões de chuva gratuitas disponíveis para a bacia são recolhidas a cada ciclo e ordenadas pela chuva acumulada.",
                "Every free rainfall forecast available for the basin is collected each cycle and ranked by cumulative rain."),
    "prod_centre": ("Centro", "Centre"),
    "prod_model": ("Produto", "Product"),
    "prod_type": ("Tipo", "Type"),
    "prod_grid": ("Resolução nominal", "Nominal grid"),
    "prod_via": ("Obtido via", "Obtained via"),
    "prod_ens": ("Conjunto ({n} membros)", "Ensemble ({n} members)"),
    "prod_ens0": ("Conjunto", "Ensemble"),
    "prod_det": ("Determinística", "Deterministic"),
    "prod_fail": ("indisponível nesta previsão", "unavailable in this forecast"),
    "prod_ai": ("modelo de IA", "AI model"),
    "about_data_h": ("Dados e créditos", "Data and credits"),
    "credits": (
        "Projeto BUR_PC (INTERREG-POCTEP), Universidade de Évora e parceiros. "
        "Dados meteorológicos: ECMWF Open Data (IFS), licença CC-BY-4.0, © ECMWF. "
        "Modelos: SUMMA, mizuRoute e FLUXOS (com o visualizador 3D FLUXOS e a sua camada de ruas). Mapa de base, ruas, edifícios e equipamentos: © contribuidores do OpenStreetMap (ODbL). Contornos de edifícios em falta: Microsoft (ODbL). Postos de transformação: E-REDES, Portal Open Data (CC BY 4.0). Uso do solo: COS 2025, Direção-Geral do Território. "
        "Este sítio não utiliza cookies nem ferramentas de seguimento.",
        "BUR_PC project (INTERREG-POCTEP), University of Évora and partners. "
        "Weather data: ECMWF Open Data (IFS), CC-BY-4.0 licence, © ECMWF. "
        "Models: SUMMA, mizuRoute and FLUXOS (with the FLUXOS 3-D viewer and its street layer). Base map, streets, buildings and facilities: © OpenStreetMap contributors (ODbL). Missing building outlines: Microsoft (ODbL). Transformer stations: E-REDES Open Data Portal (CC BY 4.0). Land use: COS 2025, Direção-Geral do Território. "
        "This site uses no cookies and no tracking.",
    ),
}

ICONS = {
    "none": '<svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21" fill="none" stroke="currentColor" stroke-width="4"/><path d="M14 25l7 7 14-15" fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "watch": '<svg viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21" fill="none" stroke="currentColor" stroke-width="4"/><circle cx="24" cy="14" r="3" fill="currentColor"/><path d="M24 22v14" stroke="currentColor" stroke-width="4.5" stroke-linecap="round"/></svg>',
    "warning": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 4L46 42H2z" fill="none" stroke="currentColor" stroke-width="4" stroke-linejoin="round"/><path d="M24 18v12" stroke="currentColor" stroke-width="4.5" stroke-linecap="round"/><circle cx="24" cy="36" r="2.6" fill="currentColor"/></svg>',
    "alert": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M15 3h18l12 12v18L33 45H15L3 33V15z" fill="currentColor"/><path d="M24 12v16" stroke="#fff" stroke-width="5" stroke-linecap="round"/><circle cx="24" cy="36" r="3" fill="#fff"/></svg>',
    "unknown": '<svg viewBox="0 0 48 48" aria-hidden="true"><path d="M24 3l21 21-21 21L3 24z" fill="none" stroke="currentColor" stroke-width="4" stroke-linejoin="round"/><path d="M18.5 19.5a5.5 5.5 0 1 1 7.6 5.1c-1.4.7-2.1 1.5-2.1 3" fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round"/><circle cx="24" cy="34" r="2.6" fill="currentColor"/></svg>',
}


def _esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


from . import site_models  # noqa: E402
from .site_es import ES, MESSAGES_ES  # noqa: E402

LANGS = ("pt", "es", "en")  # display order of the language toggle


def _texts(key) -> dict:
    pt, en = T[key]
    return {"pt": pt, "en": en, "es": ES.get(key, en)}


class _I18n:
    def __init__(self, languages):
        order = [lang for lang in LANGS if lang in languages]
        if not order or not ({"pt", "en"} & set(order)):
            raise ValueError("languages must include 'pt' and/or 'en'")
        self.langs = tuple(order)

    def raw(self, key, **kw):
        """Multilingual HTML (one span per language) for a trusted template string."""
        return self._spans(_texts(key), kw)

    def _spans(self, values, kw):
        out = []
        for lang in self.langs:
            text = values.get(lang) or values.get("en") or values.get("pt") or ""
            if kw:
                text = text.format(**{k: v if isinstance(v, _Html) else _esc(v) for k, v in kw.items()})
            out.append(f'<span lang="{lang}">{text}</span>')
        return "".join(out)

    def plain(self, key, lang=None, **kw):
        lang = lang or self.langs[0]
        text = _texts(key)[lang]
        return text.format(**{k: _esc(v) for k, v in kw.items()}) if kw else text

    def level_label(self, level):
        return self.raw(f"lvl_{level}")


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _parse_ts(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def _fmt_ts(value) -> str:
    ts = _parse_ts(value)
    return ts.strftime("%d-%m-%Y %H:%M UTC") if ts else ""


class _Html(str):
    """Trusted HTML passed as a value into a translated template (not escaped)."""


def _time_tag(value) -> str:
    ts = _parse_ts(value)
    if ts is None:
        return _esc(value or "")
    return f'<time datetime="{_esc(ts.strftime("%Y-%m-%dT%H:%M:%SZ"))}">{_fmt_ts(value)}</time>'


def _num(value, digits=0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "–"
    return f"{number:,.{digits}f}".replace(",", " ") if digits == 0 else f"{number:.{digits}f}"


def _level(value) -> str:
    return value if value in LEVELS else "unknown"


def _badge(i18n: _I18n, level: str) -> str:
    level = _level(level)
    return (
        f'<span class="badge lvl-{level}">{ICONS[level]}{i18n.level_label(level)}</span>'
    )


# ---------------------------------------------------------------- charts


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    import math

    exp = math.floor(math.log10(value))
    base = 10**exp
    for mult in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if value <= mult * base:
            return mult * base
    return 10 * base


def _ticks(vmax: float, n: int = 4):
    return [vmax * i / n for i in range(n + 1)]


def _time_labels(times, plot_x0, plot_w, n_labels=6):
    count = len(times)
    if count == 0:
        return ""
    step = max(1, (count - 1) // (n_labels - 1)) if count > 1 else 1
    out = []
    for i in range(0, count, step):
        ts = _parse_ts(times[i])
        if ts is None:
            continue
        x = plot_x0 + (plot_w * i / max(1, count - 1))
        last = i + step >= count and i != 0
        anchor = "end" if last else ("start" if i == 0 else "middle")   # edge labels stay inside the plot
        out.append(
            f'<text class="t-lbl" x="{x:.1f}" y="{{y}}" text-anchor="{anchor}">{ts.strftime("%d/%m %Hh")}</text>'
        )
    return "".join(out)


def _cursor_attr(times, xs, y0, y1, series=None) -> str:
    """Time->x mapping so the page can draw a moving time cursor synced with the animated maps.
    ``series`` (optional) = [{"l": {lang: label}, "u": unit, "v": values per time, "c": colour key,
    "d": decimals}] for the hover read-out (app.js)."""
    pts, keep = [], []
    for i, (t, x) in enumerate(zip(times, xs)):
        dt = _parse_ts(t)
        if dt is not None:
            pts.append((int(dt.timestamp()), round(float(x), 1)))
            keep.append(i)
    if len(pts) < 2:
        return ""
    doc = {"t": [p[0] for p in pts], "x": [p[1] for p in pts], "y0": y0, "y1": y1}
    if series:
        out = []
        for sr in series:
            v = list(sr.get("v") or [])
            d = sr.get("d", 1)
            vals = [None if i >= len(v) or v[i] is None else round(float(v[i]), d) for i in keep]
            out.append({"l": sr["l"], "u": sr.get("u", ""), "c": sr.get("c", ""), "v": vals})
        doc["s"] = out
    return f" data-cursor='{_esc(json.dumps(doc, ensure_ascii=False))}'"


def _sl(i18n: "_I18n", key: str) -> dict:
    """Plain-text label of ``key`` in every site language (hover read-out)."""
    return {lang: re.sub(r"\s*\([^)]*\)$", "", i18n.plain(key, lang)) for lang in i18n.langs}


def _scn_series(i18n: "_I18n", vals: dict, unit: str, d: int = 1, keys=("up", "ce", "lo")) -> list:
    names = {"lo": "scn_lower", "ce": "scn_median", "up": "scn_upper"}
    return [{"l": _sl(i18n, names[k]), "u": unit, "v": vals[k], "c": k, "d": d} for k in keys if vals.get(k)]


def _precip_chart(i18n: _I18n, screening: dict, ens: dict | None = None) -> str:
    series = screening.get("areal_mean_precip_mm") or {}
    times = series.get("times_utc") or []
    interval = [float(v) for v in (series.get("interval_mm") or [])]
    cumulative = [float(v) for v in (series.get("cumulative_mm") or [])]
    count = min(len(times), len(interval))
    if count == 0:
        return ""
    times, interval = times[:count], interval[:count]
    cumulative = cumulative[:count] if len(cumulative) >= count else []
    w, h = 480, 285   # same box as before (page layout unchanged), now two panels sharing the time axis
    x0, x1 = 44, w - 14
    uy0, uy1 = 16, 112          # upper: rain per 3-h interval
    ly0, ly1 = 140, h - 42      # lower: cumulative rain
    pw, uh, lh = x1 - x0, uy1 - uy0, ly1 - ly0
    slot = pw / count
    xs = [x0 + slot * (i + 0.5) for i in range(count)]
    # every forecast (all sources) sampled at the chart's interval-end times
    band, members = None, []
    if ens and ens.get("cum_p90") and screening.get("forecast_cycle"):
        c0 = _parse_ts(screening.get("forecast_cycle"))
        def at(arr, t):
            dt = _parse_ts(t)
            k = int(round((dt - c0).total_seconds() / 3600)) - 1 if dt and c0 else -1
            return float(arr[min(max(k, 0), len(arr) - 1)])
        band = {k: [at(ens[k], t) for t in times] for k in ("cum_p10", "cum_p50", "cum_p90")}
        mstep = int(ens.get("member_cum_step_h") or 0)
        def at_m(arr, t):
            dt = _parse_ts(t)
            j = int(round((dt - c0).total_seconds() / 3600 / mstep)) - 1 if dt and c0 else -1
            return float(arr[min(max(j, 0), len(arr) - 1)])
        members = [[at_m(a, t) for t in times] for a in (ens.get("member_cum") or []) if a] if mstep else []
        for nm, arr in (ens.get("scenario_cum") or {}).items():
            band["s_" + nm] = [at(arr, t) for t in times]
    # upper panel: per-interval rain of all forecasts -> median (blue bar) + P10-P90 range (grey box);
    # without the per-forecast series (older forecasts) the ECMWF control bars as before
    istats = None
    if members:
        import numpy as _np
        cm = _np.array(members)
        inc = _np.diff(_np.concatenate([_np.zeros((cm.shape[0], 1)), cm], axis=1), axis=1).clip(min=0)
        istats = {q: _np.percentile(inc, v, axis=0).round(2).tolist() for q, v in (("p10", 10), ("p50", 50), ("p90", 90))}
    top = max(istats["p90"]) if istats else max(interval)
    ymax = _nice_max(top * 1.1 if top > 0 else 1)
    cvals = (cumulative or []) + (band["cum_p90"] + band.get("s_upper", []) if band else [])
    cvals += [max(m) for m in members]
    # rain thresholds of the screening (basin-mean total over 72 h), drawn on the cumulative axis like the
    # flow thresholds: the curve crossing a line means that total is reached within the window
    rthr = {}
    for lvl in ("watch", "warning", "alert"):
        v = ((screening.get("thresholds") or {}).get(lvl) or {}).get("72")
        if v is not None:
            rthr[lvl] = float(v)
    cmax = None
    if cvals and max(cvals) > 0:
        cmax = _nice_max(max(max(cvals) * 1.05, rthr.get("watch", 0) * 1.15))
    if istats:
        hover = [{"l": _sl(i18n, "int_med"), "u": "mm", "v": istats["p50"], "c": "bar"},
                 {"l": _sl(i18n, "int_p90"), "u": "mm", "v": istats["p90"], "c": "rng"}]
    else:
        hover = [{"l": _sl(i18n, "interval"), "u": "mm", "v": interval, "c": "bar"}]
    if cumulative:
        hover.append({"l": _sl(i18n, "cum_ctl"), "u": "mm", "v": cumulative, "c": "cum"})
    if band:
        hover += _scn_series(i18n, {"up": band.get("s_upper"), "ce": band.get("s_central"), "lo": band.get("s_lower")}, "mm")
    cursor = _cursor_attr(times, xs, uy0, ly1, hover)
    parts = [
        f'<svg class="chart" viewBox="0 0 {w} {h}"{cursor} role="img" aria-label="{_esc(i18n.plain("precip_h"))} / {_esc(i18n.plain("precip_h", "en"))}">'
    ]
    def yu(v):
        return uy1 - uh * v / ymax
    def yl(v):
        return ly1 - lh * v / cmax
    for tick in _ticks(ymax, 2):
        parts.append(f'<line class="gridl" x1="{x0}" x2="{x1}" y1="{yu(tick):.1f}" y2="{yu(tick):.1f}"/>')
        parts.append(f'<text x="{x0 - 6}" y="{yu(tick) + 4:.1f}" text-anchor="end">{tick:g}</text>')
    barw = max(1.5, slot * 0.72)
    for i in range(count):
        x = x0 + slot * i + (slot - barw) / 2
        if istats:
            lo, md, hi = istats["p10"][i], istats["p50"][i], min(istats["p90"][i], ymax)
            if hi > lo:
                parts.append(f'<rect class="irng" x="{x - 1:.1f}" y="{yu(hi):.1f}" width="{barw + 2:.1f}" height="{yu(lo) - yu(hi):.1f}"/>')
            if md > 0:
                parts.append(f'<rect class="bar" x="{x:.1f}" y="{yu(md):.1f}" width="{barw:.1f}" height="{uy1 - yu(md):.1f}"/>')
        elif interval[i] > 0:
            parts.append(f'<rect class="bar" x="{x:.1f}" y="{yu(interval[i]):.1f}" width="{barw:.1f}" height="{uy1 - yu(interval[i]):.1f}"/>')
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{uy1}" y2="{uy1}"/>')
    if cmax:
        for tick in _ticks(cmax, 2):
            parts.append(f'<line class="gridl" x1="{x0}" x2="{x1}" y1="{yl(tick):.1f}" y2="{yl(tick):.1f}"/>')
            parts.append(f'<text x="{x0 - 6}" y="{yl(tick) + 4:.1f}" text-anchor="end">{tick:g}</text>')
        if band:
            if members:   # every forecast used, thin grey, under the band and the scenarios
                parts.append('<g class="mems">' + "".join(
                    '<polyline points="' + " ".join(f"{x:.1f},{yl(v):.1f}" for x, v in zip(xs, m)) + '"/>'
                    for m in members) + "</g>")
            up = " ".join(f"{x:.1f},{yl(v):.1f}" for x, v in zip(xs, band["cum_p90"]))
            lo = " ".join(f"{x:.1f},{yl(v):.1f}" for x, v in reversed(list(zip(xs, band["cum_p10"]))))
            parts.append(f'<polygon class="cumband" points="{up} {lo}"/>')
            for nm, cls in (("s_lower", "scn lo"), ("s_central", "scn ce"), ("s_upper", "scn up")):
                if nm in band:
                    parts.append(f'<polyline class="{cls}" points="' + " ".join(f"{x:.1f},{yl(v):.1f}" for x, v in zip(xs, band[nm])) + '"/>')
        if cumulative:
            parts.append('<polyline class="cum" points="' + " ".join(f"{x:.1f},{yl(v):.1f}" for x, v in zip(xs, cumulative)) + '"/>')
        last_y = None
        for name, value in sorted(rthr.items(), key=lambda kv: kv[1]):
            if value > cmax:
                continue
            y = yl(value)
            parts.append(f'<line class="thr thr-{name}" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
            if last_y is not None and last_y - y < 14:
                continue
            last_y = y
            label = i18n.level_label(name).replace("<span ", "<tspan ").replace("</span>", "</tspan>")
            parts.append(f'<text class="thr-t" x="{x1 - 4}" y="{y - 4:.1f}" text-anchor="end">{label}'
                         f'<tspan> {value:g} mm / 72 h</tspan></text>')
    # panel titles, horizontal at the top left of each panel (one tspan per language)
    def _ptitle(key, y):
        spans = "".join(f'<tspan lang="{lg}">{_esc(i18n.plain(key, lg))}</tspan>' for lg in i18n.langs)
        return f'<text class="pnl-t" x="{x0 + 4}" y="{y}" dominant-baseline="hanging">{spans}</text>'
    parts.append(_ptitle("pnl_int", uy0 - 12))
    if cmax:
        parts.append(_ptitle("pnl_cum", ly0 - 14))
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{ly1}" y2="{ly1}"/>')
    parts.append(_time_labels(times, x0 + slot / 2, pw - slot, 4).replace("{y}", str(ly1 + 20)))
    parts.append("</svg>")
    legend = (
        '<p class="legend">'
        + (f'<span><i style="background:var(--bar)"></i>{i18n.raw("int_med")}</span>'
           f'<span><i class="irngc"></i>{i18n.raw("int_rng")}</span>' if istats
           else f'<span><i style="background:var(--bar)"></i>{i18n.raw("interval")}</span>')
        + (f'<span><i style="background:var(--cum)"></i>{i18n.raw("cum_ctl")}</span>' if cmax and cumulative else "")
        + (f'<span><i class="ln memc"></i>{i18n.raw("ens_members", n=len(members))}</span>' if members else "")
        + (f'<span><i style="background:var(--band)"></i>{i18n.raw("ens_band")}</span>'
           f'<span><i class="ln selc"></i>{i18n.raw("scn_sel")}</span><span><i class="ln othc"></i>{i18n.raw("scn_oth")}</span>'
           if band else "")
        + "</p>"
    )
    return "".join(parts) + legend


def _hydro_chart(i18n: _I18n, summary: dict) -> str:
    times = summary.get("times_utc") or []
    q = summary.get("quantiles_m3s") or {}
    p10, p50, p90 = q.get("p10") or [], q.get("p50") or [], q.get("p90") or []
    count = min(len(times), len(p10), len(p50), len(p90))
    if count < 2:
        return ""
    times = times[:count]
    series = {k: [float(v) for v in (q.get(k) or [])][:count] for k in ("p10", "p50", "p90", "min", "max")}
    thresholds = {
        k: float(v) for k, v in (summary.get("thresholds_m3s") or {}).items() if k in ("watch", "warning", "alert")
    }
    data_max = max(series["p90"] + (series["max"] if len(series["max"]) == count else []) + [0.0])
    ymax_raw = max(data_max * 1.1, (min(thresholds.values()) * 1.15) if thresholds else 0, 1.0)
    ymax = _nice_max(ymax_raw)
    w, h = 480, 285   # half-width chart next to its map (close to its on-screen size, so text stays legible)
    x0, x1, y0, y1 = 64, w - 14, 20, h - 42
    pw, ph = x1 - x0, y1 - y0

    def px(i):
        return x0 + pw * i / (count - 1)

    def py(v):
        return y1 - ph * min(v, ymax) / ymax

    cursor = _cursor_attr(times, [px(i) for i in range(count)], y0, y1,
                          _scn_series(i18n, {"up": series["p90"], "ce": series["p50"], "lo": series["p10"]}, "m³/s", 0))
    parts = [
        f'<svg class="chart" viewBox="0 0 {w} {h}"{cursor} role="img" aria-label="{_esc(i18n.plain("hydro_h"))} / {_esc(i18n.plain("hydro_h", "en"))}">'
    ]
    for tick in _ticks(ymax):
        y = py(tick)
        parts.append(f'<line class="gridl" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text x="{x0 - 6}" y="{y + 4:.1f}" text-anchor="end">{tick:g}</text>')
    parts.append(f'<text class="ax-t" x="14" y="{y0 + ph / 2:.1f}" transform="rotate(-90 14 {y0 + ph / 2:.1f})" text-anchor="middle">m³/s</text>')
    upper = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(series["p90"]))
    lower = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in reversed(list(enumerate(series["p10"]))))
    parts.append(f'<polygon class="band" points="{upper} {lower}"/>')
    for key in ("min", "max"):
        if len(series[key]) == count:
            pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(series[key]))
            parts.append(f'<polyline class="ext" points="{pts}"/>')
    pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(series["p50"]))
    parts.append(f'<polyline class="med" points="{pts}"/>')
    for key, cls in (("p10", "lo"), ("p50", "ce"), ("p90", "up")):   # scenario lines: the selected one turns red
        pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(series[key]))
        parts.append(f'<polyline class="scn {cls}" points="{pts}"/>')
    last_label_y = None
    for name, value in sorted(thresholds.items(), key=lambda kv: kv[1]):
        if value <= ymax:
            y = py(value)
            parts.append(f'<line class="thr thr-{name}" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
            if last_label_y is not None and last_label_y - y < 14:
                continue   # lines too close: label only the lower one rather than overprint
            last_label_y = y
            label = i18n.level_label(name).replace("<span ", "<tspan ").replace("</span>", "</tspan>")
            parts.append(
                f'<text class="thr-t" x="{x1 - 4}" y="{y - 4:.1f}" text-anchor="end">{label}<tspan> {value:g}</tspan></text>'
            )
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    parts.append(_time_labels(times, x0, pw, 4).replace("{y}", str(y1 + 20)))
    parts.append("</svg>")
    legend = (
        f'<p class="legend"><span><i style="background:var(--band)"></i>{i18n.raw("band")}</span>'
        f'<span><i class="ln selc"></i>{i18n.raw("scn_sel")}</span><span><i class="ln othc"></i>{i18n.raw("scn_oth")}</span>'
        f'<span><i style="background:var(--median)"></i>{i18n.raw("median")}</span>'
        f'<span><i style="background:transparent;border-top:1px dashed var(--mute);height:0"></i>{i18n.raw("minmax")}</span></p>'
    )
    return "".join(parts) + legend


# ---------------------------------------------------------------- content blocks


def _state_label(i18n: _I18n, state) -> str:
    key = {"done": "s_done", "skipped": "s_skipped", "failed": "s_failed"}.get(state, "s_unknown")
    return i18n.raw(key)


def _banner(i18n: _I18n, latest: dict | None, status: dict | None, *, show_h1=True) -> str:
    source = status or latest or {}
    level = _level(source.get("level") or (latest or {}).get("level"))
    label = (latest or {}).get("level_label") or ""
    message = source.get("message") or (latest or {}).get("message") or ""
    message_pt = source.get("message_pt") or (latest or {}).get("message_pt")
    message_html = (
        i18n._spans({"pt": _esc(message_pt), "en": _esc(message), "es": _esc(MESSAGES_ES.get(level, message))}, {})
        if message_pt else _esc(message)
    )
    cycle = source.get("cycle") or (latest or {}).get("cycle")
    updated = (latest or {}).get("updated_at") or source.get("finished_at")
    meta = []
    if updated:
        meta.append(f"{i18n.raw('updated')}: {_time_tag(updated)}")
    if cycle:
        meta.append(f"{i18n.raw('cycle')}: {_time_tag(cycle)}")
    tag = "h1" if show_h1 else "h2"
    detail = i18n.raw(f"lvl_{level}_d")
    extra = f'<p class="meta"><span class="mono">{_esc(label)}</span></p>' if label and label.lower() not in {
        i18n.plain(f"lvl_{level}", "pt").lower(),
        i18n.plain(f"lvl_{level}", "en").lower(),
    } else ""
    return (
        f'<div class="banner lvl-{level}" role="status" aria-live="polite">{ICONS[level]}<div>'
        f"<{tag}>{i18n.level_label(level)}</{tag}><p>{detail}</p>"
        f'{"<p>" + message_html + "</p>" if message else ""}'
        f'<p class="meta">{" · ".join(meta)}</p></div>'
        f'<div class="b-actions"><a class="btn" href="https://www.prociv.gov.pt" rel="noopener">{i18n.raw("official_btn")} ↗</a>'
        f'<span class="b-112">112</span></div></div>'
    )


# ECMWF open data appears ~6-7 h after the run time (00/06/12/18 UTC); the whole chain then takes
# ~1.5 h on the laptop (rain sources, 3 hydrology runs, 3 FLUXOS runs). Estimates shown on the page.
ECMWF_PUBLISH_DELAY_H = 7.0      # short 06/18 UTC runs


def ecmwf_publish_delay_h(run_hour: int) -> float:
    """Typical delay of ECMWF open data after the run time: the long 00/12 UTC runs (15 days)
    appear ~8 h later, the short 06/18 UTC runs ~7 h later."""
    return 8.0 if int(run_hour) % 12 == 0 else ECMWF_PUBLISH_DELAY_H
CHAIN_TYPICAL_H = 1.5
CYCLE_STEP_H = 6


def _forecast_timing(i18n: _I18n, data: dict) -> str:
    """Time bar: run used -> results published -> NOW -> next run available -> new results.
    Positions and the "x h ago / in x h" labels are drawn live by app.js (static page)."""
    from datetime import timedelta as _td

    status = data.get("status") or {}
    c0 = _parse_ts(status.get("cycle"))
    if c0 is None:
        return ""
    ens = data.get("precip_ens") or {}
    srcs = [k for k, v in (ens.get("sources") or {}).items() if not str(v).startswith("failed")]
    others = max(0, len(srcs) - 1)
    done = _parse_ts(status.get("finished_at"))
    nxt = c0 + _td(hours=CYCLE_STEP_H)
    pub = nxt + _td(hours=ecmwf_publish_delay_h(nxt.hour))
    res = pub + _td(hours=CHAIN_TYPICAL_H)
    last = i18n.raw("fc_last", t=_Html(_time_tag(c0.isoformat())), s=others, n=ens.get("members_total") or "?")
    nxt_html = i18n.raw("fc_next", t=_Html(_time_tag(nxt.isoformat())), p=_Html(_time_tag(pub.isoformat())),
                        r=_Html(_time_tag(res.isoformat())))
    events = [("run", c0, "tl_run", {"h": f"{c0:%H}"}), ("done", done, "tl_done", {}),
              ("nextpub", pub, "tl_nextpub", {"h": f"{nxt:%H}"}), ("nextres", res, "tl_nextres", {})]
    legend = []
    for i, (key, t, label, kw) in enumerate([e for e in events if e[1] is not None], start=1):
        legend.append(f'<li class="tl-{key}" data-t="{t.isoformat()}" data-n="{i}"><span class="tl-n">{i}</span>'
                      f'<span><strong>{i18n.raw(label, **kw)}</strong><span class="tl-when"></span></span></li>')
    return (f'<div class="fctiming" aria-label="{_esc(i18n.plain("tl_h"))}">'
            f'<div class="tl-head"><strong>{i18n.raw("tl_h")}</strong></div>'
            f'<div class="tl-bar" aria-hidden="true"><div class="tl-past"></div><div class="tl-now"><span></span></div></div>'
            f'<ol class="tl-legend">{"".join(legend)}</ol>'
            f'<p class="tl-detail">{last}<br>{nxt_html}</p></div>')


def _stages(i18n: _I18n, status: dict) -> str:
    stages = status.get("stages") or {}
    items = []
    for key, label in (("screening", "st_screening"), ("hydrology", "st_hydrology"), ("hydraulics", "st_hydraulics")):
        stage = stages.get(key) or {}
        items.append(f"<li><strong>{i18n.raw(label)}</strong>: {_state_label(i18n, stage.get('state'))}</li>")
    return f'<section class="card"><h2>{i18n.raw("stages")}</h2><ul class="stages">{"".join(items)}</ul>{_errors(i18n, status)}</section>'


_ERR_KEYS = {"IfsUnavailable": "err_data", "ModelRunError": "err_model", "TimeoutExpired": "err_model"}


def _errors(i18n: _I18n, status: dict) -> str:
    """Plain-language explanation of what failed; the raw records go into 'Technical details'."""
    if status.get("_running_since"):  # this cycle is being computed again right now
        return (f'<div class="runbox"><h3>{i18n.raw("run_h")}</h3>'
                f'<p>{i18n.raw("run_p", t=_fmt_ts(status["_running_since"]) or "–")}</p></div>')
    errors = status.get("errors") or []
    if not errors:
        return ""
    stage_key = {"screening": "step1_t", "state": "step2_t", "hydrology": "step2_t", "hydraulics": "step3_t"}
    lines, seen = [], set()
    for e in errors[:10]:
        if not isinstance(e, dict):
            continue
        key = (e.get("stage"), _ERR_KEYS.get(e.get("type"), "err_other"))
        if key in seen:
            continue
        seen.add(key)
        stage = i18n.raw(stage_key.get(e.get("stage"), "step2_t"))
        lines.append(f"<li><strong>{stage}:</strong> {i18n.raw(key[1])}</li>")
    retry = f'<p class="retry">{i18n.raw("err_retry")}</p>' if status.get("retry_pending") else ""
    raw = "".join(f"<li class='mono'>{_esc(e if isinstance(e, str) else json.dumps(e, ensure_ascii=False))}</li>"
                  for e in errors[:10])
    return (f'<div class="errbox"><h3>{i18n.raw("err_h")}</h3><ul>{"".join(lines)}</ul>{retry}'
            f'{_details(i18n, "<ul>" + raw + "</ul>")}</div>')


def _reasons(i18n: _I18n, decision: dict | None) -> str:
    reasons = (decision or {}).get("reasons") or []
    if not reasons:
        return ""
    return (
        f'<p class="muted">{i18n.raw("reasons")}: '
        + ", ".join(f"<code>{_esc(r)}</code>" for r in reasons)
        + "</p>"
    )


def _scn_buttons(i18n: _I18n, cls: str = "", available: set | None = None) -> str:
    """Lower / Median / Upper rainfall-scenario switch (median selected by default). All switches on
    the page are linked: choosing a scenario anywhere switches every map, chart and the 3-D viewer."""
    btn = "".join(
        f'<button type="button" class="seg" data-scn="{k}" aria-pressed="{"true" if k == "central" else "false"}"'
        f'{"" if available is None or k in available else " disabled"}>'
        f'{i18n.raw(lbl)}</button>'
        for k, lbl in (("lower", "scn_lower"), ("central", "scn_median"), ("upper", "scn_upper")))
    return f'<div class="segs scnsw {cls}" role="group" aria-label="{_esc(i18n.plain("scn_col"))}">{btn}</div>'


def _anim_map(i18n: _I18n, kind: str, data_src: str | None, geo_src: str, title_key: str, unit_key: str,
              scenarios: bool = False) -> str:
    """Right-hand animated Leaflet map (rain on the forecast grid or flow per reach)."""
    if not data_src:
        return ""
    return (
        f'<div class="animmap"><div class="am-head"><h3>{i18n.raw(title_key)}</h3></div>'
        f'<div class="amap" id="{kind}-map" data-kind="{kind}" data-src="{_esc(data_src)}" data-geo="{_esc(geo_src)}" '
        f'role="region" aria-label="{_esc(i18n.plain(title_key))}"></div>'
        f'<div class="animctl">'
        f'<input type="range" class="slider" min="0" max="0" value="0" aria-label="time">'
        f'<span class="tlabel"></span></div>'
        f'<div class="ramp" data-unit="{_esc(i18n.plain(unit_key))}"></div>'
        + f'<p class="maplegend"><span class="muted">{i18n.raw("lg_toggle")}</span></p>'
        + '</div>'
    )


def _wide_layout(chart: str, map_html: str, side: str, side_title: str = "") -> str:
    """Sections 1 and 2 (shown side by side): chart on top, its animated map below, then the
    forecast list / peaks table collapsed."""
    folded = (f'<details class="tech s12-more"><summary>{side_title}</summary>{side}</details>'
              if side and side_title else side)
    return f'<div class="wide-chart"><div class="clockbadge chartclock"></div>{chart}</div>{map_html or ""}{folded}'


def _split(left: str, right: str) -> str:
    return f'<div class="split"><div>{left}</div>{right}</div>' if right else left


def _sources_block(i18n: _I18n, ens: dict | None, details_out: list | None = None) -> str:
    """Which precipitation products were used, which failed, and the three chosen scenarios."""
    if not ens or not ens.get("sources"):
        return ""
    rows = "".join(
        f"<tr><td>{_esc(name)}</td><td>{'✓ ' + _esc(st) if not str(st).startswith('failed') else '✗ ' + _esc(st)}</td></tr>"
        for name, st in ens["sources"].items())
    chosen = "".join(
        f"<li><strong>{i18n.raw('scn_' + k)}:</strong> {_esc(v.get('source'))} · {_esc(v.get('member'))} — "
        f"{_num(v.get('total_mm'), 1)} mm / {ens.get('window_h', 72)} h</li>"
        for k, v in (ens.get("scenarios") or {}).items())
    if details_out is not None:   # the per-source table goes into the section's single "technical details"
        details_out.append(f'<h3>{i18n.raw("src_tbl_h")}</h3><div class="tablewrap"><table><tbody>{rows}</tbody></table></div>')
    return (f'<h3>{i18n.raw("src_h")}</h3><p class="muted">{i18n.raw("src_p", n=ens.get("members_total", "–"))}</p>'
            f'<ul class="scnlist">{chosen}</ul>')


def _screening_block(i18n: _I18n, screening: dict | None, rain_src: str | None = None, geo: str = "",
                     ens: dict | None = None) -> str:
    if not screening:
        return ""
    scn_src = (rain_src.replace("precip_grid.json", "precip_scenarios.json")
               if rain_src and ens and ens.get("_scn_file") else None)
    src_details: list = []
    chart = _wide_layout(_precip_chart(i18n, screening, ens),
                         _anim_map(i18n, "rain", scn_src or rain_src, geo + "hrus.geojson",
                                   "rainmap_scn_h" if scn_src else "rainmap_h", "rainmap_unit", scenarios=bool(ens)),
                         _sources_block(i18n, ens, src_details), i18n.raw("src_h"))
    thresholds = screening.get("thresholds") or {}
    rows = []
    for win in screening.get("windows") or []:
        hours = str(win.get("hours"))
        limits = []
        for level in ("watch", "warning"):
            limit = (thresholds.get(level) or {}).get(hours)
            if limit is not None:
                limits.append(f"{i18n.level_label(level)} ≥ {_num(limit)} mm")
        rows.append(
            "<tr>"
            f"<td>{_esc(hours)} h</td><td>{_num(win.get('max_areal_mean_mm'), 1)}</td>"
            f"<td>{_num(win.get('max_hru_mm'), 1)}</td><td>{_time_tag(win.get('start_utc'))}</td>"
            f"<td>{' · '.join(limits) or '–'}</td></tr>"
        )
    table = (
        f'<h3>{i18n.raw("win_h")}</h3><div class="tablewrap"><table><thead><tr><th>{i18n.raw("win_hours")}</th>'
        f'<th>{i18n.raw("win_basin")}</th><th>{i18n.raw("win_hru")}</th><th>{i18n.raw("win_start")}</th>'
        f'<th>{i18n.raw("win_limits")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        if rows
        else ""
    )
    return (
        f'<section class="card" id="precip"><h2><span class="num">1</span>{i18n.raw("precip_h")}</h2><p class="muted">{i18n.raw("precip_p")}</p>'
        f"{chart}{_details(i18n, ''.join(src_details) + table + _reasons(i18n, screening.get('decision')))}</section>"
    )


def _dams_block(i18n: _I18n, doc: dict | None) -> str:
    """Storage behind each dam and the peak at the outlet for the three release cases (dams.py)."""
    if not doc or not doc.get("dams"):
        return ""

    def span(v, nd=0):
        a, b = _num(v.get("lower"), nd), _num(v.get("upper"), nd)
        return a if a == b else f"{a}–{b}"
    rows = []
    for d in doc["dams"]:
        cap, now = float(d["capacity_hm3"]), float(d["now_hm3"])
        pct = max(0, min(100, round(100 * now / cap)))
        full = d.get("full_utc") or {}
        if pct >= 100:
            fills = i18n.raw("dm_now")
        elif full.get("central"):
            fills = i18n.raw("dm_yes", t=_fmt_ts(full["central"]))
        elif full.get("upper"):
            fills = i18n.raw("dm_maybe", t=_fmt_ts(full["upper"]))
        else:
            fills = i18n.raw("dm_no")
        rows.append(f'<tr><td>{_esc(d["name"])}<small>{i18n.raw("dm_date", t=_fmt_ts(d["measured_utc"])[:10])}</small></td>'
                    f'<td><span class="dambar" aria-hidden="true"><i style="width:{pct}%"></i></span>{pct}%</td>'
                    f'<td class="num">{_num(max(0.0, cap - now), 0)}</td><td class="num">{span(d["inflow_hm3"], 1)}</td><td>{fills}</td></tr>')
    cases = []
    for c in ("hold", "spill", "preventive"):
        pk = {k: v["peak_m3s"] for k, v in doc["cases"][c].items()}
        used = c == ("spill" if doc.get("used") == "spill" else "hold")
        cases.append(f'<tr><td>{i18n.raw("dm_" + c)}{" <small>" + i18n.raw("dm_used") + "</small>" if used else ""}</td>'
                     + "".join(f'<td class="num">{_num(pk.get(k), 0)}</td>' for k in ("lower", "central", "upper")) + "</tr>")
    return (f'<section class="card" id="dams"><h2>{i18n.raw("dm_h")}</h2><p class="muted">{i18n.raw("dm_p")}</p><div class="landuse">'
            f'<div class="imptable damlist"><table><thead><tr>' + "".join(f"<th>{i18n.raw(k)}</th>" for k in ("dm_c_dam", "dm_c_fill", "dm_c_free", "dm_c_in", "dm_c_full"))
            + f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<h3>{i18n.raw("dm_c_peak")}</h3><div class="imptable"><table><thead><tr><th>{i18n.raw("dm_c_case")}</th>'
            + "".join(f'<th>{i18n.raw(k)}</th>' for k in ("scn_lower", "scn_median", "scn_upper"))
            + f'</tr></thead><tbody>{"".join(cases)}</tbody></table></div>'
            f'<p class="muted">{i18n.raw("dm_note", n=", ".join(doc.get("not_modelled") or []))}</p></div></section>')


def _hydrology_block(i18n: _I18n, summary: dict | None, flow_src: str | None = None, geo: str = "") -> str:
    if not summary:
        return ""
    flow_map = _anim_map(i18n, "flow", flow_src, geo + "rivers.geojson",
                         "flowmap_scn_h" if summary.get("scenario_levels") else "flowmap_h", "flowmap_unit",
                         scenarios=bool(summary.get("scenario_levels")))
    hydro_chart = _hydro_chart(i18n, summary)
    peak = summary.get("peak") or {}
    peak_txt = i18n.raw(
        "peak_txt",
        p50=_num(peak.get("p50_m3s")),
        p90=_num(peak.get("p90_m3s")),
        mx=_num(peak.get("max_m3s")),
        t=_fmt_ts(peak.get("time_of_p50_peak_utc")) or "–",
        n=summary.get("members", "–"),
    )
    thresholds = summary.get("thresholds_m3s") or {}
    probs = summary.get("exceedance_probability") or {}
    rows = []
    if summary.get("scenario_levels"):
        pk = summary.get("scenario_peaks_m3s") or {}
        srows = "".join(
            f"<tr><td>{i18n.raw('scn_' + n)}</td><td>{_num(pk.get(n))} m³/s</td><td>{_badge(i18n, lv)}</td></tr>"
            for n, lv in summary["scenario_levels"].items())
        peak_txt = i18n.raw("scn_peak_txt", t=_fmt_ts(peak.get("time_of_p50_peak_utc")) or "–")
        table = (f'<h3>{i18n.raw("scn_h")}</h3><div class="tablewrap"><table><thead><tr><th>{i18n.raw("scn_col")}</th>'
                 f'<th>{i18n.raw("peak")}</th><th>{i18n.raw("exc_level")}</th></tr></thead><tbody>{srows}</tbody></table></div>')
        state = summary.get("initial_state") or {}
        state_html = (f'<p class="muted">{i18n.raw("state0")}: '
                      f'{i18n.raw("state0_txt", t=_fmt_ts(state.get("valid_time_utc")), a=_num(state.get("age_hours"), 1))}</p>'
                      if state.get("valid_time_utc") else "")
        return (
            f'<section class="card" id="hydrology"><h2><span class="num">2</span>{i18n.raw("hydro_h")}</h2>'
            f'<p class="muted">{i18n.raw("hydro_p_scn")}</p>'
            f'{_wide_layout(hydro_chart, flow_map, "<h3>" + i18n.raw("peak") + "</h3><p>" + peak_txt + "</p>" + table, i18n.raw("peak_more"))}'
            f'{_details(i18n, state_html + _reasons(i18n, summary.get("decision")))}</section>'
        )
    for level in ("watch", "warning", "alert"):
        if level not in thresholds and level not in probs:
            continue
        p = max(0.0, min(1.0, float(probs.get(level, 0) or 0)))
        rows.append(
            f"<tr><td>{_badge(i18n, level)}</td><td>{_num(thresholds.get(level))}</td>"
            f'<td><div class="prob"><div class="track" aria-hidden="true"><div class="fill" style="width:{p * 100:.0f}%"></div></div>'
            f"<strong>{p * 100:.0f} %</strong></div></td></tr>"
        )
    table = (
        f'<h3>{i18n.raw("exc_h")}</h3><div class="tablewrap"><table><thead><tr><th>{i18n.raw("exc_level")}</th>'
        f'<th>{i18n.raw("exc_thr")}</th><th>{i18n.raw("exc_prob")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        if rows
        else ""
    )
    state = summary.get("initial_state") or {}
    state_html = ""
    if state.get("valid_time_utc"):
        state_html = (
            f'<p class="muted">{i18n.raw("state0")}: '
            f'{i18n.raw("state0_txt", t=_fmt_ts(state.get("valid_time_utc")), a=_num(state.get("age_hours"), 1))}</p>'
        )
    return (
        f'<section class="card" id="hydrology"><h2><span class="num">2</span>{i18n.raw("hydro_h")}</h2><p class="muted">{i18n.raw("hydro_p")}</p>'
        f'{_wide_layout(hydro_chart, flow_map, "<h3>" + i18n.raw("peak") + "</h3><p>" + peak_txt + "</p>" + table, i18n.raw("peak_more"))}'
        f'{_details(i18n, state_html + _reasons(i18n, summary.get("decision")))}</section>'
    )


def _tspans(html: str) -> str:
    """Multilingual spans -> SVG tspans (span is not valid inside an SVG text)."""
    return html.replace("<span ", "<tspan ").replace("</span>", "</tspan>")


def _level_ticks(lo: float, hi: float) -> list[float]:
    span = max(hi - lo, 0.1)
    step = next(s for s in (0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0) if span / s <= 6)
    import math

    k0, k1 = math.floor(lo / step), math.ceil(hi / step)
    return [round(k * step, 3) for k in range(k0, k1 + 1)]


def _hires_cmp(doc: dict, hires: dict, key: str = "p50") -> dict | None:
    """Mean error of the 2 m test level against the measurements (same hours as the chart)."""
    obs = doc.get("observed") or {}
    o = {t: v for t, v in zip(obs.get("times_utc") or [], obs.get("level_m") or []) if v is not None}
    d = [float(v) - float(o[t]) for t, v in zip(hires.get("times_utc") or [], hires.get(key) or [])
         if v is not None and t in o]
    if len(d) < 3:
        return None
    return {"n": len(d), "bias_m": sum(d) / len(d), "mae_m": sum(abs(x) for x in d) / len(d)}


def _gauge_chart(i18n: _I18n, doc: dict, hires: dict | None = None) -> str:
    """Forecast level (scenario lines + band) and APA measurements on one time axis: 48 h of
    measurements before the forecast start, then the forecast window."""
    from datetime import timedelta as _td

    pred, obs = doc.get("predicted") or {}, doc.get("observed") or {}
    ptimes = pred.get("times_utc") or []
    if len(ptimes) < 2:
        return ""
    t_start, t_end = _parse_ts(ptimes[0]), _parse_ts(ptimes[-1])
    otimes = [_parse_ts(t) for t in obs.get("times_utc") or []]
    t0 = min([t_start] + [t for t in otimes if t is not None])
    nh = int((t_end - t0).total_seconds() // 3600)
    times = [(t0 + _td(hours=i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(nh + 1)]
    idx = {t: i for i, t in enumerate(times)}

    def on_axis(ts, vals):
        out = [None] * len(times)
        for t, v in zip(ts, vals):
            if t in idx and v is not None:
                out[idx[t]] = float(v)
        return out

    sc = {k: on_axis(ptimes, pred.get(k) or []) for k in ("p10", "p50", "p90")}
    ob = on_axis(obs.get("times_utc") or [], obs.get("level_m") or [])
    hr = {k: on_axis(hires.get("times_utc") or [], hires.get(k) or []) for k in ("p10", "p50", "p90")} if hires else {}
    hr = {k: v for k, v in hr.items() if sum(x is not None for x in v) > 1}
    allv = [v for s in (*sc.values(), ob, *hr.values()) for v in s if v is not None] + [0.0]
    ticks = _level_ticks(min(allv) - 0.1, max(allv) + 0.15)
    lo, hi = ticks[0], ticks[-1]
    w, h = 480, 285
    x0, x1, y0, y1 = 48, w - 12, 20, h - 40
    pw, ph = x1 - x0, y1 - y0

    def px(i):
        return x0 + pw * i / (len(times) - 1)

    def py(v):
        return y1 - ph * (v - lo) / (hi - lo)

    def line(vals, cls):
        segs, cur = [], []
        for i, v in enumerate(vals):
            if v is None:
                if len(cur) > 1:
                    segs.append(cur)
                cur = []
            else:
                cur.append(f"{px(i):.1f},{py(v):.1f}")
        if len(cur) > 1:
            segs.append(cur)
        return "".join(f'<polyline class="{cls}" points="{" ".join(s)}"/>' for s in segs)

    series = [{"l": _sl(i18n, "lvl_obs"), "u": "m", "v": ob, "c": "obs", "d": 2}] + \
        _scn_series(i18n, {"up": sc["p90"], "ce": sc["p50"], "lo": sc["p10"]}, "m", 2)
    if hr.get("p50"):
        series.append({"l": _sl(i18n, "hr2_tip"), "u": "m", "v": hr["p50"], "c": "hr2", "d": 2})
    cursor = _cursor_attr(times, [px(i) for i in range(len(times))], y0, y1, series)
    parts = [f'<svg class="chart lvlchart" viewBox="0 0 {w} {h}"{cursor} role="img" '
             f'aria-label="{_esc(i18n.plain("lvl_h"))}">']
    for tk in ticks:
        y = py(tk)
        parts.append(f'<line class="gridl{" zero" if tk == 0 else ""}" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(f'<text x="{x0 - 6}" y="{y + 4:.1f}" text-anchor="end">{tk:g}</text>')
    parts.append(f'<text class="ax-t" x="14" y="{y0 + ph / 2:.1f}" transform="rotate(-90 14 {y0 + ph / 2:.1f})" text-anchor="middle">m</text>')
    if lo < 0 < hi:
        parts.append(f'<text class="msl-t" x="{x0 + 4}" y="{py(0) - 4:.1f}">{_tspans(i18n.raw("lvl_msl"))}</text>')
    i0 = idx.get(ptimes[0], 0)
    xs = px(i0)
    parts.append(f'<rect class="pastbg" x="{x0}" y="{y0}" width="{xs - x0:.1f}" height="{ph}"/>')
    upper = [(i, v) for i, v in enumerate(sc["p90"]) if v is not None]
    lower = [(i, v) for i, v in enumerate(sc["p10"]) if v is not None]
    if upper and lower:
        pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in upper) + " " + \
            " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in reversed(lower))
        parts.append(f'<polygon class="band" points="{pts}"/>')
    for key, cls in (("p10", "lo"), ("p50", "ce"), ("p90", "up")):
        parts.append(line(sc[key], f"scn {cls}"))
    for key, cls in (("p10", "lo"), ("p50", "ce"), ("p90", "up")):   # 2 m test layer (selected scenario only)
        if hr.get(key):
            parts.append(line(hr[key], f"hr2 {cls}"))
    parts.append(line(ob, "obs"))
    parts.append("".join(f'<circle class="obsdot" cx="{px(i):.1f}" cy="{py(v):.1f}" r="1.9"/>'
                         for i, v in enumerate(ob) if v is not None))
    parts.append(f'<line class="fcstart" x1="{xs:.1f}" x2="{xs:.1f}" y1="{y0}" y2="{y1}"/>'
                 f'<text class="fcstart-t" x="{xs + 4:.1f}" y="{y0 + 48}">{_tspans(i18n.raw("lvl_start"))} ▸</text>')
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    parts.append(_time_labels(times, x0, pw, 4).replace("{y}", str(y1 + 20)))
    parts.append("</svg>")
    legend = (f'<p class="legend"><span><i class="ln obsc"></i>{i18n.raw("lvl_obs")}</span>'
              f'<span><i class="ln selc"></i>{i18n.raw("lvl_pred")} · {i18n.raw("scn_sel")}</span>'
              f'<span><i class="ln upc"></i>{i18n.raw("scn_upper")}</span>'
              f'<span><i class="ln loc"></i>{i18n.raw("scn_lower")}</span>'
              f'<span><i style="background:var(--band)"></i>{i18n.raw("band")}</span>'
              + (f'<span><i class="ln hr2c"></i>{i18n.raw("hr2_leg")}</span>' if hr else "") + '</p>')
    return "".join(parts) + legend


def _webcam_block(i18n: _I18n, cams: list) -> str:
    """Live webcam(s) beside the section 4 strips. The browser loads the image from the owner's
    server every ``refresh_s`` (default 2 min), only while the page is visible and the panel on
    screen (app.js), so their server sees at most one request per viewer per interval."""
    out = []
    for c in cams:
        if not c.get("url"):
            continue
        link = c.get("link") or c["url"]
        credit = _esc(c.get("credit") or "")
        cred_a = _Html(f'<a href="{_esc(link)}" target="_blank" rel="noopener"><strong>{credit}</strong></a>')
        out.append(
            f'<figure class="webcam" data-src="{_esc(c["url"])}" data-refresh="{int(c.get("refresh_s") or 120)}" '
            f'data-upd="{_esc(json.dumps(_sl(i18n, "wc_upd")))}" data-err="{_esc(json.dumps(_sl(i18n, "wc_err")))}">'
            f'<figcaption><strong>{i18n.raw("wc_h")}</strong> <span class="wc-live">●</span> '
            f'<span class="muted">{_esc(c.get("name") or "")}</span> <span class="wc-time"></span></figcaption>'
            f'<div class="wc-frame"><a href="{_esc(link)}" target="_blank" rel="noopener">'
            f'<img alt="{_esc(i18n.plain("wc_h"))}" loading="lazy"></a>'
            f'<button type="button" class="wcfs" title="{_esc(i18n.plain("wc_big"))}" aria-label="{_esc(i18n.plain("wc_big"))}">'
            f'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" '
            f'd="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg></button>'
            f'<dialog class="wc-dlg" aria-label="{_esc(i18n.plain("wc_h"))}"><div class="wc-dlg-head"><span class="wc-dlg-t"></span>'
            + (f'<span class="wc-dlg-c">{i18n.raw("wc_credit", c=cred_a)}</span>' if credit else "")
            + f'<button type="button" class="wc-close" title="{_esc(i18n.plain("wc_close"))}" aria-label="{_esc(i18n.plain("wc_close"))}">✕</button></div>'
            f'<img alt="{_esc(i18n.plain("wc_h"))}"></dialog>'
            + (f'<div class="wcmap" data-lat="{float(c["lat"])}" data-lon="{float(c["lon"])}"'
               f'{"" if c.get("view_deg") is None else f" data-view={float(c["view_deg"])}"} '
               f'data-name="{_esc(i18n.plain("wc_where_approx" if c.get("approx") else "wc_where"))}" '
               f'title="{_esc(i18n.plain("wc_where_approx" if c.get("approx") else "wc_where"))}" '
               f'role="img" aria-label="{_esc(i18n.plain("wc_where"))}"></div>'
               if c.get("lat") is not None and c.get("lon") is not None else "")
            + (f'<a class="wc-badge" href="{_esc(link)}" target="_blank" rel="noopener">{i18n.raw("wc_badge", c=_Html(credit))}</a>'
               if credit else "")
            + f'</div>'
            + (f'<p class="wc-credit">'
               + (f'<a class="wc-logo" href="{_esc(link)}" target="_blank" rel="noopener">'
                  f'<img src="assets/logos/{_esc(c["logo"])}" alt="{credit}"></a>' if c.get("logo") else "")
               + f'<span>{i18n.raw("wc_credit", c=cred_a)} · {i18n.raw("wc_partner")}</span></p>'
               if credit else "")
            + (f'<p class="muted wc-meta"><span class="wc-dot">●</span> '
               f'{i18n.raw("wc_where_approx" if c.get("approx") else "wc_where")}</p>'
               if c.get("lat") is not None else "")
            + '</figure>')
    return f'<div class="webcams">{"".join(out)}</div>' if out else ""


def _gauge_block(i18n: _I18n, doc: dict | None, hires: dict | None = None) -> str:
    """Section 3: forecast vs measured river level at the APA gauge in town."""
    from .gauges import comparison

    if not doc or not (doc.get("predicted") or {}).get("times_utc"):
        return ""
    g = doc.get("gauge") or {}
    if not (hires and len(hires.get("times_utc") or []) > 1 and hires.get("p50")):
        hires = None
    chart = _gauge_chart(i18n, doc, hires)
    stats, tech = [], []
    for scn, cls in (("p10", "lower"), ("p50", "central"), ("p90", "upper")):
        cmp_ = comparison(doc, scn)
        if cmp_ is None:
            msg = "lvl_noobs" if (doc.get("observed") or {}).get("fetched_utc") else "lvl_noobs_any"
            body = f'<p class="muted">{i18n.raw(msg)}</p>'
        else:
            last = cmp_["last"]
            sgn = lambda v: f"{v:+.2f}".replace("-", "−")  # noqa: E731
            body = (f'<p><strong>{i18n.raw("lvl_last")}</strong> — '
                    + i18n.raw("lvl_last_txt", t=_Html(_short_t(last["time_utc"])), o=f'{last["obs_m"]:.2f}',
                               p=f'{last["pred_m"]:.2f}', d=sgn(last["pred_m"] - last["obs_m"]))
                    + "</p>")
            tech.append(f'<p class="gstat imp-{cls}">' + i18n.raw(
                "lvl_stats", n=cmp_["n"], b=sgn(cmp_["bias_m"]), m=f'{cmp_["mae_m"]:.2f}',
                o0=f'{cmp_["obs_range_m"][0]:.2f}', o1=f'{cmp_["obs_range_m"][1]:.2f}',
                p0=f'{cmp_["pred_range_m"][0]:.2f}', p1=f'{cmp_["pred_range_m"][1]:.2f}') + "</p>")
        stats.append(f'<div class="gstat imp-{cls}">{body}</div>')
    hr_note = ""
    if hires:
        sgn = lambda v: f"{v:+.2f}".replace("-", "−")  # noqa: E731
        hc = _hires_cmp(doc, hires)
        hr_note = (f'<p class="hr2note">{i18n.raw("hr2_note")}'
                   + (" " + i18n.raw("hr2_stats", n=hc["n"], b=sgn(hc["bias_m"]), m=f'{hc["mae_m"]:.2f}') if hc else "")
                   + "</p>")
        tech.append("<p>" + i18n.raw("hr2_method", h=f'{float(hires.get("forecast_hours") or 72):g}',
                                     d=f'{float(hires.get("tide_delay_h") or 0):g}') + "</p>")
    cal = doc.get("tide_calibration") or {}
    method = "<ul>" + "".join(f"<li>{x}</li>" for x in (
        i18n.raw("lvl_m_st", name=g.get("name", ""), code=g.get("code", ""), url=_Html(_esc(g.get("url", "")))),
        i18n.raw("lvl_m_zero", z=f'{float(g.get("gauge_zero_m") or 0):.2f}'),
        i18n.raw("lvl_m_prov"),
        i18n.raw("lvl_m_pred2") if doc.get("_model") == "hires_2m" else
        i18n.raw("lvl_m_pred", r=f'{float(g.get("radius_m") or 60):g}'))
        + tuple([i18n.raw("m2_method", h=f'{float(doc.get("_hours") or 72):g}', d=f'{float(doc.get("_tide_delay_h") or 0):g}')]
                if doc.get("_model") == "hires_2m" else [])
        + tuple([i18n.raw("lvl_m_tide", d=_Html(_short_t(cal["fitted_utc"])), n=cal.get("days", 90),
                     e=f'{cal["stats"]["rmse_test_m"]:.2f}', e0=f'{cal["stats"]["rmse_raw_m"]:.2f}')]
           if cal.get("stats") else [])) + "</ul>"
    cells = doc.get("cells_wgs84") or []
    gmap = ""
    if g.get("lat") is not None:
        bounds = doc.get("domain_bounds") or []
        gmap = (f'<div class="animmap gmapwrap"><div class="am-head"><h3>{i18n.raw("lvl_map_h")}</h3></div>'
                f'<div class="gmap" data-lat="{g["lat"]}" data-lon="{g["lon"]}" '
                f'data-name="{_esc(i18n.plain("lvl_map_st", name=g.get("name", ""), code=g.get("code", "")))}" '
                f'data-cells="{_esc(json.dumps(cells))}" data-bounds="{_esc(json.dumps(bounds))}" '
                f'role="region" aria-label="{_esc(i18n.plain("lvl_map_h"))}"></div>'
                f'<p class="maplegend"><span><i class="gm-st"></i>{i18n.raw("lvl_map_lst")}</span>'
                f'<span><i class="gm-cell"></i>{i18n.raw("lvl_map_lcell")}</span>'
                f'<span><i class="gm-dom"></i>{i18n.raw("lvl_map_ldom")}</span></p></div>')
    return (f'<section class="card" id="riverlevel"><h2><span class="num">3</span>{i18n.raw("lvl_h")}</h2>'
            f'<p class="muted">{i18n.raw("lvl_p", code=g.get("code", ""))}</p>'
            f'<div class="wide-chart"><div class="clockbadge chartclock"></div>{chart}</div>{hr_note}'
            f'{gmap}<div class="gstats">{"".join(stats)}</div>'   # map first: lines up with maps 1 and 2
            f'<details class="tech s12-more"><summary>{i18n.raw("lvl_more")}</summary>{"".join(tech)}{method}</details></section>')


def _legend_html(i18n: _I18n) -> str:
    items = []
    for low, high, colour in DEPTH_CLASSES:
        text = f"{low:g}–{high:g}" if high is not None else f"> {low:g}"
        items.append(f'<span><i style="background:{colour}"></i>{text}</span>')
    return f'<div class="depthlegend" aria-label="{_esc(i18n.plain("depth_legend"))}"><strong>{i18n.raw("depth_legend")}:</strong>{"".join(items)}</div>'


def _layer_legends(i18n: _I18n) -> str:
    from .hydraulics import ARRIVAL_CLASSES, DURATION_CLASSES, HAZARD_CLASSES

    def hexc(rgb):
        return "#%02x%02x%02x" % rgb

    def items(classes, fmt):
        return "".join(f'<span><i style="background:{hexc(c)}"></i>{fmt(lo, hi)}</span>' for lo, hi, c in classes)

    rng = lambda lo, hi: f"{lo:g}–{hi:g} h" if hi is not None else f"> {lo:g} h"  # noqa: E731
    haz = {1: "H1", 2: "H2", 3: "H3", 4: "H4", 5: "H5", 6: "H6"}
    return (
        f'<div class="depthlegend ly ly-arrival" hidden><strong>{i18n.raw("ly_arrival_l")}:</strong>{items(ARRIVAL_CLASSES, rng)}</div>'
        f'<div class="depthlegend ly ly-duration" hidden><strong>{i18n.raw("ly_duration_l")}:</strong>{items(DURATION_CLASSES, rng)}</div>'
        f'<div class="depthlegend ly ly-hazard" hidden><strong>{i18n.raw("ly_hazard_l")}:</strong>'
        f'{items(HAZARD_CLASSES, lambda lo, hi: haz[int(lo)])}<span class="muted">{i18n.raw("ly_hazard_note")}</span></div>'
    )


def _short_t(iso) -> str:
    """Compact time (the page shows it as e.g. 'qui 19/11 14:00' in Lisbon time)."""
    ts = _parse_ts(iso)
    return f'<time class="short" datetime="{ts.strftime("%Y-%m-%dT%H:%M:%SZ")}">{ts.strftime("%d/%m %H:%M")} UTC</time>' if ts else "–"


BUILDING_USES = ("homes", "shops_services", "public", "tourism", "industry", "farm", "rural", "annex", "unknown")


def _building_uses(i18n: _I18n, uses: dict | None) -> str:
    """Flooded buildings per likely use (impacts.compute, buildings_by_use); nothing when none is flooded."""
    if not uses:
        return ""
    rows = "".join(
        f'<tr><td>{i18n.raw("bu_" + u)}</td><td class="num">{uses[u]["flooded"]}</td><td class="num">{uses[u]["deep"]}</td></tr>'
        for u in BUILDING_USES if u in uses)
    shops = uses.get("homes", {}).get("shop_below", 0)
    return (f'<div class="landuse blduse"><h3>{i18n.raw("bu_h")}</h3><div class="imptable"><table><thead><tr><th>{i18n.raw("bu_c_use")}</th>'
            f'<th>{i18n.raw("bu_c_wet")}</th><th>{i18n.raw("bu_c_deep")}</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div><p class="muted">{i18n.raw("bu_shop", n=shops) + " " if shops else ""}{i18n.raw("bu_note")}</p></div>')


def _landuse_table(i18n: _I18n, lu: dict | None, fine: bool) -> str:
    """Flooded hectares per land-use group (impacts.landuse); nothing for forecasts made before it."""
    if not lu:
        return ""
    head = f'<h3>{i18n.raw("lu_h")}</h3>'
    groups = sorted((g for g in lu["groups"] if g["flooded_ha"] >= 0.05), key=lambda g: -g["flooded_ha"])
    if not groups:
        return f'<div class="landuse">{head}<p class="muted">{i18n.raw("lu_none")}</p></div>'

    def ha(v):
        return "0" if v <= 0 else ("< 0.1" if v < 0.05 else _num(v, 1))
    rows = "".join(
        f'<tr><td>{i18n.raw("lu_" + g["group"])}</td><td class="num">{ha(g["flooded_ha"])} ha</td>'
        f'<td class="num">{ha(g["deep_ha"])} ha</td><td class="num">{_num(100 * g["flooded_ha"] / g["area_ha"], 1)} %</td></tr>'
        for g in groups)
    deep = sum(g["deep_ha"] for g in lu["groups"])
    rows += (f'<tr class="lu-total"><td>{i18n.raw("lu_total")}</td><td class="num">{ha(lu["flooded_ha"])} ha</td>'
             f'<td class="num">{ha(deep)} ha</td><td class="num">–</td></tr>')
    return (f'<div class="landuse">{head}<div class="imptable"><table><thead><tr><th>{i18n.raw("lu_c_use")}</th>'
            f'<th>{i18n.raw("lu_c_wet")}</th><th>{i18n.raw("lu_c_deep")}</th><th>{i18n.raw("lu_c_share")}</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div><p class="muted">{i18n.raw("lu_note", km=lu["box_km"])}</p>'
            + ("" if fine else f'<p class="notice">{i18n.raw("lu_coarse")}</p>') + '</div>')


def _facility(i18n: _I18n, f: dict) -> tuple[str, str]:
    """Name and type (HTML, every language) of a facility; one without a name is called by its type."""
    kind = f.get("type") or ""
    known = f"ft_{kind}" in T
    name = f.get("name") or ""
    if name in ("", kind):
        name = i18n.plain(f"ft_{kind}") if known else kind
        name = name[:1].upper() + name[1:]
    return name, (i18n.raw(f"ft_{kind}") if known else _esc(kind))


def _impacts_section(i18n: _I18n, scenarios: list[dict], prefix: str, data_rel: str, sub: str = "hydraulics") -> str:
    fine = sub != "hydraulics"
    """Section 4: exposure per scenario (the page-wide scenario switch picks which one shows), every
    affected place with its depth and timing and a snapshot of the simulated flood around it."""
    byname = {sc.get("scenario"): sc for sc in scenarios if sc.get("impacts")}
    if not byname:
        return ""
    names = {"p10": "lower", "p50": "central", "p90": "upper"}
    blocks, timed = [], False
    for pid, sc in byname.items():
        im = sc["impacts"]
        timed = timed or bool(im.get("has_timing"))
        b = sc.get("bounds_wgs84") or {}
        img = f"{prefix}{data_rel}/{sub}/{pid}/{sc.get('image', 'max_depth.png')}"
        bounds = json.dumps([[b.get("south"), b.get("west")], [b.get("north"), b.get("east")]]) if b else ""
        items = ([("road", r["road"], i18n.raw("imp_k_road"), r) for r in im.get("roads_cut", [])]
                 + [("fac", *_facility(i18n, f), f) for f in im.get("facilities", [])]
                 + [("bld", n["name"], i18n.raw("imp_k_bld"), n) for n in im.get("named_buildings", [])])
        items.sort(key=lambda it: (it[3].get("wet_from_utc") or it[3].get("first_utc") or "9", -float(it[3].get("max_depth_m") or 0)))
        rows = []
        for kind, name, typ, it in items:
            wet = it.get("wet_from_utc") or it.get("first_utc")
            dry = (i18n.raw("imp_stillwet") if it.get("still_wet") else _short_t(it.get("dry_utc"))) if "still_wet" in it else "–"
            snap = (f'<button type="button" class="snapbtn" data-lat="{it["lat"]}" data-lon="{it["lon"]}" '
                    f'data-img="{_esc(img)}" data-bounds="{_esc(bounds)}" data-name="{_esc(name)}" '
                    f'aria-label="{_esc(i18n.plain("imp_snap"))}" title="{_esc(i18n.plain("imp_snap"))}">📷</button>'
                    if it.get("lat") is not None and bounds else "")
            hz = f' <span class="hz">{_esc(it["hazard"])}</span>' if it.get("hazard") else ""
            rows.append(f'<tr class="k-{kind}"><td><strong>{_esc(name)}</strong><br><span class="muted">{typ}</span></td>'
                        f'<td class="num">{_num(it.get("max_depth_m"), 2)} m{hz}</td>'
                        f'<td>{_short_t(wet) if wet else "–"}</td><td>{_short_t(it.get("peak_utc")) if it.get("peak_utc") else "–"}</td>'
                        f'<td>{dry}</td><td class="c">{snap}</td></tr>')
        table = (f'<div class="imptable"><table><thead><tr><th>{i18n.raw("imp_c_place")}</th><th>{i18n.raw("imp_c_depth")}</th>'
                 f'<th>{i18n.raw("imp_c_wet")}</th><th>{i18n.raw("imp_c_peak")}</th><th>{i18n.raw("imp_c_dry")}</th>'
                 f'<th>{i18n.raw("imp_c_snap")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>') if rows else \
                f'<p class="muted">{i18n.raw("imp_none")}</p>'
        # at 20 m the field dikes are missing, so tracks through the rice look flooded on any day
        tracks = (f'<span><b>{_num(im["tracks_flooded_km"], 1)} km</b> {i18n.raw("imp_track")}</span>'
                  if fine and im.get("tracks_flooded_km") is not None else "")
        blocks.append(
            f'<div class="imp imp-{names.get(pid, pid)}">'
            f'<div class="impfig"><span><b>{im.get("buildings_flooded", 0)}</b> {i18n.raw("imp_bld")}</span>'
            f'<span><b>{im.get("buildings_deep", 0)}</b> {i18n.raw("imp_bld_deep")}</span>'
            f'<span><b>{_num(im.get("roads_flooded_km"), 1)} km</b> {i18n.raw("imp_road")}</span>'
            f'<span><b>{_num(im.get("roads_impassable_km"), 1)} km</b> {i18n.raw("imp_road_imp")}</span>{tracks}</div>'
            f'{table}{_building_uses(i18n, im.get("buildings_by_use"))}{_landuse_table(i18n, im.get("landuse"), fine)}</div>')
    note = "" if timed else f'<p class="notice">{i18n.raw("imp_notiming")}</p>'
    method = "<ul>" + "".join(
        f"<li>{i18n.raw(k, g=2 if fine else 20) if k == 'imp_m_depth' else i18n.raw(k)}</li>" for k in
        ("imp_m_src", "imp_m_depth", "imp_m_bld", *(["imp_m_out"] if any(sc.get("building_frames") for sc in scenarios) else []), "imp_m_bldsrc", "imp_m_road", "imp_m_fac", "imp_m_land", "imp_m_time", "imp_m_snap",
         "imp_m_lim2" if fine else "imp_m_lim")) + "</ul>"
    return (f'<section class="card" id="impacts"><h2><span class="num">5</span>{i18n.raw("imp_h")}</h2>'
            f'<p class="muted">{i18n.raw("imp_p")}</p>{_scn_buttons(i18n, "imp-scn", available={names[k] for k in byname if k in names})}'
            f'{note}{"".join(blocks)}'
            f'{_details(i18n, "<h3>" + i18n.raw("imp_m_h") + "</h3>" + method)}</section>')


def _hydraulics_block(i18n: _I18n, scenarios: list[dict], status: dict, prefix: str, data_rel: str,
                      likelihood: dict | None = None, ctl_out: list | None = None, sub: str = "hydraulics") -> str:
    if not scenarios:
        stage = (status.get("stages") or {}).get("hydraulics") or {}
        if stage.get("state") == "skipped":
            return (f'<section class="card" id="map-card"><h2><span class="num">4.2</span>{i18n.raw("map_h")}</h2>'
                    f'<p class="muted">{i18n.raw("map_none")}</p></section>')
        return ""
    base = f"{prefix}{data_rel}/{sub}/"
    names = {"p10": "scn_lower", "p50": "scn_central", "p90": "scn_upper"}
    order = [s_ for s_ in ("p10", "p50", "p90") if any(sc.get("scenario") == s_ for sc in scenarios)]
    order += [sc["scenario"] for sc in scenarios if sc.get("scenario") not in order]
    byname = {sc["scenario"]: sc for sc in scenarios}
    cfg = {"scenarios": [], "likelihood": None}
    for sid in order:
        sc = byname[sid]
        b = sc.get("bounds_wgs84") or {}
        try:
            entry = {"id": sid, "label": i18n.plain(names.get(sid, "map_scn")) if sid in names else sid,
                     "west": float(b["west"]), "south": float(b["south"]), "east": float(b["east"]), "north": float(b["north"]),
                     "image": f"{base}{sid}/{sc.get('image', 'max_depth.png')}",
                     "frames": [{"t": fr.get("time_utc"), "image": f"{base}{sid}/{fr['image']}", "km2": fr.get("flooded_km2")}
                                for fr in sc.get("frames") or [] if fr.get("time_utc")],
                     "area": sc.get("flooded_area_km2"), "depth": sc.get("max_depth_m"), "q": sc.get("inflow_peak_m3s"),
                     "layers": {k: f"{base}{sid}/{v}" for k, v in (sc.get("layers") or {}).items()}}
            if sc.get("building_frames"):
                entry["buildings"] = f"{base}{sid}/{sc['building_frames']}"
                cfg["outlines"] = f"{prefix}geometry/buildings.json"
                cfg["bldText"] = {k: i18n.raw(k) for k in ("bo_box", "bo_0", "bo_1", "bo_2", "bo_3")}
                cfg["bldUse"] = {u: i18n.raw("bu_" + u) for u in BUILDING_USES}
            cfg["scenarios"].append(entry)
        except (KeyError, TypeError, ValueError):
            continue
    if likelihood and likelihood.get("bounds_wgs84"):
        lb = likelihood["bounds_wgs84"]
        cfg["likelihood"] = {"image": f"{base}{likelihood.get('image', 'likelihood.png')}",
                             "west": lb["west"], "south": lb["south"], "east": lb["east"], "north": lb["north"],
                             "areas": likelihood.get("areas_km2") or {}}
    if not cfg["scenarios"]:
        return ""
    have = {e["id"] for e in cfg["scenarios"]}
    buttons = _scn_buttons(i18n, "map-scn", available={k for k, p in (("lower", "p10"), ("central", "p50"), ("upper", "p90")) if p in have})
    if cfg["likelihood"]:
        buttons += f'<button type="button" class="seg lkbtn" aria-pressed="false">{i18n.raw("lk_btn")}</button>'
    if any(e.get("layers") for e in cfg["scenarios"]):
        buttons += ('<div class="segs lyr" role="group">' + "".join(
            f'<button type="button" class="seg" data-layer="{k}" aria-pressed="{"true" if k == "depth" else "false"}">{i18n.raw("ly_" + k)}</button>'
            for k in ("depth", "arrival", "hazard", "duration")) + "</div>")
    mesh = _mesh_block(i18n, scenarios)
    if mesh:   # grid icon after the layer buttons: opens the map of the model's cells
        buttons += (f'<button type="button" class="seg meshbtn" title="{_esc(i18n.plain("mesh_h"))}" '
                    f'aria-label="{_esc(i18n.plain("mesh_h"))}" aria-haspopup="dialog">'
                    f'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" '
                    f'd="M3.5 3.5h17v17h-17zM9.2 3.5v17M14.8 3.5v17M3.5 9.2h17M3.5 14.8h17"/></svg></button>')
    if ctl_out is not None:   # the caller shows these once for 3.1 and 3.2 together
        ctl_out.append(buttons)
    first = byname.get("p50") or scenarios[0]
    info = i18n.raw("map_info", d=_num(first.get("max_depth_m"), 2), a=_num(first.get("flooded_area_km2"), 2),
                    q=_num(first.get("inflow_peak_m3s")), h=_num(first.get("simulated_hours")))
    tide_in = any(sc.get("tide_boundary") for sc in scenarios)
    cav_keys = (("hr2_cav_dem", "hr2_cav_in", "hr2_cav_box", "cav_hyd", "cav_exp") if sub != "hydraulics"
                else ("cav_dem", "cav_hyd", "cav_tide" if tide_in else "cav_notide", "cav_exp"))
    caveats = [f"<li>{i18n.raw(k)}</li>" for k in cav_keys]
    fallback = (f'<div id="map-fallback"><img class="fallbackimg" src="{_esc(cfg["scenarios"][0]["image"])}" '
                f'alt="{_esc(i18n.plain("map_h"))}" loading="lazy"></div>')
    lk_legend = (f'<div class="depthlegend lk" hidden><strong>{i18n.raw("lk_btn")}:</strong>'
                 f'<span><i style="background:#08306b"></i>{i18n.raw("lk_vl")}</span>'
                 f'<span><i style="background:#4292c6"></i>{i18n.raw("lk_l")}</span>'
                 f'<span><i style="background:#c6dbef"></i>{i18n.raw("lk_p")}</span>'
                 f'<span class="muted">{i18n.raw("lk_note")}</span></div>') if cfg["likelihood"] else ""
    mapdata = json.dumps(cfg).replace("</", "<\\/")
    return (
        f'<section class="card" id="map-card"><h2><span class="num">4.2</span>{i18n.raw("map_h")}</h2>'
        f'<div class="mapctl">{"" if ctl_out is not None else buttons}'
        f'<span class="muted map-info">{info}</span></div>'
        f'<div id="map" role="region" aria-label="{_esc(i18n.plain("map_h"))}"></div>{fallback}'
        f'<div class="animctl mapanim"><input type="range" class="slider" min="0" max="0" value="0" aria-label="time">'
        f'<span class="tlabel"></span>'
        f'<button type="button" class="maxbtn" aria-pressed="false">{i18n.raw("t_max_btn")}</button></div>'
        f'<script type="application/json" id="map-data">{mapdata}</script>'
        f'<div class="depthlegend dp">{_legend_html(i18n)}</div>{lk_legend}'
        f'<p class="muted map-info2">{info}</p>'
        f'{_layer_legends(i18n) if any(e.get("layers") for e in cfg["scenarios"]) else ""}'
        f'{_details(i18n, "<h3>" + i18n.raw("caveats") + "</h3><ul>" + "".join(caveats) + "</ul>")}'
        + (f'<dialog class="meshdlg"><button type="button" class="meshclose" aria-label="{_esc(i18n.plain("mesh_close"))}">×</button>'
           f'{mesh}</dialog>' if mesh else "") + '</section>'
    )


STRIP_W, STRIP_H = 860, 86   # rain / flow / sea-level strips: full page width, stacked, short


def _strip_tick(x0, x1, y, y_axis, text, labelled=True):
    """Grid line of a short strip; only the top and bottom values are labelled (a 36-px tall plot has
    no room for more), and a label on the axis sits just above it, clear of the time labels."""
    out = f'<line class="gridl" x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}"/>'
    if labelled:
        if y >= y_axis - 1:   # on the axis: sits just above it
            out += f'<text x="{x0 - 6}" y="{y_axis - 1:.1f}" text-anchor="end">{text}</text>'
        else:                 # top value: hangs below its grid line, so it never rises above the strip
            out += f'<text x="{x0 - 6}" y="{y + 1:.1f}" text-anchor="end" dominant-baseline="hanging">{text}</text>'
    return out


def _anim_rain_strip(i18n: _I18n, ens: dict | None, hours: int = 72) -> str:
    """Compact hourly basin-rain strip of the three rainfall scenarios (selected one shown)."""
    from datetime import timedelta

    if not ens or not ens.get("scenario_cum") or not ens.get("cycle"):
        return ""
    c0 = _parse_ts(ens["cycle"])
    hrs = [h for h in (ens.get("hours") or []) if h < hours]
    n = len(hrs)
    if n < 2 or c0 is None:
        return ""
    rain = {}
    for name, cum in ens["scenario_cum"].items():
        cum = [0.0] + [float(v) for v in cum[:n]]
        rain[name] = [max(0.0, cum[i + 1] - cum[i]) for i in range(n)]
    rmax = _nice_max(max(max(v) for v in rain.values()) * 1.15 or 1)
    times = [(c0 + timedelta(hours=float(h) + 1)).isoformat() for h in hrs]   # interval ends
    w, h = STRIP_W, STRIP_H
    x0, x1, y0, y1 = 50, w - 12, 14, h - 28
    pw, ph = x1 - x0, y1 - y0
    slot = pw / n
    parts = [f'<svg class="chart wide strip rainstrip" viewBox="0 0 {w} {h}"'
             + _cursor_attr(times, [x0 + slot * (i + 1) for i in range(n)], y0, y1,
                            _scn_series(i18n, {"up": rain.get("upper"), "ce": rain.get("central"), "lo": rain.get("lower")}, "mm/h"))
             + f' role="img" aria-label="{_esc(i18n.plain("anim_rain"))}">']
    for k, tick in enumerate(_ticks(rmax, 2)):
        parts.append(_strip_tick(x0, x1, y1 - ph * tick / rmax, y1, f"{tick:g}", k in (0, 2)))
    cls = {"lower": "lo", "central": "ce", "upper": "up"}
    for name, vals in rain.items():
        bars = "".join(f'<rect x="{x0 + slot * i + 0.5:.1f}" y="{y1 - ph * v / rmax:.1f}" width="{max(0.8, slot - 1):.1f}" '
                       f'height="{ph * v / rmax:.1f}"/>' for i, v in enumerate(vals) if v > 0)
        parts.append(f'<g class="rbars {cls.get(name, name)}">{bars}</g>')
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    parts.append(_time_labels(times, x0 + slot, pw - slot, 8).replace("{y}", str(y1 + 16)))
    parts.append("</svg>")
    return (f'<div class="animhyd rainhead"><div class="animhyd-head"><strong>{i18n.raw("anim_rain")}</strong>'
            f'<span class="muted">mm/h</span></div>{"".join(parts)}</div>')


def _tide_strip(i18n: _I18n, tide: dict | None, hours: int = 72) -> str:
    """Compact sea-level strip (tide + surge at the Sado mouth) on the shared clock."""
    if not tide or not tide.get("sea_level_m"):
        return ""
    t0 = _parse_ts(tide["times_utc"][0])
    keep = [i for i, t in enumerate(tide["times_utc"])
            if t0 is not None and _parse_ts(t) is not None and (_parse_ts(t) - t0).total_seconds() <= hours * 3600]
    times = [tide["times_utc"][i] for i in keep]
    vals = [None if tide["sea_level_m"][i] is None else float(tide["sea_level_m"][i]) for i in keep]
    pts_ok = [(i, v) for i, v in enumerate(vals) if v is not None]
    n = len(times)
    if n < 2 or len(pts_ok) < 2:
        return ""
    w, h = STRIP_W, STRIP_H
    x0, x1, y0, y1 = 50, w - 12, 14, h - 28
    pw, ph = x1 - x0, y1 - y0
    lo = min(v for _, v in pts_ok); hi = max(v for _, v in pts_ok)
    lo, hi = (min(lo, -1.0), max(hi, 1.0))

    def px(i):
        return x0 + pw * i / (n - 1)

    def py(v):
        return y1 - ph * (v - lo) / (hi - lo)

    parts = [f'<svg class="chart wide strip tidestrip" viewBox="0 0 {w} {h}"'
             + _cursor_attr(times, [px(i) for i in range(n)], y0, y1,
                            [{"l": _sl(i18n, "tide_lvl"), "u": "m", "v": vals, "c": "tide", "d": 2}])
             + f' role="img" aria-label="{_esc(i18n.plain("tide_h"))}">']
    for tick in (lo, 0.0, hi):
        parts.append(_strip_tick(x0, x1, py(tick), y1, f"{tick:+.1f}", tick != 0.0))
    pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in pts_ok)
    parts.append(f'<polyline class="tide" points="{pts}"/>')
    for ht in tide.get("high_tides") or []:
        if ht["time_utc"] in times:
            i = times.index(ht["time_utc"])
            parts.append(f'<circle class="hw" cx="{px(i):.1f}" cy="{py(float(ht["level_m"])):.1f}" r="3"/>')
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    parts.append(_time_labels(times, x0, pw, 6).replace("{y}", str(y1 + 20)))
    parts.append("</svg>")
    return (f'<div class="animhyd tidehead"><div class="animhyd-head"><strong>{i18n.raw("tide_h")}</strong>'
            f'<span class="muted">m ({i18n.raw("tide_ref")}) · ● {i18n.raw("tide_hw")}</span></div>{"".join(parts)}</div>')


def _anim_hydrograph(i18n: _I18n, forcing: dict | None, hyd: dict | None = None, hours: int = 72) -> str:
    """Compact strip above the 3-D viewer: the three scenario hydrographs over the whole forecast
    window (72 h), the FLUXOS-simulated span shaded, and a time cursor on the shared page clock."""
    from datetime import timedelta

    q = (hyd or {}).get("quantiles_m3s") or {}
    times = (hyd or {}).get("times_utc") or []
    series = {"lo": q.get("p10"), "ce": q.get("p50"), "up": q.get("p90")}
    if not times or not series["ce"]:
        return ""
    t0 = _parse_ts(times[0])
    keep = [i for i, t in enumerate(times) if _parse_ts(t) and (_parse_ts(t) - t0).total_seconds() <= hours * 3600]
    times = [times[i] for i in keep]
    series = {k: [float(v[i]) for i in keep] for k, v in series.items() if v}
    n = len(times)
    if n < 2:
        return ""
    w, h = STRIP_W, STRIP_H
    x0, x1, y0, y1 = 50, w - 12, 14, h - 28
    pw, ph = x1 - x0, y1 - y0
    qmax = _nice_max(max(max(v) for v in series.values()) * 1.1 or 1)

    def px(i):
        return x0 + pw * i / (n - 1)

    def py(v):
        return y1 - ph * v / qmax

    parts = [f'<svg class="chart wide strip" viewBox="0 0 {w} {h}"'
             + _cursor_attr(times, [px(i) for i in range(n)], y0, y1, _scn_series(i18n, series, "m³/s", 0))
             + f' role="img" aria-label="{_esc(i18n.plain("anim_hyd"))}">']
    # FLUXOS simulated window
    if forcing and forcing.get("sim_start_utc") and forcing.get("inflow"):
        s0 = _parse_ts(forcing["sim_start_utc"])
        s1 = s0 + timedelta(seconds=float(forcing["inflow"][-1]["t_s"]))
        span = (_parse_ts(times[-1]) - t0).total_seconds() or 1
        xa = x0 + pw * max(0.0, (s0 - t0).total_seconds()) / span
        xb = x0 + pw * min(span, (s1 - t0).total_seconds()) / span
        if xb > xa:
            parts.append(f'<rect class="simwin" x="{xa:.1f}" y="{y0}" width="{xb - xa:.1f}" height="{ph}"/>'
                         f'<text class="simwin-t" x="{xb - 4:.1f}" y="{y1 - 4}" text-anchor="end">FLUXOS</text>')
    for k, tick in enumerate(_ticks(qmax, 3)):
        parts.append(_strip_tick(x0, x1, py(tick), y1, f"{tick:g}", k in (0, 3)))
    for k in ("lo", "up", "ce"):
        if k in series:
            pts = " ".join(f"{px(i):.1f},{py(v):.1f}" for i, v in enumerate(series[k]))
            parts.append(f'<polyline class="scn {k}" points="{pts}"/>')
    parts.append(f'<line class="axis" x1="{x0}" x2="{x1}" y1="{y1}" y2="{y1}"/>')
    parts.append(_time_labels(times, x0, pw, 6).replace("{y}", str(y1 + 20)))
    parts.append("</svg>")
    return (
        f'<div class="animhyd"><div class="animhyd-head"><strong>{i18n.raw("anim_hyd2")}</strong>'
        f'<span class="legend"><span><i class="ln lo"></i>{i18n.raw("scn_lower")}</span>'
        f'<span><i class="ln ce"></i>{i18n.raw("scn_median")}</span><span><i class="ln up"></i>{i18n.raw("scn_upper")}</span>'
        f'<span><i class="sw-sim"></i>{i18n.raw("anim_simwin")}</span></span>'
        f'<span class="animnow"><span class="an-val">–</span></span></div>{"".join(parts)}</div>'
    )


def _animation_block(i18n: _I18n, scenarios: list[dict], prefix: str, data_rel: str, hyd: dict | None = None,
                     ens: dict | None = None, tide: dict | None = None, strips_out: list | None = None,
                     hours: int = 72, sub: str = "hydraulics") -> str:
    byname = {sc.get("scenario"): sc for sc in scenarios if sc.get("webgl")}
    if not byname:
        return ""
    names = {"p10": "lower", "p50": "central", "p90": "upper"}
    first = byname.get("p50") or next(iter(byname.values()))
    views = {names.get(k, k): {"src": f'{prefix}{data_rel}/{sub}/{k}/{sc["webgl"]}',
                               "forcing": sc.get("_forcing")} for k, sc in byname.items()}
    src = f'{prefix}{data_rel}/{sub}/{first["scenario"]}/{first["webgl"]}#lang={i18n.langs[0]}'
    switch = "" if strips_out is not None else _scn_buttons(i18n, "anim-scn", available=set(views))
    data = json.dumps(views).replace("</", "<\\/")
    # rain / flow / sea-level strips on the shared clock; the caller may place them above map + animation
    strips = (f'{_anim_rain_strip(i18n, ens, hours)}{_anim_hydrograph(i18n, first.get("_forcing"), hyd, hours)}'
              f'{_tide_strip(i18n, tide, hours)}')
    if strips_out is not None:
        strips_out.append(strips)
    return (
        f'<section class="card" id="anim-card"><h2><span class="num">4.1</span>{i18n.raw("anim_h")}</h2><p class="muted">{i18n.raw("anim_p")}</p>'
        f'{switch}<script type="application/json" class="anim-views">{data}</script>'
        f'{"" if strips_out is not None else strips}'
        f'<script type="application/json" class="anim-forcing">{json.dumps({"start": (first.get("_forcing") or {}).get("sim_start_utc"), "inflow": (first.get("_forcing") or {}).get("inflow", []), "rain": (first.get("_forcing") or {}).get("rain", [])}).replace("</", "<\\/")}</script>'
        f'<div class="webglwrap"><div class="clockbadge wg"></div><div class="wg-hint">{i18n.raw("wg_hint")}</div><div class="outsim" hidden>{i18n.raw("out_sim")}</div><iframe src="{_esc(src)}" title="{_esc(i18n.plain("anim_h"))}" loading="lazy" '
        f'allowfullscreen></iframe>'
        f'<button type="button" class="wgfs" title="{_esc(i18n.plain("fs_tip"))}" aria-label="{_esc(i18n.plain("fs_tip"))}">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" '
        f'd="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg><span class="wgfs-t">{i18n.raw("wg_explore")}</span></button>'
        f'<div class="viewctl collapsed"><button type="button" class="vc-toggle" aria-expanded="false" '
        f'title="{_esc(i18n.plain("vc_tip"))}" aria-label="{_esc(i18n.plain("vc_tip"))}">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true"><g stroke="currentColor" stroke-width="2" stroke-linecap="round">'
        f'<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/></g>'
        f'<circle cx="16" cy="6" r="2.2" fill="currentColor"/><circle cx="10" cy="12" r="2.2" fill="currentColor"/>'
        f'<circle cx="18" cy="18" r="2.2" fill="currentColor"/></svg></button>'
        f'<button type="button" class="viewlock" aria-pressed="false">'
        f'<svg class="lk-closed" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17 9h-1V7a4 4 0 10-8 0v2H7a2 2 0 00-2 2v8a2 2 0 002 2h10a2 2 0 002-2v-8a2 2 0 00-2-2zm-7-2a2 2 0 114 0v2h-4V7z"/></svg>'
        f'<svg class="lk-open" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17 9h-7V7a2 2 0 013.9-.6l1.9-.6A4 4 0 008 7v2H7a2 2 0 00-2 2v8a2 2 0 002 2h10a2 2 0 002-2v-8a2 2 0 00-2-2z"/></svg>'
        f'<span class="lk-t-locked">{i18n.raw("lock_on")}</span><span class="lk-t-open">{i18n.raw("lock_off")}</span></button>'
        f'<div class="vc-items">'
        f'<button type="button" class="suntoggle" aria-pressed="false">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></g></svg>'
        f'<span>{i18n.raw("sun_lbl")}</span><span class="sw" aria-hidden="true"><i></i></span></button>'
        f'<button type="button" class="raintoggle" aria-pressed="true" title="{_esc(i18n.plain("rain_tip"))}">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M7 15a5 5 0 01-.5-9.97A6 6 0 0118 6a4.5 4.5 0 01-.5 9H7z"/>'
        f'<path d="M8 18l-1 3M12 18l-1 3M16 18l-1 3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>'
        f'<span>{i18n.raw("rain_lbl")}</span><span class="sw" aria-hidden="true"><i></i></span></button>'
        f'<div class="vc-group"><span class="vc-gl">{i18n.raw("vc_show")}</span>'
        f'<button type="button" class="vc-px" data-id="btn-water" aria-pressed="true">{i18n.raw("vc_water")}</button>'
        f'<button type="button" class="vc-px" data-id="btn-sat" aria-pressed="true">{i18n.raw("vc_sat")}</button></div>'
        f'<div class="vc-group"><span class="vc-gl">{i18n.raw("vc_view")}</span>'
        + "".join(f'<button type="button" class="vc-px vc-cam" data-id="cam-{k}" aria-pressed="{"true" if k == "3d" else "false"}">'
                  f'{i18n.raw("vc_cam_" + k)}</button>' for k in ("top", "front", "side", "low", "3d"))
        + f'<button type="button" class="vc-px" data-id="cam-drop" aria-pressed="false" title="{_esc(i18n.plain("vc_drop_tip"))}">'
        f'📍 {i18n.raw("vc_drop")}</button></div>'
        f'</div></div>'
        f'</div>'
        f'</section>'
    )


def _mesh_block(i18n: _I18n, scenarios: list[dict]) -> str:
    """Map of the model's cells over the satellite image (technical details of 4.2 and 4.1): the four
    corners of the grid in latitude/longitude; the page interpolates the cell lines between them."""
    sc = next((x for x in scenarios if x.get("bounds_wgs84")), None)
    if not sc:
        return ""
    b, g = sc["bounds_wgs84"], float(sc.get("grid_m") or 20.0)
    try:
        from pyproj import Transformer

        crs = sc.get("crs") or "EPSG:32629"
        fwd, inv = Transformer.from_crs(4326, crs, always_xy=True), Transformer.from_crs(crs, 4326, always_xy=True)
        x0, y0 = fwd.transform(b["west"], b["south"])
        x1, y1 = fwd.transform(b["east"], b["north"])
        nx, ny = int(round((x1 - x0) / g)), int(round((y1 - y0) / g))
        ll = {k: [round(v, 7) for v in inv.transform(x, y)[::-1]]
              for k, (x, y) in {"sw": (x0, y0), "se": (x1, y0), "nw": (x0, y1), "ne": (x1, y1)}.items()}
    except Exception:   # no projection library: the box in latitude/longitude (cells a few metres off)
        return ""
    if nx < 1 or ny < 1:
        return ""
    doc = json.dumps({**ll, "nx": nx, "ny": ny}).replace("</", "<\\/")
    return (f'<h3>{i18n.raw("mesh_h")}</h3><p class="muted">'
            f'{i18n.raw("mesh_p", g=_num(g, 0), w=_num(nx * g / 1000, 1), h=_num(ny * g / 1000, 1), n=_num(nx * ny, 0))}</p>'
            f'<div class="meshmap" data-mesh="{_esc(doc)}" role="region" aria-label="{_esc(i18n.plain("mesh_h"))}"></div>'
            f'<p class="muted meshhint" hidden>{i18n.raw("mesh_far")}</p>')


def _details(i18n: _I18n, inner: str) -> str:
    return f'<details class="tech"><summary>{i18n.raw("details")}</summary>{inner}</details>' if inner else ""


def _decision_block(i18n: _I18n, data: dict) -> str:
    """Decision-oriented headline: what floods, where and from when, per scenario, plus high tides."""
    byname = {sc.get("scenario"): sc for sc in data.get("scenarios") or [] if sc.get("impacts")}
    if not byname:
        return ""
    lines, texts = [], []
    for pid, key in (("p50", "dec_central"), ("p90", "dec_upper"), ("p10", "dec_lower")):
        sc = byname.get(pid)
        if not sc:
            continue
        im = sc["impacts"]
        roads = ", ".join(r["road"] for r in sorted(   # roads for cars first
            im.get("roads_cut", []), key=lambda r: r.get("kind") == "pedestrian")[:3])
        first = _fmt_ts(_first_utc(sc)) if _first_utc(sc) else None
        nothing = not im.get("buildings_flooded") and not (im.get("roads_impassable_km") or 0) and not roads
        if nothing:   # only fields / floodplain wet: no "first flooding" time that reads like the town
            area = sc.get("flooded_area_km2") or 0
            txt = i18n.raw("dec_fields", a=_num(area, 1)) if area >= 0.05 else i18n.raw("dec_dry")
        else:
            txt = i18n.raw("dec_line", b=im.get("buildings_flooded", 0), r=_num(im.get("roads_impassable_km"), 1))
            if roads:
                txt += " " + i18n.raw("dec_roads", roads=roads)
            if first:
                txt += " " + i18n.raw("dec_from", t=first)
        scn = {"p50": "central", "p90": "upper", "p10": "lower"}[pid]
        texts.append(txt)
        lines.append(f"<li><strong>{i18n.raw(key)}:</strong> {txt} "
                     f'<a class="detbtn" href="#impacts" data-scn="{scn}">{i18n.raw("dec_more")}</a></li>')
    why = ""
    tide_bc = any(sc.get("tide_boundary") for sc in data.get("scenarios") or [])
    tide = data.get("tide") or {}
    hw = ", ".join(_fmt_ts(h["time_utc"]) for h in (tide.get("high_tides") or [])[:4])
    tide_html = f'<p class="muted">{i18n.raw("dec_tide", t=hw)}</p>' if hw else ""
    return (f'<div class="decision"><h2>{i18n.raw("dec_h")}</h2><ul>{"".join(lines)}</ul>{why}{tide_html}'
            f'<p class="muted small">{i18n.raw("dec_note_tide" if tide_bc else "dec_note")}</p></div>')


def _same_reason(i18n: _I18n, data: dict) -> str:
    """Plain explanation when the lower / central / upper scenarios give identical flood results."""
    hyd = data.get("hydrology") or {}
    q, times = hyd.get("quantiles_m3s") or {}, hyd.get("times_utc") or []
    ens = (data.get("precip_ens") or {}).get("scenarios") or {}
    tot = [float(v.get("total_mm")) for v in ens.values() if v.get("total_mm") is not None]
    peaks = [(max(q[k]), q[k].index(max(q[k]))) for k in ("p10", "p50", "p90") if q.get(k)]
    if peaks and times and tot:
        qmax = max(p[0] for p in peaks)
        early = all(p[1] <= 2 for p in peaks)   # the peak is at the forecast start
        if early:
            txt = i18n.raw("dec_why_start", q=_num(qmax), t=_Html(_short_t(times[peaks[0][1]])),
                           lo=_num(min(tot), 0), hi=_num(max(tot), 0))
        else:
            txt = i18n.raw("dec_why_gen", q=_num(qmax), lo=_num(min(tot), 0), hi=_num(max(tot), 0))
        return f'<p class="decwhy">{txt}</p>'
    return f'<p class="decwhy">{i18n.raw("dec_why_min")}</p>'


def _first_utc(sc: dict) -> str | None:
    fh = sc.get("first_flooding_h")
    st = _parse_ts(sc.get("window_start_utc"))
    if fh is None or st is None:
        return None
    from datetime import timedelta
    return (st + timedelta(hours=float(fh))).isoformat()


def _kpis(i18n: _I18n, data: dict) -> str:
    def card(href, label, value, sub="", tone=""):
        return (f'<a class="kpi {tone}" href="{href}"><span class="k-label">{label}</span>'
                f'<span class="k-value">{value}</span><span class="k-sub">{sub}</span></a>')

    na = f'<span class="k-na">{i18n.raw("kpi_na")}</span>'
    cards = []
    scr = data.get("screening") or {}
    w72 = [w for w in scr.get("windows") or [] if str(w.get("hours")) == "72"]
    rain = f'{_num(w72[0].get("max_areal_mean_mm"), 1)} <small>mm</small>' if w72 else na
    ens = data.get("precip_ens") or {}
    rsub = ""
    if ens.get("cum_p10"):
        k = min(int(ens.get("window_h", 72)), len(ens["cum_p10"])) - 1
        rsub = i18n.raw("kpi_range", lo=_num(ens["cum_p10"][k], 1), hi=_num(ens["cum_p90"][k], 1), u="mm")
    cards.append(card("#precip", i18n.raw("kpi_rain"), rain, rsub))
    hyd = data.get("hydrology") or {}
    peak = hyd.get("peak") or {}
    if peak.get("p50_m3s") is not None:
        rng = (i18n.raw("kpi_range", lo=_num(peak.get("p10_m3s")), hi=_num(peak.get("p90_m3s")), u="m³/s") + " · "
               if peak.get("p10_m3s") is not None else "")
        cards.append(card("#hydrology", i18n.raw("kpi_flow"), f'{_num(peak.get("p50_m3s"))} <small>m³/s</small>',
                          f'{rng}{i18n.raw("kpi_at")} {_fmt_ts(peak.get("time_of_p50_peak_utc")) or "–"}'))
        if hyd.get("scenario_levels"):
            up = hyd["scenario_levels"].get("upper", "none")
            tone = {"alert": "t-alert", "warning": "t-alert", "watch": "t-warn"}.get(up, "")
            cards.append(card("#hydrology", i18n.raw("kpi_worst"), i18n.level_label(up),
                              f'{_num(peak.get("p90_m3s"))} m³/s', tone))
        else:
            prob = float((hyd.get("exceedance_probability") or {}).get("warning", 0) or 0)
            tone = "t-alert" if prob >= 0.5 else ("t-warn" if prob >= 0.2 else "")
            cards.append(card("#hydrology", i18n.raw("kpi_prob"), f"{prob * 100:.0f} <small>%</small>", "", tone))
    else:
        cards.append(card("#hydrology", i18n.raw("kpi_flow"), na))
        cards.append(card("#hydrology", i18n.raw("kpi_prob"), na))
    scn = data.get("scenarios") or []
    byname = {sc.get("scenario"): sc for sc in scn}
    central = byname.get("p50") or (scn[0] if scn else None)
    flood = f'{_num(central.get("flooded_area_km2"), 2)} <small>km²</small>' if central else na
    fsub = ""
    if "p10" in byname and "p90" in byname:
        fsub = i18n.raw("kpi_range", lo=_num(byname["p10"].get("flooded_area_km2"), 2),
                        hi=_num(byname["p90"].get("flooded_area_km2"), 2), u="km²")
    elif central:
        fsub = i18n.raw("kpi_depth", d=_num(central.get("max_depth_m"), 1))
    cards.append(card("#map-card", i18n.raw("kpi_flood"), flood, fsub))
    return f'<div class="kpis">{"".join(cards)}</div>'


_GH = ('<svg class="gh" viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 '
       '3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13'
       '-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 '
       '0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 '
       '2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 '
       '1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>')


def _stage_times(status: dict, cdir: Path | None) -> dict:
    """When each step finished: recorded in status.json (since 2026-11-19); for older cycles the time
    of the step's output file, never later than the cycle's overall finish."""
    from datetime import datetime as _dt, timezone as _tz

    stages = status.get("stages") or {}
    out = {k: (stages.get(k) or {}).get("finished_at") for k in ("screening", "hydrology", "hydraulics")}
    if cdir is None:
        return out
    end = _parse_ts(status.get("finished_at"))
    files = {"screening": [cdir / "screening.json"], "hydrology": [cdir / "hydrology" / "summary.json"],
             "hydraulics": sorted(cdir.glob("hydraulics/*/summary.json"))}
    for k, fs in files.items():
        if out[k] or (stages.get(k) or {}).get("state") != "done":
            continue
        ts = [f.stat().st_mtime for f in fs if f.is_file()]
        if ts:
            t = _dt.fromtimestamp(max(ts), _tz.utc)
            if end is not None and t > end:
                t = end
            out[k] = t.isoformat()
    return out


def _stepper(i18n: _I18n, status: dict, cdir: Path | None = None) -> str:
    stages = status.get("stages") or {}
    when = _stage_times(status, cdir)
    marks = {"done": "✓", "failed": "!", "skipped": "–"}
    code = {
        1: [("ECMWF Open Data", "https://github.com/ecmwf/ecmwf-opendata")],
        2: [("SUMMA", "https://github.com/CH-Earth/summa/tree/develop"), ("mizuRoute", "https://github.com/ESCOMP/mizuRoute")],
        3: [("FLUXOS", "https://github.com/ue-hydro/FLUXOS_cpp")],
    }
    items = []
    for n, key in enumerate(("screening", "hydrology", "hydraulics"), start=1):
        state = (stages.get(key) or {}).get("state") or "unknown"
        links = " · ".join(f'<a href="{u}">{_GH}{name}</a>' for name, u in code[n])
        items.append(
            f'<li class="step s-{_esc(state)}"><span class="dot" aria-hidden="true">{marks.get(state, "?")}</span>'
            f'<span class="st"><strong>{n}. {i18n.raw(f"step{n}_t")}</strong>'
            f'<span>{i18n.raw(f"step{n}_d")}</span><em>{_state_label(i18n, state)}'
            f'{(" · " + _time_tag(when[key])) if when.get(key) else ""}</em>'
            f'<span class="code">{links}</span></span></li>'
        )
    return (f'<section class="card how" aria-labelledby="how-h"><h2 id="how-h">{i18n.raw("how_h")}</h2>'
            f'<ol class="stepper">{"".join(items)}</ol>{_errors(i18n, status)}</section>')


def _speed_block(i18n: _I18n) -> str:
    """Animation speed for every chart, map and the 3-D view (one shared clock), with what it does."""
    speeds = [("0", "&#10074;&#10074;", "speed_pause"), ("0.5", "&frac12;&times;", ""), ("1", "1&times;", ""),
              ("2", "2&times;", ""), ("4", "4&times;", "")]
    sp = "".join(f'<button type="button" data-speed="{v}" aria-pressed="{"true" if v == "1" else "false"}"'
                 + (f' title="{_esc(i18n.plain(t))}"' if t else "") + f'>{lab}</button>' for v, lab, t in speeds)
    return (f'<div class="fc-speed"><div class="fc-speed-btns" role="group" aria-label="{_esc(i18n.plain("speed_l"))}">'
            f'<strong>{i18n.raw("speed_l")}</strong>{sp}</div><p>{i18n.raw("speed_p")}</p></div>')


def _jumpbar(i18n: _I18n, data: dict, prefix: str = "") -> str:
    links = [("summary", "j_summary"), ("precip", "j_rain")]
    if data.get("hydrology"):
        links.append(("hydrology", "j_flow"))
    if (data.get("gauge") or {}).get("predicted"):
        links.append(("riverlevel", "j_level"))
    if data.get("scenarios"):   # section 3 groups the flood map (3.1) and the 3-D animation (3.2)
        has_anim = any(sc.get("webgl") for sc in data["scenarios"])
        links.append(("flood-group" if has_anim else "map-card", "j_flood"))
        if any(sc.get("impacts") for sc in data["scenarios"]):
            links.append(("impacts", "j_imp"))
    links += [("official", "j_official"), ("opendata", "j_data")]
    items = "".join(f'<a href="#{a}" data-target="{a}">{i18n.raw(k)}</a>' for a, k in links)
    items += f'<a class="j-page" href="{prefix}models.html">{i18n.raw("j_models")}</a>'   # its own page
    return f'<nav class="jumpbar" aria-label="{_esc(i18n.plain("jump"))}"><div class="wrap">{items}</div></nav>'


def _uncal_block(i18n: _I18n, latest: dict | None) -> str:
    system = (latest or {}).get("system") or {}
    if system.get("uncalibrated", True) is False:
        return ""
    return f'<div class="notice" role="note"><strong>{i18n.raw("uncal")}</strong></div>'


def _emergency_block(i18n: _I18n) -> str:
    return (
        f'<section class="card" id="official"><h2>{i18n.raw("emerg_h")}</h2><ul class="emerg">'
        f'<li><strong>{i18n.raw("emerg_112")}</strong></li>'
        f'<li><a href="https://www.prociv.gov.pt">{i18n.raw("emerg_prociv")}</a></li>'
        f'<li><a href="https://www.ipma.pt">{i18n.raw("emerg_ipma")}</a></li>'
        f'<li><a href="https://snirh.apambiente.pt">{i18n.raw("emerg_apa")}</a></li></ul></section>'
    )


# ---------------------------------------------------------------- cycle data


def _csv_has_rows(path: Path) -> bool:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            return sum(1 for _ in csv.reader(handle)) > 1
    except OSError:
        return False


def _with(d: dict | None, **extra) -> dict | None:
    return {**d, **extra} if d else d


TEST_LAYERS = ("hires_2m",)   # known test layers; each lives in cycles/<id>/<layer>/ and is off by default


def _promote_main(data: dict, main_model: str) -> dict:
    """``main_model = "hires_2m"``: the 2 m model IS the forecast shown (level, maps, 3-D, impacts).
    A cycle without complete 2 m results keeps the 20 m model and is marked as a fallback."""
    if main_model != "hires_2m":
        return data
    maps, lvl, gauge = data.get("hires_2m_maps"), data.get("hires_2m"), data.get("gauge")
    if not (maps and lvl and len(lvl.get("times_utc") or []) > 1 and lvl.get("p50")):
        if data.get("scenarios"):
            data["_main_missing"] = True
        return data
    data["model_20m"] = {"scenarios": data["scenarios"], "likelihood": data.get("likelihood")}
    data["scenarios"], data["likelihood"], data["_sub"] = maps["scenarios"], maps.get("likelihood"), "hires_2m"
    if gauge:
        t0 = lvl.get("forecast_start_utc") or ""
        keep = [i for i, t in enumerate(lvl["times_utc"]) if t >= t0]
        pred = {"times_utc": [lvl["times_utc"][i] for i in keep]}
        for k in ("p10", "p50", "p90"):
            v = lvl.get(k) or lvl["p50"]
            pred[k] = [v[i] for i in keep]
        b = (maps["scenarios"][0].get("bounds_wgs84") or {}) if maps["scenarios"] else {}
        data["gauge"] = {**gauge, "predicted": pred, "cells_wgs84": [], "_model": "hires_2m",
                         "_hours": lvl.get("forecast_hours"), "_tide_delay_h": lvl.get("tide_delay_h"),
                         **({"domain_bounds": [[b["south"], b["west"]], [b["north"], b["east"]]]}
                            if all(k in b for k in ("south", "west", "north", "east")) else {})}
    data["hires_2m"] = data["hires_2m_maps"] = None
    return data


def _load_cycle(op: Path, rel: str, test_layers=(), main_model: str = "") -> dict:
    """Load everything we know about one cycle directory (``cycles/<id>``)."""
    cdir = op / rel

    def load_scenarios(hyd_dir: Path) -> list:
        out = []
        if hyd_dir.is_dir():
            for sub in sorted(p for p in hyd_dir.iterdir() if p.is_dir()):
                summary = _read_json(sub / "summary.json")
                if summary:
                    summary.setdefault("scenario", sub.name)
                    summary["_forcing"] = _read_json(sub / "forcing.json")
                    out.append(summary)
        return out

    scenarios = load_scenarios(cdir / "hydraulics")
    hires_scn = load_scenarios(cdir / "hires_2m") if "hires_2m" in test_layers else []
    return _promote_main({
        "hires_2m_maps": ({"scenarios": hires_scn, "likelihood": _read_json(cdir / "hires_2m" / "likelihood.json"),
                           "sub": "hires_2m"} if hires_scn else None),
        "health": _read_json(op / "health.json"),
        "tide": _read_json(cdir / "tide.json"),
        "gauge": _read_json(cdir / "gauge_level.json"),
        "hires_2m": _read_json(cdir / "hires_2m" / "level.json") if "hires_2m" in test_layers else None,
        "_cdir": cdir,
        "precip_ens": _with(_read_json(cdir / "hydrology" / "precip_ensemble.json"),
                            _scn_file=(cdir / "precip_scenarios.json").is_file()),
        "likelihood": _read_json(cdir / "hydraulics" / "likelihood.json"),
        "rain_file": (cdir / "precip_grid.json").is_file(),
        "flow_file": (cdir / "hydrology" / "reach_flow.json").is_file(),
        "status": _read_json(cdir / "status.json") or {},
        "screening": _read_json(cdir / "screening.json"),
        "hydrology": _read_json(cdir / "hydrology" / "summary.json"),
        "dams": _read_json(cdir / "hydrology" / "dams.json"),
        "scenarios": scenarios,
    }, main_model if "hires_2m" in test_layers else "")


def _horizon_h(data: dict) -> int:
    """Hours the page plays: the FLUXOS window of this forecast (all models shown over the same span)."""
    hs = [int(round(float(sc.get("simulated_hours") or 0))) for sc in (data.get("_sec4") or data).get("scenarios") or []]
    return max(hs) if hs and max(hs) > 0 else 72


def _cycle_content(i18n: _I18n, latest, data: dict, prefix: str, data_rel: str, *, is_latest: bool, cycle_id: str,
                   hires: bool = False) -> str:
    """``hires`` = the test page: section 4 and the impacts come from the 2 m model (data["hires_2m_maps"])."""
    status = data["status"]
    alt = data.get("hires_2m_maps")
    s4 = alt if (hires and alt) else {"scenarios": data["scenarios"], "likelihood": data.get("likelihood"),
                                      "sub": data.get("_sub", "hydraulics")}
    data = {**data, "_sec4": s4}
    grid_sw = ""
    if alt:   # the two pages sit in the same folder
        on = s4["sub"] != "hydraulics"
        grid_sw = (f'<div class="gridsw"><span class="fc-l">{i18n.raw("hr2_sw_l")}</span><span class="segs">'
                   f'<a class="seg" href="index.html#flood-group" aria-current="{"false" if on else "true"}">{i18n.raw("hr2_sw_20")}</a>'
                   f'<a class="seg" href="hires_2m.html#flood-group" aria-current="{"true" if on else "false"}">{i18n.raw("hr2_sw_2")}</a>'
                   f'</span></div>'
                   + (f'<p class="hr2note">{i18n.raw("hr2_page", h=_horizon_h(data))}</p>' if on else ""))
    elif data.get("_main_missing"):
        grid_sw = f'<p class="notice">{i18n.raw("m2_fallback")}</p>'
    health = data.get("health") or {}
    if health.get("state") == "processing" and health.get("cycle") == status.get("cycle"):
        status = {**status, "_running_since": health.get("time")}
    out = [_jumpbar(i18n, data, prefix), '<div class="wrap">']
    c0 = _parse_ts(status.get("cycle"))
    if c0 is not None:  # one common animation window for every chart, map and the 3-D viewer
        from datetime import timedelta as _td
        out.append(f'<div id="clockwin" hidden data-start="{c0.isoformat()}" '
                   f'data-end="{(c0 + _td(hours=_horizon_h(data))).isoformat()}"></div>')
    if not is_latest:
        out.append(
            f'<div class="notice"><strong>{i18n.raw("older_cycle", c=cycle_id)}</strong>'
            f'<a href="{prefix}index.html">{i18n.raw("back_latest")}</a></div>'
        )
    out.append('<section id="summary" class="hero">')
    out.append(_banner(i18n, latest if is_latest else None, status))
    if is_latest:
        out.append(_forecast_timing(i18n, data))
    out.append(f'<div id="progress" class="progress" data-src="{prefix}api/progress.json" hidden></div>')
    out.append(_decision_block(i18n, data))
    out.append(_kpis(i18n, data))
    out.append(_uncal_block(i18n, latest))
    out.append("</section>")
    out.append(_stepper(i18n, status, data.get("_cdir")))
    out.append(_speed_block(i18n))
    base = f"{prefix}{data_rel}/"
    geo = f"{prefix}geometry/"
    s1 = _screening_block(i18n, data["screening"], base + "precip_grid.json" if data.get("rain_file") else None,
                          geo, data.get("precip_ens"))
    s2 = _hydrology_block(i18n, data["hydrology"],
                          base + "hydrology/reach_flow.json" if data.get("flow_file") else None, geo)
    s12_ctl = (f'<div class="s12-ctl"><span class="fc-l">{i18n.raw("s12_ctl")}</span>{_scn_buttons(i18n, "s12-scn")}</div>'
               if data.get("precip_ens") or data.get("hydrology") else "")
    s3 = _gauge_block(i18n, data.get("gauge"), data.get("hires_2m"))
    out.append(f'<div class="s12{" s123" if s3 else ""}">{s12_ctl}{s1}{s2}{s3}</div>')   # rain (1), flow (2), river level (3) side by side
    # flood map (3) and 3-D animation (4) side by side on wide screens (same clock and scenario)
    strips: list = []
    ctl: list = []
    hyd_html = _hydraulics_block(i18n, s4["scenarios"], status, prefix, data_rel, s4.get("likelihood"), ctl_out=ctl,
                                 sub=s4["sub"])
    H = _horizon_h(data)
    anim_html = _animation_block(i18n, s4["scenarios"], prefix, data_rel, data.get("hydrology"),
                                 data.get("precip_ens"), data.get("tide"), strips_out=strips, hours=H, sub=s4["sub"])
    def as_panel(html: str, sid: str) -> str:
        """section.card -> inner panel of section 3 (h2 -> h3), keeping ids for the scripts."""
        html = html.replace(f'<section class="card" id="{sid}"><h2>', f'<div class="panel" id="{sid}"><h3>', 1)
        html = html.replace("</h2>", "</h3>", 1)
        i = html.rfind("</section>")
        return html[:i] + "</div>" + html[i + len("</section>"):] if i >= 0 else html
    cams = _webcam_block(i18n, data.get("webcams") or []) if is_latest else ""
    if anim_html and hyd_html and strips:
        anim_panel = as_panel(anim_html, "anim-card").replace(f'<p class="muted">{i18n.raw("anim_p")}</p>', "", 1)
        bar = (f'<div class="flood-ctl" id="flood-ctl"><span class="fc-l">{i18n.raw("ctl_l")}</span>{ctl[0]}</div>'
               if ctl else "")
        out.append(
            f'<div class="viz-outer"><section class="card flood3" id="flood-group">'
            f'<h2><span class="num">4</span>{i18n.raw("grp_h")}</h2>{grid_sw}'
            f'<div class="strips-row{" with-cam" if cams else ""}">'
            f'<div class="strips-wrap"><p class="muted strips-h"><strong>{i18n.raw("strips_h")}</strong> {i18n.raw("strips_p")}</p>'
            f'<div class="strip3">{strips[0]}</div></div>{cams}</div>{bar}'   # scenario/layer bar right above map + animation
            # 26 Dec 2026: the 3-D street view (4.1) is the main view; the depth map (4.2) is an inset in its corner
            # that expands (computers; on phones they stack, 3-D first)
            f'<div class="viz-pair main3d">{anim_panel}'
            + as_panel(hyd_html, "map-card").replace(
                '<div class="panel" id="map-card"><h3>',
                f'<div class="panel inset" id="map-card"><button type="button" class="inset-x" aria-expanded="false" '
                f'data-open="{_esc(json.dumps(_texts("inset_open"), ensure_ascii=False))}" data-close="{_esc(json.dumps(_texts("inset_close"), ensure_ascii=False))}" '
                f'title="{_esc(i18n.plain("inset_open"))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" '
                f'stroke-width="2" stroke-linecap="round" d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/></svg>'
                f'<span>{i18n.raw("inset_open")}</span></button><h3>', 1)
            + '</div></section></div>')
    else:
        if not anim_html:      # the depth map alone: it is then 4.1
            hyd_html = hyd_html.replace('<span class="num">4.2</span>', '<span class="num">4.1</span>', 1)
        out.append(f'<div class="viz-outer">{grid_sw}{anim_html}{hyd_html}</div>')
    out.append(_impacts_section(i18n, s4["scenarios"], prefix, data_rel, sub=s4["sub"]))
    out.append(_dams_block(i18n, data.get("dams")))
    out.append(_emergency_block(i18n))
    api = f'{prefix}api/{data_rel}/'
    out.append(
        f'<section class="card" id="opendata"><h2>{i18n.raw("api")}</h2><p>{i18n.raw("api_p")} '
        f'<a href="{_esc(prefix)}api/latest.json"><code>api/latest.json</code></a>, '
        f'<a href="{_esc(api)}status.json"><code>{_esc(api)}status.json</code></a>.</p></section>'
    )
    out.append("</div>")
    return "".join(out)


# ---------------------------------------------------------------- pages


def _nav(i18n: _I18n, prefix: str, current: str) -> str:
    items = (
        ("index", "index.html", "nav_forecast"),
        ("history", "history.html", "nav_history"),
        ("models", "models.html", "j_models"),
        ("about", "about.html", "nav_about"),
    )
    return "".join(
        f'<a href="{prefix}{href}"{" aria-current=\"page\"" if key == current else ""}>{i18n.raw(label)}</a>'
        for key, href, label in items
    )


def _toggle(i18n: _I18n) -> str:
    if len(i18n.langs) < 2:
        return ""
    labels = {"pt": "PT", "en": "EN", "es": "ES"}
    names = {"pt": "Português", "en": "English", "es": "Español"}
    buttons = "".join(
        f'<button type="button" data-set="{lang}" aria-label="{names[lang]}" '
        f'aria-pressed="{"true" if lang == i18n.langs[0] else "false"}">{labels[lang]}</button>'
        for lang in i18n.langs
    )
    return f'<div class="langtoggle" role="group" aria-label="Language / Idioma">{buttons}</div>'


def _burpc_logo(prefix: str) -> str:
    """BUR_PC logo if assets/logos/burpc.(svg|png) is present, else a text badge."""
    # white version on the dark header/footer, like the other institutional logos
    for name in ("burpc_white.svg", "burpc_white.png", "burpc.svg", "burpc.png"):
        if (ASSET_DIR / "logos" / name).is_file():
            return (f'<img class="lg-burpc" src="{prefix}assets/logos/{name}" alt="BUR_PC" '
                    f'title="BUR_PC – INTERREG España–Portugal (POCTEP)">')
    return '<span class="burpc-badge" title="INTERREG VI-A España–Portugal (POCTEP)">BUR_PC</span>'


def _partner_credits(i18n: _I18n) -> str:
    """Credit for the partners whose material the site shows (the webcam owner)."""
    out = ""
    for c in getattr(i18n, "partners", []) or []:
        a = _Html(f'<a href="{_esc(c.get("link") or c["url"])}" rel="noopener">{_esc(c["credit"])}</a>')
        out += " " + i18n.raw("credits_partner", c=a)
    return out


def _footer(i18n: _I18n, prefix: str = "") -> str:
    return (
        f'<div class="fgrid"><div><p class="f-brand">Floodcast · BUR_PC</p><p>{i18n.raw("foot_about")}</p></div>'
        f'<div><p class="f-h">{i18n.raw("foot_links")}</p><ul class="f-links">'
        f'<li><a href="{prefix}index.html">{i18n.raw("nav_forecast")}</a></li>'
        f'<li><a href="{prefix}history.html">{i18n.raw("nav_history")}</a></li>'
        f'<li><a href="{prefix}models.html">{i18n.raw("j_models")}</a></li>'
        f'<li><a href="{prefix}about.html">{i18n.raw("nav_about")}</a></li>'
        f'<li><a href="{prefix}api/latest.json">{i18n.raw("api")}</a></li>'
        f'<li><a href="https://github.com/ue-hydro/bur_pc_floodcast">{_GH} bur_pc_floodcast</a></li></ul></div>'
        f'<div><p class="f-h">{i18n.raw("foot_contact")}</p><p class="f-contact">Diogo Costa<br>{i18n.raw("foot_contact_org")}<br>'
        f'<a href="mailto:diogo.costa@uevora.pt">diogo.costa@uevora.pt</a></p><p class="f-contact-note">{i18n.raw("foot_contact_note")}</p></div>'
        f'<div><p class="f-h">{i18n.raw("foot_partners")}</p><div class="f-logos">'
        f'{_burpc_logo(prefix)}'
        f'<a href="https://www.uevora.pt" rel="noopener"><img src="{prefix}assets/logos/uevora_white.png" alt="Universidade de Évora"></a>'
        f'<a href="https://www.med.uevora.pt" rel="noopener"><img src="{prefix}assets/logos/med_white.svg" alt="MED"></a>'
        f'<a href="https://www.create.uevora.pt" rel="noopener"><img class="lg-create" src="{prefix}assets/logos/create_white.png" alt="CREATE"></a>'
        + "".join(f'<a href="{_esc(c.get("link") or c["url"])}" rel="noopener"><img class="lg-partner" '
                  f'src="{prefix}assets/logos/{_esc(c["logo"])}" alt="{_esc(c["credit"])}"></a>'
                  for c in getattr(i18n, "partners", []) or [] if c.get("logo"))
        + f'</div></div></div>'
        f'<div class="f-funding"><img src="{prefix}assets/logos/burpc_funding_banner.jpg" '
        f'alt="Interreg España–Portugal · Cofinanciado por la Unión Europea / pela União Europeia · BUR_PC"></div>'
        f'<p class="f-legal"><strong>{i18n.raw("legal_h")}.</strong> {i18n.raw("legal")}</p>'
        f'<p class="f-credits">{i18n.raw("credits")}{_partner_credits(i18n)}</p>'
    )


def _asset_version() -> str:
    """Content hash of the CSS/JS so browsers fetch new assets after an update."""
    import hashlib

    h = hashlib.sha1()
    for name in ("style.css", "app.js"):
        h.update((ASSET_DIR / name).read_bytes())
    return h.hexdigest()[:10]


def _page(
    template: str,
    i18n: _I18n,
    *,
    site_title: str,
    title: str,
    description: str,
    prefix: str,
    current: str,
    content: str,
    updated: str = "",
    base_url: str = "",
    rel_path: str = "",
) -> str:
    canonical = f'<link rel="canonical" href="{_esc(base_url.rstrip("/") + "/" + rel_path)}">' if base_url else ""
    values = {
        "default_lang": i18n.langs[0],
        "langs": ",".join(i18n.langs),
        "title": _esc(title),
        "description": _esc(description),
        "canonical": canonical,
        "prefix": prefix,
        "updated": _esc(updated),
        "site_title": _esc(site_title),
        "nav": _nav(i18n, prefix, current),
        "toggle": _toggle(i18n),
        "disclaimer": f'<span class="d-icon" aria-hidden="true">⚠</span><strong>{i18n.raw("disc_title")}</strong> <span class="d-links">{i18n.raw("disc_short")}</span>',
        "stale_text": i18n.raw("stale"),
        "noscript_text": i18n.raw("noscript"),
        "content": content,
        "footer": _footer(i18n, prefix),
        "tagline": i18n.raw("tagline"),
    }
    if not content.startswith('<nav class="jumpbar"'):
        content = f'<div class="wrap page">{content}</div>'
        values["content"] = content
    values["brand_name"] = _esc(site_title.split(" — ")[0].split(" – ")[0])
    values["burpc_logo"] = _burpc_logo(prefix)
    out = template
    for key, value in values.items():
        out = out.replace("{{" + key + "}}", value)
    out = out.replace("{{assetver}}", _asset_version())
    # external links open in a new tab so the forecast stays open
    out = re.sub(
        r'<a\b[^>]*>',
        lambda m: (m.group(0)[:-1] + ' target="_blank"' + ("" if "rel=" in m.group(0) else ' rel="noopener"') + ">")
        if re.search(r'href="https?://', m.group(0)) and "target=" not in m.group(0) else m.group(0),
        out,
    )
    return out


def _starting_content(i18n: _I18n) -> str:
    return (
        f'<div class="banner lvl-unknown" role="status">{ICONS["unknown"]}<div><h1>{i18n.raw("no_data_t")}</h1>'
        f'<p>{i18n.raw("no_data_p")}</p></div></div>{_emergency_block(i18n)}'
    )


# (status key in precip_ensemble.json "sources", centre, product, ensemble?, nominal grid, via, AI model?)
PRECIP_PRODUCTS = [
    ("ECMWF IFS ENS", "ECMWF", "IFS ENS", True, "0.25° (~25 km)", "ECMWF Open Data", False),
    ("ECMWF AIFS ENS", "ECMWF", "AIFS ENS", True, "0.25° (~25 km)", "Open-Meteo", True),
    ("NOAA GEFS", "NOAA (USA)", "GEFS", True, "0.25° (~25 km)", "Open-Meteo", False),
    ("DWD ICON-EU-EPS", "DWD (DE)", "ICON-EU-EPS", True, "~13 km", "Open-Meteo", False),
    ("DWD ICON-EPS", "DWD (DE)", "ICON-EPS", True, "~26 km", "Open-Meteo", False),
    ("ECCC GEM ENS", "ECCC (CA)", "GEM ENS", True, "~25 km", "Open-Meteo", False),
    ("UK Met Office MOGREPS-G", "Met Office (UK)", "MOGREPS-G", True, "~20 km", "Open-Meteo", False),
    ("ECMWF AIFS (deterministic)", "ECMWF", "AIFS", False, "0.25° (~25 km)", "Open-Meteo", True),
    ("NOAA GFS (deterministic)", "NOAA (USA)", "GFS", False, "~13–25 km", "Open-Meteo", False),
    ("DWD ICON (deterministic)", "DWD (DE)", "ICON", False, "~13 km", "Open-Meteo", False),
    ("DWD ICON-EU (deterministic)", "DWD (DE)", "ICON-EU", False, "~7 km", "Open-Meteo", False),
    ("Météo-France ARPEGE (deterministic)", "Météo-France", "ARPEGE", False, "~11 km", "Open-Meteo", False),
    ("UK Met Office Global (deterministic)", "Met Office (UK)", "UM Global", False, "~10 km", "Open-Meteo", False),
    ("ECCC GEM (deterministic)", "ECCC (CA)", "GEM", False, "~15 km", "Open-Meteo", False),
    ("JMA GSM (deterministic)", "JMA (JP)", "GSM", False, "~55 km", "Open-Meteo", False),
    ("CMA GRAPES (deterministic)", "CMA (CN)", "GRAPES", False, "~15 km", "Open-Meteo", False),
]


def _products_block(i18n: _I18n, ens: dict | None) -> str:
    """About page: every rainfall forecast product in the pool, with its status in the latest forecast."""
    srcs = (ens or {}).get("sources") or {}
    rows = ""
    for key, centre, prod, is_ens, grid, via, ai in PRECIP_PRODUCTS:
        st = str(srcs.get(key, ""))
        n = st.split()[0] if is_ens and st.split() and st.split()[0].isdigit() else ""
        kind = (i18n.raw("prod_ens", n=n) if n else i18n.raw("prod_ens0")) if is_ens else i18n.raw("prod_det")
        name = _esc(prod) + (f' <span class="muted">({i18n.raw("prod_ai")})</span>' if ai else "")
        if st.startswith("failed"):
            kind += f' <span class="muted">· {i18n.raw("prod_fail")}</span>'
        rows += f"<tr><td>{_esc(centre)}</td><td>{name}</td><td>{kind}</td><td>{_esc(grid)}</td><td>{_esc(via)}</td></tr>"
    head = "".join(f"<th>{i18n.raw(k)}</th>" for k in ("prod_centre", "prod_model", "prod_type", "prod_grid", "prod_via"))
    cyc = str((ens or {}).get("cycle") or "")
    intro = (i18n.raw("prod_p", c=f"{cyc[:10]} {cyc[11:13]} UTC", n=ens.get("members_total", "–"))
             if ens and cyc else i18n.raw("prod_p0"))
    return (f'<section class="card" id="products"><h2>{i18n.raw("prod_h")}</h2><p>{intro}</p>'
            f'<div class="tablewrap"><table class="prodtbl"><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div></section>')


def _about_content(i18n: _I18n, ens: dict | None = None, main_model: str = "") -> str:
    """Short page: what the site is, how it works and its limits in plain words; the detail (equations,
    grids, data, calibration) is on models.html, which each limitation links to."""
    lim = {k: list(v) for k, v in _texts("about_lim").items()}
    items = ""
    for pt, en, es in zip(lim["pt"], lim["en"], lim["es"], strict=True):
        spans = "".join(f'<span lang="{lang}">{text}</span>'      # our own text, with links into models.html
                        for lang, text in (("pt", pt), ("en", en), ("es", es)) if lang in i18n.langs)
        items += f"<li>{spans}</li>"
    return (
        f'<h1>{i18n.raw("about_h")}</h1>'
        f'<section class="card"><h2>{i18n.raw("about_what_h")}</h2><p>{i18n.raw("about_what")}</p></section>'
        f'<section class="card"><h2>{i18n.raw("about_how_h")}</h2><p>{i18n.raw("about_how")}</p></section>'
        f'<section class="card"><h2>{i18n.raw("about_lim_h")}</h2><ul>{items}</ul></section>'
        f"{_products_block(i18n, ens)}"
        f"{_emergency_block(i18n)}"
        f'<section class="card" id="legal"><h2>{i18n.raw("legal_h")}</h2><p>{i18n.raw("legal")}</p></section>'
        f'<section class="card"><h2>{i18n.raw("about_data_h")}</h2><p>{i18n.raw("credits")}{_partner_credits(i18n)}</p></section>'
    )


def _history_entries(op: Path) -> list[dict]:
    history = _read_json(op / "history.json")
    entries = []
    if isinstance(history, dict):
        history = history.get("cycles") or history.get("history")
    if isinstance(history, list):
        for item in history:
            if isinstance(item, dict) and item.get("cycle"):
                entries.append(item)
    if not entries:
        cycles = op / "cycles"
        if cycles.is_dir():
            for cdir in sorted((p for p in cycles.iterdir() if p.is_dir()), reverse=True):
                status = _read_json(cdir / "status.json")
                if status:
                    entries.append(
                        {"cycle": status.get("cycle"), "level": status.get("level"), "message": status.get("message")}
                    )
    return entries


def _cycle_id(cycle_iso) -> str | None:
    ts = _parse_ts(cycle_iso)
    return ts.strftime("%Y%m%d%H") if ts else None


def _history_content(i18n: _I18n, entries: list[dict], pages: set[str]) -> str:
    rows = []
    for item in entries:
        cid = _cycle_id(item.get("cycle"))
        cell = _time_tag(item.get("cycle"))
        if cid in pages:
            cell = f'<a href="cycles/{cid}/index.html">{cell}</a>'
        rows.append(
            f"<tr><td>{cell}</td><td>{_badge(i18n, item.get('level'))}</td><td>{_esc(item.get('message') or '')}</td></tr>"
        )
    body = (
        f'<div class="tablewrap"><table><thead><tr><th>{i18n.raw("hist_cycle")}</th><th>{i18n.raw("hist_level")}</th>'
        f'<th>{i18n.raw("hist_msg")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        if rows
        else f'<p class="muted">{i18n.raw("hist_empty")}</p>'
    )
    return f'<h1>{i18n.raw("hist_h")}</h1><section class="card">{body}</section>'


# ---------------------------------------------------------------- public API


def _daily(times, values, how="sum", nd=1):
    """Group a series by Lisbon calendar day -> [{date, value}]."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Europe/Lisbon")
    days: dict[str, list[float]] = {}
    for t, v in zip(times or [], values or []):
        dt = _parse_ts(t)
        if dt is None or v is None:
            continue
        days.setdefault(dt.astimezone(tz).strftime("%Y-%m-%d (%a)"), []).append(float(v))
    out = []
    for d, vals in days.items():
        val = sum(vals) if how == "sum" else max(vals)
        out.append({"date_lisbon": d, ("rain_mm" if how == "sum" else "max_median_flow_m3s"): round(val, nd)})
    return out


def _chat_context(latest: dict | None, data: dict, history: list[dict]) -> dict:
    """Compact, self-describing facts about the latest forecast for the Q&A chat (no secrets)."""
    status = data.get("status") or {}
    scr = data.get("screening") or {}
    hyd = data.get("hydrology") or {}
    ctx: dict = {
        "site": "Floodcast Alcácer do Sal - experimental flood forecast for the Sado river at Alcácer do Sal, Portugal "
                "(BUR_PC project, University of Évora: MED and CREATE). Research prototype, NOT an official warning service.",
        "official_channels": {"emergency": "112", "civil_protection": "ANEPC https://www.prociv.gov.pt",
                              "weather_warnings": "IPMA https://www.ipma.pt", "hydrology": "APA/SNIRH https://snirh.apambiente.pt"},
        "legal_notice": "Guidance only, for research purposes; does not replace official communications and warnings of the "
                        "authorities (ANEPC, IPMA, APA), which always prevail. The University of Évora and the BUR_PC partners "
                        "accept no liability for decisions taken or damage arising from the use of this information.",
        "times_are": "UTC unless marked Lisbon",
        "forecast_cycle_utc": (latest or {}).get("cycle") or status.get("cycle"),
        "updated_utc": (latest or {}).get("updated_at") or status.get("finished_at"),
        "alert_level": status.get("level") or (latest or {}).get("level"),
        "alert_levels_meaning": {"none": "no significant flood signal", "watch": "possible rise of the Sado flow",
                                 "warning": "high flows forecast", "alert": "very high flows forecast",
                                 "unknown": "forecast could not be evaluated; do not assume there is no risk"},
        "message_pt": status.get("message_pt"), "message_en": status.get("message"),
        "model_calibrated": not ((latest or {}).get("system") or {}).get("uncalibrated", True),
        "workflow": "1) ECMWF IFS rainfall forecast screened every 6 h; 2) if rain exceeds thresholds, coupled "
                    "SUMMA-mizuRoute hydrological ensemble (11 members) gives river flow at the FLUXOS inflow point just "
                    "upstream of Alcácer do Sal; 3) if flow exceeds thresholds, FLUXOS 2-D hydraulic model maps flooding.",
        "stages": {k: (v or {}).get("state") for k, v in (status.get("stages") or {}).items()},
    }
    if scr:
        ser = scr.get("areal_mean_precip_mm") or {}
        ctx["rainfall"] = {
            "product": scr.get("product"),
            "basin_mean_daily": _daily(ser.get("times_utc"), ser.get("interval_mm")),
            "max_accumulations": [{k: w.get(k) for k in ("hours", "max_areal_mean_mm", "max_hru_mm", "start_utc")}
                                  for w in scr.get("windows") or []],
            "thresholds_mm": scr.get("thresholds"),
        }
    if hyd:
        q = hyd.get("quantiles_m3s") or {}
        ctx["river_flow"] = {
            "location": "Sado river, FLUXOS inflow point just upstream of Alcácer do Sal (basin ~6056 km2)",
            "ensemble_members": hyd.get("members"),
            "peak": hyd.get("peak"),
            "daily_max_of_median": _daily(hyd.get("times_utc"), q.get("p50"), how="max", nd=0),
            "thresholds_m3s": hyd.get("thresholds_m3s"),
            "thresholds_are_placeholders": hyd.get("thresholds_placeholder", True),
            "probability_of_exceeding": hyd.get("exceedance_probability"),
        }
    scn = data.get("scenarios") or []
    if scn:
        s0 = scn[0]
        ctx["flooding"] = {k: s0.get(k) for k in ("scenario", "inflow_peak_m3s", "max_depth_m", "flooded_area_km2",
                                                     "simulated_hours", "window_start_utc", "window_end_utc", "caveats")}
        ctx["flooding"]["area"] = "6 x 6 km window around Alcácer do Sal"
    imp = {sc.get("scenario"): sc.get("impacts") for sc in scn if sc.get("impacts")}
    if imp:
        ctx["impacts_by_scenario"] = {
            {"p10": "lower", "p50": "central", "p90": "upper"}.get(k, k):
            {**{kk: v.get(kk) for kk in ("buildings_flooded", "buildings_deep", "roads_flooded_km", "roads_impassable_km")},
             # short lists for the assistant: roads for cars first, transformer stations last
             "roads_cut": sorted(v.get("roads_cut") or [], key=lambda r: r.get("kind") == "pedestrian")[:15],
             "facilities": sorted(v.get("facilities") or [], key=lambda f: f.get("type") == "transformer")[:20]}
            for k, v in imp.items()}
    td = data.get("tide") or {}
    if td.get("high_tides"):
        ctx["high_tides_sado_mouth"] = td["high_tides"][:6]
    ctx["recent_cycles"] = [{k: h.get(k) for k in ("cycle", "level")} for h in (history or [])[:8]]
    return ctx


def _copy_api(op: Path, api: Path, cycle_ids: list[str], test_layers=(), test_ids=None) -> None:
    """``test_ids`` = the cycles whose test-layer files are published (None = all selected)."""
    api.mkdir(parents=True, exist_ok=True)
    for name in ("latest.json", "history.json"):
        if (op / name).is_file():
            shutil.copy2(op / name, api / name)
    for cid in cycle_ids:
        src = op / "cycles" / cid
        for path in src.rglob("*"):
            if path.is_file() and path.suffix.lower() in COPY_SUFFIXES:
                top = path.relative_to(src).parts[0]
                if top in TEST_LAYERS and (top not in test_layers or (test_ids is not None and cid not in test_ids)):
                    continue
                target = api / "cycles" / cid / path.relative_to(src)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)


def build_site(
    operational_dir: Path,
    out_dir: Path,
    *,
    site_title: str = "Floodcast",
    languages=("pt", "es", "en"),
    base_url: str = "",
    chat_endpoint: str = "",
    webcams: list | None = None,
    test_layers=(),
    test_layer_cycles: int = 4,
    main_model: str = "",
) -> list[Path]:
    """Render the static site into ``out_dir`` and return the files written.

    The site is built in a sibling temporary directory and swapped into place,
    so a half-written site is never served. (The swap is two renames; a request
    landing between them could briefly see a missing directory, which is
    unavoidable for directory-level swaps on a plain filesystem.)
    """
    op = Path(operational_dir)
    out_dir = Path(out_dir)
    main_model = main_model if main_model in TEST_LAYERS else ""
    test_layers = tuple(x for x in dict.fromkeys((*(test_layers or ()), main_model)) if x in TEST_LAYERS)
    i18n = _I18n(languages)
    i18n.partners = [c for c in (webcams or []) if c.get("url") and c.get("credit")]
    template = (ASSET_DIR / "page.html").read_text(encoding="utf-8")
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:8]
    tmp = out_dir.with_name(f".{out_dir.name}.tmp-{token}")
    tmp.mkdir()
    try:
        shutil.copytree(ASSET_DIR, tmp / "assets", ignore=shutil.ignore_patterns("page.html", "__pycache__"))
        latest = _read_json(op / "latest.json")
        entries = _history_entries(op)

        # Which cycle directories exist (newest first), limited to keep the site small.
        cycles_dir = op / "cycles"
        existing = sorted((p.name for p in cycles_dir.iterdir() if p.is_dir()), reverse=True) if cycles_dir.is_dir() else []
        latest_rel = None
        if latest and isinstance(latest.get("path"), str):
            latest_rel = str(Path(latest["path"]).parent)
        elif existing:
            latest_rel = f"cycles/{existing[0]}"
        if latest_rel and not (op / latest_rel).is_dir():
            latest_rel = None
        latest_id = Path(latest_rel).name if latest_rel else None
        selected = list(existing[:MAX_CYCLE_PAGES])
        if latest_id and latest_id not in selected:
            selected.insert(0, latest_id)
        # test layers are large (2 m viewers): only the newest forecasts carry them
        test_ids = set(sorted(selected, reverse=True)[:max(0, int(test_layer_cycles))]) if test_layers else set()
        description_default = (
            "Experimental flood forecast prototype for the Sado river at Alcácer do Sal (BUR_PC project)."
            if "pt" not in i18n.langs
            else "Protótipo experimental de previsão de cheias do rio Sado em Alcácer do Sal (projeto BUR_PC)."
        )

        pages: dict[str, str] = {}
        if latest_rel:
            data = _load_cycle(op, latest_rel, test_layers if latest_id in test_ids else (), main_model)
            data["webcams"] = list(webcams or [])   # live views: on the latest forecast only
            content = _cycle_content(i18n, latest, data, "", latest_rel, is_latest=True, cycle_id=latest_id)
            updated = (latest or {}).get("updated_at") or data["status"].get("finished_at") or ""
            level = _level((latest or {}).get("level") or data["status"].get("level"))
            title = f"{site_title} – {i18n.plain('lvl_' + level)}"
            pages["index.html"] = _page(
                template, i18n, site_title=site_title, title=title, description=description_default,
                prefix="", current="index", content=content, updated=updated, base_url=base_url, rel_path="",
            )
            if data.get("hires_2m_maps"):   # test page: same forecast, section 4 from the 2 m model
                pages["hires_2m.html"] = _page(
                    template, i18n, site_title=site_title, title=f"{title} (2 m)", description=description_default,
                    prefix="", current="index", updated=updated, base_url=base_url, rel_path="hires_2m.html",
                    content=_cycle_content(i18n, latest, data, "", latest_rel, is_latest=True, cycle_id=latest_id, hires=True),
                )
            for cid in selected:
                if cid == latest_id:
                    continue
                rel = f"cycles/{cid}"
                cdata = _load_cycle(op, rel, test_layers if cid in test_ids else (), main_model)
                if not cdata["status"]:
                    continue
                ccontent = _cycle_content(i18n, latest, cdata, "../../", rel, is_latest=False, cycle_id=cid)
                pages[f"cycles/{cid}/index.html"] = _page(
                    template, i18n, site_title=site_title, title=f"{site_title} – {cid}",
                    description=description_default, prefix="../../", current="index", content=ccontent,
                    updated="", base_url=base_url, rel_path=f"cycles/{cid}/",
                )
                if cdata.get("hires_2m_maps"):
                    pages[f"cycles/{cid}/hires_2m.html"] = _page(
                        template, i18n, site_title=site_title, title=f"{site_title} – {cid} (2 m)",
                        description=description_default, prefix="../../", current="index", updated="", base_url=base_url,
                        rel_path=f"cycles/{cid}/hires_2m.html",
                        content=_cycle_content(i18n, latest, cdata, "../../", rel, is_latest=False, cycle_id=cid, hires=True),
                    )
        else:
            pages["index.html"] = _page(
                template, i18n, site_title=site_title, title=f"{site_title} – {i18n.plain('no_data_t')}",
                description=description_default, prefix="", current="index", content=_starting_content(i18n),
                base_url=base_url, rel_path="",
            )

        page_ids = {Path(k).parent.name for k in pages if k.startswith("cycles/")} | ({latest_id} if latest_id else set())
        pages["history.html"] = _page(
            template, i18n, site_title=site_title, title=f"{site_title} – {i18n.plain('hist_h')}",
            description=description_default, prefix="", current="history",
            content=_history_content(i18n, entries, page_ids), base_url=base_url, rel_path="history.html",
        )
        pages["about.html"] = _page(
            template, i18n, site_title=site_title, title=f"{site_title} – {i18n.plain('about_h')}",
            description=description_default, prefix="", current="about",
            content=_about_content(i18n, _load_cycle(op, latest_rel).get("precip_ens") if latest_rel else None, main_model),
            base_url=base_url, rel_path="about.html",
        )
        pages["models.html"] = _page(
            template, i18n, site_title=site_title,
            title=f"{site_title} – {site_models.TITLE[i18n.langs[0]]}",
            description=description_default, prefix="", current="models",
            content=site_models.models_content(i18n), base_url=base_url, rel_path="models.html",
        )
        if chat_endpoint:
            pages = {k: v.replace("<body ", f'<body data-chat="{_esc(chat_endpoint)}" ', 1) for k, v in pages.items()}
        for rel, text in pages.items():
            target = tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        # Cycle pages reference images through the cycle's data path relative to the page root.
        _copy_api(op, tmp / "api", selected, test_layers, test_ids)
        if latest_rel:
            (tmp / "api").mkdir(parents=True, exist_ok=True)
            (tmp / "api" / "chat_context.json").write_text(
                json.dumps(_chat_context(latest, _load_cycle(op, latest_rel), entries), ensure_ascii=False, indent=1),
                encoding="utf-8")
        if (op / "realistic").is_dir():  # drawn buildings and trees of the 3-D view (tools/build_realistic.py)
            shutil.copytree(op / "realistic", tmp / "realistic", dirs_exist_ok=True)
        if (op / "geometry").is_dir():  # light basin geometry for the animated maps
            shutil.copytree(op / "geometry", tmp / "geometry", dirs_exist_ok=True)
        # Image/overlay paths used by pages point to <prefix><cycles/<id>>/hydraulics/..., so expose
        # the copied cycle data at the same relative location.
        if (tmp / "api" / "cycles").is_dir():
            shutil.copytree(tmp / "api" / "cycles", tmp / "cycles", dirs_exist_ok=True)

        old = None
        if out_dir.exists():
            old = out_dir.with_name(f".{out_dir.name}.old-{token}")
            os.rename(out_dir, old)
        os.rename(tmp, out_dir)
        if old is not None:
            shutil.rmtree(old, ignore_errors=True)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return sorted(p for p in out_dir.rglob("*") if p.is_file())
