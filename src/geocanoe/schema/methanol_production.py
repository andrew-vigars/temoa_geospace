"""Single-period Gold synthesis costs. Share the hybrid investment binary family."""

import numpy as np
import pandas as pd
from temoa.components.costs import annuity_to_pv

from geocanoe.costs.production import methanol as costs

TECH = "METOH_PLANT"
LIFE = 25
MAX_TPY = 1_000_000


def selection(model):
    """Record unbundled inputs so the artifact identifies both costs and financing."""
    settings = model.methanol_production
    data = dict(
        form=settings.form,
        life=LIFE,
        maximum_tpy=MAX_TPY,
        variable=costs.nyari_variable_rates(),
    )
    if settings.form == "linear":
        data.update(
            investment_rate=costs.iea_methanol_rate(),
            fixed_rate=float(costs.synthesis_fixed_costs(1)["iea"]),
        )
    else:
        q, fci, _ = costs.hybrid_segments(settings.segments, upper=MAX_TPY)
        rate = model.finance.default_loan_rate
        discount = model.finance.global_discount_rate
        years = model.time.period_years
        # TEMOA discounts fixed costs over the full period but limits loan
        # payments to the process life. The ratio is one for periods <= LIFE.
        ratio = annuity_to_pv(discount, years) / annuity_to_pv(
            discount, min(years, LIFE)
        )
        data.update(
            segments=settings.segments,
            capacity=q.tolist(),
            fci=fci.tolist(),
            fixed_share=costs.FIXED_FCI_SHARE,
            fixed_rate=costs.payroll_rate(),
            loan_rate=rate,
            discount_rate=discount,
            period_years=years,
            multiplier=1 + costs.FIXED_FCI_SHARE * annuity_to_pv(rate, LIFE) * ratio,
        )
    return data


def apply_costs(db, data, year):
    """Charge per tonne of joint output once. Both forms have the same site bound."""
    eff = db["efficiency"]
    plant = eff.loc[eff.tech.eq(TECH)]
    nodes = plant[["region", "tech", "vintage"]].drop_duplicates()
    if (
        nodes.empty
        or not nodes.vintage.eq(year).all()
        or not plant.output_comm.eq("ch3oh").all()
        or plant.duplicated(["region", "input_comm"]).any()
        or not plant.input_comm.isin(["co2", "h2", "elc"]).all()
        or len(plant) != 3 * len(nodes)
        or set(nodes.region) != set(db["region"].region)
    ):
        raise ValueError("Expected one joint methanol synthesis process per node")
    for name in (
        "cost_invest",
        "cost_fixed",
        "cost_variable",
        "cost_invest_eos",
        "cost_fixed_eos",
        "cost_variable_eos",
        "lifetime_tech",
        "lifetime_process",
        "loan_rate",
        "loan_lifetime_process",
        "existing_capacity",
        "lifetime_survival_curve",
    ):
        table = db.get(name)
        if table is not None and not table.empty:
            key = "tech" if "tech" in table else "tech_or_group"
            if table[key].eq(TECH).any():
                raise ValueError(f"Conflicting {TECH} data in {name}")
    if len(db["time_period"]) != 2 or db["time_period"].period.min() != year:
        raise ValueError("Methanol costs require one Gold investment period")

    if data["form"] == "piecewise-linear":
        finance = db["metadata_real"].set_index("element").value
        if (
            finance["default_loan_rate"] != data["loan_rate"]
            or finance["global_discount_rate"] != data["discount_rate"]
            or db["time_period"].period.max() - year != data["period_years"]
        ):
            raise ValueError("Methanol financing changed during Gold construction")

    def append(name, rows):
        current = db.get(name)
        db[name] = (
            rows.reset_index(drop=True)
            if current is None or current.empty
            else pd.concat([current, rows], ignore_index=True)
        )

    sites = nodes[["region", "tech"]]
    linear = data["form"] == "linear"
    append(
        "lifetime_tech",
        sites.assign(lifetime=data["life"], units="years", notes="Methanol synthesis"),
    )
    append(
        "cost_variable",
        nodes.assign(
            period=year,
            cost=sum(data["variable"].values()),
            units="CAD2020/t MeOH",
            notes="Nyari cooling water and catalyst only",
        ),
    )
    append(
        "cost_fixed",
        nodes.assign(
            period=year,
            cost=data["fixed_rate"],
            units="CAD2020/(t MeOH/year)/year",
            notes="IEA 2026 fixed O&M"
            if linear
            else "V4 payroll only, FCI-linked expenses in investment EOS",
        ),
    )
    if linear:
        append(
            "cost_invest",
            nodes.assign(
                cost=data["investment_rate"],
                units="CAD2020/(t MeOH/year)",
                notes="IEA 2026 synthesis and distillation",
            ),
        )
        append(
            "limit_capacity",
            nodes[["region"]].assign(
                tech_or_group=TECH,
                period=year,
                operator="le",
                capacity=data["maximum_tpy"],
                units="t MeOH/year",
                notes="Same site ceiling as hybrid synthesis",
            ),
        )
        return

    x = np.array(data["capacity"])
    y = np.array(data["fci"]) * data["multiplier"]
    curve = pd.DataFrame(
        dict(
            tech_or_group=TECH,
            segment=np.arange(data["segments"]),
            capacity_lower=x[:-1],
            capacity_upper=x[1:],
            cost_lower=y[:-1],
            cost_upper=y[1:],
            units="CAD2020",
            notes=f"Nyari-Schemme FCI plus capitalized fixed O&M, divide by {data['multiplier']:.17g} for FCI",
        )
    )
    append("cost_invest_eos", nodes[["region"]].merge(curve, how="cross"))
