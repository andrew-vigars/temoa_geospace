"""Phase 9.2.2 source checks. Optional historical SQLite input is read-only."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from geocanoe.costs.production.methanol import REFERENCE, candidates, nyari_schemme_fci
from geocanoe.costs.economics import model_conversion

# Schemme (2020), Tables A-60 and A-62. Each capacity column is rounded
# independently. Use MW for checking exponents and t/h for annual capacity.
MW = np.array([50, 200, 218, 300, 441])
TPY = np.array([9.0, 36.1, 39.5, 54.2, 79.7]) * 8760
FCI = np.array([16.64, 43.40, 46.57, 60.02, 87.87])  # million EUR 2017
BREAKS = [0, 1, 3, 4]
PUBLISHED = [0.691, 0.800, 0.991]


def review():
    exponents = np.diff(np.log(FCI[BREAKS])) / np.diff(np.log(MW[BREAKS]))
    np.testing.assert_allclose(exponents, PUBLISHED, atol=0.002, rtol=0)
    middle = 43.40 * (218 / 200) ** 0.80
    np.testing.assert_allclose(middle, FCI[2], rtol=0.002)
    print("Reconstructed interval exponents:", exponents)
    print(
        "Pratschner Table A3 average, million EUR 2022:",
        np.mean([14.2, 13.8, 16.9, 22.1, 24.4]),
    )
    print("Pratschner Table 3 implied exponent:", np.log2(31.8 / 18.3))
    print("Schemme 300 MW total CAPEX in EUR 2017/kW:", 1.15 * FCI[3] * 1000 / MW[3])
    factor = model_conversion("EUR", 2017)["multiplier"]
    pratschner = candidates()[1]
    anchored = FCI[3] * (TPY / TPY[3]) ** 0.8
    print("t/year, Schemme M CAD2020, Pratschner M CAD2020, same-anchor error")
    for q, f, a in zip(TPY, FCI, anchored, strict=True):
        print(f"{q:.0f}  {f * factor:.3f}  {pratschner(q) / 1e6:.3f}  {a / f - 1:+.2%}")


def review_hybrid():
    """Compare the tentative Nyári level with Schemme's original estimates."""
    q = np.unique(np.r_[10_000, 100_000, 250_000, TPY, 1_000_000, REFERENCE])
    print("t/year, Nyári with Schemme scaling (M CAD2020), CAD per annual tonne")
    for capacity, cost in zip(q, nyari_schemme_fci(q), strict=True):
        print(f"{capacity:.0f}  {cost/1e6:.3f}  {cost/capacity:.2f}")
    source = FCI * 1e6 * model_conversion("EUR", 2017)["multiplier"]
    premium = nyari_schemme_fci(TPY) / source - 1
    print(f"Premium over Schemme FCI: {premium.min():.2%} to {premium.max():.2%}")


def historical_mix(database):
    with closing(
        sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    ) as conn:
        rows = conn.execute(
            "SELECT scenario, region, period, SUM(capacity) FROM output_net_capacity "
            "WHERE tech='METOH_PLANT' GROUP BY scenario, region, period HAVING SUM(capacity)>1e-6"
        ).fetchall()
    if len({(row[0], row[2]) for row in rows}) != 1:
        raise ValueError(
            "Expected one solved scenario and period with positive methanol capacity"
        )
    q = np.array([row[3] for row in rows])
    category = np.searchsorted(TPY[BREAKS], q, side="right")
    category[q == TPY[-1]] = 3
    for i, label in enumerate(["below", "0.691", "0.800", "0.991", "above"]):
        selected = q[category == i]
        print(label, len(selected), f"{selected.sum() / q.sum():.2%} of capacity")


def plot():
    fig, ax = plt.subplots(figsize=(9, 4.4), layout="constrained")
    ax.set_xscale("log")
    bounds = np.r_[10, TPY[BREAKS] / 1000, 1000]
    for left, right, color, label in zip(
        bounds[:-1],
        bounds[1:],
        ["#f2f2f2", "#e5eff7", "#fce5c8", "#dceee8", "#f2f2f2"],
        ["Outside study", "0.691", "0.800", "0.991", "Outside"],
        strict=True,
    ):
        ax.axvspan(left, right, color=color, lw=0)
        ax.text(
            np.sqrt(left * right), 1.55, label, ha="center", fontsize=9, weight="bold"
        )
    q = np.geomspace(TPY[0], TPY[-1], 401)
    ax.plot(
        q / 1000,
        (q / TPY[3]) ** -0.2,
        "--",
        color="#ae5006",
        lw=2,
        label="Constant 0.80, matched at 300 MW",
    )
    unit = FCI / TPY
    ax.plot(
        TPY / 1000,
        unit / unit[3],
        "o-",
        color="#134769",
        lw=2,
        label="Schemme engineering estimates",
    )
    ax.axhline(1, lw=0.7, color="#506472")
    ax.set(
        xlim=(10, 1000),
        ylim=(0.83, 1.85),
        xlabel="Annual methanol nameplate capacity (thousand t/year, log scale)",
        ylabel="Fixed capital per t/year\nrelative to the 300 MW design",
    )
    ax.set_xticks(bounds, ["10", "79", "316", "475", "698", "1,000"])
    ax.set_title(
        "Scale economies weaken as equipment is installed in parallel",
        loc="left",
        weight="bold",
    )
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left", fontsize=9)
    fig.savefig(
        Path(__file__).resolve().parents[1] / "docs/assets/methanol-scaling.png",
        dpi=170,
    )
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical", type=Path)
    args = parser.parse_args()
    review()
    review_hybrid()
    if args.historical:
        historical_mix(args.historical)
    plot()
