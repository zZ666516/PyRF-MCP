"""Optional read-only acquisition of a selected, preconfigured ENA trace."""

from __future__ import annotations

import os
from contextlib import closing
from typing import Any

import numpy as np

from pyrf_mcp.core.io_guard import isolated_console
from pyrf_mcp.core.touchstone import db


def read_trace(device: Any) -> dict[str, Any]:
    """Channel 1, existing sweep. The instrument must already be in ASCII mode."""
    if not device.query(":FORM:DATA?").strip().upper().startswith("ASC"):
        raise ValueError("Select ASCII transfer format on the ENA before reading")
    f = np.asarray(device.query_ascii_values(":SENS1:FREQ:DATA?"))
    data = np.asarray(device.query_ascii_values(":CALC1:DATA:SDAT?"))
    if (
        not f.size
        or data.size != 2 * f.size
        or not np.isfinite(data).all()
        or not np.isfinite(f).all()
        or np.any(np.diff(f) <= 0)
    ):
        raise ValueError("Invalid ENA complex trace or frequency grid")
    s = data[::2] + 1j * data[1::2]
    if f.size > 10001:
        raise ValueError("Select 10001 sweep points or fewer")
    return {
        "status": "acquired",
        "frequency_hz": f.tolist(),
        "real": s.real.tolist(),
        "imag": s.imag.tolist(),
        "magnitude_db": db(s).tolist(),
    }


def acquire() -> dict[str, Any]:
    resource = os.environ.get("PYRF_VNA_RESOURCE")
    if not resource:
        return {
            "status": "unavailable",
            "message": "Install .[vna] and a VISA runtime, then set PYRF_VNA_RESOURCE to your ENA address.",
        }
    with isolated_console():
        try:
            import pyvisa
        except ImportError:
            return {
                "status": "unavailable",
                "message": "Install pip install -e '.[vna]' plus a VISA runtime.",
            }
        try:
            with closing(pyvisa.ResourceManager()) as manager:
                with closing(manager.open_resource(resource, open_timeout=5000)) as device:
                    device.timeout = 10000
                    return read_trace(device)
        except (OSError, ValueError, pyvisa.errors.Error) as exc:
            return {"status": "error", "message": str(exc)}
