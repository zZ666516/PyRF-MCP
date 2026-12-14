"""Quantified design flags. Small-signal stability is conditional on measured coverage."""

from typing import Any

import numpy as np

from pyrf_mcp.core.touchstone import Network

from .stability import metrics


def stability_flags(net: Network) -> list[dict[str, float]]:
    flags = ~metrics(net)["stable"]
    edges = np.diff(np.r_[0, flags.astype(int), 0])
    return [
        {"start_hz": float(net.f[i]), "stop_hz": float(net.f[j - 1])}
        for i, j in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True)
    ]


def chain_flags(result: dict[str, Any]) -> dict[str, str | None]:
    rows = result["stages"]
    noise = max(rows, key=lambda row: row["added_noise_factor"])
    return {
        "noise": noise["name"] if noise["added_noise_factor"] else None,
        "im3": max(rows, key=lambda row: row["inverse_iip3_per_w"])["name"],
        "compression": min(rows, key=lambda row: row["stage_ip1db_referred_dbm"])["name"],
    }


def match_flags(result: dict[str, Any]) -> list[str]:
    flags = []
    if result["matched_conditional_bands"]:
        flags.append(
            "The matched two-port requires a stability check for the intended terminations. Yield only covers gain and return loss."
        )
    if result["max_q_penalty_db"] > 0.25:
        flags.append("Finite Q costs over 0.25 dB of forward gain somewhere in band.")
    if result["yield_pct"] < 95:
        flags.append("Below 95% simulated yield. Revisit tolerance bins or matching bandwidth.")
    return flags


def array_flags(result: dict[str, Any]) -> list[str]:
    flags = []
    if result["grating_risk"]:
        flags.append(
            "A reciprocal-lattice replica reaches the visible region. Reduce spacing or scan."
        )
    a = result["ideal"]["sll_db"]
    b = result["quantized"]["sll_db"]
    if a is not None and b is not None and b - a > 1:
        flags.append(f"Phase rounding raises the scan-cut sidelobe by {b - a:.2f} dB.")
    return flags
