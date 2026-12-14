"""Rectangular array factors in direction cosines u and v, broadside along +z."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
from pydantic import Field, PositiveFloat, model_validator
from scipy.signal import find_peaks
from scipy.signal.windows import chebwin, taylor

from pyrf_mcp import Inputs
from pyrf_mcp.core.touchstone import Complex, Real, db


class ArraySpec(Inputs):
    frequency_ghz: PositiveFloat = 28
    nx: int = Field(16, ge=2, le=256)
    ny: int = Field(1, ge=1, le=256)
    dx_lambda: float = Field(0.5, gt=0, le=5)
    dy_lambda: float = Field(0.5, gt=0, le=5)
    scan_deg: float = Field(27, ge=-90, le=90)
    azimuth_deg: float = Field(0, ge=-180, le=180)
    taper: Literal["uniform", "taylor", "chebyshev"] = "taylor"
    sidelobe_db: float = Field(32, ge=15, le=100)
    phase_bits: int | None = Field(4, ge=1, le=16)
    amplitude_rms_db: float = Field(0.35, ge=0, le=10)
    phase_rms_deg: float = Field(3, ge=0, le=180)
    trials: int = Field(300, ge=1, le=2000)
    seed: int = Field(28, ge=0, le=2**32 - 1)

    @model_validator(mode="after")
    def extent(self) -> ArraySpec:
        if self.nx * self.ny > 4096 or self.nx * self.ny * self.trials > 1_500_000:
            raise ValueError("Reduce elements or trials for the pattern sweep")
        if self.ny == 1 and self.azimuth_deg != 0:
            raise ValueError("Use the xz plane (azimuth_deg=0) for a ULA")
        return self


def directions(theta_deg: Real | float, phi_deg: float) -> tuple[Real, Real]:
    r = np.sin(np.deg2rad(theta_deg))
    phi = np.deg2rad(phi_deg)
    return r * np.cos(phi), r * np.sin(phi)


def weights(spec: ArraySpec, ideal: bool = False) -> Complex:
    def window(n: int) -> Real:
        if n <= 2 or spec.taper == "uniform":
            return np.ones(n)
        if spec.taper == "chebyshev":
            return chebwin(n, at=spec.sidelobe_db)
        return taylor(n, nbar=min(4, n), sll=spec.sidelobe_db)

    u, v = directions(spec.scan_deg, spec.azimuth_deg)
    x = np.arange(spec.nx) * spec.dx_lambda
    y = np.arange(spec.ny) * spec.dy_lambda
    phase = -2 * np.pi * (x[None, :] * u + y[:, None] * v)
    if not ideal and spec.phase_bits is not None:
        step = 2 * np.pi / 2**spec.phase_bits
        phase = step * np.rint(phase / step)
    amp = np.outer(window(spec.ny), window(spec.nx))
    return amp * np.exp(1j * phase) / amp.sum()


def array_factor(spec: ArraySpec, w: Complex, u: Real, v: Real) -> Complex:
    """Complex field over an outer grid with axes (v,u)."""
    ex = np.exp(2j * np.pi * spec.dx_lambda * np.outer(np.arange(spec.nx), u))
    ey = np.exp(2j * np.pi * spec.dy_lambda * np.outer(v, np.arange(spec.ny)))
    return ey @ w @ ex


def cut_matrix(spec: ArraySpec, angles: Real) -> Complex:
    u, v = directions(angles, spec.azimuth_deg)
    phase = (
        np.arange(spec.nx)[None, :, None] * spec.dx_lambda * u
        + np.arange(spec.ny)[:, None, None] * spec.dy_lambda * v
    )
    return np.exp(2j * np.pi * phase.reshape(-1, len(angles)))


def beam_metrics(angles: Real, field: Complex) -> dict[str, float | None]:
    amplitude = abs(field)
    peak = int(amplitude.argmax())
    power = db(amplitude / amplitude[peak])
    minima = find_peaks(-amplitude)[0]
    left = minima[minima < peak]
    right = minima[minima > peak]
    side = []
    if left.size:
        side.append(power[: left[-1] + 1].max())
    if right.size:
        side.append(power[right[0] :].max())
    below_left = np.flatnonzero(power[:peak] < -3)
    below_right = np.flatnonzero(power[peak:] < -3)
    width = (
        float(angles[peak + below_right[0]] - angles[below_left[-1]])
        if below_left.size and below_right.size
        else None
    )
    return {
        "pointing_deg": float(angles[peak]),
        "sll_db": float(max(side)) if side else None,
        "hpbw_deg": width,
        "peak_db": float(db(amplitude[peak])),
    }


def grating_risk(spec: ArraySpec) -> bool:
    """Visible nearest reciprocal-lattice replicas for the requested scan."""
    u, v = directions(spec.scan_deg, spec.azimuth_deg)
    if spec.ny == 1:
        return bool(abs(u) + 1 >= 1 / spec.dx_lambda - 1e-12)
    return any(
        (u + i / spec.dx_lambda) ** 2 + (v + j / spec.dy_lambda) ** 2 <= 1 + 1e-12
        for i in (-1, 0, 1)
        for j in (-1, 0, 1)
        if i or j
    )


def simulate(spec: ArraySpec) -> dict[str, Any]:
    angles = np.linspace(-90, 90, 1801)
    basis = cut_matrix(spec, angles)
    ideal = weights(spec, True).ravel()
    w = weights(spec).ravel()
    reference = beam_metrics(angles, ideal @ basis)
    nominal = beam_metrics(angles, w @ basis)
    rng = np.random.default_rng(spec.seed)
    errors = []
    sll = []
    for offset in range(0, spec.trials, 32):
        shape = (min(32, spec.trials - offset), w.size)
        amplitude = 10 ** (rng.normal(0, spec.amplitude_rms_db, shape) / 20)
        phase = np.deg2rad(rng.normal(0, spec.phase_rms_deg, shape))
        batch = (w * amplitude * np.exp(1j * phase)) @ basis
        for pattern in batch:
            trial = beam_metrics(angles, pattern)
            errors.append(abs(float(trial["pointing_deg"]) - spec.scan_deg))
            if trial["sll_db"] is not None:
                sll.append(trial["sll_db"])
    wavelength_mm = 299.792458 / spec.frequency_ghz
    return {
        "elements": w.size,
        "dx_mm": spec.dx_lambda * wavelength_mm,
        "dy_mm": spec.dy_lambda * wavelength_mm,
        "ideal": reference,
        "quantized": nominal,
        "trials": spec.trials,
        "p95_pointing_error_deg": float(np.percentile(errors, 95)),
        "p95_sll_db": float(np.percentile(sll, 95)) if sll else None,
        "grating_risk": grating_risk(spec),
        "phase_codes_deg": np.round(np.angle(w, deg=True), 6).tolist(),
        "amplitude": abs(w).tolist(),
    }
