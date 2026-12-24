from dataclasses import replace
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, box

from geocanoe.config import load_geospatial_build_config, load_model_config
from geocanoe.config.model_config import validate_row_cost_options
from geocanoe.config.project_config import load_existing_ng_row
from geocanoe.geospatial.existing_ng_row import (
    attach_row_evidence, load_row_edges, map_row_connections,
)
from geocanoe.schema.build import (
    CanonicalLinks, TechSpecs, attach_pipeline_cost_distances,
    build_generalized_pipeline_eos_investment_curves,
    build_generalized_pipeline_opex_rows, validate_generalized_pipeline_cost_layer,
)
from geocanoe.schema.row_costs import validate_curve_pair


def graph():
    return pd.DataFrame({
        "edge_region": ["R0-R1", "R1-R0", "R1-R2", "R2-R1"],
        "region_from": ["R0", "R1", "R1", "R2"],
        "region_to": ["R1", "R0", "R2", "R1"],
        "distance_km": [10.0] * 4,
    })


def geometry_inputs(lines):
    regions = gpd.GeoDataFrame({"region": ["R0", "R1", "R2"]},
                              geometry=[box(i * 10, 0, (i + 1) * 10, 10) for i in range(3)], crs=3347)
    parts = gpd.GeoDataFrame({"ProjectID": ["P"] * len(lines), "part_id": [f"P:{i}" for i in range(len(lines))]},
                            geometry=lines, crs=3347)
    return regions, graph(), parts


@pytest.mark.parametrize("lines,flags", [
    ([LineString([(2, 5), (18, 5)])], [True, True, False, False]),
    ([LineString([(2, 5), (10, 5)])], [False] * 4),  # point-only in second cell
    ([LineString([(2, 5), (9, 5)]), LineString([(11, 5), (18, 5)])], [False] * 4),
    ([LineString([(10, 2), (10, 8)])], [True, True, False, False]),  # boundary-following
    ([], [False] * 4),
])
def test_shared_continuous_part_boundary_rule(lines, flags):
    edges, lineage, presence, _ = map_row_connections(*geometry_inputs(lines))
    assert edges.has_ng_row_connection.tolist() == flags
    assert len(edges) == 4
    assert len(presence) == 3
    assert len(lineage) == sum(flags)


def test_overlapping_parts_count_length_once():
    _, _, presence, _ = map_row_connections(*geometry_inputs([LineString([(2, 5), (18, 5)])] * 2))
    assert presence.part_count.tolist() == [2, 2, 0]
    assert presence.mapped_union_km.tolist() == [0.008, 0.008, 0]


@pytest.mark.parametrize("failure", ["missing", "duplicate", "asymmetric", "endpoint", "distance", "string"])
def test_row_evidence_rejects_incomplete_or_wrong_graph(failure):
    links = graph()
    evidence = links.assign(has_ng_row_connection=[True, True, False, False])
    if failure == "missing":
        evidence = evidence.iloc[:-1]
    elif failure == "duplicate":
        evidence = pd.concat([evidence, evidence.iloc[:1]])
    elif failure == "asymmetric":
        evidence.loc[0, "has_ng_row_connection"] = False
    elif failure == "endpoint":
        evidence.loc[0, "region_to"] = "R2"
    elif failure == "distance":
        evidence.loc[0, "distance_km"] = 20
    else:
        evidence["has_ng_row_connection"] = "False"
    with pytest.raises(ValueError):
        attach_row_evidence(links, evidence)


def curves():
    green = pd.DataFrame({"tech_or_group": ["H2_PIPE"] * 2, "segment": [0, 1],
                          "capacity_lower": [0.0, 10.0], "capacity_upper": [10.0, 30.0],
                          "cost_lower_per_km": [0.0, 100.0], "cost_upper_per_km": [100.0, 160.0]})
    no_row = green.copy()
    # Component removal is capacity-dependent, not a constant percentage.
    no_row["cost_lower_per_km"] = [0.0, 80.0]
    no_row["cost_upper_per_km"] = [80.0, 140.0]
    return green, no_row


@pytest.mark.parametrize("mode,policy,row_upper", [
    ("no_row_curve", "retain", [1200, 2100, 3300, 4200]),
    ("no_row_curve", "override", [800, 1400, 2200, 2800]),
    ("multiplier", "retain", [1050, 1680, 2730, 3360]),
    ("multiplier", "override", [700, 1120, 1820, 2240]),
])
def test_row_policy_capex_only_with_stacks_and_technology_selection(mode, policy, row_upper):
    links = graph()
    impedance = links[["edge_region", "region_from", "region_to", "distance_km"]].copy()
    impedance["effective_distance_km"] = 15.0
    impedance["cost_distance_multiplier"] = 1.5
    impedance["physical_distance_km"] = impedance.distance_km
    links = attach_pipeline_cost_distances(links, impedance, "all_km_dependent")
    links["canoe_region"] = links.edge_region
    links["has_ng_row_connection"] = [True, True, False, False]
    before = links.copy(deep=True)
    green, no_row = curves()
    techs = pd.DataFrame({"tech": ["CO2_PIPE", "H2_PIPE"]})
    kwargs = dict(no_row_eos_template=no_row, row_cost_model=mode,
                  row_penalty_policy=policy, row_capex_multiplier=0.7, row_technologies=("H2_PIPE",))
    rows = build_generalized_pipeline_eos_investment_curves(links, techs, green, {"H2_PIPE": 2, "CO2_PIPE": 1}, **kwargs)
    assert len(rows) == 12
    np.testing.assert_allclose(rows.loc[rows.tech_or_group.eq("H2_PIPE") & rows.region.eq("R0-R1"), "cost_upper"], row_upper)
    assert rows.loc[rows.tech_or_group.eq("CO2_PIPE"), "cost_upper"].tolist() == [1500, 2400, 1500, 2400]
    assert rows.loc[rows.tech_or_group.eq("H2_PIPE") & rows.region.eq("R1-R2"), "cost_upper"].tolist() == [1500, 2400, 3900, 4800]
    assert rows.loc[rows.tech_or_group.eq("H2_PIPE") & rows.region.eq("R0-R1"), "capacity_upper"].tolist() == [10, 30, 40, 60]
    coefficients = pd.DataFrame({"technology": ["H2_PIPE"] * 2, "cost_type": ["fixed_opex", "variable_opex"],
                                 "coefficient_per_km": [3.0, 4.0], "intercept_cost": [0.0, 0.0], "data_id": ["GEO001"] * 2})
    fixed, variable = build_generalized_pipeline_opex_rows(links, techs, coefficients, 2025, impedance_scope="all_km_dependent")
    assert fixed.cost.eq(45).all() and variable.cost.eq(60).all()
    pd.testing.assert_frame_equal(links, before)
    canonical = CanonicalLinks(pd.DataFrame(), links, pd.DataFrame(), set(), set(links.canoe_region), set())
    specs = TechSpecs(techs, pd.DataFrame(), pd.DataFrame(), set(techs.tech), set(), set(), set(techs.tech))
    encoded = {"efficiency": pd.DataFrame([{"region": r, "tech": t} for r in links.canoe_region for t in techs.tech]),
               "cost_invest_eos": rows, "cost_fixed": fixed, "cost_variable": variable,
               "cost_invest": pd.DataFrame(columns=["tech"])}
    validate_generalized_pipeline_cost_layer(encoded, canonical, specs, green, coefficients, {"H2_PIPE": 2, "CO2_PIPE": 1}, **kwargs)


def test_wrong_capacity_curve_rejected():
    green, row = curves()
    row.loc[1, "capacity_upper"] += 1
    with pytest.raises(ValueError, match="identical capacity"):
        validate_curve_pair(green, row)


@pytest.mark.parametrize("options", [
    {"row_cost_model": "bad"}, {"row_penalty_policy": "bad"},
    {"row_capex_multiplier": 0}, {"row_capex_multiplier": float("nan")},
    {"row_technologies": ["H2_PIPE", "H2_PIPE"]}, {"row_technologies": ["ELC_TRANS"]},
])
def test_invalid_row_cost_options(options):
    with pytest.raises(ValueError):
        validate_row_cost_options(options)


def test_committed_row_profiles_and_scenarios():
    build = load_geospatial_build_config("config/build_profiles/sample_build_profile.toml")
    assert build.existing_ng_row.enabled
    for scenario, policy in [("existing-ng-row", "retain"), ("row-override", "override")]:
        model = load_model_config("registry/model.toml", f"registry/scenarios/{scenario}.toml")
        assert model.pipeline_costs.row_cost_model == "no_row_curve"
        assert model.pipeline_costs.row_penalty_policy == policy
    assert not load_existing_ng_row({}).enabled


def test_row_evidence_manifest_rejects_stale_graph(tmp_path):
    from geocanoe.acquisition.gem_pipelines import sha256
    from geocanoe.geospatial.existing_ng_row import METHOD
    settings = load_existing_ng_row({})
    csv, graph_path, basemap = [tmp_path / name for name in ("row.csv", "graph.csv", "basemap.gpkg")]
    graph().assign(has_ng_row_connection=False).to_csv(csv, index=False)
    graph_path.write_bytes(b"graph")
    basemap.write_bytes(b"basemap")
    manifest = dict(graph_sha256=sha256(graph_path), basemap_sha256=sha256(basemap), row_edges_sha256=sha256(csv), method=METHOD,
                    snapshot_id=settings.snapshot_id, statuses=list(settings.statuses), route_accuracy=list(settings.route_accuracy), minimum_line_length_m=1.0)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    assert len(load_row_edges(csv, graph_path, basemap, settings)) == 4
    graph_path.write_bytes(b"different graph")
    with pytest.raises(ValueError, match="stale"):
        load_row_edges(csv, graph_path, basemap, replace(settings, enabled=True))


def test_manual_bronze_import_idempotent_and_conflicts_fail(tmp_path, monkeypatch):
    import zipfile
    from geocanoe.acquisition.gem_pipelines import SNAPSHOT, acquire_gem_pipelines, sha256
    source = tmp_path / "local_import"
    source.mkdir()
    properties = {key: "" for key in ["ProjectID", "PipelineName", "Status", "RouteAccuracy", "CountriesOrAreas", "Owner", "OwnerEntityIDs", "Parent", "ParentEntityIDs"]}
    properties.update(ProjectID="P1", PipelineName="Test", Status="operating", RouteAccuracy="very high (within meters)", CountriesOrAreas="Canada")
    payload = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": properties,
                "geometry": {"type": "MultiLineString", "coordinates": [[[-80, 45], [-79, 45]], [[-90, 49], [-89, 49]]]}}]}
    payload["features"].append({"type": "Feature", "properties": {**properties, "ProjectID": "P2"}, "geometry": None})
    import hashlib
    data = json.dumps(payload).encode()
    with zipfile.ZipFile(source / "pipelines.geojson.zip", "w") as archive:
        archive.writestr("pipelines.geojson", data)
    for name in ("NOTICE.txt", "README.md"):
        (source / name).write_text("Test attribution")
    (source / "manifest.json").write_text(json.dumps(dict(source_id="gem_ggit_gas_pipelines", snapshot_id=SNAPSHOT,
        acquisition_mode="manual_import", files={"pipelines.geojson.zip": sha256(source / "pipelines.geojson.zip")},
        geojson_payload=dict(packaged_member="pipelines.geojson", sha256=hashlib.sha256(data).hexdigest()))))
    destination = tmp_path / "data_files/raw/existing_natural_gas_pipelines/gem" / SNAPSHOT
    acquire_gem_pipelines(source, destination)
    first = (destination / "ingestion.json").read_bytes()
    acquire_gem_pipelines(source, destination)
    assert (destination / "ingestion.json").read_bytes() == first
    from geocanoe.acquisition import gem_pipelines
    monkeypatch.setattr(gem_pipelines, "find_project_root", lambda: tmp_path)
    assert acquire_gem_pipelines() == destination  # default verifies raw in place
    assert (destination / "ingestion.json").read_bytes() == first
    from geocanoe.geospatial import existing_ng_row
    monkeypatch.setattr(existing_ng_row, "find_project_root", lambda: tmp_path)
    config = load_geospatial_build_config("config/build_profiles/sample_build_profile.toml")
    boundary = tmp_path / "data_files/processed/basemaps" / f"{config.study_area.label}_boundary_wgs84.gpkg"
    boundary.parent.mkdir(parents=True)
    gpd.GeoDataFrame(geometry=[box(-100, 40, -70, 55)], crs=4326).to_file(boundary, driver="GPKG")
    output = existing_ng_row.build_pipeline_catalog(config)
    assert output["projects"] == 2 and output["parts"] == 2
    folder = tmp_path / "data_files/processed/existing_ng_row" / config.build_id / "catalog"
    routes = gpd.read_file(folder / "pipeline_routes.gpkg")
    assert routes.part_id.tolist() == [f"{SNAPSHOT}:P1:0", f"{SNAPSHOT}:P1:1"]
    assert routes.eligible.all()  # exact GEM very-high accuracy label is normalized
    quality = pd.read_csv(folder / "pipeline_quality.csv").set_index("ProjectID")
    assert not quality.loc["P2", "has_geometry"] and not quality.loc["P2", "eligible"]
    assert pd.read_csv(folder / "pipeline_projects.csv").RouteAccuracy.eq("very high (within meters)").all()

    from geocanoe.geospatial import adjacency
    basemap = boundary.parent / "test_grid.gpkg"
    regions = gpd.GeoDataFrame(
        {"region": ["R0", "R1", "R2"]},
        geometry=[box(west, 44, west + 1, 46) for west in (-80.5, -79.5, -78.5)],
        crs=4326,
    ).to_crs(3347)
    regions.to_file(basemap, layer="regions", driver="GPKG")
    graph_path = boundary.parent.parent / "graph" / "test_grid_graph_edges.csv"
    graph_path.parent.mkdir()
    graph().to_csv(graph_path, index=False)
    monkeypatch.setattr(adjacency, "find_basemap_files", lambda *_: [basemap])

    result = existing_ng_row.build_row_graphs(config)["test_grid"]
    plot = folder.parent / "test_grid" / "region_row_presence.png"
    assert result["row_presence_plot"] == str(plot)
    assert plot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    plot_manifest = json.loads((plot.parent / "manifest.json").read_text())["row_presence_plot"]
    assert plot_manifest == {"file": plot.name, "sha256": sha256(plot)}
    presence = pd.read_csv(plot.with_suffix(".csv"))
    assert presence.has_ng_row.tolist() == [True, True, False]

    (destination / "NOTICE.txt").write_text("Conflicting notice")
    with pytest.raises(ValueError, match="Conflicting"):
        acquire_gem_pipelines(source, destination)


def test_row_stages_follow_catalog_and_graph():
    from geocanoe.execution.silver import SILVER_STAGE_ORDER, SILVER_STAGE_DEPENDENCIES
    order = {name: i for i, name in enumerate(SILVER_STAGE_ORDER)}
    assert order["basemaps"] < order["existing_ng_pipelines"] < order["existing_ng_row"]
    assert order["adjacency"] < order["existing_ng_row"]
    assert SILVER_STAGE_DEPENDENCIES["existing_ng_row"] == ("existing_ng_pipelines", "adjacency")


def test_cost_bundle_rejects_stale_curves_and_wrong_assumptions(tmp_path):
    from geocanoe.acquisition.gem_pipelines import sha256
    from geocanoe.schema.row_costs import validate_cost_bundle
    model = tmp_path / "model.toml"
    model.write_bytes(b"controlled assumptions")
    green = tmp_path / "eos.csv"
    row = tmp_path / "variants/no_row_capex/eos.csv"
    row.parent.mkdir(parents=True)
    green.write_bytes(b"greenfield")
    row.write_bytes(b"no-row")
    engineering = tmp_path / "h2_engineering_manifest.json"
    engineering.write_text(json.dumps({"config_sha256": sha256(model)}))
    files = {p.relative_to(tmp_path).as_posix(): sha256(p) for p in (green, row, engineering)}
    (tmp_path / "h2_cost_models_manifest.json").write_text(json.dumps({"files": files}))
    validate_cost_bundle(green, row, model)
    model.write_bytes(b"different assumptions")
    with pytest.raises(ValueError, match="assumptions differ"):
        validate_cost_bundle(green, row, model)
    row.write_bytes(b"stale curve")
    with pytest.raises(ValueError, match="Stale H2"):
        validate_cost_bundle(green, row)


def test_gold_fingerprint_includes_row_evidence(tmp_path, monkeypatch):
    from geocanoe.schema import build
    config = load_geospatial_build_config("config/build_profiles/sample_build_profile.toml")
    model = load_model_config("registry/model.toml", "registry/scenarios/existing-ng-row.toml")
    monkeypatch.setattr(build, "DATA_FILES", tmp_path)
    folder = tmp_path / "processed/existing_ng_row" / config.build_id / "grid"
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text("evidence one")
    first = build.build_schema_fingerprint(config, model, "grid", implementation_digest="test")
    (folder / "manifest.json").write_text("evidence two")
    assert first != build.build_schema_fingerprint(config, model, "grid", implementation_digest="test")
