"""Isolated production checks. No database or configuration edits.

Run with pytest -s. Only the gasoline normalization is a temporary control.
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

from geocanoe.schema.build import (
    EOS_INVESTMENT_COST_PARAMETERS,
    METHANOL_RECIPE_PATH,
    load_methanol_recipe,
    rebuild_input_splits,
    rebuild_node_efficiency,
)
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


def production_tables(regions):
    sites = pd.DataFrame({"region": regions, "demand": 1.0})
    db = {"efficiency": pd.DataFrame(columns=["region", "tech"]), "demand": sites}
    registry = pd.read_csv(ROOT / "registry/generation_efficiency.csv")
    recipe = load_methanol_recipe(METHANOL_RECIPE_PATH)
    rebuild_node_efficiency(db, sites, registry, P, recipe)
    rebuild_input_splits(db, sites, P, recipe)
    return db


def test_methanol_encoding_at_each_node():
    db = production_tables(["R1", "R2"])
    for name, column in [("efficiency", "efficiency"), ("limit_tech_input_split_annual", "proportion")]:
        rows = db[name].loc[db[name].tech.eq(M)]
        assert len(rows) == 6
        for region in ["R1", "R2"]:
            site = rows.loc[rows.region.eq(region)].set_index("input_comm", verify_integrity=True)
            amounts = {"co2": 1.397, "h2": 0.192, "elc": 0.175}
            expected = {i: 1 / (3 * a) if column == "efficiency" else a / 1.764
                        for i, a in amounts.items()}
            assert site[column].to_dict() == pytest.approx(expected)


@pytest.mark.parametrize("replacement", ["elc,t,0.175", "h2,t,0.175", "elc,MWh,0", "elc,MWh,inf", ""])
def test_invalid_methanol_recipe(tmp_path, replacement):
    path = tmp_path / "recipe.csv"
    path.write_text(METHANOL_RECIPE_PATH.read_text().replace("elc,MWh,0.175", replacement))
    with pytest.raises(ValueError):
        load_methanol_recipe(path)


def solve(plants, normalize_gasoline=False, prices=None, share=0.2):
    """Supply one unit of the final output, optionally allowing conventional supply."""
    model = pyo.ConcreteModel()
    db = production_tables([R])
    registry = db["efficiency"]
    splits = db["limit_tech_input_split_annual"]
    techs = list(plants)
    if prices:
        techs.append("GSL_BACKUP")
    rows = registry[registry.tech.isin(techs)]
    routes = {}
    for t, group in rows.groupby("tech"):
        divisor = len(group) if normalize_gasoline and t == G else 1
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
        # One tonne of annual methanol demand occupies one unit of capacity.
        assert pyo.value(model.v_capacity[R, P, M, P]) == pytest.approx(1.0)
        if H in plants:
            assert pyo.value(model.v_capacity[R, P, H, P]) == pytest.approx(0.192)
    inputs = {i: pyo.value(flow("supply_" + i, "ethos")) for i in sorted(raw)}
    if prices:
        inputs["synthetic"] = pyo.value(flow("GSL_DEMAND", "gsl"))
    print(plants, "gasoline control" if normalize_gasoline else "Gold", inputs)
    return inputs


@pytest.mark.parametrize(
    "plants,observed",
    [
        ((H,), {"elc": 51.2}),
        ((H, M), {"co2": 1.397, "elc": 10.0054}),
        ((M,), {"co2": 1.397, "h2": 0.192, "elc": 0.175}),
        ((G,), {"ch3oh": 1.125, "h2": 0.0025}),
        ((H, M, G), {"co2": 1.571625, "elc": 11.384075}),
    ],
)
def test_annual_accounting(plants, observed):
    assert solve(plants) == pytest.approx(observed, rel=1e-6)


def test_gasoline_normalization_control():
    assert solve((G,), normalize_gasoline=True) == pytest.approx({"ch3oh": 2.25, "h2": 0.005})
    assert solve((H, M, G), normalize_gasoline=True) == pytest.approx(
        {"co2": 3.14325, "elc": 22.76815}
    )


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
