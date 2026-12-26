#!/usr/bin/env python3
"""Buildings for the impact counts: OpenStreetMap, with its gaps filled, plus use and floors.

    python domains/alcacer_do_sal/build_buildings.py [--refresh]

Writes ``impact/buildings.geojson`` (read by impacts.py; osm_buildings.geojson stays as the OSM source).

Sources (downloaded once into _cache/)
    osm_buildings.geojson, city_osm.xml, osm_pois.geojson, osm_pois.json    OpenStreetMap (ODbL)
    ms_buildings.geojson    Microsoft Global ML Building Footprints (ODbL), outlines detected on satellite images
    BGRI2021_1501.gpkg      INE, Censos 2021, statistical blocks of Alcácer do Sal (counts per block, not per building)
    landuse_fluxos.npz      DGT COS 2025 (build_landuse.py)

Gaps: Microsoft outlines that touch no OSM building (30 m2 or more), and the uncovered part of the
others when it is at least 6 m wide and 50 m2. Not in cemeteries (tombs are detected as buildings).
Checked by eye on samples over the DGT OrtoSat 2023 picture.

Properties of each building
    src         osm | ms
    use         homes | shops_services | public | industry | tourism | farm | annex | rural (in fields or
                forest: house or farm building, not known) | unknown
    use_src     tag (OSM building tag) | poi (shop, café, school... mapped inside) | cos (land-use class) | size
    ground      shops_services where a shop or service is mapped inside a building with homes above
    floors      number, only where OSM records it
    floors_cls  1-2 | 3+ | mixed | unknown: from ``floors``, else from the census block (all its
                buildings in one class; ``mixed`` = the block has both, ``p3`` = its share with 3+)
    block       census block (BGRI 2021)
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
IMP, CACHE = HERE / "impact", HERE / "_cache"
CRS = 32629
MIN_NEW_M2 = 30.0        # smaller detections are mostly sheds, pools and errors
PART_NEW_M2, PART_WIDTH_M = 50.0, 6.0   # outlines that touch an OSM building: only parts clearly larger than the
                                        # shift between the two maps, or the same house would count twice
ANNEX_M2 = 30.0          # smaller footprints in a residential area are garages and sheds, not homes
INE_URL = "https://mapas.ine.pt/download/filesGPG/2021/municipios/BGRI2021_1501.zip"
MS_LINKS = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"

TAG_USE = {
    **dict.fromkeys(("house", "detached", "apartments", "residential", "semidetached_house", "terrace", "bungalow"), "homes"),
    **dict.fromkeys(("retail", "commercial", "supermarket", "office", "kiosk"), "shops_services"),
    **dict.fromkeys(("school", "kindergarten", "church", "chapel", "hospital", "public", "civic", "fire_station",
                     "sports_hall", "train_station", "transportation", "government", "grandstand"), "public"),
    **dict.fromkeys(("industrial", "warehouse", "service", "silo", "storage_tank"), "industry"),
    "hotel": "tourism", **dict.fromkeys(("farm", "farm_auxiliary", "barn", "greenhouse", "stable", "cowshed"), "farm"),
    **dict.fromkeys(("garage", "garages", "shed", "roof", "carport", "hut", "ruins", "construction"), "annex"),
}
PUBLIC_AMENITY = {"school", "kindergarten", "clinic", "hospital", "doctors", "fire_station", "police", "townhall", "library",
                  "place_of_worship", "courthouse", "community_centre", "social_facility", "theatre", "arts_centre",
                  "social_centre", "nursing_home", "public_building", "marketplace", "post_office"}
NOT_INDOORS = {"parking", "parking_space", "bench", "recycling", "waste_basket", "waste_disposal", "drinking_water", "fountain",
               "atm", "telephone", "post_box", "shelter", "bicycle_parking", "charging_station", "toilets", "vending_machine",
               "taxi", "motorcycle_parking", "grave_yard", "clock"}
COS_USE = (("1.1.", "homes"), ("1.2.1.1", "industry"), ("1.2.1.2", "shops_services"), ("1.2.2.", "tourism"),
           ("1.2.3.", "farm"), ("1.3.4.1", "unknown"), ("1.3.", "public"), ("1.4.", "industry"),
           ("2.", "rural"), ("3.", "rural"), ("4.", "rural"), ("5.", "rural"), ("6.", "rural"))


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=300) as r:
        return r.read()


def _box():
    g = json.loads((HERE / "fluxos" / "dem_info.json").read_text())
    x0, y0, cs = float(g["xllcorner"]), float(g["yllcorner"]), float(g["cellsize"])
    return x0, y0, x0 + cs * int(g["ncols"]), y0 + cs * int(g["nrows"])


def download(refresh: bool) -> None:
    from pyproj import Transformer

    CACHE.mkdir(exist_ok=True)
    if refresh or not (CACHE / "BGRI2021_1501.gpkg").is_file():
        with zipfile.ZipFile(io.BytesIO(_get(INE_URL))) as z:
            (CACHE / "BGRI2021_1501.gpkg").write_bytes(z.read("BGRI2021_1501.gpkg"))
    out = CACHE / "ms_buildings.geojson"
    if not refresh and out.is_file():
        return
    w, s, e, n = Transformer.from_crs(CRS, 4326, always_xy=True).transform_bounds(*_box(), densify_pts=21)

    def quadkey(lon, lat, z=9):
        k = 2 ** z
        x, y = int((lon + 180) / 360 * k), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * k)
        return "".join(str(((x >> i) & 1) + 2 * ((y >> i) & 1)) for i in range(z - 1, -1, -1))
    keys = {quadkey(a, b) for a in (w, e) for b in (s, n)}
    feats = []
    for row in csv.DictReader(io.StringIO(_get(MS_LINKS).decode())):
        if row["Location"] == "Portugal" and row["QuadKey"] in keys:
            for line in gzip.decompress(_get(row["Url"])).splitlines():
                f = json.loads(line)
                lon, lat = f["geometry"]["coordinates"][0][0]
                if w <= lon <= e and s <= lat <= n:
                    feats.append(f)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def cos_at(x, y):
    with np.load(IMP / "landuse_fluxos.npz") as z:
        code, classes, cs = z["code"], [str(c) for c, _ in z["classes"]], float(z["cellsize"])
    x0, y0, *_ = _box()
    ix, iy = ((np.asarray(x) - x0) // cs).astype(int), ((np.asarray(y) - y0) // cs).astype(int)
    ok = (ix >= 0) & (iy >= 0) & (ix < code.shape[1]) & (iy < code.shape[0])
    c = np.where(ok, code[np.clip(iy, 0, code.shape[0] - 1), np.clip(ix, 0, code.shape[1] - 1)], 0)
    return ["" if k == 0 else classes[k - 1] for k in c]


def osm_levels():
    """(lon, lat, levels) of the OSM buildings with a recorded number of floors."""
    root = ET.parse(IMP / "city_osm.xml").getroot()
    node = {n.get("id"): (float(n.get("lon")), float(n.get("lat"))) for n in root.iter("node")}
    for w in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in w.iter("tag")}
        try:
            lev = int(float(tags["building:levels"]))
        except (KeyError, ValueError):
            continue
        pts = [node[n.get("ref")] for n in w.iter("nd") if n.get("ref") in node]
        if "building" in tags and len(pts) > 2:
            from shapely.geometry import Polygon
            p = Polygon(pts).representative_point()
            yield p.x, p.y, lev


def main() -> None:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import Point, box

    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="download again")
    download(ap.parse_args().refresh)

    osm = gpd.read_file(IMP / "osm_buildings.geojson").to_crs(CRS)
    osm["geometry"] = osm.geometry.make_valid()
    osm = osm[osm.area > 1].reset_index(drop=True)
    osm["src"] = "osm"

    # gaps: what the detected outlines have and OSM does not
    ms = gpd.read_file(CACHE / "ms_buildings.geojson").to_crs(CRS)[["geometry"]]
    ms["geometry"] = ms.geometry.make_valid()
    whole = ~ms.index.isin(gpd.sjoin(ms, osm[["geometry"]]).index)
    parts = gpd.overlay(ms[~whole], gpd.GeoDataFrame(geometry=[osm.geometry.buffer(1.0).union_all()], crs=CRS), how="difference")

    def opened(d, r):
        """Drops slivers narrower than 2 r."""
        d = d.assign(geometry=d.geometry.buffer(-r, join_style="mitre").buffer(r, join_style="mitre"))
        return d.explode(index_parts=False)
    parts = opened(parts, PART_WIDTH_M / 2)
    cut = pd.concat([ms[whole][ms[whole].area >= MIN_NEW_M2], parts[parts.area >= PART_NEW_M2]], ignore_index=True)
    cut = cut[(cut.geom_type == "Polygon") & cut.centroid.within(box(*_box()))]
    c = cut.representative_point()
    cut = cut[[k != "1.3.4.1" for k in cos_at(c.x, c.y)]]
    cut["src"] = "ms"
    b = pd.concat([osm, cut], ignore_index=True)
    pt = b.representative_point()
    cos = cos_at(pt.x, pt.y)

    # shops, services and facilities mapped inside (or within 3 m of) a building
    pois = [(Point(p["utm"]), p["tags"]) for p in json.loads((HERE / "osm_pois.json").read_text())["pois"]]
    fac = gpd.read_file(IMP / "osm_pois.geojson").to_crs(CRS)
    pois += [(g.representative_point(), {k: v for k, v in r.items() if isinstance(v, str)})
             for g, r in zip(fac.geometry, fac.drop(columns="geometry").to_dict("records"))]
    inside: dict[int, set] = {}
    for p, t in pois:
        am = t.get("amenity")
        if am in NOT_INDOORS or not (am or t.get("shop") or t.get("office") or t.get("tourism") or t.get("craft")):
            continue
        kind = ("public" if am in PUBLIC_AMENITY else "tourism" if t.get("tourism") in ("hotel", "guest_house", "hostel", "apartment")
                else None if t.get("tourism") and not am and not t.get("shop") else "shops_services")
        i = b.sindex.nearest(p, max_distance=3.0, return_all=False)[1]
        if kind and len(i):
            inside.setdefault(int(i[0]), set()).add(kind)

    blocks = gpd.read_file(CACHE / "BGRI2021_1501.gpkg").to_crs(CRS)
    j = gpd.sjoin(gpd.GeoDataFrame(geometry=pt, crs=CRS), blocks[["BGRI2021", "N_EDIFICIOS_CLASSICOS", "N_EDIFICIOS_1_OU_2_PISOS",
                  "N_EDIFICIOS_3_OU_MAIS_PISOS", "geometry"]], how="left")
    j = j[~j.index.duplicated()]
    lv = list(osm_levels())
    levels = {}
    if lv:
        q = gpd.GeoDataFrame({"n": [v[2] for v in lv]}, geometry=[Point(v[:2]) for v in lv], crs=4326).to_crs(CRS)
        for _, r in gpd.sjoin(q, b[["geometry"]], predicate="within").iterrows():
            levels[int(r["index_right"])] = int(r["n"])

    rows = []
    area = b.area
    for i in range(len(b)):
        tag, kinds = b["building"].iloc[i], inside.get(i, set())
        land = next((u for pre, u in COS_USE if cos[i].startswith(pre)), "unknown")
        ground = None
        if isinstance(tag, str) and tag in TAG_USE:
            use, how = TAG_USE[tag], "tag"
        elif "public" in kinds:
            use, how = "public", "poi"
        elif kinds and land == "homes":
            use, how, ground = "homes", "cos", sorted(kinds)[0]     # shop in a street of homes
        elif kinds:
            use, how = sorted(kinds)[0], "poi"
        elif area[i] < ANNEX_M2:
            use, how = "annex", "size"
        else:
            use, how = land, "cos"
        if use == "homes" and kinds and ground is None:
            ground = sorted(kinds)[0]
        r = j.iloc[i]
        lo, hi = r["N_EDIFICIOS_1_OU_2_PISOS"], r["N_EDIFICIOS_3_OU_MAIS_PISOS"]
        n = lo + hi if lo == lo and hi == hi else 0
        p3 = float(hi / n) if n else None
        fl = levels.get(i)
        cls = (("3+" if fl >= 3 else "1-2") if fl else "unknown" if p3 is None or use not in ("homes", "shops_services")
               else "1-2" if p3 == 0 else "3+" if p3 == 1 else "mixed")
        name = b["name"].iloc[i]
        p = {"src": b["src"].iloc[i], "use": use, "use_src": how, "floors_cls": cls, "area_m2": round(float(area[i]))}
        if ground:
            p["ground"] = ground
        if fl:
            p["floors"] = fl
        if cls == "mixed":
            p["p3"] = round(p3, 2)
        if isinstance(name, str):
            p["name"] = name
        if isinstance(r["BGRI2021"], str):
            p["block"] = r["BGRI2021"]
        rows.append(p)
    g84 = b.geometry.to_crs(4326)
    feats = []
    for p, g in zip(rows, g84):
        if g.geom_type != "Polygon":
            g = max((q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon"), key=lambda q: q.area)
        feats.append({"type": "Feature", "properties": p,
                      "geometry": {"type": "Polygon", "coordinates": [[[round(x, 7), round(y, 7)] for x, y, *_ in g.exterior.coords]]}})
    (IMP / "buildings.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "source": "© OpenStreetMap contributors (ODbL); Microsoft Global ML Building Footprints (ODbL); INE, Censos 2021; DGT, COS 2025",
        "features": feats}, ensure_ascii=False, separators=(",", ":")))
    for k in ("src", "use", "use_src", "floors_cls", "ground"):
        print(k, dict(Counter(str(p.get(k)) for p in rows).most_common()))
    print("other OSM tags:", dict(Counter(t for t in osm["building"] if t not in TAG_USE).most_common(12)))
    # check against the census: blocks where it counts more residential buildings than the map has
    mapped = Counter(p.get("block") for p in rows if p["use"] != "annex")
    old = Counter(p.get("block") for p in rows if p["src"] == "osm")
    inb = blocks[blocks.representative_point().within(box(*_box()))]
    for label, cnt in (("OSM only", old), ("with the gaps filled", mapped)):
        short = [max(0, n - cnt.get(k, 0)) for k, n in zip(inb["BGRI2021"], inb["N_EDIFICIOS_CLASSICOS"])]
        print(f"{label}: census buildings {inb['N_EDIFICIOS_CLASSICOS'].sum():.0f}, not on the map {sum(short):.0f} in {sum(s > 0 for s in short)} blocks")


if __name__ == "__main__":
    main()
