import math

import pytest

from pyrf_mcp import config
from pyrf_mcp.rf_engine.diagnostics import chain_flags
from pyrf_mcp.rf_engine.link_budget import Receiver, Stage, budget


def test_exact_chain() -> None:
    stages = [
        Stage(name="A", gain_db=10, nf_db=2, iip3_dbm=0, ip1db_dbm=-10),
        Stage(name="B", gain_db=-3, nf_db=3, iip3_dbm=10, ip1db_dbm=0),
        Stage(name="C", gain_db=18, nf_db=4, iip3_dbm=15, ip1db_dbm=4),
    ]
    r = budget(Receiver(stages=stages, frequency_ghz=5.8, bandwidth_hz=1e6))
    f = 10**0.2 + (10**0.3 - 1) / 10 + (10**0.4 - 1) / 10**0.7
    iip3 = -10 * math.log10(1 + 10 / 10 + 10**0.7 / 10**1.5)
    assert abs(r["nf_db"] - 10 * math.log10(f)) < 1e-9
    assert abs(r["iip3_dbm"] - iip3) < 1e-9
    assert r["oip3_dbm"] == pytest.approx(iip3 + 25)
    assert r["noise_floor_dbm"] == pytest.approx(10 * math.log10(1.380649e-23 * 290 * 1e9 * f))
    assert r["sfdr_db"] == pytest.approx(2 * (iip3 - r["noise_floor_dbm"]) / 3)
    assert r["ip1db_est_dbm"] == pytest.approx(-10 * math.log10(10 + 10 + 10**0.3))
    assert r["op1db_est_dbm"] == pytest.approx(r["ip1db_est_dbm"] + 24)
    for name in ("im3_pct", "added_noise_pct"):
        assert sum(row[name] for row in r["stages"]) == pytest.approx(100)


def test_antenna_plane_and_rank() -> None:
    rx = Receiver(**config("rx_front_end_chain")["rx58"])
    r = budget(rx)
    assert chain_flags(r) == {"noise": "LNA", "im3": "IFA", "compression": "IFA"}
    assert r["mds_dbm"] - r["isotropic_mds_dbm"] == pytest.approx(rx.antenna_dbi)
    warm = budget(rx.model_copy(update={"antenna_k": 580}))
    assert warm["nf_db"] == r["nf_db"] and warm["mds_dbm"] > r["mds_dbm"]
