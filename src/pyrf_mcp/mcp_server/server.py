"""Typed RF operations over the official FastMCP SDK."""

from __future__ import annotations

import contextlib
import os
import tempfile
from pathlib import Path
from typing import Annotated, Any, Literal, TextIO

from mcp.server.fastmcp import FastMCP
from mcp.server.stdio import stdio_server
from pydantic import Field, FiniteFloat, PositiveFloat

from pyrf_mcp import SAMPLE, config
from pyrf_mcp.core.smd_library import Part
from pyrf_mcp.core.touchstone import Network, db, read_s2p
from pyrf_mcp.eda_bridge.aedt_circuit import AedtSpec, availability, verify
from pyrf_mcp.instruments.vna_scpi import acquire
from pyrf_mcp.rf_engine import diagnostics as diag
from pyrf_mcp.rf_engine.link_budget import Receiver, budget
from pyrf_mcp.rf_engine.matching import MatchSpec, input_z, optimize, synthesize_l
from pyrf_mcp.rf_engine.phased_array import ArraySpec, simulate
from pyrf_mcp.rf_engine.stability import point

mcp = FastMCP("PyRF-MCP", log_level="WARNING")


def device_path(file: str | None) -> Path:
    if file is None:
        return SAMPLE
    root = Path(os.environ.get("PYRF_DATA_DIR", "data")).resolve()
    path = (root / file).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != ".s2p" or not path.is_file():
        raise ValueError("Choose an existing .s2p within PYRF_DATA_DIR")
    if path.stat().st_size > 32 * 1024**2:
        raise ValueError("Limit S2P inputs to 32 MiB")
    return path


def device(file: str | None) -> Network:
    return read_s2p(device_path(file))


def output_dir() -> Path:
    root = Path(os.environ.get("PYRF_OUTPUT_DIR", "runs")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


@mcp.tool()
def inspect_touchstone(
    file: str | None = None, frequency_ghz: PositiveFloat = 5.8
) -> dict[str, Any]:
    """Check passivity by singular values and return complex S at one GHz frequency. Omit file for the pHEMT."""
    net = device(file)
    data = net.at(frequency_ghz * 1e9).s[0]
    return {
        **net.check(),
        "frequency_ghz": frequency_ghz,
        "parameters": {
            f"S{i + 1}{j + 1}": {"real": float(z.real), "imag": float(z.imag), "db": float(db(z))}
            for i, row in enumerate(data)
            for j, z in enumerate(row)
        },
    }


@mcp.tool()
def analyze_stability(
    file: str | None = None,
    frequency_ghz: PositiveFloat = 5.8,
    gain_db: Annotated[float, Field(ge=-200, le=200)] = 10.0,
) -> dict[str, Any]:
    """Compute K, delta, both mu factors, MSG/MAG power ratios, stability and operating gain circles, and risk bands."""
    net = device(file)
    return {
        **point(net, frequency_ghz * 1e9, gain_db),
        "conditional_bands": diag.stability_flags(net),
    }


@mcp.tool()
def synthesize_l_match(
    load_r_ohm: PositiveFloat,
    load_x_ohm: FiniteFloat,
    frequency_ghz: PositiveFloat,
    source_r_ohm: PositiveFloat = 50.0,
    source_x_ohm: FiniteFloat = 0.0,
) -> dict[str, Any]:
    """Synthesize lossless conjugate L matches. Parts run from source to load in SI units."""
    source = complex(source_r_ohm, source_x_ohm)
    load = complex(load_r_ohm, load_x_ohm)
    f = frequency_ghz * 1e9
    result = []
    for parts in synthesize_l(load, f, source):
        zin = input_z(parts, load, f)
        err = (zin - source.conjugate()) / (zin + source)
        result.append(
            {
                "parts": [p.model_dump() for p in parts],
                "bom": [p.label() for p in parts],
                "zin_ohm": [zin.real, zin.imag],
                "reflection_db": float(db(err)),
            }
        )
    return {"solutions": result}


@mcp.tool()
def optimize_matching(file: str | None = None, spec: MatchSpec | None = None) -> dict[str, Any]:
    """Optimize a Pi or T input ladder using GP-EI and E24/E96. Return SI parts and joint full-band yield."""
    params = spec or MatchSpec(**config("lna_matching_opt"))
    net = device(file)
    result = optimize(net, params)
    return {
        **result,
        "diagnostics": diag.match_flags(result),
        "conditional_bands": diag.stability_flags(net.at(params.grid)),
    }


@mcp.tool()
def calculate_link_budget(
    preset: Literal["rx58", "rx28"] = "rx58", receiver: Receiver | None = None
) -> dict[str, Any]:
    """Compute terminal-referred noise, compression estimate, IM3, MDS and SFDR. A custom receiver overrides the preset."""
    chain = receiver or Receiver(**config("rx_front_end_chain")[preset])
    result = budget(chain)
    return {**result, "bottlenecks": diag.chain_flags(result)}


@mcp.tool()
def design_phased_array(spec: ArraySpec | None = None) -> dict[str, Any]:
    """Steer a ULA or UPA and estimate phase rounding, grating risk and Gaussian error statistics. Angles in degrees."""
    result = simulate(spec or ArraySpec(**config("phased_array_28ghz")))
    return {**result, "diagnostics": diag.array_flags(result)}


@mcp.tool()
def verify_aedt(
    run: bool = False,
    file: str | None = None,
    spec: AedtSpec | None = None,
    parts: Annotated[list[Part], Field(min_length=1, max_length=18)] | None = None,
    ref_hz: PositiveFloat | None = None,
) -> dict[str, Any]:
    """Check availability. With run=true launch a dedicated licensed Nexxim session. Supply SI parts or use the demo optimizer."""
    settings = spec or AedtSpec(**config("aedt_2025r2"))
    state = availability(settings)
    if not run or state["status"] != "ready":
        return state
    net = device(file)
    if parts is None:
        params = MatchSpec.model_validate(
            config("lna_matching_opt")
            | settings.model_dump(include={"start_ghz", "stop_ghz", "points"})
        )
        parts = [Part(**p) for p in optimize(net, params)["parts"]]
    return verify(net, parts, ref_hz or settings.center, settings, output_dir())


@mcp.tool()
def read_vna_trace() -> dict[str, Any]:
    """Read the selected ENA channel-1 trace from PYRF_VNA_RESOURCE in ASCII mode without changing settings."""
    return acquire()


@mcp.tool()
def generate_report(file: str | None = None) -> dict[str, Any]:
    """Run the offline reference study, writing Markdown, PNG, S2P and JSON into a new directory."""
    from pyrf_mcp.reporting.report_gen import study

    path = device_path(file)
    target = Path(tempfile.mkdtemp(prefix="study_", dir=output_dir()))
    result = study(target, path)
    return {
        "report": str(target / "report.md"),
        "results": str(target / "results.json"),
        "yield_pct": result["matching"]["yield_pct"],
    }


async def serve(protocol: TextIO) -> None:
    # The SDK captures the UTF-8 stream at context entry. All subsequent user code
    # sees stderr as stdout, including incidental third-party Python output.
    async with contextlib.AsyncExitStack() as stack:
        with contextlib.redirect_stdout(protocol):
            reader, writer = await stack.enter_async_context(stdio_server())
        server = mcp._mcp_server
        await server.run(reader, writer, server.create_initialization_options())
