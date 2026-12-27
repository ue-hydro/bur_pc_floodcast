"""Reed beds (Phragmites) along the Sado for the realistic view (27 Dec 2026).

The photographs (domains/alcacer_do_sal/photo_catalogue.md) show reeds about 2 m tall, green-gold, on the mud at the
foot of the quay, on the islets and along every bank. They grow on the upper intertidal ground: here, cells of the
terrain between +0.2 and +1.8 m above mean sea level that the river reaches over low ground within 30 m of its
channel (so the rice fields behind the dikes stay bare). Each clump is two crossed upright quads of material 3.7;
the viewer cuts the blades and seed heads out of them (realistic.js, REED) and sways them in the wind.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import binary_dilation, binary_erosion

MAT = 3.7


def build(tri, dem, cs, off, SX, SZ, rng, keep=None, z_lo=.2, z_hi=1.8, reach_m=30.0, p=.42, ground=None, max_clumps=10000):
    """add reed clumps through tri(P, n, uv, mat, tint); returns the number of clumps

    dem: terrain on the viewer's grid (m, datum = mean sea level + off); keep(x, z) -> bool array, optional filter
    (False under buildings, streets and bridges)"""
    msl = dem - off
    valid = np.isfinite(msl) & (msl > -50)
    channel = valid & (msl < -.6)                          # the riverbed: under water at every tide
    if cs < 5:
        channel = binary_erosion(channel, iterations=2)    # not a single low pixel in a field
    low = valid & (msl < z_hi)
    near = binary_dilation(channel, iterations=max(1, int(round(max(reach_m, 1.5 * cs) / cs))), mask=low)
    band = near & (msl > z_lo) & (msl < z_hi)
    # gentle slopes only (mud flats and marsh, not the quay wall or a dike face)
    gy, gx = np.gradient(msl, cs)
    band &= np.hypot(gx, gy) < .35
    ii, jj = np.nonzero(band)
    cnt = rng.poisson(p * (cs / 2.0) ** 2, len(ii))         # clumps per cell: same density on any grid
    ii, jj = np.repeat(ii, cnt), np.repeat(jj, cnt)
    x = (jj + .5 + rng.uniform(-.5, .5, len(jj))) * cs - SX / 2
    z = (ii + .5 + rng.uniform(-.5, .5, len(ii))) * cs - SZ / 2
    if keep is not None and len(x):
        ok = keep(x, z)
        x, z, ii, jj = x[ok], z[ok], ii[ok], jj[ok]
    if len(x) > max_clumps:                                 # coarse grids mark wide marshes: keep the scene light
        sel = np.sort(rng.choice(len(x), max_clumps, replace=False))
        x, z, ii, jj = x[sel], z[sel], ii[sel], jj[sel]
    n = 0
    up = np.array([0., 1., 0.])
    G = np.asarray(ground(x, z), float) if (ground is not None and len(x)) else dem[ii, jj]
    for k in range(len(x)):
        g = float(G[k])
        H = float(rng.uniform(1.5, 2.6))
        W = float(rng.uniform(1.2, 2.0))
        th = float(rng.uniform(0, np.pi))
        # colour per clump: winter straw to late green (tint multiplies the shader's own colours; also its seed)
        t = np.array([rng.uniform(.85, 1.15), rng.uniform(.85, 1.15), rng.uniform(.85, 1.1)])
        for a in (th, th + np.pi / 2):
            d = np.array([np.cos(a), 0., np.sin(a)]) * W / 2
            c = np.array([x[k], g - .15, z[k]])
            P = [c - d, c + d, c + d + up * (H + .15), c - d + up * (H + .15)]
            nn = np.cross(d / (W / 2), up) * .35 + up * .94  # mostly up: soft, wrap-lit like leaves
            uv = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
            tri(np.array([P[0], P[1], P[2], P[0], P[2], P[3]]), nn, uv[[0, 1, 2, 0, 2, 3]], MAT, t)
        n += 1
    return n
