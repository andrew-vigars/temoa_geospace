"""Encode one generic electrolyser from verified Silver rates, in annual tonnes."""

import numpy as np
import pandas as pd
from geocanoe.costs.production.h2.engineering import investment, knots
from geocanoe.costs.production.h2.silver import load

TECH = "H2_PLANT"


def selection(settings):
    data, digest = load()
    return dict(
        **data["rates"]["base_2025"][settings.level],
        iea_case="base_2025",
        reference_mw=data["reference_mw"],
        shape=data["shapes"][settings.shape]
        if settings.form == "piecewise-linear"
        else None,
        currency=data["currency"],
        silver_sha256=digest,
    )


def apply_costs(db, settings, year, evidence):
    """Use the actual input coefficient. No second utility or compressor charge."""
    if evidence != selection(settings):
        raise ValueError("H2 production inputs changed during Gold construction")
    eff = db["efficiency"]
    plant = eff[eff.tech == TECH]
    if (
        plant.empty
        or plant.region.duplicated().any()
        or not plant.vintage.eq(year).all()
        or not plant.input_comm.eq("elc").all()
        or not plant.output_comm.eq("h2").all()
        or plant.efficiency.nunique() != 1
    ):
        raise ValueError(
            "Expected one common electricity-to-H2 process per region and vintage"
        )
    efficiency = float(plant.efficiency.iloc[0])
    if not np.isfinite(efficiency) or efficiency <= 0:
        raise ValueError("Invalid H2 production efficiency")
    c2a = db.get("capacity_to_activity")
    if (
        c2a is not None
        and not c2a.empty
        and not c2a.loc[c2a.tech == TECH, "c2a"].eq(1).all()
    ):
        raise ValueError("Expected annual H2 capacity in tonnes/year")
    kw_per_tonne = 1000 / (8760 * efficiency)
    nodes = plant[["region", "tech", "vintage"]].copy()
    for name, field in [
        ("cost_invest", "tech"),
        ("cost_fixed", "tech"),
        ("cost_invest_eos", "tech_or_group"),
        ("cost_fixed_eos", "tech_or_group"),
    ]:
        if name in db and not db[name].empty and db[name][field].eq(TECH).any():
            raise ValueError(f"Conflicting H2_PLANT costs in {name}")

    def append(name, rows):
        current = db.get(name)
        db[name] = (
            rows.reset_index(drop=True)
            if current is None or current.empty
            else pd.concat([current, rows], ignore_index=True)
        )

    rate = evidence["capex_per_kw"]
    note = f"IEA 2026 {evidence['iea_case']} {settings.level}, {1 / efficiency:g} MWh/t H2"
    append(
        "cost_fixed",
        nodes.assign(
            period=year,
            cost=evidence["fixed_per_kw_year"] * kw_per_tonne,
            units="CAD2020/(t H2/year)/year",
            notes=note + " linear fixed O&M",
        ),
    )
    if settings.form == "linear":
        append(
            "cost_invest",
            nodes.assign(
                cost=rate * kw_per_tonne, units="CAD2020/(t H2/year)", notes=note
            ),
        )
        return
    ref = evidence["reference_mw"]
    q = knots(settings.segments, 0.25, settings.maximum_mw, ref)
    cost = investment(q, rate, evidence["shape"], ref) * 1000
    capacity = q * 1000 / kw_per_tonne
    slopes = np.diff(cost) / np.diff(capacity)
    if not (
        np.isfinite(slopes).all() and np.all(slopes > 0) and np.all(np.diff(slopes) < 0)
    ):
        raise ValueError("Invalid H2 investment curve")
    curve = pd.DataFrame(
        dict(
            tech_or_group=TECH,
            segment=np.arange(settings.segments),
            capacity_lower=capacity[:-1],
            capacity_upper=capacity[1:],
            cost_lower=cost[:-1],
            cost_upper=cost[1:],
            units="CAD2020",
            notes=note + f" Reksten {settings.shape} shape",
        )
    )
    append("cost_invest_eos", nodes[["region"]].merge(curve, how="cross"))
