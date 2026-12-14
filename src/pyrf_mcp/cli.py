"""Console entry points. Human messages use stderr only."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from pyrf_mcp import ROOT, SAMPLE, load_yaml
from pyrf_mcp.core.io_guard import configure_logging, isolated_console


def start_server() -> None:
    # Preserve a private handle to the wire and protect fd 1 from native libraries.
    sys.stdout.flush()
    with os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8") as protocol:
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
        with isolated_console():
            from pyrf_mcp.mcp_server.server import serve

            asyncio.run(serve(protocol))


def verify_command(args: argparse.Namespace) -> int:
    from pyrf_mcp.core.smd_library import Part
    from pyrf_mcp.core.touchstone import read_s2p
    from pyrf_mcp.eda_bridge.aedt_circuit import AedtSpec, availability, verify
    from pyrf_mcp.rf_engine.matching import MatchSpec, optimize

    spec = AedtSpec(**load_yaml(args.configs / "aedt_2025r2.yaml"))
    result = availability(spec)
    if not args.check and result["status"] == "ready":
        net = read_s2p(args.s2p)
        match = MatchSpec(**load_yaml(args.configs / "lna_matching_opt.yaml"))
        best = optimize(net, match)
        result = verify(net, [Part(**p) for p in best["parts"]], match.center, spec, args.output)
    sys.stderr.write(json.dumps(result, indent=2) + "\n")
    return 0 if result["status"] in ("ready", "verified") else 2


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = argparse.ArgumentParser(prog="pyrf-mcp")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="Run MCP over stdio")
    sample = sub.add_parser("generate-sample", help="Write the synthetic pHEMT fixture")
    sample.add_argument("--output", type=Path, default=Path("sample_lna_gaas.s2p"))
    for name in ("demo", "verify-aedt"):
        command = sub.add_parser(name)
        command.add_argument("--configs", type=Path, default=ROOT / "configs")
        command.add_argument("--s2p", type=Path, default=SAMPLE)
        command.add_argument("--output", type=Path, default=Path("runs") / name)
        if name == "verify-aedt":
            command.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "serve":
        start_server()
        return 0
    try:
        with isolated_console():
            if args.command == "generate-sample":
                from pyrf_mcp.core.touchstone import generate_sample

                args.output.parent.mkdir(parents=True, exist_ok=True)
                generate_sample(args.output)
            elif args.command == "demo":
                from pyrf_mcp.reporting.report_gen import study

                summary = study(args.output, args.s2p, args.configs)
                sys.stderr.write(
                    f"Report written to {args.output.resolve() / 'report.md'} (yield {summary['matching']['yield_pct']:.2f}%)\n"
                )
            else:
                return verify_command(args)
    except (ValueError, OSError, RuntimeError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
