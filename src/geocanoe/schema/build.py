"""
Build a CANOE/TEMOA-compatible SQLite database from Geospatial-CANOE products.

This module is the schema-encoding endpoint of the Geospatial-CANOE data
pipeline. It combines a selected geospatial graph, road-connectivity product,
processed point inputs, technology parameters, and infrastructure cost models
into a CANOE/TEMOA-compatible SQLite database.

The workflow resolves inputs from a validated geospatial build configuration,
constructs canonical node and edge regions, assigns spatially distributed model
inputs to graph nodes, rebuilds topology-dependent CANOE/TEMOA tables, validates
the encoded database, and exports the completed SQLite file.

Inputs
------
Processed geospatial products:
    data_files/processed/basemaps/{study_area}_basemap_*{deg|km}_*.gpkg
    data_files/processed/graph/*_graph_nodes.gpkg
    data_files/processed/graph/*_graph_edges.csv
    data_files/processed/road_connectivity/*_road_edge_connections.csv
    data_files/processed/road_connectivity/*_road_edges.gpkg
    data_files/processed/co2_storage/*_co2_storage.gpkg
    data_files/processed/gasoline_demand/{build_id}/basemaps/
        *_gasoline_demand.gpkg

Schema contract:
    temoa.db_schema/temoa_schema_v4.sql (installed TEMOA package)
    temoa.extensions.economies_of_scale/tables.sql (installed TEMOA package)

Processed model inputs:
    data_files/old_files/legacy_inputs/sites_full_with_province.csv
    data_files/processed/emissions/co2_large_facilities_2024/
        co2_large_facilities_2024_clean.gpkg

Technology inputs:
    registry/transport_techs.csv
    registry/generation_efficiency.csv
    registry/methanol_recipe.csv
    registry/techs.csv
    registry/commodities.csv (selected by registry/bronze_registry.yaml)

Processed cost inputs:
    data_files/processed/costs/transport/pipelines/h2_pipeline/
        h2_pipeline_eos_template.csv
        h2_pipeline_opex_coefficients.csv

Outputs
-------
data_files/processed/schema/
    gold_{BUILD_ID}_{SCENARIO_ID}_{FINGERPRINT}_{BARCODE}.sqlite
"""

import argparse
from dataclasses import asdict, dataclass, replace
import hashlib
from importlib import resources
import json
import math
from pathlib import Path
import secrets
import sqlite3
from time import perf_counter

import geopandas as gpd
import numpy as np
import pandas as pd


from geocanoe.config import (
    GeospatialBuildConfig,
    ModelConfig,
    load_geospatial_build_config,
    load_model_config,
    print_build_config,
)
from geocanoe.paths import find_project_root
from geocanoe.config.project_config import ExistingNGROWConfig
from geocanoe.config.model_config import H2ProductionConfig
from geocanoe.schema import h2_production, methanol_production
from geocanoe.geospatial.existing_ng_row import load_row_edges, attach_row_evidence
from geocanoe.registry import Registry
from geocanoe.regions import (
    PROVINCE_NAME_CASEFOLD_TO_CODE as PROVINCE_NAME_TO_CODE,
)
from geocanoe.schema import database, pipeline_curves
from geocanoe.schema.carbon import rebuild_carbon_accounting
from geocanoe.schema.gasoline import (
    conventional_cost_rows,
    load_price_bundle,
    map_conventional_prices,
    validate_encoded_gasoline,
)
from geocanoe.schema.artifacts import (
    resolve_gasoline_demand_artifact_path,
    resolve_schema_artifact_paths,
)

# =============================================================================
# Project paths
# =============================================================================

PROJECT_ROOT = find_project_root()
DATA_FILES = PROJECT_ROOT / "data_files"
REGISTRY_DIR = PROJECT_ROOT / "registry"

RAW_BASEMAPS = DATA_FILES / "raw" / "basemaps"
PROCESSED_BASEMAPS = DATA_FILES / "processed" / "basemaps"
PROCESSED_GRAPH = DATA_FILES / "processed" / "graph"
PROCESSED_ROAD_CONNECTIVITY = DATA_FILES / "processed" / "road_connectivity"
PROCESSED_PIPELINE_IMPEDANCE = DATA_FILES / "processed" / "pipeline_impedance"
PROCESSED_SCHEMA = DATA_FILES / "processed" / "schema"

RAW_BASEMAP_PATH = RAW_BASEMAPS / "lpr_000b21a_e.shp"

TEMOA_SCHEMA_PACKAGE = "temoa.db_schema"
TEMOA_SCHEMA_RESOURCE = "temoa_schema_v4.sql"
EOS_SCHEMA_PACKAGE = "temoa.extensions.economies_of_scale"
EOS_SCHEMA_RESOURCE = "tables.sql"

ARCHIVED_LEGACY_INPUTS = DATA_FILES / "old_files" / "legacy_inputs"
SITES_PATH = ARCHIVED_LEGACY_INPUTS / "sites_full_with_province.csv"

PROCESSED_EMISSIONS_DIR = (
    DATA_FILES
    / "processed"
    / "emissions"
    / "co2_large_facilities_2024"
)

CO2_SOURCE_PATH = PROCESSED_EMISSIONS_DIR / "co2_large_facilities_2024_clean.gpkg"
GRAPH_SNAP_AUDIT_DIR = DATA_FILES / "processed" / "emissions" / "graph_snap_audits"
TRANSPORT_TECHS_PATH = REGISTRY_DIR / "transport_techs.csv"
GEN_EFFICIENCIES_PATH = REGISTRY_DIR / "generation_efficiency.csv"
METHANOL_RECIPE_PATH = REGISTRY_DIR / "methanol_recipe.csv"
TECHNOLOGIES_PATH = REGISTRY_DIR / "techs.csv"
_commodities_path = Registry().resolve_path("commodities")
if _commodities_path is None:
    raise ValueError("Bronze registry must define the commodities dataset.")
COMMODITIES_PATH: Path = _commodities_path
MODEL_CONFIG_PATH = REGISTRY_DIR / "model.toml"
BASELINE_SCENARIO_PATH = REGISTRY_DIR / "scenarios" / "baseline.toml"

PROCESSED_COSTS = DATA_FILES / "processed" / "costs"
H2_PIPELINE_COST_DIR = (
    PROCESSED_COSTS
    / "transport"
    / "pipelines"
    / "h2_pipeline"
)
H2_EOS_TEMPLATE_PATH = (
    H2_PIPELINE_COST_DIR
    / "h2_pipeline_eos_template.csv"
)
H2_OPEX_COEFFICIENT_PATH = (
    H2_PIPELINE_COST_DIR
    / "h2_pipeline_opex_coefficients.csv"
)

DATA_ID = "GEO001"
STAT_CANADA_LAMBERT_CRS = "EPSG:3347"
CO2_KT_TO_T_FACTOR = 1000.0


def resolve_h2_eos_template_path() -> Path:
    """Return the canonical topology-free EOS template path."""

    return H2_EOS_TEMPLATE_PATH

STORAGE_ELIGIBILITY_COLUMNS = {
    "all_mapped": "storage_accessible",
    "quantitative": "has_p50_capacity",
    "qualitative": "has_qualitative_storage_evidence",
}

PLANT_TECHS = {"GSL_PLANT"}
NODE_COSTVARIABLE_TECHS = ["ELC_GEN", "CO2_CAP", "GSL_BACKUP"]
NODE_COSTINVEST_TECHS = ["ELC_GEN", "CO2_CAP"]

# Technologies whose node-level Efficiency rows are restricted to regions with
# positive gasoline demand rather than every selected graph node.
GASOLINE_DEMAND_RESTRICTED_TECHS = {"GSL_BACKUP"}

GENERALIZED_PIPELINE_COST_NOTE = (
    "McCoy and Rubin CO2 CAPEX, Transition Accelerator H2 CAPEX and H2 proxies "
    "for gasoline and methanol. Non-H2 operating costs remain H2 proxies."
)

# Legacy analytical EOS investment cost curves retained for plant and electricity
# transmission technologies. Curves are assigned only to the selected
# geospatial topology and do not recreate the former grouped-site topology.
EOS_INVESTMENT_COST_PARAMETERS = {
    "GSL_PLANT": {"a": 23334.0, "b": -0.4, "upper_vol": 1_000_000.0},
    # Archived for V4 provenance tests only. Excluded from PLANT_TECHS.
    "METOH_PLANT": {"a": 4500.0, "b": -0.3663, "upper_vol": 1_000_000.0},
    "ELC_TRANS": {"a": 2000.0, "b": -0.3, "upper_vol": 1_000_000.0},
}
EOS_RESOLUTION = 5
EOS_SPACING = "log"


@dataclass(frozen=True)
class ResolvedSchemaConfig:
    """Resolved file configuration for one schema-building run.

    This immutable configuration stores the selected basemap variant, selected
    road-network layer, selected road-connection method, paths to the required
    Stage 1–4 geospatial inputs, and the destination SQLite database path.

    Attributes
    ----------
    build_id : str
        Short artifact identity from the selected Silver build profile.
    scenario_id : str
        Short identity from the selected model scenario.
    scenario_description : str
        Human-readable explanation from the selected scenario.
    fingerprint : str
        Deterministic eight-character hash of effective Silver and model inputs
        plus the GeoCANOE and Temoa implementation state.
    implementation_digest : str
        Full digest of schema-relevant GeoCANOE and Temoa source files.
    artifact_barcode : str
        Unique eight-character identifier for this individual build invocation.
    basemap_stem : str
        Stem of the selected Stage 1 basemap file.
    road_layer : str
        Processed road-network layer used to create the Stage 4 connectivity
        products, such as ``"backbone"``, ``"primary_freight"``, or
        ``"freight_access"``.
    connection_method : str
        Road-connectivity method selected for truck links, such as ``"weak"``
        or ``"strong"``.
    basemap_path : Path
        Path to the selected basemap GeoPackage.
    graph_node_path : Path
        Path to the Stage 2 graph-node GeoPackage for the selected basemap.
    graph_edge_path : Path
        Path to the Stage 2 graph-edge CSV for the selected basemap.
    road_edge_connections_path : Path
        Path to the road-edge connection table for the selected basemap,
        road layer, and connection method.
    road_edges_gpkg_path : Path
        Path to the road-connected edge geometries for the selected basemap,
        road layer, and connection method.
    road_region_overlay_path : Path
        Path to the road-region overlay GeoPackage for the selected basemap and
        road layer.
    co2_storage_path : Path
        Path to the Silver CO2-storage GeoPackage matching the selected basemap.
    gasoline_demand_path : Path
        Path to the Silver regional gasoline-demand GeoPackage matching the
        selected build profile and basemap.
    storage_eligibility : str
        Configured Silver evidence rule for ``CO2_INJECT`` availability.
    storage_use_capacity_bound : bool
        Whether a numerical geological storage capacity bound was requested.
    model_config_path : Path
        Path to the canonical non-spatial model registry.
    scenario_config_path : Path
        Path to the selected scenario overlay.
    model_start_year : int
        Start year and sole optimization-period label.
    model_end_year : int
        Exclusive terminal boundary used to calculate period length.
    emissions_projection_method : str
        Rule used to represent annual Silver emissions in the model period.
    global_discount_rate : float
        Social discount rate used for present-value calculations.
    default_loan_rate : float
        Default rate used to annualize investment costs.
    storage_requirement : str
        Registry policy for requiring geological storage.
    storage_minimum_cumulative_activity : float
        System-wide lower bound on cumulative ``CO2_INJECT`` activity when the
        storage requirement is ``"minimum_cumulative_activity"``.
    pipeline_eos_stack_counts : dict[str, int]
        Number of complete EOS capacity-cost curves tiled end-to-end for each
        pipeline technology on every canonical corridor.
    output_sqlite_path : Path
        Path where the encoded CANOE/TEMOA SQLite database will be written.
    """

    build_id: str
    scenario_id: str
    scenario_description: str
    fingerprint: str
    basemap_stem: str
    road_layer: str
    connection_method: str
    basemap_path: Path
    graph_node_path: Path
    graph_edge_path: Path
    road_edge_connections_path: Path
    road_edges_gpkg_path: Path
    road_region_overlay_path: Path
    co2_storage_path: Path
    gasoline_demand_path: Path
    storage_eligibility: str
    storage_use_capacity_bound: bool
    model_config_path: Path
    scenario_config_path: Path
    model_start_year: int
    model_end_year: int
    emissions_projection_method: str
    global_discount_rate: float
    default_loan_rate: float
    storage_requirement: str
    storage_minimum_cumulative_activity: float
    pipeline_eos_stack_counts: dict[str, int]
    output_sqlite_path: Path
    implementation_digest: str = ""
    artifact_barcode: str = ""
    roads_enabled: bool = True
    pipelines_enabled: bool = True
    transmission_enabled: bool = False
    disabled_transport_technologies: tuple[str, ...] = ()
    capex_form: str = "piecewise-linear"
    capex_segments: int = 5
    h2_fixed_om_form: str = "linear"
    h2_fixed_om_segments: int = 3
    pipeline_impedance_scope: str = "none"
    pipeline_penalty_profile: str = "legacy_reference_v1"
    pipeline_impedance_path: Path | None = None
    row_cost_model: str = "none"
    row_penalty_policy: str = "retain"
    row_capex_multiplier: float = 0.7
    row_technologies: tuple[str, ...] = ("CO2_PIPE", "GSL_PIPE", "H2_PIPE", "METOH_PIPE")
    row_edge_connections_path: Path | None = None
    no_row_eos_template_path: Path | None = None
    existing_ng_row: ExistingNGROWConfig = ExistingNGROWConfig()
    h2_pipeline_costs_config: Path | None = None
    storage_capacity_mapping: str = "unlimited"
    storage_sources: tuple[str, ...] = ()
    emissions_policy: str = "none"
    emissions_price_per_tonne: float = 0.0
    fallback_gasoline_emission_factor: float = 0.0
    storage_point_source_fraction: float = 0.0
    storage_point_source_annual_emissions: float = 0.0
    renewables_bundle_dir: Path | None = None
    synthetic_gasoline_minimum_national_share: float = 0.0
    conventional_gasoline_silver_config: Path | None = None
    conventional_gasoline_evidence: dict | None = None
    h2_production_settings: H2ProductionConfig = H2ProductionConfig()
    h2_production_evidence: dict | None = None
    methanol_production_evidence: dict | None = None


@dataclass
class LoadedInputs:
    """Container for all files loaded for one schema-building run.

    This dataclass groups the selected geospatial inputs, baseline CANOE/TEMOA
    database tables, and raw supporting CSV/GPKG datasets needed to rebuild the
    encoded SQLite database. The fields remain close to the source files: later
    functions are responsible for validation, canonical topology construction,
    point snapping, and table rebuilding.

    Attributes
    ----------
    basemap : gpd.GeoDataFrame
        Selected Stage 1 basemap regions.
    graph_nodes : gpd.GeoDataFrame
        Selected Stage 2 graph-node layer.
    graph_edges : pd.DataFrame
        Selected Stage 2 graph-edge table.
    road_edge_connections : pd.DataFrame
        Road-connectivity table for the selected basemap and connection method.
    road_edges_gdf : gpd.GeoDataFrame
        Spatial road-edge geometries for the selected road-connectivity method.
    storage_regions : gpd.GeoDataFrame
        Regional Silver storage evidence matching the selected basemap.
    db : dict[str, pd.DataFrame]
        Baseline CANOE/TEMOA SQLite database loaded as table DataFrames.
    sites_raw : pd.DataFrame
        Raw site attribute table used for electricity and other node attributes.
    gasoline_regions : gpd.GeoDataFrame
        Silver gasoline demand already mapped to the selected basemap regions.
    co2_raw : gpd.GeoDataFrame
        Clean spatial CO2 facility dataset from the emissions preprocessing stage.
    transport_techs_raw : pd.DataFrame
        Raw transport technology parameter table.
    gen_efficiencies_raw : pd.DataFrame
        Raw node technology efficiency table.
    methanol_recipe : dict[str, float]
        Joint input quantities per tonne of methanol in model commodity units.
    technologies_raw : pd.DataFrame
        Raw technology definition table.
    commodities_raw : pd.DataFrame
        Raw commodity definition table.
    h2_eos_template : pd.DataFrame
        Topology-free H2 pipeline EOS investment-cost template.
    h2_opex_coefficients : pd.DataFrame
        Topology-free H2 pipeline fixed- and variable-OPEX coefficients.
    """

    basemap: gpd.GeoDataFrame
    graph_nodes: gpd.GeoDataFrame
    graph_edges: pd.DataFrame
    road_edge_connections: pd.DataFrame
    road_edges_gdf: gpd.GeoDataFrame
    storage_regions: gpd.GeoDataFrame
    db: dict[str, pd.DataFrame]
    sites_raw: pd.DataFrame
    gasoline_regions: gpd.GeoDataFrame
    co2_raw: gpd.GeoDataFrame
    transport_techs_raw: pd.DataFrame
    gen_efficiencies_raw: pd.DataFrame
    methanol_recipe: dict[str, float]
    technologies_raw: pd.DataFrame
    commodities_raw: pd.DataFrame
    h2_eos_template: pd.DataFrame
    h2_opex_coefficients: pd.DataFrame
    pipeline_edge_impedance: pd.DataFrame | None = None
    row_edge_connections: pd.DataFrame | None = None
    no_row_eos_template: pd.DataFrame | None = None
    storage_capacity_budgets: pd.DataFrame | None = None
    conventional_gasoline_prices: pd.DataFrame | None = None


@dataclass
class CanonicalLinks:
    """Canonical node and edge topology used for schema encoding.

    This dataclass stores the selected geospatial topology after it has been
    normalized into CANOE/TEMOA region identifiers. Node regions represent
    model locations. Pipeline and transmission links use the full graph-edge
    topology, while road links use only graph edges with a valid road connection
    under the selected connection method.

    The valid-region sets provide fast membership checks during table rebuilding
    and final validation, helping ensure that encoded node and edge regions are
    consistent with the selected basemap and connectivity products.

    Attributes
    ----------
    region_table : pd.DataFrame
        Canonical node-region table used to replace the database ``Region``
        table.
    pipeline_links : pd.DataFrame
        Candidate graph-edge links used for pipeline and electricity
        transmission technologies.
    road_links : pd.DataFrame
        Road-connected graph-edge links used for truck technologies.
    valid_node_regions : set[str]
        Set of valid node-region IDs.
    valid_pipeline_edge_regions : set[str]
        Set of valid edge-region IDs for pipeline and transmission links.
    valid_road_edge_regions : set[str]
        Set of valid edge-region IDs for road-connected truck links.
    """

    region_table: pd.DataFrame
    pipeline_links: pd.DataFrame
    road_links: pd.DataFrame
    valid_node_regions: set[str]
    valid_pipeline_edge_regions: set[str]
    valid_road_edge_regions: set[str]


@dataclass
class TechSpecs:
    """Canonical transport technology specifications for schema rebuilding.

    This dataclass stores transport technology parameters after
    ``transport_techs.csv`` has been split into pipeline, truck, and electricity
    transmission technology groups. The DataFrame fields preserve the parameter
    rows needed to build efficiency, variable-cost, investment-cost, and
    EOS investment-cost tables. The set fields provide convenient technology-name groups
    for filtering legacy rows, validating coverage, and enforcing mode-specific
    assumptions.

    Attributes
    ----------
    pipeline_tech_specs : pd.DataFrame
        Parameter rows for pipeline transport technologies.
    truck_tech_specs : pd.DataFrame
        Parameter rows for truck transport technologies.
    transmission_tech_specs : pd.DataFrame
        Parameter rows for electricity transmission technologies.
    pipe_techs : set[str]
        Names of pipeline transport technologies.
    truck_techs : set[str]
        Names of truck transport technologies.
    trans_techs : set[str]
        Names of electricity transmission technologies.
    transport_techs : set[str]
        Union of all pipeline, truck, and transmission technology names.
    """

    pipeline_tech_specs: pd.DataFrame
    truck_tech_specs: pd.DataFrame
    transmission_tech_specs: pd.DataFrame
    pipe_techs: set[str]
    truck_techs: set[str]
    trans_techs: set[str]
    transport_techs: set[str]


@dataclass(frozen=True)
class PointAssignmentContext:
    """Precomputed graph objects reused across point datasets."""

    graph_nodes_native: gpd.GeoDataFrame
    graph_nodes_metric: gpd.GeoDataFrame
    max_snap_distance_m: float


@dataclass
class SnappedInputs:
    """Container for point inputs after snapping to graph nodes.

    This dataclass stores the spatially assigned input data produced by
    ``build_site_attributes``. The main output is the node-level
    ``site_attributes`` table, which aggregates demand, electricity potential,
    and CO2 supply onto the selected geospatial graph regions. The CO2 facility
    fields preserve facility-level emissions records for accounting and export
    validation.

    Attributes
    ----------
    site_attributes : pd.DataFrame
        Node-level table of snapped and aggregated site attributes, including
        demand, electricity potential, the annual CO2 emissions baseline, and
        mapped CO2 facility counts.
    co2_facilities : gpd.GeoDataFrame
        Spatial CO2 facility records with positive emissions that were used for
        graph-node snapping.
    co2_raw : gpd.GeoDataFrame
        Clean spatial CO2 facility dataset before zero or negative emissions
        records are removed.
    """

    site_attributes: pd.DataFrame
    co2_facilities: gpd.GeoDataFrame
    co2_raw: gpd.GeoDataFrame


# =============================================================================
# Selection and validation helpers
# =============================================================================

def discover_basemap_stems(
    build_config: GeospatialBuildConfig,
) -> list[str]:
    """Discover processed Stage 1 basemaps matching a build profile.

    Basemap GeoPackages are identified from the configured study-area label and
    retention method. Each candidate file is inspected for the metadata required to
    confirm that it belongs to the requested study area, grid-family selection, and
    retention method. Matching basemap stems are returned in sorted file order.

    Parameters
    ----------
    build_config : GeospatialBuildConfig
        Validated build profile defining the study area, permitted grid types, and
        basemap-retention method.

    Returns
    -------
    list[str]
        Filename stems of processed basemaps compatible with the build profile.

    Raises
    ------
    ValueError
        If a discovered basemap is missing required profile metadata columns.
    FileNotFoundError
        If no processed basemaps match the configured build profile.
    """

    stems, _available_resolutions = _discover_basemap_candidates(build_config)

    if not stems:
        pattern = (
            f"{build_config.study_area.label}_basemap_*_"
            f"{build_config.basemaps.keep_method}.gpkg"
        )
        raise FileNotFoundError(
            "No processed basemaps matched build profile "
            f"{build_config.study_area.label!r}. Expected pattern: {pattern}"
        )

    return stems


def _discover_basemap_candidates(
    build_config: GeospatialBuildConfig,
    *,
    grid_type: str | None = None,
    resolution: float | None = None,
) -> tuple[list[str], list[tuple[str, float, str]]]:
    """Discover basemap stems compatible with a build profile.

    When ``grid_type`` and ``resolution`` are given, candidates are further
    restricted to the Silver basemap generated for that exact grid family and
    resolution. The full set of ``(grid_type, resolution, resolution_unit)``
    combinations available for the build profile's study area and retention
    method is always returned alongside the matching stems, so callers can
    report what is actually available when the requested resolution was not
    generated.
    """

    pattern = (
        f"{build_config.study_area.label}_basemap_*_"
        f"{build_config.basemaps.keep_method}.gpkg"
    )

    basemap_paths = sorted(
        path
        for path in PROCESSED_BASEMAPS.glob(pattern)
        if "_boundary_" not in path.name
    )

    stems: list[str] = []
    available_resolutions: list[tuple[str, float, str]] = []

    for path in basemap_paths:
        metadata = gpd.read_file(path, rows=1)

        required_columns = {
            "study_area",
            "grid_type",
            "resolution",
            "resolution_unit",
            "keep_method",
        }
        missing = required_columns - set(metadata.columns)

        if missing:
            raise ValueError(
                f"{path.name} is missing basemap metadata columns: "
                f"{sorted(missing)}"
            )

        study_area = str(metadata["study_area"].iloc[0])
        path_grid_type = str(metadata["grid_type"].iloc[0])
        keep_method = str(metadata["keep_method"].iloc[0])
        path_resolution = float(metadata["resolution"].iloc[0])
        path_resolution_unit = str(metadata["resolution_unit"].iloc[0])

        if study_area != build_config.study_area.label:
            continue
        if path_grid_type not in build_config.basemaps.grid_types:
            continue
        if keep_method != build_config.basemaps.keep_method:
            continue

        available_resolutions.append(
            (path_grid_type, path_resolution, path_resolution_unit)
        )

        if grid_type is not None and path_grid_type != grid_type:
            continue
        if resolution is not None and not math.isclose(
            path_resolution, resolution, rel_tol=1e-9, abs_tol=1e-9
        ):
            continue

        stems.append(path.stem)

    return stems, available_resolutions


def select_basemap_stem_for_resolution(
    build_config: GeospatialBuildConfig,
    model_config: ModelConfig,
) -> str:
    """Select the Silver basemap matching the scenario's configured resolution.

    Build profiles may generate several basemap resolutions per grid family.
    Rather than prompting interactively, the resolution to build Gold from is
    read from ``model_config.basemap`` (``registry/model.toml``, optionally
    overridden by a scenario overlay) and matched against the Silver basemaps
    that were actually generated for this build profile.

    Parameters
    ----------
    build_config : GeospatialBuildConfig
        Validated build profile defining the study area, permitted grid types,
        and basemap-retention method.
    model_config : ModelConfig
        Validated model configuration whose ``basemap.grid_type`` and
        ``basemap.resolution`` identify the requested Silver basemap.

    Returns
    -------
    str
        Filename stem of the uniquely matching processed basemap.

    Raises
    ------
    ValueError
        If no processed basemap matches the configured grid type and
        resolution, or if more than one processed basemap matches it.
    """

    grid_type = model_config.basemap.grid_type
    resolution = model_config.basemap.resolution

    stems, available_resolutions = _discover_basemap_candidates(
        build_config,
        grid_type=grid_type,
        resolution=resolution,
    )

    if not stems:
        available = sorted(set(available_resolutions))
        raise ValueError(
            "No processed basemap matches the configured schema resolution "
            f"(grid_type={grid_type!r}, resolution={resolution!r}) for build "
            f"profile {build_config.study_area.label!r}. Available "
            f"(grid_type, resolution, resolution_unit) combinations: "
            f"{available}."
        )

    if len(stems) > 1:
        raise ValueError(
            "Configured schema resolution "
            f"(grid_type={grid_type!r}, resolution={resolution!r}) matched "
            f"more than one processed basemap for build profile "
            f"{build_config.study_area.label!r}: {sorted(stems)}."
        )

    return stems[0]


def resolve_schema_configuration(
    build_config: GeospatialBuildConfig,
    scenario_path: Path | str = BASELINE_SCENARIO_PATH,
) -> ResolvedSchemaConfig:
    """Resolve and validate all Stage 1–4 inputs for one schema build.

    The basemap is selected by matching ``model_config.basemap`` (the resolution
    configured in ``registry/model.toml``, optionally overridden by the active
    scenario overlay) against the Silver basemaps actually generated for the
    build profile. The requested road-connectivity method is checked against the
    methods produced by the connectivity stage.

    The selected basemap stem and connection method are used to construct paths for
    the basemap, graph topology, road-connectivity products, and destination SQLite
    database. The baseline database and all required input paths are validated
    before the resolved configuration is returned.

    Parameters
    ----------
    build_config : GeospatialBuildConfig
        Validated build profile containing basemap-selection, road-connectivity,
        study-area, and schema-output settings.

    Returns
    -------
    ResolvedSchemaConfig
        Resolved paths and selections for the schema-building run.

    Raises
    ------
    FileNotFoundError
        If no compatible basemaps are available, the baseline SQLite database is
        missing, or a required Stage 1–4 input path does not exist.
    ValueError
        If the configured schema resolution matches zero or more than one
        processed basemap, or if the requested road-connectivity method was not
        generated by the configured workflow.
    """

    model_config = load_model_config(MODEL_CONFIG_PATH, scenario_path)
    scenario_config_path = model_config.scenario.source_path
    if scenario_config_path is None:
        raise ValueError("Schema builds require an explicit model scenario.")

    validate_storage_capacity_bound_setting(
        build_config.storage.use_capacity_bound,
        build_config.storage.capacity_mapping,
        build_config.storage.eligibility,
    )
    basemap_stem = select_basemap_stem_for_resolution(build_config, model_config)

    road_layer = build_config.road_connectivity.road_layer
    connection_method = build_config.schema.road_connection_method
    pipeline_impedance_scope = model_config.pipeline_costs.impedance_scope

    if (
        model_config.transport_modes.pipelines_enabled
        and pipeline_impedance_scope != "none"
        and not build_config.pipeline_impedance.enabled
    ):
        raise ValueError(
            "Pipeline cost impedance was requested by [pipeline_costs], but "
            "pipeline_impedance.enabled is false in the Silver build profile."
        )

    pipeline_impedance_path = None
    if (
        model_config.transport_modes.pipelines_enabled
        and pipeline_impedance_scope != "none"
    ):
        from geocanoe.schema.pipeline_penalties import resolve_gold_penalties

        pipeline_impedance_path = resolve_gold_penalties(
            build_config,
            model_config.pipeline_costs.penalty_profile,
            DATA_FILES / "processed" / "graph" / f"{basemap_stem}_graph_edges.gpkg",
            PROCESSED_PIPELINE_IMPEDANCE,
            PROJECT_ROOT / build_config.pipeline_impedance.penalty_registry,
        )

    row_mode = model_config.pipeline_costs.row_cost_model
    row_path = no_row_template_path = None
    if model_config.transport_modes.pipelines_enabled and row_mode != "none":
        if not build_config.existing_ng_row.enabled:
            raise ValueError("ROW cost policy requires existing_ng_row.enabled in the Silver profile")
        row_path = DATA_FILES / "processed/existing_ng_row" / build_config.build_id / basemap_stem / "row_edge_connections.csv"
        if row_mode == "no_row_curve":
            base = resolve_h2_eos_template_path()
            no_row_template_path = base.parent / "variants/no_row_capex" / base.name

    if connection_method not in build_config.road_connectivity.methods:
        raise ValueError(
            "The schema road connection method was not generated by the "
            "configured road-connectivity stage."
        )

    from geocanoe.schema.renewables import configured_bundle_dir, validate_bundle
    renewables_bundle_dir = configured_bundle_dir(build_config, basemap_stem)
    implementation_digest = build_schema_implementation_digest()
    gasoline_config = PROJECT_ROOT / model_config.conventional_gasoline_silver_config
    _, gasoline_evidence = load_price_bundle(
        gasoline_config, model_config.time.start_year, model_config.time.end_year,
    )
    plant_evidence = h2_production.selection(model_config.h2_production)
    methanol_evidence = methanol_production.selection(model_config)
    fingerprint = build_schema_fingerprint(
        build_config=build_config,
        model_config=model_config,
        basemap_stem=basemap_stem,
        implementation_digest=implementation_digest,
        conventional_gasoline_identity=gasoline_evidence,
        h2_production_identity=plant_evidence,
        methanol_production_identity=methanol_evidence,
    )
    if pipeline_impedance_path is not None:
        penalty_digest = hashlib.sha256(pipeline_impedance_path.with_suffix(".json").read_bytes()).hexdigest()
        fingerprint = hashlib.sha256((fingerprint + penalty_digest).encode()).hexdigest()[:len(fingerprint)]
    if renewables_bundle_dir is not None:
        contract_digest = hashlib.sha256((renewables_bundle_dir / "contract.json").read_bytes()).hexdigest()
        fingerprint = hashlib.sha256((fingerprint + contract_digest).encode()).hexdigest()[:len(fingerprint)]
    while True:
        artifact_barcode = secrets.token_hex(4)
        artifacts = resolve_schema_artifact_paths(
            project_root=PROJECT_ROOT,
            basemap_stem=basemap_stem,
            road_layer=road_layer,
            connection_method=connection_method,
            build_id=build_config.build_id,
            scenario_id=model_config.scenario.scenario_id,
            fingerprint=fingerprint,
            artifact_barcode=artifact_barcode,
        )
        manifest_path = artifacts.schema.with_suffix(".manifest.json")
        if not artifacts.schema.exists() and not manifest_path.exists():
            break
    gasoline_demand_path = resolve_gasoline_demand_artifact_path(
        project_root=PROJECT_ROOT,
        build_id=build_config.build_id,
        basemap_stem=basemap_stem,
    )

    config = ResolvedSchemaConfig(
        build_id=build_config.build_id,
        scenario_id=model_config.scenario.scenario_id,
        scenario_description=model_config.scenario.description,
        fingerprint=fingerprint,
        basemap_stem=basemap_stem,
        road_layer=road_layer,
        connection_method=connection_method,
        basemap_path=artifacts.basemap,
        graph_node_path=artifacts.graph_nodes,
        graph_edge_path=artifacts.graph_edges,
        road_edge_connections_path=artifacts.road_edge_connections,
        road_edges_gpkg_path=artifacts.road_edges,
        road_region_overlay_path=artifacts.road_region_overlay,
        co2_storage_path=artifacts.co2_storage,
        gasoline_demand_path=gasoline_demand_path,
        conventional_gasoline_silver_config=gasoline_config,
        conventional_gasoline_evidence=gasoline_evidence,
        h2_production_settings=model_config.h2_production,
        h2_production_evidence=plant_evidence,
        methanol_production_evidence=methanol_evidence,
        storage_eligibility=build_config.storage.eligibility,
        storage_use_capacity_bound=build_config.storage.use_capacity_bound,
        storage_capacity_mapping=build_config.storage.capacity_mapping,
        storage_sources=build_config.storage.sources,
        model_config_path=model_config.source_path,
        scenario_config_path=scenario_config_path,
        model_start_year=model_config.time.start_year,
        model_end_year=model_config.time.end_year,
        emissions_projection_method=(
            model_config.emissions.projection_method
        ),
        emissions_policy=model_config.emissions.policy,
        synthetic_gasoline_minimum_national_share=model_config.synthetic_gasoline_minimum_national_share,
        emissions_price_per_tonne=model_config.emissions.price_per_tonne,
        fallback_gasoline_emission_factor=model_config.emissions.fallback_gasoline_emission_factor,
        global_discount_rate=model_config.finance.global_discount_rate,
        default_loan_rate=model_config.finance.default_loan_rate,
        storage_point_source_fraction=model_config.storage.point_source_fraction,
        storage_requirement=model_config.storage.requirement,
        storage_minimum_cumulative_activity=(
            model_config.storage.minimum_cumulative_activity
        ),
        pipeline_eos_stack_counts=dict(
            model_config.pipeline_costs.eos_stack_counts
        ),
        output_sqlite_path=artifacts.schema,
        implementation_digest=implementation_digest,
        artifact_barcode=artifact_barcode,
        roads_enabled=model_config.transport_modes.roads_enabled,
        pipelines_enabled=model_config.transport_modes.pipelines_enabled,
        transmission_enabled=model_config.transport_modes.transmission_enabled,
        disabled_transport_technologies=model_config.transport_modes.disabled_technologies,
        capex_form=model_config.pipeline_costs.capex_form,
        capex_segments=model_config.pipeline_costs.capex_segments,
        h2_fixed_om_form=model_config.pipeline_costs.h2_fixed_om_form,
        h2_fixed_om_segments=model_config.pipeline_costs.h2_fixed_om_segments,
        pipeline_impedance_scope=pipeline_impedance_scope,
        pipeline_penalty_profile=model_config.pipeline_costs.penalty_profile,
        pipeline_impedance_path=pipeline_impedance_path,
        row_cost_model=row_mode,
        row_penalty_policy=model_config.pipeline_costs.row_penalty_policy,
        row_capex_multiplier=model_config.pipeline_costs.row_capex_multiplier,
        row_technologies=model_config.pipeline_costs.row_technologies,
        row_edge_connections_path=row_path,
        no_row_eos_template_path=no_row_template_path,
        existing_ng_row=build_config.existing_ng_row,
        h2_pipeline_costs_config=PROJECT_ROOT / build_config.h2_pipeline_costs_config,
        renewables_bundle_dir=renewables_bundle_dir,
    )

    validate_required_paths(config)
    if renewables_bundle_dir is not None:
        nodes = gpd.read_file(config.graph_node_path, columns=["region"], ignore_geometry=True)
        validate_bundle(renewables_bundle_dir, nodes["region"], config.model_start_year)

    return config


def build_schema_implementation_digest() -> str:
    """Hash GeoCANOE schema code and the installed Temoa backend source.

    The schema filename must change when implementation changes can alter either
    the encoded database or how Temoa interprets it. Only source and SQL contract
    files are included; caches and generated artifacts are intentionally excluded.
    """
    source_roots = {
        "geocanoe": Path(__file__).resolve().parents[1],
        "temoa": Path(str(resources.files("temoa"))).resolve(),
    }
    included_suffixes = {".py", ".sql"}
    digest = hashlib.sha256()

    for label, root in sorted(source_roots.items()):
        if not root.is_dir():
            raise FileNotFoundError(
                f"Cannot fingerprint {label} implementation source: {root}"
            )
        source_files = sorted(
            path
            for path in root.rglob("*")
            if path.is_file() and path.suffix.lower() in included_suffixes
        )
        for source_path in source_files:
            relative_path = source_path.relative_to(root).as_posix()
            digest.update(f"{label}:{relative_path}\0".encode("utf-8"))
            digest.update(source_path.read_bytes())
            digest.update(b"\0")

    return digest.hexdigest()


def build_schema_fingerprint(
    build_config: GeospatialBuildConfig,
    model_config: ModelConfig,
    basemap_stem: str,
    implementation_digest: str | None = None,
    conventional_gasoline_identity: dict | None = None,
    h2_production_identity: dict | None = None,
    methanol_production_identity: dict | None = None,
) -> str:
    """Hash effective configuration and implementation for artifact identity."""

    silver = asdict(build_config)
    silver.pop("source_path", None)
    payload = {
        "conventional_gasoline_inputs": conventional_gasoline_identity,
        "h2_production_inputs": h2_production_identity,
        "methanol_production": methanol_production_identity or methanol_production.selection(model_config),
        "h2_production": asdict(model_config.h2_production),
        "methanol_recipe_sha256": hashlib.sha256(METHANOL_RECIPE_PATH.read_bytes()).hexdigest(),
        "generation_efficiency_sha256": hashlib.sha256(GEN_EFFICIENCIES_PATH.read_bytes()).hexdigest(),
        "commodities": {
            "path": str(COMMODITIES_PATH.relative_to(PROJECT_ROOT)),
            "sha256": hashlib.sha256(COMMODITIES_PATH.read_bytes()).hexdigest(),
        },
        "implementation": (
            implementation_digest or build_schema_implementation_digest()
        ),
        "silver": silver,
        "selected_basemap_stem": basemap_stem,
        "model": {
            "time": asdict(model_config.time),
            "finance": asdict(model_config.finance),
            "emissions": asdict(model_config.emissions),
            "storage": asdict(model_config.storage),
            "synthetic_gasoline_minimum_national_share": model_config.synthetic_gasoline_minimum_national_share,
            "conventional_gasoline_silver_config": model_config.conventional_gasoline_silver_config,
            "transport_modes": asdict(model_config.transport_modes),
            "pipeline_costs": asdict(model_config.pipeline_costs),
        },
    }
    # Cost assumptions and exact ROW evidence are inputs to artifact identity,
    # in addition to the selected policy and implementation version.
    cost_inputs = {"greenfield_eos": resolve_h2_eos_template_path()}
    if model_config.transport_modes.pipelines_enabled:
        for fuel in ("h2", "co2"):
            if fuel == "co2" and "CO2_PIPE" in model_config.transport_modes.disabled_technologies:
                continue
            cost_inputs[f"{fuel}_silver"] = (
                resolve_h2_eos_template_path().parent.parent / f"{fuel}_pipeline" / f"{fuel}_cost_models_manifest.json"
            )
    if model_config.pipeline_costs.row_cost_model == "no_row_curve":
        base = resolve_h2_eos_template_path()
        cost_inputs.update({"no_row_eos": base.parent / "variants/no_row_capex" / base.name,
                            "cost_bundle": base.parent / "h2_cost_models_manifest.json",
                            "engineering_assumptions": PROJECT_ROOT / build_config.h2_pipeline_costs_config})
    if model_config.pipeline_costs.row_cost_model != "none":
        cost_inputs["row_evidence"] = DATA_FILES / "processed/existing_ng_row" / build_config.build_id / basemap_stem / "manifest.json"
    payload["pipeline_cost_inputs"] = {
        role: hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        for role, path in cost_inputs.items()
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:8]

def _read_packaged_sql(package: str, resource: str) -> str:
    """Read a SQL resource from the installed TEMOA distribution."""

    sql_resource = resources.files(package).joinpath(resource)
    if not sql_resource.is_file():
        raise FileNotFoundError(
            f"Installed TEMOA SQL resource is missing: {package}/{resource}"
        )
    return sql_resource.read_text(encoding="utf-8")


def initialize_temoa_v4_schema(connection: sqlite3.Connection) -> None:
    """Install the TEMOA v4 core schema and EOS extension schema."""

    connection.executescript(
        _read_packaged_sql(TEMOA_SCHEMA_PACKAGE, TEMOA_SCHEMA_RESOURCE)
    )
    connection.executescript(
        _read_packaged_sql(EOS_SCHEMA_PACKAGE, EOS_SCHEMA_RESOURCE)
    )
    connection.commit()


def load_empty_temoa_v4_tables() -> dict[str, pd.DataFrame]:
    """Return empty/default tables from the installed v4 and EOS schemas."""

    connection = sqlite3.connect(":memory:")
    try:
        initialize_temoa_v4_schema(connection)
        table_names = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            ).fetchall()
        ]
        return {
            table_name: pd.read_sql_query(
                f'SELECT * FROM "{table_name}"', connection
            )
            for table_name in table_names
        }
    finally:
        connection.close()

def validate_required_paths(config: ResolvedSchemaConfig) -> None:
    """Validate that all inputs required for schema building exist.

    This function checks the file dependencies needed to encode the selected
    geospatial configuration into a CANOE/TEMOA SQLite database. The required
    paths include static model inputs, the baseline schema/database files,
    processed emissions data, selected basemap and graph products, and selected
    road-connectivity outputs.

    Parameters
    ----------
    config : SchemaConfig
        Resolved schema-building configuration containing the selected basemap,
        connection method, and configuration-specific input/output paths.

    Returns
    -------
    None

    Raises
    ------
    FileNotFoundError
        If one or more required input files are missing.
    """
    required_paths = {
        "sites": SITES_PATH,
        "gasoline_demand": config.gasoline_demand_path,
        "co2_source": CO2_SOURCE_PATH,
        "transport_techs": TRANSPORT_TECHS_PATH,
        "generation_efficiency": GEN_EFFICIENCIES_PATH,
        "methanol_recipe": METHANOL_RECIPE_PATH,
        "techs": TECHNOLOGIES_PATH,
        "commodities": COMMODITIES_PATH,
        "model_config": config.model_config_path,
        "model_scenario": config.scenario_config_path,
        "h2_eos_template": resolve_h2_eos_template_path(),
        "h2_opex_coefficients": H2_OPEX_COEFFICIENT_PATH,
        "processed_basemap": config.basemap_path,
        "graph_nodes": config.graph_node_path,
        "graph_edges": config.graph_edge_path,
        "co2_storage": config.co2_storage_path,
    }
    if config.conventional_gasoline_silver_config is not None:
        required_paths["conventional_gasoline_silver_config"] = config.conventional_gasoline_silver_config
    if config.renewables_bundle_dir is not None:
        required_paths.pop("sites")
        required_paths["renewable_contract"] = config.renewables_bundle_dir / "contract.json"
    if config.roads_enabled:
        required_paths.update({
            "road_edge_connections": config.road_edge_connections_path,
            "road_edges_gpkg": config.road_edges_gpkg_path,
            "road_region_overlay": config.road_region_overlay_path,
        })
    if config.row_edge_connections_path is not None:
        required_paths["row_edge_connections"] = config.row_edge_connections_path
        required_paths["row_manifest"] = config.row_edge_connections_path.parent / "manifest.json"
    if config.no_row_eos_template_path is not None:
        required_paths["no_row_eos_template"] = config.no_row_eos_template_path
    if config.pipeline_impedance_path is not None:
        required_paths["pipeline_edge_impedance"] = config.pipeline_impedance_path

    missing_paths = {
        name: path
        for name, path in required_paths.items()
        if not path.exists()
    }

    if missing_paths:
        for name, path in missing_paths.items():
            print(f"Missing {name}: {path}")
        raise FileNotFoundError("One or more required input files are missing.")


def sort_region_ids(region_series: pd.Series) -> pd.Series:
    """Return numeric sort keys for CANOE region IDs.

    Region IDs are stored as strings such as ``"R0"``, ``"R1"``, and
    ``"R10"``. Lexicographic sorting would place ``"R10"`` before ``"R2"``.
    This helper extracts the integer component so region tables can be sorted
    in deterministic numeric order.

    Parameters
    ----------
    region_series : pd.Series
        Series of region ID strings in the form ``R<number>``.

    Returns
    -------
    pd.Series
        Integer sort keys extracted from the region IDs.
    """
    return region_series.str.extract(r"R(\d+)")[0].astype(int)


# =============================================================================
# Loading and canonical graph/link construction
# =============================================================================

def validate_storage_region_coverage(
    storage_regions: pd.DataFrame,
    graph_nodes: pd.DataFrame,
    eligibility: str = "all_mapped",
) -> None:
    """Validate exact Silver storage coverage of the selected graph regions.

    The regional storage-evidence layer must contain one and only one row for
    every selected graph node. This prevents a storage product built for a
    different basemap from silently changing ``CO2_INJECT`` availability.

    Parameters
    ----------
    storage_regions : pd.DataFrame
        Silver ``regional_storage_evidence`` layer.
    graph_nodes : pd.DataFrame
        Selected graph-node layer.
    eligibility : str, default="all_mapped"
        Configured evidence rule whose boolean Silver column is validated.

    Raises
    ------
    ValueError
        If required columns are missing, region identifiers are null or
        duplicated, eligibility values are null or non-boolean, or the two
        region sets differ.
    """
    if eligibility not in STORAGE_ELIGIBILITY_COLUMNS:
        raise ValueError(
            "Unsupported storage eligibility mode: "
            f"{eligibility!r}."
        )

    eligibility_column = STORAGE_ELIGIBILITY_COLUMNS[eligibility]
    required_columns = {"region", eligibility_column}
    missing_columns = required_columns - set(storage_regions.columns)
    if missing_columns:
        raise ValueError(
            "Regional storage evidence is missing required columns: "
            f"{sorted(missing_columns)}"
        )

    if "region" not in graph_nodes.columns:
        raise ValueError("Graph nodes are missing required column: 'region'.")

    if storage_regions["region"].isna().any():
        raise ValueError("Regional storage evidence contains null region IDs.")

    duplicate_regions = sorted(
        storage_regions.loc[
            storage_regions["region"].duplicated(keep=False),
            "region",
        ].astype(str).unique()
    )
    if duplicate_regions:
        raise ValueError(
            "Regional storage evidence contains duplicate region IDs: "
            f"{duplicate_regions[:10]}"
        )

    eligibility_values = storage_regions[eligibility_column]
    if (
        eligibility_values.isna().any()
        or not eligibility_values.isin([True, False]).all()
    ):
        raise ValueError(
            f"Regional storage evidence {eligibility_column} values must be "
            "non-null booleans."
        )

    storage_region_ids = set(storage_regions["region"].astype(str))
    graph_region_ids = set(graph_nodes["region"].astype(str))
    missing_regions = sorted(graph_region_ids - storage_region_ids)
    extra_regions = sorted(storage_region_ids - graph_region_ids)
    if missing_regions or extra_regions:
        raise ValueError(
            "Regional storage evidence does not exactly cover selected graph "
            f"regions. Missing: {missing_regions[:10]}; extra: {extra_regions[:10]}"
        )

    print("Regional storage evidence coverage validated.")


def validate_gasoline_demand_region_coverage(
    gasoline_regions: pd.DataFrame,
    graph_nodes: pd.DataFrame,
) -> None:
    """Validate the Silver gasoline-demand contract for the selected graph."""

    required_columns = {
        "region",
        "demand",
        "demand_units",
        "has_gasoline_demand",
    }
    missing_columns = required_columns - set(gasoline_regions.columns)
    if missing_columns:
        raise ValueError(
            "Regional gasoline demand is missing required columns: "
            f"{sorted(missing_columns)}"
        )
    if "region" not in graph_nodes.columns:
        raise ValueError("Graph nodes are missing required column: 'region'.")
    if gasoline_regions["region"].isna().any():
        raise ValueError("Regional gasoline demand contains null region IDs.")

    duplicate_regions = sorted(
        gasoline_regions.loc[
            gasoline_regions["region"].duplicated(keep=False),
            "region",
        ].astype(str).unique()
    )
    if duplicate_regions:
        raise ValueError(
            "Regional gasoline demand contains duplicate region IDs: "
            f"{duplicate_regions[:10]}"
        )

    gasoline_region_ids = set(gasoline_regions["region"].astype(str))
    graph_region_ids = set(graph_nodes["region"].astype(str))
    missing_regions = sorted(graph_region_ids - gasoline_region_ids)
    extra_regions = sorted(gasoline_region_ids - graph_region_ids)
    if missing_regions or extra_regions:
        raise ValueError(
            "Regional gasoline demand does not exactly cover selected graph "
            f"regions. Missing: {missing_regions[:10]}; extra: {extra_regions[:10]}"
        )

    demand = pd.to_numeric(gasoline_regions["demand"], errors="coerce")
    if demand.isna().any() or not np.isfinite(demand).all():
        raise ValueError("Regional gasoline demand contains non-numeric values.")
    if (demand < 0).any():
        raise ValueError("Regional gasoline demand contains negative values.")
    if float(demand.sum()) <= 0:
        raise ValueError("Regional gasoline demand must have a positive total.")

    units = gasoline_regions["demand_units"].astype(str).str.strip()
    if not units.eq("t/year").all():
        raise ValueError("Regional gasoline demand units must be 't/year'.")

    declared = gasoline_regions["has_gasoline_demand"].map(
        {
            True: True,
            False: False,
            "true": True,
            "false": False,
            "True": True,
            "False": False,
        }
    )
    if declared.isna().any() or not declared.eq(demand.gt(0)).all():
        raise ValueError(
            "Regional gasoline demand has inconsistent "
            "has_gasoline_demand values."
        )

    print("Regional gasoline-demand coverage validated.")


def validate_storage_capacity_bound_setting(
    use_capacity_bound: bool,
    capacity_mapping: str = "unlimited",
    eligibility: str = "quantitative",
) -> None:
    """Reject inconsistent or non-quantitative capacity settings early."""
    if capacity_mapping not in {"unlimited", "equal_weighted", "shared"}:
        raise ValueError("Unknown storage capacity_mapping.")
    if use_capacity_bound and capacity_mapping == "unlimited":
        raise ValueError(
            "No allocated numerical regional storage mapping selected; "
            "choose equal_weighted or shared."
        )
    if use_capacity_bound != (capacity_mapping != "unlimited"):
        raise ValueError("Storage capacity bound and mapping are inconsistent.")
    if use_capacity_bound and eligibility != "quantitative":
        raise ValueError("Storage capacity bounds require quantitative eligibility.")


def validate_storage_build_settings(
    path: Path, eligibility: str, sources: tuple[str, ...],
) -> None:
    """Prevent a shared Silver filename from silently using different sources."""
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='storage_build_settings'"
        ).fetchone()
        if not exists:
            defaults = {"quantitative": {"NATCARB", "BC_STORAGE_ATLAS"},
                        "qualitative": {"ATLANTIC_COS"},
                        "all_mapped": {"NATCARB", "BC_STORAGE_ATLAS", "ATLANTIC_COS"}}
            if sources and set(sources) != defaults[eligibility]:
                raise ValueError("Selected storage sources require rebuilt Silver source metadata.")
            return
        row = connection.execute("SELECT eligibility, sources FROM storage_build_settings").fetchone()
        if row is None or row[0] != eligibility or set(json.loads(row[1])) != set(sources):
            raise ValueError("Silver storage eligibility/sources differ from this profile; rebuild Silver first.")
    finally:
        connection.close()


def load_storage_capacity_budgets(path: Path) -> pd.DataFrame:
    """Require the numerical Silver table for capped builds."""
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='storage_capacity_mapping'"
        ).fetchone()
        if not exists:
            raise ValueError("Capped storage requires storage_capacity_mapping; rebuild Silver first.")
        return pd.read_sql_query("SELECT * FROM storage_capacity_mapping", connection)


def select_storage_eligible_regions(
    storage_regions: pd.DataFrame,
    eligibility: str,
) -> pd.Series:
    """Return regions enabled by the configured Silver evidence rule."""
    if eligibility not in STORAGE_ELIGIBILITY_COLUMNS:
        raise ValueError(
            "Unsupported storage eligibility mode: "
            f"{eligibility!r}."
        )

    eligibility_column = STORAGE_ELIGIBILITY_COLUMNS[eligibility]
    if eligibility_column not in storage_regions.columns:
        raise ValueError(
            "Regional storage evidence is missing eligibility column: "
            f"{eligibility_column!r}."
        )

    return storage_regions.loc[
        storage_regions[eligibility_column].eq(True),
        "region",
    ].astype(str).reset_index(drop=True)


def validate_clean_emissions(co2_raw: gpd.GeoDataFrame) -> None:
    """Validate the processed emissions layer used for schema building.

    This function checks that the clean emissions GeoPackage produced by the
    emissions preprocessing stage satisfies the assumptions required by the
    schema builder. The layer must contain required facility, coordinate,
    emissions, and spatial-assignability fields; use WGS84; contain numeric
    latitude, longitude, and emissions values; include only spatially assignable
    records; and fall within broad Canada coordinate bounds.

    Parameters
    ----------
    co2_raw : gpd.GeoDataFrame
        Clean spatial emissions layer loaded from the processed emissions
        GeoPackage.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If required columns are missing, CRS is missing or not EPSG:4326,
        required numeric fields contain null values after coercion, records are
        not spatially assignable, or coordinates fall outside broad Canada
        bounds.
    """
    required_columns = {
        "facility_id",
        "latitude",
        "longitude",
        "emissions_kt_co2e_per_year",
        "is_spatially_assignable",
    }

    missing_columns = required_columns - set(co2_raw.columns)
    if missing_columns:
        raise ValueError(
            "Clean emissions file is missing required columns from the emissions preprocessing stage: "
            f"{sorted(missing_columns)}"
        )

    if co2_raw.crs is None:
        raise ValueError("Clean emissions GPKG has no CRS. Expected EPSG:4326.")

    if co2_raw.crs.to_epsg() != 4326:
        raise ValueError(f"Clean emissions GPKG CRS is {co2_raw.crs}; expected EPSG:4326.")

    co2_raw["latitude"] = pd.to_numeric(co2_raw["latitude"], errors="coerce")
    co2_raw["longitude"] = pd.to_numeric(co2_raw["longitude"], errors="coerce")
    co2_raw["emissions_kt_co2e_per_year"] = pd.to_numeric(
        co2_raw["emissions_kt_co2e_per_year"],
        errors="coerce",
    )

    if co2_raw[["latitude", "longitude", "emissions_kt_co2e_per_year"]].isna().any().any():
        raise ValueError("Clean emissions file contains null numeric values in required fields.")

    if not co2_raw["is_spatially_assignable"].astype(bool).all():
        raise ValueError(
            "Clean emissions GPKG should contain only spatially assignable facilities. "
            "Rerun the emissions preprocessing stage and verify the GPKG export filter."
        )

    if not co2_raw["latitude"].between(40, 85).all():
        raise ValueError("Clean emissions file contains latitudes outside broad Canada bounds.")

    if not co2_raw["longitude"].between(-145, -45).all():
        raise ValueError("Clean emissions file contains longitudes outside broad Canada bounds.")

    print("Clean emissions input validated.")


def validate_h2_eos_template(
    eos_template: pd.DataFrame, *, source_tech: str = "H2_PIPE",
) -> None:
    """Validate the topology-free hydrogen-pipeline EOS investment template.

    The template is checked for the complete set of columns required to construct
    pipeline investment-cost segments. Numeric fields are converted and validated
    for missing, non-finite, or structurally invalid values. Segment identifiers
    must be integer-valued, unique, and sequential from zero.

    The capacity and CAPEX bounds must increase within every segment, begin at zero,
    and remain contiguous between adjacent segments. The template must contain only
    the canonical ``H2_PIPE`` technology label and the configured project data ID.

    Parameters
    ----------
    eos_template : pd.DataFrame
        Topology-independent H2 pipeline EOS investment template containing capacity
        bounds, CAPEX bounds per kilometre, segment identifiers, and provenance
        metadata.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If the template is empty, required columns are missing, technology labels
        are invalid, numeric fields contain invalid values, segment
        identifiers are not sequential integers, or capacity and cost bounds are
        non-increasing, non-zero at the origin, or non-contiguous.
    """

    required_columns = {
        "tech_or_group",
        "segment",
        "capacity_lower",
        "capacity_upper",
        "cost_lower_per_km",
        "cost_upper_per_km",
    }
    missing_columns = required_columns - set(eos_template.columns)
    if missing_columns:
        raise ValueError(
            "H2 cost_invest_eos template is missing required columns: "
            f"{sorted(missing_columns)}"
        )

    if eos_template.empty:
        raise ValueError("H2 cost_invest_eos template is empty.")

    if set(eos_template["tech_or_group"].astype(str)) != {source_tech}:
        raise ValueError(
            f"Pipeline template must contain only tech_or_group='{source_tech}'."
        )

    template = eos_template.copy()
    numeric_columns = [
        "segment",
        "capacity_lower",
        "capacity_upper",
        "cost_lower_per_km",
        "cost_upper_per_km",
    ]
    for column in numeric_columns:
        template[column] = pd.to_numeric(template[column], errors="coerce")
        if template[column].isna().any():
            raise ValueError(
                f"H2 cost_invest_eos template column '{column}' contains invalid values."
            )
        if not np.isfinite(template[column].to_numpy(dtype=float)).all():
            raise ValueError(
                f"H2 cost_invest_eos template column '{column}' contains non-finite values."
            )

    if not np.allclose(
        template["segment"].to_numpy(dtype=float),
        template["segment"].to_numpy(dtype=int),
    ):
        raise ValueError("H2 cost_invest_eos segment identifiers must be integers.")

    template["segment"] = template["segment"].astype(int)
    template = template.sort_values("segment").reset_index(drop=True)

    expected_segments = np.arange(len(template), dtype=int)
    if not np.array_equal(template["segment"].to_numpy(), expected_segments):
        raise ValueError(
            "H2 cost_invest_eos segments must be unique and sequential from zero."
        )

    if not (template["capacity_upper"] > template["capacity_lower"]).all():
        raise ValueError(
            "Every H2 cost_invest_eos row must have capacity_upper > capacity_lower."
        )

    if not (
        template["cost_upper_per_km"]
        > template["cost_lower_per_km"]
    ).all():
        raise ValueError(
            "Every H2 cost_invest_eos row must have "
            "cost_upper_per_km > cost_lower_per_km."
        )

    capacity_lower_values = template["capacity_lower"].to_numpy(dtype=float)
    cost_lower_values = template["cost_lower_per_km"].to_numpy(dtype=float)

    if not np.isclose(capacity_lower_values[0], 0.0):
        raise ValueError(
            "The H2 cost_invest_eos curve must begin at zero capacity."
        )

    if not np.isclose(cost_lower_values[0], 0.0):
        raise ValueError(
            "The H2 cost_invest_eos curve must begin at zero CAPEX."
        )

    if len(template) > 1:
        if not np.allclose(
            template["capacity_upper"].iloc[:-1].to_numpy(dtype=float),
            template["capacity_lower"].iloc[1:].to_numpy(dtype=float),
        ):
            raise ValueError("H2 cost_invest_eos capacity bounds are not contiguous.")

        if not np.allclose(
            template["cost_upper_per_km"].iloc[:-1].to_numpy(dtype=float),
            template["cost_lower_per_km"].iloc[1:].to_numpy(dtype=float),
        ):
            raise ValueError("H2 cost_invest_eos cost bounds are not contiguous.")

    capacity_upper_values = template["capacity_upper"].to_numpy(dtype=float)
    maximum_capacity = capacity_upper_values.max()

    print(
        "H2 cost_invest_eos template validated: "
        f"{len(template):,} segment(s), "
        f"0 to {maximum_capacity:,.0f} t H2/year."
    )


def validate_h2_opex_coefficients(
    opex_coefficients: pd.DataFrame,
) -> None:
    """Validate topology-free hydrogen-pipeline OPEX coefficients.

    The coefficient table is checked for the columns required to construct
    distance-scaled fixed and variable operating costs. It must contain exactly one
    ``fixed_opex`` row and one ``variable_opex`` row, both assigned to the canonical
    ``H2_PIPE`` technology and configured project data ID.

    Coefficient and intercept fields are validated as finite numeric values.
    Regression intercepts are retained in the processed table for provenance but
    are not encoded into the CANOE/TEMOA ``CostFixed`` or ``CostVariable`` tables.

    Parameters
    ----------
    opex_coefficients : pd.DataFrame
        Topology-independent H2 pipeline OPEX coefficient table containing fixed-
        and variable-cost slopes, fitted intercepts, technology identifiers, and
        provenance metadata.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If the table is empty, required columns are missing, technology or data
        identifiers are invalid, fixed or variable OPEX rows are missing or
        duplicated, the table does not contain exactly two rows, or coefficient
        fields contain missing, non-numeric, or non-finite values.
    """

    required_columns = {
        "technology",
        "cost_type",
        "coefficient_per_km",
        "intercept_cost",
        "data_id",
    }
    missing_columns = required_columns - set(opex_coefficients.columns)
    if missing_columns:
        raise ValueError(
            "H2 OPEX coefficient table is missing required columns: "
            f"{sorted(missing_columns)}"
        )

    if opex_coefficients.empty:
        raise ValueError("H2 OPEX coefficient table is empty.")

    if set(opex_coefficients["technology"].astype(str)) != {"H2_PIPE"}:
        raise ValueError(
            "H2 OPEX coefficient table must contain only technology='H2_PIPE'."
        )

    expected_cost_types = {"fixed_opex", "variable_opex"}
    actual_cost_types = set(opex_coefficients["cost_type"].astype(str))
    if actual_cost_types != expected_cost_types:
        raise ValueError(
            "H2 OPEX coefficient table must contain exactly "
            f"{sorted(expected_cost_types)}, found {sorted(actual_cost_types)}."
        )

    if len(opex_coefficients) != 2:
        raise ValueError(
            "H2 OPEX coefficient table must contain exactly two rows."
        )

    if opex_coefficients["cost_type"].duplicated().any():
        raise ValueError("H2 OPEX coefficient table contains duplicate cost types.")

    for column in ["coefficient_per_km", "intercept_cost"]:
        values = pd.to_numeric(
            opex_coefficients[column],
            errors="coerce",
        )
        if values.isna().any() or not np.isfinite(
            values.to_numpy(dtype=float)
        ).all():
            raise ValueError(
                f"H2 OPEX coefficient column '{column}' contains invalid values."
            )

    if set(opex_coefficients["data_id"].astype(str)) != {DATA_ID}:
        raise ValueError(
            f"H2 OPEX coefficient data_id must be exactly '{DATA_ID}'."
        )

    print(
        "H2 OPEX coefficients validated. Regression intercepts are retained "
        "for provenance but will not be encoded in CostFixed or CostVariable."
    )


def load_inputs(config: ResolvedSchemaConfig) -> LoadedInputs:
    """Load all inputs required for the selected schema configuration.

    This function reads the selected basemap, graph topology, road-connectivity
    products, baseline CANOE/TEMOA SQLite database, static supporting CSV
    inputs, and processed emissions GeoPackage into a single ``LoadedInputs``
    container. After loading, the clean emissions layer is validated to ensure
    it satisfies the schema builder's assumptions before point snapping and
    table rebuilding begin.

    Parameters
    ----------
    config : SchemaConfig
        Resolved schema-building configuration containing selected geospatial
        input paths and the output SQLite path.

    Returns
    -------
    LoadedInputs
        Container holding the loaded geospatial inputs, baseline database
        tables, raw supporting tables, and clean emissions layer.

    Raises
    ------
    ValueError
        If the processed emissions layer fails validation in
        ``validate_clean_emissions``.
    """
    print("\nLoading selected geospatial and CANOE inputs...")

    gasoline_prices, gasoline_evidence = load_price_bundle(
        config.conventional_gasoline_silver_config, config.model_start_year,
        config.model_end_year,
    )
    if gasoline_evidence != config.conventional_gasoline_evidence:
        raise ValueError("Conventional gasoline inputs changed after Gold identity resolution")

    if config.row_cost_model == "no_row_curve" and config.pipelines_enabled:
        from geocanoe.schema.row_costs import validate_cost_bundle
        validate_cost_bundle(resolve_h2_eos_template_path(), config.no_row_eos_template_path, config.h2_pipeline_costs_config)
    inputs = LoadedInputs(
        conventional_gasoline_prices=gasoline_prices,
        basemap=gpd.read_file(config.basemap_path),
        graph_nodes=gpd.read_file(config.graph_node_path),
        graph_edges=pd.read_csv(config.graph_edge_path),
        road_edge_connections=(
            pd.read_csv(config.road_edge_connections_path)
            if config.roads_enabled
            else pd.DataFrame({
                "edge_region": pd.Series(dtype=str),
                "region_from": pd.Series(dtype=str),
                "region_to": pd.Series(dtype=str),
                "direction": pd.Series(dtype=str),
                "connection_method": pd.Series(dtype=str),
                "distance_km": pd.Series(dtype=float),
                "lon_from": pd.Series(dtype=float),
                "lat_from": pd.Series(dtype=float),
                "lon_to": pd.Series(dtype=float),
                "lat_to": pd.Series(dtype=float),
                "has_road_connection": pd.Series(dtype=bool),
            })
        ),
        road_edges_gdf=(
            gpd.read_file(config.road_edges_gpkg_path)
            if config.roads_enabled
            else gpd.GeoDataFrame(geometry=[])
        ),
        storage_regions=gpd.read_file(
            config.co2_storage_path,
            layer="regional_storage_evidence",
        ),
        gasoline_regions=gpd.read_file(
            config.gasoline_demand_path,
            layer="regional_gasoline_demand",
        ),
        db=load_empty_temoa_v4_tables(),
        sites_raw=(pd.DataFrame({"lon": pd.Series(dtype=float), "lat": pd.Series(dtype=float),
                                  "LCOE": pd.Series(dtype=float), "max_elec": pd.Series(dtype=float),
                                  "province": pd.Series(dtype=str)})
                   if config.renewables_bundle_dir is not None else pd.read_csv(SITES_PATH)),
        co2_raw=gpd.read_file(CO2_SOURCE_PATH),
        transport_techs_raw=pd.read_csv(TRANSPORT_TECHS_PATH),
        gen_efficiencies_raw=pd.read_csv(GEN_EFFICIENCIES_PATH),
        methanol_recipe=load_methanol_recipe(METHANOL_RECIPE_PATH),
        technologies_raw=pd.read_csv(TECHNOLOGIES_PATH),
        commodities_raw=pd.read_csv(COMMODITIES_PATH),
        h2_eos_template=pd.read_csv(resolve_h2_eos_template_path()),
        h2_opex_coefficients=pd.read_csv(H2_OPEX_COEFFICIENT_PATH),
        row_edge_connections=(load_row_edges(config.row_edge_connections_path, config.graph_edge_path, config.basemap_path, config.existing_ng_row)
                              if config.row_edge_connections_path is not None else None),
        no_row_eos_template=(pd.read_csv(config.no_row_eos_template_path) if config.no_row_eos_template_path is not None else None),
        pipeline_edge_impedance=(
            pd.read_csv(config.pipeline_impedance_path)
            if config.pipeline_impedance_path is not None
            else None
        ),
    )

    basemap_study_area = str(inputs.basemap["study_area"].iloc[0])
    node_study_area = str(inputs.graph_nodes["study_area"].iloc[0])

    if basemap_study_area != node_study_area:
        raise ValueError(
            "Selected basemap and graph nodes do not share the same "
            "study_area metadata."
        )

    if inputs.basemap.crs != inputs.graph_nodes.crs:
        raise ValueError(
            "Selected basemap and graph-node CRS values do not match."
        )

    validate_clean_emissions(inputs.co2_raw)
    validate_storage_build_settings(
        config.co2_storage_path, config.storage_eligibility, config.storage_sources
    )
    if config.storage_use_capacity_bound:
        inputs.storage_capacity_budgets = load_storage_capacity_budgets(config.co2_storage_path)
    validate_storage_region_coverage(
        inputs.storage_regions,
        inputs.graph_nodes,
        config.storage_eligibility,
    )
    validate_gasoline_demand_region_coverage(
        inputs.gasoline_regions,
        inputs.graph_nodes,
    )
    validate_h2_eos_template(inputs.h2_eos_template)
    validate_h2_opex_coefficients(inputs.h2_opex_coefficients)

    print(f"Basemap regions: {len(inputs.basemap):,}")
    print(f"Graph nodes: {len(inputs.graph_nodes):,}")
    print(f"Graph edges: {len(inputs.graph_edges):,}")
    print(f"Road edge connections: {len(inputs.road_edge_connections):,}")
    print(f"Road edge geometries: {len(inputs.road_edges_gdf):,}")
    print(f"Regional storage evidence rows: {len(inputs.storage_regions):,}")
    print(f"Regional gasoline-demand rows: {len(inputs.gasoline_regions):,}")
    print(f"Baseline database tables: {len(inputs.db):,}")
    print(f"Clean spatial CO2 facilities: {len(inputs.co2_raw):,}")
    print(f"H2 EOS template rows: {len(inputs.h2_eos_template):,}")
    print(f"H2 OPEX coefficient rows: {len(inputs.h2_opex_coefficients):,}")
    if inputs.pipeline_edge_impedance is not None:
        print(
            "Pipeline edge impedance rows: "
            f"{len(inputs.pipeline_edge_impedance):,}"
        )

    return inputs


def attach_pipeline_cost_distances(
    graph_edges: pd.DataFrame,
    pipeline_edge_impedance: pd.DataFrame | None,
    impedance_scope: str,
    ) -> pd.DataFrame:
    """Join Silver edge weights and derive pipeline-specific cost distances.

    The graph's physical ``distance_km`` is never modified. Depending on the
    configured scope, the Silver effective distance is assigned to CAPEX alone,
    all pipeline cost distances, or neither.
    """

    supported_scopes = {"none", "eos_capex_only", "all_km_dependent"}
    if impedance_scope not in supported_scopes:
        raise ValueError(
            "Unsupported pipeline impedance scope: "
            f"{impedance_scope!r}."
        )

    edges = graph_edges.copy().reset_index(drop=True)
    required_graph_columns = {
        "edge_region",
        "region_from",
        "region_to",
        "distance_km",
    }
    missing_graph_columns = required_graph_columns - set(edges.columns)
    if missing_graph_columns:
        raise ValueError(
            "Graph edges are missing columns required for pipeline cost "
            f"mapping: {sorted(missing_graph_columns)}"
        )
    if edges["edge_region"].isna().any() or edges["edge_region"].duplicated().any():
        raise ValueError("Graph edge_region values must be non-null and unique.")

    physical_distance = pd.to_numeric(edges["distance_km"], errors="coerce")
    if (
        physical_distance.isna().any()
        or not np.isfinite(physical_distance.to_numpy(dtype=float)).all()
        or (physical_distance <= 0).any()
    ):
        raise ValueError("Graph edge distances must be finite and positive.")

    if impedance_scope == "none":
        edges["physical_distance_km"] = physical_distance
        edges["cost_distance_multiplier"] = 1.0
        edges["effective_distance_km"] = physical_distance
    else:
        if pipeline_edge_impedance is None:
            raise ValueError(
                "Pipeline cost impedance is enabled, but no Silver pipeline "
                "edge impedance table was loaded."
            )
        required_impedance_columns = {
            "edge_region",
            "region_from",
            "region_to",
            "physical_distance_km",
            "effective_distance_km",
            "cost_distance_multiplier",
        }
        missing_impedance_columns = (
            required_impedance_columns - set(pipeline_edge_impedance.columns)
        )
        if missing_impedance_columns:
            raise ValueError(
                "Silver pipeline edge impedance is missing required columns: "
                f"{sorted(missing_impedance_columns)}"
            )
        impedance = pipeline_edge_impedance[
            sorted(required_impedance_columns)
        ].copy()
        if (
            impedance["edge_region"].isna().any()
            or impedance["edge_region"].duplicated().any()
        ):
            raise ValueError(
                "Silver pipeline edge impedance edge_region values must be "
                "non-null and unique."
            )

        graph_ids = set(edges["edge_region"].astype(str))
        impedance_ids = set(impedance["edge_region"].astype(str))
        missing_edges = sorted(graph_ids - impedance_ids)
        extra_edges = sorted(impedance_ids - graph_ids)
        if missing_edges or extra_edges:
            raise ValueError(
                "Silver pipeline edge impedance does not exactly cover graph "
                f"edges. Missing: {missing_edges[:10]}; extra: {extra_edges[:10]}"
            )

        edges = edges.merge(
            impedance,
            on="edge_region",
            how="left",
            validate="one_to_one",
            suffixes=("", "_impedance"),
        )
        for endpoint in ("region_from", "region_to"):
            impedance_endpoint = f"{endpoint}_impedance"
            mismatch = (
                edges[endpoint].astype(str)
                != edges[impedance_endpoint].astype(str)
            )
            if mismatch.any():
                bad_edges = edges.loc[mismatch, "edge_region"].astype(str).tolist()
                raise ValueError(
                    "Silver pipeline edge impedance endpoints disagree with "
                    f"the graph for {endpoint}: {bad_edges[:10]}"
                )
            edges = edges.drop(columns=impedance_endpoint)

        for column in (
            "physical_distance_km",
            "effective_distance_km",
            "cost_distance_multiplier",
        ):
            edges[column] = pd.to_numeric(edges[column], errors="coerce")
            values = edges[column].to_numpy(dtype=float)
            if edges[column].isna().any() or not np.isfinite(values).all():
                raise ValueError(
                    f"Silver pipeline edge impedance {column} must be finite."
                )
        if (
            (edges["physical_distance_km"] <= 0).any()
            or (edges["effective_distance_km"] <= 0).any()
            or (edges["cost_distance_multiplier"] <= 0).any()
        ):
            raise ValueError(
                "Silver pipeline edge impedance distances and multipliers "
                "must be positive."
            )
        if not np.allclose(
            physical_distance.to_numpy(dtype=float),
            edges["physical_distance_km"].to_numpy(dtype=float),
        ):
            raise ValueError(
                "Silver pipeline physical distances do not match graph distances."
            )
        expected_effective = (
            physical_distance.to_numpy(dtype=float)
            * edges["cost_distance_multiplier"].to_numpy(dtype=float)
        )
        if not np.allclose(
            expected_effective,
            edges["effective_distance_km"].to_numpy(dtype=float),
        ):
            raise ValueError(
                "Silver pipeline effective distances are inconsistent with "
                "distance_km * cost_distance_multiplier."
            )

    edges["pipeline_capex_distance_km"] = physical_distance
    edges["pipeline_fixed_opex_distance_km"] = physical_distance
    edges["pipeline_variable_opex_distance_km"] = physical_distance
    if impedance_scope in {"eos_capex_only", "all_km_dependent"}:
        edges["pipeline_capex_distance_km"] = edges["effective_distance_km"]
    if impedance_scope == "all_km_dependent":
        edges["pipeline_fixed_opex_distance_km"] = edges["effective_distance_km"]
        edges["pipeline_variable_opex_distance_km"] = edges["effective_distance_km"]

    return edges


def build_canonical_links(
    graph_nodes: gpd.GeoDataFrame,
    graph_edges: pd.DataFrame,
    road_edge_connections: pd.DataFrame,
    config: ResolvedSchemaConfig,
    pipeline_edge_impedance: pd.DataFrame | None = None,
    row_edge_connections: pd.DataFrame | None = None,
) -> CanonicalLinks:
    """Build canonical node and edge regions for schema encoding.

    This function converts the selected graph-node, graph-edge, and
    road-connectivity inputs into the canonical topology used by the
    CANOE/TEMOA schema builder. Node regions are taken from the graph nodes.
    Pipeline and electricity transmission links are assigned to all candidate
    graph edges. Truck links are assigned only to graph edges with a valid road
    connection under the selected connection method.

    The resulting ``CanonicalLinks`` object also stores valid node-region and
    edge-region sets for downstream table rebuilding and coverage validation.

    Parameters
    ----------
    graph_nodes : gpd.GeoDataFrame
        Selected graph-node layer containing model region IDs.
    graph_edges : pd.DataFrame
        Selected graph-edge table used for candidate pipeline and transmission
        links.
    road_edge_connections : pd.DataFrame
        Road-connectivity table indicating which graph edges have valid road
        connections.
    config : SchemaConfig
        Selected schema configuration, including basemap stem and connection
        method metadata.

    Returns
    -------
    CanonicalLinks
        Canonical node table, pipeline/transmission edge links, road-connected
        truck links, and valid-region lookup sets.

    Raises
    ------
    AssertionError
        If the resulting canonical topology fails validation in
        ``validate_canonical_links``.
    """
    region_table = (
        graph_nodes[["region"]]
        .drop_duplicates()
        .sort_values("region", key=sort_region_ids)
        .reset_index(drop=True)
    )
    region_table["notes"] = f"{config.basemap_stem} CANOE geospatial graph node"

    road_links = road_edge_connections.loc[
        road_edge_connections["has_road_connection"]
    ].copy()

    road_links = road_links[
        [
            "edge_region",
            "region_from",
            "region_to",
            "direction",
            "connection_method",
            "distance_km",
            "lon_from",
            "lat_from",
            "lon_to",
            "lat_to",
        ]
    ].copy()

    road_links = (
        road_links
        .drop_duplicates(subset=["edge_region"])
        .reset_index(drop=True)
    )
    road_links["canoe_region"] = road_links["edge_region"]
    road_links["road_layer"] = config.road_layer

    pipeline_links = attach_pipeline_cost_distances(
        graph_edges,
        pipeline_edge_impedance,
        (
            config.pipeline_impedance_scope
            if config.pipelines_enabled
            else "none"
        ),
    )
    if config.pipelines_enabled and config.row_cost_model != "none":
        pipeline_links = attach_row_evidence(pipeline_links, row_edge_connections)
    pipeline_links["canoe_region"] = pipeline_links["edge_region"]

    canonical = CanonicalLinks(
        region_table=region_table,
        pipeline_links=pipeline_links,
        road_links=road_links,
        valid_node_regions=set(region_table["region"]),
        valid_pipeline_edge_regions=set(pipeline_links["canoe_region"]),
        valid_road_edge_regions=set(road_links["canoe_region"]),
    )

    validate_canonical_links(canonical, graph_nodes)

    print("\nCanonical topology:")
    print(f"Node regions: {len(region_table):,}")
    print(f"Candidate pipeline/transmission links: {len(pipeline_links):,}")
    print(
        "Pipeline physical/effective distance totals: "
        f"{pipeline_links['distance_km'].sum():,.2f} / "
        f"{pipeline_links['effective_distance_km'].sum():,.2f} km"
    )
    print(
        "Pipeline CAPEX/fixed-OPEX/variable-OPEX cost-distance totals: "
        f"{pipeline_links['pipeline_capex_distance_km'].sum():,.2f} / "
        f"{pipeline_links['pipeline_fixed_opex_distance_km'].sum():,.2f} / "
        f"{pipeline_links['pipeline_variable_opex_distance_km'].sum():,.2f} km"
    )
    print(
        f"Road links "
        f"({config.road_layer}, {config.connection_method}): "
        f"{len(road_links):,}"
    )

    return canonical


def validate_canonical_links(
    canonical: CanonicalLinks,
    graph_nodes: gpd.GeoDataFrame,
) -> None:
    """Validate internal consistency of canonical node and edge links.

    This function checks that the canonical topology produced by
    ``build_canonical_links`` is safe to use for schema rebuilding. It verifies
    that node regions are unique, edge-region IDs are unique, link endpoints
    refer only to valid node regions, distances are present and positive, and
    edge-region IDs use the expected ``region_from-region_to`` form.

    Parameters
    ----------
    canonical : CanonicalLinks
        Canonical node and edge topology to validate.
    graph_nodes : gpd.GeoDataFrame
        Original graph-node layer used to confirm node-region coverage.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If node regions, edge regions, link endpoints, distances, or edge ID
        formats violate the expected canonical topology assumptions.
    """
    region_table = canonical.region_table
    pipeline_links = canonical.pipeline_links
    road_links = canonical.road_links

    assert "R-999" not in set(region_table["region"])
    assert len(region_table) == region_table["region"].nunique()
    assert len(region_table) == len(graph_nodes)
    assert pipeline_links["canoe_region"].nunique() == len(pipeline_links)
    assert road_links["canoe_region"].nunique() == len(road_links)
    assert set(pipeline_links["region_from"]).issubset(canonical.valid_node_regions)
    assert set(pipeline_links["region_to"]).issubset(canonical.valid_node_regions)
    assert set(road_links["region_from"]).issubset(canonical.valid_node_regions)
    assert set(road_links["region_to"]).issubset(canonical.valid_node_regions)
    assert pipeline_links["distance_km"].notna().all()
    assert road_links["distance_km"].notna().all()
    assert (pipeline_links["distance_km"] > 0).all()
    assert (pipeline_links["pipeline_capex_distance_km"] > 0).all()
    assert (pipeline_links["pipeline_fixed_opex_distance_km"] > 0).all()
    assert (pipeline_links["pipeline_variable_opex_distance_km"] > 0).all()
    assert (road_links["distance_km"] > 0).all()
    assert pipeline_links["canoe_region"].str.contains("-", regex=False).all()
    assert road_links["canoe_region"].str.contains("-", regex=False).all()


# =============================================================================
# Technology and point snapping helpers
# =============================================================================

def build_tech_specs(transport_techs_raw: pd.DataFrame) -> TechSpecs:
    """Build canonical transport technology specifications.

    This function validates the raw transport technology parameter table and
    separates technologies into pipeline, truck, and electricity transmission
    groups. The resulting ``TechSpecs`` object stores both the parameter rows
    and technology-name sets needed for downstream table rebuilding,
    filtering, and validation.

    Parameters
    ----------
    transport_techs_raw : pd.DataFrame
        Raw transport technology parameter table loaded from
        ``transport_techs.csv``.

    Returns
    -------
    TechSpecs
        Transport technology specifications split into pipeline, truck, and
        transmission groups, with corresponding technology-name sets.

    Raises
    ------
    ValueError
        If the raw transport technology table is missing required columns.
    AssertionError
        If no pipeline, truck, or electricity transmission technologies are
        found.
    """
    required_transport_cols = {
        "tech",
        "input_comm",
        "output_comm",
        "cost_per_km",
        "intercept_cost_per_km",
    }

    missing_transport_cols = required_transport_cols - set(transport_techs_raw.columns)

    if missing_transport_cols:
        raise ValueError(
            "transport_techs.csv is missing required columns: "
            f"{sorted(missing_transport_cols)}"
        )

    pipeline_tech_specs = transport_techs_raw.loc[
        transport_techs_raw["tech"].str.endswith("_PIPE")
    ].copy()

    truck_tech_specs = transport_techs_raw.loc[
        transport_techs_raw["tech"].str.endswith("_TRUCK")
    ].copy()

    transmission_tech_specs = transport_techs_raw.loc[
        transport_techs_raw["tech"] == "ELC_TRANS"
    ].copy()

    assert not pipeline_tech_specs.empty, "No *_PIPE rows found in transport_techs.csv."
    assert not truck_tech_specs.empty, "No *_TRUCK rows found in transport_techs.csv."
    assert not transmission_tech_specs.empty, "No ELC_TRANS row found in transport_techs.csv."

    specs = TechSpecs(
        pipeline_tech_specs=pipeline_tech_specs,
        truck_tech_specs=truck_tech_specs,
        transmission_tech_specs=transmission_tech_specs,
        pipe_techs=set(pipeline_tech_specs["tech"]),
        truck_techs=set(truck_tech_specs["tech"]),
        trans_techs=set(transmission_tech_specs["tech"]),
        transport_techs=(
            set(pipeline_tech_specs["tech"])
            | set(truck_tech_specs["tech"])
            | set(transmission_tech_specs["tech"])
        ),
    )

    print("\nTransport technologies:")
    print(f"Pipeline techs: {sorted(specs.pipe_techs)}")
    print(f"Truck techs: {sorted(specs.truck_techs)}")
    print(f"Transmission techs: {sorted(specs.trans_techs)}")

    return specs


def select_enabled_transport_tech_specs(
    specs: TechSpecs,
    *,
    roads_enabled: bool,
    pipelines_enabled: bool,
    transmission_enabled: bool = False,
    disabled_technologies: tuple[str, ...] = (),
) -> TechSpecs:
    """Return transport specifications restricted by the Gold master switches."""

    disabled = set(disabled_technologies)
    unknown = disabled - specs.transport_techs
    if unknown:
        raise ValueError(
            "[transport_modes].disabled_technologies contains unknown transport "
            f"technologies: {sorted(unknown)}."
        )
    pipeline_tech_specs = (
        specs.pipeline_tech_specs.copy()
        if pipelines_enabled
        else specs.pipeline_tech_specs.iloc[0:0].copy()
    )
    truck_tech_specs = (
        specs.truck_tech_specs.copy()
        if roads_enabled
        else specs.truck_tech_specs.iloc[0:0].copy()
    )
    pipeline_tech_specs = pipeline_tech_specs.loc[
        ~pipeline_tech_specs["tech"].isin(disabled)
    ].copy()
    truck_tech_specs = truck_tech_specs.loc[
        ~truck_tech_specs["tech"].isin(disabled)
    ].copy()
    transmission_tech_specs = (
        specs.transmission_tech_specs
        if transmission_enabled
        else specs.transmission_tech_specs.iloc[0:0]
    )
    transmission_tech_specs = transmission_tech_specs.loc[
        ~transmission_tech_specs["tech"].isin(disabled)
    ].copy()
    trans_techs = set(transmission_tech_specs["tech"])
    pipe_techs = set(pipeline_tech_specs["tech"])
    truck_techs = set(truck_tech_specs["tech"])

    return TechSpecs(
        pipeline_tech_specs=pipeline_tech_specs,
        truck_tech_specs=truck_tech_specs,
        transmission_tech_specs=transmission_tech_specs,
        pipe_techs=pipe_techs,
        truck_techs=truck_techs,
        trans_techs=trans_techs,
        transport_techs=pipe_techs | truck_techs | trans_techs,
    )


def remove_disabled_transport_technologies(
    db_encoded: dict[str, pd.DataFrame],
    disabled_techs: set[str],
) -> None:
    """Remove disabled transport technologies from inherited database tables."""

    if not disabled_techs:
        return

    removed_rows = 0
    for table_name, table in db_encoded.items():
        filtered = table
        for column in ("tech", "tech_or_group", "technology"):
            if column in filtered.columns:
                keep = ~filtered[column].astype(str).isin(disabled_techs)
                removed_rows += int((~keep).sum())
                filtered = filtered.loc[keep].copy()
        db_encoded[table_name] = filtered

    print(
        "Disabled transport technologies removed: "
        f"{', '.join(sorted(disabled_techs))} ({removed_rows:,} inherited rows)"
    )


def normalize_province_codes(values: pd.Series) -> pd.Series:
    """Normalize Canadian province names and abbreviations to canonical codes.

    Input values are converted to nullable strings and stripped of surrounding
    whitespace. Values already formatted as two alphabetic characters are
    uppercased and retained as province or territory codes. All remaining values
    are matched case-insensitively against ``PROVINCE_NAME_TO_CODE``.

    Values that are missing or cannot be mapped remain ``pd.NA``.

    Parameters
    ----------
    values : pd.Series
        Series containing Canadian province or territory names, abbreviations, or
        missing values.

    Returns
    -------
    pd.Series
        Nullable string Series aligned to the original index and containing
        normalized two-letter province or territory codes where recognized.
    """

    normalized = values.astype("string").str.strip()
    upper = normalized.str.upper()

    code_mask = upper.str.fullmatch(r"[A-Z]{2}", na=False)
    output = pd.Series(pd.NA, index=values.index, dtype="string")
    output.loc[code_mask] = upper.loc[code_mask]

    names = normalized.str.casefold()
    output.loc[~code_mask] = names.loc[~code_mask].map(
        PROVINCE_NAME_TO_CODE
    )

    return output


def filter_to_configured_provinces(
    data: pd.DataFrame,
    configured_provinces: tuple[str, ...],
    dataset_label: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Filter a province-mapped point table to the configured study area.

    The input table must contain a ``province`` column produced by the legacy-input
    mapping stage. Province and territory values are normalized to canonical
    two-letter codes and validated before rows are partitioned according to the
    province codes selected in the build profile.

    Both retained and excluded rows preserve the normalized province codes and
    original table structure.

    Parameters
    ----------
    data : pd.DataFrame
        Point-based input table containing a ``province`` column.
    configured_provinces : tuple[str, ...]
        Province and territory codes included in the active build profile.
    dataset_label : str
        Human-readable dataset name used in validation errors and console output.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame]
        Two DataFrames containing, respectively, rows inside and outside the
        configured provinces.

    Raises
    ------
    ValueError
        If the required ``province`` column is missing or any province value cannot
        be normalized to a recognized code.
    """
    if "province" not in data.columns:
        raise ValueError(
            f"{dataset_label} is missing the required 'province' column. "
            "Run the legacy-input preprocessing stage before schema encoding."
        )

    working = data.copy()
    working["province"] = normalize_province_codes(working["province"])

    if working["province"].isna().any():
        examples = (
            data.loc[working["province"].isna(), "province"]
            .astype(str)
            .drop_duplicates()
            .head(10)
            .tolist()
        )
        raise ValueError(
            f"{dataset_label} contains unrecognized province values: "
            f"{examples}"
        )

    selected = {
        str(code).upper().strip()
        for code in configured_provinces
    }
    keep_mask = working["province"].isin(selected)

    included = working.loc[keep_mask].copy()
    excluded = working.loc[~keep_mask].copy()

    print(
        f"{dataset_label}: retained {len(included):,} row(s) in configured "
        f"provinces and excluded {len(excluded):,} row(s)."
    )

    return included, excluded


def estimate_max_snap_distance_m(
    graph_nodes: gpd.GeoDataFrame,
    max_snap_distance_factor: float,
) -> float:
    """Estimate the maximum distance permitted for nearest-node snapping.

    The threshold is derived from the graph's configured grid resolution and a
    dimensionless scaling factor. Geographic resolutions are converted from decimal
    degrees using an approximate value of 111 kilometres per degree, while
    projected resolutions expressed in kilometres are converted directly to metres.

    Parameters
    ----------
    graph_nodes : gpd.GeoDataFrame
        Graph-node table containing uniform ``grid_type``, ``resolution``, and
        ``resolution_unit`` metadata.
    max_snap_distance_factor : float
        Multiplier applied to the nominal grid resolution to define the maximum
        allowable nearest-node fallback distance.

    Returns
    -------
    float
        Maximum nearest-node snapping distance in metres.

    Raises
    ------
    ValueError
        If the grid type and resolution unit do not identify a supported geographic
        or projected grid representation.
    """

    grid_type = str(graph_nodes["grid_type"].iloc[0])
    resolution = float(graph_nodes["resolution"].iloc[0])
    resolution_unit = str(graph_nodes["resolution_unit"].iloc[0])

    if grid_type == "geographic" or resolution_unit == "degree":
        nominal_resolution_m = resolution * 111_000.0
    elif grid_type == "projected" or resolution_unit == "km":
        nominal_resolution_m = resolution * 1_000.0
    else:
        raise ValueError(
            "Cannot estimate snap threshold from graph metadata: "
            f"grid_type={grid_type!r}, resolution_unit={resolution_unit!r}."
        )

    return max_snap_distance_factor * nominal_resolution_m


def build_point_assignment_context(
    graph_nodes: gpd.GeoDataFrame,
    max_snap_distance_factor: float,
) -> PointAssignmentContext:
    """Precompute reusable graph objects for assigning points to model regions.

    The graph-node layer is reduced to region identifiers and geometries, then
    reprojected to the Statistics Canada Lambert CRS for distance-based fallback
    operations. Spatial indexes are initialized for both the native and metric
    representations, and the maximum permitted nearest-node snapping distance is
    derived from the graph resolution and configured scaling factor.

    Parameters
    ----------
    graph_nodes : gpd.GeoDataFrame
        Graph-node layer containing region geometries and uniform grid metadata.
    max_snap_distance_factor : float
        Multiplier applied to the nominal grid resolution when calculating the
        nearest-node fallback threshold.

    Returns
    -------
    PointAssignmentContext
        Precomputed native and metric graph-node layers together with the maximum
        allowable snapping distance in metres.
    """

    total_start = perf_counter()
    print("\nPreparing reusable graph-assignment context...", flush=True)

    graph_nodes_native = graph_nodes[["region", "geometry"]].copy()
    graph_nodes_metric = graph_nodes_native.to_crs(
        STAT_CANADA_LAMBERT_CRS
    )

    max_snap_distance_m = estimate_max_snap_distance_m(
        graph_nodes=graph_nodes,
        max_snap_distance_factor=max_snap_distance_factor,
    )

    print("  Building native graph-node spatial index...", flush=True)
    _ = graph_nodes_native.sindex
    print("  Building metric graph-node spatial index...", flush=True)
    _ = graph_nodes_metric.sindex

    print(
        f"  Maximum nearest fallback distance: "
        f"{max_snap_distance_m:,.0f} m",
        flush=True,
    )
    print(
        f"  Graph-assignment context prepared in "
        f"{perf_counter() - total_start:.1f} s.",
        flush=True,
    )

    return PointAssignmentContext(
        graph_nodes_native=graph_nodes_native,
        graph_nodes_metric=graph_nodes_metric,
        max_snap_distance_m=max_snap_distance_m,
    )


def snap_points_to_graph_nodes(
    points: pd.DataFrame | gpd.GeoDataFrame,
    context: PointAssignmentContext,
    lon_col: str = "lon",
    lat_col: str = "lat",
    dataset_label: str = "points",
) -> pd.DataFrame:
    """Assign WGS84 point records to the selected graph regions.

    Input coordinates are converted to a GeoDataFrame and reprojected to the graph's
    native CRS. Points are first assigned by a direct point-in-polygon join. Any
    unmatched points are then assigned to the nearest graph region in the Statistics
    Canada Lambert CRS.

    Nearest assignments are accepted only when they fall within the precomputed
    distance threshold. Points beyond that threshold are written to a diagnostic
    audit CSV and require an interactive decision to either exclude the outliers and
    continue or stop the schema build. Accepted assignments are returned as a
    non-spatial DataFrame with the assigned ``region`` column.

    Parameters
    ----------
    points : pd.DataFrame | gpd.GeoDataFrame
        Point records containing longitude and latitude coordinates. Any existing
        geometry column is discarded and rebuilt from the specified coordinates.
    context : PointAssignmentContext
        Precomputed native and metric graph-node layers and maximum nearest-node
        fallback distance.
    lon_col : str, default="lon"
        Name of the longitude column.
    lat_col : str, default="lat"
        Name of the latitude column.
    dataset_label : str, default="points"
        Human-readable dataset name used in console messages, errors, and audit
        filenames.

    Returns
    -------
    pd.DataFrame
        Input records with their assigned graph-region identifiers. Records that
        exceed the snap-distance threshold are omitted only when the user explicitly
        chooses to continue without them.

    Raises
    ------
    ValueError
        If a coordinate column is missing, coordinates cannot be converted to
        numeric values, one or more accepted points remain unassigned, or the user
        stops the build after reviewing graph-snap outliers.
    PermissionError
        If neither the default nor timestamped audit CSV can be written.
    """

    total_start = perf_counter()

    points_df = (
        pd.DataFrame(points.drop(columns="geometry"))
        if isinstance(points, gpd.GeoDataFrame)
        else points.copy()
    )

    for column in [lon_col, lat_col]:
        if column not in points_df.columns:
            raise ValueError(
                f"{dataset_label} is missing coordinate column {column!r}."
            )

    print(
        f"\n{dataset_label}: assigning {len(points_df):,} point(s) "
        "to graph regions...",
        flush=True,
    )

    points_wgs84 = gpd.GeoDataFrame(
        points_df,
        geometry=gpd.points_from_xy(
            pd.to_numeric(points_df[lon_col], errors="raise"),
            pd.to_numeric(points_df[lat_col], errors="raise"),
        ),
        crs="EPSG:4326",
    )
    native_crs = context.graph_nodes_native.crs

    if native_crs is None:
        raise ValueError(
            "Graph-node assignment context has an undefined native CRS."
        )

    points_native = points_wgs84.to_crs(native_crs)

    step_start = perf_counter()
    print(
        f"{dataset_label}: running direct point-in-polygon join...",
        flush=True,
    )
    snapped = gpd.sjoin(
        points_native,
        context.graph_nodes_native,
        how="left",
        predicate="within",
    ).drop(columns="index_right")
    print(
        f"{dataset_label}: direct join complete "
        f"({perf_counter() - step_start:.1f} s).",
        flush=True,
    )

    unmatched_mask = snapped["region"].isna()
    n_unmatched = int(unmatched_mask.sum())

    print(
        f"{dataset_label}: direct join assigned "
        f"{len(snapped) - n_unmatched:,}; nearest fallback required for "
        f"{n_unmatched:,}.",
        flush=True,
    )

    if n_unmatched > 0:
        step_start = perf_counter()
        nearest_points = points_native.loc[unmatched_mask].to_crs(
            STAT_CANADA_LAMBERT_CRS
        )

        print(
            f"{dataset_label}: running bounded nearest-region join...",
            flush=True,
        )
        snapped_nearest = gpd.sjoin_nearest(
            nearest_points,
            context.graph_nodes_metric,
            how="left",
            distance_col="snap_distance_m",
        )
        snapped_nearest = snapped_nearest.loc[
            ~snapped_nearest.index.duplicated(keep="first")
        ]
        print(
            f"{dataset_label}: nearest join complete "
            f"({perf_counter() - step_start:.1f} s).",
            flush=True,
        )

        too_far = (
            snapped_nearest["snap_distance_m"]
            > context.max_snap_distance_m
        )
        excluded_outlier_indices: list[int] = []

        if too_far.any():
            diagnostic_columns = [
                column
                for column in [
                    "lon",
                    "lat",
                    "longitude",
                    "latitude",
                    "province",
                    "province_name",
                    "province_assignment_method",
                    "province_distance_km",
                    "region",
                    "snap_distance_m",
                ]
                if column in snapped_nearest.columns
            ]

            diagnostic = pd.DataFrame(
                snapped_nearest.loc[too_far, diagnostic_columns]
            ).copy()
            diagnostic["snap_distance_km"] = (
                diagnostic["snap_distance_m"] / 1_000.0
            )

            safe_label = (
                dataset_label.lower()
                .replace(" ", "_")
                .replace("+", "and")
            )
            diagnostic_path = (
                GRAPH_SNAP_AUDIT_DIR
                / f"{safe_label}_graph_snap_distance_audit.csv"
            )
            diagnostic_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                diagnostic.to_csv(diagnostic_path, index=False)
            except PermissionError:
                timestamp = pd.Timestamp.now().strftime("%Y%m%d_%H%M%S")
                diagnostic_path = (
                    GRAPH_SNAP_AUDIT_DIR
                    / (
                        f"{safe_label}_graph_snap_distance_audit_"
                        f"{timestamp}.csv"
                    )
                )
                diagnostic.to_csv(diagnostic_path, index=False)

                print(
                    "The default audit CSV is open or locked. "
                    "Wrote a timestamped audit file instead.",
                    flush=True,
                )

            largest_distances = (
                diagnostic["snap_distance_km"]
                .sort_values(ascending=False)
                .round(1)
                .tolist()
            )

            print(
                f"\n{dataset_label}: {int(too_far.sum()):,} point(s) exceed "
                f"the graph snap limit of "
                f"{context.max_snap_distance_m / 1_000.0:,.1f} km.",
                flush=True,
            )
            print(
                f"Actual distances: {largest_distances} km.",
                flush=True,
            )
            print(
                f"Audit written to: {diagnostic_path}",
                flush=True,
            )
            print(
                "Review the audit file before deciding whether to continue.",
                flush=True,
            )

            while True:
                response = input(
                    "Continue the schema build and exclude these outliers? "
                    "[y/n]: "
                ).strip().lower()

                if response in {"y", "yes"}:
                    excluded_outlier_indices = (
                        snapped_nearest.index[too_far].tolist()
                    )
                    print(
                        f"{dataset_label}: excluding "
                        f"{len(excluded_outlier_indices):,} outlier point(s) "
                        "and continuing.",
                        flush=True,
                    )
                    break

                if response in {"n", "no"}:
                    raise ValueError(
                        f"{dataset_label}: schema build stopped by user after "
                        f"{int(too_far.sum()):,} graph-snap outlier(s) were "
                        f"identified. Audit: {diagnostic_path}"
                    )

                print("Please enter y or n.", flush=True)

        accepted_nearest = snapped_nearest.loc[~too_far]

        snapped.loc[
            accepted_nearest.index,
            "region",
        ] = accepted_nearest["region"]

        if excluded_outlier_indices:
            snapped = snapped.drop(
                index=excluded_outlier_indices,
                errors="ignore",
            )

        if not accepted_nearest.empty:
            print(
                f"{dataset_label}: accepted nearest fallback distance "
                f"(max {accepted_nearest['snap_distance_m'].max():,.0f} m, "
                f"mean {accepted_nearest['snap_distance_m'].mean():,.0f} m).",
                flush=True,
            )

    if snapped["region"].isna().any():
        raise ValueError(
            f"{dataset_label}: one or more points could not be assigned."
        )

    output = pd.DataFrame(
        snapped.drop(columns="geometry", errors="ignore")
    )

    print(
        f"{dataset_label}: assignment complete in "
        f"{perf_counter() - total_start:.1f} s.",
        flush=True,
    )

    return output


def build_site_attributes(
    inputs: LoadedInputs,
    canonical: CanonicalLinks,
    build_config: GeospatialBuildConfig,
) -> SnappedInputs:
    """Snap site and CO2 points and merge regional gasoline demand.

    The existing site/LCOE workflow and CO2-facility workflow remain point
    based. Gasoline demand is not snapped here: it is spatially assigned to the
    selected basemap by the Silver gasoline-demand stage and joined by region.

    The resulting site-attribute table contains one row per canonical node
    region and includes demand, electricity potential, the annual CO2 emissions
    baseline, mapped CO2 facility counts, and a placeholder CO2 capture cost.

    Parameters
    ----------
    inputs : LoadedInputs
        Loaded geospatial, baseline database, emissions, regional gasoline
        demand, and site input data for the selected schema configuration.
    canonical : CanonicalLinks
        Canonical node and edge topology used to ensure every selected graph
        node receives a site-attribute row.

    Returns
    -------
    SnappedInputs
        Container holding the node-level site attributes, positive-emissions CO2
        facilities used for snapping, and the original clean CO2 facility layer.
    """
    print("\nSnapping site and CO2 inputs to selected graph nodes...")

    assignment_context = build_point_assignment_context(
        graph_nodes=inputs.graph_nodes,
        max_snap_distance_factor=(
            build_config.schema.max_snap_distance_factor
        ),
    )

    raw_points_non_co2 = inputs.sites_raw.copy()

    numeric_cols = raw_points_non_co2.select_dtypes(include="number").columns
    raw_points_non_co2[numeric_cols] = raw_points_non_co2[numeric_cols].fillna(0)

    if raw_points_non_co2.empty:
        # Renewable supply uses full Silver polygons, not legacy LCOE site points.
        excluded_non_co2 = raw_points_non_co2.copy()
        snapped_non_co2 = pd.DataFrame({"region": pd.Series(dtype=str),
                                       "LCOE": pd.Series(dtype=float), "max_elec": pd.Series(dtype=float)})
    else:
        raw_points_non_co2, excluded_non_co2 = (
            filter_to_configured_provinces(
                data=raw_points_non_co2,
                configured_provinces=build_config.study_area.provinces,
                dataset_label="sites_full",
            )
        )

        snapped_non_co2 = snap_points_to_graph_nodes(
            points=raw_points_non_co2,
            context=assignment_context,
            dataset_label="sites_full",
        )

    co2_facilities = inputs.co2_raw.copy()
    co2_facilities["co2"] = pd.to_numeric(
        co2_facilities["emissions_kt_co2e_per_year"],
        errors="coerce",
    ).fillna(0) * CO2_KT_TO_T_FACTOR

    co2_facilities = co2_facilities.loc[co2_facilities["co2"] > 0].copy()

    filtered_co2, excluded_co2 = filter_to_configured_provinces(
        data=co2_facilities,
        configured_provinces=build_config.study_area.provinces,
        dataset_label="CO2 facilities",
    )

    co2_crs = inputs.co2_raw.crs

    if co2_crs is None:
        raise ValueError(
            "The processed CO2 facility layer has an undefined CRS."
        )

    co2_facilities = gpd.GeoDataFrame(
        filtered_co2,
        geometry="geometry",
        crs=co2_crs,
    )

    snapped_co2 = snap_points_to_graph_nodes(
        points=co2_facilities,
        context=assignment_context,
        lon_col="longitude",
        lat_col="latitude",
        dataset_label="CO2 facilities",
    )

    co2_region = (
        snapped_co2
        .groupby("region", as_index=False)
        .agg(
            co2=("co2", "sum"),
            n_co2_facilities=("facility_id", "count"),
        )
    )

    site_attributes_non_co2 = (
        snapped_non_co2
        .groupby("region", as_index=False)
        .agg(
            LCOE=("LCOE", "mean"),
            max_elc=("max_elec", "sum"),
        )
    )

    regional_gasoline_demand = inputs.gasoline_regions[
        ["region", "province", "demand"]
    ].copy()
    regional_gasoline_demand["region"] = (
        regional_gasoline_demand["region"].astype(str)
    )
    regional_gasoline_demand["demand"] = pd.to_numeric(
        regional_gasoline_demand["demand"],
        errors="raise",
    )

    site_attributes = (
        canonical.region_table[["region"]]
        .merge(site_attributes_non_co2, on="region", how="left")
        .merge(
            regional_gasoline_demand,
            on="region",
            how="left",
            validate="one_to_one",
        )
        .merge(co2_region, on="region", how="left")
        .fillna(
            {
                "LCOE": 0,
                "max_elc": 0,
                "demand": 0,
                "co2": 0,
                "n_co2_facilities": 0,
            }
        )
    )

    site_attributes["co2_cost"] = 50

    print(f"Snapped region rows: {len(site_attributes):,}")
    print(f"Regions with demand: {(site_attributes['demand'] > 0).sum():,}")
    print(f"Regions with CO2: {(site_attributes['co2'] > 0).sum():,}")
    print(f"CO2 facilities mapped: {int(site_attributes['n_co2_facilities'].sum()):,}")
    print(f"Total CO2 mapped: {site_attributes['co2'].sum():,.2f} t CO2e/year")
    print(f"Regions with electricity potential: {(site_attributes['max_elc'] > 0).sum():,}")
    print(
        f"CO2 facilities dropped (zero/negative emissions): "
        f"{len(inputs.co2_raw) - len(co2_facilities):,}"
    )
    print(
        "Site point rows excluded outside configured provinces: "
        f"{len(excluded_non_co2):,}"
    )
    print(
        "Positive-emissions CO2 facilities excluded outside configured provinces: "
        f"{len(excluded_co2):,}"
    )
    if not excluded_co2.empty and "co2" in excluded_co2.columns:
        print(
            "CO2 excluded outside configured provinces: "
            f"{excluded_co2['co2'].sum():,.2f} t CO2e/year"
        )

    return SnappedInputs(
        site_attributes=site_attributes,
        co2_facilities=co2_facilities,
        co2_raw=inputs.co2_raw,
    )


# =============================================================================
# Node table rebuilds
# =============================================================================

def rebuild_demand(
    db_encoded: dict[str, pd.DataFrame],
    site_attributes: pd.DataFrame,
    model_period: int,
) -> None:
    """Rebuild the gasoline-demand table from Silver regional demand.

    Rows with positive gasoline demand are selected from the node-level site
    attributes and encoded into the CANOE/TEMOA ``Demand`` table. Each retained
    graph region receives one annual representative-year demand record for
    commodity ``d_gsl`` in the configured model period. The values are annual
    gasoline tonnes allocated to the selected basemap by the Silver gasoline
    demand workflow.

    The rebuilt table is checked to confirm that each region appears only once and
    that all encoded demand values are strictly positive.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. The
        existing ``Demand`` table is replaced in place.
    site_attributes : pd.DataFrame
        Node-level attribute table containing the Silver ``region`` and
        ``demand`` columns.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If the rebuilt table contains duplicate regions or any non-positive demand
        value.
    """

    demand_sites = (
        site_attributes.loc[site_attributes["demand"] > 0]
        .reset_index(drop=True)
    )

    db_encoded["demand"] = pd.DataFrame(
        {
            "region": demand_sites["region"],
            "period": model_period,
            "commodity": "d_gsl",
            "demand": demand_sites["demand"],
            "units": "t/year",
            "notes": (
                "Annual gasoline demand in tonnes allocated by the Silver "
                "gasoline-demand workflow to the selected basemap region"
            ),
            "data_source": "Silver regional gasoline demand",
            "dq_cred": None,
            "dq_geog": None,
            "dq_struc": None,
            "dq_tech": None,
            "dq_time": None,
            "data_id": DATA_ID,
        }
    )

    assert db_encoded["demand"]["region"].nunique() == len(
        db_encoded["demand"]
    )
    assert db_encoded["demand"]["demand"].gt(0).all()

    print(f"Demand rows: {len(db_encoded['demand']):,}")


def rebuild_capacity_limits(
    db_encoded: dict[str, pd.DataFrame],
    site_attributes: pd.DataFrame,
    model_period: int,
    period_years: int,
    emissions_projection_method: str,
) -> None:
    """Rebuild node-level capacity limits for CO2 capture and electricity generation.

    For every snapped graph region, this function creates two upper-bound
    ``LimitCapacity`` records for period 1: one for ``CO2_CAP`` using the mapped
    annual Silver CO2 availability and one for ``ELC_GEN`` using the mapped
    maximum electricity potential. Temoa optimizes one representative year and
    repeats it across the model period, so annual availability is not multiplied
    by the number of period years before it is encoded. The
    rebuilt table replaces any existing
    ``LimitCapacity`` table in the encoded database and includes shared geospatial
    provenance metadata.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. The
        existing ``LimitCapacity`` table is replaced in place.
    site_attributes : pd.DataFrame
        Snapped node-level attribute table containing ``region``, ``co2``, and
        ``max_elc`` columns.
    period_years : int
        Number of years represented by the single model period.
    emissions_projection_method : str
        Projection rule from the model registry. ``"constant"`` encodes the
        annual baseline unchanged as representative-year capacity, which Temoa
        assumes occurs in every year of the period.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If the rebuilt table does not contain exactly two capacity-limit rows for
        every site-attribute record.
    """

    if period_years <= 0:
        raise ValueError("Emission projection period_years must be positive.")
    if emissions_projection_method != "constant":
        raise ValueError(
            "Unsupported emissions projection method: "
            f"{emissions_projection_method!r}."
        )

    db_encoded["limit_capacity"] = pd.concat(
        [
            pd.DataFrame(
                {
                    "region": site_attributes["region"],
                    "period": model_period,
                    "tech_or_group": "CO2_CAP",
                    "operator": "le",
                    "capacity": site_attributes["co2"],
                    "units": "t CO2e/year",
                    "notes": (
                        "Annual CO2 facility-emissions baseline held constant "
                        f"in each representative year of the {period_years}-year "
                        "model period"
                    ),
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            ),
            pd.DataFrame(
                {
                    "region": site_attributes["region"],
                    "period": model_period,
                    "tech_or_group": "ELC_GEN",
                    "operator": "le",
                    "capacity": site_attributes["max_elc"],
                    "units": None,
                    "notes": (
                        "Electricity potential snapped to selected "
                        "geospatial graph node"
                    ),
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            ),
        ],
        ignore_index=True,
    )

    assert len(db_encoded["limit_capacity"]) == 2 * len(site_attributes)

    print(f"LimitCapacity rows: {len(db_encoded['limit_capacity']):,}")


def rebuild_storage_capacity_limits(
    db_encoded: dict[str, pd.DataFrame],
    budgets: pd.DataFrame | None,
    mapping: str,
    model_period: int,
    period_years: int,
) -> None:
    """Cap cumulative storage through annual-equivalent single-period limits.

    Shared pools unique assessment P50 totals globally. Equal weighting sums
    each assessment's equal cell shares at each model region. Neither option
    imposes an independently estimated injection-rate constraint.
    """
    if mapping == "unlimited":
        return
    if mapping not in {"equal_weighted", "shared"}:
        raise ValueError("Unknown storage capacity mapping.")
    if budgets is None or budgets.empty:
        raise ValueError("Capped storage requires nonempty Silver P50 capacity budgets.")
    if period_years <= 0:
        raise ValueError("Storage capacity period_years must be positive.")
    required = {"storage_assessment_id", "region", "p50_tonnes", "equal_weighted_p50_tonnes"}
    if not required.issubset(budgets.columns):
        raise ValueError("Silver storage capacity mapping is missing required columns.")
    if budgets.duplicated(["storage_assessment_id", "region"]).any():
        raise ValueError("Duplicate assessment-region capacity budgets.")
    for field in ["p50_tonnes", "equal_weighted_p50_tonnes"]:
        values = pd.to_numeric(budgets[field], errors="coerce")
        if not (values.gt(0) & values.lt(float("inf"))).all():
            raise ValueError("Silver capacity budgets must be finite and positive.")
    grouped = budgets.groupby("storage_assessment_id")
    if grouped["p50_tonnes"].nunique().ne(1).any():
        raise ValueError("Inconsistent P50 totals within an assessment.")
    totals = grouped["p50_tonnes"].first()
    shares = grouped["equal_weighted_p50_tonnes"].sum()
    if not np.allclose(totals, shares):
        raise ValueError("Equal capacity shares do not conserve assessment P50 totals.")
    eligible = set(db_encoded["efficiency"].loc[
        db_encoded["efficiency"]["tech"].eq("CO2_INJECT"), "region"
    ])
    if set(budgets["region"]) != eligible:
        raise ValueError("Silver capacity budgets do not match eligible injection regions.")
    if mapping == "shared":
        capacities = pd.Series({"global": totals.sum()})
    else:
        capacities = budgets.groupby("region")["equal_weighted_p50_tonnes"].sum()
    rows = [
        {"region": region, "period": model_period, "tech_or_group": "CO2_INJECT",
         "operator": "le", "activity": float(capacity / period_years),
         "units": "t CO2/year", "notes": f"P50 {mapping} cumulative capacity over {period_years} years",
         "data_id": DATA_ID}
        for region, capacity in capacities.items()
    ]
    limits = pd.DataFrame(rows, columns=db_encoded["limit_activity"].columns)
    existing = db_encoded["limit_activity"]
    db_encoded["limit_activity"] = (
        limits if existing.empty else pd.concat([existing, limits], ignore_index=True)
    )


def resolve_storage_target(
    config: ResolvedSchemaConfig,
    site_attributes: pd.DataFrame,
) -> ResolvedSchemaConfig:
    """Resolve storage policy against positive point-source emissions in Gold.

    Use the post-filtering, post-snapping regional baseline also used to encode
    CO2_CAP availability. Excluded facilities and prospective DAC are not part
    of this denominator. This removes source-quantity overcommitment, but does
    not guarantee feasibility under network, fuel, or geological constraints.
    """
    if site_attributes["region"].duplicated().any():
        raise ValueError("Storage target baseline requires unique site regions.")
    emissions = pd.to_numeric(site_attributes["co2"], errors="coerce")
    if not emissions.map(lambda value: math.isfinite(value) and value >= 0).all():
        raise ValueError("Storage target point-source emissions must be finite and nonnegative.")
    annual_baseline = float(emissions.sum())
    target = config.storage_minimum_cumulative_activity
    if config.storage_requirement == "minimum_point_source_fraction":
        fraction = config.storage_point_source_fraction
        if not math.isfinite(fraction) or not 0 < fraction <= 1:
            raise ValueError("Storage point-source fraction must be greater than 0 and at most 1.")
        years = config.model_end_year - config.model_start_year
        if years <= 0 or annual_baseline <= 0:
            raise ValueError("A fractional storage target requires positive point-source emissions and period duration.")
        target = fraction * annual_baseline * years
        print(
            f"Storage target: {fraction:.1%} of {annual_baseline:,.2f} t CO2e/year "
            f"point-source emissions = {target / years:,.2f} t/year; "
            f"{target:,.2f} t over {years} years"
        )
    return replace(
        config,
        storage_minimum_cumulative_activity=target,
        storage_point_source_annual_emissions=annual_baseline,
    )


def rebuild_storage_activity_limit(
    db_encoded: dict[str, pd.DataFrame],
    requirement: str,
    minimum_cumulative_activity: float,
    model_period: int,
    period_years: int,
) -> None:
    """Rebuild the optional system-wide minimum geological-storage constraint.

    ``minimum_cumulative_activity`` is a whole-period policy target. Temoa's
    ``LimitActivity`` formulation constrains annual activity, so the target is
    divided by the model-period duration before encoding.
    Because ``CO2_INJECT`` has unit efficiency to ``co2_stored``, the activity
    lower bound is the annual-equivalent stored-CO2 flow. Existing constraints
    for other technologies are preserved.
    """

    if requirement not in {"none", "minimum_cumulative_activity", "minimum_point_source_fraction"}:
        raise ValueError(
            "Storage requirement must be 'none' or "
            "'minimum_cumulative_activity' or 'minimum_point_source_fraction'."
        )

    if minimum_cumulative_activity < 0:
        raise ValueError("Storage minimum activity cannot be negative.")
    if period_years <= 0:
        raise ValueError("Storage projection period_years must be positive.")

    limit_activity = db_encoded["limit_activity"]
    db_encoded["limit_activity"] = limit_activity.loc[
        limit_activity["tech_or_group"] != "CO2_INJECT"
    ].copy()

    if requirement == "none":
        if minimum_cumulative_activity != 0:
            raise ValueError(
                "Storage minimum activity must be zero when the requirement "
                "is 'none'."
            )
        print("CO2 storage minimum activity: disabled")
        return

    if minimum_cumulative_activity <= 0:
        raise ValueError(
            "Storage minimum activity must be positive when the requirement "
            "is 'minimum_cumulative_activity'."
        )

    storage_processes = db_encoded["efficiency"].loc[
        db_encoded["efficiency"]["tech"] == "CO2_INJECT"
    ]
    if storage_processes.empty:
        raise ValueError(
            "A minimum storage activity was requested, but no CO2_INJECT "
            "processes are available under the selected storage eligibility."
        )

    minimum_annual_equivalent = minimum_cumulative_activity / period_years

    row = {
        "region": "global",
        "period": model_period,
        "tech_or_group": "CO2_INJECT",
        "operator": "ge",
        "activity": float(minimum_annual_equivalent),
        "units": "t CO2e/year",
        "notes": (
            "Annual equivalent of cumulative geological CO2 storage target "
            f"over {period_years}-year model period"
        ),
        "data_source": None,
        "dq_cred": None,
        "dq_geog": None,
        "dq_struc": None,
        "dq_tech": None,
        "dq_time": None,
        "data_id": DATA_ID,
    }
    storage_limit = pd.DataFrame(
        [row],
        columns=db_encoded["limit_activity"].columns,
    )
    db_encoded["limit_activity"] = pd.concat(
        [db_encoded["limit_activity"], storage_limit],
        ignore_index=True,
    )

    encoded = db_encoded["limit_activity"].loc[
        db_encoded["limit_activity"]["tech_or_group"] == "CO2_INJECT"
    ]
    assert len(encoded) == 1
    assert encoded.iloc[0]["region"] == "global"
    assert encoded.iloc[0]["period"] == model_period
    assert encoded.iloc[0]["operator"] == "ge"
    assert encoded.iloc[0]["activity"] == float(minimum_annual_equivalent)

    print(
        "CO2 storage minimum cumulative activity: "
        f"{minimum_cumulative_activity:,.2f} t CO2e/model period "
        f"({minimum_annual_equivalent:,.2f} t CO2e/year equivalent)"
    )


def rebuild_node_costs(
    db_encoded: dict[str, pd.DataFrame],
    site_attributes: pd.DataFrame,
    model_period: int,
    gasoline_prices: pd.DataFrame,
    model_end_year: int,
) -> pd.DataFrame:
    """Rebuild node-level cost tables from snapped site attributes.

    This function replaces existing node-level ``CostVariable`` rows for
    selected technologies with geospatially assigned costs for electricity
    generation, CO2 capture, and backup gasoline supply. Backup gasoline costs
    are restricted to positive-demand regions so every cost row corresponds to
    a process defined by the TEMOA v4 efficiency index. It also replaces
    existing node-level ``CostInvest`` rows for electricity generation and CO2
    capture with fixed investment-cost assumptions for every selected graph
    node.

    The input database dictionary is modified in place.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable encoded database table dictionary being rebuilt for the selected
        geospatial schema.
    site_attributes : pd.DataFrame
        Node-level attributes containing region, province, demand, LCOE and
        CO2 capture cost. Province comes from the Silver demand mapping.
    gasoline_prices : pd.DataFrame
        Validated Silver province-period gasoline prices in CAD2020/t gasoline.
    model_end_year : int
        Exclusive period boundary, also the selected EIA endpoint-price year.

    Returns
    -------
    pd.DataFrame
        Demand-region gasoline price audit, including source and proxy metadata.
    """
    gasoline_audit = map_conventional_prices(
        site_attributes, gasoline_prices, model_period, model_end_year,
    )

    node_costvariable = pd.concat(
        [
            pd.DataFrame(
                {
                    "region": site_attributes["region"],
                    "period": model_period,
                    "tech": "ELC_GEN",
                    "vintage": model_period,
                    "cost": site_attributes["LCOE"],
                    "units": "M$/MWh",
                    "notes": "Electricity generation cost snapped to selected graph node",
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            ),
            pd.DataFrame(
                {
                    "region": site_attributes["region"],
                    "period": model_period,
                    "tech": "CO2_CAP",
                    "vintage": model_period,
                    "cost": site_attributes["co2_cost"],
                    "units": "M$/t",
                    "notes": "CO2 capture cost snapped to selected graph node",
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            ),
            conventional_cost_rows(gasoline_audit, model_period, DATA_ID),
        ],
        ignore_index=True,
    )

    db_encoded["cost_variable"] = db_encoded["cost_variable"].loc[
        ~db_encoded["cost_variable"]["tech"].isin(NODE_COSTVARIABLE_TECHS)
    ].copy()
    db_encoded["cost_variable"] = pd.concat(
        [db_encoded["cost_variable"], node_costvariable],
        ignore_index=True,
    )

    node_costinvest = pd.concat(
        [
            pd.DataFrame(
                {
                    "region": site_attributes["region"],
                    "tech": "ELC_GEN",
                    "vintage": model_period,
                    "cost": 1000,
                    "units": None,
                    "notes": "Electricity generation fixed investment cost",
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            ),
            pd.DataFrame(
                {
                    "region": site_attributes["region"],
                    "tech": "CO2_CAP",
                    "vintage": model_period,
                    "cost": 1000,
                    "units": None,
                    "notes": "CO2 capture fixed investment cost",
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            ),
        ],
        ignore_index=True,
    )

    db_encoded["cost_invest"] = db_encoded["cost_invest"].loc[
        ~db_encoded["cost_invest"]["tech"].isin(NODE_COSTINVEST_TECHS)
    ].copy()
    db_encoded["cost_invest"] = pd.concat(
        [db_encoded["cost_invest"], node_costinvest],
        ignore_index=True,
    )

    print(f"Node CostVariable rows added: {len(node_costvariable):,}")
    print(f"Node CostInvest rows added: {len(node_costinvest):,}")

    return gasoline_audit


def build_input_split(
    regions: pd.Series,
    tech: str,
    input_comm: list[str],
    proportion: list[float],
    model_period: int,
    operator: str = "ge",
) -> pd.DataFrame:
    """Build annual input-split rows for one technology across regions.

    This helper creates ``LimitTechInputSplitAnnual`` rows for a technology
    whose input commodities must be supplied in fixed proportions. The same
    input split is applied to each selected graph-node region. The function
    validates that each input commodity has a matching proportion and that the
    proportions sum to one.

    Parameters
    ----------
    regions : pd.Series
        Region IDs where the input split should be applied.
    tech : str
        Technology receiving the fixed input split.
    input_comm : list[str]
        Input commodities required by the technology.
    proportion : list[float]
        Required input proportions corresponding to ``input_comm``.
    operator : str, default "ge"
        Constraint operator to assign to the input-split rows.

    Returns
    -------
    pd.DataFrame
        ``LimitTechInputSplitAnnual`` rows for the selected technology,
        commodities, and regions.

    Raises
    ------
    ValueError
        If the number of input commodities and proportions differs, or if the
        proportions do not sum to one.
    """
    if len(input_comm) != len(proportion):
        raise ValueError("input_comm and proportion must have same length.")

    if not math.isclose(sum(proportion), 1.0, rel_tol=1e-6):
        raise ValueError(
            f"Proportions for {tech} sum to {sum(proportion):.10f}, expected 1.0."
        )

    rows = []
    for comm, prop in zip(input_comm, proportion):
        rows.append(
            pd.DataFrame(
                {
                    "region": regions,
                    "period": model_period,
                    "input_comm": comm,
                    "tech": tech,
                    "operator": operator,
                    "proportion": prop,
                    "notes": None,
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            )
        )

    return pd.concat(rows, ignore_index=True)


def load_methanol_recipe(path: Path) -> dict[str, float]:
    """Read Nyári Table 6 in annual model units, without an H2 delivery booster."""
    table = pd.read_csv(path).set_index("input_comm", verify_integrity=True)
    if table["unit"].to_dict() != {"co2": "t", "h2": "t", "elc": "MWh"}:
        raise ValueError("Methanol requires exactly co2 (t), h2 (t) and elc (MWh).")
    recipe = table["quantity_per_t_ch3oh"].astype(float).to_dict()
    if not all(math.isfinite(a) and a > 0 for a in recipe.values()):
        raise ValueError("Methanol input requirements must be finite and positive.")
    return recipe


def rebuild_input_splits(
    db_encoded: dict[str, pd.DataFrame],
    site_attributes: pd.DataFrame,
    model_period: int,
    methanol_recipe: dict[str, float],
) -> None:
    """Rebuild annual input-split constraints for node production technologies.

    This function replaces the encoded ``LimitTechInputSplitAnnual`` table with
    fixed input-ratio constraints for gasoline and methanol production
    technologies. The same input split is applied across all selected graph-node
    regions using the regions present in ``site_attributes``.

    The input database dictionary is modified in place.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable encoded database table dictionary being rebuilt for the selected
        geospatial schema.
    site_attributes : pd.DataFrame
        Node-level snapped site attributes containing the selected graph-node
        ``region`` values.
    methanol_recipe : dict[str, float]
        Joint input amounts used to derive the annual shares.

    Returns
    -------
    None
    """
    node_regions = site_attributes["region"]

    gsl_input_split = build_input_split(
        node_regions,
        "GSL_PLANT",
        ["ch3oh", "h2"],
        [0.997782705, 0.002217295],
        model_period,
    )

    # TEMOA sums numeric input quantities, including both tonnes and MWh.
    total = sum(methanol_recipe.values())
    metoh_input_split = build_input_split(
        node_regions,
        "METOH_PLANT",
        list(methanol_recipe),
        [a / total for a in methanol_recipe.values()],
        model_period,
    )

    db_encoded["limit_tech_input_split_annual"] = pd.concat(
        [gsl_input_split, metoh_input_split],
        ignore_index=True,
    )

    print(
        "LimitTechInputSplitAnnual rows: "
        f"{len(db_encoded['limit_tech_input_split_annual']):,}"
    )


def rebuild_node_efficiency(
    db_encoded: dict[str, pd.DataFrame],
    site_attributes: pd.DataFrame,
    gen_efficiencies_raw: pd.DataFrame,
    model_period: int,
    methanol_recipe: dict[str, float],
) -> None:
    """Rebuild node-level efficiency rows on the selected graph regions.

    This function rebuilds the node-level ``Efficiency`` table entries using
    the selected geospatial graph-node regions. Technology efficiencies are
    taken from ``gen_efficiencies_raw`` and expanded across the applicable node
    regions. Most technologies are assigned to all selected nodes, while
    technologies in ``GASOLINE_DEMAND_RESTRICTED_TECHS`` (``GSL_BACKUP``)
    are assigned only to regions with positive gasoline
    demand.

    The function also adds ``GSL_DEMAND`` efficiency rows for regions with
    encoded gasoline demand, then replaces existing node-level efficiency rows
    for the rebuilt technologies. Edge-region transport efficiency rows are
    excluded here because they are rebuilt later by the transport-table logic.

    The input database dictionary is modified in place.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable encoded database table dictionary being rebuilt for the selected
        geospatial schema.
    site_attributes : pd.DataFrame
        Node-level snapped site attributes containing selected graph-node
        regions and demand values.
    gen_efficiencies_raw : pd.DataFrame
        Raw generation and node-technology efficiency assumptions.
    methanol_recipe : dict[str, float]
        Joint input amounts used to derive the synthesis efficiencies.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If ``GSL_DEMAND`` coverage does not match encoded demand regions or if
        edge-region efficiency rows remain after the node-level rebuild.
    """
    if gen_efficiencies_raw["tech"].eq("METOH_PLANT").any():
        raise ValueError("Define METOH_PLANT only in methanol_recipe.csv.")
    # TEMOA adds the output contributions. Allocate equal portions of one
    # tonne to the required inputs, each consuming its full recipe quantity.
    contribution = 1.0 / len(methanol_recipe)
    methanol = pd.DataFrame([
        dict(tech="METOH_PLANT", input_comm=i, output_comm="ch3oh", efficiency=contribution / a)
        for i, a in methanol_recipe.items()
    ])
    efficiency_rows = []
    for row in pd.concat([gen_efficiencies_raw, methanol]).itertuples(index=False):
        if row.tech in GASOLINE_DEMAND_RESTRICTED_TECHS:
            regions = site_attributes.loc[
                site_attributes["demand"] > 0,
                "region",
            ].reset_index(drop=True)
        else:
            regions = site_attributes["region"].reset_index(drop=True)

        efficiency_rows.append(
            pd.DataFrame(
                {
                    "region": regions,
                    "input_comm": row.input_comm,
                    "tech": row.tech,
                    "vintage": model_period,
                    "output_comm": row.output_comm,
                    "efficiency": row.efficiency,
                    "notes": "Node-level efficiency rebuilt from snapped graph regions",
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            )
        )

    node_efficiency = pd.concat(efficiency_rows, ignore_index=True)

    demand_regions = db_encoded["demand"]["region"].drop_duplicates().reset_index(drop=True)

    gsl_demand_efficiency = pd.DataFrame(
        {
            "region": demand_regions,
            "input_comm": "gsl",
            "tech": "GSL_DEMAND",
            "vintage": model_period,
            "output_comm": "d_gsl",
            "efficiency": 1.0,
            "notes": "Gasoline demand technology rebuilt from Silver demand regions",
            "data_source": None,
            "dq_cred": None,
            "dq_geog": None,
            "dq_struc": None,
            "dq_tech": None,
            "dq_time": None,
            "data_id": DATA_ID,
        }
    )

    node_efficiency = pd.concat(
        [node_efficiency, gsl_demand_efficiency],
        ignore_index=True,
    )

    node_efficiency_techs = set(node_efficiency["tech"])

    db_encoded["efficiency"] = db_encoded["efficiency"].loc[
        (~db_encoded["efficiency"]["tech"].isin(node_efficiency_techs))
        & (~db_encoded["efficiency"]["region"].astype(str).str.contains("-", regex=False))
    ].copy()

    db_encoded["efficiency"] = pd.concat(
        [db_encoded["efficiency"], node_efficiency],
        ignore_index=True,
    )

    assert set(db_encoded["demand"]["region"]) == set(
        db_encoded["efficiency"].loc[
            db_encoded["efficiency"]["tech"] == "GSL_DEMAND",
            "region",
        ]
    )
    assert not db_encoded["efficiency"]["region"].astype(str).str.contains("-", regex=False).any()

    print(f"Node Efficiency rows added: {len(node_efficiency):,}")


def rebuild_storage_efficiency(
    db_encoded: dict[str, pd.DataFrame],
    storage_regions: pd.DataFrame,
    model_period: int,
    eligibility: str = "all_mapped",
) -> None:
    """Rebuild region-specific geological CO2 injection process rows.

    Only regions satisfying the configured Silver evidence rule receive the
    physical process
    ``co2 -> CO2_INJECT -> co2_stored``.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA tables being rebuilt.
    storage_regions : pd.DataFrame
        Validated regional Silver storage-evidence layer.
    eligibility : str, default="all_mapped"
        Evidence rule used to select injection-enabled regions.

    Returns
    -------
    None
        ``db_encoded["efficiency"]`` is modified in place.

    Raises
    ------
    ValueError
        If the regional storage evidence lacks required columns or contains
        duplicate eligible region identifiers.
    AssertionError
        If encoded ``CO2_INJECT`` coverage differs from accessible storage
        coverage or the physical process fields are incorrect.
    """
    eligibility_column = STORAGE_ELIGIBILITY_COLUMNS.get(eligibility)
    required_columns = {"region"}
    if eligibility_column is not None:
        required_columns.add(eligibility_column)
    missing_columns = required_columns - set(storage_regions.columns)
    if missing_columns:
        raise ValueError(
            "Regional storage evidence is missing required columns: "
            f"{sorted(missing_columns)}"
        )

    eligible_regions = select_storage_eligible_regions(
        storage_regions,
        eligibility,
    )

    if eligible_regions.duplicated().any():
        raise ValueError(
            "Accessible storage evidence contains duplicate region IDs."
        )

    storage_efficiency = pd.DataFrame(
        {
            "region": eligible_regions.reset_index(drop=True),
            "input_comm": "co2",
            "tech": "CO2_INJECT",
            "vintage": model_period,
            "output_comm": "co2_stored",
            "efficiency": 1.0,
            "units": None,
            "notes": (
                "CO2 injection availability derived from mapped geological "
                "storage evidence"
            ),
            "data_source": None,
            "dq_cred": None,
            "dq_geog": None,
            "dq_struc": None,
            "dq_tech": None,
            "dq_time": None,
            "data_id": DATA_ID,
        }
    )
    storage_efficiency = storage_efficiency[
        db_encoded["efficiency"].columns
    ].copy()

    existing_efficiency = db_encoded["efficiency"].loc[
        db_encoded["efficiency"]["tech"] != "CO2_INJECT"
    ].copy()
    if existing_efficiency.empty:
        db_encoded["efficiency"] = storage_efficiency.copy()
    elif storage_efficiency.empty:
        db_encoded["efficiency"] = existing_efficiency
    else:
        db_encoded["efficiency"] = pd.concat(
            [existing_efficiency, storage_efficiency],
            ignore_index=True,
        )

    encoded_storage = db_encoded["efficiency"].loc[
        db_encoded["efficiency"]["tech"] == "CO2_INJECT"
    ]
    expected_regions = set(eligible_regions)
    assert len(encoded_storage) == len(expected_regions)
    assert set(encoded_storage["region"]) == expected_regions
    assert encoded_storage["region"].is_unique
    assert encoded_storage["input_comm"].eq("co2").all()
    assert encoded_storage["output_comm"].eq("co2_stored").all()
    assert encoded_storage["efficiency"].eq(1.0).all()

    print(f"CO2_INJECT Efficiency rows added: {len(storage_efficiency):,}")


# =============================================================================
# EOS investment-cost and transport table rebuilds
# =============================================================================


def build_eos_investment_curve(
    tech: str,
    resolution: int = EOS_RESOLUTION,
    spacing: str = EOS_SPACING,
) -> pd.DataFrame:
    """Build EOS investment-cost curve rows for one technology.

    This function generates capacity segments and cumulative cost bounds for a
    single technology using the configured EOS investment cost-curve parameters. It mirrors
    the legacy ``model_rules.invest_costs`` curve-generation logic, but does
    not assign the curve to any node or edge regions. Region assignment is
    handled later by ``assign_eos_investment_curve_to_regions`` using the selected
    geospatial graph topology.

    Parameters
    ----------
    tech : str
        Technology or technology group to build EOS investment rows for.
    resolution : int, default EOS_RESOLUTION
        Number of capacity breakpoints used to define the piecewise curve.
        Must be at least 2.
    spacing : str, default EOS_SPACING
        Capacity breakpoint spacing method. Must be either ``"log"`` or
        ``"linear"``.

    Returns
    -------
    pd.DataFrame
        Topology-free EOS investment rows containing segment capacity bounds,
        cumulative cost bounds, technology name, segment index, and data ID.

    Raises
    ------
    ValueError
        If the technology has no configured EOS investment cost parameters, if resolution
        is less than 2, if curve parameters are invalid, or if spacing is not
        ``"log"`` or ``"linear"``.
    """
    if tech not in EOS_INVESTMENT_COST_PARAMETERS:
        raise ValueError(f"Missing EOS investment cost parameters for {tech}.")
    if resolution < 2:
        raise ValueError("EOS resolution must be at least 2.")

    params = EOS_INVESTMENT_COST_PARAMETERS[tech]
    a = float(params["a"])
    b = float(params["b"])
    upper_vol = float(params["upper_vol"])

    if upper_vol <= 0:
        raise ValueError(f"upper_vol must be positive for {tech}.")
    if b <= -1:
        raise ValueError(f"b must be greater than -1 for {tech}.")

    if spacing == "log":
        edges = (
            upper_vol
            * (np.logspace(0, 1, resolution) - 1.0)
            / 9.0
        )
        edges[0] = 0.0
        edges[-1] = upper_vol
    elif spacing == "linear":
        edges = np.linspace(
            0.0,
            upper_vol,
            resolution,
        )
    else:
        raise ValueError(
            "EOS spacing must be 'log' or 'linear'."
        )

    capacity_lower = edges[:-1]
    capacity_upper = edges[1:]

    def antiderivative(q: float) -> float:
        return (a / (b + 1.0)) * (q ** (b + 1.0))

    cost_lower = [antiderivative(q) for q in capacity_lower]
    cost_upper = [antiderivative(q) for q in capacity_upper]

    return pd.DataFrame(
        {
            "tech_or_group": tech,
            "segment": range(len(capacity_lower)),
            "capacity_lower": capacity_lower,
            "capacity_upper": capacity_upper,
            "cost_lower": cost_lower,
            "cost_upper": cost_upper,
        }
    )


def assign_eos_investment_curve_to_regions(
    regions: pd.Series,
    tech: str,
    distance_factor: pd.Series | None = None,
) -> pd.DataFrame:
    """Assign one EOS investment-cost curve to selected regions.

    This function cross-joins the topology-free EOS investment curve for one technology
    onto a set of node or edge region IDs. When ``distance_factor`` is provided,
    the curve's cost bounds are scaled by region-specific distance factors,
    allowing edge infrastructure costs to vary with graph-edge length.

    Parameters
    ----------
    regions : pd.Series
        Node or edge region IDs that should receive the EOS curve.
    tech : str
        Technology or technology group whose EOS investment curve should be assigned.
    distance_factor : pd.Series | None, default None
        Optional multiplicative scaling factor for ``cost_lower`` and
        ``cost_upper``. Must align positionally with ``regions``.

    Returns
    -------
    pd.DataFrame
        Region-specific EOS investment rows for the selected technology.

    Raises
    ------
    ValueError
        If a distance factor is provided but one or more assigned regions are
        missing a scaling factor.
    """
    region_frame = pd.DataFrame({"region": regions.reset_index(drop=True), "key": 1})
    curve = build_eos_investment_curve(tech).copy()
    curve["key"] = 1

    out = region_frame.merge(curve, on="key").drop(columns="key")

    if distance_factor is not None:
        factor_frame = pd.DataFrame(
            {
                "region": regions.reset_index(drop=True),
                "distance_factor": distance_factor.reset_index(drop=True),
            }
        )
        out = out.merge(factor_frame, on="region", how="left")
        if out["distance_factor"].isna().any():
            raise ValueError(f"Missing distance scaling factor for {tech} EOS rows.")
        out["cost_lower"] = out["cost_lower"] * out["distance_factor"]
        out["cost_upper"] = out["cost_upper"] * out["distance_factor"]
        out = out.drop(columns="distance_factor")

    return out[
        [
            "region",
            "tech_or_group",
            "segment",
            "capacity_lower",
            "capacity_upper",
            "cost_lower",
            "cost_upper",
        ]
    ].copy()


def canonicalize_capacity_cost_links(
    links: pd.DataFrame,
    distance_column: str,
) -> pd.DataFrame:
    """Return one canonical cost owner for each bidirectional corridor.

    Pipeline and transmission capacity is shared by both directed exchange-region
    identifiers. Investment and fixed O&M each belong to one orientation. Efficiency
    and activity-based operating costs remain directional.
    """
    required_columns = {"canoe_region", distance_column}
    missing_columns = required_columns - set(links.columns)
    if missing_columns:
        raise ValueError(
            "Capacity-cost links are missing required columns: "
            f"{sorted(missing_columns)}"
        )

    canonical = links[["canoe_region", distance_column]].copy()
    endpoints = canonical["canoe_region"].astype(str).str.split("-", expand=True)
    if endpoints.shape[1] != 2 or endpoints.isna().any(axis=None):
        raise ValueError(
            "Capacity-cost exchange regions must contain exactly two endpoints."
        )

    canonical["region"] = endpoints.apply(
        lambda row: "-".join(sorted((str(row.iloc[0]), str(row.iloc[1])))),
        axis=1,
    )
    distance_counts = canonical.groupby("region")[distance_column].nunique(dropna=False)
    inconsistent_regions = distance_counts[distance_counts != 1].index.tolist()
    if inconsistent_regions:
        raise ValueError(
            "Reverse orientations have inconsistent capacity-cost distances for "
            f"corridors: {inconsistent_regions[:10]}"
        )

    return (
        canonical[["region", distance_column]]
        .drop_duplicates(subset=["region"])
        .sort_values("region")
        .reset_index(drop=True)
    )


def build_legacy_eos_investment_curves(
    site_attributes: pd.DataFrame,
    canonical: CanonicalLinks,
    specs: TechSpecs,
) -> pd.DataFrame:
    """Build legacy-derived EOS investment rows for plants and transmission.

    Piecewise investment-cost curves are assigned to every selected graph node for
    the legacy plant technologies in ``PLANT_TECHS``. Electricity-transmission
    curves are assigned to candidate graph edges and scaled by each edge's distance
    relative to the mean pipeline-link distance.

    Pipeline technologies are intentionally excluded because their capacity
    breakpoints and CAPEX curves are supplied separately by the generalized
    hydrogen-derived pipeline cost layer.

    Parameters
    ----------
    site_attributes : pd.DataFrame
        Node-level attribute table containing the selected graph-region identifiers.
    canonical : CanonicalLinks
        Canonical topology containing pipeline-link region IDs and edge distances.
    specs : TechSpecs
        Canonical transport technology specifications used to identify electricity
        transmission technologies.

    Returns
    -------
    pd.DataFrame
        Combined legacy-derived EOS investment rows for plant and transmission
        technologies.

    Raises
    ------
    ValueError
        If the mean reference edge distance is missing or non-positive, or if a
        transmission technology lacks legacy EOS investment cost parameters.
    """

    plant_eos_rows = [
        assign_eos_investment_curve_to_regions(
            regions=site_attributes["region"],
            tech=tech,
        )
        for tech in sorted(PLANT_TECHS)
    ]
    plant_eos = pd.concat(plant_eos_rows, ignore_index=True)

    reference_distance_km = canonical.pipeline_links["distance_km"].mean()
    if pd.isna(reference_distance_km) or reference_distance_km <= 0:
        raise ValueError(
            "Cannot scale legacy EOS investment costs because the reference "
            "graph-edge distance is invalid."
        )

    print(
        "Reference distance for legacy-derived EOS investment cost scaling: "
        f"{reference_distance_km:.2f} km"
    )

    edge_frame = canonicalize_capacity_cost_links(
        canonical.pipeline_links,
        "distance_km",
    )
    distance_factor = edge_frame["distance_km"] / reference_distance_km

    edge_eos_rows: list[pd.DataFrame] = []
    for tech in (
        specs.transmission_tech_specs["tech"]
        .drop_duplicates()
        .sort_values()
    ):
        if tech not in EOS_INVESTMENT_COST_PARAMETERS:
            raise ValueError(
                "Missing legacy EOS investment cost parameters for transport "
                f"technology: {tech}"
            )

        edge_eos_rows.append(
            assign_eos_investment_curve_to_regions(
                regions=edge_frame["region"],
                tech=tech,
                distance_factor=distance_factor,
            )
        )

    edge_eos = (
        pd.concat(edge_eos_rows, ignore_index=True)
        if edge_eos_rows
        else pd.DataFrame(columns=plant_eos.columns)
    )

    legacy_eos = pd.concat([plant_eos, edge_eos], ignore_index=True)

    print(f"Legacy-derived plant EOS investment rows: {len(plant_eos):,}")
    print(f"Legacy-derived transmission EOS investment rows: {len(edge_eos):,}")

    return legacy_eos


def stack_pipeline_eos_template(
    eos_template: pd.DataFrame,
    stack_count: int,
) -> pd.DataFrame:
    """Tile a complete pipeline EOS curve end-to-end.

    Each additional copy is offset by the original curve's terminal capacity
    and cumulative cost. The result remains one continuous piecewise-linear
    cumulative cost curve, so it uses the existing TEMOA EOS formulation while
    raising the capacity ceiling by ``stack_count``.
    """

    if isinstance(stack_count, bool) or not isinstance(stack_count, int):
        raise ValueError("Pipeline EOS stack_count must be an integer.")
    if stack_count < 1:
        raise ValueError("Pipeline EOS stack_count must be at least 1.")
    if eos_template.empty:
        raise ValueError("Cannot stack an empty pipeline EOS template.")

    template = eos_template.sort_values("segment").reset_index(drop=True).copy()
    capacity_offset = float(template["capacity_upper"].iloc[-1])
    cost_offset = float(template["cost_upper_per_km"].iloc[-1])
    if capacity_offset <= 0 or cost_offset <= 0:
        raise ValueError(
            "Pipeline EOS terminal capacity and cost must be positive."
        )

    copies: list[pd.DataFrame] = []
    segment_count = len(template)
    for copy_index in range(stack_count):
        curve_copy = template.copy()
        curve_copy["segment"] = (
            curve_copy["segment"].astype(int)
            + copy_index * segment_count
        )
        curve_copy["capacity_lower"] += copy_index * capacity_offset
        curve_copy["capacity_upper"] += copy_index * capacity_offset
        curve_copy["cost_lower_per_km"] += copy_index * cost_offset
        curve_copy["cost_upper_per_km"] += copy_index * cost_offset
        copies.append(curve_copy)

    return pd.concat(copies, ignore_index=True)


def build_generalized_pipeline_eos_investment_curves(
    pipeline_links: pd.DataFrame,
    pipeline_tech_specs: pd.DataFrame,
    eos_template: pd.DataFrame,
    eos_stack_counts: dict[str, int] | None = None,
    no_row_eos_template: pd.DataFrame | None = None,
    row_cost_model: str = "none",
    row_penalty_policy: str = "retain",
    row_capex_multiplier: float = 0.7,
    row_technologies: tuple[str, ...] = ("CO2_PIPE", "GSL_PIPE", "H2_PIPE", "METOH_PIPE"),
    curves: pipeline_curves.PipelineCurves | None = None,
) -> pd.DataFrame:
    """Map the selected pipeline EOS investment curve to all links.

    The topology-free EOS investment template is replicated across one canonical
    orientation of every capacity-tied corridor and every configured pipeline
    technology. Template technology
    labels are replaced with the target pipeline technology, while per-kilometre
    lower and upper CAPEX bounds are multiplied by each edge's distance to produce
    link-specific investment-cost segments.

    The resulting table is validated against the expected Cartesian-product row
    count and checked for duplicate region, technology, and segment keys.

    Parameters
    ----------
    pipeline_links : pd.DataFrame
        Canonical pipeline-link table containing ``canoe_region`` and the
        scope-selected ``pipeline_capex_distance_km`` column.
    pipeline_tech_specs : pd.DataFrame
        Pipeline technology specifications containing the canonical ``tech``
        identifiers to which the generalized cost curve will be applied.
    eos_template : pd.DataFrame
        Validated topology-free H2 pipeline EOS investment template containing segment
        capacity bounds, per-kilometre CAPEX bounds, and provenance metadata.

    Returns
    -------
    pd.DataFrame
        Link-specific EOS investment rows for every pipeline technology, graph edge,
        and template segment.

    Raises
    ------
    ValueError
        If no pipeline links or technologies are available, the mapped row count
        differs from the expected Cartesian product, or duplicate EOS segment keys
        are produced.
    """

    edge_frame = canonicalize_capacity_cost_links(
        pipeline_links,
        "pipeline_capex_distance_km",
    )
    if edge_frame.empty:
        raise ValueError("No canonical pipeline links are available.")

    template = eos_template.sort_values("segment").reset_index(drop=True).copy()
    pipeline_techs = (
        pipeline_tech_specs["tech"]
        .drop_duplicates()
        .sort_values()
        .tolist()
    )
    if not pipeline_techs:
        raise ValueError("No pipeline technologies are available for cost mapping.")

    if eos_stack_counts is None:
        stack_counts = {tech: 1 for tech in pipeline_techs}
    else:
        missing_stack_counts = sorted(set(pipeline_techs) - set(eos_stack_counts))
        if missing_stack_counts:
            raise ValueError(
                "Missing pipeline EOS stack counts for technologies: "
                f"{missing_stack_counts}."
            )
        stack_counts = eos_stack_counts

    from geocanoe.schema.row_costs import validate_curve_pair, row_link_lookup, apply_row_curve
    if row_cost_model != "none":
        row_link_lookup(pipeline_links)  # Reject asymmetric/missing evidence even if no technology is selected.
    mapped_rows: list[pd.DataFrame] = []
    expected_rows = 0
    for tech in pipeline_techs:
        if curves is not None:
            template = curves.capex[tech]
            no_row_eos_template = curves.no_row.get(tech)
        if row_cost_model == "no_row_curve":
            validate_curve_pair(template, no_row_eos_template)
        expected_rows += len(edge_frame) * len(template) * stack_counts[tech]
        tech_template = stack_pipeline_eos_template(
            template,
            stack_counts[tech],
        )
        tech_template["tech_or_group"] = tech

        edge_work = edge_frame.copy()
        edge_work["_join_key"] = 1
        tech_template["_join_key"] = 1
        mapped = (
            edge_work.merge(tech_template, on="_join_key", how="inner")
            .drop(columns="_join_key")
        )
        if row_cost_model != "none" and tech in row_technologies:
            mapped = apply_row_curve(mapped, pipeline_links, no_row_eos_template,
                                     stack_counts[tech], row_cost_model, row_penalty_policy, row_capex_multiplier)
        mapped["cost_lower"] = (
            mapped["cost_lower_per_km"]
            * mapped["pipeline_capex_distance_km"]
        )
        mapped["cost_upper"] = (
            mapped["cost_upper_per_km"]
            * mapped["pipeline_capex_distance_km"]
        )
        mapped_rows.append(
            mapped[[
                "region", "tech_or_group", "segment", "capacity_lower",
                "capacity_upper", "cost_lower", "cost_upper",
            ]].copy()
        )

    output = pd.concat(mapped_rows, ignore_index=True)
    if len(output) != expected_rows:
        raise ValueError(
            "Generalized pipeline EOS investment mapping produced an unexpected "
            f"row count: expected {expected_rows:,}, found {len(output):,}."
        )
    if output[["region", "tech_or_group", "segment"]].duplicated().any():
        raise ValueError("Generalized pipeline EOS investment mapping produced duplicate keys.")

    print(f"Generalized pipeline EOS investment rows: {len(output):,}")
    return output


def rebuild_cost_invest_eos(
    db_encoded: dict[str, pd.DataFrame],
    site_attributes: pd.DataFrame,
    canonical: CanonicalLinks,
    specs: TechSpecs,
    h2_eos_template: pd.DataFrame,
    pipeline_eos_stack_counts: dict[str, int],
    no_row_eos_template: pd.DataFrame | None = None,
    row_cost_model: str = "none",
    row_penalty_policy: str = "retain",
    row_capex_multiplier: float = 0.7,
    row_technologies: tuple[str, ...] = ("CO2_PIPE", "GSL_PIPE", "H2_PIPE", "METOH_PIPE"),
    curves: pipeline_curves.PipelineCurves | None = None,
) -> None:
    """Rebuild the TEMOA v4 EOS investment-cost table.

    Legacy plant and electricity-transmission segments are generated from the
    existing analytical cost curves, while pipeline segments are generated from
    the generalized H2-derived EOS investment template. The two components
    are combined and translated into the EOS extension's
    ``cost_invest_eos`` contract.

    The assembled table is checked for duplicate primary keys. Edge-region entries
    must belong to the canonical pipeline topology, and truck technologies are
    explicitly prohibited from receiving EOS investment rows because their costs are
    represented outside the piecewise investment-cost formulation.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. The
        ``cost_invest_eos`` table is replaced in place.
    site_attributes : pd.DataFrame
        Node-level site table used to assign legacy plant EOS investment curves.
    canonical : CanonicalLinks
        Canonical node and edge topology used to validate encoded edge regions.
    specs : TechSpecs
        Canonical transport technology groups used to build transmission and
        pipeline segments and to exclude truck technologies.
    h2_eos_template : pd.DataFrame
        Validated topology-free H2-derived pipeline segment template.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If the assembled EOS table contains duplicate region, technology,
        and segment keys.
    AssertionError
        If an encoded edge region is outside the canonical pipeline topology or a
        truck technology receives EOS investment rows.
    """

    legacy_eos = build_legacy_eos_investment_curves(
        site_attributes=site_attributes,
        canonical=canonical,
        specs=specs,
    )
    pipeline_eos = (
        build_generalized_pipeline_eos_investment_curves(
            pipeline_links=canonical.pipeline_links,
            pipeline_tech_specs=specs.pipeline_tech_specs,
            eos_template=h2_eos_template,
            curves=curves,
            eos_stack_counts=pipeline_eos_stack_counts,
            no_row_eos_template=no_row_eos_template,
            row_cost_model=row_cost_model, row_penalty_policy=row_penalty_policy,
            row_capex_multiplier=row_capex_multiplier, row_technologies=row_technologies,

        )
        if specs.pipe_techs
        else pd.DataFrame(columns=legacy_eos.columns)
    )

    cost_invest_eos = pd.concat(
        [legacy_eos, pipeline_eos],
        ignore_index=True,
    )
    cost_invest_eos["units"] = None
    cost_invest_eos["notes"] = GENERALIZED_PIPELINE_COST_NOTE
    db_encoded["cost_invest_eos"] = cost_invest_eos[
        [
            "region",
            "tech_or_group",
            "segment",
            "capacity_lower",
            "capacity_upper",
            "cost_lower",
            "cost_upper",
            "units",
            "notes",
        ]
    ].copy()

    if db_encoded["cost_invest_eos"][
        ["region", "tech_or_group", "segment"]
    ].duplicated().any():
        raise ValueError("Encoded cost_invest_eos table contains duplicate keys.")

    eos_edge_regions = set(
        db_encoded["cost_invest_eos"].loc[
            db_encoded["cost_invest_eos"]["region"]
            .astype(str)
            .str.contains("-", regex=False),
            "region",
        ]
    )
    invalid_eos_edge_regions = sorted(
        eos_edge_regions - canonical.valid_pipeline_edge_regions
    )
    assert not invalid_eos_edge_regions, (
        "cost_invest_eos contains invalid edge regions: "
        f"{invalid_eos_edge_regions[:10]}"
    )

    truck_eos_rows = db_encoded["cost_invest_eos"].loc[
        db_encoded["cost_invest_eos"]["tech_or_group"].isin(specs.truck_techs)
    ]
    assert truck_eos_rows.empty, (
        "Truck technologies should not receive EOS investment rows."
    )

    print(f"Encoded EOS investment rows: {len(db_encoded['cost_invest_eos']):,}")


def rebuild_technology_table(
    db_encoded: dict[str, pd.DataFrame],
    technologies_raw: pd.DataFrame,
    specs: TechSpecs,
) -> None:
    """Rebuild the Technology table from raw technology definitions.

    This function replaces the encoded ``Technology`` table with the technology
    definitions loaded from ``techs.csv`` and adds the required sector, reserve,
    curtailment, retirement, flexibility, and data ID fields. It also validates
    that all truck and pipeline technologies identified from
    ``transport_techs.csv`` are present in the rebuilt technology table.

    The input database dictionary is modified in place.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable encoded database table dictionary being rebuilt for the selected
        geospatial schema.
    technologies_raw : pd.DataFrame
        Raw technology definition table loaded from ``techs.csv``.
    specs : TechSpecs
        Transport technology specifications and technology-name sets used to
        validate required transport technology coverage.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If truck or pipeline technologies are missing from ``techs.csv``.
    """
    technology = technologies_raw.copy()
    technology["sector"] = "industrial"
    technology["reserve"] = 0
    technology["curtail"] = 0
    technology["retire"] = 0
    technology["flex"] = 0
    technology["data_id"] = DATA_ID

    db_encoded["technology"] = technology.copy()

    assert specs.truck_techs.issubset(set(db_encoded["technology"]["tech"])), (
        "Truck technologies are missing from techs.csv."
    )
    assert specs.pipe_techs.issubset(set(db_encoded["technology"]["tech"])), (
        "Pipeline technologies are missing from techs.csv."
    )

    print(f"Technology rows: {len(db_encoded['technology']):,}")


def build_transport_efficiency(
    links: pd.DataFrame,
    tech_specs: pd.DataFrame,
    notes: str,
    model_period: int,
) -> pd.DataFrame:
    """Build edge-region Efficiency rows for transport technologies.

    This helper expands transport technology specifications across a set of
    canonical edge links. Each generated row assigns a transport technology to
    a CANOE edge-region ID with unit efficiency, preserving the input and output
    commodities from the technology specification table.

    Parameters
    ----------
    links : pd.DataFrame
        Canonical transport links containing a ``canoe_region`` column.
    tech_specs : pd.DataFrame
        Transport technology specifications containing ``tech``,
        ``input_comm``, and ``output_comm`` columns.
    notes : str
        Notes string assigned to each generated efficiency row.

    Returns
    -------
    pd.DataFrame
        Transport ``Efficiency`` rows for every link and technology
        combination.
    """
    rows = []
    for tech in tech_specs.itertuples(index=False):
        rows.append(
            pd.DataFrame(
                {
                    "region": links["canoe_region"],
                    "input_comm": tech.input_comm,
                    "tech": tech.tech,
                    "vintage": model_period,
                    "output_comm": tech.output_comm,
                    "efficiency": 1.0,
                    "notes": notes,
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            )
        )
    if not rows:
        return pd.DataFrame(columns=[
            "region", "input_comm", "tech", "vintage", "output_comm",
            "efficiency", "notes", "data_source", "dq_cred", "dq_geog",
            "dq_struc", "dq_tech", "dq_time", "data_id",
        ])
    return pd.concat(rows, ignore_index=True)


def build_transport_costvariable(
    links: pd.DataFrame,
    tech_specs: pd.DataFrame,
    notes: str,
    model_period: int,
) -> pd.DataFrame:
    """Build edge-region CostVariable rows for transport technologies.

    This helper expands transport technology cost specifications across a set
    of canonical edge links. For each link and technology, the variable cost is
    calculated as an intercept term plus a distance-dependent term using the
    link distance in kilometres.

    Parameters
    ----------
    links : pd.DataFrame
        Canonical transport links containing unique ``canoe_region`` values and
        positive ``distance_km`` values.
    tech_specs : pd.DataFrame
        Transport technology specifications containing ``tech``,
        ``cost_per_km``, and ``intercept_cost_per_km`` columns.
    notes : str
        Notes string assigned to each generated cost row.

    Returns
    -------
    pd.DataFrame
        Transport ``CostVariable`` rows for every link and technology
        combination.

    Raises
    ------
    ValueError
        If required technology cost columns are missing.
    AssertionError
        If link distances are missing or non-positive, edge-region IDs are not
        unique, or duplicate cost rows are generated.
    """
    assert links["distance_km"].notna().all()
    assert (links["distance_km"] > 0).all()
    assert links["canoe_region"].nunique() == len(links)

    required_cols = {"tech", "cost_per_km", "intercept_cost_per_km"}
    missing_cols = required_cols - set(tech_specs.columns)
    if missing_cols:
        raise ValueError(f"tech_specs is missing required columns: {sorted(missing_cols)}")

    normalized_specs = tech_specs.copy()

    for column in ["cost_per_km", "intercept_cost_per_km"]:
        normalized_specs[column] = pd.to_numeric(
            normalized_specs[column],
            errors="coerce",
        )

        numeric_values = normalized_specs[column].to_numpy(dtype=float)

        if not np.isfinite(numeric_values).all():
            raise ValueError(
                f"tech_specs column {column!r} contains invalid values."
            )

    technologies = (
        normalized_specs["tech"]
        .astype(str)
        .to_numpy(dtype=str)
    )
    costs_per_km = (
        normalized_specs["cost_per_km"]
        .to_numpy(dtype=float)
    )
    intercepts = (
        normalized_specs["intercept_cost_per_km"]
        .to_numpy(dtype=float)
    )

    link_regions = (
        links["canoe_region"]
        .astype(str)
        .to_numpy(dtype=str)
    )
    link_distances = pd.to_numeric(
        links["distance_km"],
        errors="coerce",
    ).to_numpy(dtype=float)

    if not np.isfinite(link_distances).all():
        raise ValueError(
            "Transport links contain invalid distance values."
        )

    if (link_distances <= 0).any():
        raise ValueError(
            "Transport link distances must be positive."
        )

    rows: list[pd.DataFrame] = []

    for technology, cost_per_km, intercept_cost_per_km in zip(
        technologies,
        costs_per_km,
        intercepts,
        strict=True,
    ):
        rows.append(
            pd.DataFrame(
                {
                    "region": link_regions,
                    "period": model_period,
                    "tech": technology,
                    "vintage": model_period,
                    "cost": (
                        intercept_cost_per_km
                        + cost_per_km * link_distances
                    ),
                    "units": "M$/unit",
                    "notes": notes,
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            )
        )

    if not rows:
        return pd.DataFrame(columns=[
            "region", "period", "tech", "vintage", "cost", "units",
            "notes", "data_source", "dq_cred", "dq_geog", "dq_struc",
            "dq_tech", "dq_time", "data_id",
        ])
    out = pd.concat(rows, ignore_index=True)
    assert out[["region", "period", "tech", "vintage", "data_id"]].duplicated().sum() == 0
    return out


def rebuild_transport_efficiency(
    db_encoded: dict[str, pd.DataFrame],
    canonical: CanonicalLinks,
    specs: TechSpecs,
    road_layer: str,
    connection_method: str,
    model_period: int,
) -> None:
    """Rebuild transport-process rows in the Efficiency table.

    Pipeline and electricity-transmission processes are generated across the
    full canonical graph-edge topology, while truck processes are generated only
    across edges retained by the selected road layer and connectivity method.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames.
    canonical : CanonicalLinks
        Canonical pipeline and road-link topology.
    specs : TechSpecs
        Pipeline, truck, and transmission technology specifications.
    road_layer : str
        Processed road-network layer used to construct truck links, such as
        ``"backbone"``, ``"primary_freight"``, or ``"freight_access"``.
    connection_method : str
        Road-connectivity method used to construct truck links, such as
        ``"weak"`` or ``"strong"``.

    Returns
    -------
    None
    """

    pipeline_efficiency = build_transport_efficiency(
        canonical.pipeline_links,
        specs.pipeline_tech_specs,
        "Candidate pipeline transport link on canonical graph edge",
        model_period,
    )
    truck_efficiency = build_transport_efficiency(
        canonical.road_links,
        specs.truck_tech_specs,
        (
            f"Existing {road_layer} road network with "
            f"{connection_method} connectivity"
        ),
        model_period,
    )
    transmission_efficiency = build_transport_efficiency(
        canonical.pipeline_links,
        specs.transmission_tech_specs,
        "Candidate electricity transmission link on canonical graph edge",
        model_period,
    )

    db_encoded["efficiency"] = db_encoded["efficiency"].loc[
        ~db_encoded["efficiency"]["tech"].isin(specs.transport_techs)
    ].copy()

    db_encoded["efficiency"] = pd.concat(
        [
            db_encoded["efficiency"],
            pipeline_efficiency,
            truck_efficiency,
            transmission_efficiency,
        ],
        ignore_index=True,
    )

    assert set(pipeline_efficiency["region"]) == (
        canonical.valid_pipeline_edge_regions if specs.pipe_techs else set()
    )
    assert set(truck_efficiency["region"]) == (
        canonical.valid_road_edge_regions if specs.truck_techs else set()
    )
    assert set(transmission_efficiency["region"]) == (
        canonical.valid_pipeline_edge_regions if specs.trans_techs else set()
    )

    print(f"Pipeline Efficiency rows: {len(pipeline_efficiency):,}")
    print(f"Truck Efficiency rows: {len(truck_efficiency):,}")
    print(f"Transmission Efficiency rows: {len(transmission_efficiency):,}")


def rebuild_legacy_transport_costvariable(
    db_encoded: dict[str, pd.DataFrame],
    canonical: CanonicalLinks,
    specs: TechSpecs,
    connection_method: str,
    model_period: int,
) -> None:
    """Rebuild legacy variable-cost rows for truck and transmission links.

    Truck variable costs are reconstructed across the road-connected edge set using
    the selected connectivity method, while electricity-transmission variable costs
    are reconstructed across the full canonical graph-edge topology. Both cost
    components are derived from ``transport_techs.csv`` and scaled by their
    corresponding link distances.

    Existing edge-region rows are removed from the encoded ``CostVariable`` table
    before the rebuilt truck and transmission rows are appended. Pipeline variable
    costs are intentionally excluded because they are supplied separately by the
    generalized H2-derived OPEX layer.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. Existing
        edge-region rows in ``CostVariable`` are replaced in place.
    canonical : CanonicalLinks
        Canonical pipeline and road-link topology, including valid encoded
        edge-region sets.
    specs : TechSpecs
        Canonical truck and electricity-transmission technology specifications.
    connection_method : str
        Road-connectivity method used to construct the truck-link cost rows, such
        as ``"weak"`` or ``"strong"``. The value is included in provenance notes.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If the rebuilt truck or transmission rows do not cover exactly their
        expected canonical edge-region sets.
    """

    truck_costvariable = build_transport_costvariable(
        canonical.road_links,
        specs.truck_tech_specs,
        (
            "Truck transport cost rebuilt from transport_techs.csv and "
            f"selected {connection_method} road-connected graph distance"
        ),
        model_period,
    )
    transmission_costvariable = build_transport_costvariable(
        canonical.pipeline_links,
        specs.transmission_tech_specs,
        (
            "Electricity transmission cost rebuilt from "
            "transport_techs.csv and selected graph-edge distance"
        ),
        model_period,
    )

    non_edge_costvariable = db_encoded["cost_variable"].loc[
        ~db_encoded["cost_variable"]["region"]
        .astype(str)
        .str.contains("-", regex=False)
    ].copy()

    db_encoded["cost_variable"] = pd.concat(
        [non_edge_costvariable, truck_costvariable, transmission_costvariable],
        ignore_index=True,
    )

    assert set(truck_costvariable["region"]) == (
        canonical.valid_road_edge_regions if specs.truck_techs else set()
    )
    assert set(transmission_costvariable["region"]) == (
        canonical.valid_pipeline_edge_regions if specs.trans_techs else set()
    )

    print(f"Truck CostVariable rows: {len(truck_costvariable):,}")
    print(f"Transmission CostVariable rows: {len(transmission_costvariable):,}")


def build_generalized_pipeline_opex_rows(
    pipeline_links: pd.DataFrame,
    pipeline_tech_specs: pd.DataFrame,
    opex_coefficients: pd.DataFrame,
    model_period: int,
    impedance_scope: str = "none",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build generalized fixed- and variable-OPEX rows for pipeline links.

    The validated H2-derived OPEX slopes are applied to every configured pipeline
    technology and canonical pipeline edge. Per-kilometre fixed and variable cost
    coefficients use their scope-selected cost distances to produce link-specific
    ``CostFixed`` and ``CostVariable`` values.

    Regression intercepts are retained in the source metadata and recorded in the
    row notes, but are not encoded because TEMOA multiplies ``CostFixed`` by
    installed capacity and ``CostVariable`` by process activity.

    Parameters
    ----------
    pipeline_links : pd.DataFrame
        Canonical pipeline-link table containing ``canoe_region`` identifiers and
        positive fixed- and variable-OPEX distance columns.
    pipeline_tech_specs : pd.DataFrame
        Pipeline technology specifications containing the canonical ``tech``
        identifiers to which the generalized OPEX coefficients are applied.
    opex_coefficients : pd.DataFrame
        Validated H2 pipeline OPEX coefficient table containing one
        ``fixed_opex`` row and one ``variable_opex`` row.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame]
        Link-specific ``CostFixed`` and ``CostVariable`` rows, respectively, for
        every pipeline technology and canonical graph edge.

    Raises
    ------
    ValueError
        If any pipeline-link distance is missing, non-numeric, or non-positive.
    """

    fixed_row = opex_coefficients.loc[
        opex_coefficients["cost_type"] == "fixed_opex"
    ].iloc[0]
    variable_row = opex_coefficients.loc[
        opex_coefficients["cost_type"] == "variable_opex"
    ].iloc[0]

    fixed_coefficient = float(fixed_row["coefficient_per_km"])
    variable_coefficient = float(variable_row["coefficient_per_km"])
    fixed_intercept = float(fixed_row["intercept_cost"])
    variable_intercept = float(variable_row["intercept_cost"])

    edge_regions = pipeline_links["canoe_region"].reset_index(drop=True)
    fixed_links = canonicalize_capacity_cost_links(pipeline_links, "pipeline_fixed_opex_distance_km")
    fixed_distances = pd.to_numeric(fixed_links["pipeline_fixed_opex_distance_km"], errors="coerce")
    variable_distances = pd.to_numeric(
        pipeline_links["pipeline_variable_opex_distance_km"], errors="coerce"
    ).reset_index(drop=True)
    if (
        fixed_distances.isna().any()
        or (fixed_distances <= 0).any()
        or variable_distances.isna().any()
        or (variable_distances <= 0).any()
    ):
        raise ValueError("Cannot build pipeline OPEX rows from invalid distances.")

    fixed_rows: list[pd.DataFrame] = []
    variable_rows: list[pd.DataFrame] = []
    for tech in (
        pipeline_tech_specs["tech"].drop_duplicates().sort_values()
    ):
        fixed_rows.append(pd.DataFrame({
            "region": fixed_links["region"],
            "period": model_period,
            "tech": tech,
            "vintage": model_period,
            "cost": fixed_coefficient * fixed_distances,
            "units": "CAD2020/(t capacity/year)",
            "notes": (
                f"{GENERALIZED_PIPELINE_COST_NOTE} Applied to {tech}. "
                f"The regression intercept ({fixed_intercept:.12g}) is "
                "retained in the source layer but omitted because TEMOA "
                "CostFixed is multiplied by capacity. "
                f"Pipeline impedance scope: {impedance_scope}."
            ),
            "data_source": fixed_row.get("data_source", None),
            "dq_cred": fixed_row.get("dq_cred", None),
            "dq_geog": fixed_row.get("dq_geog", None),
            "dq_struc": fixed_row.get("dq_struc", None),
            "dq_tech": fixed_row.get("dq_tech", None),
            "dq_time": fixed_row.get("dq_time", None),
            "data_id": DATA_ID,
        }))
        variable_rows.append(pd.DataFrame({
            "region": edge_regions,
            "period": model_period,
            "tech": tech,
            "vintage": model_period,
            "cost": variable_coefficient * variable_distances,
            "units": "CAD2020/t",
            "notes": (
                f"{GENERALIZED_PIPELINE_COST_NOTE} Applied to {tech}. "
                f"The regression intercept ({variable_intercept:.12g}) is "
                "retained in the source layer but omitted because TEMOA "
                "CostVariable is multiplied by activity. "
                f"Pipeline impedance scope: {impedance_scope}."
            ),
            "data_source": variable_row.get("data_source", None),
            "dq_cred": variable_row.get("dq_cred", None),
            "dq_geog": variable_row.get("dq_geog", None),
            "dq_struc": variable_row.get("dq_struc", None),
            "dq_tech": variable_row.get("dq_tech", None),
            "dq_time": variable_row.get("dq_time", None),
            "data_id": DATA_ID,
        }))

    return (
        pd.concat(fixed_rows, ignore_index=True),
        pd.concat(variable_rows, ignore_index=True),
    )


def rebuild_generalized_pipeline_opex(
    db_encoded: dict[str, pd.DataFrame],
    pipeline_links: pd.DataFrame,
    pipeline_tech_specs: pd.DataFrame,
    opex_coefficients: pd.DataFrame,
    model_period: int,
    impedance_scope: str = "none",
) -> None:
    """Replace pipeline fixed and variable OPEX with generalized H2-derived rows.

    Link-specific pipeline ``CostFixed`` and ``CostVariable`` records are generated
    for every canonical pipeline edge and configured pipeline technology using the
    processed H2-derived OPEX coefficients. Existing rows belonging to those
    pipeline technologies are removed from both encoded cost tables before the
    generalized replacements are appended.

    Non-pipeline fixed- and variable-cost rows are preserved unchanged.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. Pipeline
        rows in ``CostFixed`` and ``CostVariable`` are replaced in place.
    pipeline_links : pd.DataFrame
        Canonical pipeline-link table containing encoded edge-region identifiers
        and link distances.
    pipeline_tech_specs : pd.DataFrame
        Pipeline technology specifications containing the technology identifiers
        whose OPEX rows must be replaced.
    opex_coefficients : pd.DataFrame
        Validated topology-free H2 pipeline fixed- and variable-OPEX coefficients.

    Returns
    -------
    None
    """

    pipeline_costfixed, pipeline_costvariable = (
        build_generalized_pipeline_opex_rows(
            pipeline_links=pipeline_links,
            pipeline_tech_specs=pipeline_tech_specs,
            opex_coefficients=opex_coefficients,
            model_period=model_period,
            impedance_scope=impedance_scope,
        )
    )
    pipeline_techs = set(pipeline_tech_specs["tech"].astype(str))

    db_encoded["cost_fixed"] = db_encoded["cost_fixed"].loc[
        ~db_encoded["cost_fixed"]["tech"].isin(pipeline_techs)
    ].copy()
    db_encoded["cost_fixed"] = pd.concat(
        [db_encoded["cost_fixed"], pipeline_costfixed], ignore_index=True
    )

    db_encoded["cost_variable"] = db_encoded["cost_variable"].loc[
        ~db_encoded["cost_variable"]["tech"].isin(pipeline_techs)
    ].copy()
    db_encoded["cost_variable"] = pd.concat(
        [db_encoded["cost_variable"], pipeline_costvariable], ignore_index=True
    )

    print(f"Generalized pipeline CostFixed rows: {len(pipeline_costfixed):,}")
    print(f"Generalized pipeline CostVariable rows: {len(pipeline_costvariable):,}")


def rebuild_truck_costinvest(
    db_encoded: dict[str, pd.DataFrame],
    canonical: CanonicalLinks,
    specs: TechSpecs,
    model_period: int,
) -> None:
    """Rebuild zero-investment CostInvest rows for truck transport links.

    Each configured truck technology is assigned to every canonical road-connected
    edge with an investment cost of zero. This represents the assumption that truck
    transport uses existing road infrastructure and therefore does not require road
    construction investment within the model.

    Existing ``CostInvest`` rows for truck technologies are removed before the new
    road-link rows are appended. The rebuilt rows are checked to confirm that they
    cover exactly the canonical road-edge region set.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. Existing
        truck rows in ``CostInvest`` are replaced in place.
    canonical : CanonicalLinks
        Canonical topology containing road-connected links and their valid encoded
        edge-region identifiers.
    specs : TechSpecs
        Canonical transport technology specifications containing the configured
        truck technologies.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If the rebuilt truck investment rows do not cover exactly the canonical
        road-edge region set.
    """

    truck_costinvest_rows = []
    for truck in specs.truck_tech_specs.itertuples(index=False):
        truck_costinvest_rows.append(
            pd.DataFrame(
                {
                    "region": canonical.road_links["canoe_region"],
                    "tech": truck.tech,
                    "vintage": model_period,
                    "cost": 0.0,
                    "units": "M$/unit",
                    "notes": (
                        "Existing road transport link; no road construction "
                        "investment encoded"
                    ),
                    "data_source": None,
                    "dq_cred": None,
                    "dq_geog": None,
                    "dq_struc": None,
                    "dq_tech": None,
                    "dq_time": None,
                    "data_id": DATA_ID,
                }
            )
        )

    truck_costinvest = pd.concat(
        truck_costinvest_rows,
        ignore_index=True,
    )

    db_encoded["cost_invest"] = db_encoded["cost_invest"].loc[
        ~db_encoded["cost_invest"]["tech"].isin(specs.truck_techs)
    ].copy()
    db_encoded["cost_invest"] = pd.concat(
        [db_encoded["cost_invest"], truck_costinvest],
        ignore_index=True,
    )

    assert set(truck_costinvest["region"]) == (
        canonical.valid_road_edge_regions
    )

    print(f"Truck CostInvest rows: {len(truck_costinvest):,}")


def remove_pipeline_ordinary_costinvest(
    db_encoded: dict[str, pd.DataFrame],
    pipeline_techs: set[str],
) -> None:
    """Remove ordinary pipeline investment-cost rows from the encoded schema.

    In the current generalized pipeline build, the modeled capital-cost component
    is represented through the piecewise ``cost_invest_eos`` formulation.
    Conventional ``cost_invest`` rows inherited for those technologies are removed to
    prevent duplicate accounting of that same component. This is a build-specific
    choice, not a general restriction against using both tables for distinct costs.

    All non-pipeline investment-cost rows are preserved unchanged.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable mapping of CANOE/TEMOA table names to encoded DataFrames. Pipeline
        rows are removed from the ``cost_invest`` table in place.
    pipeline_techs : set[str]
        Canonical pipeline technology identifiers whose ordinary investment-cost
        rows must be removed.

    Returns
    -------
    None
    """

    removed_rows = int(
        db_encoded["cost_invest"]["tech"].isin(pipeline_techs).sum()
    )
    db_encoded["cost_invest"] = db_encoded["cost_invest"].loc[
        ~db_encoded["cost_invest"]["tech"].isin(pipeline_techs)
    ].copy()
    print(f"Removed ordinary pipeline CostInvest rows: {removed_rows:,}")


def rebuild_static_supporting_tables(
    db_encoded: dict[str, pd.DataFrame],
    commodities_raw: pd.DataFrame,
    model_start_year: int,
    model_end_year: int,
    global_discount_rate: float,
    default_loan_rate: float,
    *,
    emissions_policy: str = "none",
) -> None:
    """Rebuild small supporting tables independent of graph topology.

    This function resets non-topological schema-support tables that are required
    by the encoded CANOE/TEMOA database but are not generated from the selected
    geospatial graph. Commodities are copied from the raw commodity input table,
    while technology types, time periods, sector labels, and dataset metadata
    are rebuilt using fixed geospatial workflow defaults.

    The input database dictionary is modified in place.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable encoded database table dictionary being rebuilt for the selected
        geospatial schema.
    commodities_raw : pd.DataFrame
        Raw commodity definition table to assign to the encoded ``Commodity``
        table.

    Returns
    -------
    None
    """
    required_columns = {"name", "flag", "units"}
    if not required_columns.issubset(commodities_raw.columns):
        raise ValueError("Commodity registry requires name, flag and units columns.")
    if commodities_raw["units"].isna().any() or commodities_raw["units"].astype(str).str.strip().eq("").any():
        raise ValueError("Commodity registry requires nonempty physical units for every commodity.")
    if (
        commodities_raw["name"].isna().any()
        or commodities_raw["name"].astype(str).str.strip().eq("").any()
        or commodities_raw["name"].duplicated().any()
    ):
        raise ValueError("Commodity registry names must be nonempty and unique.")
    if not commodities_raw["flag"].isin({"a", "wa", "p", "wp", "w", "s", "d", "e"}).all():
        raise ValueError("Commodity registry contains an unsupported Temoa flag.")
    selected = commodities_raw
    if "policy" in selected.columns:
        if not selected["policy"].isin({"all", "emissions_price"}).all():
            raise ValueError("Commodity registry policy must be all or emissions_price.")
        selected = selected.loc[selected["policy"].isin({"all", emissions_policy})]
        selected = selected.drop(columns="policy")
    db_encoded["commodity"] = selected.copy()
    db_encoded["technology_type"] = pd.DataFrame(
        {
            "label": ["p", "t"],
            "description": ["production", "transport"],
        }
    )
    db_encoded["time_period"] = pd.DataFrame(
        {
            "sequence": [1, 2],
            "period": [model_start_year, model_end_year],
            "flag": ["f", "f"],
        }
    )
    db_encoded["time_season"] = pd.DataFrame(
        {
            "sequence": [1],
            "season": ["S"],
            "segment_fraction": [1.0],
            "notes": ["Single representative annual season"],
        }
    )
    db_encoded["time_of_day"] = pd.DataFrame(
        {
            "sequence": [1],
            "tod": ["D"],
            "hours": [24.0],
            "notes": ["Single representative daily time slice"],
        }
    )
    model_finance = pd.DataFrame(
        {
            "element": ["global_discount_rate", "default_loan_rate"],
            "value": [global_discount_rate, default_loan_rate],
            "notes": [
                "Social discount rate from registry/model.toml",
                "Default loan rate from registry/model.toml",
            ],
        }
    )
    db_encoded["metadata_real"] = pd.concat(
        [
            db_encoded["metadata_real"].loc[
                ~db_encoded["metadata_real"]["element"].isin(
                    model_finance["element"]
                )
            ],
            model_finance,
        ],
        ignore_index=True,
    )
    db_encoded["sector_label"] = pd.DataFrame(
        {
            "sector": ["industrial"],
            "notes": ["industrial sector"],
        }
    )
    print("Static supporting tables rebuilt.")


# =============================================================================
# Final validation and export
# =============================================================================

def validate_encoded_region_coverage(
    db_encoded: dict[str, pd.DataFrame],
    canonical: CanonicalLinks,
    specs: TechSpecs,
) -> None:
    """Validate region coverage in rebuilt topology-dependent tables.

    This function checks that region references in rebuilt model tables are
    consistent with the selected geospatial topology. For each topology-dependent
    table, region IDs are split into node regions and edge regions using the
    edge-region naming convention. Node regions must belong to the canonical
    node set, while edge regions must belong to either the valid pipeline-edge
    set or the valid road-edge set.

    The function also validates transport-specific coverage assumptions:
    pipeline technologies must have one canonical ``cost_invest_eos`` orientation
    for every bidirectional corridor covered by ``efficiency``, while truck
    technologies must not receive EOS investment rows.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Encoded database table dictionary after geospatial table rebuilding.
    canonical : CanonicalLinks
        Canonical node and edge topology containing valid node, pipeline-edge,
        and road-edge region sets.
    specs : TechSpecs
        Transport technology specifications and technology-name sets used to
        identify pipeline and truck technologies.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If any checked table contains invalid node or edge regions, if pipeline
        EOS investment coverage differs from pipeline efficiency coverage, or
        if truck technologies have EOS investment rows.
    """
    for table_name in ["efficiency", "cost_variable", "cost_fixed", "cost_invest", "cost_invest_eos"]:
        table = db_encoded[table_name].copy()
        if "region" not in table.columns:
            continue

        region_values = table["region"].dropna().astype(str)
        node_values = region_values[~region_values.str.contains("-", regex=False)]
        edge_values = region_values[region_values.str.contains("-", regex=False)]

        invalid_node_regions = sorted(set(node_values) - canonical.valid_node_regions)
        valid_edge_regions = canonical.valid_pipeline_edge_regions | canonical.valid_road_edge_regions
        invalid_edge_regions = sorted(set(edge_values) - valid_edge_regions)

        print(
            f"{table_name}: {node_values.nunique():,} node regions, "
            f"{edge_values.nunique():,} edge regions, "
            f"{len(invalid_node_regions):,} invalid nodes, "
            f"{len(invalid_edge_regions):,} invalid edges"
        )

        assert not invalid_node_regions, (
            f"{table_name} has invalid node regions: {invalid_node_regions[:10]}"
        )
        assert not invalid_edge_regions, (
            f"{table_name} has invalid edge regions: {invalid_edge_regions[:10]}"
        )

    pipeline_eos_regions = set(
        db_encoded["cost_invest_eos"].loc[
            db_encoded["cost_invest_eos"]["tech_or_group"].isin(specs.pipe_techs),
            "region",
        ].astype(str)
    )
    pipeline_eff_regions = set(
        db_encoded["efficiency"].loc[
            db_encoded["efficiency"]["tech"].isin(specs.pipe_techs),
            "region",
        ].astype(str)
    )
    expected_pipeline_eos_regions = (
        set(
            canonicalize_capacity_cost_links(
                canonical.pipeline_links,
                "pipeline_capex_distance_km",
            )["region"]
        )
        if specs.pipe_techs
        else set()
    )
    pipeline_invest = db_encoded["cost_invest"]
    investment_regions = pipeline_eos_regions | set(
        pipeline_invest.loc[pipeline_invest["tech"].isin(specs.pipe_techs), "region"]
    )
    assert investment_regions == expected_pipeline_eos_regions, (
        "Pipeline cost_invest_eos region coverage does not match the canonical "
        "capacity-corridor coverage."
    )
    assert investment_regions <= pipeline_eff_regions

    truck_eos_regions = set(
        db_encoded["cost_invest_eos"].loc[
            db_encoded["cost_invest_eos"]["tech_or_group"].isin(specs.truck_techs),
            "region",
        ].astype(str)
    )
    assert not truck_eos_regions, (
        "Truck technologies should have no EOS investment rows."
    )

    print("Transport region coverage validated.")


def validate_generalized_pipeline_cost_layer(
    db_encoded: dict[str, pd.DataFrame],
    canonical: CanonicalLinks,
    specs: TechSpecs,
    h2_eos_template: pd.DataFrame,
    h2_opex_coefficients: pd.DataFrame,
    pipeline_eos_stack_counts: dict[str, int],
    no_row_eos_template: pd.DataFrame | None = None,
    row_cost_model: str = "none",
    row_penalty_policy: str = "retain",
    row_capex_multiplier: float = 0.7,
    row_technologies: tuple[str, ...] = ("CO2_PIPE", "GSL_PIPE", "H2_PIPE", "METOH_PIPE"),
    curves: pipeline_curves.PipelineCurves | None = None,
    model_period: int | None = None,
) -> None:
    """Validate generalized pipeline topology, CAPEX, and OPEX encoding.

    For every configured pipeline technology, this function verifies that the
    encoded ``efficiency`` and ``cost_variable`` rows cover both
    directions of the pipeline-edge set, while fixed and investment costs cover one
    canonical orientation per capacity-tied corridor with the expected number of
    records. Each cost component uses either ordinary rates or EOS segments.
    Linear investment requires an explicit capacity limit. Variable costs
    remain directional and proportional to activity.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mapping of rebuilt CANOE/TEMOA table names to encoded DataFrames.
    canonical : CanonicalLinks
        Canonical pipeline topology containing valid edge-region identifiers and
        graph-edge distances.
    specs : TechSpecs
        Canonical transport technology specifications containing the pipeline
        technology set.
    h2_eos_template : pd.DataFrame
        Validated topology-free H2-derived pipeline EOS investment template.
    h2_opex_coefficients : pd.DataFrame
        Validated H2-derived fixed- and variable-OPEX coefficient table.
    pipeline_eos_stack_counts : dict[str, int]
        Validated number of complete EOS curves assigned to each pipeline
        technology.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If any pipeline technology has incomplete or unexpected topology coverage,
        incorrect row counts, ordinary investment-cost rows, incorrectly
        distance-scaled OPEX values, or EOS investment-cost bounds inconsistent with
        the source template.
    """

    expected_regions = canonical.valid_pipeline_edge_regions
    canonical_capex_links = canonicalize_capacity_cost_links(
        canonical.pipeline_links,
        "pipeline_capex_distance_km",
    )
    expected_eos_regions = set(canonical_capex_links["region"])
    expected_edges = len(canonical.pipeline_links)
    expected_corridors = len(canonical_capex_links)
    capex_distance_lookup = (
        canonical_capex_links[["region", "pipeline_capex_distance_km"]]
        .set_index("region")["pipeline_capex_distance_km"]
    )
    fixed_opex_distance_lookup = (
        canonical.pipeline_links[
            ["canoe_region", "pipeline_fixed_opex_distance_km"]
        ]
        .rename(columns={"canoe_region": "region"})
        .set_index("region")["pipeline_fixed_opex_distance_km"]
    )
    variable_opex_distance_lookup = (
        canonical.pipeline_links[
            ["canoe_region", "pipeline_variable_opex_distance_km"]
        ]
        .rename(columns={"canoe_region": "region"})
        .set_index("region")["pipeline_variable_opex_distance_km"]
    )
    fixed_coefficient = float(
        h2_opex_coefficients.loc[
            h2_opex_coefficients["cost_type"] == "fixed_opex",
            "coefficient_per_km",
        ].iloc[0]
    )
    variable_coefficient = float(
        h2_opex_coefficients.loc[
            h2_opex_coefficients["cost_type"] == "variable_opex",
            "coefficient_per_km",
        ].iloc[0]
    )
    for tech in sorted(specs.pipe_techs):
        if curves is not None:
            h2_eos_template = curves.capex[tech]
            no_row_eos_template = curves.no_row.get(tech)
        stacked_template = stack_pipeline_eos_template(
            h2_eos_template,
            pipeline_eos_stack_counts[tech],
        )
        expected_segments = len(stacked_template)
        template_lookup = stacked_template.set_index("segment")[[
            "capacity_lower",
            "capacity_upper",
            "cost_lower_per_km",
            "cost_upper_per_km",
        ]]
        efficiency = db_encoded["efficiency"].loc[
            db_encoded["efficiency"]["tech"] == tech
        ].copy()
        eos_rows = db_encoded["cost_invest_eos"].loc[
            db_encoded["cost_invest_eos"]["tech_or_group"] == tech
        ].copy()
        fixed = db_encoded["cost_fixed"].loc[
            db_encoded["cost_fixed"]["tech"] == tech
        ].copy()
        variable = db_encoded["cost_variable"].loc[
            db_encoded["cost_variable"]["tech"] == tech
        ].copy()
        invest = db_encoded["cost_invest"].loc[
            db_encoded["cost_invest"]["tech"] == tech
        ].copy()

        assert set(efficiency["region"]) == expected_regions
        assert set(variable["region"]) == expected_regions
        assert len(efficiency) == expected_edges
        assert len(variable) == expected_edges
        fixed_eos = db_encoded.get("cost_fixed_eos", pd.DataFrame(columns=["tech_or_group"]))
        fixed_eos = fixed_eos.loc[fixed_eos["tech_or_group"] == tech]
        if curves and tech == "H2_PIPE" and curves.h2_fixed is not None:
            assert fixed.empty
            expected = pipeline_curves.fixed_rows(
                canonical.pipeline_links, curves.h2_fixed, pipeline_eos_stack_counts[tech], model_period
            )
            keys = ["region", "period", "segment"]
            pd.testing.assert_frame_equal(
                fixed_eos.set_index(keys).sort_index(), expected.set_index(keys).sort_index(),
                check_dtype=False, check_like=True,
            )
        else:
            assert fixed_eos.empty
            assert set(fixed["region"]) == expected_eos_regions and len(fixed) == expected_corridors
            fixed_distances = fixed["region"].map(fixed_opex_distance_lookup)
            rate = curves.h2_linear_rate if curves and tech == "H2_PIPE" else fixed_coefficient
            assert np.allclose(fixed["cost"] / fixed_distances, rate)
        if curves and curves.linear_capex:
            assert eos_rows.empty
            assert len(invest) == expected_corridors and set(invest.region) == expected_eos_regions
            limits = db_encoded["limit_capacity"]
            limits = limits.loc[limits.tech_or_group == tech]
            assert len(limits) == expected_corridors and set(limits.region) == expected_eos_regions
            assert limits.operator.eq("le").all() and limits.period.eq(model_period).all()
            assert np.allclose(limits.capacity, stacked_template.capacity_upper.iloc[-1])
            # Compare each ordinary rate against the first interval after ROW and distance mapping.
            eos_rows = invest.assign(segment=0, capacity_lower=0., cost_lower=0.,
                capacity_upper=template_lookup.capacity_upper.iloc[0],
                cost_upper=invest.cost * template_lookup.capacity_upper.iloc[0])
        else:
            assert invest.empty
            assert set(eos_rows["region"]) == expected_eos_regions
            assert len(eos_rows) == expected_corridors * expected_segments
        variable_distances = variable["region"].map(variable_opex_distance_lookup)
        assert np.allclose(
            variable["cost"].to_numpy(dtype=float)
            / variable_distances.to_numpy(dtype=float),
            variable_coefficient,
        )

        eos_distances = eos_rows["region"].map(capex_distance_lookup)
        expected_capacity_lower = eos_rows["segment"].map(
            template_lookup["capacity_lower"]
        ).to_numpy(dtype=float)
        expected_capacity_upper = eos_rows["segment"].map(
            template_lookup["capacity_upper"]
        ).to_numpy(dtype=float)
        expected_lower = (
            eos_rows["segment"].map(template_lookup["cost_lower_per_km"])
            .to_numpy(dtype=float)
            * eos_distances.to_numpy(dtype=float)
        )
        expected_upper = (
            eos_rows["segment"].map(template_lookup["cost_upper_per_km"])
            .to_numpy(dtype=float)
            * eos_distances.to_numpy(dtype=float)
        )
        if row_cost_model != "none" and tech in row_technologies:
            from geocanoe.schema.row_costs import row_link_lookup, validate_curve_pair
            lookup = row_link_lookup(canonical.pipeline_links)
            selected = eos_rows.region.map(lookup.has_ng_row_connection).to_numpy(dtype=bool)
            distances = eos_distances.to_numpy(dtype=float).copy()
            if row_penalty_policy == "override":
                distances[selected] = eos_rows.region.map(lookup.distance_km).to_numpy(dtype=float)[selected]
            chosen = template_lookup
            factor = 1.0
            if row_cost_model == "no_row_curve":
                validate_curve_pair(h2_eos_template, no_row_eos_template)
                chosen = stack_pipeline_eos_template(no_row_eos_template, pipeline_eos_stack_counts[tech]).set_index("segment")
            elif row_cost_model == "multiplier":
                factor = row_capex_multiplier
            expected_lower[selected] = eos_rows.segment.map(chosen.cost_lower_per_km).to_numpy(dtype=float)[selected] * distances[selected] * factor
            expected_upper[selected] = eos_rows.segment.map(chosen.cost_upper_per_km).to_numpy(dtype=float)[selected] * distances[selected] * factor
        assert np.allclose(
            eos_rows["capacity_lower"].to_numpy(dtype=float),
            expected_capacity_lower,
        )
        assert np.allclose(
            eos_rows["capacity_upper"].to_numpy(dtype=float),
            expected_capacity_upper,
        )
        assert np.allclose(eos_rows["cost_lower"].to_numpy(dtype=float), expected_lower)
        assert np.allclose(eos_rows["cost_upper"].to_numpy(dtype=float), expected_upper)

    print(
        "Generalized H2-derived pipeline cost-and-capacity mapping validated "
        f"for {len(specs.pipe_techs)} pipeline technologies."
    )


def clear_output_tables(db_encoded: dict[str, pd.DataFrame]) -> None:
    """Clear solver output tables while preserving their schemas.

    This function finds all encoded database tables whose names begin with
    ``"Output"`` and replaces each one with an empty DataFrame containing the
    same columns. This prevents stale solver results from being carried into a
    newly exported geospatial input database.

    The input database dictionary is modified in place.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Mutable encoded database table dictionary containing input and output
        tables.

    Returns
    -------
    None
    """
    output_tables = [name for name in db_encoded if name.startswith("output_")]
    for table_name in output_tables:
        db_encoded[table_name] = db_encoded[table_name].iloc[0:0].copy()
    print(f"Cleared solver output tables: {len(output_tables):,}")


LEGACY_PROVENANCE_COLUMNS = {
    "data_source",
    "dq_cred",
    "dq_geog",
    "dq_struc",
    "dq_tech",
    "dq_time",
    "data_id",
}


def conform_tables_to_temoa_v4(
    db_encoded: dict[str, pd.DataFrame],
) -> dict[str, pd.DataFrame]:
    """Align encoded DataFrames exactly with the installed v4/EOS schemas."""

    schema_tables = load_empty_temoa_v4_tables()
    unknown_tables = sorted(set(db_encoded) - set(schema_tables))
    if unknown_tables:
        raise ValueError(
            "Encoded database contains tables outside the installed TEMOA v4 "
            f"and EOS schemas: {unknown_tables}"
        )

    conformed: dict[str, pd.DataFrame] = {}
    for table_name, schema_table in schema_tables.items():
        source = db_encoded.get(table_name, schema_table).copy()
        target_columns = list(schema_table.columns)
        unexpected = set(source.columns) - set(target_columns)
        unsupported = unexpected - LEGACY_PROVENANCE_COLUMNS
        if unsupported:
            raise ValueError(
                f"Table {table_name!r} has columns outside the installed "
                f"TEMOA v4 schema: {sorted(unsupported)}"
            )
        if unexpected:
            source = source.drop(columns=sorted(unexpected))
        for column in target_columns:
            if column not in source.columns:
                source[column] = None
        conformed[table_name] = source.loc[:, target_columns]

    return conformed


def export_sqlite(
    db_encoded: dict[str, pd.DataFrame],
    output_sqlite_path: Path,
) -> None:
    """Export rebuilt database tables to a fresh SQLite file.

    This function creates a new CANOE/TEMOA-compatible SQLite database at the
    requested output path. If a file already exists at that path, it is removed
    first. The raw SQL schema template is then converted to SQLite, and the
    rebuilt encoded database tables are written into the new database.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Rebuilt encoded database table dictionary to write to SQLite.
    output_sqlite_path : Path
        Destination path for the exported SQLite database.

    Returns
    -------
    None
    """
    if output_sqlite_path.exists():
        output_sqlite_path.unlink()

    connection = sqlite3.connect(output_sqlite_path)
    try:
        initialize_temoa_v4_schema(connection)
    finally:
        connection.close()

    database.update_sqlite(
        output_sqlite_path,
        conform_tables_to_temoa_v4(db_encoded),
    )

    print(f"Created SQLite: {output_sqlite_path}")


def write_schema_manifest(
    config: ResolvedSchemaConfig,
    build_config: GeospatialBuildConfig,
    gasoline_audit: pd.DataFrame | None = None,
    curves: pipeline_curves.PipelineCurves | None = None,
) -> Path:
    """Write the complete resolved artifact identity beside the Gold database."""

    manifest_path = config.output_sqlite_path.with_suffix(".manifest.json")
    build_values = asdict(build_config)
    resolved_values = asdict(config)
    payload = {
        "artifact": {
            "database": config.output_sqlite_path.name,
            "build_id": config.build_id,
            "scenario_id": config.scenario_id,
            "fingerprint": config.fingerprint,
            "implementation_digest": config.implementation_digest,
            "artifact_barcode": config.artifact_barcode,
        },
        "silver_build_profile": build_values,
        "resolved_gold_configuration": resolved_values,
    }
    if curves is not None:
        payload["pipeline_cost_sources"] = {
            "investment": {
                tech: {
                    "model": "McCoy and Rubin" if tech == "CO2_PIPE" else "Transition Accelerator",
                    "form": config.capex_form,
                    "segments_per_stack": 0 if curves.linear_capex else len(frame),
                    "maximum_t_per_year_per_stack": float(frame.capacity_upper.max()),
                }
                for tech, frame in sorted(curves.capex.items())
            },
            "h2_fixed_om_segments_per_stack": 0 if curves.h2_fixed is None else len(curves.h2_fixed),
            "operating_costs": "H2 variable rate for all. H2 slope proxy for non-H2 fixed costs. CO2 line charge deferred.",
            "silver_manifest_sha256": {
                fuel: hashlib.sha256((
                    resolve_h2_eos_template_path().parent.parent
                    / f"{fuel}_pipeline" / f"{fuel}_cost_models_manifest.json"
                ).read_bytes()).hexdigest()
                for fuel in ("h2", "co2") if fuel == "h2" or "CO2_PIPE" in curves.capex
            },
        }
    if config.pipeline_impedance_path is not None:
        penalty_manifest = config.pipeline_impedance_path.with_suffix(".json")
        payload["pipeline_penalties"] = {
            "profile": config.pipeline_penalty_profile,
            "scope": config.pipeline_impedance_scope,
            "evidence": json.loads(penalty_manifest.read_text(encoding="utf-8")),
            "manifest_sha256": hashlib.sha256(penalty_manifest.read_bytes()).hexdigest(),
        }
    if config.row_edge_connections_path is not None:
        source_manifest = config.row_edge_connections_path.parent / "manifest.json"
        payload["existing_ng_row"] = {
            "evidence": json.loads(source_manifest.read_text()),
            "evidence_manifest_sha256": hashlib.sha256(source_manifest.read_bytes()).hexdigest(),
            "row_cost_model": config.row_cost_model, "row_penalty_policy": config.row_penalty_policy,
            "row_capex_multiplier": config.row_capex_multiplier if config.row_cost_model == "multiplier" else None,
            "row_technologies": config.row_technologies,
            "curve_sha256": hashlib.sha256(config.no_row_eos_template_path.read_bytes()).hexdigest() if config.no_row_eos_template_path else None,
            "greenfield_curve_sha256": hashlib.sha256(resolve_h2_eos_template_path().read_bytes()).hexdigest(),
            "cost_model_bundle": json.loads((resolve_h2_eos_template_path().parent / "h2_cost_models_manifest.json").read_text()) if config.row_cost_model == "no_row_curve" else None,
        }
    if gasoline_audit is not None:
        audit_path = config.output_sqlite_path.with_suffix(".gasoline_prices.csv")
        gasoline_audit.to_csv(audit_path, index=False)
        annual_demand = float(gasoline_audit.demand.sum())
        share = config.synthetic_gasoline_minimum_national_share
        payload["gasoline_supply"] = {
            "silver": config.conventional_gasoline_evidence,
            "price_audit": audit_path.name,
            "price_audit_sha256": hashlib.sha256(audit_path.read_bytes()).hexdigest(),
            "demand_nodes": len(gasoline_audit),
            "demand_provinces": sorted(gasoline_audit.province.unique()),
            "annual_demand_tonnes": annual_demand,
            "minimum_national_synthetic_share": share,
            "minimum_synthetic_delivery_tonnes_per_year": share * annual_demand,
            "maximum_conventional_delivery_tonnes_per_year": (1-share) * annual_demand,
            "policy_scope": "aggregate modeled demand; no per-city blend minimum",
            "share_basis": "common gasoline mass",
        }
    from geocanoe.execution.provenance import configuration_snapshot

    payload["configuration_sources"] = {
        role: configuration_snapshot(Path(source))
        for role, source in {
            "build": build_config.source_path,
            "model": config.model_config_path,
            "schema": config.scenario_config_path,
            "commodities": COMMODITIES_PATH,
        }.items()
    }
    manifest_path.write_text(
        json.dumps(payload, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    print(f"Created manifest: {manifest_path}")
    return manifest_path


def verify_exported_sqlite(
    output_sqlite_path: Path,
    specs: TechSpecs,
    canonical: CanonicalLinks,
    snapped: SnappedInputs,
    config: ResolvedSchemaConfig,
) -> None:
    """Verify key contents of the exported SQLite database.

    This function reloads the exported SQLite database from disk and performs
    post-export validation checks on core model tables. It prints table counts,
    verifies that truck technologies are present with the expected number of
    efficiency, variable-cost, and investment-cost rows, and validates that
    CO2 capture capacity was written for every exported region.

    The function also reports summary diagnostics for spatially assignable CO2
    facilities, dropped zero or negative CO2 records, facilities entering the
    snapping step, and mapped CO2 facility counts where available.

    Parameters
    ----------
    output_sqlite_path : Path
        Path to the exported SQLite database to reload and validate.
    specs : TechSpecs
        Transport technology specifications and technology-name sets used to
        validate expected truck table coverage.
    canonical : CanonicalLinks
        Canonical graph topology used to compute expected road-link coverage.
    snapped : SnappedInputs
        Snapped geospatial input tables used to summarize CO2 facility mapping
        diagnostics.

    Returns
    -------
    None

    Raises
    ------
    AssertionError
        If truck technology coverage is incomplete, if CO2 capture capacity does
        not cover every exported region, if CO2 capacity is negative, or if total
        CO2 capture capacity is zero.
    """
    db_test = database.sqlite_to_dfs(output_sqlite_path)

    assert db_test["time_period"].to_dict("records") == [
        {"sequence": 1, "period": config.model_start_year, "flag": "f"},
        {"sequence": 2, "period": config.model_end_year, "flag": "f"},
    ]
    finance = db_test["metadata_real"].set_index("element")["value"]
    assert finance["global_discount_rate"] == config.global_discount_rate
    assert finance["default_loan_rate"] == config.default_loan_rate

    for table_name in [
        "demand",
        "limit_capacity",
        "limit_activity",
        "limit_tech_input_split_annual",
        "cost_fixed",
        "cost_variable",
    ]:
        table = db_test[table_name]
        if not table.empty:
            assert set(table["period"]) == {config.model_start_year}

    for table_name in [
        "efficiency",
        "cost_fixed",
        "cost_invest",
        "cost_variable",
    ]:
        table = db_test[table_name]
        if not table.empty:
            assert set(table["vintage"]) == {config.model_start_year}

    print("\nExported database table counts:")
    for table_name in [
        "region",
        "technology",
        "demand",
        "limit_capacity",
        "limit_activity",
        "efficiency",
        "cost_variable",
        "cost_fixed",
        "cost_invest",
        "cost_invest_eos",
    ]:
        print(f"{table_name}: {len(db_test[table_name]):,}")

    expected_truck_rows = len(canonical.road_links) * len(specs.truck_tech_specs)
    assert specs.truck_techs.issubset(set(db_test["technology"]["tech"]))
    assert db_test["efficiency"]["tech"].isin(specs.truck_techs).sum() == expected_truck_rows
    assert db_test["cost_variable"]["tech"].isin(specs.truck_techs).sum() == expected_truck_rows
    assert db_test["cost_invest"]["tech"].isin(specs.truck_techs).sum() == expected_truck_rows

    co2_cap_rows = db_test["limit_capacity"].loc[
        db_test["limit_capacity"]["tech_or_group"] == "CO2_CAP"
    ].copy()

    co2_cap_positive = co2_cap_rows.loc[co2_cap_rows["capacity"] > 0].copy()

    assert len(co2_cap_rows) == len(db_test["region"])
    assert co2_cap_rows["capacity"].ge(0).all()
    assert co2_cap_rows["capacity"].sum() > 0

    print("\nCO2_CAP validation:")
    print(f"CO2_CAP rows: {len(co2_cap_rows):,}")
    print(f"CO2_CAP positive regions: {len(co2_cap_positive):,}")
    print(
        "Total CO2_CAP availability: "
        f"{co2_cap_rows['capacity'].sum():,.2f} t CO2e/year"
    )
    print(f"Spatially assignable CO2 rows: {len(snapped.co2_raw):,}")
    print(f"Dropped zero/negative CO2 rows: {len(snapped.co2_raw) - len(snapped.co2_facilities):,}")
    print(f"Facilities entering snap: {len(snapped.co2_facilities):,}")

    if "n_co2_facilities" in snapped.site_attributes.columns:
        print(f"Mapped CO2 facilities: {int(snapped.site_attributes['n_co2_facilities'].sum()):,}")
        print(
            "Regions with mapped CO2 facilities: "
            f"{(snapped.site_attributes['n_co2_facilities'] > 0).sum():,}"
        )

    print("\nExported SQLite validated.")


def summarize_final_database(db_encoded: dict[str, pd.DataFrame]) -> None:
    """Print row-count summaries for core encoded database tables.

    This reporting helper prints the final number of rows in the main
    CANOE/TEMOA input tables after the geospatial schema rebuild. It is intended
    as a quick run-log summary before export or final verification, rather than
    a formal validation check.

    Parameters
    ----------
    db_encoded : dict[str, pd.DataFrame]
        Rebuilt encoded database table dictionary to summarize.

    Returns
    -------
    None
    """
    print("\nFinal encoded database summary:")
    for table_name in [
        "region",
        "technology",
        "demand",
        "limit_capacity",
        "limit_activity",
        "efficiency",
        "cost_variable",
        "cost_fixed",
        "cost_invest",
        "cost_invest_eos",
        "cost_fixed_eos",
    ]:
        print(f"{table_name}: {len(db_encoded[table_name]):,}")


# =============================================================================
# Main
# =============================================================================

def parse_args() -> argparse.Namespace:
    """Parse command-line arguments for the schema-building workflow.

    The command-line interface requires a path to the TOML build profile that
    defines the study area, basemap selection, road-connectivity method, and schema
    settings used by the geospatial preprocessing workflow.

    Returns
    -------
    argparse.Namespace
        Parsed command-line arguments containing the required ``config`` path.
    """

    parser = argparse.ArgumentParser(
        description=(
            "Build a CANOE/TEMOA SQLite database from one geospatial "
            "preprocessing profile."
        )
    )
    parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help=(
            "Path to a geospatial preprocessing TOML build profile."
        ),
    )
    parser.add_argument(
        "--scenario",
        type=Path,
        default=BASELINE_SCENARIO_PATH,
        help=(
            "Path to a registry scenario TOML overlay. Defaults to "
            "registry/scenarios/baseline.toml."
        ),
    )
    return parser.parse_args()


def run_schema_build(
    build_config: GeospatialBuildConfig,
    scenario_path: Path | str = BASELINE_SCENARIO_PATH,
) -> Path:
    """Run the complete single-period schema build for one build profile.

    The workflow resolves and validates the selected Stage 1–4 geospatial products,
    loads all required model and cost inputs, constructs the canonical node and edge
    topology, and rebuilds the CANOE/TEMOA database tables in dependency order.

    Site generation potential and CO2 supply are snapped to the selected graph;
    Silver gasoline demand is joined by its preassigned basemap region. Process
    definitions, technology costs, EOS curves,
    capacity limits, and input-split constraints are then reconstructed. Pipeline
    CAPEX and OPEX are encoded using the temporary generalized H2-derived cost
    layer, while truck and electricity-transmission costs retain their legacy
    representations.

    The completed database is validated, cleared of previous solution outputs,
    exported to SQLite, and reopened for post-export verification.

    Parameters
    ----------
    build_config : GeospatialBuildConfig
        Validated geospatial preprocessing profile defining the study area,
        basemap selection, connectivity settings, point-assignment thresholds, and
        schema-build configuration.

    Returns
    -------
    Path
        Path to the exported CANOE/TEMOA SQLite database.

    Raises
    ------
    FileNotFoundError
        If a required geospatial, tabular, cost-model, schema, or baseline database
        input is missing.
    ValueError
        If configuration resolution, input validation, point assignment, topology
        construction, table rebuilding, or cost-layer validation fails.
    AssertionError
        If an internal encoded-table invariant or topology-coverage check fails.
    """

    PROCESSED_SCHEMA.mkdir(parents=True, exist_ok=True)

    config = resolve_schema_configuration(build_config, scenario_path)

    print("\nSelected schema configuration:")
    print(f"Build ID: {config.build_id}")
    print(f"Scenario ID: {config.scenario_id}")
    if config.scenario_description:
        print(f"Scenario: {config.scenario_description}")
    print(f"Configuration fingerprint: {config.fingerprint}")
    print(f"Implementation digest: {config.implementation_digest[:12]}")
    print(f"Artifact barcode: {config.artifact_barcode}")
    print(f"Basemap: {config.basemap_stem}")
    print(f"Road layer: {config.road_layer}")
    print(f"Road connection method: {config.connection_method}")
    print(
        "Model period: "
        f"{config.model_start_year}-{config.model_end_year} "
        f"({config.model_end_year - config.model_start_year} years)"
    )
    print(
        "Emissions projection: "
        f"{config.emissions_projection_method} "
        "(annual representative-year LimitCapacity; period length is not applied)"
    )
    print(f"Global discount rate: {config.global_discount_rate:.2%}")
    print(f"Storage requirement: {config.storage_requirement}")
    if config.storage_requirement == "minimum_point_source_fraction":
        print(f"Point-source storage fraction: {config.storage_point_source_fraction:.1%} (resolved after snapping)")
    print(f"Emissions policy: {config.emissions_policy}; price: {config.emissions_price_per_tonne:g}/t")
    print(
        "Minimum cumulative storage: "
        f"{config.storage_minimum_cumulative_activity:,.2f} "
        "t CO2e/model period"
    )
    print(f"Road transport enabled: {config.roads_enabled}")
    print(f"Pipeline transport enabled: {config.pipelines_enabled}")
    print(f"Electricity transmission enabled: {config.transmission_enabled}")
    print(f"Disabled transport technologies: {list(config.disabled_transport_technologies)}")
    print(f"Pipeline impedance scope: {config.pipeline_impedance_scope}")
    print(f"Gold pipeline penalty profile: {config.pipeline_penalty_profile}")
    print(f"Pipeline EOS stack counts: {config.pipeline_eos_stack_counts}")
    print(f"Output SQLite: {config.output_sqlite_path.name}")

    inputs = load_inputs(config)

    canonical = build_canonical_links(
        graph_nodes=inputs.graph_nodes,
        graph_edges=inputs.graph_edges,
        road_edge_connections=inputs.road_edge_connections,
        config=config,
        pipeline_edge_impedance=inputs.pipeline_edge_impedance,
        row_edge_connections=inputs.row_edge_connections,
    )
    all_specs = build_tech_specs(inputs.transport_techs_raw)
    specs = select_enabled_transport_tech_specs(
        all_specs,
        roads_enabled=config.roads_enabled,
        pipelines_enabled=config.pipelines_enabled,
        transmission_enabled=config.transmission_enabled,
        disabled_technologies=config.disabled_transport_technologies,
    )
    curves = pipeline_curves.load_curves(
        resolve_h2_eos_template_path().parent.parent, config, specs.pipe_techs
    ) if specs.pipe_techs else None
    disabled_transport_techs = all_specs.transport_techs - specs.transport_techs
    disabled_techs = set(disabled_transport_techs)

    if specs.pipe_techs:
        pipeline_curves.verify_input(H2_OPEX_COEFFICIENT_PATH.parent, "h2", H2_OPEX_COEFFICIENT_PATH.name)
        print("\nPipeline cost policy:")
        print(f"  {GENERALIZED_PIPELINE_COST_NOTE}")
        print(
            "  Pipeline technologies: "
            + ", ".join(sorted(specs.pipe_techs))
        )

    db_encoded = {
        table_name: dataframe.copy()
        for table_name, dataframe in inputs.db.items()
    }
    remove_disabled_transport_technologies(
        db_encoded,
        disabled_techs,
    )

    print("\nRebuilding core model sets...")
    db_encoded["region"] = canonical.region_table.copy()
    rebuild_static_supporting_tables(
        db_encoded,
        inputs.commodities_raw,
        config.model_start_year,
        config.model_end_year,
        config.global_discount_rate,
        config.default_loan_rate,
        emissions_policy=config.emissions_policy,
    )
    rebuild_technology_table(
        db_encoded,
        inputs.technologies_raw.loc[
            ~inputs.technologies_raw["tech"].isin(disabled_techs)
        ].copy(),
        specs,
    )

    print("\nPreparing spatial node attributes...")
    snapped = build_site_attributes(
        inputs=inputs,
        canonical=canonical,
        build_config=build_config,
    )

    config = resolve_storage_target(config, snapped.site_attributes)

    print("\nRebuilding process definitions...")
    rebuild_demand(
        db_encoded,
        snapped.site_attributes,
        config.model_start_year,
    )
    rebuild_node_efficiency(
        db_encoded,
        snapped.site_attributes,
        inputs.gen_efficiencies_raw,
        config.model_start_year,
        inputs.methanol_recipe,
    )
    rebuild_storage_efficiency(
        db_encoded,
        inputs.storage_regions,
        config.model_start_year,
        config.storage_eligibility,
    )
    rebuild_transport_efficiency(
        db_encoded=db_encoded,
        canonical=canonical,
        specs=specs,
        road_layer=config.road_layer,
        connection_method=config.connection_method,
        model_period=config.model_start_year,
    )
    print("\nRebuilding process costs...")
    gasoline_audit = rebuild_node_costs(
        db_encoded,
        snapped.site_attributes,
        config.model_start_year,
        inputs.conventional_gasoline_prices,
        config.model_end_year,
    )
    rebuild_cost_invest_eos(
        db_encoded=db_encoded,
        curves=curves,
        site_attributes=snapped.site_attributes,
        canonical=canonical,
        specs=specs,
        h2_eos_template=inputs.h2_eos_template,
        pipeline_eos_stack_counts=config.pipeline_eos_stack_counts,
        no_row_eos_template=inputs.no_row_eos_template,
        row_cost_model=config.row_cost_model, row_penalty_policy=config.row_penalty_policy,
        row_capex_multiplier=config.row_capex_multiplier, row_technologies=config.row_technologies,

    )
    rebuild_legacy_transport_costvariable(
        db_encoded=db_encoded,
        canonical=canonical,
        specs=specs,
        connection_method=config.connection_method,
        model_period=config.model_start_year,
    )
    if specs.pipe_techs:
        rebuild_generalized_pipeline_opex(
            db_encoded=db_encoded,
            pipeline_links=canonical.pipeline_links,
            pipeline_tech_specs=specs.pipeline_tech_specs,
            opex_coefficients=inputs.h2_opex_coefficients,
            model_period=config.model_start_year,
            impedance_scope=config.pipeline_impedance_scope,
        )
    if specs.truck_techs:
        rebuild_truck_costinvest(
            db_encoded=db_encoded,
            canonical=canonical,
            specs=specs,
            model_period=config.model_start_year,
        )
    remove_pipeline_ordinary_costinvest(
        db_encoded,
        specs.pipe_techs,
    )

    print("\nRebuilding constraint parameters...")
    rebuild_capacity_limits(
        db_encoded,
        snapped.site_attributes,
        config.model_start_year,
        config.model_end_year - config.model_start_year,
        config.emissions_projection_method,
    )
    rebuild_storage_activity_limit(
        db_encoded,
        config.storage_requirement,
        config.storage_minimum_cumulative_activity,
        config.model_start_year,
        config.model_end_year - config.model_start_year,
    )
    rebuild_storage_capacity_limits(
        db_encoded,
        inputs.storage_capacity_budgets,
        config.storage_capacity_mapping,
        config.model_start_year,
        config.model_end_year - config.model_start_year,
    )
    rebuild_input_splits(
        db_encoded,
        snapped.site_attributes,
        config.model_start_year,
        inputs.methanol_recipe,
    )

    from geocanoe.schema.fuel_policy import rebuild_national_synthetic_share
    rebuild_national_synthetic_share(
        db_encoded, config.model_start_year,
        config.synthetic_gasoline_minimum_national_share,
    )

    rebuild_carbon_accounting(
        db_encoded,
        snapped.site_attributes,
        config.model_start_year,
        config.model_end_year - config.model_start_year,
        policy=config.emissions_policy,
        price_per_tonne=config.emissions_price_per_tonne,
        fallback_gasoline_emission_factor=config.fallback_gasoline_emission_factor,
    )

    from geocanoe.schema.renewables import apply_configured_renewables
    apply_configured_renewables(db_encoded, build_config, config, canonical.valid_node_regions)

    if curves is not None:
        pipeline_curves.apply_forms(db_encoded, canonical.pipeline_links, curves,
                                   config.pipeline_eos_stack_counts, config.model_start_year)

    h2_production.apply_costs(
        db_encoded, config.h2_production_settings, config.model_start_year,
        config.h2_production_evidence,
    )
    methanol_production.apply_costs(
        db_encoded, config.methanol_production_evidence, config.model_start_year,
    )

    print("\nValidating encoded database...")
    validate_encoded_gasoline(
        db_encoded, gasoline_audit, config.model_start_year,
        config.synthetic_gasoline_minimum_national_share,
    )
    validate_encoded_region_coverage(
        db_encoded,
        canonical,
        specs,
    )
    validate_generalized_pipeline_cost_layer(
        db_encoded=db_encoded,
        curves=curves, model_period=config.model_start_year,
        canonical=canonical,
        specs=specs,
        h2_eos_template=inputs.h2_eos_template,
        h2_opex_coefficients=inputs.h2_opex_coefficients,
        pipeline_eos_stack_counts=config.pipeline_eos_stack_counts,
        no_row_eos_template=inputs.no_row_eos_template,
        row_cost_model=config.row_cost_model, row_penalty_policy=config.row_penalty_policy,
        row_capex_multiplier=config.row_capex_multiplier, row_technologies=config.row_technologies,

    )

    clear_output_tables(db_encoded)
    summarize_final_database(db_encoded)

    print("\nExporting SQLite...")
    export_sqlite(
        db_encoded,
        config.output_sqlite_path,
    )
    verify_exported_sqlite(
        config.output_sqlite_path,
        specs,
        canonical,
        snapped,
        config,
    )
    write_schema_manifest(config, build_config, gasoline_audit, curves)

    print("\nStage 6 complete.")
    print(f"Output database: {config.output_sqlite_path}")

    return config.output_sqlite_path


def main() -> None:
    """Load the configured build profile and run the schema-building workflow.

    Command-line arguments are parsed to obtain the TOML build-profile path. The
    profile is then loaded, validated, printed to the console, and passed to the
    single-period schema-building endpoint.

    Returns
    -------
    None
    """

    args = parse_args()
    build_config = load_geospatial_build_config(args.config)
    print_build_config(build_config)
    run_schema_build(build_config, args.scenario)


if __name__ == "__main__":
    main()
