import json
from datetime import datetime, timedelta

import numpy as np
import openpyxl
import pandas as pd
import pytest

from geocanoe.costs.economics import conversion_basis
from geocanoe.costs.pipelines.h2.capacity_costs import run_h2_pipeline_cost_build
from geocanoe.costs.pipelines.h2.engineering import (
    calculate_costs,
    compressor_units,
    load_config,
    normalized_costs,
    verify_workbook,
    workbook_config_path,
)
from geocanoe.paths import find_project_root


def test_one_timestamped_h2_dataset_per_profile(tmp_path):
    from geocanoe.costs.pipelines.h2 import engineering

    path = tmp_path / "h2_pipeline.toml"
    path.write_bytes(engineering.default_config_path().read_bytes())
    folder = engineering.prepare_controlled_tables(path)
    assert folder == tmp_path / "prepared/current/h2"
    initial = (folder / "manifest.json").read_bytes()
    timestamp = datetime.fromisoformat(json.loads(initial)["prepared_utc"])
    assert timestamp.utcoffset() == timedelta(0)
    assert engineering.prepare_controlled_tables(path) == folder
    assert (folder / "manifest.json").read_bytes() == initial
    version = json.loads(initial)["model_version"].encode()
    path.write_bytes(path.read_bytes().replace(version, version + b"_review"))
    assert engineering.prepare_controlled_tables(path) == folder
    assert (folder / "manifest.json").read_bytes() != initial
    assert list((tmp_path / "prepared").iterdir()) == [folder.parent]
    assert "prepared" not in engineering.controlled_model_dir(workbook_config_path()).parts


def test_production_uses_native_components_and_preserves_hydraulics():
    production = load_config()
    validation = load_config(workbook_config_path())
    assert production["economics"]["method"] == "shared_policy"
    assert validation["economics"]["method"] == "workbook_reproduction"
    pipe = conversion_basis("USD", 2009)["multiplier"]
    comp = conversion_basis("CAD", 2019)["multiplier"]
    for variant in production["variants"]:
        df = calculate_costs(production, variant)
        old = calculate_costs(validation, variant)
        pd.testing.assert_series_equal(
            df.capacity_t_h2_per_year, old.capacity_t_h2_per_year
        )
        np.testing.assert_allclose(
            df.total_capex_cad2020_per_km,
            df.pipeline_tci_usd2009_per_km * pipe
            + df.compressor_tci_cad2019_per_km * comp,
        )
        np.testing.assert_allclose(
            df.design_fixed_opex_cad2020_per_year_per_km,
            df.pipeline_fixed_usd2009_per_year_per_km * pipe
            + (
                df.compressor_fixed_cad2019_per_year_per_km
                + (df.pipeline_labor_cad2019 + df.compressor_labor_cad2019)
                / df.cost_length_km
            )
            * comp,
        )
        np.testing.assert_allclose(
            df.design_variable_opex_cad2020_per_year_per_km,
            df.electricity_cost_cad2019_per_year * comp / df.cost_length_km,
        )


@pytest.mark.parametrize(
    "kw, count, last",
    [
        (1000, 1, 1000),
        (16000, 1, 16000),
        (16001, 2, 1),
        (32000, 2, 16000),
        (111659.98, 7, 15659.98),
    ],
)
def test_transmission_units(kw, count, last):
    units, residual, cost = compressor_units(kw, load_config()["compressor"])
    assert units == count
    assert residual == pytest.approx(last)
    assert cost == pytest.approx(3083.3 * ((count - 1) * 16000**0.8335 + last**0.8335))
    if count == 7:
        # Pipeline Table 6.5 prints station power to two decimals.
        assert cost == pytest.approx(68729872.65, abs=3)


def test_transition_accelerator_design_costs():
    df = calculate_costs(load_config())
    assert df.isentropic_efficiency.eq(0.80).all()
    assert df.cost_length_km.eq(250).all()
    assert df.last_unit_rated_kw.between(0, 16000, inclusive="right").all()
    np.testing.assert_allclose(
        df.compressor_rated_kw,
        (df.compressor_unit_count - 1) * 16000 + df.last_unit_rated_kw,
    )
    np.testing.assert_allclose(
        df.outside_diameter_mm, df.inner_diameter_mm + 2 * df.wall_thickness_mm
    )
    np.testing.assert_allclose(
        df.pipeline_labor_hours, 8320 * (df.capacity_kg_per_day / 100000) ** 0.25
    )
    np.testing.assert_allclose(
        df.compressor_fixed_cad2019_per_year_per_km,
        (0.04 * df.compressor_installed_cad2019 + 0.021 * df.compressor_tci_cad2019)
        / 250,
    )
    np.testing.assert_allclose(
        df.design_fixed_opex_cad2020_per_year_per_km,
        df.total_fixed_opex_cad2020_per_year_per_km,
    )


def test_independent_python_model_matches_pinned_excel():
    config = load_config(workbook_config_path())
    report = verify_workbook(config, find_project_root() / config["reference_workbook"])
    assert len(report) == 507
    assert report.passed.all(), report.loc[~report.passed].to_string()
    assert config["economics"]["method"] == "workbook_reproduction"
    assert set(report.diameter_in) == set(config["diameters_in"])


def test_no_row_removes_row_and_dependent_indirect_capex_only():
    config = load_config()
    baseline = calculate_costs(config, "greenfield")
    row = calculate_costs(config, "no_row_capex")
    conversion = conversion_basis("USD", 2009)["multiplier"]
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

    from geocanoe.costs.pipelines.h2 import capacity_costs, engineering

    monkeypatch.setattr(openpyxl, "load_workbook", forbidden)
    config = tmp_path / "h2_pipeline.toml"
    config.write_bytes(engineering.default_config_path().read_bytes())
    monkeypatch.setattr(capacity_costs, "default_engineering_config_path", lambda root: config)
    engineering.prepare_controlled_tables(config)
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
    manifest_path = prepared / "manifest.json"
    original = manifest_path.read_bytes()
    manifest = json.loads(original)
    manifest["shared_policy"]["pipe"]["multiplier"] = 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="economic basis"):
        engineering.load_controlled_tables(config)
    manifest_path.write_bytes(original)
    monkeypatch.setattr(
        engineering,
        "calculate_costs",
        lambda *a, **k: pytest.fail("Silver evaluated engineering model"),
    )
    output = engineering.build_cost_tables(tmp_path / "silver/costs.csv", config)
    assert len(output) == 13
    with (prepared / "no_row_capex_capacity_costs.csv").open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        engineering.load_controlled_tables(config)


def test_verifier_reports_engineering_changes():
    config = load_config(workbook_config_path())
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
        ("compressor", "maximum_unit_kw", 0),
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
