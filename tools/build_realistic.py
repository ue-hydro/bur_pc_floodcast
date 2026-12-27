"""Scene files for the 3-D viewer's "Realistic view" (drawn buildings and trees), built once per domain.

    python tools/build_realistic.py DOMAIN_DIR VIEWER_DATA_DIR OUT_DIR [--dsm DSM.tif]

DOMAIN_DIR       domain folder with fluxos_2m/dem_channel.asc (the grid of the viewer's heightmap)
VIEWER_DATA_DIR  any exported viewer's data/ folder: city.json (OpenStreetMap buildings) and satellite.jpg
OUT_DIR          written: buildings.bin.gz, trees.bin.gz, meta.json; and OUT_DIR/../index.json lists every scene
                 folder next to it (e.g. realistic/2m, realistic/20m). On the server: <operational>/realistic/;
                 the site copies it to <site>/realistic/ and the viewer loads it when the switch is turned on.
--grid, --dem    the viewer's grid folder and DEM (default fluxos_2m/dem_channel.asc; 20 m backup: fluxos/dem_banks.asc)
--sat-grid, --sat-data  take trees and roof colours from another grid's sharper satellite picture (e.g. fluxos_2m)
--dsm            optional LiDAR surface model (MDS) on the same 2 m grid as dem_channel.asc (ESRI ASCII or a
                 GeoTIFF read with rasterio). Building height = median(surface - terrain) inside the footprint.
                 Without it the heights are estimated (OpenStreetMap height where recorded, else 4-10 m).

Frame: metres from the centre of the grid, X east, Z south, Y = the heightmap's elevation (datum of the DEM,
the same numbers the viewer decodes). Adapted from the ue-hydro website's flood-card scene (build.py).

buildings.bin: float32 x 12 per vertex = position(3) normal(3) uv(2) material(1) tint(3)
  material 0 wall: uv = (0..1 along the wall, metres above the building's ground), tint = (bays [+0.5 flat roof],
             random 0..1, height_dm * 1000 + wall length m)
  material 1 tiled roof / 1.5 flat roof: uv = (metres along the nearest edge, metres in from it), tint = colour
  material 2 eave board: tint = colour
trees.bin: float32 x 4 per tree = x, ground y, z, crown radius (m)
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter, map_coordinates, maximum_filter
from scipy.spatial import Delaunay
from shapely import contains_xy, distance, points
from shapely.geometry import LineString, Point, Polygon
from shapely.strtree import STRtree

import realistic_bridges as RB  # noqa: E402  (tools/, next to this script)
import realistic_landmarks as RL  # noqa: E402
import realistic_roads as RR  # noqa: E402
import realistic_shops as RS  # noqa: E402
import realistic_ortho as RO  # noqa: E402
import realistic_reeds as REEDS  # noqa: E402

Image.MAX_IMAGE_PIXELS = None


def write_gz(path: Path, data: bytes) -> None:
    """gzip-compressed (the viewer unpacks it with DecompressionStream): ~8x smaller to download."""
    import gzip
    path.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))


def read_grid(path: Path) -> np.ndarray:
    if path.suffix.lower() in (".asc", ".txt"):
        return np.loadtxt(path, skiprows=6).astype(np.float32)
    import rasterio
    with rasterio.open(path) as r:
        return r.read(1).astype(np.float32)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("domain", type=Path)
    ap.add_argument("viewer_data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--dsm", type=Path)
    ap.add_argument("--grid", default="fluxos_2m", help="grid folder of the viewer (fluxos_2m, or fluxos for the 20 m backup)")
    ap.add_argument("--dem", default="dem_channel.asc", help="DEM of that grid used by the viewer (dem_banks.asc for 20 m)")
    ap.add_argument("--sat-grid", help="take tree positions and roof colours from another grid's sharper satellite picture")
    ap.add_argument("--sat-data", type=Path, help="viewer data/ folder of --sat-grid (satellite.jpg)")
    ap.add_argument("--ortho-box", default=None,
                    help="x0,z0,x1,z1 (viewer metres): DGT 25 cm aerial photograph of the town for ground, streets and roofs "
                         "(default on the 2 m grid: the old town and the riverside)")
    a = ap.parse_args()
    t00 = time.time()
    rng = np.random.default_rng(7)
    dem = read_grid(a.domain / a.grid / a.dem)
    n_rows, n_cols = dem.shape
    info = json.loads((a.domain / a.grid / "dem_info.json").read_text())
    cs = float(info["cellsize"])
    SX, SZ = n_cols * cs, n_rows * cs          # metres spanned by u and v (0..1)
    dsm = read_grid(a.dsm) if a.dsm else None
    if dsm is not None and dsm.shape != dem.shape:
        raise SystemExit(f"surface model {dsm.shape} is not on the terrain grid {dem.shape}")

    def L(u, v):
        return (u - .5) * SX, (v - .5) * SZ

    def grid_ij(x, z):
        return (np.asarray(z) / SZ + .5) * n_rows - .5, (np.asarray(x) / SX + .5) * n_cols - .5

    def ground(x, z):
        i, j = grid_ij(x, z)
        return map_coordinates(dem, [i, j], order=1, mode="nearest")

    city = json.loads((a.viewer_data / "city.json").read_text())
    # satellite picture for roof colours and trees: this grid's, or a sharper one of another grid (both UTM)
    sgrid = a.sat_grid or a.grid
    sinfo = json.loads((a.domain / sgrid / "dem_info.json").read_text())
    sat = Image.open((a.sat_data if a.sat_grid else a.viewer_data) / "satellite.jpg").convert("RGB")
    SAT = np.asarray(sat).astype(np.float32) / 255
    SXs, SZs = sinfo["ncols"] * float(sinfo["cellsize"]), sinfo["nrows"] * float(sinfo["cellsize"])
    sres = SXs / SAT.shape[1]                   # metres per satellite pixel
    # target frame = satellite frame + (dx, dz)   (x east, z south, from each grid's centre)
    dx = (sinfo["xllcorner"] + SXs / 2) - (info["xllcorner"] + SX / 2)
    dz = (info["yllcorner"] + SZ / 2) - (sinfo["yllcorner"] + SZs / 2)

    def colour(x, z):
        xs, zs = np.asarray(x) - dx, np.asarray(z) - dz
        r = np.clip(((zs / SZs + .5) * SAT.shape[0]).astype(int), 0, SAT.shape[0] - 1)
        c = np.clip(((xs / SXs + .5) * SAT.shape[1]).astype(int), 0, SAT.shape[1] - 1)
        return SAT[r, c]

    # ---- bridges (DOMAIN/bridges.json, UTM + metres above sea level; tools/realistic_bridges.py)
    off = float(info.get("datum_offset_m", 0.0))

    def utm2(xy):
        xy = np.asarray(xy, float).reshape(-1, 2)
        return np.column_stack([xy[:, 0] - info["xllcorner"] - SX / 2, info["yllcorner"] + SZ / 2 - xy[:, 1]])

    bctx = RB.Ctx(utm2, ground, off)
    bspec = json.loads((a.domain / "bridges.json").read_text())["bridges"] if (a.domain / "bridges.json").is_file() else []
    bridge_lines = [LineString(RB.axis_points(bctx, bs)) for bs in bspec]
    lspec, opolys, otags, owalls = RL.load(a.domain, utm2)   # landmarks: churches, clock tower, castle walls

    # ---- footprints
    B, rec = [], {}
    for b in city["buildings"]:
        r = np.array(b.get("ring") or [])
        if len(r) < 3:
            continue
        p = Polygon([L(*q) for q in r]).buffer(0)
        if p.geom_type == "MultiPolygon":
            p = max(p.geoms, key=lambda g: g.area)
        if p.is_empty or p.area < 14 or p.area > 6000:
            continue
        if any(p.buffer(-.3).intersects(bl) and p.intersection(bl.buffer(4)).area > .5 * p.area for bl in bridge_lines):
            continue                            # OpenStreetMap maps the footbridge as a "building": drawn below instead
        B.append(p.simplify(.25))
        if b.get("height_m"):
            rec[len(B) - 1] = float(b["height_m"])
    # buildings missing from OpenStreetMap: the Microsoft outlines checked on the DGT photo for the impacts table
    # (DOMAIN/impact/buildings.geojson, src "ms", made by build_buildings.py); without them the photo's roofs lie flat
    # on the ground where a house should stand
    n_ms = 0
    bj = a.domain / "impact" / "buildings.geojson"
    if bj.is_file():
        from pyproj import Transformer
        to_utm = Transformer.from_crs(4326, int(info.get("epsg", 32629)), always_xy=True)
        osm_tree = STRtree(B) if B else None
        for f in json.loads(bj.read_text())["features"]:
            if (f.get("properties") or {}).get("src") != "ms" or (f.get("geometry") or {}).get("type") != "Polygon":
                continue
            ring = np.asarray(f["geometry"]["coordinates"][0], float)
            ex, ny = to_utm.transform(ring[:, 0], ring[:, 1])
            p = Polygon(utm2(np.column_stack([ex, ny]))).buffer(0)
            if p.geom_type == "MultiPolygon":
                p = max(p.geoms, key=lambda g: g.area)
            if p.is_empty or p.area < 14 or p.area > 6000:
                continue
            if abs(p.centroid.x) > SX / 2 - 5 or abs(p.centroid.y) > SZ / 2 - 5:
                continue
            if osm_tree is not None and any(B[i].intersection(p).area > .2 * p.area for i in osm_tree.query(p)):
                continue
            if any(p.buffer(-.3).intersects(bl) for bl in bridge_lines):
                continue
            B.append(p.simplify(.25)); n_ms += 1
    tree = STRtree(B)
    V: list[np.ndarray] = []
    VD: list[np.ndarray] = []                   # small details (chimneys, eaves, streets, merlons, railings): drawn near only
    DET = RB.DETAIL

    def tri(P, n, uv, mat, tint):
        P = np.asarray(P, np.float32)
        (VD if DET["on"] else V).append(np.column_stack([P, np.broadcast_to(n, (len(P), 3)), uv, np.full(len(P), mat),
                                  np.broadcast_to(tint, (len(P), 3))]).astype(np.float32))

    M = RB.Mesher(tri)
    BT = RL.match(B, opolys, otags)             # OpenStreetMap tags under each footprint
    rng2 = np.random.default_rng(11)            # chimneys (kept apart from the heights' random stream)
    churches, clock_towers, n_chim = [], [], 0
    tops = {}                                   # roof-foot height of each building (shopfronts, lanterns)
    big_box = set()                             # supermarkets (OpenStreetMap): plain walls, no house windows
    if (a.domain / "osm_pois.json").is_file():
        for pp in json.loads((a.domain / "osm_pois.json").read_text())["pois"]:
            if pp["tags"].get("shop") == "supermarket":
                q2 = Point(*utm2([pp["utm"]])[0])
                big_box.update(i for i in tree.query(q2.buffer(3)) if B[i].distance(q2) < 3)
    n_dsm = n_rec = n_est = 0
    for bi, p in enumerate(B):
        tws = RL.tower_spec(lspec, BT[bi])
        if tws:                                 # the clock tower is drawn whole by realistic_landmarks
            clock_towers.append((p, tws))
            continue
        chs = RL.church_spec(lspec, BT[bi])
        e = np.array(p.exterior.coords)[:-1]
        if not Polygon(e).exterior.is_ccw:
            e = e[::-1]
        g = float(ground(e[:, 0], e[:, 1]).min())
        gt = float(np.median(ground(e[:, 0], e[:, 1])))
        H = None
        if dsm is not None:                     # LiDAR: surface minus terrain inside the footprint
            x0, z0, x1, z1 = p.bounds
            X, Z = np.meshgrid(np.arange(x0 + 1, x1, 1.0), np.arange(z0 + 1, z1, 1.0))
            X, Z = X.ravel(), Z.ravel()
            ok = contains_xy(p.buffer(-.8), X, Z)
            if ok.sum() >= 4:
                i, j = grid_ij(X[ok], Z[ok])
                d = map_coordinates(dsm, [i, j], order=0, mode="nearest") - map_coordinates(dem, [i, j], order=1, mode="nearest")
                d = d[np.isfinite(d) & (d > 1.5) & (d < 60)]
                if len(d) >= 4:
                    H = float(np.percentile(d, 75)); n_dsm += 1
        if H is None and bi in rec:
            H = rec[bi]; n_rec += 1
        if H is None:
            H = [4.2, 6.6, 6.9, 9.4][min(3, int(rng.random() * 3.4 + (p.area > 220) * .8))] + rng.random() * .7
            n_est += 1
        flat = p.area > 900                     # large footprints: flat roofs (sheds, schools, halls)
        hs = rng.random()
        if chs:                                 # church: white nave of its own height, gabled roof, few windows
            H, flat, hs = chs["nave_m"], False, .04
        top = gt + H
        tops[bi] = top
        if chs:
            churches.append((p, top, chs))
        for q in range(len(e)):                 # walls
            a0, b0 = e[q], e[(q + 1) % len(e)]
            ln = float(np.hypot(*(b0 - a0)))
            if ln < .15:
                continue
            n = np.array([(b0 - a0)[1], -(b0 - a0)[0]]) / ln
            mid = (a0 + b0) / 2 + n * .7
            party = any(i != bi and B[i].contains(Point(*mid)) for i in tree.query(Point(*mid)))
            nb = 0 if (ln < 2.3 or party or chs or bi in big_box) else max(1, round(ln / 2.9))   # churches: openings drawn by realistic_landmarks
            P = [[a0[0], g - 1, a0[1]], [b0[0], g - 1, b0[1]], [b0[0], top, b0[1]],
                 [a0[0], g - 1, a0[1]], [b0[0], top, b0[1]], [a0[0], top, a0[1]]]
            uv = np.array([[0, g - 1 - gt], [1, g - 1 - gt], [1, H], [0, g - 1 - gt], [1, H], [0, H]])
            tri(P, [n[0], 0, n[1]], uv, 0, [nb + (.5 if flat else 0), hs, int(H * 10) * 1000 + min(ln, 900)])
        pr = p.buffer(0.0 if flat else .38, join_style=2)   # roof (eaves overhang 0.38 m)
        if pr.geom_type != "Polygon":
            pr = max(pr.geoms, key=lambda g: g.area)
        ex = np.array(pr.exterior.coords)[:-1]
        sp = 2.8                                # roof points: every 2.8 m inside, ~3.9 m along the eaves
        bd = []
        for q in range(len(ex)):
            a0, b0 = ex[q], ex[(q + 1) % len(ex)]
            m = max(1, int(np.hypot(*(b0 - a0)) / (sp * 1.4)))
            bd += [a0 + (b0 - a0) * i / m for i in range(m)]
        x0, z0, x1, z1 = pr.bounds
        X, Z = np.meshgrid(np.arange(x0 + sp / 2, x1, sp), np.arange(z0 + sp / 2, z1, sp))
        X, Z = X.ravel(), Z.ravel()
        ok = contains_xy(pr, X, Z)
        X, Z = X[ok], Z[ok]
        if len(X):
            o = distance(points(X, Z), pr.exterior) > sp * .35
            X, Z = X[o], Z[o]
        pts = np.vstack([np.array(bd), np.column_stack([X, Z])]) if len(X) else np.array(bd)
        if len(pts) < 3:
            continue
        try:
            tr = Delaunay(pts).simplices
        except Exception:  # noqa: BLE001 - degenerate footprint: walls only
            continue
        cc = pts[tr].mean(1)
        tr = tr[contains_xy(pr, cc[:, 0], cc[:, 1])]
        if not len(tr):
            continue
        dst = distance(points(pts[:, 0], pts[:, 1]), pr.exterior)
        sl = 0 if flat else .40
        hm = 0 if flat else min(3.2, dst.max() * sl)
        y = top - (0 if flat else .12) + np.minimum(dst * sl, hm)
        cc = pts[tr].mean(1)
        E1 = np.roll(ex, -1, 0) - ex
        el = np.maximum(np.hypot(E1[:, 0], E1[:, 1]), 1e-6)
        D = []
        for q in range(len(ex)):
            s = np.clip(((cc - ex[q]) @ E1[q]) / el[q] ** 2, 0, 1)
            D.append(np.hypot(*(cc - ex[q] - s[:, None] * E1[q]).T))
        ed = np.argmin(D, 0)
        dirn = E1[ed] / el[ed][:, None]
        inn = np.column_stack([-dirn[:, 1], dirn[:, 0]])
        tp = ex[ed] + E1[ed] / 2 + inn * .05
        inn[~contains_xy(pr, tp[:, 0], tp[:, 1])] *= -1
        nn = np.column_stack([-inn[:, 0] * sl, np.ones(len(cc)), -inn[:, 1] * sl])
        nn /= np.linalg.norm(nn, axis=1)[:, None]
        cx = colour(*(np.column_stack([X, Z]).T if len(X) else (np.array([p.centroid.x]), np.array([p.centroid.y]))))
        o = (cx[:, 0] > cx[:, 2] * 1.25) & (cx[:, 0] > .35)   # roof colour: the terracotta pixels inside
        tint = np.median(cx[o], 0) if o.sum() > max(3, .15 * len(cx)) else (np.median(cx, 0) if flat else np.array([.62, .40, .29]))
        if not flat:                            # the bright orange of the photographs (new and old tiles)
            tint = tint * .45 + np.array([.74, .38, .21]) * .55 * (.9 + .2 * rng2.random())
        P = np.column_stack([pts[:, 0], y, pts[:, 1]])[tr].reshape(-1, 3)
        al = np.einsum("ij,ij->i", (pts[tr].reshape(-1, 2) - np.repeat(ex[ed], 3, 0)), np.repeat(dirn, 3, 0))
        tri(P, np.repeat(nn, 3, 0), np.column_stack([al, dst[tr].reshape(-1)]), 1.5 if flat else 1, tint)
        DET["on"] = True
        if not flat and not chs and p.area > 30 and rng2.random() < .6:   # white Alentejo chimney near the ridge
            k = int(np.argmax(dst - .25 * rng2.random() * dst.max()))
            cyy = top - .12 + min(dst[k] * sl, hm)
            big = rng2.random() < .25
            cw, cd, chh = (.95, .6, 1.9) if big else (.65, .5, 1.25)
            RL.box(M, pts[k], (1, 0), (0, 1), cw / 2, cd / 2, cyy - .6, cyy + chh, RL.WHITE)
            RL.box(M, pts[k], (1, 0), (0, 1), cw / 2 + .1, cd / 2 + .1, cyy + chh, cyy + chh + .12, RL.STONE)
            if big:                             # pierced top of the tall chimneys
                for sx in (-1, 1):
                    RL.arch_opening(M, [pts[k][0] + sx * cw / 2, cyy + chh - .75, pts[k][1]], [sx, 0, 0], .28, .5, RL.DARK)
            n_chim += 1
        if not flat:                            # eave board
            for q in range(len(ex)):
                a0, b0 = ex[q], ex[(q + 1) % len(ex)]
                n = np.array([(b0 - a0)[1], -(b0 - a0)[0]]) / max(1e-6, np.hypot(*(b0 - a0)))
                yb, yt = top - .42, top - .12
                tri([[a0[0], yb, a0[1]], [b0[0], yb, b0[1]], [b0[0], yt, b0[1]],
                     [a0[0], yb, a0[1]], [b0[0], yt, b0[1]], [a0[0], yt, a0[1]]], [n[0], 0, n[1]], np.zeros((6, 2)), 2,
                    [.80, .77, .72])
        DET["on"] = False
    # ---- landmarks: church towers and dressings, the clock tower, the castle walls (landmarks.json)
    for p, top, chs in churches:
        RL.church(M, p, ground, top, chs)
    for p, tws in clock_towers:
        RL.clock_tower(M, p, ground, tws)
    n_wt = RL.city_walls(M, owalls, ground, lspec["city_walls"]) if owalls and "city_walls" in lspec else 0
    print(f"landmarks: {len(churches)} churches, {len(clock_towers)} clock tower, {len(owalls)} wall lines with {n_wt} towers, {n_chim} chimneys")
    # ---- streets: surfaces by OpenStreetMap class/surface, kerbs and pavements in town (realistic_roads.py)
    if (a.domain / "osm_detail.json").is_file():
        st = lspec.get("streets", {})
        oxy = utm2([st["old_town_utm"]])[0] if "old_town_utm" in st else None
        DET["on"] = True
        n_st, m_st = RR.build(tri, json.loads((a.domain / "osm_detail.json").read_text())["ways"], utm2, ground,
                              (SX / 2, SZ / 2), tree, B, oxy, st.get("old_town_m", 0))
        DET["on"] = False
        print(f"streets: {n_st} ways, {m_st / 1000:.1f} km")
    # ---- road network for the moving traffic in the viewer (roads.json): car roads within 1.6 km of the town
    if (a.domain / "osm_detail.json").is_file():
        a.out.mkdir(parents=True, exist_ok=True)
        ok_cls = {"primary", "secondary", "tertiary", "residential", "unclassified", "trunk", "primary_link", "secondary_link",
                  "tertiary_link", "living_street"}
        RD = []
        for wy in json.loads((a.domain / "osm_detail.json").read_text())["ways"]:
            tg = wy.get("tags") or {}
            walk = tg.get("highway") in ("pedestrian", "footway", "steps", "path", "living_street")
            if (tg.get("highway") not in ok_cls and not walk) or len(wy.get("utm") or []) < 2 or tg.get("bridge") == "yes":
                continue
            ln = LineString(utm2(wy["utm"]))
            if ln.length < 8 or Point(0, -60).distance(ln) > 1600:
                continue
            pts = [ln.interpolate(d) for d in np.arange(0, ln.length, 4.0)] + [Point(ln.coords[-1])]
            xs = np.array([p.x for p in pts]); zs = np.array([p.y for p in pts])
            ys = ground(xs, zs) + .05
            RD.append({"c": tg["highway"], "o": 1 if tg.get("oneway") == "yes" else 0, "w": 1 if walk else 0,
                       "p": [round(float(v), 2) for t in zip(xs, ys, zs) for v in t]})
        (a.out / "roads.json").write_text(json.dumps({"roads": RD}, separators=(",", ":")))
        print(f"traffic roads: {len(RD)}")
    # ---- shops, cafés, the market, benches, ecopontos, bus stops, lanterns, parked cars (realistic_shops.py)
    shops = {}
    if (a.domain / "osm_pois.json").is_file() and (a.domain / "osm_detail.json").is_file():
        a.out.mkdir(parents=True, exist_ok=True)
        DET["on"] = True
        shops = RS.build(tri, M, json.loads((a.domain / "osm_pois.json").read_text())["pois"],
                         json.loads((a.domain / "osm_detail.json").read_text())["ways"], utm2, ground, B, tree, tops, a.out)
        DET["on"] = False
        print("shops and street furniture:", ", ".join(f"{k} {v}" for k, v in shops.items()))
    # ---- bridges (the LiDAR terrain has them taken out): drawn from photographs, see bridges.json
    bridges_drawn = RB.build_all(M, bctx, bspec, (SX / 2, SZ / 2))
    piers = RB.piers_in_water(bctx, bspec, (SX / 2, SZ / 2))
    n_bridge = len(bridges_drawn)
    print("bridges:", ", ".join(bridges_drawn))

    # ---- reed beds on the low mud along the river (realistic_reeds.py): small detail, drawn near only
    road_lines = []                             # streets, tracks and paths (no reeds on them)
    if (a.domain / "osm_detail.json").is_file():
        HW = {"motorway": 7, "trunk": 6, "primary": 5, "secondary": 4.5, "tertiary": 4, "residential": 3.5,
              "unclassified": 3.5, "service": 3, "pedestrian": 3, "track": 2.5, "footway": 1.8, "path": 1.5,
              "cycleway": 1.8, "steps": 1.5}
        for wy in json.loads((a.domain / "osm_detail.json").read_text())["ways"]:
            hw = wy["tags"].get("highway")
            if hw and len(wy.get("utm") or []) > 1:
                road_lines.append(LineString(utm2(wy["utm"])).buffer(HW.get(hw.replace("_link", ""), 3) / 2 + 1.2))
    road_tree = STRtree(road_lines) if road_lines else None

    def keep_reed(x, z):
        pts = points(np.column_stack([x, z]))
        hit = np.zeros(len(x), bool)
        pi, _ = tree.query(pts, predicate="within")
        hit[pi] = True
        if road_tree is not None:
            pi, _ = road_tree.query(pts, predicate="within")
            hit[pi] = True
        for bl in bridge_lines:
            hit |= distance(pts, bl) < 9
        return ~hit
    DET["on"] = True
    n_reed = REEDS.build(tri, dem, cs, off, SX, SZ, np.random.default_rng(23), keep_reed, ground=ground)
    DET["on"] = False
    print("reed clumps:", n_reed)
    a.out.mkdir(parents=True, exist_ok=True)
    # triangles sorted into 200 m tiles, so a phone can draw only the tiles near the camera; the small details
    # come after the main geometry in tiles of their own, drawn over a shorter distance
    TILE = 200.0

    def tiled(parts, first0):
        mm = np.vstack(parts) if parts else np.zeros((0, 12), np.float32)
        if not len(mm):
            return mm, []
        c3 = mm[:, [0, 2]].reshape(-1, 3, 2).mean(1)
        tk = np.floor(c3 / TILE).astype(int)
        order = np.lexsort((tk[:, 0], tk[:, 1]))
        mm = mm.reshape(-1, 3, 12)[order].reshape(-1, 12)
        tk = tk[order]
        tl = []
        cut = np.flatnonzero(np.any(np.diff(tk, axis=0) != 0, axis=1)) + 1
        for s0, s1 in zip(np.r_[0, cut], np.r_[cut, len(tk)]):
            tl.append([float((tk[s0, 0] + .5) * TILE), float((tk[s0, 1] + .5) * TILE), first0 + int(s0 * 3), int((s1 - s0) * 3)])
        return mm, tl

    mesh_b, tiles = tiled(V, 0)
    mesh_d, dtiles = tiled(VD, len(mesh_b))
    mesh = np.vstack([mesh_b, mesh_d])
    write_gz(a.out / "buildings.bin.gz", mesh.astype(np.float32).tobytes())
    print(f"buildings {len(B)} ({n_ms} added from the checked Microsoft outlines; heights: LiDAR {n_dsm}, OpenStreetMap {n_rec}, estimated {n_est}), "
          f"vertices {len(mesh)}, {time.time() - t00:.1f} s")

    # ---- trees: dark green blobs of the picture, not inside a building
    W, Hh = int(SX), int(SZ)
    fp = Image.new("L", (W, Hh), 0)
    dr = ImageDraw.Draw(fp)
    for p in B:
        dr.polygon([(x + SX / 2, z + SZ / 2) for x, z in p.exterior.coords], fill=1)
    fp = np.asarray(fp) > 0
    r, g_, b = [gaussian_filter(SAT[..., c], .5 / sres) for c in range(3)]
    m = (g_ > r * 1.03) & (g_ > b * 1.02) & ((r + g_ + b) / 3 < .36)
    m = gaussian_filter(m.astype(np.float32), .6 / sres) > .5
    d = distance_transform_edt(m) * sres
    pk = (d == maximum_filter(d, int(2.2 / sres) * 2 + 1)) & (d > 1.4)
    i, j = np.nonzero(pk)
    x, z = -SXs / 2 + (j + .5) * sres, -SZs / 2 + (i + .5) * sres     # satellite frame
    rad = np.minimum(d[i, j] * 1.25, 5.2)
    # not in the river: the channel mask (dilated 3 cells) of the satellite's grid
    cm = a.domain / sgrid / "channel_mask.asc"
    if cm.is_file():
        chm = read_grid(cm)
        ch = maximum_filter(chm > 0, 7)
        ii = (z / SZs + .5) * chm.shape[0] - .5
        jj = (x / SXs + .5) * chm.shape[1] - .5
        keep = ~ch[np.clip(np.round(ii).astype(int), 0, chm.shape[0] - 1), np.clip(np.round(jj).astype(int), 0, chm.shape[1] - 1)]
        x, z, rad = x[keep], z[keep], rad[keep]
    x, z = x + dx, z + dz                                               # into this grid's frame
    keep = (np.abs(x) < SX / 2 - 1) & (np.abs(z) < SZ / 2 - 1)
    x, z, rad = x[keep], z[keep], rad[keep]
    inb = fp[np.clip((z + SZ / 2).astype(int), 0, Hh - 1), np.clip((x + SX / 2).astype(int), 0, W - 1)]
    x, z, rad = x[~inb], z[~inb], rad[~inb]
    cx = colour(x, z)
    keep = ~((cx[:, 2] >= cx[:, 1] * .97) & (cx.mean(1) < .30))
    x, z, rad = x[keep], z[keep], rad[keep]
    T = np.column_stack([x, ground(x, z), z, rad]).astype(np.float32)
    write_gz(a.out / "trees.bin.gz", T.tobytes())
    print(f"trees {len(T)}, {time.time() - t00:.1f} s")

    ortho = None
    obox = a.ortho_box or ("-760,-640,1288,384" if a.grid == "fluxos_2m" else None)   # 2048 x 1024 m: 8192 x 4096 px
    if obox:
        try:
            ortho = RO.build(a.domain, info, tuple(float(v) for v in obox.split(",")), a.out)
            print("aerial photograph:", ortho["size"], "px at", ortho["res_m"], "m")
            # mask (1 px = 1 m) of roads and buildings in the picture's box: no grass is drawn there
            bx0, bz0, bx1, bz1 = ortho["box"]
            mk = Image.new("L", (int(bx1 - bx0), int(bz1 - bz0)), 0)
            md = ImageDraw.Draw(mk)
            WID = {"motorway": 12, "trunk": 11, "primary": 10, "secondary": 9, "tertiary": 8, "residential": 7, "unclassified": 6,
                   "living_street": 6, "pedestrian": 7, "service": 5, "track": 3.5, "footway": 2.5, "path": 2, "cycleway": 2.5, "steps": 3}
            for wy in json.loads((a.domain / "osm_detail.json").read_text())["ways"]:
                tg = wy.get("tags") or {}
                if tg.get("highway") in WID and len(wy.get("utm") or []) >= 2:
                    q = utm2(wy["utm"])
                    md.line([(float(x - bx0), float(z - bz0)) for x, z in q], fill=255, width=int(WID[tg["highway"]]))
            for pb in B:
                md.polygon([(float(x - bx0), float(z - bz0)) for x, z in pb.exterior.coords], fill=255)
            mk.save(a.out / "nograss.png", optimize=True)
            ortho["mask"] = "nograss.png"
        except Exception as e:  # noqa: BLE001 - the scene works without it
            print("aerial photograph not built:", e)
    meta = {
        "frame": "metres from the grid centre: X east, Z south; Y = heightmap elevation (DEM datum)",
        "tile_m": TILE, "tiles": tiles,   # [centre x, centre z, first vertex, vertex count]
        "detail_tiles": dtiles, "n_detail_vertices": int(len(mesh_d)),
        "span_m": [SX, SZ], "n_buildings": len(B), "n_vertices": int(len(mesh)), "n_trees": int(len(T)), "n_bridges": n_bridge, "bridges": bridges_drawn, "piers": piers,
        "heights": {"lidar": n_dsm, "openstreetmap": n_rec, "estimated": n_est},
        "sources": {"terrain": info.get("source", ""), "buildings": city.get("source", "OpenStreetMap"),
                    "trees": "positions from the satellite picture; shapes drawn",
                    "shops": "© OpenStreetMap contributors (ODbL): which business, its name and place; shopfronts drawn"},
        "shops": shops, "signs": bool(shops.get("signs")), "ortho": ortho, "roads": (a.out / "roads.json").is_file(),
        "built": time.strftime("%Y-%m-%d %H:%M"),
        # the viewer loads the scene only on this grid (the 20 m backup viewer covers another area)
        "grid": {k: json.loads((a.viewer_data / "metadata.json").read_text()).get(k) for k in ("width", "height", "cellsize", "bbox")}
        if (a.viewer_data / "metadata.json").is_file() else None,
    }
    (a.out / "meta.json").write_text(json.dumps(meta, indent=1))
    # index of all scenes next to this one (realistic/index.json): the viewer picks the one on its grid
    scenes = []
    for d in sorted(a.out.parent.iterdir()):
        mf = d / "meta.json"
        if d.is_dir() and mf.is_file():
            scenes.append({"dir": d.name, "grid": json.loads(mf.read_text()).get("grid")})
    (a.out.parent / "index.json").write_text(json.dumps({"scenes": scenes}, indent=1))
    print(json.dumps({k: v for k, v in meta.items() if k != "tiles"}, indent=1), len(tiles), "tiles")


if __name__ == "__main__":
    main()
