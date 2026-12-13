"""Apply existing corridor policy to pipeline CAPEX segments only."""
from __future__ import annotations

import numpy as np
import pandas as pd


def validate_cost_bundle(greenfield, no_row, expected_config=None):
    """Reject mixed or stale Silver curves rather than silently applying them."""
    import hashlib
    import json
    from pathlib import Path
    manifest_path = greenfield.parent / "h2_cost_models_manifest.json"
    if no_row is None or not manifest_path.is_file():
        raise ValueError("ROW cost curves require a verified Silver H2 cost bundle; rebuild C1 and C2")
    manifest = json.loads(manifest_path.read_text())
    for name, expected in manifest["files"].items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Invalid cost bundle path")
        path = greenfield.parent / relative
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Stale H2 cost bundle: {name}; rebuild C1 and C2")
    for path in (greenfield, no_row):
        if path.relative_to(greenfield.parent).as_posix() not in manifest["files"]:
            raise ValueError("Required ROW curve is absent from the Silver cost bundle")
    if expected_config is not None:
        engineering = json.loads((greenfield.parent / "h2_engineering_manifest.json").read_text())
        if engineering["config_sha256"] != hashlib.sha256(expected_config.read_bytes()).hexdigest():
            raise ValueError("Silver H2 assumptions differ from the active build profile; rebuild C1 and C2")


def validate_curve_pair(greenfield: pd.DataFrame, no_row: pd.DataFrame | None) -> None:
    from geocanoe.schema.build import validate_h2_eos_template
    if no_row is None:
        raise ValueError("no_row_curve requires a prepared no-ROW EOS template")
    validate_h2_eos_template(no_row)
    columns = ["segment", "capacity_lower", "capacity_upper"]
    a, b = (frame.sort_values("segment").reset_index(drop=True) for frame in (greenfield, no_row))
    if len(a) != len(b) or not np.allclose(a[columns], b[columns]):
        raise ValueError("ROW curves must have identical capacity bounds and segments")
    for column in ("cost_lower_per_km", "cost_upper_per_km"):
        if (b[column] > a[column] + 1e-8).any():
            raise ValueError("No-ROW curve cannot exceed the greenfield curve")


def row_link_lookup(links: pd.DataFrame) -> pd.DataFrame:
    if "has_ng_row_connection" not in links or not links.has_ng_row_connection.isin([True, False]).all():
        raise ValueError("ROW cost policy requires complete boolean ROW evidence")
    if links.edge_region.duplicated().any():
        raise ValueError("Duplicate ROW link IDs")
    lookup = links.set_index("edge_region")[["has_ng_row_connection", "distance_km"]]
    for edge in links.itertuples(index=False):
        reverse = f"{edge.region_to}-{edge.region_from}"
        if reverse not in lookup.index or lookup.loc[reverse, "has_ng_row_connection"] != edge.has_ng_row_connection:
            raise ValueError("ROW evidence must be symmetric on reverse edges")
    return lookup


def apply_row_curve(mapped, links, no_row, stacks, mode, policy, multiplier):
    """Replace per-km CAPEX before distance scaling; never modify OPEX distances."""
    from geocanoe.schema.build import stack_pipeline_eos_template
    lookup = row_link_lookup(links)
    selected = mapped.region.map(lookup.has_ng_row_connection).astype(bool)
    if mode == "no_row_curve":
        curve = stack_pipeline_eos_template(no_row, stacks).set_index("segment")
        for column in ("cost_lower_per_km", "cost_upper_per_km"):
            mapped.loc[selected, column] = mapped.loc[selected, "segment"].map(curve[column])
    elif mode == "multiplier":
        mapped.loc[selected, ["cost_lower_per_km", "cost_upper_per_km"]] *= multiplier
    else:
        raise ValueError(f"Unsupported ROW cost model: {mode}")
    if policy == "override":
        mapped.loc[selected, "pipeline_capex_distance_km"] = mapped.loc[selected, "region"].map(lookup.distance_km)
    elif policy != "retain":
        raise ValueError(f"Unsupported ROW penalty policy: {policy}")
    return mapped
