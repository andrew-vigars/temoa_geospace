"""Phase 8 isolated production checks. No database or configuration edits.

Run with pytest -s. The normalized examples are accounting controls only.
The installed TEMOA annual rules run on a one-region, one-vintage Pyomo fixture.
"""

from collections import defaultdict
from math import exp, log
from pathlib import Path
from statistics import linear_regression
from xml.etree import ElementTree
from zipfile import ZipFile

import pandas as pd
import pyomo.environ as pyo
import pytest
from temoa.components import capacity, commodities, limits

from geocanoe.schema.build import EOS_INVESTMENT_COST_PARAMETERS, rebuild_input_splits
from geocanoe.schema.fuel_policy import (
    CONVENTIONAL_GROUP,
    rebuild_national_synthetic_share,
)

ROOT = Path(__file__).resolve().parents[1]
R, P = "R", 2025
H, M, G = "H2_PLANT", "METOH_PLANT", "GSL_PLANT"


@pytest.mark.parametrize("chart,plant", [(1, M), (2, G)])
def test_archived_cost_fit_lineage(chart, plant):
    """Check coefficient provenance, without endorsing use as marginal CAPEX."""
    source = ROOT / "data_files/old_files/Copy of Gasoline_model_Draft_V4.xlsx"
    with ZipFile(source) as book:
        xml = ElementTree.fromstring(book.read(f"xl/charts/chart{chart}.xml"))
    series = xml.find(".//{*}ser")

    def points(axis):
        return {
            int(p.attrib["idx"]): log(float(p.findtext("{*}v")))
            for p in series.findall(f".//{{*}}{axis}Val//{{*}}pt")
        }

    x, y = points("x"), points("y")
    assert len(x) == 40 and x.keys() == y.keys()
    slope, intercept = linear_regression(list(x.values()), [y[i] for i in x])
    params = EOS_INVESTMENT_COST_PARAMETERS[plant]
    print(plant, "levelized chart fit", exp(intercept), slope)
    assert exp(intercept) == pytest.approx(params["a"], abs=0.51)
    assert slope == pytest.approx(params["b"], abs=0.0001)


def solve(plants, normalized=False, prices=None, share=0.2):
    """Supply one unit of the final output, optionally allowing conventional supply."""
    model = pyo.ConcreteModel()
    registry = pd.read_csv(ROOT / "registry/generation_efficiency.csv")
    db = {"efficiency": registry}
    rebuild_input_splits(db, pd.DataFrame({"region": [R]}), P)
    splits = db["limit_tech_input_split_annual"]
    techs = list(plants)
    if prices:
        techs.append("GSL_BACKUP")
    rows = registry[registry.tech.isin(techs)]
    routes = {}
    for t, group in rows.groupby("tech"):
        # Test whether dividing each efficiency by the number of jointly
        # required inputs reproduces the archived recipe at the given splits.
        divisor = len(group) if normalized else 1
        for row in group.itertuples():
            routes[t, row.input_comm] = (row.output_comm, row.efficiency / divisor)
    target = {H: "h2", M: "ch3oh", G: "gsl"}[plants[-1]]
    if prices:
        routes["GSL_DEMAND", "gsl"] = ("d_gsl", 1.0)
        target = "d_gsl"
    raw = {i for t, i in routes} - {o for o, eff in routes.values()} - {"ethos"}
    for i in sorted(raw):
        routes["supply_" + i, "ethos"] = (i, 1.0)

    model.tech_annual = {t for t, i in routes}
    model.time_season = ["S"]
    model.time_of_day = ["D"]
    for name in (
        "tech_storage",
        "commodity_waste",
        "commodity_flex",
        "enabled_extensions",
        "singleton_demands",
        "capacity_consumption_techs",
        "retirement_production_processes",
        "export_regions",
        "import_regions",
    ):
        setattr(model, name, set())
    for name in (
        "commodity_up_stream_process",
        "commodity_down_stream_process",
        "process_inputs_by_output",
        "process_outputs_by_input",
        "process_inputs",
        "process_vintages",
    ):
        setattr(model, name, defaultdict(set))
    model.efficiency = {}
    flows = []
    for (t, i), (o, eff) in routes.items():
        model.commodity_up_stream_process[R, P, o].add((t, P))
        model.commodity_down_stream_process[R, P, i].add((t, P))
        model.process_inputs_by_output[R, P, t, P, o].add(i)
        model.process_outputs_by_input[R, P, t, P, i].add(o)
        model.process_inputs[R, P, t, P].add(i)
        model.process_vintages[R, P, t].add(P)
        model.efficiency[R, i, t, P, o] = eff
        flows.append((R, P, i, t, P, o))
    model.v_flow_out_annual = pyo.Var(flows, domain=pyo.NonNegativeReals)
    model.v_capacity = pyo.Var(
        [(R, P, t, P) for t in plants], domain=pyo.NonNegativeReals
    )
    model.capacity_to_activity = {(R, t): 1 for t in plants}
    model.demand = {(R, P, target): 1.0}
    model.rules = pyo.ConstraintList()
    model.rules.add(commodities.demand_constraint(model, R, P, target))
    for t in plants:
        model.rules.add(capacity.capacity_annual_constraint(model, R, P, t, P))
    for key in model.commodity_up_stream_process:
        if key[-1] != target:
            model.rules.add(
                commodities.annual_commodity_balance_constraint(model, *key)
            )
    model.limit_tech_input_split_annual = {}
    for row in splits[splits.tech.isin(plants)].itertuples():
        i, t, op = row.input_comm, row.tech, row.operator
        model.limit_tech_input_split_annual[R, P, i, t, op] = row.proportion
        model.rules.add(
            limits.limit_tech_input_split_annual_constraint(model, R, P, i, t, P, op)
        )

    def flow(t, i):
        return model.v_flow_out_annual[R, P, i, t, P, routes[t, i][0]]

    if prices:
        db.update(
            demand=pd.DataFrame([dict(period=P, commodity=target, demand=1.0)]),
            tech_group=pd.DataFrame(columns=["group_name"]),
            tech_group_member=pd.DataFrame(columns=["group_name", "tech"]),
            limit_activity=pd.DataFrame(
                columns=["region", "period", "tech_or_group", "operator", "activity"]
            ),
        )
        rebuild_national_synthetic_share(db, P, share)
        if share:
            limit = db["limit_activity"].iloc[0]
            key = ("global", P, CONVENTIONAL_GROUP)
            model.group_active_processes = {
                key: {(R, t) for t in db["tech_group_member"].tech}
            }
            model.limit_activity = {(*key, limit.operator): limit.activity}
            model.rules.add(
                limits.limit_activity_constraint(model, *key, limit.operator)
            )
        objective = prices[0] * flow("GSL_DEMAND", "gsl") + prices[1] * flow(
            "GSL_BACKUP", "ethos"
        )
    else:
        objective = sum(model.v_capacity.values())
    model.objective = pyo.Objective(expr=objective)
    solver = pyo.SolverFactory("appsi_highs")
    if not solver.available(False):
        pytest.skip("Install highspy to run the isolated production audit")
    pyo.assert_optimal_termination(solver.solve(model))
    if not prices and plants[-1] == M:
        # One tonne of annual methanol demand occupies one unit of capacity
        # even when the three output contributions understate upstream inputs.
        assert pyo.value(model.v_capacity[R, P, M, P]) == pytest.approx(1.0)
        if H in plants:
            expected_h2 = 0.192 if normalized else 0.192 / 3
            assert pyo.value(model.v_capacity[R, P, H, P]) == pytest.approx(expected_h2)
    inputs = {i: pyo.value(flow("supply_" + i, "ethos")) for i in sorted(raw)}
    if prices:
        inputs["synthetic"] = pyo.value(flow("GSL_DEMAND", "gsl"))
    print(plants, "normalized" if normalized else "registry", inputs)
    return inputs


@pytest.mark.parametrize(
    "plants,observed,recipe",
    [
        ((H,), {"elc": 51.2}, {"elc": 51.2}),
        (
            (H, M),
            {"co2": 1.4 / 3, "elc": (51.2 * 0.192 + 0.175) / 3},
            {"co2": 1.4, "elc": 51.2 * 0.192 + 0.175},
        ),
        (
            (M,),
            {"co2": 1.4 / 3, "h2": 0.192 / 3, "elc": 0.175 / 3},
            {"co2": 1.4, "h2": 0.192, "elc": 0.175},
        ),
        ((G,), {"ch3oh": 1.125, "h2": 0.0025}, {"ch3oh": 2.25, "h2": 0.005}),
        ((H, M, G), {"co2": 0.525, "elc": 3.880025}, {"co2": 3.15, "elc": 22.76815}),
    ],
)
def test_annual_accounting(plants, observed, recipe):
    # Historical diagnostic values are not calibration targets for future revisions.
    assert solve(plants) == pytest.approx(observed, rel=1e-6)
    assert solve(plants, normalized=True) == pytest.approx(recipe, rel=1e-6)


@pytest.mark.parametrize(
    "share,prices,expected",
    [
        (0.2, (1, 2), 1.0),
        (0.2, (2, 1), 0.2),
        (0, (2, 1), 0.0),
    ],
)
def test_conventional_cap(share, prices, expected):
    # Arbitrary test prices isolate the policy, with no imposed production costs.
    result = solve((H, M, G), prices=prices, share=share)
    assert result["synthetic"] == pytest.approx(expected)
