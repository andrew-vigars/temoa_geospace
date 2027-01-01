from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest

import geocanoe.schema.build as schema_build
from geocanoe.config import load_geospatial_build_config, load_model_config
from geocanoe.schema.build import (
    CanonicalLinks,
    ResolvedSchemaConfig,
    TechSpecs,
    assign_eos_investment_curve_to_regions,
    attach_pipeline_cost_distances,
    build_canonical_links,
    build_eos_investment_curve,
    build_generalized_pipeline_eos_investment_curves,
    build_generalized_pipeline_opex_rows,
    build_transport_costvariable,
    build_transport_efficiency,
    build_tech_specs,
    build_schema_fingerprint,
    clear_output_tables,
    load_empty_temoa_v4_tables,
    rebuild_capacity_limits,
    rebuild_demand,
    rebuild_node_costs,
    rebuild_static_supporting_tables,
    rebuild_storage_activity_limit,
    rebuild_storage_efficiency,
    select_basemap_stem_for_resolution,
    select_enabled_transport_tech_specs,
    select_storage_eligible_regions,
    stack_pipeline_eos_template,
    validate_storage_capacity_bound_setting,
    validate_gasoline_demand_region_coverage,
    validate_generalized_pipeline_cost_layer,
    validate_storage_region_coverage,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_backup_gasoline_costs_are_limited_to_demand_regions() -> None:
    tables = load_empty_temoa_v4_tables()
    site_attributes = pd.DataFrame(
        {
            "region": ["R0", "R1", "R2"],
            "demand": [0.0, 10.0, 0.0],
            "LCOE": [1.0, 2.0, 3.0],
            "co2_cost": [4.0, 5.0, 6.0],
            "province": ["ON", "ON", "ON"],
        }
    )

    prices = pd.DataFrame([dict(
        province="ON", period=2025, period_end=2050, price_year=2050,
        cost=957.54, units="CAD2020/t gasoline", source_series_id="test",
        price_boundary="us_sector_delivered_including_embedded_taxes",
        status="normalized_with_explicit_assumptions", is_territorial_proxy=False,
    )])
    rebuild_node_costs(tables, site_attributes, model_period=2025,
                       gasoline_prices=prices, model_end_year=2050)

    node_costs = tables["cost_variable"]
    assert node_costs.loc[node_costs.tech.eq("GSL_BACKUP"), "cost"].tolist() == [957.54]
    assert node_costs.loc[node_costs.tech.eq("GSL_BACKUP"), "units"].tolist() == ["CAD2020/t gasoline"]
    assert set(node_costs.loc[node_costs["tech"] == "GSL_BACKUP", "region"]) == {
        "R1"
    }
    assert set(node_costs.loc[node_costs["tech"] == "ELC_GEN", "region"]) == {
        "R0",
        "R1",
        "R2",
    }
    assert set(node_costs.loc[node_costs["tech"] == "CO2_CAP", "region"]) == {
        "R0",
        "R1",
        "R2",
    }


def test_active_registry_flags_conserve_intermediates() -> None:
    from geocanoe.registry import Registry
    from geocanoe.schema.build import COMMODITIES_PATH

    active_path = Registry().resolve_path("commodities")
    assert active_path == COMMODITIES_PATH
    assert active_path.name == "commodities.csv"
    registry = pd.read_csv(active_path).set_index("name")
    assert registry.loc[["h2", "ch3oh", "gsl", "elc", "co2_raw"], "flag"].eq("a").all()
    assert set(registry.index[registry.flag.eq("wa")]) == {"co2_stored", "co2_released"}
    assert registry.loc[["co2_facility_emission", "co2_fallback_emission"], "flag"].eq("e").all()

    assert registry.loc["co2", "flag"] == "a"
    assert registry.loc["co2_stored", "flag"] == "wa"


def test_schema_fingerprint_tracks_effective_model_settings(
    tmp_path: Path,
) -> None:
    build_config = load_geospatial_build_config(
        PROJECT_ROOT / "config" / "build_profiles" / "sample_build_profile.toml"
    )
    baseline = load_model_config(
        PROJECT_ROOT / "registry" / "model.toml",
        PROJECT_ROOT / "registry" / "scenarios" / "baseline.toml",
    )
    alternate_path = tmp_path / "required-storage.toml"
    alternate_path.write_text(
        """[scenario]
id = "required-storage"

[storage]
requirement = "minimum_cumulative_activity"
minimum_cumulative_activity = 7_500_000_000
""",
        encoding="utf-8",
    )
    alternate = load_model_config(
        PROJECT_ROOT / "registry" / "model.toml",
        alternate_path,
    )
    weighted_path = tmp_path / "weighted-pipeline.toml"
    weighted_path.write_text(
        """[scenario]
id = "weighted-pipeline"

[pipeline_costs]
impedance_scope = "all_km_dependent"
""",
        encoding="utf-8",
    )
    weighted = load_model_config(
        PROJECT_ROOT / "registry" / "model.toml",
        weighted_path,
    )
    stacked_path = tmp_path / "stacked-pipeline.toml"
    stacked_path.write_text(
        """[scenario]
id = "stacked-pipeline"

[pipeline_costs.eos_stack_counts]
CO2_PIPE = 3
""",
        encoding="utf-8",
    )
    stacked = load_model_config(
        PROJECT_ROOT / "registry" / "model.toml",
        stacked_path,
    )

    baseline_hash = build_schema_fingerprint(
        build_config,
        baseline,
        "sample_basemap_50km_centroid",
    )
    assert len(baseline_hash) == 8
    assert baseline_hash == build_schema_fingerprint(
        build_config,
        baseline,
        "sample_basemap_50km_centroid",
    )
    assert baseline_hash != build_schema_fingerprint(
        build_config,
        alternate,
        "sample_basemap_50km_centroid",
    )
    assert baseline_hash != build_schema_fingerprint(
        build_config,
        weighted,
        "sample_basemap_50km_centroid",
    )
    assert baseline_hash != build_schema_fingerprint(
        build_config,
        stacked,
        "sample_basemap_50km_centroid",
    )
    assert baseline_hash != build_schema_fingerprint(
        build_config,
        baseline,
        "sample_basemap_50km_centroid",
        implementation_digest="different-backend-state",
    )


def write_sample_basemap(path: Path, resolution: float) -> None:
    basemap = gpd.GeoDataFrame(
        {
            "study_area": ["provinces_only"],
            "grid_type": ["projected"],
            "resolution": [resolution],
            "resolution_unit": ["km"],
            "keep_method": ["centroid"],
        },
        geometry=gpd.points_from_xy([0.0], [0.0]),
        crs="EPSG:3347",
    )
    basemap.to_file(path, driver="GPKG")


def test_basemap_selection_matches_configured_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(schema_build, "PROCESSED_BASEMAPS", tmp_path)
    write_sample_basemap(
        tmp_path / "provinces_only_basemap_50km_centroid.gpkg",
        resolution=50.0,
    )
    build_config = load_geospatial_build_config(
        PROJECT_ROOT / "config" / "build_profiles" / "sample_build_profile.toml"
    )
    model_config = load_model_config(
        PROJECT_ROOT / "registry" / "model.toml",
        PROJECT_ROOT / "registry" / "scenarios" / "baseline.toml",
    )

    from dataclasses import replace
    model_config = replace(model_config, basemap=replace(model_config.basemap, resolution=50.0))
    basemap_stem = select_basemap_stem_for_resolution(build_config, model_config)

    assert build_config.basemaps.projected_resolutions_km == (50.0,)
    assert basemap_stem == "provinces_only_basemap_50km_centroid"


def test_basemap_selection_rejects_ungenerated_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed_basemaps = tmp_path / "basemaps"
    processed_basemaps.mkdir()
    monkeypatch.setattr(schema_build, "PROCESSED_BASEMAPS", processed_basemaps)
    write_sample_basemap(
        processed_basemaps / "provinces_only_basemap_50km_centroid.gpkg",
        resolution=50.0,
    )
    build_config = load_geospatial_build_config(
        PROJECT_ROOT / "config" / "build_profiles" / "sample_build_profile.toml"
    )
    scenario_path = tmp_path / "unavailable-resolution.toml"
    scenario_path.write_text(
        """[scenario]
id = "bad-resolution"

[basemap]
grid_type = "projected"
resolution = 999
""",
        encoding="utf-8",
    )
    model_config = load_model_config(
        PROJECT_ROOT / "registry" / "model.toml",
        scenario_path,
    )

    with pytest.raises(ValueError, match="No processed basemap matches"):
        select_basemap_stem_for_resolution(build_config, model_config)


def test_eos_investment_curve_is_contiguous_and_monotonic() -> None:
    curve = build_eos_investment_curve("ELC_TRANS", resolution=5, spacing="linear")

    assert len(curve) == 4
    assert curve.iloc[0]["capacity_lower"] == 0
    assert np.allclose(curve["capacity_upper"].iloc[:-1], curve["capacity_lower"].iloc[1:])
    assert np.allclose(
        curve["cost_upper"].iloc[:-1],
        curve["cost_lower"].iloc[1:],
    )
    assert (curve["capacity_upper"] > curve["capacity_lower"]).all()
    assert (curve["cost_upper"] > curve["cost_lower"]).all()


@pytest.mark.parametrize(
    ("technology", "resolution", "spacing", "message"),
    [
        ("UNKNOWN", 5, "linear", "Missing EOS investment cost parameters"),
        ("ELC_TRANS", 1, "linear", "at least 2"),
        ("ELC_TRANS", 5, "quadratic", "must be 'log' or 'linear'"),
    ],
)
def test_eos_investment_curve_rejects_invalid_requests(
    technology: str,
    resolution: int,
    spacing: str,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        build_eos_investment_curve(technology, resolution=resolution, spacing=spacing)


def test_eos_region_assignment_scales_cost_by_distance() -> None:
    assigned = assign_eos_investment_curve_to_regions(
        pd.Series(["R0-R1", "R1-R2"]),
        "ELC_TRANS",
        pd.Series([1.0, 2.0]),
    )
    first = assigned.loc[assigned["region"] == "R0-R1"].reset_index(drop=True)
    second = assigned.loc[assigned["region"] == "R1-R2"].reset_index(drop=True)

    assert len(first) == len(second)
    assert np.allclose(second["cost_upper"], first["cost_upper"] * 2)
    assert np.allclose(second["capacity_upper"], first["capacity_upper"])


def test_transport_tables_expand_links_by_technology() -> None:
    links = pd.DataFrame(
        {
            "canoe_region": ["R0-R1", "R1-R2"],
            "distance_km": [10.0, 20.0],
        }
    )
    specs = pd.DataFrame(
        {
            "tech": ["TRUCK_A", "TRUCK_B"],
            "input_comm": ["fuel", "fuel"],
            "output_comm": ["fuel", "fuel"],
            "cost_per_km": [2.0, 3.0],
            "intercept_cost_per_km": [1.0, 4.0],
        }
    )

    efficiency = build_transport_efficiency(links, specs, "test", 2025)
    costs = build_transport_costvariable(links, specs, "test", 2025)

    assert len(efficiency) == 4
    assert len(costs) == 4
    assert set(efficiency["region"]) == {"R0-R1", "R1-R2"}
    assert set(efficiency["vintage"]) == {2025}
    assert set(costs["period"]) == {2025}
    assert set(costs["vintage"]) == {2025}
    assert costs.loc[
        (costs["region"] == "R1-R2") & (costs["tech"] == "TRUCK_B"),
        "cost",
    ].item() == 64.0


def test_transport_master_switches_select_modes_independently() -> None:
    raw = pd.read_csv(PROJECT_ROOT / "registry" / "transport_techs.csv")
    all_specs = build_tech_specs(raw)

    roads_only = select_enabled_transport_tech_specs(
        all_specs,
        roads_enabled=True,
        pipelines_enabled=False,
    )
    pipelines_only = select_enabled_transport_tech_specs(
        all_specs,
        roads_enabled=False,
        pipelines_enabled=True,
    )
    neither = select_enabled_transport_tech_specs(
        all_specs,
        roads_enabled=False,
        pipelines_enabled=False,
    )

    assert roads_only.truck_techs == all_specs.truck_techs
    assert not roads_only.pipe_techs
    assert pipelines_only.pipe_techs == all_specs.pipe_techs
    assert not pipelines_only.truck_techs
    assert not neither.pipe_techs
    assert not neither.truck_techs
    assert not roads_only.trans_techs
    assert not pipelines_only.trans_techs
    assert not neither.trans_techs


@pytest.mark.parametrize("roads_enabled", [True, False])
def test_local_hydrogen_filters_transport_and_inherited_rows(roads_enabled: bool) -> None:
    all_specs = build_tech_specs(pd.read_csv(PROJECT_ROOT / "registry" / "transport_techs.csv"))
    specs = select_enabled_transport_tech_specs(
        all_specs,
        roads_enabled=roads_enabled,
        pipelines_enabled=True,
        disabled_technologies=("H2_PIPE", "H2_TRUCK"),
        transmission_enabled=True,
    )
    assert specs.pipe_techs == all_specs.pipe_techs - {"H2_PIPE"}
    assert specs.truck_techs == (all_specs.truck_techs - {"H2_TRUCK"} if roads_enabled else set())
    assert specs.trans_techs == all_specs.trans_techs
    links = pd.DataFrame({"canoe_region": ["R0-R1"], "distance_km": [10.0]})
    efficiency = build_transport_efficiency(links, specs.pipeline_tech_specs, "test", 2025)
    assert "H2_PIPE" not in set(efficiency["tech"])
    tables = {
        "efficiency": pd.DataFrame({"tech": ["H2_PIPE", "H2_TRUCK", "H2_PLANT"]}),
        "cost_invest_eos": pd.DataFrame({"tech_or_group": ["H2_PIPE", "METOH_PIPE"]}),
    }
    schema_build.remove_disabled_transport_technologies(tables, all_specs.transport_techs - specs.transport_techs)
    assert list(tables["efficiency"]["tech"]) == ["H2_PLANT"]
    assert list(tables["cost_invest_eos"]["tech_or_group"]) == ["METOH_PIPE"]


def test_unknown_disabled_transport_technology_is_rejected() -> None:
    specs = build_tech_specs(pd.read_csv(PROJECT_ROOT / "registry" / "transport_techs.csv"))
    with pytest.raises(ValueError, match="unknown transport"):
        select_enabled_transport_tech_specs(
            specs, roads_enabled=True, pipelines_enabled=True,
            disabled_technologies=("H2_PIP",),
        )


def test_transport_costs_reject_nonpositive_distance() -> None:
    links = pd.DataFrame(
        {"canoe_region": ["R0-R1"], "distance_km": [0.0]}
    )
    specs = pd.DataFrame(
        {
            "tech": ["TRUCK"],
            "cost_per_km": [1.0],
            "intercept_cost_per_km": [0.0],
        }
    )

    with pytest.raises(AssertionError):
        build_transport_costvariable(links, specs, "test", 2025)


def _pipeline_graph_edges() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "edge_region": ["R0-R1", "R1-R0"],
            "region_from": ["R0", "R1"],
            "region_to": ["R1", "R0"],
            "distance_km": [10.0, 10.0],
        }
    )


def _pipeline_impedance() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "edge_region": ["R0-R1", "R1-R0"],
            "region_from": ["R0", "R1"],
            "region_to": ["R1", "R0"],
            "physical_distance_km": [10.0, 10.0],
            "effective_distance_km": [15.0, 15.0],
            "cost_distance_multiplier": [1.5, 1.5],
        }
    )


@pytest.mark.parametrize(
    ("scope", "expected_capex", "expected_fixed_opex", "expected_variable_opex"),
    [
        ("none", 10.0, 10.0, 10.0),
        ("eos_capex_only", 15.0, 10.0, 10.0),
        ("all_km_dependent", 15.0, 15.0, 15.0),
    ],
)
def test_pipeline_impedance_scope_selects_cost_distances(
    scope: str,
    expected_capex: float,
    expected_fixed_opex: float,
    expected_variable_opex: float,
) -> None:
    impedance = None if scope == "none" else _pipeline_impedance()

    links = attach_pipeline_cost_distances(
        _pipeline_graph_edges(),
        impedance,
        scope,
    )

    assert links["distance_km"].eq(10.0).all()
    assert links["pipeline_capex_distance_km"].eq(expected_capex).all()
    assert links["pipeline_fixed_opex_distance_km"].eq(expected_fixed_opex).all()
    assert links["pipeline_variable_opex_distance_km"].eq(
        expected_variable_opex
    ).all()


def test_pipeline_impedance_requires_exact_edge_coverage() -> None:
    impedance = _pipeline_impedance().iloc[:1].copy()

    with pytest.raises(ValueError, match="does not exactly cover"):
        attach_pipeline_cost_distances(
            _pipeline_graph_edges(),
            impedance,
            "eos_capex_only",
        )


def test_pipeline_eos_and_opex_use_separate_cost_distances() -> None:
    links = attach_pipeline_cost_distances(
        _pipeline_graph_edges(),
        _pipeline_impedance(),
        "all_km_dependent",
    )
    links["canoe_region"] = links["edge_region"]
    tech_specs = pd.DataFrame({"tech": ["H2_PIPE"]})
    eos_template = pd.DataFrame(
        {
            "tech_or_group": ["H2_PIPE"],
            "segment": [0],
            "capacity_lower": [0.0],
            "capacity_upper": [100.0],
            "cost_lower_per_km": [0.0],
            "cost_upper_per_km": [2.0],
        }
    )
    opex_coefficients = pd.DataFrame(
        {
            "technology": ["H2_PIPE", "H2_PIPE"],
            "cost_type": ["fixed_opex", "variable_opex"],
            "coefficient_per_km": [3.0, 4.0],
            "intercept_cost": [0.0, 0.0],
            "data_id": ["GEO001", "GEO001"],
        }
    )

    eos_rows = build_generalized_pipeline_eos_investment_curves(
        links,
        tech_specs,
        eos_template,
    )
    fixed, variable = build_generalized_pipeline_opex_rows(
        links,
        tech_specs,
        opex_coefficients,
        2025,
        impedance_scope="all_km_dependent",
    )
    transmission = build_transport_costvariable(
        links,
        pd.DataFrame(
            {
                "tech": ["ELC_TRANS"],
                "cost_per_km": [2.0],
                "intercept_cost_per_km": [0.0],
            }
        ),
        "physical transmission distance",
        2025,
    )

    assert len(eos_rows) == 1
    assert eos_rows["region"].tolist() == ["R0-R1"]
    assert eos_rows["cost_upper"].eq(30.0).all()
    assert fixed["region"].tolist() == ["R0-R1"]
    assert fixed["cost"].sum() == 45.0
    assert set(variable["region"]) == {"R0-R1", "R1-R0"}
    assert variable["cost"].eq(60.0).all()
    assert transmission["cost"].eq(20.0).all()


def test_pipeline_eos_template_stacks_complete_curves_contiguously() -> None:
    template = pd.DataFrame(
        {
            "tech_or_group": ["H2_PIPE", "H2_PIPE"],
            "segment": [0, 1],
            "capacity_lower": [0.0, 10.0],
            "capacity_upper": [10.0, 30.0],
            "cost_lower_per_km": [0.0, 100.0],
            "cost_upper_per_km": [100.0, 160.0],
        }
    )

    stacked = stack_pipeline_eos_template(template, 3)

    assert stacked["segment"].tolist() == list(range(6))
    assert stacked["capacity_lower"].tolist() == [0, 10, 30, 40, 60, 70]
    assert stacked["capacity_upper"].tolist() == [10, 30, 40, 60, 70, 90]
    assert stacked["cost_lower_per_km"].tolist() == [0, 100, 160, 260, 320, 420]
    assert stacked["cost_upper_per_km"].tolist() == [100, 160, 260, 320, 420, 480]
    assert np.allclose(
        stacked["capacity_upper"].iloc[:-1],
        stacked["capacity_lower"].iloc[1:],
    )
    assert np.allclose(
        stacked["cost_upper_per_km"].iloc[:-1],
        stacked["cost_lower_per_km"].iloc[1:],
    )


def test_pipeline_eos_mapping_applies_stack_counts_by_technology() -> None:
    links = _pipeline_graph_edges().rename(columns={"edge_region": "canoe_region"})
    links["pipeline_capex_distance_km"] = links["distance_km"]
    template = pd.DataFrame(
        {
            "tech_or_group": ["H2_PIPE"],
            "segment": [0],
            "capacity_lower": [0.0],
            "capacity_upper": [100.0],
            "cost_lower_per_km": [0.0],
            "cost_upper_per_km": [2.0],
        }
    )

    rows = build_generalized_pipeline_eos_investment_curves(
        links,
        pd.DataFrame({"tech": ["CO2_PIPE", "H2_PIPE"]}),
        template,
        eos_stack_counts={"CO2_PIPE": 3, "H2_PIPE": 1},
    )

    co2 = rows.loc[rows["tech_or_group"] == "CO2_PIPE"]
    h2 = rows.loc[rows["tech_or_group"] == "H2_PIPE"]
    assert len(co2) == 3
    assert co2["capacity_upper"].tolist() == [100.0, 200.0, 300.0]
    assert co2["cost_upper"].tolist() == [20.0, 40.0, 60.0]
    assert len(h2) == 1
    assert h2["capacity_upper"].tolist() == [100.0]


def test_pipeline_cost_layer_validation_accepts_per_technology_stacks() -> None:
    links = _pipeline_graph_edges().rename(columns={"edge_region": "canoe_region"})
    links["pipeline_capex_distance_km"] = links["distance_km"]
    links["pipeline_fixed_opex_distance_km"] = links["distance_km"]
    links["pipeline_variable_opex_distance_km"] = links["distance_km"]
    tech_specs = pd.DataFrame({"tech": ["CO2_PIPE", "H2_PIPE"]})
    eos_template = pd.DataFrame(
        {
            "tech_or_group": ["H2_PIPE"],
            "segment": [0],
            "capacity_lower": [0.0],
            "capacity_upper": [100.0],
            "cost_lower_per_km": [0.0],
            "cost_upper_per_km": [2.0],
        }
    )
    opex_coefficients = pd.DataFrame(
        {
            "technology": ["H2_PIPE", "H2_PIPE"],
            "cost_type": ["fixed_opex", "variable_opex"],
            "coefficient_per_km": [3.0, 4.0],
            "intercept_cost": [0.0, 0.0],
            "data_id": ["GEO001", "GEO001"],
        }
    )
    stack_counts = {"CO2_PIPE": 2, "H2_PIPE": 1}
    eos_rows = build_generalized_pipeline_eos_investment_curves(
        links,
        tech_specs,
        eos_template,
        eos_stack_counts=stack_counts,
    )
    fixed, variable = build_generalized_pipeline_opex_rows(
        links,
        tech_specs,
        opex_coefficients,
        2025,
        impedance_scope="all_km_dependent",
    )
    efficiency = pd.DataFrame(
        [
            {"region": region, "tech": tech}
            for tech in tech_specs["tech"]
            for region in links["canoe_region"]
        ]
    )
    canonical = CanonicalLinks(
        region_table=pd.DataFrame(),
        pipeline_links=links,
        road_links=pd.DataFrame(),
        valid_node_regions=set(),
        valid_pipeline_edge_regions=set(links["canoe_region"]),
        valid_road_edge_regions=set(),
    )
    specs = TechSpecs(
        pipeline_tech_specs=tech_specs,
        truck_tech_specs=pd.DataFrame(),
        transmission_tech_specs=pd.DataFrame(),
        pipe_techs=set(tech_specs["tech"]),
        truck_techs=set(),
        trans_techs=set(),
        transport_techs=set(tech_specs["tech"]),
    )

    validate_generalized_pipeline_cost_layer(
        db_encoded={
            "efficiency": efficiency,
            "cost_invest_eos": eos_rows,
            "cost_fixed": fixed,
            "cost_variable": variable,
            "cost_invest": pd.DataFrame(columns=["tech"]),
        },
        canonical=canonical,
        specs=specs,
        h2_eos_template=eos_template,
        h2_opex_coefficients=opex_coefficients,
        pipeline_eos_stack_counts=stack_counts,
    )

@pytest.mark.parametrize("capex", ["linear", "piecewise-linear"])
@pytest.mark.parametrize("fixed_form", ["linear", "piecewise-linear"])
def test_pipeline_cost_forms(capex, fixed_form, tmp_path):
    import hashlib
    import json
    from types import SimpleNamespace
    from geocanoe.schema import pipeline_curves

    config = SimpleNamespace(
        capex_form=capex, capex_segments=4,
        h2_fixed_om_form=fixed_form, h2_fixed_om_segments=3,
        row_cost_model="no_row_curve",
    )
    stack_counts = {"CO2_PIPE": 2, "H2_PIPE": 2, "GSL_PIPE": 1, "METOH_PIPE": 1}
    for fuel, scale in [("h2", 1), ("co2", 10)]:
        folder = tmp_path / (fuel + "_pipeline")
        files = {}
        for variant, factor in [("", 1), ("variants/no_row_capex/", 0.8)]:
            name = variant + f"{fuel}_pipeline_normalized_capacity_costs.csv"
            path = folder / name
            path.parent.mkdir(parents=True)
            prefix = "total_" if fuel == "h2" else ""
            pd.DataFrame({
                f"capacity_t_{fuel}_per_year": np.array([1, 4, 9, 16]) * scale,
                prefix + "capex_cad2020_per_km": np.arange(1, 5) * factor,
                "total_fixed_opex_cad2020_per_year_per_km": [2, 3, 4, 6],
            }).to_csv(path, index=False)
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        (folder / f"{fuel}_cost_models_manifest.json").write_text(json.dumps({"files": files}))

    curves = pipeline_curves.load_curves(tmp_path, config, stack_counts)
    assert curves.capex["CO2_PIPE"].capacity_upper.max() > curves.capex["H2_PIPE"].capacity_upper.max()
    for tech in ("GSL_PIPE", "METOH_PIPE"):
        pd.testing.assert_frame_equal(curves.capex[tech], curves.capex["H2_PIPE"])
    links = _pipeline_graph_edges().rename(columns={"edge_region": "canoe_region"})
    links["pipeline_capex_distance_km"] = links["distance_km"]
    links["pipeline_fixed_opex_distance_km"] = links["distance_km"]
    links["pipeline_variable_opex_distance_km"] = links["distance_km"]
    links["edge_region"] = links.canoe_region
    links["has_ng_row_connection"] = True
    tech_specs = pd.DataFrame({"tech": list(stack_counts)})
    eos_template = curves.capex["H2_PIPE"]
    opex_coefficients = pd.DataFrame(
        {
            "technology": ["H2_PIPE", "H2_PIPE"],
            "cost_type": ["fixed_opex", "variable_opex"],
            "coefficient_per_km": [3.0, 4.0],
            "intercept_cost": [0.0, 0.0],
            "data_id": ["GEO001", "GEO001"],
        }
    )
    eos_rows = build_generalized_pipeline_eos_investment_curves(
        links,
        tech_specs,
        eos_template,
        eos_stack_counts=stack_counts, curves=curves, row_cost_model=config.row_cost_model,
    )
    fixed, variable = build_generalized_pipeline_opex_rows(
        links,
        tech_specs,
        opex_coefficients,
        2025,
        impedance_scope="all_km_dependent",
    )
    efficiency = pd.DataFrame(
        [
            {"region": region, "tech": tech}
            for tech in tech_specs["tech"]
            for region in links["canoe_region"]
        ]
    )
    canonical = CanonicalLinks(
        region_table=pd.DataFrame(),
        pipeline_links=links,
        road_links=pd.DataFrame(),
        valid_node_regions=set(),
        valid_pipeline_edge_regions=set(links["canoe_region"]),
        valid_road_edge_regions=set(),
    )
    specs = TechSpecs(
        pipeline_tech_specs=tech_specs,
        truck_tech_specs=pd.DataFrame(),
        transmission_tech_specs=pd.DataFrame(),
        pipe_techs=set(tech_specs["tech"]),
        truck_techs=set(),
        trans_techs=set(),
        transport_techs=set(tech_specs["tech"]),
    )

    db = load_empty_temoa_v4_tables()
    db.update(efficiency=efficiency, cost_invest_eos=eos_rows, cost_fixed=fixed, cost_variable=variable)
    pipeline_curves.apply_forms(db, links, curves, stack_counts, 2025)
    assert len(db["cost_variable"]) == 8
    assert len(db["cost_fixed"]) == (4 if fixed_form == "linear" else 3)
    assert len(db["cost_fixed_eos"]) == (0 if fixed_form == "linear" else 6)
    assert len(db["cost_invest_eos"]) == (0 if capex == "linear" else 24)
    assert len(db["cost_invest"]) == (4 if capex == "linear" else 0)
    if capex == "linear":
        assert db["limit_capacity"].set_index("tech_or_group").capacity.to_dict() == {
            "CO2_PIPE": 320, "H2_PIPE": 32, "METOH_PIPE": 16, "GSL_PIPE": 16,
        }
    else:
        assert db["cost_invest_eos"].cost_upper.max() == pytest.approx(64)
    if fixed_form == "piecewise-linear":
        assert db["cost_fixed_eos"].cost_lower.min() == 0
        assert db["cost_fixed_eos"].cost_upper.max() == pytest.approx(120)
    else:
        assert db["cost_fixed"].set_index("tech").loc["H2_PIPE", "cost"] == pytest.approx(1460 / 354)
    validate_generalized_pipeline_cost_layer(
        db_encoded=db, model_period=2025,
        canonical=canonical,
        specs=specs,
        h2_eos_template=eos_template,
        h2_opex_coefficients=opex_coefficients,
        pipeline_eos_stack_counts=stack_counts, curves=curves, row_cost_model=config.row_cost_model,
    )


def test_canonical_links_separate_all_edges_from_road_edges() -> None:
    graph_nodes = gpd.GeoDataFrame({"region": ["R0", "R1", "R2"]})
    graph_edges = pd.DataFrame(
        {
            "edge_region": ["R0-R1", "R1-R2"],
            "region_from": ["R0", "R1"],
            "region_to": ["R1", "R2"],
            "distance_km": [10.0, 20.0],
        }
    )
    road_connections = pd.DataFrame(
        {
            "edge_region": ["R0-R1", "R1-R2"],
            "region_from": ["R0", "R1"],
            "region_to": ["R1", "R2"],
            "direction": ["east", "east"],
            "connection_method": ["strong", "strong"],
            "distance_km": [10.0, 20.0],
            "lon_from": [0.0, 1.0],
            "lat_from": [0.0, 0.0],
            "lon_to": [1.0, 2.0],
            "lat_to": [0.0, 0.0],
            "has_road_connection": [True, False],
        }
    )
    placeholder = Path("unused")
    config = ResolvedSchemaConfig(
        build_id="test",
        scenario_id="baseline",
        scenario_description="Test baseline",
        fingerprint="a1b2c3d4",
        basemap_stem="test_basemap",
        road_layer="freight_access",
        connection_method="strong",
        basemap_path=placeholder,
        graph_node_path=placeholder,
        graph_edge_path=placeholder,
        road_edge_connections_path=placeholder,
        road_edges_gpkg_path=placeholder,
        road_region_overlay_path=placeholder,
        co2_storage_path=placeholder,
        gasoline_demand_path=placeholder,
        storage_eligibility="all_mapped",
        storage_use_capacity_bound=False,
        model_config_path=placeholder,
        scenario_config_path=placeholder,
        model_start_year=2025,
        model_end_year=2050,
        emissions_projection_method="constant",
        global_discount_rate=0.03,
        default_loan_rate=0.03,
        storage_requirement="none",
        storage_minimum_cumulative_activity=0.0,
        pipeline_eos_stack_counts={
            "CO2_PIPE": 1,
            "GSL_PIPE": 1,
            "H2_PIPE": 1,
            "METOH_PIPE": 1,
        },
        output_sqlite_path=placeholder,
    )

    canonical = build_canonical_links(
        graph_nodes,
        graph_edges,
        road_connections,
        config,
    )

    assert canonical.valid_node_regions == {"R0", "R1", "R2"}
    assert canonical.valid_pipeline_edge_regions == {"R0-R1", "R1-R2"}
    assert canonical.valid_road_edge_regions == {"R0-R1"}


def test_storage_region_coverage_must_exactly_match_graph_nodes() -> None:
    graph_nodes = pd.DataFrame({"region": ["R0", "R1", "R2"]})
    storage_regions = pd.DataFrame(
        {
            "region": ["R0", "R1", "R3"],
            "storage_accessible": [True, False, True],
        }
    )

    with pytest.raises(
        ValueError,
        match="does not exactly cover selected graph regions",
    ):
        validate_storage_region_coverage(storage_regions, graph_nodes)


def test_gasoline_demand_coverage_must_exactly_match_graph_nodes() -> None:
    graph_nodes = pd.DataFrame({"region": ["R0", "R1", "R2"]})
    gasoline_regions = pd.DataFrame(
        {
            "region": ["R0", "R1", "R3"],
            "demand": [10.0, 20.0, 0.0],
            "demand_units": ["t/year"] * 3,
            "has_gasoline_demand": [True, True, False],
        }
    )

    with pytest.raises(
        ValueError,
        match="does not exactly cover selected graph regions",
    ):
        validate_gasoline_demand_region_coverage(
            gasoline_regions,
            graph_nodes,
        )


def test_gasoline_demand_contract_accepts_zero_demand_regions() -> None:
    graph_nodes = pd.DataFrame({"region": ["R0", "R1", "R2"]})
    gasoline_regions = pd.DataFrame(
        {
            "region": ["R0", "R1", "R2"],
            "demand": [10.0, 20.0, 0.0],
            "demand_units": ["t/year"] * 3,
            "has_gasoline_demand": [True, True, False],
        }
    )

    validate_gasoline_demand_region_coverage(
        gasoline_regions,
        graph_nodes,
    )


def test_storage_efficiency_exactly_covers_accessible_regions() -> None:
    columns = [
        "region",
        "input_comm",
        "tech",
        "vintage",
        "output_comm",
        "efficiency",
        "notes",
        "data_source",
        "dq_cred",
        "dq_geog",
        "dq_struc",
        "dq_tech",
        "dq_time",
        "data_id",
    ]
    stale_storage = pd.DataFrame(
        [["R9", "co2", "CO2_INJECT", 1, "co2_stored", 1.0] + [None] * 8],
        columns=columns,
    )
    ordinary = pd.DataFrame(
        [["R0", "elc", "ELC_GEN", 1, "elc", 1.0] + [None] * 8],
        columns=columns,
    )
    db_encoded = {
        "efficiency": pd.concat([ordinary, stale_storage], ignore_index=True)
    }
    storage_regions = pd.DataFrame(
        {
            "region": ["R0", "R1", "R2"],
            "storage_accessible": [True, False, True],
        }
    )

    rebuild_storage_efficiency(db_encoded, storage_regions, 2025)

    encoded = db_encoded["efficiency"].loc[
        db_encoded["efficiency"]["tech"] == "CO2_INJECT"
    ]
    assert set(encoded["region"]) == {"R0", "R2"}
    assert len(encoded) == 2
    assert encoded["input_comm"].eq("co2").all()
    assert encoded["output_comm"].eq("co2_stored").all()
    assert encoded["efficiency"].eq(1.0).all()
    assert encoded["vintage"].eq(2025).all()
    assert not db_encoded["efficiency"].loc[
        db_encoded["efficiency"]["tech"] == "ELC_GEN"
    ].empty


@pytest.mark.parametrize(
    ("eligibility", "expected"),
    [
        ("all_mapped", {"R0", "R1", "R2"}),
        ("quantitative", {"R0"}),
        ("qualitative", {"R1", "R2"}),
    ],
)
def test_storage_eligibility_modes_select_expected_regions(
    eligibility: str,
    expected: set[str],
) -> None:
    storage_regions = pd.DataFrame(
        {
            "region": ["R0", "R1", "R2", "R3"],
            "storage_accessible": [True, True, True, False],
            # Legacy Silver can label a source footprint quantitative without P50.
            "has_quantitative_storage_evidence": [True, True, False, False],
            "has_p50_capacity": [True, False, False, False],
            "has_qualitative_storage_evidence": [False, True, True, False],
        }
    )

    selected = select_storage_eligible_regions(storage_regions, eligibility)

    assert set(selected) == expected


def test_capacity_limits_keep_emissions_as_annual_representative_capacity() -> None:
    db_encoded: dict[str, pd.DataFrame] = {}
    site_attributes = pd.DataFrame(
        {
            "region": ["R1", "R2"],
            "co2": [1_000.0, 0.0],
            "max_elc": [5.0, 10.0],
        }
    )

    rebuild_capacity_limits(
        db_encoded,
        site_attributes,
        model_period=2025,
        period_years=25,
        emissions_projection_method="constant",
    )

    co2_limits = db_encoded["limit_capacity"].loc[
        db_encoded["limit_capacity"]["tech_or_group"] == "CO2_CAP"
    ]
    assert co2_limits["capacity"].tolist() == [1_000.0, 0.0]
    assert set(co2_limits["units"]) == {"t CO2e/year"}


def test_demand_is_encoded_as_annual_tonnes() -> None:
    db_encoded: dict[str, pd.DataFrame] = {}
    site_attributes = pd.DataFrame(
        {
            "region": ["R1", "R2"],
            "demand": [10.0, 0.0],
        }
    )

    rebuild_demand(
        db_encoded,
        site_attributes,
        model_period=2025,
    )

    assert db_encoded["demand"][
        ["region", "period", "commodity", "demand", "units"]
    ].to_dict("records") == [
        {
            "region": "R1",
            "period": 2025,
            "commodity": "d_gsl",
            "demand": 10.0,
            "units": "t/year",
        }
    ]
    assert "Silver gasoline-demand workflow" in (
        db_encoded["demand"].iloc[0]["notes"]
    )


def test_storage_capacity_bound_requires_an_explicit_numeric_mapping() -> None:
    with pytest.raises(ValueError, match="choose equal_weighted or shared"):
        validate_storage_capacity_bound_setting(True)

    validate_storage_capacity_bound_setting(False)
    validate_storage_capacity_bound_setting(True, "equal_weighted")
    validate_storage_capacity_bound_setting(True, "shared")


def test_storage_minimum_cumulative_activity_encodes_annual_equivalent() -> None:
    limit_columns = [
        "region",
        "period",
        "tech_or_group",
        "operator",
        "activity",
        "units",
        "notes",
        "data_source",
        "dq_cred",
        "dq_geog",
        "dq_struc",
        "dq_tech",
        "dq_time",
        "data_id",
    ]
    db_encoded = {
        "limit_activity": pd.DataFrame(
            [
                ["R0", 1, "ELC_GEN", "le", 10.0] + [None] * 9,
                ["R9", 1, "CO2_INJECT", "le", 5.0] + [None] * 9,
            ],
            columns=limit_columns,
        ),
        "efficiency": pd.DataFrame(
            {"region": ["R1"], "tech": ["CO2_INJECT"]}
        ),
    }

    rebuild_storage_activity_limit(
        db_encoded,
        requirement="minimum_cumulative_activity",
        minimum_cumulative_activity=25_000.0,
        model_period=2025,
        period_years=25,
    )

    encoded = db_encoded["limit_activity"].loc[
        db_encoded["limit_activity"]["tech_or_group"] == "CO2_INJECT"
    ]
    assert encoded[
        ["region", "period", "operator", "activity", "units"]
    ].to_dict("records") == [
        {
            "region": "global",
            "period": 2025,
            "operator": "ge",
            "activity": 1_000.0,
            "units": "t CO2e/year",
        }
    ]
    assert set(db_encoded["limit_activity"]["tech_or_group"]) == {
        "ELC_GEN",
        "CO2_INJECT",
    }


def test_storage_requirement_none_removes_stale_injection_constraint() -> None:
    db_encoded = {
        "limit_activity": pd.DataFrame(
            {
                "tech_or_group": ["CO2_INJECT", "ELC_GEN"],
            }
        ),
        "efficiency": pd.DataFrame(
            {"region": ["R1"], "tech": ["CO2_INJECT"]}
        ),
    }

    rebuild_storage_activity_limit(db_encoded, "none", 0.0, 2025, 25)

    assert db_encoded["limit_activity"]["tech_or_group"].tolist() == [
        "ELC_GEN"
    ]


def test_static_tables_encode_one_25_year_period_and_finance() -> None:
    db_encoded = {
        "metadata_real": pd.DataFrame(
            {
                "element": ["global_discount_rate", "default_loan_rate"],
                "value": [0.05, 0.05],
                "notes": [None, None],
            }
        )
    }
    commodities = pd.DataFrame(
        {"name": ["co2"], "flag": ["a"], "description": ["captured"], "units": ["t"]}
    )

    rebuild_static_supporting_tables(
        db_encoded,
        commodities,
        model_start_year=2025,
        model_end_year=2050,
        global_discount_rate=0.03,
        default_loan_rate=0.03,
    )

    assert db_encoded["time_period"].to_dict("records") == [
        {"sequence": 1, "period": 2025, "flag": "f"},
        {"sequence": 2, "period": 2050, "flag": "f"},
    ]
    assert db_encoded["time_season"][
        ["sequence", "season", "segment_fraction"]
    ].to_dict("records") == [
        {"sequence": 1, "season": "S", "segment_fraction": 1.0}
    ]
    assert db_encoded["time_of_day"][
        ["sequence", "tod", "hours"]
    ].to_dict("records") == [
        {"sequence": 1, "tod": "D", "hours": 24.0}
    ]
    finance = db_encoded["metadata_real"].set_index("element")["value"]
    assert finance["global_discount_rate"] == 0.03
    assert finance["default_loan_rate"] == 0.03


def test_clear_output_tables_preserves_schema() -> None:
    tables = {
        "technology": pd.DataFrame({"tech": ["A"]}),
        "output_flow_out": pd.DataFrame({"scenario": ["S"], "flow": [1.0]}),
        "output_cost": pd.DataFrame({"scenario": ["S"], "cost": [2.0]}),
    }

    clear_output_tables(tables)

    assert tables["technology"].to_dict("records") == [{"tech": "A"}]
    assert tables["output_flow_out"].empty
    assert list(tables["output_flow_out"].columns) == ["scenario", "flow"]
    assert tables["output_cost"].empty


@pytest.mark.parametrize("policy", ["none", "emissions_price"])
def test_registry_policy_selects_carbon_definitions(policy):
    from geocanoe.registry import Registry

    raw = pd.read_csv(Registry().resolve_path("commodities"))
    db = load_empty_temoa_v4_tables()
    rebuild_static_supporting_tables(
        db, raw, 2025, 2050, 0, 0, emissions_policy=policy,
    )
    expected = raw.loc[raw.policy.isin(["all", policy])].drop(columns="policy")
    pd.testing.assert_frame_equal(db["commodity"], expected)
    assert ("co2_raw" in set(db["commodity"].name)) == (policy == "emissions_price")


@pytest.mark.parametrize("problem", ["duplicate", "missing_name", "flag", "policy"])
def test_registry_rejects_invalid_commodity_definitions(problem):
    from geocanoe.registry import Registry

    raw = pd.read_csv(Registry().resolve_path("commodities"))
    if problem == "duplicate":
        raw.loc[1, "name"] = raw.loc[0, "name"]
    elif problem == "missing_name":
        raw.loc[0, "name"] = None
    elif problem == "flag":
        raw.loc[0, "flag"] = "invalid"
    else:
        raw.loc[0, "policy"] = "invalid"
    with pytest.raises(ValueError, match="Commodity registry"):
        rebuild_static_supporting_tables(load_empty_temoa_v4_tables(), raw, 2025, 2050, 0, 0)


def test_methanol_recipe_changes_gold_fingerprint(tmp_path, monkeypatch):
    import geocanoe.schema.build as build

    config = load_geospatial_build_config(
        PROJECT_ROOT / "config/build_profiles/sample_build_profile.toml"
    )
    model = load_model_config(PROJECT_ROOT / "registry/model.toml")
    recipe = tmp_path / "methanol_recipe.csv"
    recipe.write_bytes(build.METHANOL_RECIPE_PATH.read_bytes())
    monkeypatch.setattr(build, "METHANOL_RECIPE_PATH", recipe)
    original = build_schema_fingerprint(config, model, "sample", implementation_digest="fixed")
    recipe.write_text(recipe.read_text().replace("1.397", "1.400"))
    assert build_schema_fingerprint(config, model, "sample", implementation_digest="fixed") != original


def test_commodity_version_and_contents_change_fingerprint(tmp_path, monkeypatch):
    import geocanoe.schema.build as build

    build_config = load_geospatial_build_config(
        PROJECT_ROOT / "config/build_profiles/sample_build_profile.toml"
    )
    model = load_model_config(PROJECT_ROOT / "registry/model.toml")
    table = tmp_path / "commodities.csv"
    table.write_bytes(build.COMMODITIES_PATH.read_bytes())
    monkeypatch.setattr(build, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(build, "COMMODITIES_PATH", table)
    def fingerprint():
        return build_schema_fingerprint(build_config, model, "sample", implementation_digest="fixed")
    original = fingerprint()
    table.write_text(table.read_text().replace("h2,a,", "h2,wa,"))
    assert fingerprint() != original
    changed_contents = fingerprint()
    next_table = tmp_path / "commodities_v3.csv"
    next_table.write_bytes(table.read_bytes())
    monkeypatch.setattr(build, "COMMODITIES_PATH", next_table)
    assert fingerprint() != changed_contents


def test_v1_carbon_companion_preserves_original_definitions():
    registry = PROJECT_ROOT / "registry"
    original = pd.read_csv(PROJECT_ROOT / "data_files/old_files/commodities_v1.csv").set_index("name")
    companion = pd.read_csv(PROJECT_ROOT / "data_files/old_files/commodities_v1_carbon.csv").set_index("name")
    current = pd.read_csv(registry / "commodities.csv").set_index("name")
    pd.testing.assert_frame_equal(companion.loc[original.index, original.columns], original)
    added = companion.index.difference(original.index)
    pd.testing.assert_frame_equal(companion.loc[added], current.loc[added])
    differing_flags = companion.index[companion.flag.ne(current.flag)]
    assert set(differing_flags) == {"h2", "ch3oh", "gsl", "elc"}


@pytest.mark.parametrize("years", [10, 25])
def test_fractional_storage_uses_included_regional_point_sources(years):
    from geocanoe.schema.build import resolve_storage_target

    # Reuse a full resolved-config-shaped object without unrelated GIS inputs.
    from dataclasses import fields
    values = {field.name: None for field in fields(ResolvedSchemaConfig)}
    values.update(
        storage_requirement="minimum_point_source_fraction",
        storage_point_source_fraction=0.75,
        storage_minimum_cumulative_activity=0.0,
        model_start_year=2025,
        model_end_year=2025 + years,
    )
    config = ResolvedSchemaConfig(**values)
    sites = pd.DataFrame({"region": ["R0", "R1", "R2"], "co2": [100, 200, 0]})
    resolved = resolve_storage_target(config, sites)
    assert resolved.storage_point_source_annual_emissions == 300
    assert resolved.storage_minimum_cumulative_activity == 225 * years
    assert config.storage_minimum_cumulative_activity == 0
    db = load_empty_temoa_v4_tables()
    db["efficiency"] = pd.DataFrame([{"tech": "CO2_INJECT"}])
    rebuild_storage_activity_limit(
        db, resolved.storage_requirement,
        resolved.storage_minimum_cumulative_activity, 2025, years,
    )
    assert db["limit_activity"].iloc[0].activity == 225


@pytest.mark.parametrize("emissions", [[0, 0], [100, -1], [100, float("nan")]])
def test_fractional_storage_rejects_invalid_source_baseline(emissions):
    from dataclasses import fields
    from geocanoe.schema.build import resolve_storage_target

    values = {field.name: None for field in fields(ResolvedSchemaConfig)}
    values.update(
        storage_requirement="minimum_point_source_fraction",
        storage_point_source_fraction=0.75,
        storage_minimum_cumulative_activity=0.0,
        model_start_year=2025, model_end_year=2050,
    )
    with pytest.raises(ValueError, match="point-source emissions"):
        resolve_storage_target(
            ResolvedSchemaConfig(**values),
            pd.DataFrame({"region": ["R0", "R1"], "co2": emissions}),
        )


@pytest.mark.parametrize("roads", [True, False])
@pytest.mark.parametrize("pipelines", [True, False])
@pytest.mark.parametrize("transmission", [True, False])
def test_transport_mode_builds_with_transmission_switch(roads, pipelines, transmission):
    all_specs = build_tech_specs(pd.read_csv(PROJECT_ROOT / "registry/transport_techs.csv"))
    specs = select_enabled_transport_tech_specs(
        all_specs, roads_enabled=roads, pipelines_enabled=pipelines,
        transmission_enabled=transmission,
    )
    links = pd.DataFrame({"canoe_region": ["R0-R1"], "distance_km": [10.0]})
    canonical = CanonicalLinks(
        region_table=pd.DataFrame(), pipeline_links=links, road_links=links,
        valid_node_regions={"R0", "R1"}, valid_pipeline_edge_regions={"R0-R1"},
        valid_road_edge_regions={"R0-R1"},
    )
    tables = {
        "efficiency": pd.DataFrame({"tech": ["ELC_TRANS", "ELC_GEN"]}),
        "cost_variable": pd.DataFrame({"tech": ["ELC_TRANS", "ELC_GEN"], "region": ["R0-R1", "R0"]}),
        "cost_invest_eos": pd.DataFrame({"tech_or_group": ["ELC_TRANS", "ELC_GEN"]}),
    }
    schema_build.remove_disabled_transport_technologies(tables, all_specs.transport_techs - specs.transport_techs)
    schema_build.rebuild_transport_efficiency(tables, canonical, specs, "backbone", "strong", 2025)
    schema_build.rebuild_legacy_transport_costvariable(tables, canonical, specs, "strong", 2025)
    assert specs.trans_techs == (all_specs.trans_techs if transmission else set())
    assert specs.pipe_techs == (all_specs.pipe_techs if pipelines else set())
    assert specs.truck_techs == (all_specs.truck_techs if roads else set())
    for table in tables.values():
        column = "tech" if "tech" in table else "tech_or_group"
        assert ("ELC_TRANS" in set(table[column])) is transmission
        assert "ELC_GEN" in set(table[column])
