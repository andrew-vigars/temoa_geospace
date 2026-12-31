"""Regenerate the study figure from the controlled Bronze CSVs."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from geocanoe.costs.pipelines.prepared import current_dir
from geocanoe.paths import find_project_root
from .engineering import default_config_path


def plot(folder: Path, output: Path):
    designs = pd.read_csv(folder / "designs.csv")
    fits = pd.read_csv(folder / "power_fits.csv")
    comparison = pd.read_csv(folder / "comparison_cad2020_per_km.csv")
    green = pd.read_csv(folder / "greenfield_components.csv")
    navy, teal, orange, purple = "#183854", "#00837d", "#c45723", "#80558c"
    colors = [navy, teal, orange, purple]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8.2))
    fig.subplots_adjust(
        left=0.09, right=0.965, bottom=0.105, top=0.84, wspace=0.28, hspace=0.56
    )
    fig.text(
        0.05,
        0.938,
        "CO₂ pipeline sizing and cost sensitivity",
        fontsize=21,
        weight="bold",
        color=navy,
    )
    fig.text(
        0.05,
        0.893,
        "Midwest construction regressions   /   12 °C   /   Flat terrain   /   Real 2020 CAD   /   Greenfield",
        fontsize=11,
        color=navy,
    )
    a, b, c, d = axes.flat
    for ax, title in zip(
        axes.flat,
        [
            "A   Capacity at the pressure limit",
            "B   Pressure sensitivity at 100 km",
            "C   Error from using one reference length",
            "D   Construction costs at 250 km",
        ],
    ):
        ax.set_title(title, loc="left", pad=13, weight="bold", color=navy)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.grid(axis="y", color="#dce4e9")
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=5, colors=navy)
    for km, color in zip([30, 100, 250, 500], colors):
        group = green.query("case=='B' and length_km==@km")
        a.plot(
            group.capacity_t_co2_per_year / 1e6,
            group.capex_cad2020_per_km / 1000,
            "o-",
            ms=4,
            color=color,
            label=f"{km} km",
        )
    a.set(
        xlabel="Design capacity (Mt CO₂/year) at 13.79 → 10.3 MPa",
        ylabel="Thousand CAD/km",
        xlim=(0, 50),
    )
    a.legend(frameon=False, ncol=2, fontsize=9, loc="lower right")
    subset = fits.query("length_km==100")
    bars = b.bar(
        subset.case,
        subset.max_mt_year,
        color=[teal if x == "B" else navy for x in subset.case],
    )
    b.bar_label(bars, fmt="%.1f", padding=3)
    b.set_xticks(
        range(len(subset)),
        [f"{r.inlet_mpa:g}\n{r.minimum_outlet_mpa:g}" for r in subset.itertuples()],
    )
    b.set(
        xlabel="Inlet (top) and minimum outlet (bottom), MPa",
        ylabel="NPS 30 capacity (Mt CO₂/year)",
        ylim=(0, 41),
    )
    errors = designs.filter(like="ref_").abs()
    x = np.arange(len(errors.columns))
    c.bar(x - 0.18, errors.mean(), 0.36, label="Mean", color=teal)
    c.bar(x + 0.18, errors.max(), 0.36, label="Maximum", color=navy)
    c.set_xticks(x, [name.split("_")[1][:-2] for name in errors])
    c.set(
        xlabel="Reference length (km)", ylabel="Absolute CAPEX error (%)", ylim=(0, 33)
    )
    c.legend(frameon=False, ncol=2, fontsize=9)
    subset = comparison.query("size_in==16").iloc[[0, 2, 1]]
    left = np.zeros(3)
    for name, label, color in zip(
        [
            "material",
            "construction_labor",
            "row",
            "miscellaneous",
            "indirect_addition",
            "compressor",
        ],
        ["Material", "Labour", "ROW", "Misc.", "Indirect", "Compressor"],
        colors + ["#8194a6", "#dba53c"],
    ):
        values = subset[name].to_numpy() / 1e6
        d.barh(range(3), values, left=left, label=label, color=color, height=0.6)
        left += values
    d.set_yticks(range(3), ["CO₂", "H₂", "H₂ Excel"])
    d.set(xlabel="Million CAD/km at size label 16 in", xlim=(0, 2.6), ylim=(3.1, -0.6))
    d.legend(loc="lower left", frameon=False, ncol=3, fontsize=8, columnspacing=1.2)
    fig.text(
        0.05,
        0.022,
        "CO₂ uses nominal size and excludes compression. H₂ uses internal diameter. Only H₂ Excel uses workbook conversion factors.",
        fontsize=9,
        color=navy,
    )
    fig.savefig(output, dpi=155)
    plt.close(fig)


if __name__ == "__main__":
    plot(
        current_dir(default_config_path(), "co2"),
        find_project_root() / "docs/co2-pipeline-study.png",
    )
