"""Independent paper targets and Bronze cost model contracts."""

import hashlib
import json
import sys

import numpy as np
import pandas as pd
import pytest

from geocanoe.costs.pipelines.co2.engineering import (
    SECONDS,
    Segment,
    calculate_costs,
    default_config_path,
    load_config,
)
from geocanoe.costs.pipelines.co2.study import (
    design,
    figure3,
    prepare_controlled_tables,
    reproduction,
)
from geocanoe.costs.economics import conversion_basis


def test_joint_preparation_reproduces_silver_inputs_from_empty_directories(tmp_path, monkeypatch):
    from geocanoe.costs.pipelines import prepare, prepared
    from geocanoe.costs.pipelines.co2 import silver
    from geocanoe.costs.pipelines.h2 import engineering as h2

    original = {"h2": h2.default_config_path(), "co2": default_config_path()}
    monkeypatch.setattr(sys, "argv", ["prepare"])

    def generate(root):
        root.mkdir()
        paths = {fuel: root / src.name for fuel, src in original.items()}
        for fuel, path in paths.items():
            path.write_bytes(original[fuel].read_bytes())
        workbook_config = h2.workbook_config_path()
        (root / workbook_config.name).write_bytes(workbook_config.read_bytes())
        with monkeypatch.context() as patch:
            patch.setattr(h2, "default_config_path", lambda: paths["h2"])
            patch.setattr(prepare.study, "default_config_path", lambda: paths["co2"])
            with pytest.raises(FileNotFoundError):
                silver.load_baseline(paths["co2"])
            with pytest.raises(FileNotFoundError):
                h2.load_controlled_tables(paths["h2"])
            assert not (root / "prepared").exists()
            prepare.main()
            h2.load_controlled_tables(paths["h2"])
            silver.load_baseline(paths["co2"])

        manifests = {}
        for fuel, expected in (("h2", 4), ("co2", 8)):
            folder = root / "prepared" / "current" / fuel
            manifest = prepared.verify(folder, paths[fuel])
            assert len(manifest["files"]) == expected
            assert set(manifest["files"]) == {p.name for p in folder.glob("*.csv")}
            manifest.pop("prepared_utc")
            manifests[fuel] = manifest
        return manifests

    assert generate(tmp_path / "first") == generate(tmp_path / "second")


def test_midwest_tables_2_and_3():
    result = reproduction(load_config())
    assert result["required_id_m"] == pytest.approx(0.38, abs=0.005)
    assert result["nps"] == 16
    assert result["selected_id_m"] == pytest.approx(0.39, abs=0.005)
    assert 10.3 < result["actual_outlet_mpa"] < 13.79
    assert result["levelized_usd2004_per_t"] == pytest.approx(1.16, abs=0.005)
    parts = result["components_usd2004_per_t"]
    assert parts == pytest.approx(
        dict(
            material=0.20,
            construction_labor=0.54,
            row=0.10,
            miscellaneous=0.24,
            om=0.07,
        ),
        abs=0.005001,
    )
    # Table 1 regional log10 effects applied to unrounded Midwest costs.
    costs = np.array(
        [parts[k] for k in ("material", "construction_labor", "row", "miscellaneous")]
    )
    effects = np.array(
        [
            [0, 0.075, 0, 0.145],
            [0.074, 0, 0, 0.132],
            [0, -0.216, 0, 0],
            [0, 0, 0, -0.377],
            [0, -0.187, -0.382, -0.369],
        ]
    )
    assert (10**effects - 1) @ costs == pytest.approx(
        [0.20, 0.12, -0.21, -0.14, -0.39], abs=0.005
    )


def test_figure3_transitions():
    checks = list(figure3(load_config()))
    assert len(checks) == 13
    assert max(abs(row["error_km"]) for row in checks) < 2


def test_round_trip_and_pressure_limits():
    cfg = load_config()
    p = cfg["pipeline"]
    for pin, pout in cfg["study"]["pressures_mpa"].values():
        seg = Segment.create(p, 250, pin, pout)
        table = calculate_costs(cfg, 250, pin, pout)
        assert table.capacity_t_co2_per_year.is_monotonic_increasing
        for row in table.itertuples():
            flow = row.capacity_t_co2_per_year * 1000 / SECONDS
            assert seg.solve(flow_kg_s=flow) == pytest.approx(
                row.inner_diameter_m, rel=1e-9
            )
    for args in [(0, 13, 10), (100, 16, 10), (100, 13, 8), (100, 10, 10)]:
        with pytest.raises(ValueError):
            Segment.create(p, *args)
    with pytest.raises(ValueError, match="head"):
        Segment.create(dict(p, elevation_gain_m=500), 100, 13.79, 10.3)
    assert not design(cfg, calculate_costs(cfg, 500, 12, 10.3), 10)["feasible"]


def test_shared_economics_and_bundle(tmp_path):
    path = tmp_path / "co2_pipeline.toml"
    path.write_bytes(default_config_path().read_bytes())
    folder = prepare_controlled_tables(path)
    from geocanoe.costs.pipelines.co2.silver import run_co2_pipeline_build

    silver = tmp_path / "silver"
    result = run_co2_pipeline_build(silver, path)
    assert result["baseline"] == dict(
        case="B", length_km=100, pressures_mpa=[13.79, 10.3]
    )
    assert not result["gold_enabled"]
    eos = pd.read_csv(silver / "co2_pipeline_eos_template.csv")
    reduced_eos = pd.read_csv(
        silver / "variants/no_row_capex/co2_pipeline_eos_template.csv"
    )
    assert eos.tech_or_group.eq("CO2_PIPE").all()
    assert eos.capacity_upper.iloc[-1] == pytest.approx(26889303.68)
    assert eos.capacity_upper.equals(reduced_eos.capacity_upper)
    assert (reduced_eos.cost_upper_per_km < eos.cost_upper_per_km).all()
    om = pd.read_csv(silver / "co2_pipeline_fixed_om.csv")
    assert om.fixed_om_cad2020_per_year_per_km.iloc[0] == pytest.approx(3250 * 1.30152024 * 104.3 / 78.9)
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    green = pd.read_csv(folder / "greenfield_components.csv")
    reduced = pd.read_csv(folder / "no_row_capex_components.csv")
    assert len(green) == 588
    fx = conversion_basis("USD", 2004)["multiplier"]
    assert fx == pytest.approx(1.30152024 * 104.3 / 78.9)
    np.testing.assert_allclose(
        green.capex_usd2004 * fx / green.length_km, green.capex_cad2020_per_km
    )
    np.testing.assert_allclose(green.fixed_om_cad2020_per_year_per_km, 3250 * fx)
    np.testing.assert_allclose(
        green.capex_cad2020_per_km - green.row_cad2020_per_km,
        reduced.capex_cad2020_per_km,
    )
    assert green.capacity_t_co2_per_year.equals(reduced.capacity_t_co2_per_year)
    comp = pd.read_csv(folder / "comparison_cad2020_per_km.csv")
    np.testing.assert_allclose(
        comp.installed,
        comp.material + comp.construction_labor + comp.row + comp.miscellaneous,
    )
    np.testing.assert_allclose(
        comp.total, comp.installed + comp.indirect_addition + comp.compressor
    )
    assert set(comp.method) == {"shared_policy", "workbook_reproduction"}
    designs = pd.read_csv(folder / "designs.csv")
    assert len(designs) == 168 and designs.feasible.sum() == 167
    assert designs.ref_100km_capex_error_pct.abs().mean() == pytest.approx(
        5.3, abs=0.05
    )
    (folder / "designs.csv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        run_co2_pipeline_build(silver, path)
    with pytest.raises(ValueError, match="Conflicting"):
        prepare_controlled_tables(path)
