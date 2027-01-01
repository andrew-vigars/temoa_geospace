"""Audit a Gold SQLite file read-only and solve isolated methanol supply chains."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from temoa import TemoaConfig, TemoaSequencer

from geocanoe.schema.build import export_sqlite, load_empty_temoa_v4_tables


RECIPE = {"co2": 1.397, "h2": 0.192, "elc": 0.175}
H, M, W, C, PIPE = "H2_PLANT", "METOH_PLANT", "WIND_GEN", "CO2_CAP", "H2_PIPE"


def audit_registry(conn):
    """Require one complete Nyári recipe at every node of a single-period Gold build."""
    nodes = {r for (r,) in conn.execute("SELECT region FROM region")}
    assert nodes
    for table, field in [
        ("efficiency", "efficiency"),
        ("limit_tech_input_split_annual", "proportion"),
    ]:
        rows = pd.read_sql_query(
            f"SELECT * FROM {table} WHERE tech = ?", conn, params=[M]
        )
        matrix = rows.pivot(index="region", columns="input_comm", values=field)
        assert set(matrix.index) == nodes and set(matrix) == set(RECIPE)
        if field == "efficiency":
            assert rows.output_comm.eq("ch3oh").all()
            expected = {k: 1 / (3 * v) for k, v in RECIPE.items()}
        else:
            assert rows.operator.eq("ge").all()
            expected = {k: v / sum(RECIPE.values()) for k, v in RECIPE.items()}
        for key, target in expected.items():
            assert (matrix[key] - target).abs().lt(1e-10).all(), (table, key)
    h2 = pd.read_sql_query("SELECT * FROM efficiency WHERE tech = ?", conn, params=[H])
    assert set(h2.region) == nodes and len(h2) == len(nodes)
    assert h2.input_comm.eq("elc").all() and h2.output_comm.eq("h2").all()
    assert (h2.efficiency * 51.2 - 1).abs().lt(1e-10).all()
    for tech in (H, M):
        assert conn.execute(
            "SELECT annual FROM technology WHERE tech=?", (tech,)
        ).fetchone() == (1,)
        for table, field, key in [
            ("capacity_to_activity", "c2a", "tech"),
            ("limit_annual_capacity_factor", "factor", "tech_or_group"),
        ]:
            assert not conn.execute(
                f"SELECT 1 FROM {table} WHERE {key}=? AND {field} != 1 LIMIT 1", (tech,)
            ).fetchone(), (table, tech)
    print(f"Verified synthesis and electrolysis coefficients at {len(nodes)} nodes.")


def extract(conn, source, sink, demand, imported):
    """Keep one wind resource per node, one electrolyser and one synthesis plant."""
    db = load_empty_temoa_v4_tables()
    for name in (
        "metadata",
        "metadata_real",
        "time_period",
        "time_season",
        "time_of_day",
        "sector_label",
    ):
        db[name] = pd.read_sql_query(f"SELECT * FROM {name}", conn)
    year = int(db["time_period"].period.min())
    db["region"] = pd.read_sql_query(
        "SELECT * FROM region WHERE region IN (?,?)", conn, params=[source, sink]
    )
    db["commodity"] = pd.read_sql_query(
        "SELECT * FROM commodity WHERE name IN ('ethos','elc','h2','co2','ch3oh')", conn
    )
    # Terminal demand replaces gasoline conversion, isolating methanol throughput.
    db["commodity"].loc[db["commodity"].name.eq("ch3oh"), "flag"] = "d"
    db["demand"] = pd.DataFrame(
        [dict(region=sink, period=year, commodity="ch3oh", demand=demand)]
    )
    routes = {(source, W), (sink, W), (source, H), (sink, M), (sink, C)}
    if 0 < imported < 1:
        routes.add((sink, H))
    if source != sink:
        routes.update({(f"{source}-{sink}", PIPE), (f"{sink}-{source}", PIPE)})
    techs = sorted({t for _, t in routes})
    marks = ",".join("?" for _ in techs)
    db["technology"] = pd.read_sql_query(
        f"SELECT * FROM technology WHERE tech IN ({marks})", conn, params=techs
    )
    for name in (
        "efficiency",
        "capacity_to_activity",
        "limit_annual_capacity_factor",
        "limit_capacity",
        "limit_tech_input_split_annual",
        "lifetime_tech",
        "cost_variable",
        "cost_fixed",
        "cost_invest",
        "cost_invest_eos",
        "cost_fixed_eos",
    ):
        key = "tech" if "tech" in db[name] else "tech_or_group"
        pairs = ",".join("(?,?)" for _ in routes)
        db[name] = pd.read_sql_query(
            f"SELECT * FROM {name} WHERE (region,{key}) IN (VALUES {pairs})",
            conn,
            params=[item for pair in sorted(routes) for item in pair],
        )
    assert set(zip(db["efficiency"].region, db["efficiency"].tech)) == routes
    if 0 < imported < 1:
        # Force a known supply mix with activity limits, leaving capacity endogenous.
        db["limit_activity"] = pd.DataFrame(
            [
                dict(
                    region=r,
                    period=year,
                    tech_or_group=H,
                    operator="le",
                    activity=demand * RECIPE["h2"] * fraction,
                )
                for r, fraction in [(source, imported), (sink, 1 - imported)]
            ]
        )
    return db


def solve(db, folder):
    database = folder / "audit.sqlite"
    export_sqlite(db, database)
    config = folder / "audit.toml"
    config.write_text(
        'scenario="methanol_audit"\nscenario_mode="perfect_foresight"\nextensions=["eos"]\n'
        f'input_database="{database.as_posix()}"\noutput_database="{database.as_posix()}"\n'
        'solver="appsi_highs"\nneos=false\nsave_excel=false\nsave_duals=false\nsave_lp_file=false\n'
        'time_sequencing="seasonal_timeslices"\nreserve_margin="static"\n',
        encoding="utf-8",
    )
    runner = TemoaSequencer(
        config=TemoaConfig.build_config(
            config_file=config, output_path=folder, silent=True
        )
    )
    runner.start()
    model = runner.pf_solved_instance
    assert model is not None
    # Check the actual extension variables as well as the reported annual
    # capacity. The standard linear price check does not see EOS investments.
    segments = model.v_cost_invest_eos_cumulative_capacity
    eos = {}
    for (region, _, tech, _), variable in segments.items():
        key = region, tech
        eos[key] = eos.get(key, 0.0) + variable.value
    with closing(sqlite3.connect(database)) as conn:
        tables = [
            pd.read_sql_query(f"SELECT * FROM {table}", conn)
            for table in ("output_flow_in", "output_flow_out", "output_net_capacity")
        ]
    return *tables, eos


def verify(db, results, source, sink, demand, imported):
    """Compare persisted TEMOA outputs with independent physical expectations."""
    inputs, outputs, capacity, eos = results
    caps = capacity.set_index(["region", "tech"], verify_integrity=True).capacity

    def check(actual, expected, label):
        np.testing.assert_allclose(
            actual, expected, rtol=1e-7, atol=1e-6, err_msg=label
        )

    def flow(table, region, tech, commodity):
        column = "input_comm" if table is inputs else "output_comm"
        indices = (
            table.region.eq(region) & table.tech.eq(tech) & table[column].eq(commodity)
        )
        return table.loc[indices, "flow"].sum()

    for comm, amount in RECIPE.items():
        check(flow(inputs, sink, M, comm), demand * amount, f"synthesis {comm}")
    check(flow(outputs, sink, M, "ch3oh"), demand, "methanol output")
    check(caps[sink, M], demand, "methanol capacity")
    check(eos[sink, M], demand, "methanol EOS capacity")
    check(flow(outputs, sink, C, "co2"), demand * 1.397, "capture")
    check(caps[sink, C], demand * 1.397, "capture capacity")
    hydrogen = demand * 0.192
    shares = {sink: 1 - imported}
    if imported:
        shares[source] = imported
        edge, reverse = f"{source}-{sink}", f"{sink}-{source}"
        for direction, quantity in [(edge, hydrogen * imported), (reverse, 0)]:
            for frame in inputs, outputs:
                check(flow(frame, direction, PIPE, "h2"), quantity, f"flow {direction}")
            # Both directions report the same physical corridor.
            check(caps[direction, PIPE], hydrogen * imported, f"capacity {direction}")
        for name in ["cost_invest_eos", "cost_fixed"]:
            table = db[name]
            key = "tech_or_group" if name.endswith("eos") else "tech"
            owners = set(table.loc[table[key].eq(PIPE), "region"])
            assert owners == {min(edge, reverse)}, (name, owners)
        check(
            eos[min(edge, reverse), PIPE], hydrogen * imported, "shared H2 pipeline EOS"
        )
    factors = db["limit_annual_capacity_factor"]
    for region, share in shares.items():
        h2 = hydrogen * share
        check(flow(outputs, region, H, "h2"), h2, f"{region} electrolysis")
        check(caps.get((region, H), 0), h2, f"{region} electrolyser capacity")
        if (region, H) in eos:
            check(eos[region, H], h2, f"{region} H2 EOS capacity")
        check(flow(inputs, region, H, "elc"), 51.2 * h2, f"{region} electrolysis power")
        mwh = 51.2 * h2 + (0.175 * demand if region == sink else 0)
        check(flow(outputs, region, W, "elc"), mwh, f"{region} power balance")
        factor = factors.loc[
            factors.region.eq(region) & factors.tech_or_group.eq(W), "factor"
        ].item()
        check(caps[region, W], mwh / (8760 * factor), f"{region} wind capacity")
    generated = outputs.loc[outputs.tech.eq(W), "flow"].sum()
    check(generated, demand * 10.0054, "total electricity")
    print(
        f"PASS {source} to {sink}, imported {imported:.0%}: {demand:g} t MeOH, "
        f"{hydrogen:g} t H2, {generated:g} MWh, {capacity.loc[capacity.tech.eq(W), 'capacity'].sum():.4f} MW wind"
    )


def validate(database, source, sink, demand):
    if source == sink or not np.isfinite(demand) or demand <= 0:
        raise ValueError(
            "Provide distinct connected nodes and positive finite annual demand."
        )
    with closing(
        sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    ) as conn:
        audit_registry(conn)
        for start, fraction in [(sink, 0), (source, 1), (source, 0.5)]:
            db = extract(conn, start, sink, demand, fraction)
            with TemporaryDirectory() as tmp:
                verify(db, solve(db, Path(tmp)), start, sink, demand, fraction)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("source")
    parser.add_argument("sink")
    parser.add_argument(
        "--demand", type=float, default=100_000, help="tonnes of methanol per year"
    )
    args = parser.parse_args()
    validate(args.database, args.source, args.sink, args.demand)
