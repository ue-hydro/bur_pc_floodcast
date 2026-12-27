"""Exposure / impact summary of a FLUXOS scenario on OpenStreetMap features.

Inputs: the per-cell rasters written by the hydraulics post-processing (max depth, first-flooding
time, ARR hazard class) and the OSM extract stored with the domain (``impact/osm_*.geojson``).
Outputs counts and named lists that a civil-protection officer can act on: flooded buildings,
flooded / impassable road length, roads cut (with first flooding time) and key facilities affected,
and the flooded hectares per land-use class (COS 2025, when the domain has the land-use grid).
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

FLOODED_M = 0.10      # building/road considered flooded
MAX_ROADS, MAX_FACILITIES = 60, 80   # longest lists stored per scenario
IMPASSABLE_M = 0.30   # roads unsafe for ordinary vehicles (ARR H2 limit is 0.3 m for small cars)
DEEP_M = 0.50


RIVER_MARGIN_M = 20.0    # bank strip next to the carved channel counted as river (one 20 m cell)


def permanent_water(domain_root: Path, margin_cells: int | None = None,
                    fluxos_dir: str = "fluxos") -> np.ndarray | None:
    """Cells that are river at any flow (rows south-first, like the result rasters): the Sado channel
    carved into ``<fluxos_dir>/dem_channel.asc``, plus a bank margin (``margin_cells``; default
    RIVER_MARGIN_M worth of cells at the grid's cell size).

    Water there is the river itself, not flooding: it is shown on the depth maps but left out of the
    flooded area, arrival/duration/hazard classes and the impact counts (otherwise a riverside street
    sampled on a 20 m grid "floods" at any flow). The channel comes from ``channel_mask.asc`` when the
    builder wrote one (1 = river), else from where the carved terrain sits below the original.
    None when the domain has no carved channel."""
    fl = Path(domain_root) / fluxos_dir
    src, burnt, mfile = fl / "dem.asc", fl / "dem_channel.asc", fl / "channel_mask.asc"
    ref = mfile if mfile.is_file() else burnt
    if not ref.is_file() or (ref is burnt and not src.is_file()):
        return None
    if margin_cells is None:
        try:
            cs = float(next(ln.split()[1] for ln in ref.read_text().splitlines()[:6]
                            if ln.lower().startswith("cellsize")))
        except (StopIteration, ValueError, IndexError):
            cs = RIVER_MARGIN_M
        margin_cells = max(0, int(round(RIVER_MARGIN_M / cs)))
    key = (str(ref), ref.stat().st_mtime, margin_cells)
    if key in _PW_CACHE:
        return _PW_CACHE[key]
    if ref is mfile:
        river = np.flipud(np.loadtxt(mfile, skiprows=6) > 0.5)
    else:
        a = np.loadtxt(src, skiprows=6)
        b = np.loadtxt(burnt, skiprows=6)
        if a.shape != b.shape:
            return None
        diff = b - a
        river = np.flipud(diff < np.median(diff) - 0.05)   # carved cells sit below the datum-shifted terrain
    if margin_cells > 0:
        from scipy.ndimage import binary_dilation

        river = binary_dilation(river, iterations=margin_cells)
    _PW_CACHE[key] = river
    return river


_PW_CACHE: dict = {}


def _sampler(info: dict, crs: str):
    from pyproj import Transformer

    tf = Transformer.from_crs(4326, crs, always_xy=True)
    xll, yll, cs = float(info["xllcorner"]), float(info["yllcorner"]), float(info["cellsize"])
    nx, ny = int(info["ncols"]), int(info["nrows"])

    def cells(lon, lat):
        x, y = tf.transform(np.asarray(lon, float), np.asarray(lat, float))
        ix = np.floor((np.asarray(x) - xll) / cs).astype(int)
        iy = np.floor((np.asarray(y) - yll) / cs).astype(int)   # row 0 = south (as in the rasters)
        ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        return np.clip(iy, 0, ny - 1), np.clip(ix, 0, nx - 1), ok
    return cells, tf, cs


def building_features(domain_root: Path) -> list[dict]:
    """buildings.geojson (OSM with its gaps filled, use and floors: build_buildings.py), else plain OSM."""
    imp = Path(domain_root) / "impact"
    f = imp / "buildings.geojson"
    f = f if f.is_file() else imp / "osm_buildings.geojson"
    return json.loads(f.read_text())["features"] if f.is_file() else []


def _outline(f: dict) -> tuple[np.ndarray, np.ndarray]:
    """Points of a building where the depth is sampled: vertices + centre."""
    g = f["geometry"]
    pts = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"]
    return (np.array([p[0] for p in pts] + [np.mean([p[0] for p in pts])]),
            np.array([p[1] for p in pts] + [np.mean([p[1] for p in pts])]))


def _building_at(lon: float, lat: float, outlines: list[tuple[np.ndarray, np.ndarray]]):
    """Sample points of the building a map point stands in (None if it stands in none)."""
    for x, y in outlines:
        if not (x.min() <= lon <= x.max() and y.min() <= lat <= y.max()):
            continue
        a, b, c, d = x[:-2], y[:-2], x[1:-1], y[1:-1]     # edges (the last point is the centre)
        cross = (b > lat) != (d > lat)
        if np.count_nonzero(lon < (c - a)[cross] * (lat - b[cross]) / (d - b)[cross] + a[cross]) % 2:
            return x, y
    return None


OUTLINES = "buildings.json"            # geometry/: outlines for the flood map (once per site)
BUILDING_FRAMES = "building_frames.json"   # one per scenario: depth class of every building with water
BUILDING_CLASSES_M = (FLOODED_M, DEEP_M, 1.0)   # class 1, 2, 3 (0 = no water)


def _outline_version(feats: list[dict]) -> str:
    return hashlib.sha1(json.dumps([f["geometry"] for f in feats]).encode()).hexdigest()[:10]


def export_outlines(domain_root: Path, dest: Path) -> Path | None:
    """Light copy of the building outlines for the map: [use, [lat, lon, lat, lon, ...]] in file order."""
    feats = building_features(domain_root)
    if not feats:
        return None
    rows = [[f["properties"].get("use") or "unknown",
             [round(float(v), 6) for p in (f["geometry"]["coordinates"][0] if f["geometry"]["type"] == "Polygon" else [])
              for v in (p[1], p[0])]] for f in feats]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"v": _outline_version(feats), "b": rows}, separators=(",", ":")))
    return dest


class BuildingFrames:
    """Depth class of every building at every map frame, sampled like the building counts of ``compute``.

    ``add`` each frame's depth (rows south-first, river cells 0), then ``write``: {"v": version of the
    outlines, "t": [s from start], "b": {building index: [class at the maximum, "0012..." per frame]}},
    only for buildings that get water."""

    def __init__(self, domain_root: Path, info: dict, crs: str) -> None:
        feats = building_features(domain_root)
        self.version = _outline_version(feats) if feats else ""
        pts = [_outline(f) for f in feats]
        self.n, self.t, self.frames = len(feats), [], []
        if feats:
            cells, _, _ = _sampler(info, crs)
            iy, ix, ok = cells(np.concatenate([p[0] for p in pts]), np.concatenate([p[1] for p in pts]))
            own = np.repeat(np.arange(self.n), [len(p[0]) for p in pts])
            self.iy, self.ix, self.own = iy[ok], ix[ok], own[ok]

    def classes(self, depth: np.ndarray) -> np.ndarray:
        d = np.zeros(self.n)
        np.maximum.at(d, self.own, depth[self.iy, self.ix])
        return np.digitize(d, BUILDING_CLASSES_M)

    def add(self, t_s: int, depth: np.ndarray) -> None:
        if self.n:
            self.t.append(int(t_s))
            self.frames.append(self.classes(depth))

    def write(self, path: Path, max_depth: np.ndarray) -> bool:
        if not self.n or not self.t:
            return False
        top, fr = self.classes(max_depth), np.stack(self.frames)
        path.write_text(json.dumps({"v": self.version, "t": self.t, "b": {
            int(i): [int(top[i]), "".join(map(str, fr[:, i]))] for i in np.flatnonzero(top)}}, separators=(",", ":")))
        return True


def _layer(imp: Path, osm: str, added: str) -> list[dict]:
    """An OSM extract plus what it lacked (build_infrastructure.py; optional)."""
    return [f for n in (osm, added) if (imp / f"{n}.geojson").is_file()
            for f in json.loads((imp / f"{n}.geojson").read_text())["features"]]


def _densify(coords, tf, step_m: float):
    """Points every ~step_m along a lon/lat line (returns lon, lat arrays and segment length m)."""
    lon = np.array([c[0] for c in coords], float)
    lat = np.array([c[1] for c in coords], float)
    x, y = tf.transform(lon, lat)
    out_lon, out_lat, length = [lon[0]], [lat[0]], 0.0
    for i in range(1, len(lon)):
        seg = float(np.hypot(x[i] - x[i - 1], y[i] - y[i - 1]))
        length += seg
        n = max(1, int(seg // step_m))
        for k in range(1, n + 1):
            f = k / n
            out_lon.append(lon[i - 1] + f * (lon[i] - lon[i - 1]))
            out_lat.append(lat[i - 1] + f * (lat[i] - lat[i - 1]))
    return np.array(out_lon), np.array(out_lat), length


# COS 2025 level-4 codes -> rows of the page (first matching prefix wins). Rice is on its own: the
# paddies are flooded on purpose for much of the year, so water there is not damage by itself.
LANDUSE_GROUPS = (
    ("rice", ("2.1.1.2",)),
    ("crops", ("2.",)),
    ("pasture", ("3.",)),
    ("farm_buildings", ("1.2.3.",)),
    ("urban", ("1.1.", "1.2.", "1.3.", "1.8.")),
    ("infrastructure", ("1.",)),
    ("agroforestry", ("4.",)),
    ("forest", ("5.", "6.", "7.")),
    ("wetland", ("8.", "9.")),
)


def landuse_group(code: str) -> str | None:
    return next((g for g, pre in LANDUSE_GROUPS if code.startswith(pre)), None)


def landuse(depth: np.ndarray, river: np.ndarray | None, domain_root: Path, fluxos_dir: str) -> dict | None:
    """Flooded hectares per land-use class (``impact/landuse_<grid>.npz``, build_landuse.py). The
    river and its bank margin count neither as flooded nor as area of a class. None when the domain
    has no land-use file for this grid."""
    path = Path(domain_root) / "impact" / f"landuse_{fluxos_dir}.npz"
    if not path.is_file():
        return None
    with np.load(path) as z:
        code, classes, cs, source = z["code"], z["classes"], float(z["cellsize"]), str(z["source"])
    if code.shape != depth.shape:
        raise ValueError(f"{path.name} is {code.shape}, the flood map is {depth.shape}: rebuild it with build_landuse.py")
    ha = cs * cs / 1e4
    land = np.ones(code.shape, bool) if river is None or river.shape != code.shape else ~river

    def count(mask):
        return np.bincount(code[mask & land], minlength=len(classes) + 1) * ha
    area, wet, deep = count(np.ones_like(land)), count(depth >= FLOODED_M), count(depth >= DEEP_M)
    groups = []
    for key, _ in LANDUSE_GROUPS:
        idx = [i for i, (c, _n) in enumerate(classes, 1) if landuse_group(str(c)) == key]
        if not idx or area[idx].sum() <= 0:
            continue
        groups.append({
            "group": key, "area_ha": round(float(area[idx].sum()), 1),
            "flooded_ha": round(float(wet[idx].sum()), 2), "deep_ha": round(float(deep[idx].sum()), 2),
            "classes": [{"code": str(classes[i - 1][0]), "name": str(classes[i - 1][1]),
                         "flooded_ha": round(float(wet[i]), 2), "deep_ha": round(float(deep[i]), 2)}
                        for i in sorted(idx, key=lambda i: -wet[i]) if wet[i] > 0]})
    return {"flooded_ha": round(float(wet.sum()), 2), "area_ha": round(float(area.sum()), 1),
            "unclassified_ha": round(float(wet[0]), 2), "box_km": round(code.shape[1] * cs / 1000), "groups": groups, "source": source}


def compute(scn_dir: Path, domain_root: Path, info: dict, crs: str, sim_start: datetime,
            fluxos_dir: str = "fluxos") -> dict | None:
    imp = domain_root / "impact"
    if not (imp / "osm_buildings.geojson").is_file() or not (scn_dir / "max_depth.npy").is_file():
        return None
    depth = np.load(scn_dir / "max_depth.npy")
    river = permanent_water(domain_root, fluxos_dir=fluxos_dir)
    if river is not None and river.shape == depth.shape:
        depth = np.where(river, 0.0, depth)   # the river itself is not flooding a street or a building

    def opt(name):
        return np.load(scn_dir / name) if (scn_dir / name).is_file() else None
    arrival, hazard, peak, dry = opt("arrival_h.npy"), opt("hazard.npy"), opt("peak_h.npy"), opt("dry_h.npy")
    cells, tf, cs = _sampler(info, crs)

    def when(h):
        return None if h is None or not np.isfinite(h) else (sim_start + timedelta(hours=float(h))).isoformat()

    def timing(iy, ix, lon, lat, wet_mask):
        """Location (worst sampled point) and timing of the water at one feature: first wet, peak
        at the deepest point, dry again (all wet points dry; None + still_wet if not by the end)."""
        d = depth[iy, ix]
        k = int(np.argmax(d))
        out = {"lon": round(float(lon[k]), 6), "lat": round(float(lat[k]), 6)}
        w = wet_mask if wet_mask.any() else (d >= FLOODED_M)
        if arrival is not None and w.any():
            a = arrival[iy, ix][w]
            out["wet_from_utc"] = when(float(np.nanmin(a)) if np.isfinite(a).any() else None)
        if peak is not None:
            out["peak_utc"] = when(float(peak[iy[k], ix[k]]))
        if dry is not None and w.any():
            dd = dry[iy, ix][w]
            if np.isnan(dd).any():
                out["dry_utc"], out["still_wet"] = None, True
            else:
                out["dry_utc"], out["still_wet"] = when(float(dd.max())), False
        return out

    # buildings: a building is flooded if any sampled point (vertices + centre) is wet
    # buildings.geojson = OSM with its gaps filled, plus use and floors (build_buildings.py)
    b_flooded = b_deep = 0
    named = []
    b_file = imp / "buildings.geojson"
    by_use: dict[str, dict] = {}
    for f in building_features(domain_root):
        lon, lat = _outline(f)
        iy, ix, ok = cells(lon, lat)
        if not ok.any():
            continue
        d = float(depth[iy[ok], ix[ok]].max())
        if d >= FLOODED_M:
            b_flooded += 1
            b_deep += d >= DEEP_M
            pr = f["properties"]
            if pr.get("use"):
                u = by_use.setdefault(pr["use"], {"flooded": 0, "deep": 0, "shop_below": 0, "floors": {}})
                u["flooded"] += 1
                u["deep"] += int(d >= DEEP_M)
                u["shop_below"] += int(bool(pr.get("ground")))
                u["floors"][pr["floors_cls"]] = u["floors"].get(pr["floors_cls"], 0) + 1
            nm = f["properties"].get("name")
            if nm:
                named.append({"name": nm, "max_depth_m": round(d, 2),
                              **timing(iy[ok], ix[ok], lon[ok], lat[ok], depth[iy[ok], ix[ok]] >= FLOODED_M)})

    # roads: length flooded / impassable, and the roads cut with their first flooding time
    # farm and forest tracks are counted apart and never listed (they follow the rice fields)
    flooded_km = impass_km = track_km = 0.0
    cut: dict[str, dict] = {}
    for f in _layer(imp, "osm_roads", "roads_added"):
        if f["geometry"]["type"] != "LineString":
            continue
        if f["properties"].get("bridge") not in (None, "no") or f["properties"].get("tunnel") not in (None, "no"):
            continue  # bridges/viaducts sit above the water surface (the terrain model cannot see them)
        lon, lat, length = _densify(f["geometry"]["coordinates"], tf, cs / 2)
        iy, ix, ok = cells(lon, lat)
        if not ok.any():
            continue
        d = depth[iy[ok], ix[ok]]
        frac_w, frac_i = float((d >= FLOODED_M).mean()), float((d >= IMPASSABLE_M).mean())
        length *= float(ok.mean())   # only the part inside the model area
        p = f["properties"]
        if p.get("highway") == "track":
            track_km += length * frac_w / 1000
            continue
        if p.get("area") != "yes":   # the outline of a square is not a road length
            flooded_km += length * frac_w / 1000
            impass_km += length * frac_i / 1000
        label = p.get("ref") or p.get("name")
        if label and frac_i > 0 and (p.get("highway") in {"motorway", "trunk", "primary", "secondary", "tertiary"}
                                     or p.get("railway") or p.get("name")):
            wet = d >= IMPASSABLE_M
            first = None
            if arrival is not None and wet.any():
                a = arrival[iy[ok], ix[ok]][wet]
                first = float(np.nanmin(a)) if np.isfinite(a).any() else None
            cur = cut.get(label)
            entry = {"road": label, "kind": p.get("highway") or p.get("railway"), "max_depth_m": round(float(d.max()), 2),
                     "first_utc": when(first), **timing(iy[ok], ix[ok], lon[ok], lat[ok], wet)}
            if cur is None or (entry["first_utc"] or "9") < (cur["first_utc"] or "9"):
                cut[label] = entry

    # key facilities
    pois = []
    outlines = [_outline(f) for f in building_features(domain_root) if f["geometry"]["type"] == "Polygon"]
    for f in _layer(imp, "osm_pois", "facilities_added"):
        g = f["geometry"]
        pts = [g["coordinates"]] if g["type"] == "Point" else (g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"])
        plon, plat = np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)
        if g["type"] == "Point" and (b := _building_at(plon[0], plat[0], outlines)):
            plon, plat = np.append(b[0], plon), np.append(b[1], plat)   # as the building counts: any corner wet
        iy, ix, ok = cells(plon, plat)
        if not ok.any():
            continue
        d = float(depth[iy[ok], ix[ok]].max())
        if d < FLOODED_M:
            continue
        a = arrival[iy[ok], ix[ok]] if arrival is not None else None
        hz = int(hazard[iy[ok], ix[ok]].max()) if hazard is not None else None
        pr = f["properties"]
        kind = pr.get("amenity") or pr.get("tourism") or pr.get("man_made") or pr.get("power")
        pois.append({"name": pr.get("name") or kind, "type": kind,
                     "max_depth_m": round(d, 2), "hazard": f"H{hz}" if hz else None,
                     "first_utc": when(float(np.nanmin(a)) if a is not None and np.isfinite(a).any() else None),
                     **timing(iy[ok], ix[ok], plon[ok], plat[ok], depth[iy[ok], ix[ok]] >= FLOODED_M)})
    pois.sort(key=lambda r: (r["first_utc"] or "9", -r["max_depth_m"]))
    try:
        land = landuse(depth, river, domain_root, fluxos_dir)
    except Exception as exc:  # noqa: BLE001  (the building and road counts must not be lost with it)
        log.warning("land-use areas not produced: %s", exc)
        land = None
    return {
        "landuse": land,
        "buildings_by_use": by_use if b_file.is_file() else None,
        "buildings_flooded": int(b_flooded), "buildings_deep": int(b_deep),
        "named_buildings": sorted(named, key=lambda r: -r["max_depth_m"])[:15],
        "roads_flooded_km": round(flooded_km, 2), "roads_impassable_km": round(impass_km, 2),
        "tracks_flooded_km": round(track_km, 2) if (imp / "roads_added.geojson").is_file() else None,
        "roads_cut": sorted(cut.values(), key=lambda r: r["first_utc"] or "9")[:MAX_ROADS],
        "facilities": pois[:MAX_FACILITIES],
        "thresholds_m": {"flooded": FLOODED_M, "impassable": IMPASSABLE_M, "deep": DEEP_M},
        "has_timing": peak is not None and dry is not None,
        "source": "© OpenStreetMap contributors (ODbL)" + (
            "; buildings also Microsoft Global ML Building Footprints (ODbL), INE Censos 2021, DGT COS 2025" if b_file.is_file() else "") + (
            "; transformer stations E-REDES (CC BY 4.0)" if (imp / "facilities_added.geojson").is_file() else ""),
    }
