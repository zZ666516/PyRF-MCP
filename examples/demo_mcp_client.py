"""Run all nine tools through an actual local SDK stdio session, offline."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CASES: dict[str, dict[str, Any]] = {
    "inspect_touchstone": {},
    "analyze_stability": {"frequency_ghz": 1.0},
    "synthesize_l_match": {"frequency_ghz": 5.8, "load_r_ohm": 26.3, "load_x_ohm": -24.4},
    "optimize_matching": {"spec": {"iterations": 3, "trials": 64}},
    "calculate_link_budget": {"preset": "rx28"},
    "design_phased_array": {"spec": {"trials": 32}},
    "verify_aedt": {"run": False},
    "read_vna_trace": {},
    "generate_report": {},
}


async def exercise(output: Path) -> dict[str, Any]:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "pyrf_mcp.cli", "serve"],
        env={"PYRF_OUTPUT_DIR": str(output.resolve()), "PYRF_VNA_RESOURCE": ""},
    )
    results = {}
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            if {t.name for t in tools} != set(CASES):
                raise RuntimeError("Tool registry differs from client coverage")
            for name, kwargs in CASES.items():
                result = await session.call_tool(name, kwargs)
                if result.isError or not result.structuredContent:
                    raise RuntimeError(f"{name} failed — {result.content}")
                results[name] = result.structuredContent
                sys.stderr.write(f"OK  {name}\n")
    return results


if __name__ == "__main__":
    data = asyncio.run(exercise(Path(os.getenv("PYRF_OUTPUT_DIR", "runs/client"))))
    sys.stderr.write(json.dumps(data["generate_report"], indent=2) + "\n")
