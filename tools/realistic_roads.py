"""Street surfaces of the realistic 3-D scene, from OpenStreetMap ways (DOMAIN/osm_detail.json; build_realistic.py).

Each street is a ribbon laid on the LiDAR terrain (a few centimetres above it) with material 4, whose shader
draws the surface by code: 0 asphalt (lane markings on the main roads), 1 granite setts ("cubos", as in the
riverfront square on the town webcam), 2 white limestone "calcada" (pedestrian streets, steps, pavements),
3 earth/gravel (tracks), 4 concrete paving blocks, 5 timber, 6 kerb stone. The surface is OpenStreetMap's
`surface` tag where mapped; otherwise it follows the street class, and residential streets in the old town
(within `old_town_m` of `old_town_utm`) are setts. Town roads near buildings get kerbs and calcada pavements.
Widths are typical for the class (OpenStreetMap `width` when mapped).
uv = (metres along, metres across from the centre line); tint = (surface, half width, markings 0/1/2).
"""
from __future__ import annotations

import numpy as np
from shapely.geometry import LineString, Point

WIDTH = {"motorway": 11.0, "trunk": 9.0, "trunk_link": 6.0, "primary": 7.5, "primary_link": 6.0, "secondary": 7.0,
         "secondary_link": 6.0, "tertiary": 6.2, "tertiary_link": 5.5, "unclassified": 5.0, "residential": 5.0,
         "living_street": 4.5, "service": 3.6, "pedestrian": 4.5, "footway": 2.2, "path": 1.6, "cycleway": 2.2,
         "steps": 2.4, "track": 3.0}
MAJOR = {"motorway", "trunk", "primary", "secondary", "tertiary"}
SURF = {"asphalt": 0, "paved": 0, "concrete": 4, "sett": 1, "cobblestone": 1, "unhewn_cobblestone": 1,
        "paving_stones": 4, "unpaved": 3, "dirt": 3, "gravel": 3, "ground": 3, "sand": 3, "compacted": 3,
        "fine_gravel": 3, "grass": 3, "wood": 5}
LIFT = {0: .07, 1: .075, 2: .08, 3: .06, 4: .075, 5: .08}


def surface(t, inside_old):
    hw = t.get("highway", "")
    if t.get("surface") in SURF:
        return SURF[t["surface"]]
    if hw in ("pedestrian", "footway", "steps", "living_street"):
        return 2
    if hw in ("track", "path"):
        return 3
    if hw in ("residential", "service", "unclassified") and inside_old:
        return 1
    return 0


def gtop(ground, x, z, r=1.1):
    """the highest ground within r m (5 points): a ribbon laid at the bare ground at its vertices sank under the bumps of
    the 2 m terrain between them, and the ground photo showed through the street in patches (Diogo, 27 Dec 2026)"""
    g = ground(x, z)
    for dx, dz in ((r, 0), (-r, 0), (0, r), (0, -r)):
        g = np.maximum(g, ground(x + dx, z + dz))
    return g


def ribbon(tri, pts, ground, w2, sf, mark, lift, step=2.0, raise_=0.0, offset=0.0, kerb=False):
    """lay a ribbon (half width w2, centred `offset` m to the left) along the 2-D polyline pts"""
    line = LineString(pts)
    L = line.length
    if L < 1:
        return 0
    n = max(1, int(np.ceil(L / step)))
    ss = np.linspace(0, L, n + 1)
    P = np.array([line.interpolate(s).coords[0] for s in ss])
    d = np.gradient(P, axis=0)
    d /= np.maximum(np.linalg.norm(d, axis=1), 1e-6)[:, None]
    nn = np.column_stack([-d[:, 1], d[:, 0]])
    C = P + nn * offset
    Lp, Rp = C - nn * w2, C + nn * w2
    gc = gtop(ground, C[:, 0], C[:, 1])
    # across the street too, a vertex every ~2 m: a wide street (the riverside promenade) laid as one quad between its
    # edges let the bumps of the ground between them show through as dark patches (Diogo, 27 Dec 2026)
    # (only where the ground really rises above the plain quad, to keep the scene light on phones)
    m = max(1, int(np.ceil(2 * w2 / 2.5)))
    tt = np.linspace(-w2, w2, m + 1)
    cols, ys = [], []
    for t_ in tt:
        Q = C + nn * t_
        g = gtop(ground, Q[:, 0], Q[:, 1])
        g = np.where(np.abs(g - gc) > .6, gc, g)     # embankment edges: follow the centre line
        cols.append(Q)
        ys.append(g + lift + raise_)
    if m > 1:
        f = (tt + w2) / (2 * w2)
        flat = [ys[0] + (ys[-1] - ys[0]) * f_ for f_ in f]
        if max(float(np.max(ys[j] - flat[j])) for j in range(1, m)) < .5 * lift:
            cols, ys, tt, m = [cols[0], cols[-1]], [ys[0], ys[-1]], tt[[0, -1]], 1
    y_l, y_r = ys[0], ys[-1]
    for k in range(n):
        for j in range(m):
            A = [cols[j][k, 0], ys[j][k], cols[j][k, 1]]
            B = [cols[j + 1][k, 0], ys[j + 1][k], cols[j + 1][k, 1]]
            Cq = [cols[j + 1][k + 1, 0], ys[j + 1][k + 1], cols[j + 1][k + 1, 1]]
            D = [cols[j][k + 1, 0], ys[j][k + 1], cols[j][k + 1, 1]]
            a, b = tt[j] + offset, tt[j + 1] + offset
            uv = np.array([[ss[k], a], [ss[k], b], [ss[k + 1], b], [ss[k], a], [ss[k + 1], b], [ss[k + 1], a]])
            tri([A, B, Cq, A, Cq, D], [0, 1, 0], uv, 4, [sf, w2, mark])
        if kerb:                                     # kerb face on the road side of a raised pavement
            side = Lp if offset > 0 else Rp
            yk = y_l if offset > 0 else y_r
            a0 = [side[k, 0], yk[k] - raise_ - .02, side[k, 1]]
            a1 = [side[k + 1, 0], yk[k + 1] - raise_ - .02, side[k + 1, 1]]
            b1 = [side[k + 1, 0], yk[k + 1], side[k + 1, 1]]
            b0 = [side[k, 0], yk[k], side[k, 1]]
            nk = -nn[k] if offset > 0 else nn[k]
            tri([a0, a1, b1, a0, b1, b0], [nk[0], 0, nk[1]], np.zeros((6, 2)) + [ss[k], 0], 4, [6, .1, 0])
    return n


def build(tri, ways, utm2, ground, bounds, building_tree, buildings, old_town_xy, old_town_m):
    """all streets inside the grid; returns (count, metres)"""
    hx, hz = bounds
    count, metres = 0, 0.0
    for w in ways:
        t = w["tags"]
        hw = t.get("highway")
        if hw not in WIDTH or t.get("bridge") or t.get("tunnel") or t.get("area") == "yes":
            continue
        xy = utm2(w["utm"])
        inb = (np.abs(xy[:, 0]) < hx - 2) & (np.abs(xy[:, 1]) < hz - 2)
        if inb.sum() < 2:
            continue
        xy = xy[inb]
        line = LineString(xy)
        mid = line.interpolate(.5, normalized=True)
        old = old_town_xy is not None and mid.distance(Point(*old_town_xy)) < old_town_m
        sf = surface(t, old)
        try:
            w2 = float(str(t.get("width", "")).split()[0]) / 2
        except (ValueError, IndexError):
            w2 = WIDTH[hw] / 2
        mark = 1 if (hw in MAJOR and sf == 0) else 0
        ribbon(tri, xy, ground, w2, sf, mark, LIFT.get(sf, .07) + (.01 if hw in MAJOR else 0))
        # pavements: town roads with buildings close by (not the old-town sett lanes, which have none)
        if hw in MAJOR | {"residential", "unclassified"} and sf == 0 and building_tree is not None:
            near = [i for i in building_tree.query(mid.buffer(14)) if buildings[i].distance(mid) < 14]
            if near:
                for side in (-1, 1):
                    ribbon(tri, xy, ground, .8, 2, 0, LIFT[2], raise_=.13, offset=side * (w2 + .8), kerb=True)
        count += 1
        metres += line.length
    return count, metres
