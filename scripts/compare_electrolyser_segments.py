"""Rebuild the Phase 8.8 figures and print diagnostics. No model inputs are written.

Run from the project root with python scripts/compare_electrolyser_segments.py.
See docs/electrolyser-costs.md for sources, system boundaries and scope.
"""

import argparse
from pathlib import Path
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from geocanoe.costs.production.h2.engineering import (
    default_config_path,
    equipment,
    investment,
    knots,
    load_config,
)

CONFIG = load_config(default_config_path())
PRICE = CONFIG["iea"]["cases"]["base_2025"]["middle"]
SHAPES = CONFIG["reksten"]["shapes"]
REFERENCE = CONFIG["reference_mw"]


def curve(q, shape, deriv=False):
    return investment(q, PRICE, SHAPES[shape], REFERENCE, deriv=deriv)


def fit(q, shape, n, lo, hi):
    x = knots(n, lo, hi, REFERENCE)
    y = curve(x, shape)
    m = np.diff(y) / np.diff(x)
    assert y[0] == 0 and np.all(m > 0) and np.all(np.diff(m) < 0)
    assert np.isclose(np.interp(REFERENCE, x, y), REFERENCE * PRICE)
    assert np.allclose(np.cumsum(m * np.diff(x)), y[1:])
    return np.interp(q, x, y), m[np.searchsorted(x[1:-1], q, side="right")], x, y, m


def stats(q, shape, n, lo, hi):
    y = curve(q, shape)
    d = curve(q, shape, True)
    if n == 1:
        a, b = PRICE * q, PRICE
    else:
        a, b, x, v, m = fit(q, shape, n, lo, hi)
    return [
        100 * np.mean(abs(a / y - 1)),
        100 * np.max(abs(a / y - 1)),
        100 * np.mean(abs(b / d - 1)),
        100 * np.max(abs(b / d - 1)),
        1 - ((a - y) ** 2).sum() / ((y - y.mean()) ** 2).sum(),
    ]


OUT = Path(__file__).resolve().parents[1] / "docs/assets/electrolysis"
INK = "#17334b"
COLORS = {"ALK": "#007975", "PEM": "#7051ad"}
ORANGE = "#c65b18"
COUNTS = [1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16]


def style(ax):
    ax.grid(color="#e2e9ed")
    ax.tick_params(length=0, pad=5)
    ax.set_xlabel("Electrical capacity (MW)")


def reference_sizes():
    fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=True, layout="constrained")
    x = np.geomspace(1, 100, 401)
    for ax, (name, p) in zip(axes, SHAPES.items(), strict=True):
        style(ax)
        ax.set_title(name, color=COLORS[name], weight="bold")
        ax.set_xscale("log")
        ax.axhline(100, color=INK, ls="--", label="IEA linear")
        for anchor, colour in [
            (10, ORANGE),
            (REFERENCE, COLORS[name]),
            (100, "#62829c"),
        ]:
            index = investment(x, 100, p, anchor) / x
            ax.plot(x, index, color=colour, lw=2.5, label=f"{anchor:g} MW reference")
            ax.scatter(anchor, 100, color=colour, clip_on=False, zorder=3)
        ax.legend(frameon=False)
    axes[0].set_ylabel("Installed cost per kW (IEA = 100)")
    fig.suptitle("How the reference size changes installed costs", weight="bold")
    fig.savefig(OUT / "reference-size.png", dpi=155)
    plt.close(fig)


def records():
    import pandas as pd
    from geocanoe.costs.pipelines.prepared import verify

    source = default_config_path()
    folder = source.parent / "reviews" / source.stem / "supplement"
    meta = verify(folder, source)
    if (
        meta["supplement_sha256"] != CONFIG["reksten"]["supplement_sha256"]
        or "observations.csv" not in meta["files"]
    ):
        raise ValueError("Rebuild the Reksten audit with --supplement")
    df = pd.read_csv(folder / "observations.csv")
    fig, axes = plt.subplots(1, 2, figsize=(13, 5), sharey=True, layout="constrained")
    for ax, (name, p) in zip(axes, SHAPES.items(), strict=True):
        style(ax)
        ax.set_title(name, color=COLORS[name], weight="bold")
        ax.set_xscale("log")
        ax.set_yscale("log")
        data = df[df.complete_cost & (df.Type == name)]
        for kind, marker, colour in [
            ("Quote", "o", COLORS[name]),
            ("Estimate", "^", ORANGE),
        ]:
            rows = data[data["Estimate type"] == kind]
            ax.scatter(
                rows["Size [kW]"] / 1000,
                rows["$2020"],
                marker=marker,
                color=colour,
                alpha=0.75,
                label=f"{kind} ({len(rows)})",
            )
        kw = np.geomspace(data["Size [kW]"].min(), data["Size [kW]"].max(), 401)
        ax.plot(
            kw / 1000, equipment(kw, 2020, p), color=INK, label="Reksten 2020 curve"
        )
        ax.legend(frameon=False)
    axes[0].set_ylabel("Equipment cost (2020 USD/kW)")
    fig.suptitle("Reksten supplemental records across estimation years", weight="bold")
    fig.savefig(OUT / "reksten-records.png", dpi=155)
    plt.close(fig)


def compare():
    f, ax = plt.subplots(2, 2, figsize=(13, 8.5), sharey="row")
    f.subplots_adjust(
        left=0.105, right=0.975, bottom=0.135, top=0.84, wspace=0.11, hspace=0.46
    )
    f.text(
        0.04,
        0.935,
        "Total investment and the cost of the next kW",
        weight="bold",
        fontsize=20,
    )
    f.text(
        0.04,
        0.89,
        f"One H₂ technology   /   IEA middle case of USD {PRICE:,} per kW   /   Common reference at {REFERENCE} MW",
        fontsize=12,
    )
    for j, t in enumerate(SHAPES):
        a, b = ax[:, j]
        for panel in (a, b):
            style(panel)
            panel.axvline(REFERENCE, color="#889aaa", ls=":", lw=1.4)
        a.set_title(t + " shape", loc="left", color=COLORS[t], weight="bold")
        x = np.linspace(0, 100, 2001)
        a.plot(x, x * PRICE / 1000, ls="--", c=INK, label="IEA linear")
        a.plot(x, curve(x, t) / 1000, c=COLORS[t], lw=3, label="Smooth total")
        _, _, kn, v, _ = fit(x, t, 7, 1, 100)
        a.plot(
            kn, v / 1000, "o-", lw=1.3, ms=5, mfc="white", c=ORANGE, label="7 segments"
        )
        a.set(xlim=(-1, 101), ylim=(-6, 230))
        a.legend(frameon=False, loc="upper left", fontsize=10)
        q = np.geomspace(1, 100, 2001)
        b.set_xscale("log")
        b.axhline(PRICE, ls="--", c=INK, label="IEA linear")
        b.plot(q, curve(q, t, True), color=COLORS[t], lw=2.6, label="Smooth marginal")
        for n, c in [(4, "#8da1b3"), (7, ORANGE)]:
            _, _, kn, _, m = fit(q, t, n, 1, 100)
            b.stairs(m[1:], kn[1:], baseline=None, color=c, lw=2, label=f"{n} segments")
        b.set(ylim=(1800, 2900), xlim=(1, 100))
        b.set_xticks(
            [1, 2, 5, 10, 20, 50, 100], ["1", "2", "5", "10", "20", "50", "100"]
        )
        b.legend(frameon=False, loc="upper right", fontsize=9, ncol=2)
    ax[0, 0].set_ylabel("Total CAPEX (million USD)")
    ax[1, 0].set_ylabel("Marginal CAPEX (USD/kW)")
    f.text(
        0.04,
        0.035,
        "Top panels use linear axes. Lower panels use log capacity and show slopes above 1 MW. The first segment runs from zero to 1 MW.",
        fontsize=10,
    )
    f.savefig(OUT / "electrolyser-investment.png", dpi=155)
    plt.close(f)


def errors():
    f, axes = plt.subplots(1, 2, figsize=(13, 5.8), sharey=True)
    f.subplots_adjust(left=0.085, right=0.97, bottom=0.22, top=0.74, wspace=0.1)
    f.text(
        0.04,
        0.91,
        "How many segments capture the size effect?",
        weight="bold",
        fontsize=19,
    )
    f.text(
        0.04,
        0.85,
        "Maximum absolute percentage error against each smooth curve   /   Log error axis   /   Lower is better",
        fontsize=12,
    )
    for panel, (lo, hi) in zip(axes, [(1, 100), (0.25, 1000)]):
        q = np.geomspace(lo, hi, 50001)
        style(panel)
        panel.set_title(
            f"{lo}–{hi:,} MW"
            + (
                "   ·   extrapolation stress test"
                if hi > 100
                else "   ·   primary comparison"
            ),
            loc="left",
            weight="bold",
        )
        panel.set_xlabel("Number of segments including the origin interval")
        panel.set_yscale("log")
        panel.set_yticks(
            [0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50],
            ["0.1", "0.25", "0.5", "1", "2", "5", "10", "20", "50"],
        )
        panel.set_xticks(COUNTS[1:])
        for t in SHAPES:
            data = np.array([stats(q, t, n, lo, hi) for n in COUNTS])
            print(
                lo, hi, t, "segments, mean/max total %, mean/max marginal %, total R²"
            )
            for n, row in zip(COUNTS, data):
                print(n, *np.round(row, 7))
            for col, fmt, label in [(1, "o-", "total"), (3, "^--", "slope")]:
                panel.plot(
                    COUNTS[1:],
                    data[1:, col],
                    fmt,
                    c=COLORS[t],
                    label=f"{t} {label}",
                    lw=2,
                    ms=5,
                )
    axes[0].set_ylabel("Maximum error (%)")
    axes[1].legend(loc="upper right", fontsize=9, ncol=2, frameon=False)
    f.text(
        0.04,
        0.04,
        f"The {REFERENCE} MW anchor is fixed. Extra segments can improve one side of the anchor while leaving the largest error on the other side unchanged.",
        fontsize=10,
    )
    f.savefig(OUT / "electrolyser-segments.png", dpi=155)
    plt.close(f)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    plt.rcParams.update(
        {
            "font.size": 11,
            "text.color": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "axes.axisbelow": True,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.spines.bottom": False,
        }
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--records", action="store_true", help="Plot audited supplement records"
    )
    if parser.parse_args().records:
        records()
    reference_sizes()
    compare()
    errors()
    for name in SHAPES:
        print(
            name,
            "7 segments, USD/kW",
            fit(np.array([REFERENCE]), name, 7, 1, 100)[-1].round(2),
        )
