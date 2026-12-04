"""Dam releases are added below each endorheic dam lake, summed down the river network."""
from pathlib import Path

import pytest

from floodcast.operational.engines import dam_release_by_seg

MIZ = Path(__file__).resolve().parents[3] / "domains/alcacer_do_sal/mizuroute"


@pytest.mark.skipif(not (MIZ / "reservoirs.json").is_file(), reason="Alcácer domain not present")
def test_release_sums_down_the_network():
    rel = dam_release_by_seg(MIZ, 1.0)          # 1 L/s/km2
    assert rel[2022] == pytest.approx(0.353)    # Gamitinha: only Roxo (353 km2) upstream
    assert rel[2029] == pytest.approx(1.900)    # outlet: all four lakes (353 + 502 + 517 + 528 km2)
    assert 2015 not in rel                      # Ponte Alvalade: no modelled dam upstream
    assert 2011 not in rel and 2013 not in rel  # lake reaches themselves untouched
    assert dam_release_by_seg(MIZ, 0.0)[2029] == 0.0
