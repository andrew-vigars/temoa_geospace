from __future__ import annotations

from pathlib import Path

from geocanoe.registry.geospatial_sources import GeospatialSourceRegistry
from geocanoe.registry.pipeline_impedance import PipelinePenaltyRegistry


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_committed_penalty_profiles_are_audited_and_sources_are_registered() -> None:
    penalties = PipelinePenaltyRegistry(
        PROJECT_ROOT / "registry" / "pipeline_impedance_penalties.yaml"
    )
    sources = GeospatialSourceRegistry(
        PROJECT_ROOT / "registry" / "geospatial_sources.yaml"
    )

    disabled = penalties.get_layer("no_penalties", "aboriginal_lands")
    legacy = penalties.get_layer("legacy_reference_v1", "aboriginal_lands")
    disabled_nhn = penalties.get_layer("no_penalties", "nhn_waterbodies")
    legacy_nhn = penalties.get_layer("legacy_reference_v1", "nhn_waterbodies")
    disabled_population = penalties.get_layer("no_penalties", "population_exposure")
    legacy_population = penalties.get_layer(
        "legacy_reference_v1", "population_exposure"
    )
    morgan_aboriginal = penalties.get_layer(
        "morgan_screening_v1", "aboriginal_lands"
    )
    morgan_nhn = penalties.get_layer("morgan_screening_v1", "nhn_waterbodies")
    morgan_population = penalties.get_layer(
        "morgan_screening_v1", "population_exposure"
    )

    assert disabled.enabled is False
    assert disabled.applied_scalar == 0.0
    assert legacy.enabled is True
    assert legacy.scalar == 9.0
    assert legacy.applied_scalar == 9.0
    assert "unvalidated" in legacy.evidence_status
    assert legacy.source_id in sources.list_ids()
    assert disabled_nhn.applied_scalar == 0.0
    assert legacy_nhn.enabled is True
    assert legacy_nhn.scalar == 9.0
    assert legacy_nhn.source_id in sources.list_ids()
    assert disabled_population.enabled is False
    assert legacy_population.enabled is True
    assert legacy_population.penalty_method == "population_density_band_factor"
    assert [band.factor for band in legacy_population.bands] == [0.0, 0.11, 0.43, 0.82]
    assert legacy_population.source_id in sources.list_ids()
    assert morgan_aboriginal.enabled is False
    assert morgan_nhn.enabled is False
    assert morgan_population.enabled is True
    assert [band.factor for band in morgan_population.bands] == [0.0, 0.0, 0.0, 1.0]
    assert "provisional" in morgan_population.evidence_status
    assert morgan_population.source_id in sources.list_ids()
    full = penalties.get_profile("literature_screening_v1")
    masked = penalties.get_profile("literature_screening_masked_v1")
    assert full.layers["population_exposure"].spatial_scope == "statcan_full_da"
    assert masked.layers["population_exposure"].spatial_scope == "statcan_population_centres"
    assert full.layers["population_exposure"].bands == masked.layers["population_exposure"].bands
    assert full.layers["nhn_waterbodies"].applied_scalar == 4.0
    assert full.layers["aboriginal_lands"].applied_scalar == 0.0
    for layer in full.layers.values():
        assert layer.source_id in sources.list_ids()
        assert layer.citation and layer.url
