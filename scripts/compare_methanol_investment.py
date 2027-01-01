"""Phase 9.2.4. Compare IEA and Nyári–Schemme methanol capital, outside Gold."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from geocanoe.costs.production.methanol import (
    DEFAULT_HYBRID_SEGMENTS,
    SCHEMME_BREAKS,
    SCHEMME_EXPONENTS,
    hybrid_segments,
    iea_methanol_rate,
    nyari_schemme_fci,
    nyari_variable_rates,
    synthesis_fixed_costs,
)

CASES = {DEFAULT_HYBRID_SEGMENTS: "#125473", 7: "#b35318", 9: "#7852a1"}


def historical_check(path):
    """Reprice the same capacities without treating their locations as optimal."""
    with closing(
        sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as conn:
        rows = conn.execute(
            "SELECT scenario, period, region, SUM(capacity) FROM output_net_capacity "
            "WHERE tech='METOH_PLANT' GROUP BY scenario, period, region HAVING SUM(capacity)>1e-6"
        ).fetchall()
    if len({row[:2] for row in rows}) != 1:
        raise ValueError(
            "Expected one scenario and period with positive methanol capacity"
        )
    q = np.array([row[-1] for row in rows])
    exact = nyari_schemme_fci(q)
    linear = iea_methanol_rate() * q
    print(f"{len(q)} sites, IEA {linear.sum():,.0f}, hybrid {exact.sum():,.0f} CAD2020")
    for count in CASES:
        x, y, _ = hybrid_segments(count)
        if q.max() > x[-1]:
            raise ValueError("Plant above the comparison domain")
        estimate = np.interp(q, x, y)
        print(
            f"{count} segments: {estimate.sum():,.0f} CAD2020, "
            f"underestimate {1 - estimate.sum() / exact.sum():.3%}, "
            f"{np.count_nonzero((estimate > linear) != (exact > linear))} site rankings changed"
        )


def main():
    rate = iea_methanol_rate()
    first = SCHEMME_BREAKS[0]
    crossover = first * (nyari_schemme_fci(first) / (rate * first)) ** (
        1 / (1 - SCHEMME_EXPONENTS[0])
    )
    assert 10_000 < crossover < first
    print(f"IEA {rate:.4f} CAD2020/(t/year), crossover {crossover:,.1f} t/year")
    q = np.geomspace(10_000, 1_000_000, 100_001)
    exact = nyari_schemme_fci(q)
    print("Segments, peak shortfall (%), maximum shortfall (CAD), crossover (t/year)")
    fig, (cost, error) = plt.subplots(1, 2, figsize=(11, 4.5), layout="constrained")
    cost.plot(q / 1000, exact / q, color="#125473", lw=2.4, label="Nyári–Schemme")
    cost.axhline(rate, color="#b35318", ls="--", lw=2, label="IEA linear")
    cost.scatter(crossover / 1000, rate, color="#202836", zorder=4)
    cost.annotate(
        "309,000 t/year",
        (crossover / 1000, rate),
        (94, 372),
        arrowprops=dict(arrowstyle="->", color="#202836"),
    )
    for n in range(4, 11):
        x, y, peak = hybrid_segments(n)
        gap = exact - np.interp(q, x, y)
        i = np.flatnonzero(y < rate * x)[0]
        slope = (y[i] - y[i - 1]) / (x[i] - x[i - 1])
        crossing = (y[i] - slope * x[i]) / (rate - slope)
        print(f"{n}: {peak:.3%}  {gap.max():,.0f}  {crossing:,.0f}")
        if n in CASES:
            error.plot(
                q / 1000,
                100 * gap / exact,
                color=CASES[n],
                lw=2,
                label=f"{n} segments",
            )
        if n == DEFAULT_HYBRID_SEGMENTS:
            cost.scatter(x[1:] / 1000, y[1:] / x[1:], s=23, color="#125473")
    cost.set_title("Investment per unit of capacity", loc="left", weight="bold")
    cost.set_ylabel("CAD 2020 per t/year")
    error.set_title("Hybrid investment underestimate", loc="left", weight="bold")
    error.set_ylabel("Share of continuous fixed capital (%)")
    error.set_ylim(0, 9)
    for ax in (cost, error):
        ax.set_xscale("log")
        ax.set_xticks(
            [10, 25, 50, 100, 250, 500, 1000],
            ["10", "25", "50", "100", "250", "500", "1,000"],
        )
        ax.set_xlabel("Methanol capacity (thousand t/year)")
        ax.grid(axis="y", color="#dce4eb")
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(frameon=False, loc="upper right", ncol=3 if ax is error else 1)
    fig.savefig(
        Path(__file__).resolve().parents[1] / "docs/assets/methanol-hybrid.png", dpi=170
    )
    plt.close(fig)
    print(
        "Default endpoints (t/year, investment CAD2020, hybrid and IEA fixed CAD2020/year)"
    )
    x, y, _ = hybrid_segments()
    fixed = synthesis_fixed_costs(x)
    for row in zip(x, y, fixed["hybrid"], fixed["iea"], strict=True):
        print("  ".join(f"{value:,.4f}" for value in row))
    print("Residual variable CAD2020/t", nyari_variable_rates())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path)
    args = parser.parse_args()
    main()
    if args.historical:
        historical_check(args.historical)
