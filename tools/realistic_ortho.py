"""Sharp picture of the town from above for the realistic view: DGT OrtoSat 2023 (true colour; open data, no conditions).

The 2021 aerial orthophotos do not cover Alcácer and the 2018 ones are softer; the DGT WMS
(ortos.dgterritorio.gov.pt/wms/ortosat2023, layer ortoSat2023-CorVerdadeira) is read in PT-TM06 (EPSG:3763)
in 512 m tiles at 25 cm, cached in DOMAIN/_cache/dgt_ortosat2023/, and resampled onto the viewer frame (UTM 29N, metres from
the grid centre, X east, Z south) for one box: ortho.jpg at 25 cm for computers, ortho_s.jpg at 50 cm for phones.
The viewer lays it on the ground, the streets and the roofs inside the box (meta.json "ortho").
"""
from __future__ import annotations

import io
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer
from scipy.ndimage import map_coordinates

WMS = ("https://ortos.dgterritorio.gov.pt/wms/ortosat2023?service=WMS&version=1.1.1&request=GetMap"
       "&layers=ortoSat2023-CorVerdadeira&styles=&srs=EPSG:3763&bbox={x0},{y0},{x1},{y1}&width={n}&height={n}&format=image/jpeg")
TILE_M, RES = 512.0, .25
Image.MAX_IMAGE_PIXELS = None


def _tile(cache: Path, x0: float, y0: float) -> np.ndarray:
    f = cache / f"os23_{int(x0)}_{int(y0)}.jpg"
    if not f.is_file():
        n = int(TILE_M / RES)
        url = WMS.format(x0=x0, y0=y0, x1=x0 + TILE_M, y1=y0 + TILE_M, n=n)
        for k in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "floodcast-scene-builder"})
                data = urllib.request.urlopen(req, timeout=120).read()
                Image.open(io.BytesIO(data)).verify()
                f.write_bytes(data)
                break
            except Exception:  # noqa: BLE001 - retry, then give up on this tile
                time.sleep(3 * (k + 1))
        else:
            raise RuntimeError(f"DGT orthophoto tile {x0},{y0} could not be read")
    return np.asarray(Image.open(f).convert("RGB"))


def build(domain: Path, info: dict, box: tuple, out_dir: Path) -> dict:
    """box = (x0, z0, x1, z1) in viewer metres; writes ortho.jpg / ortho_s.jpg; returns the meta entry"""
    SX, SZ = info["ncols"] * info["cellsize"], info["nrows"] * info["cellsize"]
    cx, cy = info["xllcorner"] + SX / 2, info["yllcorner"] + SZ / 2
    x0, z0, x1, z1 = box
    W, H = int(round((x1 - x0) / RES)), int(round((z1 - z0) / RES))
    to_tm = Transformer.from_crs(32629, 3763, always_xy=True)
    # PT-TM06 extent of the box, then the 512 m tiles that cover it
    cE = np.array([x0, x1, x1, x0]) + cx
    cN = cy - np.array([z0, z0, z1, z1])
    tx, ty = to_tm.transform(cE, cN)
    gx0, gy0 = np.floor(tx.min() / TILE_M) * TILE_M - TILE_M, np.floor(ty.min() / TILE_M) * TILE_M - TILE_M
    gx1, gy1 = np.ceil(tx.max() / TILE_M) * TILE_M + TILE_M, np.ceil(ty.max() / TILE_M) * TILE_M + TILE_M
    nx, ny = int((gx1 - gx0) / TILE_M), int((gy1 - gy0) / TILE_M)
    n = int(TILE_M / RES)
    cache = domain / "_cache" / "dgt_ortosat2023"
    cache.mkdir(parents=True, exist_ok=True)
    mosaic = np.zeros((ny * n, nx * n, 3), np.uint8)
    for j in range(ny):
        for i in range(nx):
            t = _tile(cache, gx0 + i * TILE_M, gy0 + j * TILE_M)
            mosaic[(ny - 1 - j) * n:(ny - j) * n, i * n:(i + 1) * n] = t
    # every output pixel (viewer metres) -> PT-TM06 -> mosaic pixel, bilinear
    out = np.zeros((H, W, 3), np.uint8)
    for r0 in range(0, H, 512):
        r1 = min(H, r0 + 512)
        zz, xx = np.mgrid[r0:r1, 0:W]
        E = cx + x0 + (xx + .5) * RES
        N = cy - (z0 + (zz + .5) * RES)
        px, py = to_tm.transform(E.ravel(), N.ravel())
        col = (px - gx0) / RES - .5
        row = (gy1 - py) / RES - .5
        for ch in range(3):
            out[r0:r1, :, ch] = map_coordinates(mosaic[:, :, ch], [row, col], order=1, mode="nearest").reshape(r1 - r0, W)
    im = Image.fromarray(out)                      # sizes are powers of two (smoothed with mipmaps in WebGL 1)
    im.save(out_dir / "ortho.jpg", quality=80, optimize=True, progressive=True)
    im.resize((W // 2, H // 2), Image.LANCZOS).save(out_dir / "ortho_s.jpg", quality=78, optimize=True, progressive=True)
    return {"box": [x0, z0, x1, z1], "res_m": RES, "size": [W, H],
            "source": "DGT, OrtoSat 2023 (true colour), ortos.dgterritorio.gov.pt/wms/ortosat2023"}
