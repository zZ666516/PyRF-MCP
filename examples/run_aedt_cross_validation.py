"""Call the same verification path as the CLI, including overrides and exit codes."""

import sys

from pyrf_mcp.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["verify-aedt", *sys.argv[1:]]))
