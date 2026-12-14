"""Run the finite-Q input design and flag conditionally stable samples."""

import json
import sys
from pathlib import Path

from pyrf_mcp import SAMPLE, config
from pyrf_mcp.core.smd_library import Part
from pyrf_mcp.core.touchstone import read_s2p
from pyrf_mcp.reporting.plots import matching, smith
from pyrf_mcp.rf_engine.diagnostics import stability_flags
from pyrf_mcp.rf_engine.matching import MatchSpec, matched, optimize


def main() -> None:
    out = Path("runs/matching")
    spec = MatchSpec(**config("lna_matching_opt"))
    net = read_s2p(SAMPLE)
    design = optimize(net, spec)
    bare = net.at(spec.grid)
    after = matched(bare, [Part(**p) for p in design["parts"]], spec.center)
    matching(bare, after, spec.min_rl_db, out / "matching.png")
    smith(net, 1e9, out / "stability.png")
    sys.stderr.write(json.dumps({**design, "conditional": stability_flags(net)}, indent=2) + "\n")


if __name__ == "__main__":
    main()
