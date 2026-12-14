"""Reproducible RF study with portable relative links."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pyrf_mcp import ROOT, SAMPLE, load_yaml
from pyrf_mcp.core.smd_library import Part
from pyrf_mcp.core.touchstone import read_s2p, write_s2p
from pyrf_mcp.rf_engine import diagnostics as diag
from pyrf_mcp.rf_engine.link_budget import Receiver, budget
from pyrf_mcp.rf_engine.matching import MatchSpec, matched, optimize
from pyrf_mcp.rf_engine.phased_array import ArraySpec, simulate
from pyrf_mcp.rf_engine.stability import point

from . import plots


def study(output: Path, device: Path = SAMPLE, configs: Path = ROOT / "configs") -> dict[str, Any]:
    output.mkdir(exist_ok=True, parents=True)
    net = read_s2p(device)
    spec = MatchSpec(**load_yaml(configs / "lna_matching_opt.yaml"))
    result = optimize(net, spec)
    parts = [Part(**p) for p in result["parts"]]
    bare = net.at(spec.grid)
    final = matched(bare, parts, spec.center)
    intervals = diag.stability_flags(net)
    hz = (intervals[0]["start_hz"] + intervals[0]["stop_hz"]) / 2 if intervals else spec.center
    plots.smith(net, hz, output / "stability.png")
    plots.matching(bare, final, spec.min_rl_db, output / "matching.png")
    write_s2p(output / "matched.s2p", final, comment="Ladder cascaded with the device")
    summary: dict[str, Any] = {
        "device": net.check(),
        "center": point(net, spec.center),
        "conditional_bands": intervals,
        "matching": result,
        "matching_flags": diag.match_flags(result),
        "match_spec": spec.model_dump(),
        "receivers": {},
    }
    bands = ", ".join(f"{b['start_hz'] / 1e9:g}–{b['stop_hz'] / 1e9:g} GHz" for b in intervals)
    lines = [
        "# PyRF-MCP  /  RF design study",
        "",
        f"Input **{device.name}** · {net.z0:g} Ω · {len(net.f)} samples · {spec.start_ghz:g}–{spec.stop_ghz:g} GHz design band",
        "",
        "## Device stability",
        "",
        f"Sampled intervals requiring a termination check — **{bands or 'none'}**. Conditional stability alone does not establish oscillation.",
        "",
        "![Stability circles and factors](stability.png)",
        "",
        "## Input matching",
        "",
        f"From source to device, the {spec.series} network uses **{' → '.join(result['bom'])}**. The output is terminated in {net.z0:g} Ω.",
        "",
        "| Metric | Result |",
        "|:--|--:|",
        f"| Worst return loss before | {result['baseline_rl_db']:.2f} dB |",
        f"| Worst return loss after | {result['worst_rl_db']:.2f} dB |",
        f"| Minimum gain | {result['min_gain_db']:.2f} dB |",
        f"| Maximum gain penalty from ESR | {result['max_q_penalty_db']:.3f} dB |",
        f"| Joint yield | {result['accepted']} / {spec.trials} ({result['yield_pct']:.2f}%) |",
        f"| 95% Wilson interval for simulated yield | {result['wilson95_pct'][0]:.2f}–{result['wilson95_pct'][1]:.2f}% |",
        f"| Trials below return loss target | {result['rl_failures']} |",
        f"| Trials below gain target | {result['gain_failures']} |",
        "",
        f"Every sample must meet RL ≥ {spec.min_rl_db:g} dB and gain ≥ {spec.min_gain_db:g} dB. "
        f"Independent uniform L ±{100 * spec.tol_l:g}% and C ±{100 * spec.tol_c:g}% errors"
        + (f", R ±{100 * spec.tol_r:g}%" if spec.series_r_ohm else "")
        + f", seed {spec.seed}. Q is specified at {spec.center / 1e9:g} GHz.",
        "",
        *[f"- {flag}" for flag in diag.match_flags(result)],
        "",
        "![Before and after](matching.png)",
        "",
        "## Receiver chains",
        "",
        "Each receiver is an independent system example. The S2P model supplies no noise or intercept data. P1dB is a reciprocal-power estimate.",
        "",
    ]
    for index, (name, raw) in enumerate(load_yaml(configs / "rx_front_end_chain.yaml").items()):
        rx = Receiver(**raw)
        values = budget(rx)
        flags = diag.chain_flags(values)
        summary["receivers"][name] = {**values, "bottlenecks": flags, "inputs": rx.model_dump()}
        file = f"receiver_{index + 1}.png"
        plots.waterfall(values, output / file)
        lines.extend(
            [
                f"### {rx.frequency_ghz:g} GHz  /  {rx.bandwidth_hz / 1e6:g} MHz bandwidth",
                "",
                f"Dominant added noise **{flags['noise']}** · Dominant IM3 **{flags['im3']}** · SFDR {values['sfdr_db']:.2f} dB · Estimated input P1dB {values['ip1db_est_dbm']:.2f} dBm",
                "",
                "| Stage | Cumulative gain (dB) | NF (dB) | Added noise (%) | IM3 (%) |",
                "|:--|--:|--:|--:|--:|",
                *[
                    f"| {r['name']} | {r['cumulative_gain_db']:.2f} | {r['cumulative_nf_db']:.3f} | {r['added_noise_pct']:.2f} | {r['im3_pct']:.2f} |"
                    for r in values["stages"]
                ],
                "",
                f"![Receiver budget]({file})",
                "",
            ]
        )
    array = ArraySpec(**load_yaml(configs / "phased_array_28ghz.yaml"))
    beam = simulate(array)
    summary["array"] = {**beam, "inputs": array.model_dump(), "diagnostics": diag.array_flags(beam)}
    plots.pattern(array, beam, output / "array.png")
    lines.extend(
        [
            "## Phase quantization",
            "",
            f"Steered to {array.scan_deg:g}° with {array.taper} weighting. Cut at azimuth {array.azimuth_deg:g}°. Over {array.trials} trials the 95th percentile absolute pointing error is {beam['p95_pointing_error_deg']:.2f}°.",
            "",
            *diag.array_flags(beam),
            "",
            "![Array pattern](array.png)",
            "",
            "The array model assumes uncoupled isotropic elements. The tolerance study excludes fixture and board parasitics.",
            "",
            "[Numerical results](results.json) · [Matched two-port](matched.s2p)",
            "",
        ]
    )
    (output / "results.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8"
    )
    (output / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return summary
