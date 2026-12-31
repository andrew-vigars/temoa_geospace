"""Prepare reusable physical route exposure from Silver spatial evidence."""
from __future__ import annotations

from dataclasses import asdict
from inspect import getfile, getsource
from hashlib import sha256 as hash_bytes
import json
from pathlib import Path
from uuid import uuid4

import geopandas as gpd
import pandas as pd

from geocanoe.acquisition.era5_renewables import identity, sha256
from geocanoe.geospatial.pipeline_edge_impedance import (
    EVIDENCE_LAYER,
    EVIDENCE_SPECS,
    calculate_edge_impedance,
)
from geocanoe.geospatial.pipeline_impedance import ScalarPenaltyLayer, calculate_pipeline_effective_distance
from geocanoe.geospatial.population_impedance import (
    classify_population_density, population_evidence_stem,
)
from geocanoe.registry.pipeline_impedance import PipelinePenaltyProfile


def band_geometry_identity(profile: PipelinePenaltyProfile) -> list[dict]:
    """Identify the density intervals without their economic weights."""
    return [
        {key: value for key, value in asdict(band).items() if key != "factor"}
        for band in profile.layers["population_exposure"].bands
    ]


def source_geometry_identity(profile: PipelinePenaltyProfile) -> dict:
    """Identify spatial source definitions without penalty factors."""
    return {
        name: {"source": layer.source_id, "method": layer.penalty_method,
               "density_field": layer.density_field, "spatial_scope": layer.spatial_scope}
        for name, layer in profile.layers.items()
    }


def profile_evidence_paths(profile, evidence_dir, evidence_paths=None):
    """Resolve scope-specific population evidence alongside common layers."""
    paths = dict(evidence_paths or {
        name: evidence_dir / filename for name, (filename, _) in EVIDENCE_SPECS.items()
    })
    stem = population_evidence_stem(profile.layers["population_exposure"].spatial_scope)
    paths["population_exposure"] = paths["population_exposure"].parent / f"{stem}.gpkg"
    return paths


def calculate_exposures(
    edges: gpd.GeoDataFrame,
    layers: dict[str, gpd.GeoDataFrame],
    profile: PipelinePenaltyProfile,
) -> pd.DataFrame:
    """Intersect routes once per physical layer and density band, with unit factors."""
    unit_layers = []
    for name in ("aboriginal_lands", "nhn_waterbodies"):
        features = layers[name].assign(unit_factor=1.0)
        # Silver has already dissolved overlapping polygons; preserve its additive
        # feature-level intersection convention, including shared boundaries.
        unit_layers.append(ScalarPenaltyLayer(name, features, factor_column="unit_factor"))
    population = layers["population_exposure"].assign(unit_factor=1.0)
    classified = classify_population_density(
        population["population_density_per_km2"], profile.layers["population_exposure"].bands
    )
    for index, band in enumerate(profile.layers["population_exposure"].bands):
        selected = population.loc[classified.density_band.eq(band.name)]
        unit_layers.append(
            ScalarPenaltyLayer(f"population_band_{index}", selected, factor_column="unit_factor")
        )
    weighted = calculate_edge_impedance(edges, unit_layers)
    columns = ["edge_region", "region_from", "region_to", "physical_distance_km"]
    columns.extend(f"{layer.name}_intersection_km" for layer in unit_layers)
    return pd.DataFrame(weighted[columns])


EXPOSURE_ALGORITHM_SHA256 = hash_bytes(getsource(calculate_exposures).encode()).hexdigest()
EDGE_INTERSECTION_SHA256 = hash_bytes(getsource(calculate_edge_impedance).encode()).hexdigest()


def apply_penalty_profile(
    exposures: pd.DataFrame, profile: PipelinePenaltyProfile
) -> pd.DataFrame:
    """Apply economic weights to measured kilometres, without spatial operations."""
    result = exposures.copy()
    penalty_columns = []
    for name in ("aboriginal_lands", "nhn_waterbodies"):
        column = f"{name}_penalty_km"
        result[column] = result[f"{name}_intersection_km"] * profile.layers[name].applied_scalar
        penalty_columns.append(column)
    population = profile.layers["population_exposure"]
    lengths = []
    result["population_exposure_penalty_km"] = 0.0
    for index, band in enumerate(population.bands):
        column = f"population_band_{index}_intersection_km"
        lengths.append(column)
        if population.enabled:
            result["population_exposure_penalty_km"] += result[column] * band.factor
    result["population_exposure_intersection_km"] = result[lengths].sum(axis=1)
    penalty_columns.append("population_exposure_penalty_km")
    result["total_penalty_km"] = result[penalty_columns].sum(axis=1)
    result["effective_distance_km"] = result["physical_distance_km"] + result["total_penalty_km"]
    result["cost_distance_multiplier"] = result["effective_distance_km"] / result["physical_distance_km"]
    result["penalty_distance_fraction"] = result["total_penalty_km"] / result["physical_distance_km"]
    return result


def _load_evidence(paths, records, config, profile):
    layers = {}
    for name, path in paths.items():
        record = records[name]
        layer = profile.layers[name]
        expected_method = (
            "population_density_band_factor" if name == "population_exposure"
            else "additional_distance_factor"
        )
        if (
            record["build_id"] != config.build_id
            or record["study_area"] != config.study_area.label
            or record["layer"]["source_id"] != layer.source_id
            or record["layer"]["penalty_method"] != expected_method
            or layer.penalty_method != expected_method
        ):
            raise ValueError(f"Gold penalty profile requires different Silver evidence: {name}")
        if name == "population_exposure" and (
            layer.density_field != "population_density_per_km2"
            or layer.spatial_scope != record["layer"]["spatial_scope"]
            or not layer.bands
        ):
            raise ValueError("Gold penalty profile requires a different population evidence definition")
        features = gpd.read_file(path, layer=EVIDENCE_LAYER)
        for field, expected in (
            ("build_id", config.build_id),
            ("study_area", config.study_area.label),
            ("source_id", layer.source_id),
        ):
            if not features.empty and not features[field].eq(expected).all():
                raise ValueError(f"Silver evidence does not match Gold {name}/{field}")
        layers[name] = features
    return layers


def cached_table(path: Path, inputs: dict, build) -> pd.DataFrame:
    """Publish or verify a deterministic, checksum-bound derived CSV."""
    manifest = path.with_suffix(".json")
    if manifest.is_file():
        captured = json.loads(manifest.read_text(encoding="utf-8"))
        if captured["inputs"] != inputs or captured["sha256"] != sha256(path):
            raise ValueError(f"Pipeline impedance cache is inconsistent: {path}")
        print(f"Reusing impedance cache: {path}", flush=True)
        return pd.read_csv(path)
    result = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    token = uuid4().hex
    # Keep temporary names independent of the profile's potentially long name:
    # Windows may reject the final filename plus a UUID suffix at MAX_PATH.
    temporary_csv = path.with_name(f".{token}.csv.part")
    temporary_manifest = manifest.with_name(f".{token}.json.part")
    try:
        result.to_csv(temporary_csv, index=False)
        temporary_manifest.write_text(
            json.dumps({"inputs": inputs, "sha256": sha256(temporary_csv)}, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_csv.replace(path)
        temporary_manifest.replace(manifest)
    finally:
        temporary_csv.unlink(missing_ok=True)
        temporary_manifest.unlink(missing_ok=True)
    return result


def prepare_pipeline_exposures(
    config, profile: PipelinePenaltyProfile, graph_path: Path, impedance_root: Path,
    *, evidence_paths: dict[str, Path] | None = None, output_root: Path | None = None,
) -> tuple[Path, pd.DataFrame, dict]:
    """Return Silver intersection lengths independent of the economic weights.

    The cache can also be prepared from an existing pre-exposure Silver build,
    without regenerating polygons or graph geometry.
    """
    if set(profile.layers) != set(EVIDENCE_SPECS):
        raise ValueError("Gold penalty profile requires the three supported Silver evidence layers")
    evidence = impedance_root / config.build_id / "evidence"
    paths = profile_evidence_paths(profile, evidence, evidence_paths)
    manifests = {name: path.with_name(f"{path.stem}_manifest.json") for name, path in paths.items()}
    missing = [str(path) for path in (*paths.values(), *manifests.values()) if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Pipeline profile {profile.name!r} requires missing Silver evidence: {missing}. "
            "Run Silver population impedance (P0) and edge impedance (I1) for this build."
        )
    records = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in manifests.items()}
    for name, record in records.items():
        layer = profile.layers[name]
        if record["layer"]["source_id"] != layer.source_id:
            raise ValueError(f"Gold penalty profile requires a different Silver source: {name}")
    inputs = {
        "version": 1,
        "implementation": {
            "exposure_adapter": EXPOSURE_ALGORITHM_SHA256,
            "edge_intersections": EDGE_INTERSECTION_SHA256,
            "geometry": sha256(Path(getfile(calculate_pipeline_effective_distance))),
            "population_bands": sha256(Path(getfile(classify_population_density))),
        },
        "graph_sha256": sha256(graph_path),
        "build_id": config.build_id,
        "study_area": config.study_area.label,
        "evidence": {
            name: {"geometry": sha256(path), "manifest": sha256(manifests[name])}
            for name, path in paths.items()
        },
        "geometry_definition": source_geometry_identity(profile),
        "density_bands": band_geometry_identity(profile),
    }
    cache = (output_root or impedance_root / config.build_id / "exposures") / graph_path.stem
    exposure_path = cache / f"exposures_{identity(inputs)}.csv"

    def build():
        print("Silver: measuring reusable physical pipeline intersections.", flush=True)
        return calculate_exposures(
            gpd.read_file(graph_path, layer="edges"),
            _load_evidence(paths, records, config, profile),
            profile,
        )

    exposures = cached_table(exposure_path, inputs, build)
    return exposure_path, exposures, inputs
