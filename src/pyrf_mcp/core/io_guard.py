"""Keep stdout exclusively available to the MCP transport."""

import contextlib
import logging
import sys
from collections.abc import Iterator


def configure_logging() -> None:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, force=True)
    logging.captureWarnings(True)


@contextlib.contextmanager
def isolated_console() -> Iterator[None]:
    """Run only within a worker or single-threaded command, never around the SDK writer."""
    with contextlib.redirect_stdout(sys.stderr):
        yield
