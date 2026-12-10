"""Basemap cell-retention rules."""

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, box

from geocanoe.geospatial.basemaps import (
    retain_centroid_cells,
    retain_intersecting_cells,
    load_retention_roads,
)


def _candidate_grid():
    geometries = [box(0, 0, 1, 1), box(1, 0, 2, 1)]
    return gpd.GeoDataFrame(
        {
            "centroid_geometry": [Point(0.5, 0.5), Point(1.5, 0.5)],
            "geometry": geometries,
        },
        geometry="geometry",
        crs="EPSG:3347",
    )


def test_legacy_intersects_retains_border_cell_dropped_by_centroid():
    boundary = gpd.GeoDataFrame(
        geometry=[box(0.25, 0.25, 1.25, 0.75)],
        crs="EPSG:3347",
    )

    centroid = retain_centroid_cells(_candidate_grid(), boundary)
    intersects = retain_intersecting_cells(_candidate_grid(), boundary)

    assert list(centroid.index) == [0]
    assert list(intersects.index) == [0, 1]
    assert "centroid_geometry" not in intersects.columns


def test_nrn_preserves_a_road_across_a_water_centroid():
    cells = [box(i, 0, i + 1, 1) for i in range(4)]
    candidates = gpd.GeoDataFrame(
        {"geometry": cells, "centroid_geometry": [cell.centroid for cell in cells]},
        crs="EPSG:3347",
    )
    # The middle cell contains land and a crossing road but has its centre in water.
    boundary = gpd.GeoDataFrame(
        geometry=[box(0, 0, 3, 1).difference(box(1.25, .25, 1.75, .75))],
        crs=candidates.crs,
    )
    roads = gpd.GeoDataFrame(
        geometry=[LineString([(0.5, .5), (2.5, .5)])], crs=candidates.crs,
    )
    assert list(retain_centroid_cells(candidates, boundary).index) == [0, 2]
    retained = retain_centroid_cells(candidates, boundary, roads)
    assert list(retained.index) == [0, 1, 2]
    assert retained.retention_reason.tolist() == ["centroid", "nrn_road", "centroid"]
    assert retained.geometry.equals(candidates.loc[[0, 1, 2]].geometry)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (LineString([(0.2, .5), (.8, .5)]), [0]),  # no excluded-cell overlap
        (LineString([(0.5, .5), (1, 0)]), [0]),  # corner touch only
        (LineString([(1, 0), (2, 0)]), [0, 1]),  # road follows cell boundary
        (LineString([(1.2, .5), (1.8, .5)]), [0, 1]),
    ],
)
def test_nrn_requires_positive_length_overlap(line, expected):
    boundary = gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs="EPSG:3347")
    roads = gpd.GeoDataFrame(geometry=[line], crs=boundary.crs)
    retained = retain_centroid_cells(_candidate_grid(), boundary, roads)
    assert list(retained.index) == expected


def test_nrn_retention_reprojects_evidence():
    boundary = gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs="EPSG:3347")
    roads = gpd.GeoDataFrame(
        geometry=[LineString([(0.5, .5), (1.8, .5)])], crs=boundary.crs,
    ).to_crs(4326)
    assert list(retain_centroid_cells(_candidate_grid(), boundary, roads).index) == [0, 1]


def test_empty_road_layer_preserves_centroid_selection():
    boundary = gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs="EPSG:3347")
    roads = gpd.GeoDataFrame(geometry=[], crs=boundary.crs)
    assert list(retain_centroid_cells(_candidate_grid(), boundary, roads).index) == [0]


def test_retention_roads_require_matching_upstream_product(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from geocanoe.geospatial import basemaps

    monkeypatch.setattr(basemaps, "PROCESSED_NRN", tmp_path)
    config = SimpleNamespace(
        study_area=SimpleNamespace(label="test", provinces=("ON",)),
        road_connectivity=SimpleNamespace(road_layer="freight_access"),
        roads=SimpleNamespace(networks=("freight_access",)),
    )
    with pytest.raises(FileNotFoundError, match="roads Silver stage first"):
        load_retention_roads(config)
    roads = gpd.GeoDataFrame(
        {"study_area": ["test"], "province_codes": ["MB"], "province": ["ON"]},
        geometry=[LineString([(0, 0), (2, 0)])], crs=3347,
    )
    path = tmp_path / "test_filtered_road_networks.gpkg"
    roads.to_file(path, layer="freight_access")
    with pytest.raises(ValueError, match="province_codes"):
        load_retention_roads(config)
    roads["province_codes"] = "ON"
    roads.to_file(path, layer="freight_access")
    assert len(load_retention_roads(config)) == 1


def test_rescued_cell_restores_road_enabled_rook_edges(tmp_path):
    from geocanoe.geospatial.basemaps import build_grid
    from geocanoe.geospatial.adjacency import build_region_adjacency
    from geocanoe.geospatial.road_connectivity import (
        build_road_region_overlay,
        build_strong_road_connections,
    )

    x, y = 6000000, 1500000
    boundary = gpd.GeoDataFrame(
        {"study_area": ["test"], "province_codes": ["ON"], "province": ["ON"]},
        geometry=[box(x, y, x+3000, y+1000).difference(
            box(x+1250, y+250, x+1750, y+750),
        )], crs=3347,
    )
    roads = gpd.GeoDataFrame(
        {"road_id": [0], "road_layer": ["freight_access"], "ROADCLASS": ["Arterial"]},
        geometry=[LineString([(x+500, y+500), (x+2500, y+500)])], crs=3347,
    )
    grid = build_grid(boundary, "projected", 1, "centroid", 6, roads=roads)
    assert grid.retention_reason.tolist() == ["centroid", "nrn_road", "centroid"]
    path = tmp_path / "grid.gpkg"
    grid.to_file(path, layer="regions")
    nodes, edges = build_region_adjacency(path, 6, "R-999")
    overlay = build_road_region_overlay(roads, nodes)
    connections = build_strong_road_connections(edges, overlay)
    assert len(nodes) == 3
    assert nodes.retention_reason.tolist() == grid.retention_reason.tolist()
    assert len(connections) == 4
    assert connections.has_road_connection.all()


def test_configured_build_exports_road_retention_provenance(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from geocanoe.geospatial import basemaps

    # This integration check exercises data exports, not the GUI plotting backend.
    monkeypatch.setattr(basemaps, "save_basemap_preview", lambda **kwargs: None)

    x, y = 6000000, 1500000
    boundary = gpd.GeoDataFrame(
        {"study_area": ["test"], "province_codes": ["ON"]},
        geometry=[box(x, y, x+2000, y+1000).difference(
            box(x+1250, y+250, x+1750, y+750),
        )], crs=3347,
    )
    roads = gpd.GeoDataFrame(
        {"study_area": ["test"], "province_codes": ["ON"], "province": ["ON"]},
        geometry=[LineString([(x+500, y+500), (x+1800, y+500)])], crs=3347,
    )
    roads.to_file(tmp_path / "test_filtered_road_networks.gpkg", layer="freight_access")
    monkeypatch.setattr(basemaps, "PROCESSED_NRN", tmp_path)
    config = SimpleNamespace(
        study_area=SimpleNamespace(label="test", provinces=("ON",)),
        road_connectivity=SimpleNamespace(road_layer="freight_access"),
        roads=SimpleNamespace(networks=("freight_access",)),
        basemaps=SimpleNamespace(
            grid_types=("projected",), projected_resolutions_km=(1,),
            geographic_resolutions_deg=(), keep_method="centroid", coordinate_precision=6,
        ),
    )
    summary = basemaps.build_all_basemaps(boundary, "test", tmp_path, config)
    assert summary.nrn_rescued_regions.tolist() == [1]
    assert summary.retention_road_layer.tolist() == ["freight_access"]
    result = gpd.read_file(tmp_path / summary.output_file.iloc[0])
    assert result.retention_reason.tolist() == ["centroid", "nrn_road"]
    assert set(result.retention_road_layer) == {"freight_access"}
    assert result.loc[result.retention_reason.eq("nrn_road"), "retention_road_province"].tolist() == ["ON"]


@pytest.mark.parametrize("reverse", [False, True])
def test_road_jurisdiction_uses_overlap_length_and_stable_ties(reverse):
    boundary = gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)], crs=3347)
    roads = gpd.GeoDataFrame(
        {"province": ["QC", "ON", "ON"]},
        geometry=[LineString([(1, .2), (2, .2)]),
                  LineString([(1, .4), (1.5, .4)]),
                  LineString([(1.5, .6), (2, .6)])], crs=3347,
    )
    if reverse:
        roads = roads.iloc[::-1]
    result = retain_centroid_cells(_candidate_grid(), boundary, roads)
    assert result.loc[1, "retention_road_province"] == "ON"
