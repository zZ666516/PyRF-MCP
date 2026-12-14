"""Two-port power waves with a single real reference impedance, Touchstone 1.x."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray

Real = NDArray[np.float64]
Complex = NDArray[np.complex128]
UNITS = {"HZ": 1.0, "KHZ": 1e3, "MHZ": 1e6, "GHZ": 1e9}


def db(value: ArrayLike) -> Real:
    """Amplitude dB with a -300 dB display floor."""
    return 20 * np.log10(np.maximum(np.abs(value), 1e-15))


def dbm_to_w(value: float) -> float:
    return 10.0 ** ((value - 30.0) / 10.0)


def w_to_dbm(watts: float) -> float:
    return 10 * math.log10(watts) + 30


def vswr(gamma: complex) -> float:
    r = abs(gamma)
    if r > 1:
        raise ValueError("VSWR requires a passive termination")
    return (1 + r) / (1 - r) if r < 1 else math.inf


def return_loss_db(gamma: complex) -> float:
    return -20 * math.log10(abs(gamma)) if gamma else math.inf


def gamma_to_z(gamma: complex, z0: float = 50.0) -> complex:
    return z0 * (1 + gamma) / (1 - gamma)


def z_to_gamma(z: complex, z0: float = 50.0) -> complex:
    return (z - z0) / (z + z0)


@dataclass(frozen=True)
class Network:
    f: Real
    s: Complex
    z0: float = 50.0

    def __post_init__(self) -> None:
        f, s = np.asarray(self.f, float), np.asarray(self.s, complex)
        if (
            f.ndim != 1
            or not f.size
            or not np.isfinite(f).all()
            or f[0] < 0
            or np.any(np.diff(f) <= 0)
            or s.shape != (len(f), 2, 2)
            or not np.isfinite(s).all()
            or not (0 < self.z0 < math.inf)
        ):
            raise ValueError(
                "Need increasing nonnegative Hz, finite (n,2,2) S and positive real Z0"
            )
        object.__setattr__(self, "f", f)
        object.__setattr__(self, "s", s)

    def at(self, frequencies: ArrayLike) -> Network:
        grid = np.atleast_1d(np.asarray(frequencies, float))
        if np.any(grid < self.f[0]) or np.any(grid > self.f[-1]):
            raise ValueError(f"Outside measured range {self.f[0]:g}..{self.f[-1]:g} Hz")
        samples = np.stack([np.interp(grid, self.f, v) for v in self.s.reshape(-1, 4).T], axis=1)
        return Network(grid, samples.reshape(-1, 2, 2), self.z0)

    def check(self) -> dict[str, float | bool | int]:
        peak = np.linalg.svd(self.s, compute_uv=False)[:, 0]
        return {
            "points": len(self.f),
            "z0_ohm": self.z0,
            "min_hz": float(self.f[0]),
            "max_hz": float(self.f[-1]),
            "max_singular_value": float(peak.max()),
            "passive": bool(np.all(peak <= 1 + 1e-9)),
            "peak_s21_db": float(db(self.s[:, 1, 0]).max()),
        }


def read_s2p(path: str | Path) -> Network:
    unit, fmt, z0 = "GHZ", "MA", 50.0
    numbers: list[float] = []
    previous = -1.0
    with Path(path).open(encoding="utf-8-sig", errors="replace") as stream:
        for raw in stream:
            # Some 1.x exports mark an explicit noise table in a comment. A
            # restarted frequency is not guaranteed in these marked sections.
            comment = raw.lstrip()
            if (
                numbers
                and comment.startswith("!")
                and comment[1:].upper().split() == ["BEGIN", "NDATA"]
            ):
                break
            line = raw.partition("!")[0].strip().upper()
            if not line:
                continue
            if line.startswith("["):
                raise ValueError("Export Touchstone 1.x S-parameters with a common real Z0")
            if line.startswith("#"):
                if numbers:
                    raise ValueError("Unexpected second option line")
                tokens = iter(line[1:].split())
                for word in tokens:
                    if word in UNITS:
                        unit = word
                    elif word in ("RI", "MA", "DB"):
                        fmt = word
                    elif word == "R":
                        z0 = float(next(tokens, "nan"))
                    elif word != "S":
                        raise ValueError(f"Unsupported Touchstone option {word}")
                continue
            row = [float(x.replace("D", "E")) for x in line.split()]
            # Legacy two-port noise records restart the grid after the last S sample.
            if len(numbers) % 9 == 0 and len(row) == 5 and row[0] < previous:
                break
            numbers.extend(row)
            if len(numbers) % 9 == 0:
                previous = numbers[-9]
    if not numbers or len(numbers) % 9:
        raise ValueError("Each S2P record requires frequency plus four pairs")
    data = np.asarray(numbers).reshape(-1, 9)
    a, b = data[:, 1::2], data[:, 2::2]
    if fmt == "RI":
        s = a + 1j * b
    else:
        s = (10 ** (a / 20) if fmt == "DB" else a) * np.exp(1j * np.deg2rad(b))
    return Network(data[:, 0] * UNITS[unit], s.reshape(-1, 2, 2).transpose(0, 2, 1), z0)


def write_s2p(
    path: str | Path, net: Network, fmt: Literal["RI", "MA", "DB"] = "RI", comment: str = ""
) -> None:
    s = net.s.transpose(0, 2, 1).reshape(-1, 4)
    if fmt not in ("RI", "MA", "DB"):
        raise ValueError("Use RI, MA or DB")
    a, b = (
        (s.real, s.imag)
        if fmt == "RI"
        else (db(s) if fmt == "DB" else abs(s), np.angle(s, deg=True))
    )
    values = np.column_stack([net.f, np.stack([a, b], axis=-1).reshape(-1, 8)])
    note = " ".join(comment.splitlines()).strip() or "PyRF-MCP"
    header = f"! {note}\n! Order S11 S21 S12 S22\n# Hz S {fmt} R {net.z0:.12g}"
    with Path(path).open("w", encoding="utf-8", newline="\n") as stream:
        np.savetxt(stream, values, fmt="%.17g", header=header, comments="")


def gaas_phemt() -> Network:
    """Illustrative common-source die, package leads and common source degeneration."""
    f = np.arange(20, 1001) * 1e7
    p = 2j * np.pi * f
    ygd = p * 48e-15 + 1 / 5000
    gm = 0.105 * np.exp(-p * 3e-12)
    y = np.array([[p * 0.46e-12 + ygd, -ygd], [gm - ygd, 1 / 170 + p * 0.23e-12 + ygd]]).transpose(
        2, 0, 1
    )
    # The common source voltage is Zs*(Ig+Id), contributing to all four Z elements.
    z = np.linalg.inv(y) + (0.95 + p * 0.18e-9)[:, None, None]
    z[:, 0, 0] += 4 + p * 0.55e-9
    z[:, 1, 1] += 2.4 + p * 0.36e-9
    ref = 50 * np.eye(2)
    return Network(f, (z - ref) @ np.linalg.inv(z + ref))


def generate_sample(path: str | Path) -> None:
    write_s2p(
        path,
        gaas_phemt(),
        comment="Synthetic GaAs pHEMT small-signal model. No vendor measurements.",
    )
