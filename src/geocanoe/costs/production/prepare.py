"""Prepare H2_PLANT screening tables without modifying Silver or Gold."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
from geocanoe.costs.economics import model_conversion
from geocanoe.costs.pipelines.prepared import publish
from .h2.engineering import (
    default_config_path,
    equipment,
    investment,
    knots,
    load_config,
)


def csv(data):
    return (
        pd.DataFrame(data)
        .to_csv(index=False, lineterminator="\n", float_format="%.15g")
        .encode()
    )


def tables(cfg):
    """Keep source rates, sampled designs, diagnostic fits and EOS endpoints distinct."""
    prices, designs, segments, diagnostics, raw = [], [], [], [], []
    ref = cfg["reference_mw"]
    q = np.array(cfg["design_mw"], dtype=float)
    x = knots(cfg["segments"], cfg["minimum_positive_knot_mw"], cfg["maximum_mw"], ref)
    om = cfg["iea"]["fixed_om_fraction"]
    basis = {
        field: cfg["iea"][field]
        for field in ("source_currency", "price_year", "price_year_status")
    }
    for scenario, case in cfg["iea"]["cases"].items():
        common = dict(
            tech="H2_PLANT", scenario=scenario, projection_year=case["year"], **basis
        )
        for level in ("low", "middle", "high"):
            rate = case[level]
            prices.append(
                dict(
                    **common,
                    level=level,
                    capex_usd_per_kw=rate,
                    fixed_usd_per_kw_year=om * rate,
                    lhv_efficiency=case["lhv_efficiency"],
                    stack_hours=cfg["iea"]["stack_hours"],
                )
            )
        for shape, p in cfg["reksten"]["shapes"].items():
            for mw, cost in zip(q, equipment(q * 1000, case["year"], p), strict=True):
                raw.append(
                    dict(
                        scenario=scenario,
                        shape=shape,
                        capacity_mw=mw,
                        equipment_usd2020_per_kw=cost,
                        equipment_total_usd2020=1000 * mw * cost,
                    )
                )
            for level in ("low", "middle", "high"):
                key = dict(**common, level=level, shape=shape)
                rate = case[level]
                y = investment(q, rate, p, ref)
                # Same through-origin estimator as schema.pipeline_curves.proportional.
                slope = float((q @ y) / (q @ q))
                diagnostics.append(
                    dict(
                        **key,
                        grid_fit_usd_per_kw=slope,
                        grid_fit_fixed_usd_per_kw_year=om * slope,
                        iea_usd_per_kw=rate,
                    )
                )
                for mw, total in zip(q, y, strict=True):
                    designs.append(
                        dict(
                            **key,
                            capacity_kw=mw * 1000,
                            linear_total_usd=rate * mw * 1000,
                            smooth_total_usd=total * 1000,
                            average_usd_per_kw=total / mw,
                            marginal_usd_per_kw=investment(
                                mw, rate, p, ref, deriv=True
                            ),
                            smooth_fixed_usd_per_year=om * total * 1000,
                        )
                    )
                costs = investment(x, rate, p, ref) * 1000
                slopes = np.diff(costs) / np.diff(x * 1000)
                if not (
                    np.isfinite(slopes).all()
                    and np.all(slopes > 0)
                    and np.all(np.diff(slopes) < 0)
                ):
                    raise ValueError("Invalid piecewise-linear investment slopes")
                for i, m in enumerate(slopes):
                    segments.append(
                        dict(
                            **key,
                            segment=i,
                            capacity_lower_kw=x[i] * 1000,
                            capacity_upper_kw=x[i + 1] * 1000,
                            cost_lower_usd=costs[i],
                            cost_upper_usd=costs[i + 1],
                            slope_usd_per_kw=m,
                            fixed_lower_usd_per_year=om * costs[i],
                            fixed_upper_usd_per_year=om * costs[i + 1],
                        )
                    )
    return {
        name + ".csv": csv(rows)
        for name, rows in [
            ("iea_linear", prices),
            ("reksten_equipment", raw),
            ("installed_designs", designs),
            ("linear_fit_diagnostics", diagnostics),
            ("piecewise_linear", segments),
        ]
    }


def audit_supplement(workbook, config, cfg):
    """Read the pinned workbook only for a separate source audit, never for pricing."""
    data = workbook.read_bytes()
    digest = sha256(data).hexdigest()
    if digest != cfg["reksten"]["supplement_sha256"]:
        raise ValueError("Unexpected Reksten supplement checksum")
    df = pd.read_excel(
        BytesIO(data), sheet_name="Electrolyser cost database", usecols="A:K"
    )
    df.insert(0, "sheet_row", df.index + 2)
    df["complete_cost"] = (
        df[["Size [kW]", "Estimation for year", "$2020"]].notna().all(axis=1)
    )
    refs = pd.read_excel(BytesIO(data), sheet_name="References")
    return publish(
        config.parent / "reviews" / config.stem / "supplement",
        config,
        {"observations.csv": csv(df), "references.csv": csv(refs)},
        model_version=cfg["model_version"],
        supplement_sha256=digest,
        complete_records=int(df.complete_cost.sum()),
    )


def prepare(config):
    cfg = load_config(config)
    iea = cfg["iea"]
    conversion = model_conversion(iea["source_currency"], iea["price_year"])
    payloads = tables(cfg)
    for name, content in list(payloads.items()):
        if name == "reksten_equipment.csv":
            continue  # Equipment-only reference remains in USD2020.
        frame = pd.read_csv(BytesIO(content))
        for col in frame.columns:
            if "_usd" in col:
                frame[col.replace("_usd", "_cad2020")] = frame[col] * conversion["multiplier"]
        payloads[name] = csv(frame)
    folder = (
        config.parent / "prepared/current/h2"
        if config.stem == "h2_production"
        else config.parent / "reviews" / config.stem / "h2"
    )
    return publish(
        folder,
        config,
        payloads,
        economics=conversion,
        model_version=cfg["model_version"],
        status="screening_only",
        technology="H2_PLANT",
        source_parameters=cfg,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_config_path())
    parser.add_argument(
        "--supplement", type=Path, help="Optional Reksten workbook for separate audit"
    )
    args = parser.parse_args()
    if args.supplement:
        print(audit_supplement(args.supplement, args.config, load_config(args.config)))
    print(prepare(args.config))


if __name__ == "__main__":
    main()
