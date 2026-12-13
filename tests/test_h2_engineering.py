import numpy as np
import openpyxl
import pandas as pd
import pytest

from geocanoe.costs.pipelines.h2.capacity_costs import run_h2_pipeline_cost_build
from geocanoe.costs.pipelines.h2.engineering import (
    calculate_costs,
    load_config,
    normalized_costs,
    verify_workbook,
)
from geocanoe.paths import find_project_root


def test_independent_python_model_matches_pinned_excel():
    config = load_config()
    report = verify_workbook(config, find_project_root() / config["reference_workbook"])
    assert len(report) == 507
    assert report.passed.all(), report.loc[~report.passed].to_string()
    assert set(report.diameter_in) == set(config["diameters_in"])


def test_no_row_removes_row_and_dependent_indirect_capex_only():
    config = load_config()
    baseline = calculate_costs(config, "greenfield")
    row = calculate_costs(config, "no_row_capex")
    e = config["economics"]
    conversion = e["gdp_2020"] / e["gdp_2009"] / e["usd_per_cad"]
    expected_reduction = (
        baseline.row_usd2009_per_km
        * (1 + config["pipeline"]["indirect_capex_fraction"])
        * conversion
    )
    np.testing.assert_allclose(
        baseline.total_capex_cad2020_per_km - row.total_capex_cad2020_per_km,
        expected_reduction,
    )
    assert row.row_usd2009_per_km.eq(0).all()
    assert row.total_capex_cad2020_per_km.gt(0).all()
    for name in (
        "capacity_t_h2_per_year",
        "compressor_capex_cad2020_per_km",
        "electricity_kwh_per_kg",
        "total_fixed_opex_cad2020_per_year_per_km",
        "total_variable_opex_cad2020_per_year_per_km",
    ):
        pd.testing.assert_series_equal(baseline[name], row[name])


def test_partial_row_fraction_interpolates_capex():
    config = load_config()
    config["variants"]["partial"] = {
        "row_cost_fraction": 0.5,
        "recalculate_fixed_opex": False,
    }
    full = calculate_costs(config, "greenfield")
    zero = calculate_costs(config, "no_row_capex")
    half = calculate_costs(config, "partial")
    np.testing.assert_allclose(
        half.total_capex_cad2020_per_km,
        (full.total_capex_cad2020_per_km + zero.total_capex_cad2020_per_km) / 2,
    )


def test_opex_recosting_is_explicit():
    config = load_config()
    baseline = calculate_costs(config)
    config["variants"]["no_row_capex"]["recalculate_fixed_opex"] = True
    row = calculate_costs(config, "no_row_capex")
    assert (
        row.total_fixed_opex_cad2020_per_year_per_km
        < baseline.total_fixed_opex_cad2020_per_year_per_km
    ).all()
    np.testing.assert_array_equal(
        row.total_variable_opex_cad2020_per_year_per_km,
        baseline.total_variable_opex_cad2020_per_year_per_km,
    )


def test_zero_elevation_has_finite_hydraulics():
    config = load_config()
    config["pipeline"]["outlet_elevation_m"] = config["pipeline"]["inlet_elevation_m"]
    result = calculate_costs(config)
    assert result.equivalent_length_km.eq(config["pipeline"]["segment_length_km"]).all()
    assert np.isfinite(result.total_capex_cad2020_per_km).all()


def test_runtime_does_not_read_excel(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Runtime opened Excel")

    monkeypatch.setattr(openpyxl, "load_workbook", forbidden)
    destination = tmp_path / "costs.csv"
    actual = run_h2_pipeline_cost_build(output_path=destination)
    pd.testing.assert_frame_equal(actual, normalized_costs(load_config()))
    assert (tmp_path / "variants/no_row_capex/costs.csv").is_file()
    assert (tmp_path / "h2_engineering_manifest.json").is_file()


def test_changed_reference_rejected(tmp_path):
    workbook = tmp_path / "changed.xlsx"
    workbook.write_bytes(b"changed source")
    with pytest.raises(ValueError, match="SHA256"):
        verify_workbook(load_config(), workbook)


def test_fixed_csvs_precede_silver_and_reject_tampering(tmp_path, monkeypatch):
    from geocanoe.costs.pipelines.h2 import engineering
    config = tmp_path / "model.toml"
    config.write_bytes(engineering.default_config_path().read_bytes())
    with pytest.raises(FileNotFoundError, match="Prepare fixed"):
        engineering.load_controlled_tables(config)
    prepared = engineering.prepare_controlled_tables(config)
    monkeypatch.setattr(engineering, "calculate_costs", lambda *a, **k: pytest.fail("Silver evaluated engineering model"))
    output = engineering.build_cost_tables(tmp_path / "silver/costs.csv", config)
    assert len(output) == 13
    with (prepared / "no_row_capex_capacity_costs.csv").open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        engineering.load_controlled_tables(config)


def test_verifier_reports_engineering_changes():
    config = load_config()
    config["pipeline"]["outside_diameter_wall_factor"] = 2
    report = verify_workbook(config, find_project_root() / config["reference_workbook"])
    assert not report.passed.all()
    assert not report.loc[report.field.eq("total_capex_cad2020_per_km"), "passed"].any()


def test_row_variant_fits_independent_eos_curve(tmp_path):
    from geocanoe.costs.pipelines.h2.cost_models import build_h2_pipeline_cost_models

    curves = []
    for variant in ("greenfield", "no_row_capex"):
        source = tmp_path / f"{variant}.csv"
        normalized_costs(load_config(), variant).to_csv(source, index=False)
        _, _, eos, _ = build_h2_pipeline_cost_models(
            source,
            tmp_path / f"{variant}_selection.csv",
            tmp_path / f"{variant}_eos.csv",
            tmp_path / f"{variant}_opex.csv",
        )
        curves.append(eos)
    numeric = [
        name
        for name in curves[0]
        if "cost" in name and pd.api.types.is_numeric_dtype(curves[0][name])
    ]
    assert numeric
    for name in numeric:
        assert (curves[1][name] <= curves[0][name]).all()


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("pipeline", "segment_length_km", 0),
        ("pipeline", "friction_factor", -1),
        ("compressor", "motor_efficiency", 1.1),
        ("compressor", "maximum_stage_ratio", 1),
        ("economics", "usd_per_cad", float("nan")),
    ],
)
def test_invalid_toml_assumptions_rejected(tmp_path, section, key, value):
    import tomlkit
    from geocanoe.costs.pipelines.h2.engineering import default_config_path

    doc = tomlkit.parse(default_config_path().read_text(encoding="utf-8"))
    doc[section][key] = value
    path = tmp_path / "invalid.toml"
    path.write_text(tomlkit.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(path)
