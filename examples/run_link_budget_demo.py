"""Compare the two receiver presets."""

import json
import sys
from pathlib import Path

from pyrf_mcp import config
from pyrf_mcp.reporting.plots import waterfall
from pyrf_mcp.rf_engine.diagnostics import chain_flags
from pyrf_mcp.rf_engine.link_budget import Receiver, budget

if __name__ == "__main__":
    for name, settings in config("rx_front_end_chain").items():
        data = budget(Receiver(**settings))
        waterfall(data, Path("runs/link") / f"{name}.png")
        sys.stderr.write(json.dumps({**data, "dominant": chain_flags(data)}, indent=2) + "\n")
