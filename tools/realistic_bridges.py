"""Bridges of the realistic 3-D scene, drawn from DOMAIN/bridges.json (used by build_realistic.py).

The LiDAR terrain model has the bridges taken out, so every river crossing is drawn here. Each entry has a
`kind` and its measured line (`axis_utm`, UTM 29N) and heights in metres above sea level; the shapes follow
photographs (sources listed in each entry). All parts are plain painted surfaces (material 2 of the scene).

kinds
  cable_stayed_footbridge  stations from the midpoint of axis_utm (north negative); masts, stays, ramps
  bascule_truss            stations from the first point of axis_utm; arched truss spans + lifting span + tower
  through_truss            stations from the first point; railway truss spans with curved top chords
  girder_viaduct           stations from the first point; concrete box girder, columns placed every span_m,
                           a wider main span over the river (main_span_m = [from, to])
"""
from __future__ import annotations

import numpy as np


DETAIL = {"on": False}                          # set while drawing small details (build_realistic keeps them apart)


class Mesher:
    """Boxes, tubes and quads into the scene's vertex list (tri(P, n, uv, material, tint))."""

    def __init__(self, tri):
        self.tri = tri
        self.mat = 2                              # 2 plain paint, 2.7 masonry

    def quad(self, P, col, out=None):
        """quad P0..P3; with `out` (a point inside the solid) the normal is turned to face away from it"""
        P = np.asarray(P, float)
        n = np.cross(P[1] - P[0], P[2] - P[0])
        n = n / (np.linalg.norm(n) or 1)
        if out is not None and np.dot(n, P.mean(0) - np.asarray(out, float)) < 0:
            n = -n
        self.tri(P[[0, 1, 2, 0, 2, 3]], n, np.zeros((6, 2)), self.mat, col)

    def beam(self, p0, p1, hw, hh, col, up=(0, 1, 0), ends=True):
        """box from p0 to p1, half-width hw across, half-height hh towards `up` (squared to the beam)"""
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        d = p1 - p0
        ln = np.linalg.norm(d)
        if ln < 1e-6:
            return
        d /= ln
        s = np.cross(d, np.asarray(up, float))
        if np.linalg.norm(s) < 1e-6:
            s = np.cross(d, [1, 0, 0])
        s /= np.linalg.norm(s)
        u = np.cross(s, d)
        C = [s * hw + u * hh, -s * hw + u * hh, -s * hw - u * hh, s * hw - u * hh]
        for k in range(4):
            self.quad([p0 + C[k], p1 + C[k], p1 + C[(k + 1) % 4], p0 + C[(k + 1) % 4]], col)
        if ends:
            self.quad([p1 + C[0], p1 + C[1], p1 + C[2], p1 + C[3]], col)
            self.quad([p0 + C[3], p0 + C[2], p0 + C[1], p0 + C[0]], col)

    def cyl(self, p0, p1, r, col, sides=10, cap=True):
        """tube of radius r from p0 to p1 (any direction)"""
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        d = p1 - p0
        ln = np.linalg.norm(d)
        if ln < 1e-6:
            return
        d /= ln
        a = np.cross(d, [0, 1, 0] if abs(d[1]) < .9 else [1, 0, 0])
        a /= np.linalg.norm(a)
        b = np.cross(d, a)
        an = np.linspace(0, 2 * np.pi, sides + 1)
        for k in range(sides):
            e0 = a * np.cos(an[k]) + b * np.sin(an[k])
            e1 = a * np.cos(an[k + 1]) + b * np.sin(an[k + 1])
            n = (e0 + e1) / np.linalg.norm(e0 + e1)
            P = np.array([p0 + e0 * r, p0 + e1 * r, p1 + e1 * r, p1 + e0 * r])
            self.tri(P[[0, 1, 2, 0, 2, 3]], n, np.zeros((6, 2)), self.mat, col)
            if cap:
                self.tri([p1, p1 + e0 * r, p1 + e1 * r], d, np.zeros((3, 2)), self.mat, col)
                self.tri([p0, p0 + e1 * r, p0 + e0 * r], -d, np.zeros((3, 2)), self.mat, col)

    def column(self, x, z, y0, y1, r, col, sides=10):
        self.cyl([x, y0, z], [x, y1, z], r, col, sides)


class Ctx:
    """the grid frame: utm2(xy) -> (x east, z south) metres from the grid centre; ground(x, z) -> DEM value"""

    def __init__(self, utm2, ground, off):
        self.utm2, self.ground, self.off = utm2, ground, off

    def g(self, p):
        return float(self.ground(np.array([p[0]]), np.array([p[1]]))[0])


def P3(p2, y):
    return np.array([p2[0], y, p2[1]], float)


def frame(ctx, bs):
    A = ctx.utm2(bs["axis_utm"])
    a, b = A[0], A[-1]
    L = float(np.linalg.norm(b - a))
    ax = (b - a) / L
    return a, ax, np.array([-ax[1], ax[0]]), L


def railing(M, pa, pb, side, col, h=1.05, every=1.6, hw=.03):
    """posts + top and middle rails between deck points pa, pb (3-D), offset `side` (3-D vector); always drawn"""
    M.beam(pa + side + [0, h, 0], pb + side + [0, h, 0], hw * 1.3, hw * 1.3, col)
    M.beam(pa + side + [0, h * .5, 0], pb + side + [0, h * .5, 0], hw, hw, col)
    n = max(1, int(np.linalg.norm(pb - pa) / every))
    for k in range(n):
        p = pa + (pb - pa) * k / n + side
        M.beam(p, p + [0, h, 0], hw, hw, col)


# ------------------------------------------------------------------ cable-stayed footbridge (2001)
def footbridge(M, ctx, bs):
    K = {k: np.array(v, float) for k, v in bs["colours"].items()}
    A = ctx.utm2(bs["axis_utm"])
    c0 = A.mean(0)
    ax = (A[1] - A[0]) / np.linalg.norm(A[1] - A[0])
    sd = np.array([-ax[1], ax[0]])              # across the deck; the side the masts stand on
    if (bs.get("mast_side") == "west") != (sd[0] < 0):
        sd = -sd
    W2, gd = bs["width_m"] / 2, bs["girder_depth_m"]
    s0, s1 = bs["axis_from_m"], bs["axis_to_m"]
    y0, y1 = np.array(bs["deck_end_msl"]) + ctx.off

    def deck_y(s):                              # straight between the landings + an arch
        t = (np.asarray(s) - s0) / (s1 - s0)
        return y0 + (y1 - y0) * t + bs["rise_m"] * np.sin(np.pi * np.clip(t, 0, 1))

    path = [np.array([*(c0 + ax * s), deck_y(s)]) for s in np.linspace(s0, s1, int((s1 - s0) / 2) + 1)]
    RN = ctx.utm2(bs.get("ramp_north_utm", []))
    if len(RN):                                 # ramp at the north landing, from its foot to the deck
        en, st = path[0], np.array([*RN[-1], bs["ramp_north_end_msl"] + ctx.off])
        n_r = max(2, int(np.linalg.norm(en[:2] - st[:2]) / 2))
        path = [st + (en - st) * k / n_r for k in range(n_r)] + path
    R = ctx.utm2(bs.get("ramp_utm", []))
    if len(R):
        st, en = path[-1], np.array([*R[-1], bs["ramp_end_msl"] + ctx.off])
        n_r = max(2, int(np.linalg.norm(en[:2] - st[:2]) / 2))
        path += [st + (en - st) * k / n_r for k in range(1, n_r + 1)]
    path = np.array(path)
    for k in range(len(path) - 1):
        a3, b3 = path[k], path[k + 1]
        d2 = b3[:2] - a3[:2]
        d2 /= np.linalg.norm(d2)
        nn = np.array([-d2[1], d2[0]])
        L3 = lambda p, o, dy: [p[0] + nn[0] * o, p[2] + dy, p[1] + nn[1] * o]  # noqa: E731
        M.quad([L3(a3, -W2, 0), L3(a3, W2, 0), L3(b3, W2, 0), L3(b3, -W2, 0)], K["deck"])
        M.quad([L3(a3, -W2, -gd), L3(b3, -W2, -gd), L3(b3, W2, -gd), L3(a3, W2, -gd)], K["girder"])
        for o in (-W2, W2):                      # side girders and railings with balusters
            M.quad([L3(a3, o, -gd), L3(b3, o, -gd), L3(b3, o, .12), L3(a3, o, .12)], K["girder"])
            oi = o - np.sign(o) * .06
            for hgt in (1.1, .55, .12):
                M.beam(L3(a3, oi, hgt), L3(b3, oi, hgt), .035, .035 if hgt != 1.1 else .05, K["railing"])
            for f in np.arange(0, 1, .34):
                p = a3 + (b3 - a3) * f
                M.beam(L3(p, oi, .12), L3(p, oi, 1.1), .02, .02, K["railing"])
    for sm in bs["masts_m"]:                    # paired piles, cross-beam, mast with drum cap, four stays
        p2 = c0 + ax * sm
        yd = float(deck_y(sm))
        gy = ctx.g(p2)
        for o in (-W2 + .25, W2 - .25):
            q = p2 + sd * o
            M.column(q[0], q[1], min(gy, -3 + ctx.off) - .5, yd - gd, .32, K["pile"])
        e0, e1 = p2 - sd * (W2 + .2), p2 + sd * (W2 + .9)
        M.beam(P3(e0, yd - gd - .2), P3(e1, yd - gd - .2), .3, .22, K["girder"])
        mq = p2 + sd * (W2 + .55)
        H = bs["mast_height_m"]
        M.column(mq[0], mq[1], yd - gd - .4, yd + H, .33, K["mast"], 12)
        M.column(mq[0], mq[1], yd + H, yd + H + .75, .78, K["mast"], 16)
        for ds in bs["stays_m"]:
            for sg in (-1, 1):
                sa = sm + sg * ds
                if not (s0 + 1 < sa < s1 - 1):
                    continue
                an = c0 + ax * sa + sd * (W2 - .05)
                M.beam([mq[0], yd + H - .5 - ds * .04, mq[1]], [an[0], float(deck_y(sa)) + 1.15, an[1]], .045, .045, K["mast"])
    return LineStringPts(path[:, :2])


def LineStringPts(p2):
    return [tuple(map(float, q)) for q in np.asarray(p2)]


# ------------------------------------------------------------------ steel truss pieces
def truss_span(M, ctx, a, ax, sd, s0, s1, yd, hw, h_end, rise, col, lattice="x", panel=5.0, top_brace_min=5.2,
               chord=(.22, .30), member=.09):
    """two trusses at +-hw across, from station s0 to s1, deck level yd; top chord y = yd + h_end + rise*sin(pi t)
    joined to the deck by inclined end posts; lattice 'x' (crossed diagonals) or 'warren' (diagonals + verticals);
    cross frames and lateral X bracing between the top chords where the truss is taller than top_brace_min."""
    L = s1 - s0
    n = max(2, int(round(L / panel)))
    ss = np.linspace(s0, s1, n + 1)

    def top(s):
        t = (s - s0) / L
        return yd + h_end + rise * np.sin(np.pi * t)

    pts = {}
    for side in (-1, 1):
        o = sd * hw * side
        bot = [P3(a + ax * s + o, yd) for s in ss]
        tp = [P3(a + ax * s + o, top(s)) for s in ss]
        tp[0], tp[-1] = bot[0], bot[-1]          # end posts lean from the bearing to the first panel point
        pts[side] = (bot, tp)
        for k in range(n):
            M.beam(bot[k], bot[k + 1], chord[0], chord[1], col)                      # bottom chord
            M.beam(tp[k], tp[k + 1], chord[0] * .9, chord[1] * .8, col)              # top chord (and end posts)
            if 0 < k:
                M.beam(bot[k], tp[k], member, member, col, up=(ax[0], 0, ax[1]))    # verticals
            if lattice == "x" or (lattice == "warren" and k % 2 == 0):
                M.beam(bot[k], tp[k + 1], member * .8, member * .8, col, up=(ax[0], 0, ax[1]))
            if lattice == "x" or (lattice == "warren" and k % 2 == 1):
                M.beam(tp[k], bot[k + 1], member * .8, member * .8, col, up=(ax[0], 0, ax[1]))
    for k in range(1, n):                        # floor beams and top cross frames
        M.beam(pts[-1][0][k] - [0, .4, 0], pts[1][0][k] - [0, .4, 0], .16, .35, col)
        if pts[1][1][k][1] - yd > top_brace_min:
            M.beam(pts[-1][1][k], pts[1][1][k], .12, .16, col)
            if k + 1 < n and pts[1][1][k + 1][1] - yd > top_brace_min:
                M.beam(pts[-1][1][k], pts[1][1][k + 1], .06, .06, col)
                M.beam(pts[1][1][k], pts[-1][1][k + 1], .06, .06, col)
            under = (pts[-1][1][k] * .78 + pts[1][1][k] * .22, pts[1][1][k] * .78 + pts[-1][1][k] * .22)
            M.beam(pts[-1][1][k] - [0, .9, 0], under[0], .05, .05, col)               # portal knee braces
            M.beam(pts[1][1][k] - [0, .9, 0], under[1], .05, .05, col)


def oval_pier(M, ctx, p2, sd, half_len, r, y0, y1, col):
    """concrete pier: two round ends joined by a wall, long axis across the bridge"""
    e0, e1 = p2 - sd * half_len, p2 + sd * half_len
    M.column(e0[0], e0[1], y0, y1, r, col, 14)
    M.column(e1[0], e1[1], y0, y1, r, col, 14)
    M.beam(P3(e0, (y0 + y1) / 2), P3(e1, (y0 + y1) / 2), r * .98, (y1 - y0) / 2, col)


def deck_slab(M, a3, b3, nn, w2, t, col_top, col_side, col_bot=None):
    """flat slab between deck points a3, b3 (3-D, top surface), half-width w2, thickness t"""
    L3 = lambda p, o, dy: [p[0] + nn[0] * o, p[1] + dy, p[2] + nn[1] * o]  # noqa: E731
    M.quad([L3(a3, -w2, 0), L3(a3, w2, 0), L3(b3, w2, 0), L3(b3, -w2, 0)], col_top)
    M.quad([L3(a3, -w2, -t), L3(b3, -w2, -t), L3(b3, w2, -t), L3(a3, w2, -t)], col_bot if col_bot is not None else col_side)
    for o in (-w2, w2):
        M.quad([L3(a3, o, -t), L3(b3, o, -t), L3(b3, o, 0), L3(a3, o, 0)], col_side)


# ------------------------------------------------------------------ bascule road bridge (EN 120)
def bascule(M, ctx, bs):
    K = {k: np.array(v, float) for k, v in bs["colours"].items()}
    a, ax, sd, L = frame(ctx, bs)
    y0, y1 = np.array(bs["deck_end_msl"]) + ctx.off
    dy = lambda s: y0 + (y1 - y0) * s / L  # noqa: E731
    hw, w2 = bs["truss_half_m"], bs["width_m"] / 2
    s_end = bs["spans"][-1]["to"]
    # deck: road between the trusses, footways outside with railings
    for s in np.arange(0, s_end, 4.0):
        sb = min(s + 4.0, s_end)
        pa, pb = P3(a + ax * s, dy(s)), P3(a + ax * sb, dy(sb))
        deck_slab(M, pa, pb, sd, hw - .15, .45, K["road"], K["steel"], K["steel"])
        A_, B_ = np.array(pa), np.array(pb)                # asphalt surface with the centre line (street material 4)
        S3 = np.array([sd[0], 0, sd[1]]) * (hw - .2)
        P_ = [A_ - S3 + [0, .47, 0], A_ + S3 + [0, .47, 0], B_ + S3 + [0, .47, 0], A_ - S3 + [0, .47, 0], B_ + S3 + [0, .47, 0], B_ - S3 + [0, .47, 0]]
        M.tri(P_, [0, 1, 0], np.array([[s, -(hw - .2)], [s, hw - .2], [sb, hw - .2], [s, -(hw - .2)], [sb, hw - .2], [sb, -(hw - .2)]]), 4, [0, hw - .2, 1])
        for side in (-1, 1):
            off = np.array([sd[0], 0, sd[1]]) * side
            q0, q1 = pa + off * (hw + .55) + [0, .12, 0], pb + off * (hw + .55) + [0, .12, 0]
            M.beam(q0, q1, .55, .06, K["footway"], up=(0, 1, 0))
            railing(M, pa + [0, .18, 0], pb + [0, .18, 0], off * (w2 - .05), K["steel"])
            M.beam(pa + off * (hw + .2) - [0, .55, 0], pb + off * (hw + .2) - [0, .55, 0], .3, .4, K["steel"])  # stringer
    for sp in bs["spans"]:
        s0, s1 = sp["from"], sp["to"]
        yd = (dy(s0) + dy(s1)) / 2
        if sp["type"] == "arch_truss":
            truss_span(M, ctx, a, ax, sd, s0, s1, yd + .45, hw, 1.6, sp["rise_m"], K["steel"], lattice="x", panel=3.7)
        elif sp["type"] == "lift":                # plate girders of the lifting span
            for side in (-1, 1):
                o = sd * hw * side
                M.beam(P3(a + ax * s0 + o, yd + .3), P3(a + ax * s1 + o, yd + .3), .18, .75, K["steel"])
    for sp in bs["piers_m"]:                     # oval concrete piers
        p2 = a + ax * sp
        M.beam(P3(p2 - sd * (w2 + .3), dy(sp) - .7), P3(p2 + sd * (w2 + .3), dy(sp) - .7), .7, .35, K["concrete"])
        oval_pier(M, ctx, p2, sd, w2 - 1.1, 1.7, min(ctx.g(p2), ctx.off - 3) - .5, dy(sp) - 1.0, K["concrete"])
        # fender piles (dolphins) off both pier noses, up and down stream: a ring of tarred timber / steel piles
        # bound by a rusty band (photo catalogue: "clusters of steel fender piles next to the piers, rust-red to black")
        yb, yt = min(ctx.g(p2), ctx.off - 3) - .5, dy(sp) - 2.2
        for side in (-1, 1):
            cc = p2 + sd * side * (w2 - 1.1 + 1.7 + 2.6)
            for k in range(7):
                q = cc if k == 6 else cc + np.array([np.cos(k * 1.047), np.sin(k * 1.047)]) * .55
                M.column(q[0], q[1], yb, yt + (.25 if k == 6 else (k % 3) * .08), .17, np.array([.10, .085, .07]), 8)
            for yy in (yt - .6, yt - 1.9):
                M.column(cc[0], cc[1], yy, yy + .25, .78, np.array([.30, .15, .08]), 12)
    tw = bs["tower"]                             # lifting tower: four legs, side bracing, top frame, sheaves, cabin
    ta, tb, H = tw["from"], tw["to"], tw["height_m"]
    yd = dy((ta + tb) / 2) + .45
    legs = {}
    for side in (-1, 1):
        o = sd * (hw + .2) * side
        pa_, pb_ = P3(a + ax * ta + o, yd), P3(a + ax * tb + o, yd)
        ta_, tb_ = pa_ + [0, H, 0], pb_ + [0, H, 0]
        legs[side] = (pa_, pb_, ta_, tb_)
        M.beam(pa_, ta_, .28, .28, K["steel"])
        M.beam(pb_, tb_, .28, .28, K["steel"])
        for f0, f1 in ((0, .25), (.25, .5), (.5, .75), (.75, 1.)):   # X bracing in four storeys
            A0, A1 = pa_ + (ta_ - pa_) * f0, pa_ + (ta_ - pa_) * f1
            B0, B1 = pb_ + (tb_ - pb_) * f0, pb_ + (tb_ - pb_) * f1
            M.beam(A0, B1, .07, .07, K["steel"])
            M.beam(B0, A1, .07, .07, K["steel"])
            M.beam(A1, B1, .1, .12, K["steel"])
    for top_ in (2, 3):                          # top frame across the road
        M.beam(legs[-1][top_], legs[1][top_], .3, .35, K["steel"])
    M.beam(legs[-1][2] - [0, 4.5, 0], legs[1][2] - [0, 4.5, 0], .18, .25, K["steel"])
    M.beam(legs[-1][3] - [0, 4.5, 0], legs[1][3] - [0, 4.5, 0], .18, .25, K["steel"])
    mid_a = (legs[-1][2] + legs[-1][3]) / 2
    mid_b = (legs[1][2] + legs[1][3]) / 2
    for f in (.2, .5, .8):                       # three sheaves on the top
        c = mid_a + (mid_b - mid_a) * f + [0, .9, 0]
        e = np.array([ax[0], 0, ax[1]]) * .18
        M.cyl(c - e, c + e, 1.0, K["steel"], 16)
    cab = (legs[-1][0] + legs[-1][1]) / 2 + [0, H * .55, 0] - np.array([sd[0], 0, sd[1]]) * 1.2   # operator's cabin
    M.beam(cab - [0, 1.2, 0], cab + [0, 1.2, 0], 1.3, 1.5, K["cabin"], up=(ax[0], 0, ax[1]))
    for side in (-1, 1):                         # counterweights hanging in the tower, with their cables
        o = np.array([sd[0], 0, sd[1]]) * (hw + .2) * side
        cw = (legs[side][0] + legs[side][1]) / 2 + [0, H * .62, 0] - o * .25
        M.beam(cw - [0, 1.3, 0], cw + [0, 1.3, 0], .9, .55, K["concrete"] * .9, up=(ax[0], 0, ax[1]))
        top_c = (legs[side][2] + legs[side][3]) / 2 + [0, .9, 0] - o * .25
        for e in (-.5, .5):
            ee = np.array([ax[0], 0, ax[1]]) * e
            M.beam(cw + ee + [0, 1.3, 0], top_c + ee, .025, .025, np.array([.12, .12, .12]), ends=False)
        lift = P3(a + ax * ((bs["spans"][1]["from"] + bs["spans"][1]["to"]) / 2), dy(L / 2) + .9)
        M.beam(np.array(lift) + o, top_c + o * .3, .025, .025, np.array([.12, .12, .12]), ends=False)
    for s in np.arange(8.0, s_end - 4, 21.0):    # lamp posts on the footways
        if any(sp_["type"] == "lift" and sp_["from"] - 2 < s < sp_["to"] + 2 for sp_ in bs["spans"]):
            continue
        for side in (-1, 1):
            q = a + ax * s + sd * side * (w2 - .25)
            y = dy(s) + .25
            M.column(q[0], q[1], y, y + 5.2, .07, np.array([.16, .20, .17]), 8)
            M.beam(P3(q, y + 5.2), P3(q - sd * side * .7, y + 5.2), .03, .03, np.array([.16, .20, .17]))
            M.mat, keep = 10, M.mat
            lq = q - sd * side * .7
            M.beam(P3(lq, y + 4.85), P3(lq, y + 5.15), .14, .14, np.array([.95, .85, .6]))
            M.mat = keep
    for s_, sg in ((0.0, -1), (s_end, 1)):       # masonry abutments at both ends
        p2 = a + ax * s_
        gy = ctx.g(p2)
        yt = dy(min(max(s_, 0), L)) - .1
        if yt - gy > .5:
            M.mat, keep = 2.7, M.mat
            M.beam(P3(p2 + ax * sg * 1.5, min(gy, yt - 1) - .5), P3(p2 + ax * sg * 1.5, yt), w2 + .6, 1.6,
                   K["concrete"] * .95, up=(ax[0], 0, ax[1]))
            M.mat = keep
    pts = [a + ax * s for s in (0, s_end)]
    return LineStringPts(pts)


# ------------------------------------------------------------------ railway truss bridge (Linha do Sul, 1925)
def rail_truss(M, ctx, bs):
    K = {k: np.array(v, float) for k, v in bs["colours"].items()}
    a, ax, sd, L = frame(ctx, bs)
    y0, y1 = np.array(bs["deck_end_msl"]) + ctx.off
    dy = lambda s: y0 + (y1 - y0) * s / L  # noqa: E731
    hw = bs["truss_half_m"]
    st = [0.0] + list(bs["piers_m"]) + [L]
    for s in np.arange(0, L, 6.0):               # deck: sleepers on stringers, rails, side walkways
        sb = min(s + 6.0, L)
        pa, pb = P3(a + ax * s, dy(s)), P3(a + ax * sb, dy(sb))
        deck_slab(M, pa, pb, sd, 1.3, .25, K["sleepers"], K["steel"])
        for side in (-1, 1):
            off = np.array([sd[0], 0, sd[1]]) * side
            M.beam(pa + off * .75 + [0, .1, 0], pb + off * .75 + [0, .1, 0], .04, .08, K["rail"])
            M.beam(pa + off * (hw - .55), pb + off * (hw - .55), .6, .04, K["walkway"])
            M.beam(pa + off * hw - [0, .7, 0], pb + off * hw - [0, .7, 0], .2, .5, K["steel"])
    for k in range(len(st) - 1):
        s0, s1 = st[k], st[k + 1]
        ln = s1 - s0
        yd = (dy(s0) + dy(s1)) / 2 + .1
        if ln > 30:
            truss_span(M, ctx, a, ax, sd, s0 + .4, s1 - .4, yd, hw, 3.6, bs["rise_frac"] * ln, K["steel"],
                       lattice="warren", panel=ln / 10, chord=(.25, .32), member=.11)
        else:                                    # short spans: low pony truss
            truss_span(M, ctx, a, ax, sd, s0 + .4, s1 - .4, yd, hw, 1.4, .9, K["steel"], lattice="warren",
                       panel=ln / 5, top_brace_min=99)
    for sp in bs["piers_m"]:                     # round masonry piers with a cap
        p2 = a + ax * sp
        g = min(ctx.g(p2), ctx.off - 3)
        M.column(p2[0], p2[1], g - .5, dy(sp) - 1.25, bs["pier_radius_m"], K["concrete"], 16)
        M.column(p2[0], p2[1], dy(sp) - 1.25, dy(sp) - .85, bs["pier_radius_m"] + .25, K["concrete"], 16)
    return LineStringPts([a, a + ax * L])


# ------------------------------------------------------------------ concrete box-girder viaduct (IC1, A2)
def viaduct(M, ctx, bs):
    K = {k: np.array(v, float) for k, v in bs["colours"].items()}
    a, ax, sd, L = frame(ctx, bs)
    y0, y1 = np.array(bs["deck_end_msl"]) + ctx.off
    sag = bs.get("sag_m", 0.0)
    dy = lambda s: y0 + (y1 - y0) * s / L - sag * np.sin(np.pi * s / L)  # noqa: E731
    w2, gd = bs["width_m"] / 2, bs["girder_depth_m"]
    m0, m1 = bs.get("main_span_m", [L, L])
    for s in np.arange(0, L, 12.0):
        sb = min(s + 12.0, L)
        pa, pb = P3(a + ax * s, dy(s)), P3(a + ax * sb, dy(sb))
        main = m0 - 2 < (s + sb) / 2 < m1 + 2
        deck_slab(M, pa, pb, sd, w2, .35, K["asphalt"], K["concrete"])            # slab with cantilevers
        deck_slab(M, pa - [0, .35, 0], pb - [0, .35, 0], sd, w2 * .55, gd * (1.25 if main else 1) - .35,
                  K["concrete"], K["concrete_shade"])                               # box girder
        for side in (-1, 1):                     # parapets and steel guard rail
            off = np.array([sd[0], 0, sd[1]]) * side
            M.beam(pa + off * (w2 - .2) + [0, .45, 0], pb + off * (w2 - .2) + [0, .45, 0], .2, .45, K["concrete"], ends=False)
            M.beam(pa + off * (w2 - .2) + [0, 1.05, 0], pb + off * (w2 - .2) + [0, 1.05, 0], .05, .05, K["guard"], ends=False)
            M.beam(pa + off * (w2 - 1.2) + [0, .6, 0], pb + off * (w2 - 1.2) + [0, .6, 0], .04, .17, K["guard"], ends=False)
        M.beam(pa + [0, .02, 0], pb + [0, .02, 0], .07, .01, K["marking"], ends=False)        # centre line
    piers = list(np.arange(bs["span_m"], m0 - 1, bs["span_m"])) + [m0, m1] + \
        list(np.arange(m1 + bs["span_m"], L - 5, bs["span_m"]))
    for sp in piers:
        p2 = a + ax * sp
        g = ctx.g(p2)
        yb = dy(sp) - gd * (1.25 if m0 - 1 < sp < m1 + 1 else 1)
        if yb - g < 1.0:
            continue                             # on the embankment: no column
        if m0 - 1 < sp < m1 + 1 or bs.get("single_columns"):
            M.column(p2[0], p2[1], min(g, ctx.off - 3) - .5, yb, bs["column_radius_m"] * 1.25, K["concrete"], 16)
        else:
            for side in (-1, 1):
                q = p2 + sd * side * w2 * .38
                M.column(q[0], q[1], g - .5, yb, bs["column_radius_m"], K["concrete"], 14)
        M.beam(P3(p2 - sd * w2 * .6, yb - .3), P3(p2 + sd * w2 * .6, yb - .3), 1.0, .35, K["concrete"])
    return LineStringPts([a, a + ax * L])


BUILDERS = {"cable_stayed_footbridge": footbridge, "bascule_truss": bascule, "through_truss": rail_truss,
            "girder_viaduct": viaduct}


def axis_points(ctx, bs):
    """the bridge line in the grid frame (to drop OpenStreetMap outlines drawn as buildings)"""
    if bs["kind"] == "cable_stayed_footbridge":
        A = ctx.utm2(bs["axis_utm"])
        c0, ax = A.mean(0), (A[1] - A[0]) / np.linalg.norm(A[1] - A[0])
        return [c0 + ax * bs["axis_from_m"], c0 + ax * bs["axis_to_m"]] + list(ctx.utm2(bs.get("ramp_utm", [])))
    A = ctx.utm2(bs["axis_utm"])
    return [A[0], A[-1]]


def piers_in_water(ctx, bspec, bounds, most=16):
    """[x, z, radius] of the piers and columns that stand in the river (ground below mean sea level), for the
    viewer's wakes behind them (the current parts round each one)"""
    hx, hz = bounds
    out = []
    for bs in bspec:
        a, ax, sd, L = frame(ctx, bs)
        if bs["kind"] == "bascule_truss":
            st, r = list(bs.get("piers_m", [])), 2.0
        elif bs["kind"] == "through_truss":
            st, r = list(bs.get("piers_m", [])), float(bs.get("pier_radius_m", 1.5))
        elif bs["kind"] == "girder_viaduct":
            sp = float(bs.get("span_m", 40))
            st = list(np.arange(sp, L - 1, sp)) + list(bs.get("main_span_m", []))
            r = float(bs.get("column_radius_m", .9))
        else:
            continue
        for s_ in st:
            p2 = a + ax * float(s_)
            if abs(p2[0]) < hx and abs(p2[1]) < hz and ctx.g(p2) - ctx.off < -.2:
                out.append([round(float(p2[0]), 2), round(float(p2[1]), 2), r])
    return out[:most]


def build_all(M, ctx, bspec, bounds):
    """draw every bridge that lies (partly) inside the grid; returns the names drawn"""
    hx, hz = bounds
    done = []
    for bs in bspec:
        A = ctx.utm2(bs["axis_utm"])
        if not ((np.abs(A[:, 0]) < hx) & (np.abs(A[:, 1]) < hz)).any():
            continue
        BUILDERS[bs["kind"]](M, ctx, bs)
        done.append(bs["name"])
    return done
