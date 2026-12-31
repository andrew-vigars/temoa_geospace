"""Apply selected Gold economic weights to reusable Silver route exposure."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

from geocanoe.acquisition.era5_renewables import identity, sha256
from geocanoe.geospatial.pipeline_exposures import (
    cached_table,
    apply_penalty_profile,
    prepare_pipeline_exposures,
)
from geocanoe.registry.pipeline_impedance import PipelinePenaltyRegistry


def resolve_gold_penalties(
    config, profile_name: str, graph_path: Path, impedance_root: Path, registry_path: Path,
) -> Path:
    """Resolve a Gold-owned weighted edge table from Silver physical lengths."""
    registry = PipelinePenaltyRegistry(registry_path)
    profile = registry.get_profile(profile_name)
    exposure_path, exposures, inputs = prepare_pipeline_exposures(
        config, profile, graph_path, impedance_root
    )
    policy_inputs = {
        "exposure_file": exposure_path.relative_to(impedance_root).as_posix(),
        "exposure_sha256": sha256(exposure_path),
        "exposure_inputs": inputs,
        "profile": profile_name,
        "registry_sha256": sha256(registry.path),
        "profile_definition": json.loads(json.dumps(asdict(profile))),
    }
    cache = impedance_root / config.build_id / "gold_profiles" / graph_path.stem
    output = cache / f"{profile_name}_{identity(policy_inputs)}.csv"
    cached_table(output, policy_inputs, lambda: apply_penalty_profile(exposures, profile))
    return output
