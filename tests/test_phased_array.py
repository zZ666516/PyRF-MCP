import numpy as np
import pytest

from pyrf_mcp.rf_engine.phased_array import (
    ArraySpec,
    array_factor,
    directions,
    grating_risk,
    simulate,
    weights,
)


@pytest.mark.parametrize("angle", [-32, 0, 25])
def test_steering(angle: float) -> None:
    spec = ArraySpec(scan_deg=angle, phase_bits=None, trials=3)
    assert simulate(spec)["quantized"]["pointing_deg"] == pytest.approx(angle, abs=0.11)


def test_taper_suppression() -> None:
    levels = []
    for kind in ["uniform", "taylor", "chebyshev"]:
        params = ArraySpec(nx=32, scan_deg=0, taper=kind, sidelobe_db=50, trials=1)
        levels.append(simulate(params)["ideal"]["sll_db"])
    assert -14 < levels[0] < -12 and levels[1] < -40 and levels[2] < -49


def test_quantization_and_mc() -> None:
    spec = ArraySpec(trials=64)
    r = simulate(spec)
    assert r["quantized"]["sll_db"] > r["ideal"]["sll_db"] + 3
    assert r["quantized"]["peak_db"] < 0
    assert 0 < r["p95_pointing_error_deg"] < 1
    assert r == simulate(spec)
    assert not grating_risk(spec)
    assert grating_risk(ArraySpec(dx_lambda=0.8, scan_deg=40))


def test_planar_array() -> None:
    spec = ArraySpec(nx=8, ny=6, azimuth_deg=37, scan_deg=28, trials=3)
    u, v = directions(28.0, 37.0)
    field = array_factor(spec, weights(spec, True), np.array([0.0, u]), np.array([0.0, v]))
    assert abs(field[1, 1]) == pytest.approx(1.0)
    assert np.argmax(abs(field)) == 3
    assert simulate(spec)["ideal"]["pointing_deg"] == pytest.approx(28.0, abs=0.11)
    assert grating_risk(ArraySpec(nx=6, ny=6, dy_lambda=0.85, azimuth_deg=90, scan_deg=55))
