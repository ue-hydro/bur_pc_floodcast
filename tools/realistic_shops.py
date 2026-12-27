"""Shops, cafés, the market and street furniture of the realistic view, from OpenStreetMap.

DOMAIN/osm_pois.json (Overpass extract, points in UTM 29N): every shop, café, restaurant, bank, pharmacy, hotel,
office and market that OpenStreetMap places in the window gets a shopfront on the wall of the building it stands
in or next to, with a sign carrying its real name (or, when OpenStreetMap has no name, what it is: CAFÉ, FARMÁCIA,
CABELEIREIRO ...). Cafés and restaurants get awnings and tables outside where the pavement allows; pharmacies the
green cross; the Mercado Municipal fronts on all its streets. Benches, recycling bins (ecopontos) and bus stops
stand where OpenStreetMap has them; cars fill the car parks it maps. Street lamps are not mapped in Alcácer: wall
lanterns are drawn every ~22 m along the town's streets and lamp posts along the riverside promenade.

What is real: which business, its kind, its name and where it is. What is drawn: how each shopfront looks.

Materials (the viewer's realistic.js): 5 shopfront (uv metres; tint = height*100+width, kind, random),
6 awning (uv: metres along, 0..1 out [+10 striped]; tint = colour), 7 sign (uv in signs.png; tint.x = glows at
night), 8 glossy paint (cars), 9 glass, 10 lamp glass (lit at night). Others as realistic_bridges.Mesher (2).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import LineString, Point, Polygon

from realistic_landmarks import DARK, STONE, WHITE, box

ATLAS, CW, CH = 2048, 408, 64           # signs.png: 5 x 32 cells of 408 x 64 px
COLS, ROWS = ATLAS // CW, ATLAS // CH

# kind code (the shopfront's interior in the viewer)
SHOP, CAFE, REST, PHARM, BANK, CLOTH, FOOD, HAIR, CIVIC = range(9)
KIND = {"cafe": CAFE, "pastry": CAFE, "bakery": CAFE, "bar": CAFE, "pub": CAFE, "ice_cream": CAFE, "fast_food": CAFE,
        "restaurant": REST, "pharmacy": PHARM, "clinic": PHARM, "optician": PHARM, "dentist": PHARM, "doctors": PHARM,
        "bank": BANK, "insurance": BANK, "estate_agent": BANK, "post_office": BANK, "architect": BANK, "company": BANK,
        "government": BANK, "clothes": CLOTH, "shoes": CLOTH, "gift": CLOTH, "watches": CLOTH, "jewelry": CLOTH,
        "convenience": FOOD, "supermarket": FOOD, "deli": FOOD, "greengrocer": FOOD, "butcher": FOOD,
        "marketplace": FOOD, "variety_store": FOOD, "hairdresser": HAIR, "laundry": HAIR, "beauty": HAIR,
        "hotel": CIVIC, "guest_house": CIVIC, "museum": CIVIC, "library": CIVIC, "townhall": CIVIC, "theatre": CIVIC}
LABEL = {"cafe": "CAFÉ", "restaurant": "RESTAURANTE", "bar": "BAR", "pub": "BAR", "pharmacy": "FARMÁCIA",
         "bank": "BANCO", "post_office": "CTT CORREIOS", "hairdresser": "CABELEIREIRO", "convenience": "MINIMERCADO",
         "clothes": "PRONTO A VESTIR", "shoes": "SAPATARIA", "paint": "DROGARIA", "houseware": "DROGARIA",
         "watches": "OURIVESARIA", "newsagent": "TABACARIA", "optician": "OCULISTA", "funeral_directors": "AGÊNCIA FUNERÁRIA",
         "laundry": "LAVANDARIA", "lottery": "JOGOS SANTA CASA", "bookmaker": "JOGOS SANTA CASA", "bakery": "PADARIA",
         "pastry": "PASTELARIA", "variety_store": "BAZAR", "gift": "ARTESANATO", "pet": "ANIMAIS", "insurance": "SEGUROS",
         "estate_agent": "IMOBILIÁRIA", "architect": "ARQUITETURA", "deli": "MERCEARIA", "clinic": "CLÍNICA",
         "library": "BIBLIOTECA", "museum": "MUSEU", "hotel": "HOTEL", "guest_house": "RESIDENCIAL",
         "supermarket": "SUPERMERCADO", "marketplace": "MERCADO", "townhall": "CÂMARA MUNICIPAL", "car": "AUTOMÓVEIS",
         "ice_cream": "GELADARIA", "fast_food": "SNACK-BAR", "theatre": "CINE-TEATRO", "government": "CONSERVATÓRIA",
         "information": "TURISMO", "kiosk": "QUIOSQUE", "greengrocer": "FRUTARIA", "butcher": "TALHO"}
# sign colours of the brands present (board, letters), plain text (no logos)
BRAND = {"Caixa Geral de Depósitos": ((0, 74, 152), (255, 255, 255)), "Millennium bcp": ((200, 16, 88), (255, 255, 255)),
         "Novo Banco": ((0, 140, 112), (255, 255, 255)), "Crédito Agrícola": ((0, 118, 70), (255, 255, 255)),
         "Banco Montepio": ((30, 40, 60), (255, 255, 255)), "Banco Português de Investimento": ((240, 120, 0), (255, 255, 255)),
         "Lidl": ((0, 75, 160), (255, 222, 0)), "Auchan Supermercado": ((255, 255, 255), (220, 0, 30)),
         "Intermarché Super": ((220, 20, 30), (255, 255, 255))}
FONT_DIR = Path("/System/Library/Fonts")
FONTS = {"serif": [FONT_DIR / "Supplemental/Georgia Bold.ttf"], "sans": [FONT_DIR / "Supplemental/Arial Bold.ttf"],
         "narrow": [FONT_DIR / "Supplemental/Arial Narrow Bold.ttf"]}


def _font(kind, size):
    for p in FONTS[kind] + FONTS["sans"]:
        try:
            return ImageFont.truetype(str(p), size)
        except OSError:
            continue
    return ImageFont.load_default()


def _h(s):
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


class Atlas:
    """signs drawn as text on painted boards, packed in one picture (signs.png)"""

    def __init__(self):
        self.img = Image.new("RGB", (ATLAS, ATLAS), (40, 40, 40))
        self.dr = ImageDraw.Draw(self.img)
        self.cells = {}
        self.cross = self._cell(("__cross__",), self._draw_cross)

    def _cell(self, key, draw):
        if key in self.cells:
            return self.cells[key]
        k = len(self.cells)
        if k >= COLS * ROWS:
            return None
        x0, y0 = (k % COLS) * CW, (k // COLS) * CH
        draw(x0, y0)
        uv = ((x0 + 3) / ATLAS, (y0 + 3) / ATLAS, (x0 + CW - 3) / ATLAS, (y0 + CH - 3) / ATLAS)
        self.cells[key] = uv
        return uv

    def _draw_cross(self, x0, y0):           # pharmacy: green cross on a dark square (left square of the cell)
        d = self.dr
        d.rectangle([x0, y0, x0 + CW, y0 + CH], fill=(18, 22, 20))
        c, a, b = (x0 + CH // 2, y0 + CH // 2), 24, 8
        d.rectangle([c[0] - a, c[1] - b, c[0] + a, c[1] + b], fill=(40, 200, 90))
        d.rectangle([c[0] - b, c[1] - a, c[0] + b, c[1] + a], fill=(40, 200, 90))

    def sign(self, text, board, ink, font):
        def draw(x0, y0):
            d = self.dr
            d.rectangle([x0, y0, x0 + CW - 1, y0 + CH - 1], fill=board)
            edge = tuple(int(v * .7) for v in board)
            d.rectangle([x0 + 2, y0 + 2, x0 + CW - 3, y0 + CH - 3], outline=edge, width=3)
            for size in range(44, 12, -2):
                f = _font(font, size)
                l, t, r, bt = d.textbbox((0, 0), text, font=f)
                if r - l <= CW - 28 and bt - t <= CH - 18:
                    break
            d.text((x0 + (CW - (r - l)) / 2 - l, y0 + (CH - (bt - t)) / 2 - t), text, font=f, fill=ink)
        return self._cell((text, board, ink, font), draw)

    def save(self, path):
        self.img.save(path, optimize=True)


def kind_of(t):
    for k in ("shop", "amenity", "tourism", "office", "craft"):
        if k in t:
            return t[k]
    return None


def style(name, kind, seed):
    """board colour, letter colour and font of a sign"""
    b = BRAND.get(name)
    if b:
        return b[0], b[1], "sans"
    if kind == "pharmacy":
        return (0, 130, 64), (255, 255, 255), "sans"
    if kind == "marketplace":                    # green MERCADO lettering (photographs)
        return (240, 238, 230), (20, 110, 50), "sans"
    if kind == "post_office":
        return (210, 20, 20), (255, 255, 255), "sans"
    if KIND.get(kind) in (CAFE, REST):
        pal = [((22, 58, 38), (236, 214, 160)), ((92, 22, 24), (240, 226, 190)), ((20, 20, 22), (230, 200, 120)),
               ((86, 56, 32), (245, 235, 210)), ((235, 228, 210), (60, 30, 20))]
        bd, ink = pal[int(seed * len(pal)) % len(pal)]
        return bd, ink, "serif"
    if KIND.get(kind) == CIVIC:
        return (205, 198, 182), (40, 36, 30), "serif"
    if KIND.get(kind) == HAIR:
        return (18, 18, 18), (245, 245, 245), "sans"
    pal = [((245, 243, 236), (20, 34, 80)), ((250, 250, 250), (20, 20, 20)), ((24, 44, 90), (255, 255, 255)),
           ((150, 20, 30), (255, 255, 255)), ((230, 200, 60), (30, 30, 30))]
    bd, ink = pal[int(seed * len(pal)) % len(pal)]
    return bd, ink, "narrow" if seed > .5 else "sans"


def sign_text(t, kind):
    nm = (t.get("name") or t.get("brand") or "").strip()
    if not nm:
        return LABEL.get(kind, "")
    if nm == "Banco Português de Investimento":
        nm = "BPI"
    return nm.upper() if len(nm) <= 24 else nm


class Walls:
    """street walls of the buildings: where shopfronts go, with the stretches already taken"""

    def __init__(self, B, tree, tops, ground):
        self.B, self.tree, self.tops, self.ground = B, tree, tops, ground
        self.used = {}

    def edges(self, bi):
        e = np.array(self.B[bi].exterior.coords)[:-1]
        if not Polygon(e).exterior.is_ccw:
            e = e[::-1]
        for q in range(len(e)):
            a0, b0 = e[q], e[(q + 1) % len(e)]
            ln = float(np.hypot(*(b0 - a0)))
            if ln < 2.4:
                continue
            u = (b0 - a0) / ln
            n = np.array([u[1], -u[0]])
            mid = (a0 + b0) / 2 + n * 1.0
            if any(i != bi and self.B[i].contains(Point(*mid)) for i in self.tree.query(Point(*mid))):
                continue                         # party wall
            yield q, a0, u, n, ln

    def place(self, p2, width, maxd=16.0, only=None):
        """the nearest free street wall to p2: (building, a0, u, n, s0, s1)"""
        P = Point(*p2)
        best = []
        for bi in (only if only is not None else self.tree.query(P.buffer(maxd))):
            if bi not in self.tops:
                continue
            for q, a0, u, n, ln in self.edges(bi):
                s = float(np.clip(np.dot(np.asarray(p2) - a0, u), 0, ln))
                d = float(np.hypot(*(a0 + u * s - p2)))
                side = float(np.dot(np.asarray(p2) - (a0 + u * s), n))
                if d <= maxd:
                    best.append((d + (2.0 if side < -.5 else 0), bi, q, a0, u, n, ln, s))
        for _, bi, q, a0, u, n, ln, s in sorted(best, key=lambda r: r[0]):
            w = min(width, ln - .3)
            if w < 1.8:
                continue
            taken = self.used.setdefault((bi, q), [])
            for c in [s] + [s + k * d for k in range(1, 8) for d in (w * .55, -w * .55)]:
                s0 = float(np.clip(c - w / 2, .15, ln - .15 - w))
                if all(s0 + w + .1 <= t0 or s0 >= t1 + .1 for t0, t1 in taken):
                    taken.append((s0, s0 + w))
                    return bi, a0, u, n, s0, s0 + w
        return None


def P3(p2, y):
    return [float(p2[0]), float(y), float(p2[1])]


def shopfront(tri, M, atlas, W, t, kind, nm, seed, terrace_ok):
    """one shopfront on a placed wall stretch W = (building, a0, u, n, s0, s1)"""
    bi, a0, u, n, s0, s1 = W
    w = s1 - s0
    pa, pb = a0 + u * s0, a0 + u * s1
    g = float(min(W_ground(pa, n), W_ground(pb, n)))
    top = TOPS[bi]
    hf = float(np.clip(top - g - .7, 2.4, 3.0))
    o = n * .035
    A, Bq = pa + o, pb + o
    P = [P3(A, g - .25), P3(Bq, g - .25), P3(Bq, g + hf), P3(A, g - .25), P3(Bq, g + hf), P3(A, g + hf)]
    uv = [[0, -.25], [w, -.25], [w, hf], [0, -.25], [w, hf], [0, hf]]
    kd = KIND.get(kind, SHOP)
    tri(P, [n[0], 0, n[1]], np.array(uv), 5, [round(hf * 10) * 100 + w, kd, seed])
    # sign: on the wall above the front, or on its fascia when the house is low
    bd, ink, font = style(t.get("brand") or t.get("name"), kind, seed)
    txt = sign_text(t, kind)
    cell = atlas.sign(txt, bd, ink, font) if txt else None
    if cell:
        y0, y1 = (g + hf + .10, g + hf + .58) if top - (g + hf) > 1.0 else (g + hf - .48, g + hf - .06)
        sw = min(w - .1, max(1.6, (y1 - y0) * CW / CH * 1.05))
        c = (pa + pb) / 2 + n * .07
        L0, L1 = c - u * sw / 2, c + u * sw / 2
        tri([P3(L0, y0), P3(L1, y0), P3(L1, y1), P3(L0, y0), P3(L1, y1), P3(L0, y1)], [n[0], 0, n[1]],
            np.array([[cell[2], cell[3]], [cell[0], cell[3]], [cell[0], cell[1]], [cell[2], cell[3]], [cell[0], cell[1]], [cell[2], cell[1]]]),
            7, [1.0 if kind in ("pharmacy", "hotel", "guest_house", "bar", "pub", "restaurant", "cafe") else .3, 0, 0])
    if kind == "pharmacy":                       # green cross sticking out from the wall
        cx = atlas.cross
        uc = (cx[0], cx[1], cx[0] + (CH - 6) / ATLAS, cx[3])
        base = pb - u * .35
        yb = g + hf + .25
        for sd in (1, -1):
            nn = u * sd
            q0, q1 = base + n * .15 + nn * .01, base + n * .85 + nn * .01
            tri([P3(q0, yb), P3(q1, yb), P3(q1, yb + .7), P3(q0, yb), P3(q1, yb + .7), P3(q0, yb + .7)], [nn[0], 0, nn[1]],
                np.array([[uc[0], uc[3]], [uc[2], uc[3]], [uc[2], uc[1]], [uc[0], uc[3]], [uc[2], uc[1]], [uc[0], uc[1]]]), 7, [3.0, 0, 0])
        M.beam(P3(base + n * .02, yb + .35), P3(base + n * .16, yb + .35), .02, .02, DARK)
    # awning
    pa_ = 0 if kind == "supermarket" else {CAFE: .80, REST: .75, FOOD: .6, CLOTH: .3, SHOP: .25}.get(kd, .1)
    if _h(nm + "aw") < pa_:
        pal = [(.12, .30, .18), (.46, .09, .08), (.52, .08, .07), (.10, .14, .32), (.84, .80, .68), (.70, .34, .10), (.14, .14, .14)]
        col = pal[int(_h(nm + "c") * len(pal)) % len(pal)]
        stripes = 10.0 if _h(nm + "s") < .4 else 0.0
        out = 1.35 if kd in (CAFE, REST) else 1.0
        yt, yo = g + hf - .08, g + hf - .55
        Ta, Tb = pa - u * .1 + n * .06, pb + u * .1 + n * .06
        Oa, Ob = Ta + n * out, Tb + n * out
        nrm = np.array([n[0] * .45, 1.0, n[1] * .45]) / np.hypot(.45, 1)
        ww = w + .2
        tri([P3(Ta, yt), P3(Tb, yt), P3(Ob, yo), P3(Ta, yt), P3(Ob, yo), P3(Oa, yo)], nrm,
            np.array([[0, stripes], [ww, stripes], [ww, 1 + stripes], [0, stripes], [ww, 1 + stripes], [0, 1 + stripes]]), 6, col)
        tri([P3(Oa, yo), P3(Ob, yo), P3(Ob, yo - .24), P3(Oa, yo), P3(Ob, yo - .24), P3(Oa, yo - .24)], [n[0], 0, n[1]],
            np.array([[0, 1 + stripes], [ww, 1 + stripes], [ww, 1.24 + stripes], [0, 1 + stripes], [ww, 1.24 + stripes], [0, 1.24 + stripes]]), 6, col)
        STATS["awnings"] += 1
        for E, O, sd in ((Ta, Oa, -1), (Tb, Ob, 1)):
            tri([P3(E, yt), P3(O, yo), P3(O, yo - .24)], [u[0] * sd, 0, u[1] * sd],
                np.array([[0, stripes], [0, 1 + stripes], [0, 1.24 + stripes]]), 6, col)
    # tables outside
    if kd in (CAFE, REST) and terrace_ok(pa, pb, n):
        k = max(1, min(3, int(w / 1.7)))
        chair = [(.62, .62, .64), (.90, .90, .88), (.30, .20, .12)][int(_h(nm + "ch") * 3) % 3]
        parasol = _h(nm + "p") < .5
        pcol = [(.62, .10, .10), (.62, .10, .10), (.92, .90, .84), (.14, .30, .20)][int(_h(nm + "pc") * 4) % 4]   # red is the most common (photos)
        for j in range(k):
            c2 = pa + u * (w * (j + .5) / k) + n * 1.9
            gy = float(W_ground(c2, n * 0))
            M.cyl(P3(c2, gy + .72), P3(c2, gy + .76), .36, (.85, .84, .80), sides=12)
            M.cyl(P3(c2, gy), P3(c2, gy + .72), .03, DARK, sides=6, cap=False)
            for sd in (-1, 1):
                cc = c2 + u * sd * .62
                box(M, cc, u, n, .2, .2, gy + .42, gy + .46, chair)
                box(M, cc + u * sd * .19, u, n, .02, .2, gy + .46, gy + .86, chair)
                for lx in (-.17, .17):
                    for lz in (-.17, .17):
                        q = cc + u * lx + n * lz
                        M.beam(P3(q, gy), P3(q, gy + .42), .012, .012, chair, ends=False)
            if parasol:
                M.cyl(P3(c2, gy + .76), P3(c2, gy + 2.3), .022, (.80, .80, .78), sides=6, cap=False)
                cone(M, c2, gy + 2.0, gy + 2.45, 1.15, pcol)
    return True


def cone(M, c2, y0, y1, r, col, sides=8):
    ap = np.array(P3(c2, y1))
    an = np.linspace(0, 2 * np.pi, sides + 1)
    for k in range(sides):
        a = np.array(P3((c2[0] + r * np.cos(an[k]), c2[1] + r * np.sin(an[k])), y0))
        b = np.array(P3((c2[0] + r * np.cos(an[k + 1]), c2[1] + r * np.sin(an[k + 1])), y0))
        nn = np.cross(b - a, ap - a)
        nn /= np.linalg.norm(nn) or 1
        if nn[1] < 0:
            a, b, nn = b, a, -nn
        M.tri([a, b, ap], nn, np.zeros((3, 2)), M.mat, col)
        M.tri([b, a, ap], -nn, np.zeros((3, 2)), M.mat, col)


CAR_COLS = [(.55, .56, .58)] * 6 + [(.86, .86, .85)] * 5 + [(.05, .05, .06)] * 4 + [(.12, .20, .42)] * 2 + \
           [(.55, .06, .06)] * 2 + [(.30, .32, .30), (.45, .40, .30)]


# side profiles (metres from the front bumper): (x, hood/belt line, roof line); greenhouse where roof > belt
CAR_TYPES = {
    "hatch": (4.0, 1.72, [(0, .62, .62), (.15, .82, .82), (.95, .98, .98), (1.75, 1.02, 1.46), (3.35, 1.04, 1.46),
                          (3.85, 1.02, 1.18), (4.0, .92, .92)]),
    "sedan": (4.6, 1.78, [(0, .60, .60), (.18, .80, .80), (1.20, .95, .95), (1.95, .99, 1.42), (3.05, 1.00, 1.42),
                          (3.70, .99, 1.02), (4.45, .98, .98), (4.6, .85, .85)]),
    "suv": (4.45, 1.84, [(0, .70, .70), (.18, .95, .95), (1.05, 1.10, 1.10), (1.70, 1.14, 1.66), (3.95, 1.16, 1.66),
                         (4.35, 1.14, 1.40), (4.45, 1.00, 1.00)]),
    "van": (4.8, 1.86, [(0, .70, .70), (.2, .95, .95), (.75, 1.08, 1.08), (1.35, 1.12, 1.92), (4.7, 1.12, 1.92), (4.8, 1.0, 1.0)]),
}


def smooth_normals(rows, crease_deg=48.0):
    """rounded bodywork without more triangles: each vertex takes the mean normal of the faces that meet it at less
    than crease_deg (same material); sharper edges (bumper corners, wheel arches, glass against paint) stay crisp"""
    P = np.array([r[0] for r in rows], float)
    N = np.array([r[1] for r in rows], float)
    Mt = np.array([r[3] for r in rows], float)
    key = [(round(p[0], 3), round(p[1], 3), round(p[2], 3), m) for p, m in zip(P, Mt)]
    groups = {}
    for i, k in enumerate(key):
        groups.setdefault(k, []).append(i)
    c = np.cos(np.radians(crease_deg))
    out = list(rows)
    for idx in groups.values():
        if len(idx) < 2:
            continue
        nn = N[idx] / np.maximum(np.linalg.norm(N[idx], axis=1, keepdims=True), 1e-9)
        for a_, i in enumerate(idx):
            sel = nn @ nn[a_] > c
            m = nn[sel].sum(0)
            m /= max(np.linalg.norm(m), 1e-9)
            r = rows[i]
            out[i] = (r[0], tuple(float(x) for x in m), r[2], r[3])
    return out


def car_mesh(kind="hatch"):
    """local car mesh (x right, y up, z forward from the centre): rows of (position, normal, uv, material)
    uv = (metres from the front bumper, metres above the road); materials 8 paint, 9 glass, 2 tyre, 2.2 rim"""
    L, W, prof = CAR_TYPES[kind]
    y0 = .24
    out = []

    def sec(zf, yb, yr):
        w2 = W / 2
        cab = yr > yb + .05
        t2 = w2 * (.78 if cab else .96)
        shoulder = yb + (.05 if cab else 0)
        return [(-w2 + .06, y0), (w2 - .06, y0), (w2, y0 + .14), (w2 * .995, yb - .05), (w2 * .965, shoulder),
                (t2, yr - .03), (t2 - .06, yr), (-t2 + .06, yr), (-t2, yr - .03), (-w2 * .965, shoulder), (-w2 * .995, yb - .05),
                (-w2, y0 + .14)], cab
    # more stations: interpolate the profile every ~0.25 m for smooth hood, windscreen and roof
    zs = np.linspace(0, L, max(10, int(L / .25)))
    P = np.array(prof)
    rows = []
    for z in zs:
        yb, yr = np.interp(z, P[:, 0], P[:, 1]), np.interp(z, P[:, 0], P[:, 2])
        e = min(z, L - z)                              # rounded ends: the section shrinks in the last 25 cm
        k = 1 - (1 - min(1, e / .25)) ** 2 * .18
        pts, cab = sec(z, yb, yr)
        rows.append(([(x * k, y) for x, y in pts], z, cab, yb, yr))
    n = len(rows[0][0])
    # vertex normals: average of the two faces around each section point (smooth sides), per row
    def face_n(r, e):
        a, b = r[0][e], r[0][(e + 1) % n]
        d = np.array([b[0] - a[0], b[1] - a[1]])
        nn = np.array([d[1], -d[0]]); ln = np.hypot(*nn) or 1
        return nn / ln
    for i in range(len(rows) - 1):
        A, B_ = rows[i], rows[i + 1]
        za, zb = L / 2 - A[1], L / 2 - B_[1]
        for e in range(n):
            j = (e + 1) % n
            side_glass = (A[2] and B_[2]) and e in (4, 8)       # side windows: shoulder to the roof edge
            screen = (A[2] or B_[2]) and e in (5, 6, 7) and abs(A[4] - B_[4]) > .04   # windscreen / rear window
            m = 9 if (side_glass or screen) else 8
            corners = [(A, e, za), (A, j, za), (B_, j, zb), (B_, e, zb)]
            vs = []
            for R_, idx, zz in corners:
                x, y = R_[0][idx]
                nprev, nnext = face_n(R_, (idx - 1) % n), face_n(R_, idx % n)
                nv = nprev + nnext if (m == 8) else face_n(R_, e)
                nv = nv / (np.hypot(*nv) or 1)
                slope = (B_[4] - A[4]) / max(1e-3, abs(zb - za)) if e in (6, 7) else 0
                n3 = np.array([nv[0], nv[1], slope * .6 * np.sign(zb - za) * -1])
                n3 /= np.linalg.norm(n3)
                vs.append(([x, y, zz], n3, [L / 2 - zz, y], m))
            for t in (0, 1, 2, 0, 2, 3):
                out.append(vs[t])
    for R_, sgn in ((rows[0], 1), (rows[-1], -1)):   # ends: bumper faces
        zz = L / 2 - R_[1]
        ring = R_[0]
        c = [0, (y0 + R_[3]) / 2, zz]
        for e in range(n):
            a, b = ring[e], ring[(e + 1) % n]
            if a[1] > R_[3] + .02 and b[1] > R_[3] + .02:
                continue
            for p in ([*c], [a[0], a[1], zz], [b[0], b[1], zz]):
                out.append((p, [0, 0, sgn], [L / 2 - p[2], p[1]], 8))
    # wheels: tyre and rim, set in under the body
    for zc in (L / 2 - .80, -(L / 2 - .82)):
        for sx in (-1, 1):
            xc = sx * (W / 2 - .13)
            an = np.linspace(0, 2 * np.pi, 13)
            for k in range(12):
                c0, s0, c1, s1 = np.cos(an[k]), np.sin(an[k]), np.cos(an[k + 1]), np.sin(an[k + 1])
                q = [[xc - .11, .31 + .31 * s0, zc + .31 * c0], [xc + .11, .31 + .31 * s0, zc + .31 * c0],
                     [xc + .11, .31 + .31 * s1, zc + .31 * c1], [xc - .11, .31 + .31 * s1, zc + .31 * c1]]
                nn = [0, (s0 + s1) / 2, (c0 + c1) / 2]
                for t in (0, 1, 2, 0, 2, 3):
                    out.append((q[t], nn, [0, 0], 2))
                xo = xc + sx * .112
                for p in ([xo, .31, zc], [xo, .31 + .20 * s0, zc + .20 * c0], [xo, .31 + .20 * s1, zc + .20 * c1]):
                    out.append((p, [sx, 0, 0], [0, 0], 2.2))
    return out


_CAR_CACHE = {}


KIND_I = {"hatch": 0, "sedan": 1, "suv": 2, "van": 3}


def car(M, c2, u, v, gy, col, kind="hatch"):
    """a parked car, front along +v: listed for the viewer (parked_cars in car.json), which draws it from the shared
    body of its kind (car_mesh) with a soft contact shadow; not baked into the scene mesh"""
    SHADOWS.append([round(float(c2[0]), 2), round(float(gy), 2), round(float(c2[1]), 2), round(float(v[0]), 3), round(float(v[1]), 3),
                    KIND_I[kind], round(col[0], 3), round(col[1], 3), round(col[2], 3)])


SHADOWS = []


def car_kind(r):
    return "hatch" if r < .48 else "sedan" if r < .70 else "suv" if r < .88 else "van"


def lantern(M, p2, n, y):
    """wall lantern: iron bracket and a lit glass box"""
    M.mat = 2
    M.beam(P3(p2 + n * .02, y), P3(p2 + n * .48, y), .018, .018, DARK)
    c = p2 + n * .48
    box(M, c, (1, 0), (0, 1), .11, .11, y - .42, y - .38, DARK)
    M.mat = 10
    box(M, c, (1, 0), (0, 1), .09, .09, y - .38, y - .08, (.95, .85, .60), top=False)
    M.mat = 2
    box(M, c, (1, 0), (0, 1), .13, .13, y - .08, y - .02, DARK)


def build(tri, M, pois, ways, utm2, ground, B, tree, tops, out_dir):
    global TOPS, W_ground, STATS
    TOPS = tops
    _g = ground

    def ground(x, z):                            # one point
        return _g(np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(z, float)))[0]

    def W_ground(p2, n):
        q = np.asarray(p2) + np.asarray(n) * .6
        return float(ground(q[0], q[1]))

    walls = Walls(B, tree, tops, ground)
    atlas = Atlas()
    stats = STATS = dict(shops=0, signs=0, awnings=0, benches=0, ecopontos=0, bus_stops=0, lanterns=0, lamp_posts=0, cars=0)

    def free(p2, r=.4):
        P = Point(*p2).buffer(r)
        return not any(B[i].intersects(P) for i in tree.query(P))

    def terrace_ok(pa, pb, n):
        for f in (.25, .5, .75):
            m = pa + (pb - pa) * f
            if not (free(m + n * 1.9, .9) and free(m + n * 3.6, .3)):
                return False
        return True

    P2 = [(p, utm2([p["utm"]])[0]) for p in pois]
    # the market first (fronts on all its street walls), then the shops nearest to their building first
    market = [x for x in P2 if x[0]["tags"].get("name") == "Mercado Municipal"]
    for p, xy in market:
        hit = tree.query(Point(*xy).buffer(25))
        bi = min(hit, key=lambda i: B[i].distance(Point(*xy))) if len(hit) else None
        if bi is None:
            continue
        first = True
        for q, a0, u, n, ln in list(walls.edges(bi)):
            if ln < 3:
                continue
            Wp = walls.place(a0 + u * ln / 2, min(ln - .4, 7.0), maxd=1, only=[bi])
            if Wp:
                t = dict(p["tags"]) if first else {"shop": "greengrocer"}
                shopfront(tri, M, atlas, Wp, t if first else {"name": ""}, "marketplace" if first else "greengrocer",
                          p["id"] + str(q), _h(p["id"] + str(q)), terrace_ok)
                first = False
                stats["shops"] += 1
    shops = []
    for p, xy in P2:
        t = p["tags"]
        k = kind_of(t)
        if not k or t.get("name") == "Mercado Municipal" or k in ("parking", "bench", "recycling", "waste_basket", "toilets",
                                                                    "drinking_water", "fountain", "bicycle_parking", "school",
                                                                    "kindergarten", "artwork", "viewpoint", "picnic_site",
                                                                    "camp_site", "caravan_site", "attraction", "atm", "post_box",
                                                                    "telephone", "taxi", "marina", "bird_hide", "playground",
                                                                    "swimming_pool", "fire_station", "police", "information",
                                                                    "vending_machine", "ship", "memorial", "wayside_cross",
                                                                    "archaeological_site", "kiosk", "fuel", "car_wash", "yes"):
            continue
        hit = tree.query(Point(*xy).buffer(16))
        d = min((B[i].distance(Point(*xy)) for i in hit), default=99)
        shops.append((d, p, xy, k))
    for d, p, xy, k in sorted(shops, key=lambda r: r[0]):
        t = p["tags"]
        wid = 9.0 if k == "supermarket" else 4.2 if KIND.get(k) in (BANK, REST) else 3.4
        Wp = walls.place(xy, wid)
        if not Wp:
            continue
        shopfront(tri, M, atlas, Wp, t, k, p["id"], _h(p["id"]), terrace_ok)
        stats["shops"] += 1
    # furniture where OpenStreetMap has it, turned along the nearest street
    lines = []
    for wy in ways:
        tg = wy.get("tags") or {}
        if "highway" in tg and len(wy.get("utm") or []) >= 2:
            lines.append((tg, LineString(utm2(wy["utm"]))))

    def along(xy):
        P = Point(*xy)
        tg, ln = min(lines, key=lambda r: r[1].distance(P))
        s = ln.project(P)
        a, b = np.array(ln.interpolate(max(0, s - 1)).coords[0]), np.array(ln.interpolate(min(ln.length, s + 1)).coords[0])
        u = (b - a) / (np.hypot(*(b - a)) or 1)
        n = np.array([u[1], -u[0]])
        c = np.array(ln.interpolate(s).coords[0])
        if np.dot(np.asarray(xy) - c, n) < 0:
            n = -n
        return u, n                               # n: from the street towards the point
    M.mat = 2
    for p, xy in P2:
        t = p["tags"]
        am = t.get("amenity")
        if am == "bench" and lines:
            u, n = along(xy)
            gy = float(ground(*xy))
            wood = (.42, .28, .16)
            for sx in (-.75, .75):
                box(M, xy + u * sx, u, n, .04, .24, gy, gy + .44, DARK)
            box(M, xy, u, n, .95, .23, gy + .42, gy + .47, wood)
            box(M, xy + n * .24, u, n, .95, .03, gy + .55, gy + .90, wood)
            stats["benches"] += 1
        elif am == "recycling" and lines:
            u, n = along(xy)
            gy = float(ground(*xy))
            for j, col in enumerate(((.10, .34, .70), (.95, .78, .10), (.16, .50, .22))):
                c = xy + u * (j - 1) * 1.55
                box(M, c, u, n, .70, .70, gy, gy + 1.55, col)
                box(M, c, u, n, .74, .74, gy + 1.55, gy + 1.65, (.30, .30, .30))
            stats["ecopontos"] += 1
        elif t.get("highway") == "bus_stop":
            gy = float(ground(*xy))
            M.cyl(P3(xy, gy), P3(xy, gy + 2.7), .04, (.55, .56, .58), sides=6)
            box(M, np.asarray(xy) + [0, .05], (1, 0), (0, 1), .25, .02, gy + 2.2, gy + 2.7, (.10, .30, .65))
            stats["bus_stops"] += 1
        elif t.get("highway") == "crossing" and t.get("crossing") != "unmarked" and lines:   # zebra crossing on the road
            P_ = Point(*xy)
            tg_, ln_ = min(lines, key=lambda r: r[1].distance(P_))
            if ln_.distance(P_) > 3 or tg_.get("highway") in ("footway", "path", "steps", "pedestrian", "track"):
                continue
            s_ = ln_.project(P_)
            a_, b_ = np.array(ln_.interpolate(max(0, s_ - 1)).coords[0]), np.array(ln_.interpolate(min(ln_.length, s_ + 1)).coords[0])
            uu = (b_ - a_) / (np.hypot(*(b_ - a_)) or 1); nn = np.array([uu[1], -uu[0]])
            c = np.array(ln_.interpolate(s_).coords[0])
            hw = {"primary": 4.5, "secondary": 4.0, "tertiary": 3.5, "trunk": 5.0}.get(tg_.get("highway"), 2.8)
            for o in np.arange(-hw + .35, hw - .2, 1.0):
                q = c + nn * o
                gq = float(ground(*q)) + .11
                M.quad([P3(q - uu * 1.5 - nn * .25, gq), P3(q + uu * 1.5 - nn * .25, gq), P3(q + uu * 1.5 + nn * .25, gq), P3(q - uu * 1.5 + nn * .25, gq)],
                       (.84, .84, .80), out=np.array(P3(q, gq - 1)))
            stats.setdefault("crossings", 0); stats["crossings"] += 1
        elif t.get("highway") in ("stop", "give_way") and lines:   # the sign on a post, facing the traffic
            u, n = along(xy)
            gy = float(ground(*xy)); p0 = np.asarray(xy) + n * 2.2
            M.cyl(P3(p0, gy), P3(p0, gy + 2.3), .035, (.55, .56, .58), sides=6)
            ctr = np.array(P3(p0, gy + 2.1)) + np.array([u[0], 0, u[1]]) * .04
            ux, uy = np.array([n[0], 0, n[1]]), np.array([0, 1.0, 0])
            if t["highway"] == "stop":
                ring = [ctr + (ux * np.cos(a) + uy * np.sin(a)) * .36 for a in np.linspace(np.pi / 8, 2 * np.pi + np.pi / 8, 9)[:-1]]
                col = (.70, .06, .07)
            else:
                ring = [ctr + (ux * np.cos(a) + uy * np.sin(a)) * .42 for a in (-np.pi / 2, np.pi / 2 + 2 * np.pi / 3, np.pi / 2 - 2 * np.pi / 3)][::-1]
                ring = [ctr + uy * .05 + (r - ctr) for r in ring]
                col = (.75, .08, .08)
            fn = np.array([u[0], 0, u[1]])
            for k in range(len(ring)):
                M.tri([ctr + fn * .005, ring[k], ring[(k + 1) % len(ring)]], fn, np.zeros((3, 2)), 2, col)
                M.tri([ctr - fn * .005, ring[(k + 1) % len(ring)], ring[k]], -fn, np.zeros((3, 2)), 2, (.6, .6, .6))
            if t["highway"] == "give_way":            # white inner triangle
                inner = [ctr + uy * .05 + (r - ctr - uy * .05) * .62 + fn * .01 for r in ring]
                M.tri(inner, fn, np.zeros((3, 2)), 2, (.88, .88, .86))
            stats.setdefault("signs_road", 0); stats["signs_road"] += 1
        elif t.get("barrier") == "bollard":
            gy = float(ground(*xy))
            M.cyl(P3(xy, gy), P3(xy, gy + .9), .07, (.13, .17, .14), sides=8)
            stats.setdefault("bollards", 0); stats["bollards"] += 1
        elif am in ("drinking_water", "fountain"):
            gy = float(ground(*xy))
            box(M, xy, (1, 0), (0, 1), .18, .18, gy, gy + .95, STONE)
    # lanterns on the walls along the town's streets; lamp posts along the riverside promenade
    town = {"residential", "pedestrian", "living_street", "tertiary", "secondary", "primary", "unclassified", "footway", "steps"}
    river = ("Passeio do Sado", "Avenida João Soares Branco")
    for tg, ln in lines:
        if tg.get("highway") not in town:
            continue
        riv = tg.get("name") in river
        step = 24.0 if riv else 22.0
        for s in np.arange(step / 2, ln.length, step):
            c = np.array(ln.interpolate(s).coords[0])
            a, b = np.array(ln.interpolate(max(0, s - 1)).coords[0]), np.array(ln.interpolate(min(ln.length, s + 1)).coords[0])
            u = (b - a) / (np.hypot(*(b - a)) or 1)
            n = np.array([u[1], -u[0]])
            if riv:
                sd = n if free(c + n * 7, 3) or not free(c - n * 7, 3) else -n   # the open side (the river)
                q = c + sd * 4.0
                if not free(q, .5):
                    continue
                gy = float(ground(*q))
                M.mat = 2
                M.cyl(P3(q, gy), P3(q, gy + 4.2), .07, (.14, .18, .16), sides=8)
                lantern(M, q - sd * .02, -sd, gy + 4.35)
                stats["lamp_posts"] += 1
                continue
            hit = tree.query(Point(*c).buffer(8))
            bestw = None
            for bi in hit:
                if bi not in tops:
                    continue
                d = B[bi].exterior.distance(Point(*c))
                if d < 7 and (bestw is None or d < bestw[0]):
                    bestw = (d, bi)
            if not bestw:
                continue
            ext = B[bestw[1]].exterior
            pw = np.array(ext.interpolate(ext.project(Point(*c))).coords[0])
            nw = c - pw
            nl = np.hypot(*nw)
            if nl < .5:
                continue
            nw /= nl
            gy = float(ground(*(pw + nw * .6)))
            y = min(gy + 3.7, tops[bestw[1]] - .5)
            if y - gy < 2.6:
                continue
            lantern(M, pw, nw, y)
            stats["lanterns"] += 1
    # cars in the car parks OpenStreetMap maps
    rng = np.random.default_rng(5)
    for wy in ways:
        tg = wy.get("tags") or {}
        if tg.get("amenity") != "parking" or len(wy.get("utm") or []) < 4:
            continue
        poly = Polygon(utm2(wy["utm"])).buffer(0)
        if poly.is_empty or poly.area < 60 or poly.area > 40000:
            continue
        rr = np.array(poly.minimum_rotated_rectangle.exterior.coords)[:4]
        e1, e2 = rr[1] - rr[0], rr[2] - rr[1]
        u = e1 / np.hypot(*e1) if np.hypot(*e1) >= np.hypot(*e2) else e2 / np.hypot(*e2)
        v = np.array([-u[1], u[0]])
        inner = poly.buffer(-1.2)
        c0 = np.array(poly.centroid.coords[0])
        L = np.hypot(*e1) + np.hypot(*e2)
        for i in np.arange(-L, L, 2.6):
            for j in np.arange(-L, L, 11.0):
                for row in (0, 1):
                    c = c0 + u * i + v * (j + row * 5.0)
                    if not inner.contains(Point(*c)) or not free(c, 1.8) or rng.random() > .30:
                        continue
                    car(M, c, u, v * (1 if row else -1), float(ground(*c)), CAR_COLS[int(rng.random() * len(CAR_COLS))], car_kind(rng.random()))
                    stats["cars"] += 1
    # cars parked along the kerb of the town's ordinary streets (not pedestrian ones), where the street is wide enough
    for tg, ln in lines:
        if tg.get("highway") not in ("residential", "tertiary", "unclassified", "secondary") or tg.get("name") in river:
            continue
        for s in np.arange(4.0, ln.length - 4, 5.6):
            if rng.random() > .22 or stats["cars"] > 800:
                continue
            c = np.array(ln.interpolate(s).coords[0])
            a_, b_ = np.array(ln.interpolate(max(0, s - 1)).coords[0]), np.array(ln.interpolate(min(ln.length, s + 1)).coords[0])
            uu = (b_ - a_) / (np.hypot(*(b_ - a_)) or 1)
            nn = np.array([uu[1], -uu[0]])
            sd = 1 if rng.random() < .5 else -1
            q = c + nn * sd * 2.4
            if not free(q, 1.3):
                continue
            if not free(c, 2.2):                 # street narrower than ~5 m: no parking
                continue
            car(M, q, nn, uu * sd, float(ground(*q)), CAR_COLS[int(rng.random() * len(CAR_COLS))], car_kind(rng.random()))
            stats["cars"] += 1
    # everyday clutter of the old town (photographs): air-conditioners on the walls, satellite dishes and TV aerials
    # at the eaves, and the telephone / power cables that sag across the streets from wall to wall
    rngc = np.random.default_rng(23)
    M.mat = 2
    town_c = Point(0, -60)
    for bi in list(tops.keys()):
        if B[bi].centroid.distance(town_c) > 1300 or B[bi].area > 900:
            continue
        ed = list(walls.edges(bi))
        if not ed:
            continue
        top = tops[bi]
        if rngc.random() < .22:                      # air-conditioner on a street wall
            q, a0, u, n, ln = ed[int(rngc.random() * len(ed))]
            c = a0 + u * (ln * (.2 + .6 * rngc.random()))
            g = float(ground(*(c + n * .6)))
            y = min(top - .6, g + 2.7 + rngc.random() * 2.5)
            if y > g + 2.3:
                box(M, c + n * .16, u, n, .40, .15, y, y + .55, (.86, .86, .84))
                box(M, c + n * .32, u, n, .30, .01, y + .08, y + .47, (.35, .35, .36))
                stats.setdefault("ac_units", 0); stats["ac_units"] += 1
        if rngc.random() < .30:                      # satellite dish at the eave, facing south-south-east
            q, a0, u, n, ln = ed[int(rngc.random() * len(ed))]
            c = a0 + u * (ln * (.15 + .7 * rngc.random())) + n * .25
            y = top + .25
            M.beam(P3(c - n * .2, y), P3(c, y), .02, .02, (.5, .5, .5))
            az = np.radians(160 + 25 * rngc.random()); f = np.array([np.sin(az), -np.cos(az)])   # x east, z south
            el = np.radians(40); nrm3 = np.array([f[0] * np.cos(el), np.sin(el), f[1] * np.cos(el)])
            sd3 = np.cross(nrm3, [0, 1, 0]); sd3 /= np.linalg.norm(sd3); up3 = np.cross(sd3, nrm3)
            ctr = np.array(P3(c, y + .25)); rr = .32
            ring = [ctr + (sd3 * np.cos(t) + up3 * np.sin(t)) * rr for t in np.linspace(0, 2 * np.pi, 9)[:-1]]
            for k in range(8):
                M.tri([ctr + nrm3 * .06, ring[k], ring[(k + 1) % 8]], nrm3, np.zeros((3, 2)), 2, (.80, .80, .78))
                M.tri([ctr, ring[(k + 1) % 8], ring[k]], -nrm3, np.zeros((3, 2)), 2, (.70, .70, .68))
            stats.setdefault("dishes", 0); stats["dishes"] += 1
        elif rngc.random() < .25:                    # old TV aerial on a mast
            q, a0, u, n, ln = ed[int(rngc.random() * len(ed))]
            c = a0 + u * (ln * (.2 + .6 * rngc.random())) - n * .6
            y = top + .6
            M.cyl(P3(c, top - .2), P3(c, y + 1.6), .025, (.45, .45, .46), sides=5, cap=False)
            for k, (hh, ww) in enumerate(((.9, .55), (1.15, .45), (1.4, .35))):
                M.beam(P3(c - u * ww, y + hh), P3(c + u * ww, y + hh), .012, .012, (.45, .45, .46), ends=False)
            M.beam(P3(c - n * .5, y + 1.15), P3(c + n * .5, y + 1.15), .012, .012, (.45, .45, .46), ends=False)
            stats.setdefault("aerials", 0); stats["aerials"] += 1
    for tg, ln in lines:                              # cables across the old streets, every ~28 m
        if tg.get("highway") not in ("residential", "pedestrian", "living_street", "tertiary", "unclassified", "footway", "steps"):
            continue
        if Point(ln.coords[0]).distance(town_c) > 1100:
            continue
        for s in np.arange(10.0, ln.length - 5, 28.0):
            if rngc.random() > .7:
                continue
            c = np.array(ln.interpolate(s).coords[0])
            a_, b_ = np.array(ln.interpolate(max(0, s - 1)).coords[0]), np.array(ln.interpolate(min(ln.length, s + 1)).coords[0])
            uu = (b_ - a_) / (np.hypot(*(b_ - a_)) or 1); nn = np.array([uu[1], -uu[0]])
            ends = []
            for sd in (1, -1):
                Ls = LineString([c, c + nn * sd * 9])
                best = None
                for bi in tree.query(Ls):
                    if bi not in tops:
                        continue
                    hit = B[bi].exterior.intersection(Ls)
                    if hit.is_empty:
                        continue
                    pts = [np.array(g.coords[0]) for g in getattr(hit, "geoms", [hit])]
                    for pt in pts:
                        d = np.hypot(*(pt - c))
                        if best is None or d < best[0]:
                            best = (d, pt, bi)
                if best:
                    ends.append(best)
            if len(ends) < 2:
                continue
            (d1, p1, b1), (d2, p2, b2) = ends
            y1, y2 = tops[b1] - .7, tops[b2] - .7
            g0 = float(ground(*c))
            if min(y1, y2) - g0 < 3.4:
                continue
            sag = .05 * (d1 + d2) + .15
            prev = None
            for k in range(7):
                t = k / 6
                pk = p1 + (p2 - p1) * t
                yk = y1 + (y2 - y1) * t - sag * 4 * t * (1 - t)
                cur = P3(pk, yk)
                if prev is not None:
                    M.beam(prev, cur, .008, .008, (.06, .06, .06), ends=False)
                prev = cur
            stats.setdefault("cables", 0); stats["cables"] += 1
    # the stone quay wall along the town front (Avenida João Soares Branco; not in OpenStreetMap): found in the terrain
    # where the ground drops to the river beside the avenue; battered tan stone with a dark algae band, limestone
    # coping, a galvanised railing and hanging planters with red geraniums (photographs, photo_catalogue.md)
    # The 2 m terrain smooths the real near-vertical quay into a 2-4 m slope, so the wall stands at the FOOT of that
    # slope (where the ground reaches the river bed) and the slope behind it is covered by the promenade at street
    # level. Photographs (visitportugal, Commons): tan stone, a dark wet band at the bottom, a stone coping, cars
    # parked nose-in on top, no tall railing along the town front.
    from scipy.ndimage import median_filter
    quay = [ln for tg, ln in lines if tg.get("name") == "Avenida João Soares Branco"]
    stone, algae, cope = (.62, .56, .45), (.20, .22, .17), (.80, .77, .70)
    for ln in quay:
        rows = []
        for s in np.arange(0, ln.length, 2.0):
            c = np.array(ln.interpolate(s).coords[0])
            a_, b_ = np.array(ln.interpolate(max(0, s - 1)).coords[0]), np.array(ln.interpolate(min(ln.length, s + 1)).coords[0])
            uu = (b_ - a_) / (np.hypot(*(b_ - a_)) or 1); nn = np.array([uu[1], -uu[0]])
            g0 = float(ground(*c)); best = None
            for sd in (1, -1):
                prof = [(d, float(ground(*(c + nn * sd * d)))) for d in np.arange(2, 32, .5)]
                top = next((d for d, gz in prof if gz < g0 - .35), None)
                bot = next((d for d, gz in prof if gz < g0 - 2.4), None)
                if top is not None and bot is not None and bot - top < 14 and (best is None or top < best[0]):
                    lowest = min(gz for d, gz in prof if d >= bot - .5)
                    best = (top, bot, sd, lowest)
            rows.append((c, nn, g0, best))
        ok = np.array([r[3] is not None for r in rows])
        if ok.sum() < 5:
            continue
        sdm = 1 if sum(1 for r in rows if r[3] and r[3][2] == 1) >= sum(1 for r in rows if r[3] and r[3][2] == -1) else -1
        T = median_filter(np.array([r[3][0] if r[3] else np.nan for r in rows], float), size=5, mode="nearest")
        Bt = median_filter(np.array([r[3][1] if r[3] else np.nan for r in rows], float), size=7, mode="nearest")
        G = median_filter(np.array([r[2] for r in rows], float), size=5, mode="nearest")
        pts = []
        for k, (c, nn, g0, best) in enumerate(rows):
            if best is None or not np.isfinite(T[k]) or not np.isfinite(Bt[k]):
                pts.append(None); continue
            n2 = nn * sdm
            inner = c + n2 * max(1.5, T[k] - .8)              # where the promenade cover starts
            wall = c + n2 * (Bt[k] - .2)                       # the wall face, at the foot of the smoothed slope
            yt = G[k] + .06
            yb = min(best[3], yt - 2.0) - .6
            pts.append((inner, wall, n2, yt, yb))
        for k in range(len(pts) - 1):
            A, Bp = pts[k], pts[k + 1]
            if A is None or Bp is None:
                continue
            (ia, wa, na, ya, ba), (ib, wb, nb2, yb2, bb) = A, Bp
            if np.hypot(*(wb - wa)) > 6:
                continue
            M.mat = 2.7                                      # stone face (the masonry material: courses, weathering)
            ma, mb = ba + .9, bb + .9
            M.quad([P3(wa, ma), P3(wb, mb), P3(wb, yb2 - .18), P3(wa, ya - .18)], stone, out=np.array(P3(wa - na * 3, ya - 1)))
            M.quad([P3(wa, ba), P3(wb, bb), P3(wb, mb), P3(wa, ma)], algae, out=np.array(P3(wa - na * 3, ya - 1)))
            M.mat = 2
            M.quad([P3(wa - na * .40, ya), P3(wb - nb2 * .40, yb2), P3(wb + na * .04, yb2), P3(wa + na * .04, ya)], cope,
                   out=np.array(P3(wa, ya - 1)))
            M.quad([P3(wa + na * .04, ya - .18), P3(wb + nb2 * .04, yb2 - .18), P3(wb + nb2 * .04, yb2), P3(wa + na * .04, ya)], cope,
                   out=np.array(P3(wa - na, ya - .1)))
            # the promenade over the smoothed slope: pale limestone slabs (street material: paving blocks)
            ua = (wb - wa) / (np.hypot(*(wb - wa)) or 1)
            L0 = float(np.hypot(*(wb - wa)))
            qa, qb = ia, ib
            M.tri([P3(qa, ya - .01), P3(qb, yb2 - .01), P3(wb - nb2 * .40, yb2 - .01), P3(qa, ya - .01), P3(wb - nb2 * .40, yb2 - .01), P3(wa - na * .40, ya - .01)],
                  [0, 1, 0], np.array([[k * 2.0, 0], [k * 2.0 + L0, 0], [k * 2.0 + L0, 4], [k * 2.0, 0], [k * 2.0 + L0, 4], [k * 2.0, 4]]), 4, [4, 4, 0])
            stats.setdefault("quay_m", 0); stats["quay_m"] += 2
    # traditional Sado sailing barges moored at the low pontoon on the south bank (positions from the DGT 2023
    # picture, shapes from photographs: black hull, white waterline band, yellow or green sheer strake, tall mast)
    wl = 10.5                                         # water line: 0.5 m above mean sea level (DEM datum + 10 m)
    pon_a, pon_b = np.array([28.0, 22.0]), np.array([104.0, -6.0])
    du = (pon_b - pon_a) / np.hypot(*(pon_b - pon_a)); dn = np.array([du[1], -du[0]])
    M.mat = 2.05                                      # afloat: the viewer lifts it with the water level (wl = 10.5 here)
    box(M, (pon_a + pon_b) / 2 - dn * 2.4, du, dn, np.hypot(*(pon_b - pon_a)) / 2, 1.3, wl - .3, wl + .35, (.62, .61, .58))
    for k, (bx_, bz_) in enumerate(((40.0, 15.0), (62.0, 7.0), (82.0, 1.0))):
        c = np.array([bx_, bz_]); Lb, Bb, Hb = 13.0 - k * 1.5, 3.6, 1.5
        strake = (.85, .70, .12) if k != 1 else (.12, .40, .20)
        sec = []
        for t in np.linspace(-.5, .5, 13):          # hull: beam narrowing to bow and stern, sheer rising at the ends
            wf = np.sqrt(max(0.0, 1 - (2 * t) ** 4)) * .5 * Bb
            sheer = wl + .55 + .55 * (2 * t) ** 2
            sec.append((c + du * t * Lb, wf, sheer))
        for i in range(len(sec) - 1):
            (p0, w0, s0), (p1, w1, s1) = sec[i], sec[i + 1]
            for sd in (1, -1):
                q0, q1 = p0 + dn * sd * w0, p1 + dn * sd * w1
                k0, k1 = p0 + dn * sd * w0 * .25, p1 + dn * sd * w1 * .25
                M.quad([P3(k0, wl - .9), P3(k1, wl - .9), P3(q1, wl - .15), P3(q0, wl - .15)], (.04, .04, .045), out=np.array(P3(c, wl)))
                M.quad([P3(q0, wl - .15), P3(q1, wl - .15), P3(q1, wl + .12), P3(q0, wl + .12)], (.85, .85, .82), out=np.array(P3(c, wl)))
                M.quad([P3(q0, wl + .12), P3(q1, wl + .12), P3(q1, s1 - .18), P3(q0, s0 - .18)], (.05, .05, .055), out=np.array(P3(c, wl)))
                M.quad([P3(q0, s0 - .18), P3(q1, s1 - .18), P3(q1, s1), P3(q0, s0)], strake, out=np.array(P3(c, wl)))
            M.quad([P3(p0 - dn * w0, s0 - .05), P3(p1 - dn * w1, s1 - .05), P3(p1 + dn * w1, s1 - .05), P3(p0 + dn * w0, s0 - .05)],
                   (.40, .30, .20), out=np.array(P3(c, wl - 2)))
        mast = c + du * Lb * .12
        M.cyl(P3(mast, wl + .4), P3(mast, wl + 11.5 - k), .11, (.55, .38, .18), sides=8)
        M.beam(P3(mast, wl + 2.2), P3(mast - du * Lb * .45, wl + 1.6), .06, .06, (.55, .38, .18))   # boom, sail furled
        M.beam(P3(mast - du * Lb * .05, wl + 2.25), P3(mast - du * Lb * .40, wl + 1.7), .18, .16, (.85, .82, .74))
        for sd in (1, -1):                            # shrouds
            M.beam(P3(mast, wl + 10.5 - k), P3(c + dn * sd * Bb * .48, wl + .9), .01, .01, (.2, .2, .2), ends=False)
        stats.setdefault("boats", 0); stats["boats"] += 1
    M.mat = 2
    stats["signs"] = len(atlas.cells)
    atlas.save(Path(out_dir) / "signs.png")
    # the car body for the moving traffic, and the soft shadows under the parked cars (viewer)
    import json as _json
    meshes = {}
    for kd in ("hatch", "sedan", "suv", "van"):
        cm = smooth_normals(car_mesh(kd))
        meshes[kd] = {"L": CAR_TYPES[kd][0], "W": CAR_TYPES[kd][1], "v": [round(float(x), 3) for p, nn, uv, m in cm for x in (*p, *nn, *uv, m)]}
    (Path(out_dir) / "car.json").write_text(_json.dumps({"kinds": ["hatch", "sedan", "suv", "van"], "meshes": meshes,
                                                         "parked": [x for r in SHADOWS for x in r]}, separators=(",", ":")))
    old = Path(out_dir) / "car_shadows.json"
    if old.is_file():
        old.unlink()
    return stats
