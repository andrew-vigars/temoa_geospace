"""Reproduce Phase 9.2.1 engineering comparisons without updating model inputs."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from geocanoe.costs.production.methanol import candidates, v4_schedule, REFERENCE


def main():
    print("V4 reference (EUR 2018):", v4_schedule(REFERENCE))
    fig, (cost, error) = plt.subplots(1, 2, figsize=(11, 4.6), layout="constrained")
    for curve, color in zip(candidates(), ["#125473", "#ad511c"], strict=True):
        x, y = curve.segments(7)
        q = np.geomspace(x[1], x[-1], 2001)
        print(curve.name, "capacity (t/yr), total FCI (CAD2020)")
        for quantity, value in zip(x, y, strict=True):
            print(f"{quantity:12.3f} {value:16.2f}")
        for n in range(4, 11):
            print(
                n,
                "segments, peak shortfall",
                f"{curve.max_error(curve.segments(n)[0]):.3%}",
            )
        cost.plot(q / 1000, curve(q) / q, color=color, lw=2, label=curve.name)
        cost.scatter(x[1:] / 1000, y[1:] / x[1:], color=color, s=25)
        error.plot(
            q / 1000, 100 * (1 - np.interp(q, x, y) / curve(q)), color=color, lw=2
        )
    for ax in (cost, error):
        ax.set_xscale("log")
        ax.set_xticks(
            [10, 25, 50, 100, 250, 500, 1000],
            ["10", "25", "50", "100", "250", "500", "1,000"],
        )
        ax.set_xlabel("Methanol capacity (thousand t/year)")
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", color="#dce4eb")
        ax.spines[["top", "right"]].set_visible(False)
    cost.set_title("Fixed capital per unit of capacity", loc="left", weight="bold")
    cost.set_ylabel("CAD 2020 per t/year")
    cost.legend(frameon=False)
    error.set_title("Seven-segment approximation", loc="left", weight="bold")
    error.set_ylabel("Underestimate of total fixed capital (%)")
    error.set_ylim(0, 2)
    path = Path(__file__).resolve().parents[1] / "docs/assets/methanol-investment.png"
    fig.savefig(path, dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    main()
