"""Analytic L synthesis and model-based input matching with matched output."""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from pydantic import Field, PositiveFloat, model_validator

from pyrf_mcp import Inputs
from pyrf_mcp.core.smd_library import Part, Series, preferred
from pyrf_mcp.core.touchstone import Network, Real, db


class Band(Inputs):
    start_ghz: PositiveFloat = 5.5
    stop_ghz: PositiveFloat = 6.1
    points: int = Field(61, ge=2, le=2001)

    @model_validator(mode="after")
    def ordered(self) -> Band:
        if self.start_ghz >= self.stop_ghz:
            raise ValueError("stop_ghz must exceed start_ghz")
        return self

    @property
    def grid(self) -> Real:
        return np.linspace(self.start_ghz * 1e9, self.stop_ghz * 1e9, self.points)

    @property
    def center(self) -> float:
        return (self.start_ghz + self.stop_ghz) * 5e8


class MatchSpec(Band):
    topology: Literal["pi", "t"] = "pi"
    sections: int = Field(1, ge=1, le=4)
    response: Literal["lowpass", "highpass"] = "lowpass"
    l_range_nh: tuple[PositiveFloat, PositiveFloat] = (0.25, 6.8)
    c_range_pf: tuple[PositiveFloat, PositiveFloat] = (0.2, 4.7)
    q_l: PositiveFloat | None = 38
    q_c: PositiveFloat | None = 120
    series: Series = "E24"
    tol_l: float = Field(0.05, ge=0, lt=1)
    tol_c: float = Field(0.02, ge=0, lt=1)
    series_r_ohm: PositiveFloat | None = Field(
        None, description="Fixed series damping resistor immediately before the device"
    )
    tol_r: float = Field(0.01, ge=0, lt=1)
    min_rl_db: PositiveFloat = 15
    min_gain_db: float = 11.5
    trials: int = Field(1000, ge=1, le=20000)
    iterations: int = Field(14, ge=1, le=100)
    seed: int = Field(252, ge=0, le=2**32 - 1)

    @model_validator(mode="after")
    def bounded(self) -> MatchSpec:
        for low, high in (self.l_range_nh, self.c_range_pf):
            if high <= low or not preferred(low, high, self.series).size:
                raise ValueError("Each increasing range must include a preferred number")
        if self.trials * self.points > 5_000_000:
            raise ValueError("Reduce points or trials to keep the sweep under 5 million samples")
        return self


def synthesize_l(load: complex, frequency_hz: float, source: complex = 50 + 0j) -> list[list[Part]]:
    """All lossless branches in source-to-load order, targeting conjugate(source)."""
    if min(load.real, source.real, frequency_hz) <= 0:
        raise ValueError("Positive real source/load resistance and frequency required")
    w = 2 * math.pi * frequency_hz
    solutions: list[list[Part]] = []

    def add(first_series: bool, x: float, b: float) -> None:
        pair = []
        if abs(x) > 1e-12:
            pair.append(
                Part(
                    kind="L" if x > 0 else "C",
                    placement="series",
                    value=x / w if x > 0 else -1 / (x * w),
                )
            )
        if abs(b) > 1e-15:
            pair.append(
                Part(
                    kind="C" if b > 0 else "L",
                    placement="shunt",
                    value=b / w if b > 0 else -1 / (b * w),
                )
            )
        if not first_series:
            pair.reverse()
        if pair not in solutions:
            solutions.append(pair)

    target = source.conjugate()
    r, g = load.real, (1 / load).real
    gt = (1 / target).real
    for sign in (1, -1):
        if g * source.real <= 1 + 1e-14:
            bt = sign * math.sqrt(max(0, g / source.real - g * g))
            add(True, target.imag + bt * source.real / g, bt - (1 / load).imag)
        if r * gt <= 1 + 1e-14:
            xt = sign * math.sqrt(max(0, r / gt - r * r))
            add(False, xt - load.imag, (1 / target).imag + xt * gt / r)
    return solutions


def input_z(parts: list[Part], load: complex, hz: float) -> complex:
    z = load
    for p in reversed(parts):
        zp = complex(p.impedance(np.array([hz]), hz)[0])
        z = z + zp if p.placement == "series" else 1 / (1 / z + 1 / zp)
    return z


def ladder(f: Real, parts: list[Part], ref_hz: float, z0: float = 50.0) -> Network:
    """Normalized ABCD to S for reciprocal lumped sections."""
    if np.any(f <= 0) or ref_hz <= 0:
        raise ValueError("Lumped network requires positive frequencies")
    a, d = np.ones((2, len(f)), complex)
    b, c = np.zeros((2, len(f)), complex)
    for part in parts:
        z = part.impedance(f, ref_hz) / z0
        if part.placement == "series":
            b, d = b + a * z, d + c * z
        else:
            a, c = a + b / z, c + d / z
    den = a + b + c + d
    return Network(
        f,
        np.array(
            [[a + b - c - d, 2 * np.ones_like(a)], [2 * np.ones_like(a), d + b - a - c]]
        ).transpose(2, 0, 1)
        / den[:, None, None],
        z0,
    )


def cascade(left: Network, right: Network) -> Network:
    if left.z0 != right.z0 or not np.array_equal(left.f, right.f):
        raise ValueError("Frequency grids and Z0 must agree")
    a, b, c, d = left.s.reshape(-1, 4).T
    e, h, i, j = right.s.reshape(-1, 4).T
    den = 1 - d * e
    if np.any(abs(den) < 1e-13):
        raise ValueError("Singular internal reflection loop")
    return Network(
        left.f,
        np.array(
            [[a + b * c * e / den, b * h / den], [c * i / den, j + i * h * d / den]]
        ).transpose(2, 0, 1),
        left.z0,
    )


def matched(net: Network, parts: list[Part], ref_hz: float) -> Network:
    return cascade(ladder(net.f, parts, ref_hz, net.z0), net)


def yields(net: Network, parts: list[Part], spec: MatchSpec) -> dict[str, Any]:
    """Uniform independent component deviations, fixed across frequency in each trial."""
    from .stability import metrics

    rng = np.random.default_rng(spec.seed)
    tolerances = {"L": spec.tol_l, "C": spec.tol_c, "R": spec.tol_r}
    tol = np.array([tolerances[p.kind] for p in parts])
    factors = rng.uniform(1 - tol, 1 + tol, (spec.trials, len(parts)))
    rl, gain = np.empty((2, spec.trials))
    stable = np.empty(spec.trials, dtype=bool)
    for j, row in enumerate(factors):
        perturbed = [
            p.model_copy(update={"value": p.value * float(v)})
            for p, v in zip(parts, row, strict=True)
        ]
        res = matched(net, perturbed, spec.center)
        rl[j] = -db(res.s[:, 0, 0]).max()
        gain[j] = db(res.s[:, 1, 0]).min()
        stable[j] = metrics(res)["stable"].all()
    accepted = (rl >= spec.min_rl_db) & (gain >= spec.min_gain_db)
    hits = int(np.count_nonzero(accepted))
    # A two-sided Wilson interval remains meaningful with zero or all successful trials.
    rate = hits / spec.trials
    z = 1.959963984540054
    offset = z * z / spec.trials
    center = (rate + offset / 2) / (1 + offset)
    radius = z * math.sqrt((rate * (1 - rate) + offset / 4) / spec.trials) / (1 + offset)
    return {
        "yield_pct": 100 * hits / spec.trials,
        "wilson95_pct": [max(0.0, 100 * (center - radius)), min(100.0, 100 * (center + radius))],
        "rl_failures": int(np.count_nonzero(rl < spec.min_rl_db)),
        "gain_failures": int(np.count_nonzero(gain < spec.min_gain_db)),
        "stability_failures": int(np.count_nonzero(~stable)),
        "stable_and_accepted": int(np.count_nonzero(stable & accepted)),
        "accepted": hits,
        "trials": spec.trials,
        "p05_rl_db": float(np.percentile(rl, 5)),
        "p05_gain_db": float(np.percentile(gain, 5)),
    }


def optimize(net: Network, spec: MatchSpec) -> dict[str, Any]:
    """Minimize peak reflection plus a gain shortfall penalty using Matérn GP-EI."""
    from scipy.optimize import minimize
    from scipy.special import ndtr
    from scipy.stats import qmc
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import Matern

    from .diagnostics import stability_flags

    band = net.at(spec.grid)
    damping = (
        [Part(kind="R", placement="series", value=spec.series_r_ohm)]
        if spec.series_r_ohm is not None
        else []
    )
    load = matched(band, damping, spec.center) if damping else band
    dim = 2 * spec.sections + 1
    rng = np.random.default_rng(spec.seed)
    template = []
    catalogs = []
    bounds = []
    for i in range(dim):
        series = (i % 2 == 0) == (spec.topology == "t")
        is_l = series == (spec.response == "lowpass")
        unit = 1e-9 if is_l else 1e-12
        lo, hi = spec.l_range_nh if is_l else spec.c_range_pf
        bounds.append([lo * unit, hi * unit])
        catalogs.append(preferred(lo, hi, spec.series) * unit)
        template.append(
            Part(
                kind="L" if is_l else "C",
                placement="series" if series else "shunt",
                value=lo * unit,
                q=spec.q_l if is_l else spec.q_c,
            )
        )
    lower, upper = np.log(bounds).T

    def decode(x: Real) -> list[Part]:
        return [
            p.model_copy(update={"value": float(v)})
            for p, v in zip(template, np.exp(lower + x * (upper - lower)), strict=True)
        ]

    def cost(parts: list[Part]) -> float:
        s = matched(load, parts, spec.center).s
        return float(abs(s[:, 0, 0]).max() + 0.12 * max(0, spec.min_gain_db - db(s[:, 1, 0]).min()))

    def objective(x: Real) -> float:
        return cost(decode(x))

    xs = qmc.LatinHypercube(dim, seed=spec.seed).random(6 * dim)
    ys = np.array([objective(x) for x in xs])
    gp = GaussianProcessRegressor(
        kernel=Matern(0.33, nu=2.5), alpha=1e-7, optimizer=None, normalize_y=True
    )
    for _ in range(spec.iterations):
        gp.fit(xs, ys)
        local = xs[ys.argmin()] + rng.normal(0, 0.075, (192, dim))
        candidates = np.vstack((rng.random((256, dim)), local.clip(0, 1)))
        mean, sigma = gp.predict(candidates, return_std=True)
        improvement = ys.min() - mean - 0.001
        z = improvement / np.maximum(sigma, 1e-12)
        ei = improvement * ndtr(z) + sigma * np.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)
        x = candidates[ei.argmax()]
        xs = np.vstack((xs, x))
        ys = np.append(ys, objective(x))
    best = xs[ys.argmin()]
    refined = minimize(
        objective, best, method="Powell", bounds=[(0.0, 1.0)] * dim, options={"maxfev": 500}
    )
    continuous = decode(refined.x if refined.fun < ys.min() else best)
    # Coordinate search around each nearest preferred value, retaining BOM limits.
    indices = [
        int(np.argmin(abs(grid - p.value))) for p, grid in zip(continuous, catalogs, strict=True)
    ]
    parts = [
        p.model_copy(update={"value": float(grid[i])})
        for p, grid, i in zip(continuous, catalogs, indices, strict=True)
    ]
    for _ in range(3):
        for j, (grid, idx) in enumerate(zip(catalogs, indices, strict=True)):
            choices = [
                parts[:j] + [parts[j].model_copy(update={"value": float(v)})] + parts[j + 1 :]
                for v in grid[max(0, idx - 2) : idx + 3]
            ]
            parts = min(choices, key=cost)
    parts.extend(damping)
    result = matched(band, parts, spec.center)
    ideal = matched(band, [p.model_copy(update={"q": None}) for p in parts], spec.center)
    center = net.at(spec.center)

    def gain(bom: list[Part]) -> float:
        return float(db(matched(center, bom, spec.center).s[0, 1, 0]))

    return {
        "parts": [p.model_dump() for p in parts],
        "bom": [p.label() for p in parts],
        "continuous_si": [p.value for p in continuous],
        "ei_steps": spec.iterations,
        "ref_hz": spec.center,
        "matched_conditional_bands": stability_flags(result),
        "worst_rl_db": float(-db(result.s[:, 0, 0]).max()),
        "baseline_rl_db": float(-db(band.s[:, 0, 0]).max()),
        "min_gain_db": float(db(result.s[:, 1, 0]).min()),
        "center_gain_db": gain(parts),
        "max_q_penalty_db": float((db(ideal.s[:, 1, 0]) - db(result.s[:, 1, 0])).max()),
        **yields(band, parts, spec),
    }
