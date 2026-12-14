import asyncio
import json
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from pyrf_mcp import ROOT
from pyrf_mcp.mcp_server.server import device_path, mcp

CLIENT = runpy.run_path(str(ROOT / "examples" / "demo_mcp_client.py"))


def test_tool_schema() -> None:
    tools = asyncio.run(mcp.list_tools())
    assert {t.name for t in tools} == set(CLIENT["CASES"])
    for tool in tools:
        assert tool.description and tool.outputSchema
        for schema in (tool.inputSchema, tool.outputSchema):
            jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(CLIENT["CASES"][tool.name], tool.inputSchema)


def test_client_end_to_end(tmp_path: Path) -> None:
    results = asyncio.run(CLIENT["exercise"](tmp_path))
    assert results["inspect_touchstone"]["passive"] is False
    assert results["analyze_stability"]["k"] < 1
    assert results["synthesize_l_match"]["solutions"][0]["reflection_db"] < -30
    assert len(results["optimize_matching"]["parts"]) == 3
    assert results["calculate_link_budget"]["frequency_ghz"] == 28
    assert results["design_phased_array"]["elements"] == 16
    assert results["verify_aedt"]["status"] in ("unavailable", "ready")
    assert results["read_vna_trace"]["status"] == "unavailable"
    assert Path(results["generate_report"]["report"]).is_file()
    json.dumps(results, allow_nan=False)


def test_protocol_clean_stdout() -> None:
    init = {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "wire", "version": "1"},
    }
    messages: list[dict[str, Any]] = [
        {"id": 1, "method": "initialize", "params": init},
        {"method": "notifications/initialized", "params": {}},
        {"id": 2, "method": "tools/call", "params": {"name": "verify_aedt", "arguments": {}}},
        {
            "id": 3,
            "method": "tools/call",
            "params": {"name": "analyze_stability", "arguments": {"frequency_ghz": 0}},
        },
    ]

    async def exchange() -> list[dict[str, Any]]:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pyrf_mcp.cli",
            "serve",
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        assert proc.stdin and proc.stdout
        received = []
        try:
            for message in messages:
                proc.stdin.write((json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
                await proc.stdin.drain()
                if "id" in message:
                    received.append(json.loads(await asyncio.wait_for(proc.stdout.readline(), 30)))
            proc.stdin.close()
            assert await asyncio.wait_for(proc.wait(), 10) == 0
            assert await proc.stdout.read() == b""
            return received
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    replies = asyncio.run(exchange())
    assert all(r["jsonrpc"] == "2.0" for r in replies)
    assert {r["id"] for r in replies} == {1, 2, 3}
    assert next(r for r in replies if r["id"] == 3)["result"]["isError"]


def test_data_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYRF_DATA_DIR", str(tmp_path))
    target = tmp_path / "model.s2p"
    target.write_text("# Hz S RI R 50")
    assert device_path("model.s2p") == target
    with pytest.raises(ValueError):
        device_path("../model.s2p")
