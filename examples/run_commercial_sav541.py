"""Reproduce the SAV-541+ 3 V / 60 mA case using a locally acquired vendor file."""

from __future__ import annotations

import argparse
import cmath
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

from pyrf_mcp import load_yaml
from pyrf_mcp.core.io_guard import configure_logging, isolated_console
from pyrf_mcp.core.smd_library import Part
from pyrf_mcp.core.touchstone import Network, db, read_s2p
from pyrf_mcp.eda_bridge.aedt_circuit import AedtSpec, verify
from pyrf_mcp.reporting import plots
from pyrf_mcp.rf_engine.diagnostics import stability_flags
from pyrf_mcp.rf_engine.matching import MatchSpec, matched, optimize
from pyrf_mcp.rf_engine.stability import metrics

REPO = Path(__file__).resolve().parents[1]
FILENAME = "SAV_541_S2_3V_60mA.s2p"
REFERENCE_SHA256 = "18c6f651eefe595ae3771cbf5cc41d7e743b8fc1d3cd0d7c05471fad98816e94"


def audit(path: Path, net: Network) -> dict[str, Any]:
    """Cross-check each GHz/MA row independently of the general Touchstone reader."""
    text = path.read_bytes()
    ac = []
    noise = 0
    block = ""
    for line in text.decode("utf-8-sig").splitlines():
        words = line.strip().upper().split()
        if words in (["!BEGIN", "ACDATA"], ["!BEGIN", "NDATA"]):
            block = words[1]
        elif words and words[0] == "!END":
            block = ""
        elif not words or words[0].startswith("!"):
            continue
        elif words[0] == "#":
            if words != ["#", "GHZ", "S", "MA", "R", "50"]:
                raise ValueError("Expected the vendor GHz / MA / 50 ohm file")
        elif block == "NDATA":
            noise += 1
        elif block == "ACDATA":
            ac.append([float(v) for v in line.partition("!")[0].split()])
    if len(ac) != 401 or net.f.size != len(ac) or noise != 12 or net.z0 != 50:
        raise ValueError(
            "Unexpected device export. Check bias, AC records and trailing noise section."
        )
    peak = 0.0
    for row, s, f in zip(ac, net.s, net.f, strict=True):
        if len(row) != 9 or f != row[0] * 1e9:
            raise ValueError("Frequency grid or AC row length changed")
        for j, z in enumerate((s[0, 0], s[1, 0], s[0, 1], s[1, 1])):
            peak = max(
                peak, float(abs(z - cmath.rect(row[1 + 2 * j], math.radians(row[2 + 2 * j]))))
            )
    if peak > 1e-13:
        raise ValueError("Complex S parameters disagree with the source MA records")
    digest = hashlib.sha256(text).hexdigest()
    if digest != REFERENCE_SHA256:
        raise ValueError(
            "This example requires the original 3 V / 60 mA file from the manufacturer ZIP. Check line endings and revision."
        )
    return {
        "source_sha256": digest,
        "option": "# GHZ S MA R 50",
        "ac_records": len(ac),
        "noise_records_excluded": noise,
        "max_parse_error": peak,
    }


def summary(n: Network) -> dict[str, Any]:
    values = metrics(n)
    return {
        "points": len(n.f),
        "start_hz": float(n.f[0]),
        "stop_hz": float(n.f[-1]),
        "min_k": float(values["k"].min()),
        "min_mu": float(values["mu"].min()),
        "min_mu_prime": float(values["mu_prime"].min()),
        "max_delta_abs": float(values["delta_abs"].max()),
        "conditional_bands_hz": stability_flags(n),
        "conditional_points": int((~values["stable"]).sum()),
        "min_rl_db": float(-db(n.s[:, 0, 0]).max()),
        "min_s21_db": float(db(n.s[:, 1, 0]).min()),
    }


def run(path: Path, out: Path, figures: Path, live: bool) -> int:
    if not path.is_file():
        raise FileNotFoundError(
            f"Extract {FILENAME} from the Mini-Circuits SAV-541+ archive to {path}"
        )
    net = read_s2p(path)
    audit_result = audit(path, net)
    configs = REPO / "configs"
    spec = MatchSpec(**load_yaml(configs / "commercial_sav541_n78.yaml"))
    result = optimize(net, spec)
    parts = [Part(**p) for p in result["parts"]]
    bare = net.at(spec.grid)
    final = matched(bare, parts, spec.center)
    wide = matched(net, parts, spec.center)
    out.mkdir(exist_ok=True, parents=True)
    values = metrics(net)
    np.savetxt(
        out / "device_stability.csv",
        np.column_stack(
            [
                net.f,
                values["k"],
                values["mu"],
                values["mu_prime"],
                values["delta_abs"],
                values["stable"],
            ]
        ),
        header="frequency_hz,K,mu,mu_prime,delta_abs,unconditionally_stable",
        comments="",
        delimiter=",",
        fmt="%.15g",
    )
    results: dict[str, Any] = {
        "input": audit_result,
        "config": spec.model_dump(),
        "design": result,
        "device_native": summary(net),
        "matched_native": summary(wide),
        "device_n78": summary(bare),
        "matched_n78": summary(final),
        "verification": {},
    }
    if spec.series_r_ohm is not None:
        results["same_ladder_without_r"] = summary(matched(bare, parts[:-1], spec.center))
    plots.stability_sweep(
        net,
        bare,
        final,
        figures / "sav541_stability.png",
        "SAV-541+    /    Stability at 3 V, 60 mA",
    )
    plots.matching(
        bare,
        final,
        spec.min_rl_db,
        figures / "sav541_n78_matching.png",
        title="SAV-541+    /    n78 input matching at 3 V, 60 mA",
        dpi=300,
    )
    target = out / "results.json"

    def persist() -> None:
        target.write_text(json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    persist()
    sys.stderr.write(f"{target.resolve()}\n{result['bom']}\nYield {result['yield_pct']:.1f}%\n")
    if not live:
        return 0
    settings = load_yaml(configs / "aedt_2025r2.yaml")
    success = True
    for label, grid, title in [
        ("native", net, "Native grid, 0.1–18 GHz"),
        ("n78", bare, "n78, 3.3–3.8 GHz"),
    ]:
        settings.update(
            start_ghz=float(grid.f[0] / 1e9),
            stop_ghz=float(grid.f[-1] / 1e9),
            points=len(grid.f),
            max_complex_error=1e-6,
        )
        job = AedtSpec(**settings)
        r = verify(
            net,
            parts,
            spec.center,
            job,
            out / label,
            native_s2p=path if label == "native" else None,
        )
        if "directory" in r:
            folder = Path(r["directory"])
            r["directory"] = folder.relative_to(out.resolve()).as_posix()
        results["verification"][label] = r
        persist()
        sys.stderr.write(f"{label} {json.dumps(r)}\n")
        if r["status"] in ("verified", "mismatch"):
            directory = out / r["directory"]
            plots.comparison(
                read_s2p(directory / "python.s2p"),
                read_s2p(directory / "nexxim.s2p"),
                figures / f"sav541_nexxim_{label}.png",
                title=f"SAV-541+    /    Python vs Nexxim    /    {title}",
                dpi=300,
            )
        success = success and r["status"] == "verified"
        if r["status"] == "unavailable":
            break
    return 0 if success else 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--s2p", type=Path, default=REPO / "data" / "commercial" / FILENAME)
    parser.add_argument("--output", type=Path, default=Path("runs/sav541"))
    parser.add_argument(
        "--figures", type=Path, help="Destination for PNGs only. Defaults to OUTPUT/images."
    )
    parser.add_argument("--aedt", action="store_true", help="Run two independent AEDT projects")
    args = parser.parse_args()
    configure_logging()
    try:
        with isolated_console():
            return run(args.s2p, args.output, args.figures or args.output / "images", args.aedt)
    except (OSError, ValueError, RuntimeError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
