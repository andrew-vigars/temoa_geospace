"""Apply existing corridor policy to pipeline CAPEX segments only."""
from __future__ import annotations

import numpy as np
import pandas as pd


def validate_cost_bundle(greenfield, no_row, expected_config=None):
    """Verify the fixed observations and fitted curves used for ROW CAPEX.

    ``greenfield`` and ``no_row`` are EOS-template paths inside one Silver H2
    output bundle. Its manifest must list both templates and every listed
    file must retain its checksum. When ``expected_config`` is supplied, the
    engineering manifest must also match that TOML's exact bytes. Return
    nothing; invalid paths, missing bundle identity or stale hashes raise
    ``ValueError``. This reads files but never prepares or refits a model.
    """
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
    """Require comparable greenfield and no-ROW economies-of-scale templates.

    The DataFrames must share segment IDs and lower/upper capacity bounds.
    The no-ROW template must satisfy the ordinary H2 template contract, and
    neither per-kilometre CAPEX endpoint may exceed its greenfield counterpart
    beyond numerical tolerance. Missing or incompatible data raises
    ``ValueError``. Tables are not modified; this check does not fit curves.
    """
    from geocanoe.schema.build import validate_h2_eos_template
    if no_row is None:
        raise ValueError("no_row_curve requires a prepared no-ROW EOS template")
    validate_h2_eos_template(no_row, source_tech=greenfield["tech_or_group"].iloc[0])
    columns = ["segment", "capacity_lower", "capacity_upper"]
    a, b = (frame.sort_values("segment").reset_index(drop=True) for frame in (greenfield, no_row))
    if len(a) != len(b) or not np.allclose(a[columns], b[columns]):
        raise ValueError("ROW curves must have identical capacity bounds and segments")
    for column in ("cost_lower_per_km", "cost_upper_per_km"):
        if (b[column] > a[column] + 1e-8).any():
            raise ValueError("No-ROW curve cannot exceed the greenfield curve")


def row_link_lookup(links: pd.DataFrame) -> pd.DataFrame:
    """Index directed links after checking complete and symmetric ROW flags.

    ``links`` must contain unique ``edge_region`` values, endpoints, physical
    ``distance_km`` and explicit boolean ``has_ng_row_connection`` values.
    Return the flag and distance columns indexed by edge ID. Missing reverse
    edges or inconsistent eligibility raise ``ValueError``. Reverse symmetry
    prevents the same physical corridor receiving direction-dependent savings.
    """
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
    """Apply one ROW CAPEX policy to already-expanded pipeline EOS segments.

    Parameters
    ----------
    mapped : pandas.DataFrame
        Gold segment rows with directed edge IDs in ``region``, segment IDs,
        per-kilometre CAPEX endpoints and ``pipeline_capex_distance_km``.
    links : pandas.DataFrame
        Complete directed graph links and symmetric ROW eligibility evidence.
    no_row : pandas.DataFrame or None
        Component-derived no-ROW template, required for ``no_row_curve``.
    stacks : int
        Number of complete capacity curves tiled for this technology.
    mode : {'no_row_curve', 'multiplier'}
        Replace the eligible curve or discount its existing CAPEX endpoints.
    policy : {'retain', 'override'}
        Preserve weighted CAPEX distance or replace it with physical kilometres.
    multiplier : float
        CAPEX factor used only in multiplier mode; validated by configuration.

    Returns
    -------
    pandas.DataFrame
        The same ``mapped`` object, modified in place for eligible rows only.

    Notes
    -----
    Call before multiplying costs by distance. Capacity bounds and OPEX
    distances are untouched; component savings and multiplier savings never
    stack. Unsupported modes or policies raise ``ValueError``.
    """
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
