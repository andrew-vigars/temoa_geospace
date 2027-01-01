"""Prepare standalone Bronze experiments. No Silver or Gold build dependencies."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from geocanoe.costs.economics import model_conversion
from geocanoe.costs.pipelines import prepared
from geocanoe.costs.pipelines.h2 import engineering as h2
from .engineering import (
    SECONDS,
    Segment,
    calculate_costs,
    default_config_path,
    load_config,
)


def design(cfg, table, flow_mt):
    """Size at design flow. Do not extrapolate beyond the largest available size."""
    r = table.iloc[0]
    args = cfg["pipeline"], r.length_km, r.inlet_mpa
    flow = flow_mt * 1e9 / SECONDS
    required = Segment.create(*args, r.minimum_outlet_mpa).solve(flow_kg_s=flow)
    candidates = table[table.inner_diameter_m >= required - 1e-10]
    result = dict(
        flow_mt_year=flow_mt, required_id_m=required, feasible=not candidates.empty
    )
    if candidates.empty:
        return result
    chosen = candidates.iloc[0]
    # Recalculate properties as outlet pressure changes after rounding up.
    low, high = r.minimum_outlet_mpa, r.inlet_mpa
    for _ in range(36):
        mid = (low + high) / 2
        trial = Segment.create(*args, mid)
        if trial.solve(diameter_m=chosen.inner_diameter_m) > flow:
            low = mid
        else:
            high = mid
    rep = cfg["reproduction"]
    annual = flow_mt * 1e6 * rep["capacity_factor"]
    levelized = (
        chosen.capex_usd2004 * rep["capital_recovery_factor"]
        + chosen.fixed_om_usd2004_per_year
    ) / annual
    return dict(
        result,
        nps=int(chosen.nps),
        actual_outlet_mpa=low,
        capex_cad2020_per_km=chosen.capex_cad2020_per_km,
        levelized_usd2004_per_t=levelized,
        levelized_cad2020_per_t=levelized
        * chosen.capex_cad2020_per_km
        * r.length_km
        / chosen.capex_usd2004,
    )


def reproduction(cfg):
    rep = cfg["reproduction"]
    table = calculate_costs(
        cfg, rep["length_km"], rep["inlet_mpa"], rep["minimum_outlet_mpa"]
    )
    result = design(cfg, table, rep["flow_mt_year"])
    chosen = table[table.nps == result["nps"]].iloc[0]
    factor = rep["capital_recovery_factor"] / (
        rep["flow_mt_year"] * 1e6 * rep["capacity_factor"]
    )
    components = {
        name: chosen[name + "_usd2004"] * factor for name in cfg["coefficients"]
    }
    components["om"] = (
        chosen.fixed_om_usd2004_per_year * factor / rep["capital_recovery_factor"]
    )
    return {
        **result,
        "selected_id_m": chosen.inner_diameter_m,
        "components_usd2004_per_t": components,
    }


def figure3(cfg):
    """Maximum length at each size, compared with approximate plot readings (km)."""
    observed = {
        1: {6: 29, 8: 110},
        2: {8: 28, 10: 87},
        5: {10: 15, 12: 35, 14: 55, 16: 111},
        10: {14: 14, 16: 28, 18: 52, 20: 89, 22: 143},
    }
    table = calculate_costs(cfg, 100, 13.8, 10.3).set_index("nps")
    segment = Segment.create(cfg["pipeline"], 100, 13.8, 10.3)
    if cfg["pipeline"]["elevation_gain_m"] != 0:
        raise ValueError("Paper comparison requires a flat segment")
    for q, points in observed.items():
        flow = q * 1e9 / SECONDS
        for nps, km in points.items():
            d = table.loc[nps, "inner_diameter_m"]
            limit = (
                100 * d**5 / (segment.resistance * segment.friction(d, flow) * flow**2)
            )
            yield dict(
                flow_mt_year=q,
                nps=nps,
                figure_approx_km=km,
                limit_km=limit,
                error_km=limit - km,
            )


def compare_h2(cfg):
    """Same 250 km reference length, matching size labels, separate technology boundaries."""
    c = h2.load_config()
    km = c["pipeline"]["segment_length_km"]
    rep = cfg["reproduction"]
    co2 = calculate_costs(cfg, km, rep["inlet_mpa"], rep["minimum_outlet_mpa"])
    for row in co2.itertuples():
        yield dict(
            model="CO2",
            method="shared_policy",
            size_in=row.nps,
            inner_mm=row.inner_diameter_m * 1000,
            capacity_t_year=row.capacity_t_co2_per_year,
            **{k: getattr(row, k + "_cad2020_per_km") for k in cfg["coefficients"]},
            installed=row.capex_cad2020_per_km,
            indirect_addition=0,
            compressor=0,
            total=row.capex_cad2020_per_km,
        )
    for c in (h2.load_config(h2.workbook_config_path()), c):
        method = c["economics"]["method"]
        for row in h2.calculate_costs(c, "greenfield").itertuples():
            fx = row.pipeline_capex_cad2020_per_km / row.pipeline_tci_usd2009_per_km
            installed = row.installed_usd2009_per_km * fx
            yield dict(
                model="H2",
                method=method,
                size_in=row.diameter_in,
                inner_mm=row.inner_diameter_mm,
                capacity_t_year=row.capacity_t_h2_per_year,
                **{
                    k: getattr(row, k + "_usd2009_per_km") * fx
                    for k in cfg["coefficients"]
                },
                installed=installed,
                indirect_addition=row.pipeline_capex_cad2020_per_km - installed,
                compressor=row.compressor_capex_cad2020_per_km,
                total=row.total_capex_cad2020_per_km,
            )


def experiments(cfg):
    study = cfg["study"]
    designs, fits, observations = [], [], []
    for label, (pin, pout) in study["pressures_mpa"].items():
        for km in study["lengths_km"]:
            table = calculate_costs(cfg, km, pin, pout)
            table.insert(0, "case", label)
            observations.append(table)
            inputs = dict(
                case=label, length_km=km, inlet_mpa=pin, minimum_outlet_mpa=pout
            )
            for q in study["flows_mt_year"]:
                designs.append({**inputs, **design(cfg, table, q)})
            # Diagnostic only. Fit total per-km cost against design capacity in Mt/y.
            x = table.capacity_t_co2_per_year / 1e6
            y = table.capex_cad2020_per_km
            b, log_a = np.polyfit(np.log(x), np.log(y), 1)
            a = np.exp(log_a)
            fits.append(
                dict(
                    **inputs,
                    a_cad2020_per_km=a,
                    b=b,
                    max_mt_year=x.max(),
                    max_abs_error_pct=100 * abs(a * x**b / y - 1).max(),
                )
            )
    designs = pd.DataFrame(designs)
    reference = designs.pivot(
        index=["case", "flow_mt_year"],
        columns="length_km",
        values="capex_cad2020_per_km",
    )
    for km in study["lengths_km"]:
        cost = designs.set_index(["case", "flow_mt_year"]).index.map(reference[km])
        designs[f"ref_{km}km_capex_error_pct"] = 100 * (
            cost / designs.capex_cad2020_per_km - 1
        )
    green = pd.concat(observations, ignore_index=True)
    yield "designs", designs
    yield "power_fits", pd.DataFrame(fits)
    yield "figure3", pd.DataFrame(figure3(cfg))
    yield "comparison_cad2020_per_km", pd.DataFrame(compare_h2(cfg))
    for variant in ["greenfield", "no_row_capex"]:
        df = green.copy()
        if variant == "no_row_capex":
            df["capex_usd2004"] -= df.row_usd2004
            df["capex_cad2020_per_km"] -= df.row_cad2020_per_km
            df[["row_usd2004", "row_cad2020_per_km"]] = 0.0
        yield variant + "_components", df
        yield (
            variant + "_capacity_costs",
            df[
                [
                    "case",
                    "length_km",
                    "inlet_mpa",
                    "minimum_outlet_mpa",
                    "nps",
                    "capacity_t_co2_per_year",
                    "capex_cad2020_per_km",
                    "fixed_om_cad2020_per_year_per_km",
                ]
            ],
        )


def prepare_controlled_tables(path: Path):
    cfg = load_config(path)
    folder = prepared.current_dir(path, "co2")
    tables = {
        name + ".csv": df.to_csv(
            index=False, float_format="%.10g", lineterminator="\n"
        ).encode()
        for name, df in experiments(cfg)
    }
    study = cfg["study"]
    case, km = study["baseline_case"], study["baseline_length_km"]
    if case not in study["pressures_mpa"] or km not in study["lengths_km"]:
        raise ValueError("CO2 baseline must be a prepared pressure and distance case")
    return prepared.publish(
        folder,
        path,
        tables,
        model_version=cfg["model_version"],
        baseline=dict(
            case=case, length_km=km, pressures_mpa=study["pressures_mpa"][case]
        ),
        h2_config_sha256=hashlib.sha256(
            h2.default_config_path().read_bytes()
        ).hexdigest(),
        workbook_config_sha256=hashlib.sha256(
            h2.workbook_config_path().read_bytes()
        ).hexdigest(),
        economics=[
            model_conversion(*pair)
            for pair in [("USD", 2004), ("USD", 2009), ("CAD", 2019)]
        ],
        reproduction=reproduction(cfg),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_config_path())
    parser.add_argument("--prepare-model", action="store_true", required=True)
    print(prepare_controlled_tables(parser.parse_args().config))
