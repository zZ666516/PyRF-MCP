"""Headless, deterministic engineering figures from solved data."""

from pathlib import Path
from typing import Any

import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Circle
from matplotlib.ticker import MaxNLocator

from pyrf_mcp.core.touchstone import Network, db
from pyrf_mcp.rf_engine.phased_array import ArraySpec, cut_matrix, weights
from pyrf_mcp.rf_engine.stability import metrics, point

INK = "#132D46"
BLUE = "#1853AD"
TEAL = "#008579"
RED = "#C34C24"
GRID = "#D9E3EB"
MUTED = "#537087"


def canvas(title: str, subtitle: str, n: int = 2, height: float = 4.9) -> tuple[Figure, list[Axes]]:
    fig = Figure(figsize=(11, height), facecolor="white")
    fig.text(0.063, 0.912, title, fontsize=17, color=INK, weight="bold")
    fig.text(0.064, 0.851, subtitle, fontsize=10, color=MUTED)
    axes = list(fig.subplots(1, n, squeeze=False)[0])
    fig.subplots_adjust(left=0.084, right=0.965, top=0.745, bottom=0.16, wspace=0.28)
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        for name in ("bottom", "left"):
            ax.spines[name].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=9, length=0, pad=6)
        ax.grid(color=GRID, lw=0.65)
        ax.set_axisbelow(True)
        ax.xaxis.set_major_locator(MaxNLocator(6))
    return fig, axes


def labels(ax: Axes, name: str, xlabel: str = "Frequency (GHz)") -> None:
    ax.set_title(name, loc="left", color=INK, fontsize=11, weight="bold", pad=10)
    ax.set_xlabel(xlabel, color=MUTED, fontsize=9, labelpad=7)


def legend(ax: Axes, loc: str = "best") -> None:
    ax.legend(
        loc=loc,
        frameon=True,
        facecolor="white",
        edgecolor="none",
        framealpha=0.92,
        fontsize=8.6,
        labelcolor=INK,
        handlelength=2.4,
    )


def save(fig: Figure, path: Path, dpi: int = 185) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, facecolor="white", bbox_inches="tight", pad_inches=0.22)
    fig.clear()


def matching(
    before: Network,
    after: Network,
    threshold: float,
    path: Path,
    *,
    title: str = "Input match and forward gain",
    dpi: int = 185,
) -> None:
    fig, axes = canvas(
        title,
        f"{before.z0:g} Ω reference   /   Matched output   /   Worst return loss   {float(-db(before.s[:, 0, 0]).max()):.2f} → {float(-db(after.s[:, 0, 0]).max()):.2f} dB",
    )
    for i, ax in enumerate(axes):
        labels(ax, ["Input reflection   $S_{11}$ (dB)", "Forward gain   $S_{21}$ (dB)"][i])
        for data, name, color in [(before, "Bare device", MUTED), (after, "Finite Q", TEAL)]:
            ax.plot(data.f / 1e9, db(data.s[:, i, 0]), label=name, color=color, lw=2)
        if not i:
            ax.axhline(-threshold, color=RED, ls="--", lw=1.2, label="Target")
        legend(ax)
    save(fig, path, dpi)


def comparison(
    expected: Network, actual: Network, path: Path, *, title: str | None = None, dpi: int = 185
) -> None:
    fig, (ax, right) = canvas(
        title
        or (
            "Python and Nexxim agree to the plotted resolution"
            if abs(expected.s - actual.s).max() < 1e-5
            else "Python and Nexxim cross-validation"
        ),
        f"AEDT Circuit   /   {len(expected.f)} samples   /   Peak complex difference   {abs(expected.s - actual.s).max():.3e}",
    )
    f = expected.f / 1e9
    labels(ax, "Magnitude (dB)")
    labels(right, "Absolute complex difference")
    for i, color in enumerate((TEAL, BLUE)):
        tag = f"S{i + 1}1"
        ax.plot(f, db(expected.s[:, i, 0]), color=color, lw=2, label=f"Python {tag}")
        ax.plot(
            f,
            db(actual.s[:, i, 0]),
            "o",
            color=color,
            mfc="white",
            ms=4,
            markevery=max(1, len(f) // 14),
            label=f"Nexxim {tag}",
        )
    for (i, j), color in zip(
        ((0, 0), (1, 0), (0, 1), (1, 1)), (TEAL, BLUE, RED, MUTED), strict=True
    ):
        right.semilogy(
            f,
            np.maximum(abs(expected.s[:, i, j] - actual.s[:, i, j]), 1e-16),
            color=color,
            lw=1.35,
            label=f"S{i + 1}{j + 1}",
        )
    legend(ax)
    legend(right)
    save(fig, path, dpi)


def stability_sweep(net: Network, bare: Network, final: Network, path: Path, title: str) -> None:
    """Contrast native samples with the loaded design at its actual operating band."""
    fig, (wide, band) = canvas(
        title,
        f"{len(net.f)} device samples   /   Highlighted design band   /   Unity is the stability boundary for K and μ",
    )
    labels(wide, "Device stability factors")
    labels(band, "Stability in the design band")
    f = net.f / 1e9
    g = bare.f / 1e9
    native = metrics(net)
    wide.axvspan(g[0], g[-1], color=TEAL, alpha=0.15)
    for name, tag, color in [
        ("k", "K", BLUE),
        ("mu", "μ", TEAL),
        ("mu_prime", "μ′", RED),
        ("delta_abs", "|Δ|", MUTED),
    ]:
        wide.plot(f, native[name], label=tag, color=color, lw=1.5)
    for ax in (wide, band):
        ax.axhline(1, color=INK, ls=":", lw=1)
    for name, tag, color in [("k", "K", BLUE), ("mu", "μ", TEAL)]:
        band.plot(g, metrics(bare)[name], label=f"{tag}   Device", color=color, ls="--", lw=1.6)
        band.plot(g, metrics(final)[name], label=f"{tag}   Matched", color=color, lw=2)
    wide.set_xlim(f[0], f[-1])
    band.set_xlim(g[0], g[-1])
    wide.set_ylim(bottom=0)
    for ax in (wide, band):
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, 1.01),
            ncol=4,
            fontsize=7.8,
            handlelength=1.6,
            columnspacing=1,
            frameon=False,
        )
        low, high = ax.get_ylim()
        ax.set_ylim(low, high + (high - low) * 0.18)
    save(fig, path, 300)


def smith(net: Network, hz: float, path: Path) -> None:
    values = metrics(net)
    target = float(db(net.at(hz).s[0, 1, 0])) + 1
    data = point(net, hz, target)
    fig, (ax, right) = canvas(
        "Stability across the device band",
        f"Smith chart at {hz / 1e9:.3g} GHz   /   Normalized to {net.z0:g} Ω   /   Shading marks samples outside the unconditional region",
        height=5.35,
    )
    ax.set_axis_off()
    ax.set_aspect("equal")
    ax.set(xlim=(-1.05, 1.05), ylim=(-1.05, 1.05))
    disk = Circle((0, 0), 1, ec=MUTED, fc="white", lw=1.1)
    ax.add_patch(disk)
    for r in (0.2, 0.5, 1, 2, 5):
        ax.add_patch(Circle((r / (1 + r), 0), 1 / (1 + r), ec=GRID, fill=False, lw=0.7))
        for sign in (-1, 1):
            patch = Circle((1, sign / r), 1 / r, ec=GRID, fill=False, lw=0.7)
            ax.add_patch(patch)
            patch.set_clip_path(disk)
    ax.plot([-1, 1], [0, 0], color=GRID, lw=0.8)
    for key, color, label in [
        ("source", RED, "Source"),
        ("load", BLUE, "Load"),
        ("gain_circle", TEAL, f"$G_P$ {target:.1f} dB"),
    ]:
        item = data[key]
        if item["type"] == "circle":
            patch = Circle(
                item["center"], item["radius"], ec=color, fill=False, lw=1.9, label=label
            )
            ax.add_patch(patch)
            patch.set_clip_path(disk)
    ax.plot(0, 0, "o", ms=4, color=INK)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.01),
        ncol=3,
        fontsize=8,
        frameon=False,
        handlelength=1,
    )
    labels(right, "Stability factors")
    for name, color, label in (
        ("k", BLUE, "K"),
        ("mu", TEAL, "μ"),
        ("mu_prime", RED, "μ′"),
        ("delta_abs", MUTED, "|Δ|"),
    ):
        right.plot(net.f / 1e9, values[name], label=label, c=color, lw=1.7)
    right.axhline(1, color=INK, lw=0.9, ls="--")
    right.fill_between(
        net.f / 1e9,
        0,
        1,
        where=~values["stable"],
        transform=right.get_xaxis_transform(),
        color=RED,
        alpha=0.08,
    )
    legend(right, "lower right")
    save(fig, path)


def waterfall(result: dict[str, Any], path: Path) -> None:
    rows = result["stages"]
    fig, (ax, right) = canvas(
        f"Receiver budget at {result['frequency_ghz']:g} GHz",
        f"Gain   {result['gain_db']:.1f} dB     /     NF   {result['nf_db']:.2f} dB     /     IIP3   {result['iip3_dbm']:.2f} dBm     /     MDS   {result['mds_dbm']:.2f} dBm",
    )
    x = np.arange(len(rows))
    names = [r["name"] for r in rows]
    labels(ax, "Cumulative gain (dB)", "Signal path")
    labels(right, "Contribution to cascade (%)", "Signal path")
    for i, row in enumerate(rows):
        g = row["gain_db"]
        top = row["cumulative_gain_db"]
        ax.bar(i, g, bottom=top - g, width=0.7, color=TEAL if g >= 0 else RED)
        ax.text(i, max(top, top - g) + 0.75, f"{g:+g}", ha="center", fontsize=9, color=INK)
        if i < len(rows) - 1:
            ax.plot([i + 0.35, i + 0.65], [top, top], lw=1, c=MUTED)
    ax.margins(y=0.16)
    right.bar(x - 0.18, [r["added_noise_pct"] for r in rows], 0.36, color=TEAL, label="Added noise")
    right.bar(x + 0.18, [r["im3_pct"] for r in rows], 0.36, color=BLUE, label="Inverse IIP3")
    for a in (ax, right):
        a.set_xticks(x, names)
        a.grid(axis="x", visible=False)
    legend(right)
    save(fig, path)


def pattern(spec: ArraySpec, result: dict[str, Any], path: Path) -> None:
    fig, (ax, right) = canvas(
        f"{spec.frequency_ghz:g} GHz array   /   {spec.nx} × {spec.ny} elements",
        f"{spec.taper.title()} taper   /   Scan {spec.scan_deg:g}°   /   {spec.phase_bits or 'Continuous'} phase bits   /   95th percentile pointing error   {result['p95_pointing_error_deg']:.2f}°",
    )
    theta = np.linspace(-90, 90, 1801)
    basis = cut_matrix(spec, theta)
    labels(ax, "Normalized array factor (dB)", "Scan angle (degrees)")
    labels(right, "Element phase (degrees)", "Element index")
    for ideal, name, color in ((True, "Ideal", MUTED), (False, "Commanded", BLUE)):
        w = weights(spec, ideal).ravel()
        af = abs(w @ basis)
        ax.plot(theta, db(af / af.max()), lw=1.65, c=color, label=name)
        right.plot(
            np.arange(1, len(w) + 1),
            np.angle(w, deg=True),
            ".-" if ideal else "o",
            c=color,
            label=name,
            ms=5,
            lw=1,
        )
    ax.set(xlim=(-90, 90), ylim=(-55, 3))
    ax.axvline(spec.scan_deg, ls="--", lw=1, c=RED)
    right.set_ylim(-200, 200)
    legend(right)
    legend(ax)
    save(fig, path)
