"""IEC preferred numbers and lumped series-loss models in SI units."""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from pydantic import Field

from pyrf_mcp import Inputs

from .touchstone import Complex, Real

Series = Literal["E24", "E96"]
E24 = (
    10,
    11,
    12,
    13,
    15,
    16,
    18,
    20,
    22,
    24,
    27,
    30,
    33,
    36,
    39,
    43,
    47,
    51,
    56,
    62,
    68,
    75,
    82,
    91,
)
E96 = (
    100,
    102,
    105,
    107,
    110,
    113,
    115,
    118,
    121,
    124,
    127,
    130,
    133,
    137,
    140,
    143,
    147,
    150,
    154,
    158,
    162,
    165,
    169,
    174,
    178,
    182,
    187,
    191,
    196,
    200,
    205,
    210,
    215,
    221,
    226,
    232,
    237,
    243,
    249,
    255,
    261,
    267,
    274,
    280,
    287,
    294,
    301,
    309,
    316,
    324,
    332,
    340,
    348,
    357,
    365,
    374,
    383,
    392,
    402,
    412,
    422,
    432,
    442,
    453,
    464,
    475,
    487,
    499,
    511,
    523,
    536,
    549,
    562,
    576,
    590,
    604,
    619,
    634,
    649,
    665,
    681,
    698,
    715,
    732,
    750,
    768,
    787,
    806,
    825,
    845,
    866,
    887,
    909,
    931,
    953,
    976,
)


def preferred(low: float, high: float, series: Series) -> Real:
    if not 0 < low <= high or series not in ("E24", "E96"):
        raise ValueError("Use a positive range and E24 or E96")
    row = np.array(E24 if series == "E24" else E96)
    decades = range(math.floor(math.log10(low)) - 1, math.ceil(math.log10(high)) + 1)
    grid = np.concatenate([row / row[0] * 10.0**n for n in decades])
    return grid[(grid >= low * (1 - 1e-12)) & (grid <= high * (1 + 1e-12))]


def snap(value: float, series: Series = "E24") -> float:
    grid = preferred(value / 2, value * 2, series)
    return float(grid[np.argmin(abs(grid - value))])


class Part(Inputs):
    kind: Literal["C", "L", "R"]
    placement: Literal["series", "shunt"]
    value: float = Field(gt=0)
    q: float | None = Field(
        default=None, gt=0, description="Q at reference frequency. Omit for ideal L or C."
    )

    def esr(self, ref_hz: float) -> float:
        if self.q is None or self.kind == "R":
            return 0.0
        x = 2 * math.pi * ref_hz * self.value
        return (x if self.kind == "L" else 1 / x) / self.q

    def impedance(self, f: Real, ref_hz: float) -> Complex:
        if self.kind == "R":
            return np.full_like(f, self.value, dtype=complex)
        x = 2j * np.pi * f * self.value
        return self.esr(ref_hz) + (x if self.kind == "L" else 1 / x)

    def label(self) -> str:
        factor, unit = {"L": (1e9, "nH"), "C": (1e12, "pF"), "R": (1, "ohm")}[self.kind]
        return f"{self.placement} {self.kind} {self.value * factor:.4g} {unit}"
