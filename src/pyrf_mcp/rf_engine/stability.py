"""Bilateral small-signal stability and operating power gain contours."""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np

from pyrf_mcp.core.touchstone import Complex, Network, Real


def _ratio(num: Real, den: Real) -> Real:
    out = np.where(num > 0, np.inf, np.where(num < 0, -np.inf, np.nan))
    return np.divide(num, den, where=den != 0, out=out)


def metrics(net: Network) -> dict[str, np.ndarray]:
    a, b, c, d = net.s.reshape(-1, 4).T
    delta = a * d - b * c
    prod = abs(b * c)
    k = _ratio(1 - abs(a) ** 2 - abs(d) ** 2 + abs(delta) ** 2, 2 * prod)
    mu = _ratio(1 - abs(a) ** 2, abs(d - delta * a.conj()) + prod)
    reverse = _ratio(1 - abs(d) ** 2, abs(a - delta * d.conj()) + prod)
    stable = (k > 1) & (abs(delta) < 1)
    # Rationalized MAG avoids cancellation for large K. Handle unilateral limit separately.
    msg = _ratio(abs(c), abs(b))
    mag = np.full_like(k, np.nan)
    ix = stable & (prod > 0)
    mag[ix] = msg[ix] / (k[ix] + np.sqrt(k[ix] ** 2 - 1))
    ix = stable & (prod == 0)
    mag[ix] = abs(c[ix]) ** 2 / ((1 - abs(a[ix]) ** 2) * (1 - abs(d[ix]) ** 2))
    return {
        "k": k,
        "delta_abs": abs(delta),
        "mu": mu,
        "mu_prime": reverse,
        "stable": stable,
        "msg_linear": msg,
        "mag_linear": mag,
    }


def _boundary(coeff: float, center_term: complex, constant: float) -> dict[str, Any]:
    # coeff*|gamma|^2 - 2 Re(conj(center_term)*gamma) + constant = 0
    if abs(coeff) < 1e-14:
        return {
            "type": "line" if abs(center_term) > 1e-14 else "degenerate",
            "abc": [-2 * center_term.real, -2 * center_term.imag, constant],
        }
    center = center_term / coeff
    r2 = abs(center) ** 2 - constant / coeff
    if r2 < -1e-10:
        return {"type": "empty"}
    return {
        "type": "circle",
        "center": [float(center.real), float(center.imag)],
        "radius": math.sqrt(max(0, r2)),
    }


def stability_circle(s: Complex, plane: Literal["source", "load"]) -> dict[str, Any]:
    a, b, c, d = map(complex, s.ravel())
    if plane == "source":
        a, d = d, a
    elif plane != "load":
        raise ValueError("Expected source or load plane")
    delta = a * d - b * c
    circle = _boundary(
        abs(d) ** 2 - abs(delta) ** 2, (d - delta * a.conjugate()).conjugate(), 1 - abs(a) ** 2
    )
    return {**circle, "origin_stable": abs(a) < 1}


def gain_circle(s: Complex, gain_db: float) -> dict[str, Any]:
    """Constant operating power gain in the load plane, Gp = Pload / Pin."""
    a, b, c, d = map(complex, s.ravel())
    if not c:
        return {"type": "empty"}
    delta = a * d - b * c
    g = 10 ** (gain_db / 10) / abs(c) ** 2
    return _boundary(
        1 + g * (abs(d) ** 2 - abs(delta) ** 2),
        g * (d - delta * a.conjugate()).conjugate(),
        g * (1 - abs(a) ** 2) - 1,
    )


def point(net: Network, hz: float, gain_db: float = 10.0) -> dict[str, Any]:
    one = net.at(hz)
    vals = metrics(one)
    s = one.s[0]
    output = {
        key: float(x[0]) if np.isfinite(x[0]) else None
        for key, x in vals.items()
        if key != "stable"
    }
    return {
        "frequency_hz": hz,
        **output,
        "stable": bool(vals["stable"][0]),
        "source": stability_circle(s, "source"),
        "load": stability_circle(s, "load"),
        "operating_gain_db": gain_db,
        "gain_circle": gain_circle(s, gain_db),
    }
