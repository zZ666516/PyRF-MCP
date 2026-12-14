"""Isolated Circuit/Nexxim worker and frequency-aligned complex verification."""

from __future__ import annotations

import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import Field

from pyrf_mcp.core.io_guard import configure_logging, isolated_console
from pyrf_mcp.core.smd_library import Part
from pyrf_mcp.core.touchstone import Network, db, read_s2p, write_s2p
from pyrf_mcp.rf_engine.matching import Band, matched

HELP = "Run python -m pip install -e '.[aedt]' in the checkout. Configure ANSYSEM_ROOT252 and a Circuit license. See docs/aedt_2025r2_guide.md."


class AedtSpec(Band):
    version: str = Field("2025.2", pattern=r"^20\d\d\.[12]$")
    non_graphical: bool = True
    max_complex_error: float = Field(0.001, gt=0)
    timeout_s: int = Field(480, ge=30, le=3600)


def availability(spec: AedtSpec) -> dict[str, Any]:
    key = "ANSYSEM_ROOT" + spec.version[2:].replace(".", "")
    try:
        sdk = importlib.util.find_spec("ansys.aedt.core") is not None
    except (ModuleNotFoundError, ImportError, ValueError):
        sdk = False
    root = os.environ.get(key)
    exe = "ansysedt.exe" if os.name == "nt" else "ansysedt"
    ready = bool(sdk and root and (Path(root) / exe).is_file())
    return {
        "status": "ready" if ready else "unavailable",
        "version": spec.version,
        "sdk": sdk,
        "message": f"Found {key}. License checked during solve."
        if ready
        else HELP.replace("ANSYSEM_ROOT252", key),
    }


def _require(value: Any, operation: str) -> Any:
    if not value:
        raise RuntimeError(f"Nexxim failed during {operation}")
    return value


def draw(app: Any, parts: list[Part], ref_hz: float, dut: Path) -> None:
    """Lay out on the Circuit 100 mil grid. Split wires explicitly at every T junction."""
    sch = app.modeler.schematic
    unit = 0.00254
    y = 30 * unit
    cursor = [4 * unit, y]
    _require(sch.create_interface_port("P1", cursor), "port P1")

    def wire(start: list[float], end: list[float]) -> None:
        if not np.allclose(start, end, rtol=0, atol=1e-9):
            _require(sch.create_wire([start, end]), "wire")

    index = 0
    for part in parts:
        shunt = part.placement == "shunt"
        if shunt:
            node = [cursor[0] + 7 * unit, y]
            wire(cursor, node)
            cursor = node
        terminal = cursor
        elements = [(part.kind, part.value)]
        if part.esr(ref_hz) > 0:
            elements.insert(0, ("R", part.esr(ref_hz)))
        for kind, value in elements:
            index += 1
            loc = [terminal[0], terminal[1] - 6 * unit] if shunt else [terminal[0] + 7 * unit, y]
            create = {
                "L": sch.create_inductor,
                "C": sch.create_capacitor,
                "R": sch.create_resistor,
            }[kind]
            component = _require(
                create(name=f"{kind}{index}", value=value, location=loc, angle=90 if shunt else 0),
                kind,
            )
            near, far = sorted(
                (p.location for p in component.pins), key=lambda pt: math.dist(pt, terminal)
            )
            wire(terminal, near)
            terminal = far
        if shunt:
            ground = _require(sch.create_gnd([terminal[0], terminal[1] - 4 * unit]), "ground")
            wire(terminal, ground.pins[0].location)
        else:
            cursor = terminal
    dev = _require(
        sch.create_touchstone_component(
            str(dut), location=[cursor[0] + 9 * unit, y], show_bitmap=False
        ),
        "S2P import",
    )
    pins = {p.name: p.location for p in dev.pins}
    wire(cursor, pins["1"])
    pin = pins["2"]
    output = [pin[0] + 6 * unit, pin[1]]
    _require(sch.create_interface_port("P2", output, angle=180), "port P2")
    wire(pin, output)
    app.modeler.zoom_to_fit()


def solve(app: Any, spec: AedtSpec, folder: Path) -> Network:
    setup = _require(app.create_setup(name="RFVerify"), "NexximLNA setup")
    setup.props["SweepDefinition"]["Data"] = (
        f"LINC {spec.start_ghz}GHz {spec.stop_ghz}GHz {spec.points}"
    )
    _require(setup.update(), "sweep update")
    _require(app.save_project(str(folder / "PyRF.aedt")), "project save")
    _require(app.analyze(setup.name), "linear analysis")
    terms = [f"S(P{i},P{j})" for i in (1, 2) for j in (1, 2)]
    data = _require(
        app.post.get_solution_data(
            expressions=terms,
            setup_sweep_name=setup.name,
            primary_sweep_variable="Freq",
            report_category="Standard",
        ),
        "complex S retrieval",
    )
    scale = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}[data.units_sweeps["Freq"].lower()]
    values = []
    for term in terms:
        x, r = data.get_expression_data(term, formula="real")
        xi, i = data.get_expression_data(term, formula="imag")
        freq = np.asarray(x, dtype=float).ravel() * scale
        if (
            freq.shape != spec.grid.shape
            or not np.allclose(freq, spec.grid, rtol=1e-9, atol=0.01)
            or not np.array_equal(x, xi)
        ):
            raise ValueError(f"Unexpected solver frequency grid for {term}: {freq[:3]}")
        values.append(np.ravel(r) + 1j * np.ravel(i))
    _require(app.save_project(), "results save")
    return Network(spec.grid, np.column_stack(values).reshape(-1, 2, 2))


def _worker(folder: Path) -> None:
    with isolated_console():
        configure_logging()
        from ansys.aedt.core import Circuit, settings

        settings.enable_screen_logs = False
        job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        spec = AedtSpec(**job["spec"])
        parts = [Part(**p) for p in job["parts"]]
        app = Circuit(
            version=spec.version,
            design="RFMatch",
            non_graphical=spec.non_graphical,
            new_desktop=True,
            close_on_exit=True,
        )
        try:
            draw(app, parts, job["ref_hz"], folder / job.get("input_s2p", "device.s2p"))
            data = solve(app, spec, folder)
            write_s2p(folder / "nexxim.s2p", data)
        finally:
            app.release_desktop(close_projects=True, close_desktop=True)


def compare(expected: Network, actual: Network, limit: float) -> dict[str, Any]:
    if (
        expected.z0 != actual.z0
        or expected.f.shape != actual.f.shape
        or not np.allclose(expected.f, actual.f, rtol=1e-9, atol=0.01)
    ):
        raise ValueError("Solver grid or reference impedance mismatch")
    errors = abs(expected.s - actual.s)
    peak = float(errors.max())
    stats = {}
    for i in range(2):
        for j in range(2):
            e = errors[:, i, j]
            stats[f"S{i + 1}{j + 1}"] = {
                "max_complex": float(e.max()),
                "peak_hz": float(expected.f[e.argmax()]),
                "rms_complex": float(np.sqrt(np.mean(e**2))),
                "max_db": float(abs(db(expected.s[:, i, j]) - db(actual.s[:, i, j])).max()),
            }
    return {
        "status": "verified" if peak <= limit else "mismatch",
        "limit": limit,
        "max_complex_error": peak,
        "errors": stats,
    }


def verify(
    net: Network,
    parts: list[Part],
    ref_hz: float,
    spec: AedtSpec,
    output: Path,
    *,
    native_s2p: Path | None = None,
) -> dict[str, Any]:
    """Verify a common grid, optionally importing the untouched vendor file at its native samples."""
    state = availability(spec)
    if state["status"] != "ready":
        return state
    if net.z0 != 50 or not (math.isfinite(ref_hz) and ref_hz > 0):
        raise ValueError("Use 50 ohm S2P data and a positive Q reference frequency")
    if native_s2p is None:
        band = net.at(spec.grid)
    else:
        band = read_s2p(native_s2p)
        if (
            band.z0 != net.z0
            or not np.array_equal(band.f, net.f)
            or not np.array_equal(band.s, net.s)
            or band.f.shape != spec.grid.shape
            or not np.allclose(band.f, spec.grid, rtol=0, atol=1e-5)
        ):
            raise ValueError("Native S2P must match the supplied device and sweep exactly")
    expected = matched(band, parts, ref_hz)
    output.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="aedt_", dir=output)).resolve()
    source = folder / (native_s2p.name if native_s2p else "device.s2p")
    if native_s2p:
        shutil.copyfile(native_s2p, source)
    else:
        write_s2p(source, band)
    write_s2p(folder / "python.s2p", expected)
    job = {
        "parts": [p.model_dump() for p in parts],
        "ref_hz": ref_hz,
        "spec": spec.model_dump(),
        "input_s2p": source.name,
    }
    (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
    # Native child handles also go to the log. The JSON-RPC pipe is never inherited.
    cmd = [sys.executable, "-m", "pyrf_mcp.eda_bridge.aedt_circuit", str(folder)]
    try:
        with (folder / "worker.log").open("wb") as log:
            subprocess.run(
                cmd,
                cwd=folder,
                stdout=log,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                timeout=spec.timeout_s,
                check=True,
            )
        actual = read_s2p(folder / "nexxim.s2p")
        result = compare(expected, actual, spec.max_complex_error)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return {
            "status": "error",
            "directory": str(folder),
            "message": f"{exc}. Inspect worker.log. {HELP}",
        }
    from pyrf_mcp.reporting.plots import comparison

    comparison(expected, actual, folder / "comparison.png")
    (folder / "errors.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return {**result, "directory": str(folder)}


if __name__ == "__main__":
    _worker(Path(sys.argv[1]))
