"""RF design and verification, with no solver imports at package startup."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE if (PACKAGE / "configs").is_dir() else PACKAGE.parents[1]
SAMPLE = ROOT / "data" / "sample_lna_gaas.s2p"


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, validate_default=True)


def load_yaml(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as file:
        doc = yaml.safe_load(file)
    if not isinstance(doc, dict):
        raise ValueError("Expected a YAML mapping.")
    return doc


def config(name: str) -> dict[str, Any]:
    return load_yaml(ROOT / "configs" / f"{name}.yaml")
