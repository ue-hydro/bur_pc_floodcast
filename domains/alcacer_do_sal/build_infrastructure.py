#!/usr/bin/env python3
"""Streets and facilities missing from osm_roads.geojson / osm_pois.geojson, for the impact counts.

    python domains/alcacer_do_sal/build_infrastructure.py [--refresh]

Writes (read by impacts.py next to the two OSM files, which stay as they are)
    impact/roads_added.geojson       pedestrian streets, slip roads and farm/forest tracks
    impact/facilities_added.geojson  transformer stations, library, museums, post offices, court, bus station...

Sources (downloaded once into _cache/)
    osm_infrastructure.json   OpenStreetMap through the Overpass API (ODbL)
    eredes_ptd.json           E-REDES Open Data Portal, "Postos de Transformação de Distribuição" (CC BY 4.0)

Only the parts of a way more than 8 m from a road we already have are kept, so no length counts twice.
``area: yes`` marks squares drawn as an outline: they can be listed as cut, but have no road length.
Care homes and the AURPICAS day centre are NOT here: their positions still have to be confirmed.
"""

from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
IMP, CACHE = HERE / "impact", HERE / "_cache"
S, W, N, E = 38.3465, -8.5473, 38.4003, -8.4782      # the 6 x 6 km window (domain.toml)
ROADS = {"pedestrian", "track", "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}
FACILITIES = {("amenity", "library"), ("amenity", "post_office"), ("amenity", "courthouse"), ("amenity", "bus_station"),
              ("amenity", "theatre"), ("amenity", "cinema"), ("tourism", "museum")}
SAME_ROAD_M, MIN_PIECE_M, SAME_STATION_M = 8.0, 15.0, 40.0
TF = Transformer.from_crs(4326, 32629, always_xy=True)


def fetch(name: str, url: str, data: dict | None = None):
    f = CACHE / name
    if not f.is_file() or "--refresh" in sys.argv:
        body = urllib.parse.urlencode(data).encode() if data else None
        req = urllib.request.Request(url, data=body, headers={"User-Agent": "floodcast-domain-builder"})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
        json.loads(raw)
        CACHE.mkdir(exist_ok=True)
        f.write_bytes(raw)
    return json.loads(f.read_text())


def dense(coords, step=4.0):
    """Points along a lon/lat line (vertices kept): lon/lat and UTM."""
    ll = np.array([c[:2] for c in coords], float)
    xy = np.column_stack(TF.transform(ll[:, 0], ll[:, 1]))
    out = [ll[:1]]
    for a, b, d in zip(ll, ll[1:], np.hypot(*np.diff(xy, axis=0).T)):
        n = max(1, int(np.ceil(d / step)))
        out.append(a + (b - a) * (np.arange(1, n + 1) / n)[:, None])
    ll = np.vstack(out)
    return ll, np.column_stack(TF.transform(ll[:, 0], ll[:, 1]))


def feature(kind, coords, props):
    return {"type": "Feature", "properties": props, "geometry": {"type": kind, "coordinates": coords}}


def pieces(way, tree):
    """The runs of a way that are not on a road we already have, as [lon, lat] lines."""
    ll, xy = dense(way)
    new = tree.query(xy)[0] > SAME_ROAD_M
    start = None
    for i, on in enumerate([*new, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if i - start > 1 and np.hypot(*np.diff(xy[start:i], axis=0).T).sum() >= MIN_PIECE_M:
                yield [[round(float(a), 6), round(float(b), 6)] for a, b in ll[start:i]]
            start = None


def centre(e):
    if "lat" in e:
        return e["lon"], e["lat"]
    b = e["bounds"]
    return (b["minlon"] + b["maxlon"]) / 2, (b["minlat"] + b["maxlat"]) / 2


def main() -> None:
    box = f"({S},{W},{N},{E})"
    sel = "".join(f'nwr["{k}"="{v}"]{box};' for k, v in sorted(FACILITIES))
    q = f'[out:json][timeout:90];(way["highway"~"^({"|".join(sorted(ROADS))})$"]{box};{sel});out geom;'
    osm = fetch("osm_infrastructure.json", "https://overpass-api.de/api/interpreter", {"data": q})["elements"]
    ptd = fetch("eredes_ptd.json",
                "https://e-redes.opendatasoft.com/api/explore/v2.1/catalog/datasets/postos-transformacao-distribuicao/exports/json?"
                + urllib.parse.urlencode({"where": f"in_bbox(coordenadas_geo,{S},{W},{N},{E})"}))
    have = json.loads((IMP / "osm_roads.geojson").read_text())["features"]
    tree = cKDTree(np.vstack([dense(f["geometry"]["coordinates"])[1] for f in have if f["geometry"]["type"] == "LineString"]))
    roads = []
    for e in osm:
        t = e.get("tags", {})
        if e["type"] != "way" or t.get("highway") not in ROADS:
            continue
        props = {k: t[k] for k in ("highway", "name", "ref", "bridge", "tunnel") if k in t}
        way = [[g["lon"], g["lat"]] for g in e["geometry"]]
        if t.get("area") == "yes":
            roads.append(feature("LineString", way, {**props, "area": "yes"}))
        else:
            roads += [feature("LineString", c, props) for c in pieces(way, tree)]

    def pts(f):
        g = f["geometry"]
        return [g["coordinates"]] if g["type"] == "Point" else (g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"])
    old = json.loads((IMP / "osm_pois.geojson").read_text())["features"]
    power = np.array([TF.transform(*np.mean([p[:2] for p in pts(f)], axis=0)) for f in old if f["properties"].get("power")])
    fac = []
    for e in osm:
        t = e.get("tags", {})
        hit = next(((k, v) for k, v in sorted(FACILITIES) if t.get(k) == v), None)
        if hit:
            lon, lat = centre(e)
            props = {hit[0]: hit[1], "src": "osm", **({"name": t["name"]} if t.get("name") else {})}
            fac.append(feature("Point", [round(lon, 6), round(lat, 6)], props))
    for p in sorted(ptd, key=lambda p: p["cod_instalacao"]):
        c = p["coordenadas_geo"]
        if np.hypot(*(power - TF.transform(c["lon"], c["lat"])).T).min() > SAME_STATION_M:
            fac.append(feature("Point", [round(c["lon"], 6), round(c["lat"], 6)],
                               {"power": "transformer", "name": "PT " + p["cod_instalacao"], "src": "e-redes"}))
    for name, feats, src in (("roads_added", roads, "© OpenStreetMap contributors (ODbL)"),
                             ("facilities_added", fac, "© OpenStreetMap contributors (ODbL); E-REDES Open Data Portal (CC BY 4.0)")):
        (IMP / f"{name}.geojson").write_text(json.dumps(
            {"type": "FeatureCollection", "attribution": src, "features": feats}, ensure_ascii=False, separators=(",", ":")))
    km = {}
    for f in roads:
        k = f["properties"]["highway"] + (" (square)" if f["properties"].get("area") else "")
        xy = np.array([TF.transform(*c) for c in f["geometry"]["coordinates"]])
        a = km.setdefault(k, [0, 0.0]); a[0] += 1; a[1] += np.hypot(*np.diff(xy, axis=0).T).sum() / 1000
    print({k: (n, round(v, 2)) for k, (n, v) in km.items()})
    kinds = [f["properties"].get("power") or f["properties"].get("amenity") or f["properties"].get("tourism") for f in fac]
    print({k: kinds.count(k) for k in dict.fromkeys(kinds)}, [f["properties"].get("name") for f in fac if not f["properties"].get("power")])


if __name__ == "__main__":
    main()
