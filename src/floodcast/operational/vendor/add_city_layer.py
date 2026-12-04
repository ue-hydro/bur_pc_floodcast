#!/usr/bin/env python3
# Vendored verbatim from FLUXOS_cpp supporting_scripts/2_Read_Outputs/output_supporting_lib/add_city_layer.py
# (commit c3600c9, real-city layer + ignore_mask). Do not edit here: update FLUXOS and re-copy.
"""Add a "real city" layer to an exported FLUXOS WebGL viewer folder.

Reads the viewer's ``data/metadata.json`` (bounding box, grid size, depth
scale) and its per-frame PNGs, downloads the OpenStreetMap streets and
building footprints of the same area, and writes ``data/city.json``:

  * streets   – named roads (and streams), their geometry on the DEM grid and,
                per simulation frame, how much of the street is under water
                and how deep, plus the time it first floods and its peak;
  * buildings – footprints (triangulated), heights, and the time the water
                first reaches their walls.

The viewer (``fluxos_web/index.html``) picks the file up when
``metadata.json`` carries ``"has_city": true`` (set by this script) and then
draws crisp 3-D buildings, street-name labels that follow the camera, and a
street-by-street flood timeline.

The WebGL export in ``fluxos_viewer.py`` calls ``build_city_layer`` on its
own (opt out with ``--no-city-layer``), so every exported viewer gets the
layer whenever the DEM is georeferenced and OpenStreetMap has data there.
The script can also be run by hand on an already exported folder:

    python add_city_layer.py <web_dir> [--osm-file map.osm]
                             [--depth-threshold 0.10]

Map data © OpenStreetMap contributors (ODbL).
"""
import argparse
import json
import math
import os
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image

try:
    import pyproj
except ImportError:  # pragma: no cover
    pyproj = None

DEFAULT_LEVEL_M = 3.2      # storey height when only building:levels is known
DEFAULT_HEIGHT_M = 7.0     # building with no height information at all
MAX_AREA_KM2 = 400.0       # larger domains: too much map data to be useful
MAX_CELL_FOR_BUILDINGS = 5.0   # m; coarser grids get streets only
ROAD_KINDS = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
    "residential", "living_street", "pedestrian", "service", "road",
    "motorway_link", "trunk_link", "primary_link", "secondary_link",
    "tertiary_link",
}


# ── geometry helpers ────────────────────────────────────────────────────
def _signed_area(ring):
    a = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % len(ring)]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def _point_in_tri(p, a, b, c):
    d1 = (p[0] - b[0]) * (a[1] - b[1]) - (a[0] - b[0]) * (p[1] - b[1])
    d2 = (p[0] - c[0]) * (b[1] - c[1]) - (b[0] - c[0]) * (p[1] - c[1])
    d3 = (p[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (p[1] - a[1])
    neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
    pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
    return not (neg and pos)


def triangulate(ring):
    """Ear-clipping triangulation of a simple polygon → list of index triples."""
    n = len(ring)
    if n < 3:
        return []
    idx = list(range(n))
    if _signed_area(ring) < 0:
        idx.reverse()
    tris, guard = [], 0
    while len(idx) > 3 and guard < 10 * n:
        guard += 1
        clipped = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = ring[i0], ring[i1], ring[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-12:
                continue                      # reflex or degenerate corner
            if any(_point_in_tri(ring[j], a, b, c)
                   for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            clipped = True
            break
        if not clipped:                       # numerically stuck → fan the rest
            break
    for k in range(1, len(idx) - 1):
        tris.append((idx[0], idx[k], idx[k + 1]))
    return tris


def densify(line, step=1.0):
    """Resample a polyline (pixel coords) to points ~``step`` pixels apart."""
    out = []
    for (x0, y0), (x1, y1) in zip(line[:-1], line[1:]):
        d = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(round(d / step)))
        for k in range(n):
            t = k / n
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    if line:
        out.append(line[-1])
    return out


# ── OSM ─────────────────────────────────────────────────────────────────
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)


def fetch_osm(bbox, out_path):
    """Download the OSM XML of the bounding box. Small areas come from the
    main OpenStreetMap API; areas it refuses (too large / too many nodes)
    fall back to Overpass, asking only for what the layer uses."""
    box = (bbox["sw_lat"], bbox["sw_lon"], bbox["ne_lat"], bbox["ne_lon"])
    q = ("[out:xml][timeout:120];("
         'way["highway"]["name"]({0:.6f},{1:.6f},{2:.6f},{3:.6f});'
         'way["waterway"]["name"]({0:.6f},{1:.6f},{2:.6f},{3:.6f});'
         'way["building"]({0:.6f},{1:.6f},{2:.6f},{3:.6f});'
         ");(._;>;);out body;").format(*box)
    attempts = [(
        "https://api.openstreetmap.org/api/0.6/map?bbox="
        f"{box[1]:.6f},{box[0]:.6f},{box[3]:.6f},{box[2]:.6f}", None)]
    attempts += [(u, urllib.parse.urlencode({"data": q}).encode())
                 for u in OVERPASS_URLS]
    last = None
    for url, body in attempts:
        try:
            req = urllib.request.Request(
                url, data=body, headers={"User-Agent": "fluxos-viewer/1.0"})
            with urllib.request.urlopen(req, timeout=180) as r:
                raw = r.read()
            if not raw.lstrip().startswith(b"<?xml") or b"<osm" not in raw[:600]:
                raise ValueError("not an OSM XML answer")
            with open(out_path, "wb") as f:
                f.write(raw)
            return
        except Exception as e:           # try the next server
            last = e
    raise RuntimeError(f"could not download OpenStreetMap data ({last})")


def _parse_height(tags):
    h = tags.get("height") or tags.get("building:height")
    if h:
        try:
            return float(str(h).replace("m", "").replace(",", ".").strip())
        except ValueError:
            pass
    lv = tags.get("building:levels")
    if lv:
        try:
            return max(1.0, float(lv)) * DEFAULT_LEVEL_M
        except ValueError:
            pass
    return None


# ── main ────────────────────────────────────────────────────────────────
def build_city_layer(web_dir, ll_to_xy=None, extent=None, osm_bbox=None,
                     osm_file=None, depth_threshold=0.10, ignore_mask=None):
    """Write ``data/city.json`` for the exported viewer in ``web_dir``.

    ll_to_xy : optional ``(lon, lat) -> (x, y)`` into the DEM's own CRS,
               with ``extent = (x_west, y_south, x_east, y_north)`` of the
               grid. Without them the DEM is assumed to be a WGS84 UTM grid
               whose zone follows from the bounding box in metadata.json.
    osm_bbox : optional lat/lon box to request from OpenStreetMap (defaults
               to the metadata box; pass the box enclosing all four DEM
               corners when the grid is rotated against the meridians).

    ignore_mask : optional boolean array (height, width), rows north-first
               like the frames; True cells never count as flooded. Use it
               for permanent water (river channel, reservoirs) so bridges
               and riverside streets are not "flooded" from the first frame.

    Returns the number of (streets, buildings) written; (0, 0) means OSM has
    nothing in the area and no layer was added.
    """
    data_dir = os.path.join(web_dir, "data")
    meta_path = os.path.join(data_dir, "metadata.json")
    with open(meta_path) as f:
        meta = json.load(f)
    if "bbox" not in meta:
        raise RuntimeError("metadata.json has no bounding box "
                           "(the DEM is not georeferenced)")
    W, H = meta["width"], meta["height"]
    bbox = meta["bbox"]
    thr = depth_threshold

    # lat/lon → DEM pixel: project into the DEM's CRS and map linearly.
    if ll_to_xy is None or extent is None:
        if pyproj is None:
            raise RuntimeError("pyproj is required (pip install pyproj)")
        lon_mid = 0.5 * (bbox["sw_lon"] + bbox["ne_lon"])
        zone = int((lon_mid + 180.0) // 6) + 1
        epsg = (32600 if bbox["sw_lat"] >= 0 else 32700) + zone
        tr = pyproj.Transformer.from_crs(4326, epsg, always_xy=True)
        ll_to_xy = tr.transform
        x0, y0 = ll_to_xy(bbox["sw_lon"], bbox["sw_lat"])
        x1, y1 = ll_to_xy(bbox["ne_lon"], bbox["ne_lat"])
    else:
        x0, y0, x1, y1 = extent

    def to_px(lat, lon):
        x, y = ll_to_xy(lon, lat)
        return ((x - x0) / (x1 - x0) * W - 0.5,
                (y1 - y) / (y1 - y0) * H - 0.5)

    def to_uv(px):
        return [round(px[0] / (W - 1), 5), round(px[1] / (H - 1), 5)]

    # OSM answers in lat/lon: ask for the box that encloses all four corners
    if osm_bbox:
        bbox = osm_bbox
    lat_mid = math.radians(0.5 * (bbox["sw_lat"] + bbox["ne_lat"]))
    area_km2 = (abs(bbox["ne_lat"] - bbox["sw_lat"]) * 111.2
                * abs(bbox["ne_lon"] - bbox["sw_lon"]) * 111.2 * math.cos(lat_mid))
    if area_km2 > MAX_AREA_KM2:
        print(f"  City layer: domain is {area_km2:.0f} km2 "
              f"(> {MAX_AREA_KM2:.0f}) — skipped.")
        return 0, 0
    # footprints are meaningless on a grid much coarser than a house
    with_buildings = meta["cellsize"] <= MAX_CELL_FOR_BUILDINGS

    osm_path = osm_file or os.path.join(data_dir, "city_osm.xml")
    if not osm_file and not os.path.exists(osm_path):
        print("  Downloading OpenStreetMap data...")
        fetch_osm(bbox, osm_path)
    root = ET.parse(osm_path).getroot()
    nodes = {n.get("id"): (float(n.get("lat")), float(n.get("lon")))
             for n in root.findall("node")}

    street_lines = {}      # (name, kind) → list of pixel polylines
    buildings_raw = []
    for w in root.findall("way"):
        tags = {t.get("k"): t.get("v") for t in w.findall("tag")}
        pts = [to_px(*nodes[nd.get("ref")]) for nd in w.findall("nd")
               if nd.get("ref") in nodes]
        if len(pts) < 2:
            continue
        if "building" in tags and len(pts) >= 4 and with_buildings:
            ring = pts[:-1] if pts[0] == pts[-1] else pts
            buildings_raw.append((ring, tags))
        elif tags.get("highway") in ROAD_KINDS and tags.get("name"):
            street_lines.setdefault((tags["name"], "street"), []).append(pts)
        elif tags.get("waterway") and tags.get("name"):
            street_lines.setdefault((tags["name"], "stream"), []).append(pts)

    # ── per-frame depth sampling ────────────────────────────────────────
    hm = np.asarray(Image.open(os.path.join(data_dir, "heightmap.png")))
    valid = hm[..., 2] > 127
    n_t = meta["n_timesteps"]
    times = meta["times"]
    h_max = meta["h_max"]

    def inside(p):
        c, r = int(round(p[0])), int(round(p[1]))
        return 0 <= c < W and 0 <= r < H and valid[r, c]

    if ignore_mask is not None:
        ignore_mask = np.asarray(ignore_mask, dtype=bool)
        if ignore_mask.shape != (H, W):
            raise RuntimeError(f"ignore_mask must have shape ({H}, {W}), "
                               f"got {ignore_mask.shape}")

    streets = []
    for (name, kind), lines in sorted(street_lines.items()):
        pts = [p for ln in lines for p in densify(ln) if inside(p)]
        if len(pts) < 8:
            continue                              # barely touches the domain
        cols = np.array([int(round(p[0])) for p in pts])
        rows = np.array([int(round(p[1])) for p in pts])
        streets.append({"name": name, "kind": kind, "lines": lines,
                        "cols": cols, "rows": rows, "pts": pts})

    buildings = []
    for ring, tags in buildings_raw:
        cx = sum(p[0] for p in ring) / len(ring)
        cy = sum(p[1] for p in ring) / len(ring)
        if not (2 <= cx < W - 2 and 2 <= cy < H - 2):
            continue
        # wall sample points: ring pushed 2 px outwards from the centroid
        wall = []
        for p in densify(ring + [ring[0]], 1.5):
            dx, dy = p[0] - cx, p[1] - cy
            d = math.hypot(dx, dy) or 1.0
            q = (p[0] + 2.0 * dx / d, p[1] + 2.0 * dy / d)
            if inside(q):
                wall.append(q)
        if len(wall) < 4:
            continue
        buildings.append({
            "ring": ring, "tags": tags,
            "cols": np.array([int(round(q[0])) for q in wall]),
            "rows": np.array([int(round(q[1])) for q in wall]),
        })

    for s in streets:
        s["frac"] = np.zeros(n_t)
        s["depth"] = np.zeros(n_t)
        s["pmax"] = np.zeros(len(s["pts"]))
    for b in buildings:
        b["depth"] = np.zeros(n_t)

    print(f"  Sampling {n_t} frames along {len(streets)} streets and "
          f"{len(buildings)} buildings...")
    for fi in range(n_t):
        im = np.asarray(Image.open(
            os.path.join(data_dir, "velocity", f"v_{fi:04d}.png")))
        d = im[..., 2].astype(np.float32) / 255.0 * h_max
        d[im[..., 3] < 128] = 0.0
        if ignore_mask is not None:
            d[ignore_mask] = 0.0
        for s in streets:
            v = d[s["rows"], s["cols"]]
            wet = v >= thr
            s["frac"][fi] = wet.mean()
            s["depth"][fi] = float(np.percentile(v[wet], 90)) if wet.any() else 0.0
            np.maximum(s["pmax"], v, out=s["pmax"])
        for b in buildings:
            v = d[b["rows"], b["cols"]]
            # water must touch a real stretch of wall, not a single cell
            b["depth"][fi] = float(np.percentile(v, 80))

    def first_time(mask):
        i = np.flatnonzero(mask)
        return (int(i[0]), int(i[-1])) if len(i) else (None, None)

    out_streets = []
    for s in streets:
        n_pts = len(s["pts"])
        # flooded = at least 10 m or 10 % of the street under water
        # (in metres, so the rule is the same on a 1 m and on a 20 m grid)
        len_m = n_pts * meta["cellsize"]
        flooded = s["frac"] * len_m >= min(10.0, 0.10 * len_m)
        f0, f1 = first_time(flooded)
        ip = int(np.argmax(s["depth"]))
        iw = int(np.argmax(s["pmax"]))
        out_streets.append({
            "name": s["name"], "kind": s["kind"],
            "length_m": round(n_pts * meta["cellsize"], 0),
            "lines": [[to_uv(p) for p in ln] for ln in s["lines"]],
            "worst_uv": to_uv(s["pts"][iw]),
            "first_frame": f0, "last_frame": f1,
            "flooded_frames": int(flooded.sum()),
            "peak_frame": ip if s["depth"][ip] > 0 else None,
            "peak_depth": round(float(s["depth"][ip]), 2),
            "max_frac": round(float(s["frac"].max()), 3),
            # per-frame series, compact: % of length wet, depth in cm
            "frac_pct": [int(round(x * 100)) for x in s["frac"]],
            "depth_cm": [int(round(x * 100)) for x in s["depth"]],
        })

    out_buildings = []
    for b in buildings:
        f0, _ = first_time(b["depth"] >= thr)
        hgt = _parse_height(b["tags"])
        ring_uv = [to_uv(p) for p in b["ring"]]
        out_buildings.append({
            "name": b["tags"].get("name"),
            "ring": ring_uv,
            "tris": [list(t) for t in triangulate(b["ring"])],
            "height_m": round(hgt, 1) if hgt else None,
            "first_frame": f0,
            "peak_depth": round(float(b["depth"].max()), 2),
        })

    if not out_streets and not out_buildings:
        print("  City layer: OpenStreetMap has no named streets or buildings "
              "in this area — skipped.")
        return 0, 0

    city = {
        "source": "© OpenStreetMap contributors (ODbL)",
        "depth_threshold": thr,
        "default_height_m": DEFAULT_HEIGHT_M,
        "times": times,
        "streets": out_streets,
        "buildings": out_buildings,
    }
    out_path = os.path.join(data_dir, "city.json")
    with open(out_path, "w") as f:
        json.dump(city, f, separators=(",", ":"))
    meta["has_city"] = True
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)

    n_fl = sum(1 for s in out_streets
               if s["kind"] == "street" and s["first_frame"] is not None)
    n_st = sum(1 for s in out_streets if s["kind"] == "street")
    n_bf = sum(1 for b in out_buildings if b["first_frame"] is not None)
    print(f"  city.json: {os.path.getsize(out_path) / 1024:.0f} KB — "
          f"{n_fl}/{n_st} streets flooded, "
          f"{n_bf}/{len(out_buildings)} buildings reached by water")
    return len(out_streets), len(out_buildings)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("web_dir", help="exported viewer folder (contains data/)")
    ap.add_argument("--osm-file", help="use this .osm XML instead of downloading")
    ap.add_argument("--depth-threshold", type=float, default=0.10,
                    help="water depth (m) that counts as flooded [0.10]")
    args = ap.parse_args()
    try:
        build_city_layer(args.web_dir, osm_file=args.osm_file,
                         depth_threshold=args.depth_threshold)
    except RuntimeError as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
