"""Generate a scan cut, phase commands and error percentiles."""

import json
import sys
from pathlib import Path

from pyrf_mcp import config
from pyrf_mcp.reporting.plots import pattern
from pyrf_mcp.rf_engine.phased_array import ArraySpec, simulate

if __name__ == "__main__":
    spec = ArraySpec(**config("phased_array_28ghz"))
    data = simulate(spec)
    pattern(spec, data, Path("runs/array/beam.png"))
    sys.stderr.write(json.dumps(data, indent=2) + "\n")
