"""Gold methanol cost schedules and shared investment decisions."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from geocanoe.config.model_config import MethanolProductionConfig, load_model_config
from geocanoe.schema import methanol_production as gold
from geocanoe.schema.build import (
    PLANT_TECHS,
    build_schema_fingerprint,
    load_geospatial_build_config,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def model():
    return load_model_config(ROOT / "registry/model.toml")


def tables(rate):
    return dict(
        region=pd.DataFrame(dict(region=["A", "B"])),
        efficiency=pd.DataFrame(
            [
                dict(
                    region=r,
                    tech=gold.TECH,
                    vintage=2025,
                    input_comm=i,
                    output_comm="ch3oh",
                )
                for r in ["A", "B"]
                for i in ["co2", "h2", "elc"]
            ]
        ),
        metadata_real=pd.DataFrame(
            dict(
                element=["default_loan_rate", "global_discount_rate"],
                value=[rate, 0.03],
            )
        ),
        time_period=pd.DataFrame(dict(period=[2025, 2050])),
    )


@pytest.mark.parametrize("segments", [5, 7, 9])
@pytest.mark.parametrize("rate", [0, 0.03, 0.07])
def test_shared_hybrid_costs(model, segments, rate):
    assert gold.TECH not in PLANT_TECHS
    assert model.methanol_production == MethanolProductionConfig("piecewise-linear", 5)
    config = replace(
        model,
        finance=replace(model.finance, default_loan_rate=rate),
        methanol_production=MethanolProductionConfig(segments=segments),
    )
    data = gold.selection(config)
    db = tables(rate)
    gold.apply_costs(db, data, 2025)
    assert "cost_fixed_eos" not in db and "cost_invest" not in db
    assert len(db["cost_fixed"]) == len(db["cost_variable"]) == 2
    assert np.allclose(db["cost_variable"].cost, 1.42917126)
    assert np.allclose(db["cost_fixed"].cost, 3.75604956)
    assert db["lifetime_tech"].lifetime.tolist() == [25, 25]
    pv = sum((1 + rate) ** -i for i in range(1, 26))
    for region in ["A", "B"]:
        curve = db["cost_invest_eos"].query("region == @region")
        assert curve.segment.tolist() == list(range(segments))
        assert curve.cost_lower.iloc[0] == curve.capacity_lower.iloc[0] == 0
        assert curve.capacity_upper.iloc[-1] == 1_000_000
        np.testing.assert_allclose(
            curve.cost_lower.iloc[1:], curve.cost_upper.iloc[:-1]
        )
        q = np.array([0, 5000, 100000, 350000, 600000, 1_000_000])
        fci = np.interp(q, data["capacity"], data["fci"])
        bundle = np.interp(
            q, np.r_[0, curve.capacity_upper], np.r_[0, curve.cost_upper]
        )
        np.testing.assert_allclose(bundle / pv, fci / pv + 0.025 * fci)
    with pytest.raises(ValueError, match="Conflicting"):
        gold.apply_costs(db, data, 2025)


def test_linear_investment_and_limits(model):
    data = gold.selection(
        replace(model, methanol_production=MethanolProductionConfig("linear"))
    )
    db = tables(0.03)
    gold.apply_costs(db, data, 2025)
    assert "cost_invest_eos" not in db and "cost_fixed_eos" not in db
    assert db["limit_capacity"].capacity.tolist() == [1_000_000] * 2
    assert db["limit_capacity"].operator.eq("le").all()
    np.testing.assert_allclose(db["cost_invest"].cost, [247.29313] * 2, rtol=1e-6)
    np.testing.assert_allclose(db["cost_fixed"].cost, db["cost_invest"].cost * 0.03)
    np.testing.assert_allclose(db["cost_variable"].cost, [1.42917126] * 2)


def test_cost_guardrails(model):
    for count in [3, 5.5, True]:
        with pytest.raises(ValueError, match="segments"):
            MethanolProductionConfig(segments=count)
    with pytest.raises(ValueError, match="form"):
        MethanolProductionConfig("legacy")
    db = tables(0.07)
    with pytest.raises(ValueError, match="financing"):
        gold.apply_costs(db, gold.selection(model), 2025)


def test_form_and_active_count_change_artifact(model):
    build = load_geospatial_build_config(
        ROOT / "config/build_profiles/prov-default.toml"
    )

    def fingerprint(form, count):
        config = replace(
            model, methanol_production=MethanolProductionConfig(form, count)
        )
        return build_schema_fingerprint(
            build, config, "audit", implementation_digest="test"
        )

    assert (
        len(
            {
                fingerprint("piecewise-linear", 5),
                fingerprint("piecewise-linear", 7),
                fingerprint("linear", 5),
            }
        )
        == 3
    )
    assert fingerprint("linear", 5) == fingerprint("linear", 9)


@pytest.mark.parametrize("years", [10, 25, 30])
def test_finance_horizon(model, years):
    config = replace(
        model,
        time=replace(model.time, end_year=model.time.start_year + years),
        finance=replace(
            model.finance, default_loan_rate=0.06, global_discount_rate=0.02
        ),
    )
    data = gold.selection(config)
    loan = sum(1.06**-n for n in range(1, 26))
    investment = sum(1.02**-n for n in range(1, min(years, 25) + 1)) / loan
    fixed = sum(1.02**-n for n in range(1, years + 1))
    assert data["multiplier"] * investment == pytest.approx(investment + 0.025 * fixed)
