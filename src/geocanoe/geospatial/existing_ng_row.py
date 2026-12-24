"""GEM pipeline catalog and shared-boundary ROW evidence (notebook 26)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, shape
from shapely.prepared import prep

from geocanoe.acquisition.gem_pipelines import sha256, verify_package
from geocanoe.paths import find_project_root

METHOD = "shared_boundary_intersects_v1"


def row_root(config) -> Path:
    """Return the build-specific Silver ROW output root without creating it."""
    return find_project_root() / "data_files/processed/existing_ng_row" / config.build_id


def _manifest(path: Path, data: dict):
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def build_pipeline_catalog(config) -> dict:
    """Build source-project and continuous-part evidence before grid mapping.

    Parameters
    ----------
    config : GeospatialBuildConfig
        Study area, build identity and ``existing_ng_row`` source filters.
        The dissolved Silver study boundary and verified GEM package must exist.

    Returns
    -------
    dict
        Output directory, project count and source-part count, or an empty
        dictionary when ROW processing is disabled.

    Notes
    -----
    Canada-tagged or study-intersecting projects remain in the catalog even
    when geometry or quality makes them ineligible. Multipart routes are
    exploded into original continuous parts in EPSG:3347, retaining stable
    part identifiers before any grid clipping. The function writes project
    and quality CSVs, route geometry, attribution and a checksum manifest under
    ``existing_ng_row/<build_id>/catalog``. It does not infer pipe capacity,
    usable land rights or ownership rights.
    """
    settings = config.existing_ng_row
    if not settings.enabled:
        return {}
    root = find_project_root()
    boundary_path = root / "data_files/processed/basemaps" / f"{config.study_area.label}_boundary_wgs84.gpkg"
    source = root / "data_files/raw/existing_natural_gas_pipelines/gem" / settings.snapshot_id
    manifest = verify_package(source)
    if manifest["snapshot_id"] != settings.snapshot_id:
        raise ValueError("Configured GEM snapshot differs from raw package")
    with zipfile.ZipFile(source / "pipelines.geojson.zip") as archive:
        features = json.loads(archive.read(manifest["geojson_payload"]["packaged_member"]))["features"]
    boundary_rows = gpd.read_file(boundary_path).to_crs(3347)
    # Basemaps already store a dissolved boundary. Re-unioning its millions of
    # coastline vertices is both unnecessary and prohibitively expensive.
    boundary = boundary_rows.geometry.iloc[0] if len(boundary_rows) == 1 else boundary_rows.geometry.union_all()
    prepared_boundary = prep(boundary)
    projected_geometries = gpd.GeoSeries(
        [shape(f["geometry"]) if f.get("geometry") else None for f in features], crs=4326,
    ).to_crs(3347)
    catalog, routes, quality = [], [], []
    for feature, projected in zip(features, projected_geometries, strict=True):
        properties = feature["properties"].copy()
        key = str(properties["ProjectID"])
        tagged = "Canada" in [s.strip() for s in str(properties.get("CountriesOrAreas", "")).split(",")]
        overlap = projected is not None and prepared_boundary.intersects(projected)
        if not (tagged or overlap):
            continue
        parts = list(projected.geoms) if projected is not None and projected.geom_type == "MultiLineString" else [projected]
        accuracy = {"very high (within meters)": "veryhigh"}.get(properties["RouteAccuracy"], properties["RouteAccuracy"])
        eligible = properties["Status"] in settings.statuses and accuracy in settings.route_accuracy
        valid_parts = [(i, part) for i, part in enumerate(parts) if part is not None and part.geom_type == "LineString" and part.is_valid and part.length > settings.minimum_line_length_m]
        reason = "eligible" if eligible and valid_parts else "status_or_accuracy" if not eligible else "missing_or_invalid_line"
        properties.update(source_snapshot_id=settings.snapshot_id, canada_tagged=tagged, intersects_study_area=bool(overlap))
        catalog.append(properties)
        quality.append({"ProjectID": key, "source_snapshot_id": settings.snapshot_id,
                        "has_geometry": projected is not None and not projected.is_empty,
                        "valid_line": bool(valid_parts), "route_accuracy": properties["RouteAccuracy"],
                        "route_type": properties.get("RouteType", ""), "status": properties["Status"],
                        "canada_tagged": tagged, "intersects_study_area": bool(overlap),
                        "eligible": reason == "eligible", "reason": reason, "source_part_count": len(valid_parts)})
        for i, part in valid_parts:
            routes.append({"ProjectID": key, "source_snapshot_id": settings.snapshot_id, "source_part_index": i,
                           "part_id": f"{settings.snapshot_id}:{key}:{i}", "geometry_sha256": hashlib.sha256(part.wkb).hexdigest(),
                           "mapped_length_km": part.length / 1000, "eligible": reason == "eligible", "geometry": part})
    out = row_root(config) / "catalog"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(catalog).to_csv(out / "pipeline_projects.csv", index=False)
    pd.DataFrame(quality).to_csv(out / "pipeline_quality.csv", index=False)
    route_columns = ["ProjectID", "source_snapshot_id", "source_part_index", "part_id", "geometry_sha256", "mapped_length_km", "eligible", "geometry"]
    gpd.GeoDataFrame(routes, columns=route_columns, geometry="geometry", crs=3347).to_file(out / "pipeline_routes.gpkg", layer="pipeline_routes", driver="GPKG")
    (out / "NOTICE.txt").write_bytes((source / "NOTICE.txt").read_bytes())
    _manifest(out / "manifest.json", {"snapshot_id": settings.snapshot_id, "source_manifest_sha256": sha256(source / "manifest.json"),
        "boundary_sha256": sha256(root / "data_files/processed/basemaps" / f"{config.study_area.label}_boundary_wgs84.gpkg"),
        "statuses": list(settings.statuses), "route_accuracy": list(settings.route_accuracy), "minimum_line_length_m": settings.minimum_line_length_m,
        "crs": "EPSG:3347", "schema_version": 1, "geometry_scope": "original continuous source parts, before grid clipping",
        "outputs": {p.name: sha256(p) for p in out.iterdir() if p.name != "manifest.json"}})
    return {"output_dir": str(out), "projects": len(catalog), "parts": len(routes)}


def map_row_connections(regions: gpd.GeoDataFrame, graph: pd.DataFrame, parts: gpd.GeoDataFrame, minimum_length_m: float = 1.0):
    """Identify directed graph edges supported by continuous pipeline parts.

    Parameters
    ----------
    regions : geopandas.GeoDataFrame
        Model cell polygons with unique ``region`` IDs and a declared CRS.
    graph : pandas.DataFrame
        All directed candidate edges, with unique ``edge_region`` identifiers
        and ``region_from`` / ``region_to`` endpoints present in ``regions``.
    parts : geopandas.GeoDataFrame
        Eligible original route parts with unique ``part_id``, ``ProjectID``
        and line geometry. Both geometry inputs are converted to EPSG:3347.
    minimum_length_m : float
        Strict minimum route length inside each endpoint cell, in metres.

    Returns
    -------
    tuple
        Edge table retaining every input edge and its ROW flags; qualifying
        edge-to-project/part lineage; presence metrics for every region; and
        the clipped part-to-cell overlay geometries.

    Raises
    ------
    ValueError
        IDs are duplicated or graph endpoints are absent from the basemap.

    Notes
    -----
    Eligibility requires the same original continuous part in both cells and
    an intersection with their shared boundary. Matching project names alone
    is insufficient. Reverse edges reuse the same corridor decision. The
    inputs are not mutated and this function performs no file I/O.
    """
    if not regions.region.is_unique or not graph.edge_region.is_unique or not parts.part_id.is_unique:
        raise ValueError("ROW regions, edge IDs and part IDs must be unique")
    regions = regions.to_crs(3347)
    parts = parts.to_crs(3347)
    if not (set(graph.region_from) | set(graph.region_to)) <= set(regions.region):
        raise ValueError("ROW graph endpoints are missing from the basemap")
    hits = gpd.sjoin(parts[["ProjectID", "part_id", "geometry"]], regions[["region", "geometry"]], how="inner", predicate="intersects")
    cells = regions.set_index("region").geometry
    hits["geometry"] = hits.geometry.intersection(gpd.GeoSeries([cells[r] for r in hits.region], index=hits.index, crs=3347))
    hits = hits.loc[hits.length.gt(minimum_length_m)].copy()
    hits["intersected_length_m"] = hits.length
    membership = hits.groupby("region").part_id.apply(set).to_dict()
    geometry = parts.set_index("part_id").geometry
    project = parts.set_index("part_id").ProjectID
    cache, lineage, counts, shared_counts, both_present = {}, [], [], [], []
    for edge in graph.itertuples(index=False):
        pair = tuple(sorted([edge.region_from, edge.region_to]))
        if pair not in cache:
            common = membership.get(pair[0], set()) & membership.get(pair[1], set())
            boundary = cells[pair[0]].boundary.intersection(cells[pair[1]].boundary)
            cache[pair] = sorted(k for k in common if not boundary.is_empty and geometry[k].intersects(boundary))
        matched = cache[pair]
        shared_counts.append(len(membership.get(pair[0], set()) & membership.get(pair[1], set())))
        both_present.append(bool(membership.get(pair[0])) and bool(membership.get(pair[1])))
        counts.append(len(matched))
        for part in matched:
            lineage.append({"edge_region": edge.edge_region, "ProjectID": project[part], "part_id": part})
    edges = graph.copy()
    edges["shared_part_count"] = shared_counts
    edges["boundary_part_count"] = counts
    edges["row_shared_part"] = edges.shared_part_count.gt(0)
    edges["row_both_tiles"] = both_present
    edges["has_ng_row_connection"] = edges.boundary_part_count.gt(0)
    edges["connection_method"] = METHOD
    presence = regions[["region"]].copy()
    metrics = hits.groupby("region").agg(project_count=("ProjectID", "nunique"), part_count=("part_id", "nunique"))
    metrics["mapped_union_km"] = (
        hits.groupby("region").geometry.apply(lambda group: group.union_all().length / 1000)
        if not hits.empty else pd.Series(dtype=float)
    )
    presence = presence.merge(metrics, on="region", how="left").fillna(0)
    presence["has_ng_row"] = presence.part_count.gt(0)
    return edges, pd.DataFrame(lineage, columns=["edge_region", "ProjectID", "part_id"]), presence, hits


def _plot_row_presence(
    regions: gpd.GeoDataFrame, presence: pd.DataFrame, path: Path, *, basemap: str
) -> None:
    """Plot cell presence from the same flags exported in region_row_presence.csv."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.patches import Patch

    cells = regions.to_crs(3347)
    present = cells.region.isin(presence.loc[presence.has_ng_row, "region"])
    colors = ("#e5e9ed", "#007773")
    figure = Figure(figsize=(10, 8), layout="constrained")
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    for mask, color in ((~present, colors[0]), (present, colors[1])):
        if mask.any():
            cells.loc[mask].plot(ax=axis, color=color, edgecolor="#64717d", linewidth=0.2)
    axis.legend(handles=[
        Patch(facecolor=colors[1], label=f"Pipeline ROW evidence ({present.sum():,} cells)"),
        Patch(facecolor=colors[0], label=f"No qualifying evidence ({(~present).sum():,} cells)"),
    ], loc="lower left")
    axis.set_title(f"Existing natural gas ROW evidence by grid cell\n{basemap}")
    axis.set_axis_off()
    figure.savefig(path, dpi=200, bbox_inches="tight")


def build_row_graphs(config) -> dict:
    """Write resolution-matched ROW products for every configured Silver graph.

    ``config`` supplies build identity, basemap selection and source filters.
    The catalog, graph CSVs and region GeoPackages must already exist. Reject
    stale catalog/filter/boundary hashes before mapping eligible source parts.
    Return per-basemap counts of directed edges and qualifying ROW edges;
    return an empty dictionary when disabled. Missing graphs raise
    ``FileNotFoundError`` and incompatible evidence raises ``ValueError``.

    Each basemap directory receives edge flags, project lineage, cell presence,
    part overlays, centroid-link geometry, a cell presence PNG and a provenance
    manifest. Existing outputs are written again on rebuild; the candidate
    graph is not extended.
    """
    if not config.existing_ng_row.enabled:
        return {}
    root = find_project_root()
    catalog = row_root(config) / "catalog"
    source_manifest = json.loads((catalog / "manifest.json").read_text(encoding="utf-8"))
    settings = config.existing_ng_row
    if (source_manifest["snapshot_id"] != settings.snapshot_id or source_manifest["statuses"] != list(settings.statuses)
        or source_manifest["route_accuracy"] != list(settings.route_accuracy)
        or source_manifest["minimum_line_length_m"] != settings.minimum_line_length_m):
        raise ValueError("ROW catalog is stale; rebuild pipeline catalog")
    if sha256(catalog / "pipeline_routes.gpkg") != source_manifest["outputs"]["pipeline_routes.gpkg"]:
        raise ValueError("ROW catalog geometry checksum mismatch")
    boundary_path = root / "data_files/processed/basemaps" / f"{config.study_area.label}_boundary_wgs84.gpkg"
    if sha256(boundary_path) != source_manifest["boundary_sha256"]:
        raise ValueError("ROW catalog study boundary is stale; rebuild pipeline catalog")
    all_parts = gpd.read_file(catalog / "pipeline_routes.gpkg", layer="pipeline_routes")
    parts = all_parts.loc[all_parts.eligible].copy()
    outputs = {}
    from geocanoe.geospatial.adjacency import find_basemap_files
    for basemap in find_basemap_files(root / "data_files/processed/basemaps", config):
        graph_path = root / "data_files/processed/graph" / f"{basemap.stem}_graph_edges.csv"
        stem = graph_path.name.removesuffix("_graph_edges.csv")
        regions = gpd.read_file(basemap, layer="regions")
        graph = pd.read_csv(graph_path)
        edges, lineage, presence, hits = map_row_connections(regions, graph, parts, settings.minimum_line_length_m)
        out = row_root(config) / stem
        out.mkdir(parents=True, exist_ok=True)
        edges.to_csv(out / "row_edge_connections.csv", index=False)
        lineage.to_csv(out / "row_edge_projects.csv", index=False)
        presence.to_csv(out / "region_row_presence.csv", index=False)
        hits.drop(columns="geometry").to_csv(out / "pipeline_region_overlay.csv", index=False)
        enabled = edges.loc[edges.has_ng_row_connection].copy()
        centers = regions.set_index("region").geometry.centroid
        gpd.GeoDataFrame(enabled, geometry=[LineString([centers[r.region_from], centers[r.region_to]]) for r in enabled.itertuples()], crs=regions.crs).to_file(out / "row_edges.gpkg", layer="row_edges", driver="GPKG")
        plot_path = out / "region_row_presence.png"
        _plot_row_presence(regions, presence, plot_path, basemap=stem)
        _manifest(out / "manifest.json", {**source_manifest, "method": METHOD, "boundary_predicate": "intersects",
            "graph_sha256": sha256(graph_path), "basemap_sha256": sha256(basemap),
            "row_presence_plot": {"file": plot_path.name, "sha256": sha256(plot_path)},
            "row_edges_sha256": sha256(out / "row_edge_connections.csv"), "catalog_manifest_sha256": sha256(catalog / "manifest.json")})
        outputs[stem] = {"directed_edges": len(edges), "row_directed_edges": int(edges.has_ng_row_connection.sum()),
            "row_presence_plot": str(plot_path)}
    if not outputs:
        raise FileNotFoundError("No graphs available for ROW mapping")
    return outputs


def load_row_edges(path: Path, graph_path: Path, basemap_path: Path, settings) -> pd.DataFrame:
    """Read ROW flags only when they match the selected Gold inputs.

    ``path`` is the Silver edge CSV with an adjacent manifest; ``graph_path``
    and ``basemap_path`` are the selected graph and region files. ``settings``
    is the build profile's ``ExistingNGROWConfig``. Return the edge DataFrame
    after matching hashes, source filters and connection method and checking
    explicit boolean flags. Stale or incompatible evidence raises
    ``ValueError`` and must be rebuilt in Silver. No files are modified.
    """
    manifest = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))
    if (manifest["graph_sha256"] != sha256(graph_path) or manifest["basemap_sha256"] != sha256(basemap_path)
        or manifest["row_edges_sha256"] != sha256(path) or manifest["method"] != METHOD
        or manifest["snapshot_id"] != settings.snapshot_id or manifest["statuses"] != list(settings.statuses)
        or manifest["route_accuracy"] != list(settings.route_accuracy)
        or manifest["minimum_line_length_m"] != settings.minimum_line_length_m):
        raise ValueError("ROW evidence is stale or belongs to a different graph/source/filter; rebuild Silver ROW")
    result = pd.read_csv(path)
    if not result.has_ng_row_connection.isin([True, False]).all():
        raise ValueError("ROW flags must be explicit booleans")
    return result


def attach_row_evidence(links: pd.DataFrame, evidence: pd.DataFrame | None) -> pd.DataFrame:
    """Return pipeline links with validated, symmetric ROW eligibility flags.

    ``links`` and ``evidence`` must cover the same directed ``edge_region``
    IDs exactly once, with matching endpoints and physical ``distance_km``.
    Missing evidence, asymmetric reverse flags or mismatched identities raise
    ``ValueError``. The returned copy gains ``has_ng_row_connection``; source
    tables, graph topology, distances and costs are not changed.
    """
    if evidence is None or evidence.edge_region.duplicated().any() or set(evidence.edge_region) != set(links.edge_region):
        raise ValueError("ROW evidence must cover every directed graph edge exactly once")
    indexed = evidence.set_index("edge_region")
    for column in ("region_from", "region_to", "distance_km"):
        actual = links.edge_region.map(indexed[column])
        if column == "distance_km":
            import numpy as np
            matches = np.allclose(actual, links[column])
        else:
            matches = actual.eq(links[column]).all()
        if not matches:
            raise ValueError(f"ROW graph {column} differs from selected graph")
    result = links.copy()
    result["has_ng_row_connection"] = result.edge_region.map(indexed.has_ng_row_connection)
    from geocanoe.schema.row_costs import row_link_lookup
    row_link_lookup(result)
    return result
