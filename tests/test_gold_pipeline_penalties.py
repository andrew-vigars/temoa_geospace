import json
from pathlib import Path
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, box

from geocanoe.geospatial.pipeline_edge_impedance import EVIDENCE_LAYER, calculate_edge_impedance
from geocanoe.geospatial import pipeline_edge_impedance
from geocanoe.geospatial.pipeline_impedance import ScalarPenaltyLayer
from geocanoe.geospatial.population_impedance import classify_population_density
from geocanoe.registry.pipeline_impedance import PipelinePenaltyRegistry
from geocanoe.geospatial import pipeline_exposures as exposures
from geocanoe.schema import pipeline_penalties as penalties


REGISTRY = Path(__file__).resolve().parents[1] / "registry/pipeline_impedance_penalties.yaml"


def test_gold_penalty_profiles_share_intersections_and_preserve_legacy_results(tmp_path, monkeypatch):
    registry = PipelinePenaltyRegistry(REGISTRY)
    legacy = registry.get_profile("legacy_reference_v1")
    morgan = registry.get_profile("morgan_screening_v1")
    assert exposures.band_geometry_identity(legacy) == exposures.band_geometry_identity(morgan)
    edges = gpd.GeoDataFrame(
        {"edge_region": ["R0-R1", "R1-R0"], "region_from": ["R0", "R1"],
         "region_to": ["R1", "R0"], "distance_km": [4.0, 4.0]},
        geometry=[LineString([(0, 0), (4000, 0)]), LineString([(4000, 0), (0, 0)])],
        crs=3347,
    )
    graph = tmp_path / "demo_graph_edges.gpkg"
    edges.to_file(graph, layer="edges")
    config = SimpleNamespace(
        build_id="demo", study_area=SimpleNamespace(label="demo"), source_path=tmp_path / "profile.toml",
        pipeline_impedance=SimpleNamespace(enabled=True, penalty_registry=str(REGISTRY),
                                          penalty_profile="legacy_reference_v1"),
    )
    root = tmp_path / "impedance"
    evidence = root / config.build_id / "evidence"
    evidence.mkdir(parents=True)
    layers = {
        "aboriginal_lands": gpd.GeoDataFrame(geometry=[box(0, -1, 1000, 1)], crs=3347),
        "nhn_waterbodies": gpd.GeoDataFrame(geometry=[box(1000, -1, 2000, 1)], crs=3347),
        "population_exposure": gpd.GeoDataFrame(
            {"population_density_per_km2": [200, 1500]},
            geometry=[box(2000, -1, 3000, 1), box(3000, -1, 4000, 1)], crs=3347,
        ),
    }
    for name, features in layers.items():
        layer = legacy.layers[name]
        features["build_id"] = "demo"
        features["study_area"] = "demo"
        features["source_id"] = layer.source_id
        features.to_file(evidence / f"{name}.gpkg", layer=EVIDENCE_LAYER)
        (evidence / f"{name}_manifest.json").write_text(json.dumps({
            "build_id": "demo", "study_area": "demo",
            "layer": {"source_id": layer.source_id, "penalty_method": layer.penalty_method,
                      "spatial_scope": layer.spatial_scope},
        }))
    literature = registry.get_profile("literature_screening_v1")
    with pytest.raises(FileNotFoundError, match="Run Silver population impedance"):
        penalties.resolve_gold_penalties(config, literature.name, graph, root, REGISTRY)
    full = gpd.GeoDataFrame(
        {"population_density_per_km2": [3000, 200, 1500], "build_id": "demo",
         "study_area": "demo", "source_id": literature.layers["population_exposure"].source_id},
        geometry=[box(0, -1, 1000, 1), box(2000, -1, 3000, 1), box(3000, -1, 4000, 1)],
        crs=3347,
    )
    full.to_file(evidence / "population_exposure_full_da.gpkg", layer=EVIDENCE_LAYER)
    (evidence / "population_exposure_full_da_manifest.json").write_text(json.dumps({
        "build_id": "demo", "study_area": "demo",
        "layer": {"source_id": literature.layers["population_exposure"].source_id,
                  "penalty_method": "population_density_band_factor", "spatial_scope": "statcan_full_da"},
    }))
    old_layers = [
        ScalarPenaltyLayer(name, layers[name].assign(factor=legacy.layers[name].scalar), factor_column="factor")
        for name in ("aboriginal_lands", "nhn_waterbodies")
    ]
    pop = layers["population_exposure"].copy()
    pop["factor"] = classify_population_density(pop.population_density_per_km2, legacy.layers["population_exposure"].bands).configured_factor
    old_layers.append(ScalarPenaltyLayer("population_exposure", pop, factor_column="factor"))
    expected = calculate_edge_impedance(edges, old_layers)
    edges["resolution"] = 4.0
    edges["resolution_unit"] = "km"
    edges.to_file(graph, layer="edges")
    monkeypatch.setattr(pipeline_edge_impedance, "PROCESSED_PIPELINE_IMPEDANCE", root)
    monkeypatch.setattr(pipeline_edge_impedance, "_plot_preview", lambda *args, **kwargs: None)
    silver = pipeline_edge_impedance.run_pipeline_edge_impedance_build(config, graph_paths=[graph])
    silver_path = Path(silver["physical_exposures"]["demo"][0])
    assert silver_path.is_file()
    assert "exposures" in silver_path.parts

    def fail_overlay(*args, **kwargs):
        raise AssertionError("Gold should reuse Silver measured exposure")

    monkeypatch.setattr(exposures, "calculate_exposures", fail_overlay)
    actual = penalties.resolve_gold_penalties(config, legacy.name, graph, root, REGISTRY)
    np.testing.assert_allclose(pd.read_csv(actual).effective_distance_km, expected.effective_distance_km)

    morgan_path = penalties.resolve_gold_penalties(config, morgan.name, graph, root, REGISTRY)
    control = penalties.resolve_gold_penalties(config, "no_penalties", graph, root, REGISTRY)
    np.testing.assert_allclose(pd.read_csv(morgan_path).effective_distance_km, [5, 5])
    np.testing.assert_allclose(pd.read_csv(control).effective_distance_km, [4, 4])
    full_path = penalties.resolve_gold_penalties(config, literature.name, graph, root, REGISTRY)
    masked_path = penalties.resolve_gold_penalties(config, "literature_screening_masked_v1", graph, root, REGISTRY)
    np.testing.assert_allclose(pd.read_csv(full_path).effective_distance_km, [12, 12])
    np.testing.assert_allclose(pd.read_csv(masked_path).effective_distance_km, [9, 9])
    assert actual != morgan_path
    assert len(list(silver_path.parent.glob("exposures_*.csv"))) == 3
    assert set(pd.read_csv(actual).edge_region) == set(edges.edge_region)
