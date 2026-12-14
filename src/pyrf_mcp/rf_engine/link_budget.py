"""Matched RF receiver chain. All distortion powers are in dBm at stage inputs."""

import math
from typing import Any

from pydantic import Field, PositiveFloat

from pyrf_mcp import Inputs
from pyrf_mcp.core.touchstone import dbm_to_w, w_to_dbm


class Stage(Inputs):
    name: str = Field(min_length=1, max_length=80)
    gain_db: float = Field(ge=-150, le=150)
    nf_db: float = Field(ge=0, le=150)
    iip3_dbm: float = Field(ge=-200, le=200)
    ip1db_dbm: float = Field(ge=-200, le=200)


class Receiver(Inputs):
    frequency_ghz: PositiveFloat
    antenna_dbi: float = 0.0
    bandwidth_hz: PositiveFloat
    snr_db: float = 10.0
    antenna_k: PositiveFloat = 290.0
    stages: list[Stage] = Field(min_length=1, max_length=64)


def budget(rx: Receiver) -> dict[str, Any]:
    gain, nf, inv3, inv1 = 1.0, 1.0, 0.0, 0.0
    rows = []
    for stage in rx.stages:
        excess = (10 ** (stage.nf_db / 10) - 1) / gain
        distortion = gain / dbm_to_w(stage.iip3_dbm)
        compression = gain / dbm_to_w(stage.ip1db_dbm)
        inv3 += distortion
        inv1 += compression
        nf += excess
        gain *= 10 ** (stage.gain_db / 10)
        if not 1e-240 < gain < 1e240:
            raise ValueError("Cumulative gain outside numerical range")
        rows.append(
            {
                "name": stage.name,
                "gain_db": stage.gain_db,
                "cumulative_gain_db": 10 * math.log10(gain),
                "cumulative_nf_db": 10 * math.log10(nf),
                "added_noise_factor": excess,
                "inverse_iip3_per_w": distortion,
                "stage_ip1db_referred_dbm": w_to_dbm(1 / compression),
            }
        )
    for row in rows:
        row["im3_pct"] = 100 * row["inverse_iip3_per_w"] / inv3
        row["added_noise_pct"] = 100 * row["added_noise_factor"] / (nf - 1) if nf > 1 else 0.0
    g = 10 * math.log10(gain)
    iip3, ip1 = w_to_dbm(1 / inv3), w_to_dbm(1 / inv1)
    # F is defined at 290 K. Refer added equivalent temperature to the antenna terminals.
    system_k = rx.antenna_k + 290 * (nf - 1)
    floor = w_to_dbm(1.380649e-23 * system_k * rx.bandwidth_hz)
    return {
        "frequency_ghz": rx.frequency_ghz,
        "gain_db": g,
        "nf_db": 10 * math.log10(nf),
        "iip3_dbm": iip3,
        "oip3_dbm": iip3 + g,
        "ip1db_est_dbm": ip1,
        "op1db_est_dbm": ip1 + g - 1,
        "noise_floor_dbm": floor,
        "mds_dbm": floor + rx.snr_db,
        "sfdr_db": 2 * (iip3 - floor) / 3,
        "isotropic_mds_dbm": floor + rx.snr_db - rx.antenna_dbi,
        "stages": rows,
    }
