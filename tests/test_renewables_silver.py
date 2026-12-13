import json
import csv
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xarray as xr

from geocanoe.preprocessing import renewables as stage
from geocanoe.preprocessing import renewables_weather as physical
from geocanoe.execution.silver import SILVER_STAGE_DEPENDENCIES
from geocanoe.schema.renewables import apply_bundle, validate_bundle

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('missing_module', ['physical', 'xr'])
@pytest.mark.parametrize('operation', ['weather', 'exports'])
def test_optional_weather_dependencies_fail_with_install_guidance(monkeypatch, tmp_path, missing_module, operation):
    monkeypatch.setattr(stage, missing_module, None)
    with pytest.raises(ImportError, match='Install GeoCANOE renewable dependencies'):
        if operation == 'weather':
            stage.monthly_weather([], tmp_path, tmp_path, None, 2018)
        else:
            stage.refresh_parameter_exports(tmp_path)


def test_dated_run_directory_reuses_identity_and_legacy_runs(tmp_path):
    source_hash = "0123456789abcdef"
    before = datetime.now(timezone.utc).replace(microsecond=0)
    output = stage.renewable_run_directory(tmp_path, source_hash)
    stamp, digest = output.name.split("_")
    assert digest == source_hash
    assert (
        before
        <= datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        <= datetime.now(timezone.utc)
    )
    output.mkdir()
    assert stage.renewable_run_directory(tmp_path, source_hash) == output
    assert stage.renewable_run_directory(tmp_path, "other").name.endswith("_other")
    legacy = tmp_path / source_hash
    legacy.mkdir()
    assert stage.renewable_run_directory(tmp_path, source_hash) == legacy


def test_build_history_orders_manifest_dates_for_legacy_and_dated_runs(tmp_path):
    for name, info in [
        ("aaa", {"run_id": "aaa", "written_utc": "2026-12-10T07:19:50+00:00"}),
        (
            "20261209T010000Z_zzz",
            {
                "run_id": "20261209T010000Z_zzz",
                "source_hash": "zzz",
                "written_utc": "2026-12-09T02:00:00+00:00",
            },
        ),
    ]:
        output = tmp_path / name
        output.mkdir()
        (output / "manifest.json").write_text(json.dumps(info), encoding="utf-8")
    (tmp_path / "unfinished").mkdir()
    stage.write_build_history(tmp_path)
    with (tmp_path / "build_history.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["source_hash"] for row in rows] == ["zzz", "aaa"]
    assert rows[1]["run_directory"] == "aaa"
    assert rows[1]["completed_utc"] == "2026-12-10T07:19:50+00:00"


@pytest.mark.parametrize("resolutions", [[], [10], [24.99], [25, 5], [np.nan]])
def test_no_unvalidated_subgrid_resolution(resolutions):
    with pytest.raises(ValueError, match=">=25"):
        stage.validate_resolutions(resolutions)
    stage.validate_resolutions([25, 50, 100])


def test_native_temperature_and_spatial_subset_precede_loading():
    ds = xr.Dataset(
        {"t2m": (("latitude", "longitude"), np.full((3, 3), 288.15))},
        coords={"latitude": [44.0, 43.5, 43.0], "longitude": [-81.0, -80.5, -80.0]},
    )
    selected = physical.spatial_subset(ds, [-80.75, 43.25, -80.25, 43.75])
    assert selected.t2m.shape == (1, 1)
    assert selected.t2m.item() == 288.15


def test_annual_temoa_tables_have_valid_capacity_and_currency_contract(tmp_path):
    crosswalk = pd.read_csv(
        ROOT / "registry/renewables/technology_crosswalk.csv", keep_default_na=False
    )
    costs = pd.DataFrame(
        [
            {"tech": t, "core_metric_parameter": m, "value_per_MW": v}
            for t in crosswalk.tech
            for m, v in [("OCC", 1_000_000.0), ("GCC", 0.0), ("Fixed O&M", 25_000.0)]
        ]
    )
    annual = pd.DataFrame(
        {"wind_cf": [0.4, 0.5], "solar_cf": [0.15, 0.2]}, index=["R1", "R2"]
    )
    settings = {
        "model_period": 2025,
        "vintage": 2025,
        "cost_projection_year": 2030,
        "weather_year": 2018,
        "settings_version": "1.0.0",
    }
    tables = stage.gold_tables(annual, crosswalk, costs, settings, tmp_path)
    schema = ROOT.parent / "temoa/temoa/db_schema/temoa_schema_v4.sql"
    result = stage.validate_temoa_tables(tables, schema)
    assert result["foreign_key_violations"] == 0
    assert result["table_counts"]["limit_annual_capacity_factor"] == 4
    assert {r["c2a"] for r in tables["capacity_to_activity"]} == {8760.0}
    assert all(r["units"] == "USD2023/MW" for r in tables["cost_invest"])
    assert {r["factor"] for r in tables["limit_annual_capacity_factor"]} == {
        0.4,
        0.5,
        0.15,
        0.2,
    }
    assert "merge_ready" not in json.loads((tmp_path / "contract.json").read_text())
    assert json.loads((tmp_path / "contract.json").read_text())["settings_version"] == "1.0.0"
    assert SILVER_STAGE_DEPENDENCIES["renewables_atlite"] == ("basemaps", "atb_subset")
    with pytest.raises(ValueError, match="exactly one OCC, GCC"):
        stage.gold_tables(
            annual,
            crosswalk,
            costs.loc[costs.core_metric_parameter.ne("GCC")],
            settings,
            tmp_path / "missing_gcc",
        )
    with pytest.raises(ValueError, match="exactly one OCC, GCC"):
        stage.gold_tables(
            annual,
            crosswalk,
            pd.concat([costs, costs.iloc[[0]]]),
            settings,
            tmp_path / "duplicate_component",
        )


def test_monthly_weather_cache_restores_atlite_module_and_checks_temporal_coverage(
    tmp_path, monkeypatch
):
    import atlite

    bronze = tmp_path / "bronze"
    bronze.mkdir()
    items = [
        {"feature": f, "request_id": f, "month": 1}
        for f in ["wind", "temperature", "influx"]
    ]
    for item in items:
        (bronze / f"{item['request_id']}.payload").write_bytes(b"fixture")
    time = pd.date_range("2018-01-01", periods=744, freq="h")
    weather = xr.Dataset(
        coords={"time": time, "x": [-80.0, -79.75], "y": [43.0, 43.25]}
    )
    monkeypatch.setattr(physical, "prepare_weather", lambda *args: weather.copy())
    ds, path = stage.monthly_weather(
        items, bronze, tmp_path / "cache", [-81, 42, -79, 44], 2018
    )
    assert ds.attrs["module"] == "era5"
    cutout = atlite.Cutout(
        path.with_name("descriptor.nc"),
        module="era5",
        x=slice(-80, -79.75),
        y=slice(43, 43.25),
        time=slice(time[0], time[-1]),
    )
    cutout.data = ds
    assert len(cutout.grid) == 4
    monkeypatch.setattr(
        physical,
        "prepare_weather",
        lambda *args: pytest.fail("Expected weather cache reuse"),
    )
    cached, _ = stage.monthly_weather(
        items, bronze, tmp_path / "cache", [-81, 42, -79, 44], 2018
    )
    assert len(cached.time) == 744
    ds.close()
    cached.close()
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        stage.monthly_weather(
            items, bronze, tmp_path / "cache", [-81, 42, -79, 44], 2018
        )


def test_gold_replacement_uses_cad_dollars_and_requires_all_nodes(tmp_path):
    crosswalk = pd.read_csv(
        ROOT / "registry/renewables/technology_crosswalk.csv", keep_default_na=False
    )
    costs = pd.DataFrame(
        [
            {"tech": t, "core_metric_parameter": m, "value_per_MW": v}
            for t in crosswalk.tech
            for m, v in [("OCC", 1_000_000.0), ("GCC", 0.0), ("Fixed O&M", 25_000.0)]
        ]
    )
    annual = pd.DataFrame(
        {"wind_cf": [0.4, 0.5], "solar_cf": [0.15, 0.2]}, index=["R1", "R2"]
    )
    settings = {
        "model_period": 2025,
        "vintage": 2025,
        "cost_projection_year": 2030,
        "weather_year": 2018,
        "currency_basis": "registry/renewables/currency_basis.toml",
    }
    tables = stage.gold_tables(annual, crosswalk, costs, settings, tmp_path)
    assert tables["cost_invest"][0]["cost"] == pytest.approx(
        1_000_000 * 1.225042 * 104.3 / 123.2
    )
    encoded = {
        name: pd.DataFrame(rows).iloc[:0].copy() for name, rows in tables.items()
    }
    for name, rows in tables.items():
        frame = pd.DataFrame([rows[0]])
        if "tech" in frame:
            frame["tech"] = "ELC_GEN"
        elif "tech_or_group" in frame:
            frame["tech_or_group"] = "ELC_GEN"
        encoded[name] = frame
    # Production core reconstruction omits optional technology descriptions.
    encoded["technology"] = encoded["technology"].drop(columns="description")
    encoded["sector_label"] = pd.DataFrame(
        {"sector": ["industrial"], "notes": ["industrial sector"]}
    )
    before = {name: frame.copy() for name, frame in encoded.items()}
    with pytest.raises(ValueError, match="covers 2/3 selected nodes; missing 1") as error:
        validate_bundle(tmp_path, {"R1", "R2", "R3"}, 2025)
    assert "R3" in str(error.value)
    assert "[study_area].provinces" in str(error.value)
    assert str(tmp_path) in str(error.value)
    validated, technologies = validate_bundle(tmp_path, {"R1", "R2"}, 2025)
    assert set(validated["efficiency"].region) == {"R1", "R2"}
    assert technologies == {"WIND_GEN", "SOLAR_GEN"}
    with pytest.raises(ValueError, match="every selected Gold node"):
        apply_bundle(encoded, tmp_path, {"R1", "R2", "R3"}, 2025)
    for name in encoded:
        pd.testing.assert_frame_equal(encoded[name], before[name])
    result = apply_bundle(encoded, tmp_path, {"R1", "R2"}, 2025)
    assert result["replaced_legacy"] == "ELC_GEN"
    assert set(encoded["technology"].tech) == {"WIND_GEN", "SOLAR_GEN"}
    assert encoded["technology"].description.notna().all()
    assert set(encoded["sector_label"].sector) == {"industrial", "electricity"}
    assert len(encoded["limit_annual_capacity_factor"]) == 4
    assert (encoded["cost_variable"].cost == 0).all()
    for frame in encoded.values():
        for col in ["tech", "tech_or_group"]:
            if col in frame:
                assert "ELC_GEN" not in set(frame[col])


def test_coarse_overlap_aggregation_preserves_area_weighted_resource(tmp_path):
    import atlite
    import geopandas as gpd

    cutout = atlite.Cutout(
        tmp_path / "grid.nc",
        module="era5",
        x=slice(-80, -79.75),
        y=slice(43, 43.25),
        time="2018-01-01",
    )
    grid = cutout.grid.to_crs(3347)
    fine = grid.copy()
    fine["region"] = ["A", "B", "C", "D"]
    fine["production_area_km2"] = fine.area / 1e6
    coarse = gpd.GeoDataFrame(
        {"region": ["ALL"]}, geometry=[grid.geometry.union_all()], crs=3347
    )
    coarse["production_area_km2"] = coarse.area / 1e6
    fine_matrix, layout, fine_coverage = physical.aggregation_matrix(cutout, fine)
    coarse_matrix, _, coarse_coverage = physical.aggregation_matrix(cutout, coarse)
    values = np.array([0.1, 0.3, 0.4, 0.6])
    areas = layout.values.ravel()
    fine_cf = (
        np.asarray(fine_matrix @ (areas * values)).ravel()
        / np.asarray(fine_matrix @ areas).ravel()
    )
    coarse_cf = (
        np.asarray(coarse_matrix @ (areas * values)).ravel()
        / np.asarray(coarse_matrix @ areas).ravel()
    )
    assert coarse_cf[0] == pytest.approx(np.average(fine_cf, weights=areas))
    np.testing.assert_allclose(fine_coverage, 1.0)
    np.testing.assert_allclose(coarse_coverage, 1.0)


@pytest.mark.parametrize("reuse", [True, False])
def test_production_regions_reuses_only_matching_boundary(tmp_path, capsys, reuse):
    import geopandas as gpd
    from shapely.geometry import box

    basemap = tmp_path / "sample_basemap_25km_centroid.gpkg"
    cells = gpd.GeoDataFrame(
        {
            "region": ["A", "B"],
            "resolution_km": [25.0, 25.0],
            "study_area": ["sample", "sample"],
        },
        geometry=[box(0, 0, 25000, 25000), box(25000, 0, 50000, 25000)],
        crs=3347,
    )
    cells.to_file(basemap, layer="regions")
    clipped = box(0, 0, 40000, 25000)
    dissolved = gpd.GeoDataFrame(
        {"study_area": ["sample"], "province_codes": ["ON" if reuse else "BC"]},
        geometry=[clipped],
        crs=3347,
    )
    dissolved.to_file(
        tmp_path / "sample_boundary_epsg3347.gpkg", layer="study_area_boundary"
    )
    boundary = tmp_path / "census.gpkg"
    if not reuse:
        gpd.GeoDataFrame(
            {"PRENAME": ["Ontario"]}, geometry=[clipped], crs=3347
        ).to_file(boundary)
    # A missing raw boundary proves that the matching dissolved product is reused.
    regions, _ = stage.production_regions(basemap, boundary, ["ON"])
    assert list(regions.region) == ["A", "B"]
    np.testing.assert_allclose(regions.production_area_km2, [625.0, 375.0])
    output = capsys.readouterr().out
    assert ("reused dissolved boundary" in output) == reuse
    assert "clipped 1/1" in output
    assert "area/validity checks" in output


@pytest.mark.parametrize("legacy", [None, [], ["ON"], ["YT"]])
def test_renewable_scope_follows_basemap_provinces_even_with_legacy_subset(legacy, capsys):
    from types import SimpleNamespace
    profile = SimpleNamespace(study_area=SimpleNamespace(provinces=("ON", "QC", "BC")))
    settings = {} if legacy is None else {"province_subset": legacy}
    assert stage.selected_provinces(profile, settings) == ["ON", "QC", "BC"]
    if legacy:
        assert "ignoring legacy province_subset" in capsys.readouterr().out


@pytest.mark.parametrize("land_enabled", [False, True])
def test_bridge_basemap_regions_survive_demand_resources_and_gold(tmp_path, land_enabled):
    from types import SimpleNamespace
    import atlite
    import geopandas as gpd
    from shapely.geometry import box, LineString, Point
    from geocanoe.geospatial.basemaps import build_grid
    from geocanoe.preprocessing.gasoline_demand import assign_basemap_region_provinces, map_proxy_demand_to_regions
    from geocanoe.preprocessing.renewables_preview import project_weather_means

    x, y, size = 6000000, 1500000, 25000
    # Four consecutive tiles: land, coastal land with a water centroid, water,
    # land. One NRN bridge connects them; every region must survive downstream.
    boundary = gpd.GeoDataFrame(
        {"study_area": ["bridge"], "province_codes": ["ON"]},
        geometry=[box(x, y, x + size, y + size).union(
            box(x + size, y, x + 2*size, y + .2*size)
        ).union(box(x + 3*size, y, x + 4*size, y + size))], crs=3347,
    )
    roads = gpd.GeoDataFrame(
        {"province": ["ON"]},
        geometry=[LineString([(x + .5*size, y + .5*size), (x + 3.5*size, y + .5*size)])], crs=3347,
    )
    grid = build_grid(boundary, "projected", 25, "centroid", 6, roads)
    grid.to_file(tmp_path / "grid.gpkg", layer="regions")
    boundary.to_file(tmp_path / "bridge_boundary_epsg3347.gpkg", layer="study_area_boundary")
    jurisdictions = boundary.rename(columns={"province_codes": "province_code"})
    assigned = assign_basemap_region_provinces(grid, jurisdictions)
    assert assigned.province.tolist() == ["ON"] * 4
    assert assigned.province_assignment_method.tolist() == [
        "centroid", "largest_land_overlap", "nrn_road_province", "centroid",
    ]
    demand = gpd.GeoDataFrame(
        dict(hub_id=["left", "right"], province=["ON", "ON"], assigned_population=[100, 100],
             gasoline_litres=[1000, 1000], demand=[.74, .74]),
        geometry=[Point(x + .5*size, y + .5*size), Point(x + 3.5*size, y + .5*size)], crs=3347,
    )
    regional, _, audit = map_proxy_demand_to_regions(demand, assigned)
    assert regional.region.tolist() == grid.region.tolist()
    assert regional.loc[regional.region.eq("R2"), "demand"].item() == 0
    assert regional.demand.sum() == pytest.approx(demand.demand.sum())
    np.testing.assert_allclose(audit.demand_residual, 0)
    regions, _ = stage.production_regions(tmp_path / "grid.gpkg", tmp_path / "unused.shp", ["ON"])
    assert regions.region.tolist() == grid.region.tolist()
    np.testing.assert_allclose(regions.production_area_km2, [625, 125, 0, 625])
    assert regions.geometry.iloc[2].is_empty

    west, south, east, north = grid.to_crs(4326).total_bounds
    cutout = atlite.Cutout(tmp_path / "weather.nc", module="era5",
                          x=slice(west-.5, east+.5), y=slice(south-.5, north+.5), time="2018-01-01")
    matrix, layout, coverage = physical.aggregation_matrix(cutout, regions)
    np.testing.assert_allclose(coverage, 1)
    cell_cf = xr.DataArray(
        np.full((1, len(cutout.data.y), len(cutout.data.x)), .4),
        dims=("time", "y", "x"), coords={"time": [0], "y": cutout.data.y, "x": cutout.data.x},
    )
    weather = SimpleNamespace(data=cutout.data, grid=cutout.grid,
                              wind=lambda **kwargs: cell_cf, pv=lambda **kwargs: cell_cf)
    weights = matrix.multiply(layout.values.ravel()).tocsr()
    profiles, _ = physical.convert(
        weather, regions, None,
        dict(wind_plant_loss=0, pv_additional_loss=0, pv_ilr=1, inverter_efficiency=1),
        land_weights={"wind": weights, "solar": weights} if land_enabled else None,
    )
    np.testing.assert_allclose(profiles.wind_cf[:, 0], [.4, .4, 0, .4])
    np.testing.assert_allclose(profiles.solar_cf[:, 0], [.4, .4, 0, .4])
    means = cell_cf.isel(time=0, drop=True).rename({"y": "latitude", "x": "longitude"}).to_dataset(name="wind_10m")
    preview = project_weather_means(means, regions)
    assert np.isnan(preview.wind_10m.iloc[2])  # no land-area average

    crosswalk = pd.read_csv(ROOT / "registry/renewables/technology_crosswalk.csv", keep_default_na=False)
    costs = pd.DataFrame([
        dict(tech=tech, core_metric_parameter=metric, value_per_MW=value)
        for tech in crosswalk.tech
        for metric, value in [("OCC", 1e6), ("GCC", 0), ("Fixed O&M", 25000)]
    ])
    capacity = tmp_path / "capacity.csv"
    pd.DataFrame([
        dict(region=row.region, tech=tech, eligible_area_km2=row.production_area_km2,
             density_mw_per_km2=1, basis="test land area", source="test boundary")
        for row in regions.itertuples() for tech in crosswalk.tech
    ]).to_csv(capacity, index=False)
    annual = profiles.mean("time").to_dataframe()[["wind_cf", "solar_cf"]]
    settings = dict(model_period=2025, vintage=2025, cost_projection_year=2030, weather_year=2018,
                    currency_basis="registry/renewables/currency_basis.toml",
                    capacity_limits=dict(enabled=True, input_csv=str(capacity)))
    stage.gold_tables(annual, crosswalk, costs, settings, tmp_path / "temoa_inputs")
    tables, _ = validate_bundle(tmp_path / "temoa_inputs", set(grid.region), 2025)
    assert tables["limit_capacity"].loc[lambda df: df.region.eq("R2"), "capacity"].eq(0).all()
