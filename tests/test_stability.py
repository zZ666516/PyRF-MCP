import math
from pathlib import Path

import numpy as np
import pytest

from pyrf_mcp import SAMPLE
from pyrf_mcp.core.touchstone import (
    Network,
    dbm_to_w,
    gaas_phemt,
    gamma_to_z,
    read_s2p,
    return_loss_db,
    vswr,
    w_to_dbm,
    write_s2p,
    z_to_gamma,
)
from pyrf_mcp.rf_engine.diagnostics import stability_flags
from pyrf_mcp.rf_engine.stability import gain_circle, metrics, point, stability_circle


def test_bilateral_metrics() -> None:
    a, b, c, d = 0.34 + 0.07j, 0.031 - 0.014j, 3.2 + 0.8j, -0.27 + 0.11j
    v = Network(np.array([1e9]), np.array([[[a, b], [c, d]]]))
    r = point(v, 1e9)
    det = a * d - b * c
    k = (1 - abs(a) ** 2 - abs(d) ** 2 + abs(det) ** 2) / (2 * abs(b * c))
    assert k > 1 and r["stable"]
    assert r["k"] == pytest.approx(k, rel=1e-12)
    assert r["delta_abs"] == pytest.approx(abs(det))
    assert r["mu"] == pytest.approx((1 - abs(a) ** 2) / (abs(d - a.conjugate() * det) + abs(b * c)))
    assert r["mu_prime"] == pytest.approx(
        (1 - abs(d) ** 2) / (abs(a - d.conjugate() * det) + abs(b * c))
    )
    assert r["msg_linear"] == pytest.approx(abs(c / b))
    assert r["mag_linear"] == pytest.approx(abs(c / b) * (k - math.sqrt(k * k - 1)), rel=1e-12)


def test_circles_satisfy_wave_equations() -> None:
    s = gaas_phemt().at(1e9).s[0]
    a, b, c, d = s.ravel()
    for plane in ("source", "load"):
        circle = stability_circle(s, plane)
        g = complex(*circle["center"]) + 1j * circle["radius"]
        reflection = (
            d + b * c * g / (1 - a * g) if plane == "source" else a + b * c * g / (1 - d * g)
        )
        assert abs(reflection) == pytest.approx(1.0, abs=1e-12)
    circle = gain_circle(s, 17.0)
    g = complex(*circle["center"]) + circle["radius"]
    gamma_in = a + b * c * g / (1 - d * g)
    gain = abs(c) ** 2 * (1 - abs(g) ** 2) / abs(1 - d * g) ** 2 / (1 - abs(gamma_in) ** 2)
    assert 10 * math.log10(gain) == pytest.approx(17.0)


def test_unilateral_limit() -> None:
    n = Network(np.array([1e9]), np.array([[[0.5, 0], [3, 0.3]]]))
    r = point(n, 1e9)
    assert r["stable"] and r["k"] is None
    assert r["mag_linear"] == pytest.approx(9 / (0.75 * 0.91))
    assert r["msg_linear"] is None


def test_fixture_physics() -> None:
    n = read_s2p(SAMPLE)
    np.testing.assert_allclose(n.s, gaas_phemt().s, rtol=1e-12)
    m = metrics(n)
    assert not n.check()["passive"]
    assert m["k"].min() < 1 and m["k"].max() > 1
    assert abs(n.s[0, 1, 0]) > abs(n.s[-1, 1, 0])
    assert point(n, 1e9)["mag_linear"] is None
    assert point(n, 5.8e9)["stable"]
    assert stability_flags(n) == [{"start_hz": 470e6, "stop_hz": 3570e6}]


@pytest.mark.parametrize("fmt", ["RI", "MA", "DB"])
def test_roundtrip(fmt: str, tmp_path: Path) -> None:
    n = gaas_phemt()
    p = tmp_path / "test.s2p"
    write_s2p(p, n, fmt)
    np.testing.assert_allclose(read_s2p(p).s, n.s, atol=2e-12)


def test_touchstone_order_units_and_noise(tmp_path: Path) -> None:
    p = tmp_path / "fixture.s2p"
    p.write_text(
        "! vendor\n# MHz S MA R 75\n100 0 0 0.5 90\n0.2 0 0 0 ! load\n200 0 0 .5 -90 .2 0 0 0\n100 2 .3 0 .2\n"
    )
    n = read_s2p(p)
    assert n.check()["passive"] and n.z0 == 75
    assert n.s[0, 1, 0] == pytest.approx(0.5j)
    assert abs(n.at(150e6).s[0, 1, 0]) < 1e-15
    with pytest.raises(ValueError):
        n.at(99e6)
    p.write_text("# GHz Y RI R 50\n1 0 0 0 0 0 0 0 0")
    with pytest.raises(ValueError):
        read_s2p(p)


@pytest.mark.parametrize("marker", ["!BEGIN NDATA", "!  begin   ndata"])
def test_explicit_noise_boundary_without_frequency_restart(tmp_path: Path, marker: str) -> None:
    # Synthetic data only. The first noise frequency is higher than the last S frequency.
    path = tmp_path / "two_port.s2p"
    path.write_text(
        "!BEGIN ACDATA\n# GHZ S MA R 50\n"
        "1 .25 0 2 90 .01 -90 .3 180\n"
        "2 .125 90 1.5 0 .02 180 .2 -90\n"
        f"!END ACDATA\n{marker}\n!# AC( GHZ S MA R 50 )\n"
        "3 1 .2 60 .1\n4 2 .3 80 .2\n!END NDATA\n",
        encoding="ascii",
    )
    net = read_s2p(path)
    np.testing.assert_array_equal(net.f, [1e9, 2e9])
    np.testing.assert_allclose(
        net.s, [[[0.25, -0.01j], [2j, -0.3]], [[0.125j, -0.02], [1.5, -0.2j]]], atol=1e-15
    )
    assert net.z0 == 50


def test_incomplete_ac_record_before_noise_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "short.s2p"
    path.write_text("# GHz S MA R 50\n1 .5 20 2 30\n!BEGIN NDATA\n1 2 .3 30 .05\n")
    with pytest.raises(ValueError, match="four pairs"):
        read_s2p(path)


def test_units() -> None:
    assert w_to_dbm(dbm_to_w(-73.9)) == pytest.approx(-73.9)
    assert vswr(0.5j) == 3
    assert return_loss_db(0.1j) == pytest.approx(20)
    assert gamma_to_z(z_to_gamma(13 - 9j)) == pytest.approx(13 - 9j)
