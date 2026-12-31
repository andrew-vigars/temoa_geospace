"""Gold pipeline cost choices from verified Silver observations, before stacking."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from geocanoe.costs.pipelines.h2.cost_models import fit_power_cost_model


@dataclass
class PipelineCurves:
    capex: dict[str, pd.DataFrame]
    no_row: dict[str, pd.DataFrame]
    h2_fixed: pd.DataFrame | None
    h2_linear_rate: float
    linear_capex: bool


def proportional(x, y):
    """Least squares with zero intercept, matching ordinary TEMOA costs."""
    return float(x @ y / (x @ x))


def template(tech, x, y, segments, *, fixed=False):
    """Include the origin in the interval count. Linear mode needs no EOS."""
    if segments == 1:
        q = np.array([0.0, x[-1]])
        costs = proportional(x, y) * q
    else:
        q = np.r_[0.0, np.geomspace(x[0], x[-1], segments)]
        if fixed:
            # Least concave majorant smooths small unit-sizing slope reversals.
            hull = []
            for i in range(len(x)):
                while len(hull) >= 2:
                    a, b = hull[-2:]
                    if (y[b] - y[a]) * (x[i] - x[b]) >= (y[i] - y[b]) * (x[b] - x[a]):
                        break
                    hull.pop()
                hull.append(i)
            costs = np.r_[0.0, np.interp(q[1:], x[hull], y[hull])]
        else:
            fit = fit_power_cost_model(x, y)
            if not 0 < fit["exponent"] < 1:
                raise ValueError(f"{tech} CAPEX fit is not concave")
            costs = fit["coefficient"] * q ** fit["exponent"]
    slopes = np.diff(costs) / np.diff(q)
    if (
        not np.isfinite(slopes).all()
        or (slopes <= 0).any()
        or (np.diff(slopes) > 1e-9).any()
    ):
        raise ValueError(f"Invalid {tech} pipeline cost curve")
    return pd.DataFrame(
        dict(
            tech_or_group=tech,
            segment=np.arange(segments),
            capacity_lower=q[:-1],
            capacity_upper=q[1:],
            cost_lower_per_km=costs[:-1],
            cost_upper_per_km=costs[1:],
        )
    )


def verify_input(directory: Path, fuel, relative):
    """Reject stale inputs before combining engineering and operating costs."""
    manifest = json.loads((directory / f"{fuel}_cost_models_manifest.json").read_bytes())
    source = directory / relative
    if sha256(source.read_bytes()).hexdigest() != manifest["files"].get(relative):
        raise ValueError(f"Stale Silver pipeline input: {source}")
    return source


def read_observations(directory: Path, fuel, no_row):
    name = f"{fuel}_pipeline_normalized_capacity_costs.csv"
    relative = ("variants/no_row_capex/" if no_row else "") + name
    source = verify_input(directory, fuel, relative)
    data = pd.read_csv(source)
    x = data[f"capacity_t_{fuel}_per_year"].to_numpy(float)
    y = data[("total_" if fuel == "h2" else "") + "capex_cad2020_per_km"].to_numpy(
        float
    )
    if not (
        np.isfinite(x).all()
        and np.isfinite(y).all()
        and (x > 0).all()
        and (np.diff(x) > 0).all()
        and (y > 0).all()
    ):
        raise ValueError(f"Invalid capacity-cost observations in {source}")
    return x, y, data


def load_curves(root, config, techs):
    """McCoy CAPEX for CO2. H2 provides remaining CAPEX and proxy OPEX."""
    capex, no_row = {}, {}
    fixed = None
    rate = 0.0
    linear = config.capex_form == "linear"
    segments = 1 if linear else config.capex_segments
    for fuel in ("h2", "co2"):
        members = {t for t in techs if (t == "CO2_PIPE") == (fuel == "co2")}
        if not members:
            continue
        directory = root / f"{fuel}_pipeline"
        x, y, data = read_observations(directory, fuel, False)
        source = fuel.upper() + "_PIPE"
        base = template(source, x, y, segments)
        alternate = None
        if config.row_cost_model == "no_row_curve":
            xr, yr, _ = read_observations(directory, fuel, True)
            if not np.array_equal(x, xr) or (yr > y).any():
                raise ValueError(f"Incompatible {fuel} ROW observations")
            alternate = template(source, xr, yr, segments)
        for tech in members:
            capex[tech] = base
            if alternate is not None:
                no_row[tech] = alternate
        if "H2_PIPE" in members:
            annual = data.total_fixed_opex_cad2020_per_year_per_km.to_numpy(float)
            rate = proportional(x, annual)
            if config.h2_fixed_om_form == "piecewise-linear":
                fixed = template(
                    source, x, annual, config.h2_fixed_om_segments, fixed=True
                )
    return PipelineCurves(capex, no_row, fixed, rate, linear)


def fixed_rows(links, curve, stacks, period):
    from geocanoe.schema.build import (
        canonicalize_capacity_cost_links,
        stack_pipeline_eos_template,
    )

    distance = "pipeline_fixed_opex_distance_km"
    owners = canonicalize_capacity_cost_links(links, distance)
    rows = owners.merge(stack_pipeline_eos_template(curve, stacks), how="cross")
    for bound in ("lower", "upper"):
        rows["cost_" + bound] = rows.pop("cost_" + bound + "_per_km") * rows[distance]
    return rows.drop(columns=distance).assign(
        period=period,
        units="CAD2020/year",
        notes="H2 annual design O&M per shared corridor. Excludes electricity.",
    )


def append_rows(table, rows):
    if table.empty:
        return rows.loc[:, table.columns].reset_index(drop=True)
    return pd.concat([table, rows], ignore_index=True)


def apply_forms(db, links, curves, stacks, period):
    """Replace provisional pipeline rows after legacy tables and limits are built."""
    if curves.linear_capex:
        eos = db["cost_invest_eos"]
        mask = eos.tech_or_group.isin(curves.capex)
        last = (
            eos.loc[mask]
            .sort_values("segment")
            .drop_duplicates(["region", "tech_or_group"], keep="last")
        )
        db["cost_invest_eos"] = eos.loc[~mask].copy()
        costs = (
            last[["region", "tech_or_group"]]
            .rename(columns={"tech_or_group": "tech"})
            .assign(
                vintage=period,
                cost=last.cost_upper / last.capacity_upper,
                units="CAD2020/(t/year)",
                notes="Linear pipeline CAPEX fitted through zero, once per shared corridor.",
            )
        )
        limits = last[["region", "tech_or_group"]].assign(
            period=period,
            operator="le",
            capacity=last.capacity_upper,
            units="t/year",
            notes="Pipeline design maximum times stack count.",
        )
        for key, rows in [("cost_invest", costs), ("limit_capacity", limits)]:
            db[key] = append_rows(db[key], rows)
    if "H2_PIPE" in curves.capex:
        fixed = db["cost_fixed"]
        mask = fixed.tech == "H2_PIPE"
        if curves.h2_fixed is not None:
            db["cost_fixed"] = fixed.loc[~mask].copy()
            rows = fixed_rows(links, curves.h2_fixed, stacks["H2_PIPE"], period)
            db["cost_fixed_eos"] = append_rows(db["cost_fixed_eos"], rows)
        else:
            distance = links.set_index("canoe_region").pipeline_fixed_opex_distance_km
            fixed.loc[mask, "cost"] = (
                fixed.loc[mask, "region"].map(distance) * curves.h2_linear_rate
            )
            fixed.loc[mask, "notes"] = (
                "H2 fixed O&M fitted through zero, once per shared corridor."
            )
