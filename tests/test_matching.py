import numpy as np
import pytest

from pyrf_mcp import SAMPLE
from pyrf_mcp.core.smd_library import Part, preferred, snap
from pyrf_mcp.core.touchstone import db, read_s2p
from pyrf_mcp.rf_engine.matching import (
    MatchSpec,
    input_z,
    ladder,
    matched,
    optimize,
    synthesize_l,
    yields,
)


@pytest.mark.parametrize("load", [20 - 25j, 100 + 10j, 73, 50, 50 + 30j, 6 - 174j])
@pytest.mark.parametrize("source", [50, 43 + 12j])
def test_analytic_center(load: complex, source: complex) -> None:
    branches = synthesize_l(load, 5.8e9, source)
    assert branches
    for parts in branches:
        z = input_z(parts, load, 5.8e9)
        assert db((z - source.conjugate()) / (z + source)) < -30
        assert z == pytest.approx(complex(source).conjugate(), abs=1e-10)


def test_finite_q_and_power_balance() -> None:
    p = Part(kind="L", value=2e-9, placement="series", q=30)
    f = np.array([5.8e9])
    assert p.esr(f[0]) == pytest.approx(2 * np.pi * 5.8e9 * 2e-9 / 30)
    c = Part(kind="C", value=1e-12, placement="shunt", q=100)
    assert c.esr(f[0]) == pytest.approx(1 / (2 * np.pi * 5.8e9 * 1e-12 * 100))
    loss = ladder(f, [p, c], f[0])
    ideal = ladder(f, [part.model_copy(update={"q": None}) for part in [p, c]], f[0])
    assert np.sum(abs(loss.s[0, :, 0]) ** 2) < 1
    np.testing.assert_allclose(ideal.s[0].conj().T @ ideal.s[0], np.eye(2), atol=1e-13)
    assert loss.check()["passive"]


def test_preferred_values() -> None:
    assert snap(4.66e-12) == pytest.approx(4.7e-12, abs=1e-22)
    assert snap(9.92e-9) == pytest.approx(1e-8, abs=1e-19)
    assert snap(1.026, "E96") == pytest.approx(1.02)
    assert len(preferred(1, 9.99, "E96")) == 96
    assert len(preferred(1, 9.99, "E24")) == 24


def test_design_and_tolerances() -> None:
    spec = MatchSpec(trials=120)
    net = read_s2p(SAMPLE)
    r = optimize(net, spec)
    parts = [Part(**p) for p in r["parts"]]
    assert r["worst_rl_db"] > 14 and r["worst_rl_db"] > r["baseline_rl_db"]
    assert r["max_q_penalty_db"] > 0 and len(parts) == 3
    assert all(abs(snap(p.value) / p.value - 1) < 1e-9 for p in parts)
    mc = yields(net.at(spec.grid), parts, spec)
    assert mc["wilson95_pct"][0] <= mc["yield_pct"] <= mc["wilson95_pct"][1]
    assert not r["matched_conditional_bands"]
    assert (
        0 <= r["accepted"] <= spec.trials and r["yield_pct"] == 100 * mc["accepted"] / spec.trials
    )
    fixed = spec.model_copy(update={"tol_c": 0, "tol_l": 0, "min_rl_db": 10, "min_gain_db": 10})
    assert yields(net.at(spec.grid), parts, fixed)["yield_pct"] == 100
    assert (
        yields(net.at(spec.grid), parts, fixed.model_copy(update={"min_gain_db": 40}))["yield_pct"]
        == 0
    )
    s = matched(net.at(spec.grid), parts, spec.center).s
    assert r["worst_rl_db"] == pytest.approx(-db(s[:, 0, 0]).max())


def test_two_section_t_e96() -> None:
    spec = MatchSpec(
        iterations=2, trials=4, topology="t", response="highpass", sections=2, series="E96"
    )
    parts = optimize(read_s2p(SAMPLE), spec)["parts"]
    assert [p["kind"] for p in parts] == ["C", "L", "C", "L", "C"]
    assert all(abs(snap(p["value"], "E96") / p["value"] - 1) < 1e-9 for p in parts)


def test_gate_damping_and_stability_statistics() -> None:
    from pyrf_mcp import config
    from pyrf_mcp.rf_engine.stability import metrics

    spec = MatchSpec(**config("commercial_sav541_n78")).model_copy(
        update={"trials": 12, "iterations": 2}
    )
    device = read_s2p(SAMPLE)
    result = optimize(device, spec)
    parts = [Part(**item) for item in result["parts"]]
    assert parts[-1] == Part(kind="R", value=1.2, placement="series")
    band = device.at(spec.grid)
    final = matched(band, parts, spec.center)
    assert result["worst_rl_db"] == pytest.approx(-db(final.s[:, 0, 0]).max())
    assert result["min_gain_db"] == pytest.approx(db(final.s[:, 1, 0]).min())
    fixed = spec.model_copy(update={"tol_l": 0, "tol_c": 0, "tol_r": 0})
    mc = yields(band, parts, fixed)
    assert mc["stability_failures"] == (0 if metrics(final)["stable"].all() else spec.trials)
    assert mc["stable_and_accepted"] <= mc["accepted"]


def test_resistor_tolerance_uses_its_own_distribution() -> None:
    spec = MatchSpec(trials=40, tol_l=0, tol_c=0, tol_r=0.1, min_rl_db=1, min_gain_db=-40)
    net = read_s2p(SAMPLE).at(spec.grid)
    parts = [Part(kind="R", value=10, placement="series")]
    fixed = yields(net, parts, spec.model_copy(update={"tol_r": 0}))
    varied = yields(net, parts, spec)
    assert varied["p05_gain_db"] < fixed["p05_gain_db"]


def test_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        MatchSpec(stop_ghz=4)
    with pytest.raises(ValueError):
        synthesize_l(-4 + 2j, 1e9)
