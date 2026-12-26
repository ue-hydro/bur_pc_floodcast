#!/usr/bin/env python3
"""Official data of the dams above Alcácer (SNIRH) + where each one sits in the river network
-> mizuroute/dams.json, read by floodcast.operational.dams.

Source: SNIRH, "Características das Albufeiras" sheets, read 2026-12-26 (capacity at the full level NPA,
spillway and bottom-outlet capacity). They replace the estimates (area x 10 m) in reservoirs.json, which
only the zero-outflow lakes of mizuRoute use, as bookkeeping.

    python domains/alcacer_do_sal/build_dams.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUTLET = 2029
# name: SNIRH code, station id, total capacity hm3, dead volume hm3, spillway m3/s, bottom outlet m3/s,
#       catchment km2 (build_reservoirs.py), lake reaches, dams that empty into it
DAMS = {
    "Alvito": ("24J/01A", 1627743440, 132.5, 2.5, 56, 46, 212, [2011], []),
    "Odivelas": ("24I/01A", 1627758906, 96.0, 26.0, 650, 50, 502, [2011], ["Alvito"]),
    "Roxo": ("26I/01A", 1627759368, 96.312, 6.8, 64, 47, 353, [2002, 2004], []),
    "Vale do Gaio": ("24H/01A", 1627759492, 63.0, 0.0, 1000, 70, 528, [2013], []),
    "Pego do Altar": ("23G/01A", 1627758948, 94.0, 0.4, 1200, 80, 517, [2012], []),
}
# on the river too, but each one controls only part of a model reach, so the model lets their water through
NOT_MODELLED = {"Monte da Rocha": ("27H/01A", 102.76, 260, 80, 244), "Campilhas": ("26F/01A", 27.156, 124, 200, None),
                "Fonte Serne": ("26G/01AE", 5.15, 35.8, 6.8, None)}


def main() -> None:
    import netCDF4 as nc

    with nc.Dataset(HERE / "mizuroute" / "topology.nc") as t:
        seg = [int(s) for s in t["segId"][:]]
        down = dict(zip(seg, (int(s) for s in t["downSegId"][:])))
        length = dict(zip(seg, (float(x) for x in t["length"][:])))
        area = dict(zip((int(s) for s in t["hruToSegId"][:]), (float(a) / 1e6 for a in t["area"][:])))
    out = []
    for name, (code, site, cap, dead, spill, outlet, catch, lakes, above) in DAMS.items():
        own = catch - sum(DAMS[u][6] for u in above)          # km2 that drain straight to this dam
        inner = [n for n in DAMS if name in DAMS[n][8]]       # empties into another dam: no way to the outlet
        path, s = [], down[lakes[0]]
        while s:
            path.append(length[s])
            s = down.get(s, 0)
        w = own / sum(area[x] for x in lakes)
        out.append({"name": name, "snirh_code": code, "snirh_site": site, "capacity_hm3": cap, "dead_hm3": dead,
                    "spillway_m3s": spill, "outlet_m3s": outlet, "catchment_km2": own,
                    "drains": {str(x): round(min(1.0, w), 4) for x in lakes}, "above": above,
                    "to_outlet_m": None if inner else path})
    doc = {"source": "SNIRH / APA, Características das Albufeiras, read 2026-12-26", "outlet_seg": OUTLET, "dams": out,
           "not_modelled": [{"name": k, "snirh_code": v[0], "capacity_hm3": v[1], "spillway_m3s": v[2],
                             "outlet_m3s": v[3], "catchment_km2": v[4]} for k, v in NOT_MODELLED.items()]}
    (HERE / "mizuroute" / "dams.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    for d in out:
        print(d["name"], d["capacity_hm3"], "hm3,", d["drains"], "km to outlet:", d["to_outlet_m"] and round(sum(d["to_outlet_m"]) / 1e3))


if __name__ == "__main__":
    main()
