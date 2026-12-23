"""Landmarks of the realistic 3-D scene: churches (towers, spires, stone quoins), the clock tower and the castle
walls, from DOMAIN/landmarks.json + DOMAIN/osm_detail.json (used by build_realistic.py).

Churches keep their footprint and plastered walls from the ordinary building code (made white, nave height);
this module adds the stone quoins and cornices, the bell towers with arched openings and their caps (white
pyramid with corner finials, or the bell-shaped Baroque cap of Santiago). The clock tower and the city walls are
drawn here entirely. Surfaces: material 2 (plain paint) and 2.7 (masonry: rammed earth / stone courses).
"""
from __future__ import annotations

import json

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.strtree import STRtree

from realistic_bridges import DETAIL

WHITE = np.array([.88, .88, .86])
STONE = np.array([.66, .63, .57])     # granite / limestone dressings
DARK = np.array([.06, .06, .065])


def load(domain, utm2):
    """OpenStreetMap buildings (polygon, tags) and city-wall lines in the grid frame; landmark spec"""
    spec = json.loads((domain / "landmarks.json").read_text()) if (domain / "landmarks.json").is_file() else {}
    osm = json.loads((domain / "osm_detail.json").read_text())["ways"] if (domain / "osm_detail.json").is_file() else []
    polys, tags, walls = [], [], []
    for w in osm:
        t = w["tags"]
        xy = utm2(w["utm"])
        if "building" in t and len(xy) >= 4:
            p = Polygon(xy).buffer(0)
            if p.is_valid and p.area > 4:
                polys.append(p)
                tags.append(t)
        elif t.get("barrier") == "city_wall" and len(xy) >= 2:
            walls.append(xy)
    return spec, polys, tags, walls


def match(B, polys, tags):
    """tags of the OpenStreetMap building under each footprint's centre ({} if none)"""
    if not polys:
        return [{} for _ in B]
    tr = STRtree(polys)
    out = []
    for p in B:
        c = p.representative_point()
        hit = [i for i in tr.query(c) if polys[i].contains(c)]
        out.append(tags[hit[0]] if hit else {})
    return out


def church_spec(spec, t):
    ch = spec.get("churches", {})
    if not t:
        return None
    is_ch = t.get("building") in ("church", "chapel", "cathedral") or t.get("amenity") == "place_of_worship"
    name = t.get("name", "")
    if not is_ch and name not in ch:
        return None
    s = dict(ch.get("default", {}))
    s.update(ch.get(name, {}))
    return s


def tower_spec(spec, t):
    return spec.get("towers", {}).get(t.get("name", "")) if t else None


# ------------------------------------------------------------------ helpers
def box(M, c2, u, v, hu, hv, y0, y1, col, faces=(True, True, True, True), top=True):
    """box centred at c2 (x, z) with axes u, v (unit 2-D), half sizes hu, hv, from y0 to y1"""
    c = np.array([c2[0], 0, c2[1]], float)
    U, V = np.array([u[0], 0, u[1]]) * hu, np.array([v[0], 0, v[1]]) * hv
    C = [c - U - V, c + U - V, c + U + V, c - U + V]
    for k in range(4):
        if not faces[k]:
            continue
        a, b = C[k], C[(k + 1) % 4]
        M.quad([a + [0, y0, 0], b + [0, y0, 0], b + [0, y1, 0], a + [0, y1, 0]], col, out=c + [0, (y0 + y1) / 2, 0])
    if top:
        M.quad([C[0] + [0, y1, 0], C[3] + [0, y1, 0], C[2] + [0, y1, 0], C[1] + [0, y1, 0]], col, out=c + [0, y1 - 1, 0])


def pyramid(M, c2, u, v, h, y0, rise, col):
    c = np.array([c2[0], y0, c2[1]], float)
    U, V = np.array([u[0], 0, u[1]]) * h, np.array([v[0], 0, v[1]]) * h
    C = [c - U - V, c + U - V, c + U + V, c - U + V]
    apex = c + [0, rise, 0]
    for k in range(4):
        a, b = C[k], C[(k + 1) % 4]
        n = np.cross(b - a, apex - a)
        n /= np.linalg.norm(n) or 1
        if n[1] < 0:
            a, b = b, a
            n = -n
        M.tri([a, b, apex], n, np.zeros((3, 2)), M.mat, col)


def arch_opening(M, c3, normal, w, h, col, n_arc=6):
    """dark arched opening (rectangle + half disc) on a wall facing `normal` (3-D unit, horizontal)"""
    nr = np.asarray(normal, float)
    side = np.array([-nr[2], 0, nr[0]])
    base = np.asarray(c3, float) + nr * .03
    hr = h - w / 2
    M.quad([base - side * w / 2, base + side * w / 2, base + side * w / 2 + [0, hr, 0], base - side * w / 2 + [0, hr, 0]], col)
    top = base + [0, hr, 0]
    an = np.linspace(0, np.pi, n_arc + 1)
    for k in range(n_arc):
        p0 = top + side * np.cos(an[k]) * w / 2 + [0, np.sin(an[k]) * w / 2, 0]
        p1 = top + side * np.cos(an[k + 1]) * w / 2 + [0, np.sin(an[k + 1]) * w / 2, 0]
        M.tri([top, p0, p1] if np.dot(np.cross(p0 - top, p1 - top), nr) > 0 else [top, p1, p0], nr, np.zeros((3, 2)), 2, col)


def finial(M, x, y, z, s, col):
    M.cyl([x, y, z], [x, y + .35 * s, z], .16 * s, col, 8)
    M.cyl([x, y + .35 * s, z], [x, y + .75 * s, z], .22 * s, col, 8)
    M.cyl([x, y + .75 * s, z], [x, y + 1.0 * s, z], .07 * s, col, 6)


def bell_tower(M, c2, u, v, s, g, H, cap, col=WHITE, stone=STONE):
    """square tower side s from ground g to H: quoins, cornices, belfry openings, cap"""
    h = s / 2
    mat0 = M.mat
    M.mat = 2
    box(M, c2, u, v, h, h, g - .5, H, col)
    U, V = np.array([u[0], 0, u[1]]), np.array([v[0], 0, v[1]])
    c = np.array([c2[0], 0, c2[1]], float)
    for su in (-1, 1):                           # quoins
        for sv in (-1, 1):
            p = c + U * su * (h - .12) + V * sv * (h - .12)
            M.beam(p + [0, g, 0], p + [0, H, 0], .22, .22, stone, up=(u[0], 0, u[1]))
    for yb in (H - 4.4, H - .35):                # cornices: under the belfry and at the top
        box(M, c2, u, v, h + .18, h + .18, yb, yb + .35, stone)
    for nrm, ax2 in ((U, V), (-U, V), (V, U), (-V, U)):   # belfry openings on the four faces
        arch_opening(M, c + nrm * h + [0, H - 3.9, 0], nrm, s * .42, 2.9, DARK)
        arch_opening(M, c + nrm * h + [0, H - 8.0, 0] + ax2 * 0, nrm, .5, .9, DARK * 3)   # small window lower down
    if cap == "bell":                            # Baroque bell-shaped cap with lantern and finial
        prof = [(h * .92, 0), (h * .92, .5), (h * .80, 1.0), (h * .62, 1.6), (h * .42, 2.1), (h * .22, 2.45), (h * .12, 2.6)]
        for (r0, y0), (r1, y1) in zip(prof[:-1], prof[1:]):
            M.cyl([c[0], H + y0, c[2]], [c[0], H + y1, c[2]], (r0 + r1) / 2, col, 14, cap=False)
        M.cyl([c[0], H + 2.6, c[2]], [c[0], H + 3.3, c[2]], h * .16, col, 10)
        finial(M, c[0], H + 3.3, c[2], 1.0, col)
        for su in (-1, 1):
            for sv in (-1, 1):
                p = c + U * su * (h - .1) + V * sv * (h - .1)
                finial(M, p[0], H, p[2], 1.1, col)
    else:                                         # white pyramid with corner finials
        pyramid(M, c2, u, v, h * .95, H, s * .95, col)
        for su in (-1, 1):
            for sv in (-1, 1):
                p = c + U * su * (h - .1) + V * sv * (h - .1)
                finial(M, p[0], H, p[2], 1.0, col)
    M.cyl([c[0], H + (3.3 if cap == "bell" else s * .95), c[2]], [c[0], H + (4.2 if cap == "bell" else s * .95 + .9), c[2]], .05, DARK * 4, 6)
    M.mat = mat0


def oriented(poly):
    """long axis u, short axis v (unit 2-D), half lengths, centre of the minimum rotated rectangle"""
    r = np.array(poly.minimum_rotated_rectangle.exterior.coords)[:4]
    e0, e1 = r[1] - r[0], r[2] - r[1]
    if np.linalg.norm(e0) < np.linalg.norm(e1):
        e0, e1 = e1, e0
    u, v = e0 / np.linalg.norm(e0), e1 / np.linalg.norm(e1)
    return u, v, np.linalg.norm(e0) / 2, np.linalg.norm(e1) / 2, r.mean(0)


DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}


def church(M, poly, ground, top, s):
    """quoins + cornice on the nave (already drawn white), and the bell tower(s) at the front"""
    e = np.array(poly.exterior.coords)[:-1]
    gt = float(np.median(ground(e[:, 0], e[:, 1])))
    for q in range(len(e)):                      # stone quoins at the corners, cornice along the top
        a, b, p = e[q - 1], e[q], e[(q + 1) % len(e)]
        d0, d1 = (b - a) / (np.linalg.norm(b - a) or 1), (p - b) / (np.linalg.norm(p - b) or 1)
        if abs(d0[0] * d1[1] - d0[1] * d1[0]) > .5:
            M.beam([b[0], gt - .5, b[1]], [b[0], top, b[1]], .3, .3, STONE, up=(d1[0], 0, d1[1]))
        if np.linalg.norm(p - b) > .5:
            M.beam([b[0], top - .1, b[1]], [p[0], top - .1, p[1]], .2, .22, STONE)
    n_t = int(s.get("towers", 1))
    u, v, hu, hv, c = oriented(poly)
    want = np.array(DIRS.get(s.get("facade", "W"), (-1, 0)), float)
    if np.dot(u, want) < 0:
        u = -u                                    # u points out through the front
    if abs(np.dot(u, want)) < .5:                 # the front is a long side: towers along it
        u, v = (v if np.dot(v, want) > 0 else -v), u
        hu, hv = hv, hu
    U3, V3 = np.array([u[0], 0, u[1]]), np.array([v[0], 0, v[1]])
    c3 = np.array([c[0], gt, c[1]])
    door = c3 + U3 * (hu + .02)                   # front: stone-framed door, window above
    arch_opening(M, door + [0, -.15, 0], U3, 2.5, 4.0, STONE * 1.05)
    arch_opening(M, door + [0, .02, 0] + U3 * .02, U3, 2.0, 3.6, np.array([.30, .10, .07]))
    arch_opening(M, door + [0, 5.2, 0] + U3 * .02, U3, 1.1, 1.9, DARK)
    for sgn in (-1, 1):                           # tall arched windows high on the long sides
        nwin = max(1, int(hu * 2 / 6.5))
        for k in range(nwin):
            pos = c3 + V3 * sgn * (hv + .02) + U3 * (-hu + (k + .5) * 2 * hu / nwin) + [0, top - gt - 4.6, 0]
            arch_opening(M, pos - [0, .12, 0], V3 * sgn, 1.3, 2.7, STONE * 1.05)
            arch_opening(M, pos + V3 * sgn * .02, V3 * sgn, 1.0, 2.4, DARK)
    if n_t <= 0:
        return
    ts = float(np.clip(min(hv * .62, 5.6), 3.2, 5.6))
    H = float(s.get("tower_m", top - gt + 6.5)) + gt
    front = c + u * (hu - ts / 2)
    sides = [-1, 1] if n_t >= 2 else ([1] if s.get("tower_side", "right") == "right" else [-1])
    for sg in sides:
        tc = front + v * sg * (hv - ts / 2)
        bell_tower(M, tc, u, v, ts, gt, H, s.get("cap", "pyramid"))


def clock_tower(M, poly, ground, s):
    c = np.array(poly.centroid.coords[0])
    u, v, hu, hv, _ = oriented(poly)
    side = float(np.clip(np.sqrt(poly.area), 3.5, 6.0))
    g = float(ground(np.array([c[0]]), np.array([c[1]]))[0])
    H = g + s["height_m"]
    mat0 = M.mat
    M.mat = 2.7
    box(M, c, u, v, side / 2, side / 2, g - 1, H, np.array(s.get("stone", [.74, .66, .52])))
    M.mat = mat0
    bell_tower(M, c, u, v, side * .86, H, H + s.get("belfry_m", 4.2), s.get("cap", "pyramid"))
    U, V = np.array([u[0], 0, u[1]]), np.array([v[0], 0, v[1]])
    for nrm in (U, -U, V, -V):                   # clock faces
        p = np.array([c[0], H - 1.6, c[1]]) + nrm * (side / 2 + .04)
        M.cyl(p, p + nrm * .06, .75, WHITE, 16)
        M.cyl(p + nrm * .02, p + nrm * .07, .12, DARK, 8)


def city_walls(M, walls, ground, s):
    """rammed-earth walls along the OpenStreetMap lines: wall-walk, merlons on both edges, square towers"""
    col = np.array(s["colour"])
    h, t = s["height_m"], s["thickness_m"]
    mat0 = M.mat
    M.mat = 2.7
    towers = []
    for xy in walls:
        line = LineString(xy)
        L = line.length
        n = max(1, int(L / 3.0))
        P = np.array([line.interpolate(L * k / n).coords[0] for k in range(n + 1)])
        G = ground(P[:, 0], P[:, 1])
        Gs = np.convolve(np.pad(G, 2, mode="edge"), np.ones(5) / 5, mode="valid")    # smoothed base
        for k in range(n):
            a, b = P[k], P[k + 1]
            d = (b - a) / (np.linalg.norm(b - a) or 1)
            nn = np.array([-d[1], d[0]])
            ya, yb = Gs[k] + h, Gs[k + 1] + h
            mid = np.array([(a[0] + b[0]) / 2, (ya + yb) / 2 - h / 2, (a[1] + b[1]) / 2])
            for sg in (-1, 1):                    # both faces
                A, Bq = a + nn * sg * t / 2, b + nn * sg * t / 2
                M.quad([[A[0], min(G[k], Gs[k]) - 1.5, A[1]], [Bq[0], min(G[k + 1], Gs[k + 1]) - 1.5, Bq[1]],
                        [Bq[0], yb, Bq[1]], [A[0], ya, A[1]]], col, out=mid)
            A0, A1, B0, B1 = a - nn * t / 2, a + nn * t / 2, b - nn * t / 2, b + nn * t / 2
            M.quad([[A0[0], ya, A0[1]], [A1[0], ya, A1[1]], [B1[0], yb, B1[1]], [B0[0], yb, B0[1]]], col * .95, out=mid)
            DETAIL["on"] = True
            for sg in (-1, 1):                    # parapet with merlons, both edges
                A, Bq = a + nn * sg * (t / 2 - .25), b + nn * sg * (t / 2 - .25)
                M.beam([A[0], ya + .45, A[1]], [Bq[0], yb + .45, Bq[1]], .25, .45, col, ends=False)
                for f in (.25, .75):
                    m = A + (Bq - A) * f
                    ym = ya + (yb - ya) * f
                    M.beam([m[0] - d[0] * .45, ym + 1.25, m[1] - d[1] * .45], [m[0] + d[0] * .45, ym + 1.25, m[1] + d[1] * .45], .26, .4, col)
            DETAIL["on"] = False
        # towers at sharp turns and every tower_every_m
        acc = 0.0
        for k in range(1, n):
            acc += np.linalg.norm(P[k] - P[k - 1])
            d0, d1 = P[k] - P[k - 1], P[k + 1] - P[k]
            turn = abs(np.arctan2(d0[0] * d1[1] - d0[1] * d1[0], np.dot(d0, d1)))
            if turn > .5 or acc > s["tower_every_m"]:
                towers.append((P[k], d1 / (np.linalg.norm(d1) or 1), Gs[k]))
                acc = 0.0
        for e in (0, n):
            d = (P[1] - P[0]) if e == 0 else (P[-1] - P[-2])
            towers.append((P[e], d / (np.linalg.norm(d) or 1), Gs[e]))
    kept = []
    for p, d, g in towers:                       # no two towers closer than 15 m
        if all(np.linalg.norm(p - q) > 15 for q, _, _ in kept):
            kept.append((p, d, g))
    ts = s["tower_side_m"] / 2
    for p, d, g in kept:
        v = np.array([-d[1], d[0]])
        top = g + s["tower_m"]
        box(M, p, d, v, ts, ts, g - 1.5, top, col)
        DETAIL["on"] = True
        for su in (-1, 1):                        # merlons round the top
            for f in (-.66, 0, .66):
                for (uu, vv) in ((d, v), (v, d)):
                    m = p + uu * su * (ts - .25) + vv * f * ts
                    M.beam([m[0] - vv[0] * .4, top + .55, m[1] - vv[1] * .4], [m[0] + vv[0] * .4, top + .55, m[1] + vv[1] * .4], .25, .55, col)
        DETAIL["on"] = False
        U3 = np.array([d[0], 0, d[1]])
        arch_opening(M, np.array([p[0], top - 4.5, p[1]]) + U3 * ts, U3, .7, 1.4, DARK)
    M.mat = mat0
    return len(kept)
