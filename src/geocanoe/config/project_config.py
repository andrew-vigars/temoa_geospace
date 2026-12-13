"""
project_config.py

Shared configuration models and loader for Geospatial-CANOE build profiles.

This module loads and validates geospatial preprocessing TOML profiles and
exposes immutable configuration objects for use throughout the ``geocanoe``
package.

Build profiles are separate from TEMOA solver configurations and batch-run
profiles.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math
import re
import tomllib

from ._toml import require_bool, require_int, require_number, require_string, require_table


# =============================================================================
# Canonical project constants
# =============================================================================

ALL_PROVINCE_CODES = (
    "NL",
    "PE",
    "NS",
    "NB",
    "QC",
    "ON",
    "MB",
    "SK",
    "AB",
    "BC",
    "YT",
    "NT",
    "NU",
)

SUPPORTED_KEEP_METHODS = {
    "centroid",
    # Legacy compatibility only. New profiles should use centroid retention;
    # intersects can create substantially larger regional grids.
    "intersects",
}

SUPPORTED_ADJACENCY_METHODS = {
    "rook",
}

SUPPORTED_ROAD_NETWORKS = {
    "backbone",
    "primary_freight",
    "freight_access",
}

SUPPORTED_ROAD_CONNECTIVITY_METHODS = {
    # Legacy analytical option. New profiles should use strong connectivity
    # until routed road-network preprocessing replaces both heuristics.
    "weak",
    "strong",
}

SUPPORTED_ROAD_LAYERS = {
    "backbone",
    "primary_freight",
    "freight_access",
}

SUPPORTED_STORAGE_ELIGIBILITY_MODES = {
    "all_mapped",
    "quantitative",
    "qualitative",
}
SUPPORTED_GASOLINE_PROXY_STRATEGIES = {
    "population_threshold",
    "supply_anchors_plus_fill",
}
SUPPORTED_GASOLINE_EMPTY_JURISDICTION_POLICIES = {
    "largest_population_centre",
}
SUPPORTED_POPULATION_CENTRE_THRESHOLDS = {1_000, 30_000, 100_000}
SUPPORTED_HYDROGRAPHY_CLASSES = {
    "canal",
    "conduit",
    "ditch",
    "lake",
    "reservoir",
    "watercourse",
    "tidal_river",
    "liquid_waste",
    "pond",
}
SUPPORTED_HYDROGRAPHY_PERMANENCY = {
    "unknown",
    "none",
    "permanent",
    "intermittent",
}
ARTIFACT_ID_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,14}[a-z0-9])?$")

DEFAULT_CONFIG_RELATIVE_PATH = (
    Path("config")
    / "build_profiles"
    / "sample_build_profile.toml"
)


# =============================================================================
# Immutable configuration containers
# =============================================================================

@dataclass(frozen=True)
class StudyAreaConfig:
    """Immutable study-area identity for geospatial preprocessing.

    Attributes
    ----------
    label : str
        Canonical label used to identify the study area in filenames, metadata,
        summaries, and downstream workflow products.
    provinces : tuple[str, ...]
        Ordered province and territory codes included in the study area.
    """

    label: str
    provinces: tuple[str, ...]


@dataclass(frozen=True)
class BasemapGridFamilyConfig:
    """Immutable resolution settings for one basemap grid family.

    Attributes
    ----------
    resolutions : tuple[float, ...]
        Ordered grid resolutions to generate for the associated basemap family,
        expressed in that family's configured native unit.
    """

    resolutions: tuple[float, ...]


@dataclass(frozen=True)
class BasemapConfig:
    """Immutable settings for basemap generation.

    Attributes
    ----------
    keep_method : str
        Spatial retention rule used to determine which candidate grid cells are
        retained within the study area.
    coordinate_precision : int
        Number of decimal places used when rounding generated grid coordinates.
    geographic : BasemapGridFamilyConfig
        Resolution settings for geographic grids generated in EPSG:4326.
    projected : BasemapGridFamilyConfig
        Resolution settings for projected grids generated in EPSG:3347.
    """

    keep_method: str
    coordinate_precision: int
    geographic: BasemapGridFamilyConfig
    projected: BasemapGridFamilyConfig

    @property
    def grid_types(self) -> tuple[str, ...]:
        """Return grid families enabled by their non-empty resolution lists."""

        enabled: list[str] = []
        if self.geographic.resolutions:
            enabled.append("geographic")
        if self.projected.resolutions:
            enabled.append("projected")
        return tuple(enabled)

    @property
    def geographic_resolutions_deg(self) -> tuple[float, ...]:
        """Return configured geographic-grid resolutions in decimal degrees.

        Returns
        -------
        tuple[float, ...]
            Geographic basemap resolutions configured for EPSG:4326.
        """

        return self.geographic.resolutions

    @property
    def projected_resolutions_km(self) -> tuple[float, ...]:
        """Return configured projected-grid resolutions in kilometres.

        Returns
        -------
        tuple[float, ...]
            Projected basemap resolutions configured for EPSG:3347.
        """

        return self.projected.resolutions


@dataclass(frozen=True)
class AdjacencyConfig:
    """Immutable settings for region-adjacency construction.

    Attributes
    ----------
    method : str
        Adjacency rule used to connect neighbouring graph regions, such as
        ``"rook"``.
    coordinate_precision : int
        Number of decimal places used when normalizing or comparing region
        coordinates during adjacency construction.
    no_neighbor_id : str
        Sentinel identifier used when a region has no neighbour in a given
        direction.
    """

    method: str
    coordinate_precision: int
    no_neighbor_id: str


@dataclass(frozen=True)
class RoadClassConfig:
    """Immutable road-class selections for processed network representations.

    Attributes
    ----------
    backbone : tuple[str, ...]
        Ordered source road classes included in the backbone network.
    primary_freight : tuple[str, ...]
        Ordered source road classes included in the primary-freight network.
    freight_access : tuple[str, ...]
        Ordered source road classes included in the freight-access network.
    """

    backbone: tuple[str, ...]
    primary_freight: tuple[str, ...]
    freight_access: tuple[str, ...]


@dataclass(frozen=True)
class RoadConfig:
    """Immutable settings for processed road-network construction.

    Attributes
    ----------
    networks : tuple[str, ...]
        Ordered processed road-network representations to generate, such as
        ``"backbone"``, ``"primary_freight"``, and ``"freight_access"``.
    export_individual_provinces : bool
        Whether filtered road-network outputs are also written separately for each
        selected province or territory.
    output_crs : str
        Coordinate reference system assigned to merged processed road outputs.
    classes : RoadClassConfig
        Road-class definitions used to construct each processed network
        representation.
    """

    networks: tuple[str, ...]
    export_individual_provinces: bool
    output_crs: str
    classes: RoadClassConfig


@dataclass(frozen=True)
class RoadConnectivityConfig:
    """Immutable settings for mapping roads onto graph regions.

    Attributes
    ----------
    road_layer : str
        Processed road-network layer used for spatial overlay and connectivity
        construction, such as ``"backbone"``, ``"primary_freight"``, or
        ``"freight_access"``.
    methods : tuple[str, ...]
        Ordered road-connectivity methods to generate, such as ``"weak"`` and
        ``"strong"``.
    plot_outputs : bool
        Whether diagnostic road-presence and edge-connectivity figures are
        generated for each processed graph.
    """

    road_layer: str
    methods: tuple[str, ...]
    plot_outputs: bool


@dataclass(frozen=True)
class SchemaConfig:
    """Immutable schema-selection and point-assignment settings.

    Attributes
    ----------
    road_connection_method : str
        Road-connectivity method used when selecting road-enabled graph edges for
        schema construction.
    interactive_basemap_selection : bool
        Legacy diagnostics option controlling whether basemap selection prompts
        at runtime. Omitted settings default to automatic resolution matching.
    basemap_stem : str | None
        Legacy explicit basemap filename stem retained for compatibility with
        older profiles, or ``None`` for automatic resolution matching.
    boundary_buffer_km : float
        Buffer distance, in kilometres, applied to the study-area boundary during
        point-assignment preprocessing.
    boundary_simplify_tolerance_km : float
        Simplification tolerance, in kilometres, applied to buffered boundary
        geometry before point-assignment operations.
    max_snap_distance_factor : float
        Multiplier applied to the selected grid resolution to determine the maximum
        permitted point-to-node snapping distance.
    """

    road_connection_method: str
    interactive_basemap_selection: bool
    basemap_stem: str | None
    boundary_buffer_km: float
    boundary_simplify_tolerance_km: float
    max_snap_distance_factor: float


@dataclass(frozen=True)
class StorageConfig:
    """Immutable geological CO2-storage schema settings.

    Attributes
    ----------
    eligibility : str
        Silver evidence rule used to make ``CO2_INJECT`` available. Supported
        modes are ``"all_mapped"``, ``"quantitative"``, and
        ``"qualitative"``. Quantitative eligibility requires a finite positive
        P50 assessment, resolved at feature or storage-unit scope.
    use_capacity_bound : bool
        Resolved switch for a numerical P50 storage bound. Legacy profiles with
        this switch true default to equal weighting.
    capacity_mapping : str
        ``unlimited`` leaves injection uncapped, ``equal_weighted`` splits each
        assessment equally across intersecting cells, and ``shared`` pools
        unique assessment totals into one system-wide budget.
    sources : tuple[str, ...]
        Source datasets included before P50 eligibility and spatial mapping.
        Defaults to the sources compatible with the selected eligibility.
    """

    eligibility: str
    use_capacity_bound: bool
    capacity_mapping: str = "unlimited"
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class HydrographyFeatureFamilyConfig:
    """Selection rules for one polygon or line hydrography family."""

    enabled: bool
    classes: tuple[str, ...]
    minimum_source_measure: dict[str, float]


@dataclass(frozen=True)
class HydrographyConfig:
    """Topology-specific selection of registered Bronze hydrography."""

    enabled: bool
    source_id: str
    output_crs: str
    permanency: tuple[str, ...]
    polygons: HydrographyFeatureFamilyConfig
    lines: HydrographyFeatureFamilyConfig


@dataclass(frozen=True)
class PipelineImpedanceConfig:
    """Select Silver spatial-penalty evidence and its assumption profile.

    These settings govern construction of edge multipliers from registered
    geographic evidence. Gold separately chooses which pipeline cost tables
    consume the multipliers; the physical graph distances remain unchanged.
    """

    enabled: bool
    penalty_registry: str
    penalty_profile: str
    output_crs: str


@dataclass(frozen=True)
class GasolineProxyConfig:
    """Population-centre proxy selection and jurisdiction fallback settings."""

    strategy: str
    minimum_population: int
    candidate_minimum_population: int
    empty_jurisdiction_policy: str
    anchor_registry: str
    additional_hubs: dict[str, int]


@dataclass(frozen=True)
class GasolineDemandConfig:
    """Silver gasoline-demand year, unit conversion, and proxy settings."""

    sales_year: int
    gasoline_density_t_per_litre: float
    proxies: GasolineProxyConfig


@dataclass(frozen=True)
class ExistingNGROWConfig:
    """Silver source filters for existing natural-gas corridor evidence.

    ``snapshot_id`` identifies the pinned GEM source package. Status and route
    accuracy tuples select eligible source parts; ``minimum_line_length_m``
    excludes point-only or negligible cell intersections, in projected metres.
    ``enabled`` controls evidence construction, not the Gold cost policy.
    Existing profiles default to disabled and must opt in explicitly.
    """

    enabled: bool = False
    snapshot_id: str = "2026-10-1fce928e32c1"
    statuses: tuple[str, ...] = ("operating",)
    route_accuracy: tuple[str, ...] = ("medium", "high", "veryhigh")
    minimum_line_length_m: float = 1.0


def load_existing_ng_row(raw: dict) -> ExistingNGROWConfig:
    """Validate a build profile's optional ``existing_ng_row`` table.

    Return ``ExistingNGROWConfig`` with defaults for omitted settings. The
    current adapter accepts only the packaged snapshot, recognized status and
    accuracy choices, and a finite positive line-length threshold in metres.
    Invalid values raise ``ValueError``; this does not read the source files
    or establish that compatible Silver evidence already exists.
    """
    defaults = ExistingNGROWConfig()
    table = {"enabled": defaults.enabled, "snapshot_id": defaults.snapshot_id,
             "statuses": list(defaults.statuses), "route_accuracy": list(defaults.route_accuracy),
             "minimum_line_length_m": defaults.minimum_line_length_m, **raw}
    snapshot = require_string(table, "snapshot_id", "existing_ng_row")
    if snapshot != defaults.snapshot_id:
        raise ValueError("existing_ng_row.snapshot_id must identify the packaged GEM snapshot")
    if not math.isfinite(_require_positive_number(table, "minimum_line_length_m", "existing_ng_row")):
        raise ValueError("existing_ng_row.minimum_line_length_m must be finite")
    return ExistingNGROWConfig(
        enabled=require_bool(table, "enabled", "existing_ng_row"), snapshot_id=snapshot,
        statuses=_validate_choices(_require_string_list(table, "statuses", "existing_ng_row"),
                                  {"operating", "construction", "proposed", "shelved", "cancelled", "retired", "mothballed"}, "existing_ng_row.statuses"),
        route_accuracy=_validate_choices(_require_string_list(table, "route_accuracy", "existing_ng_row"),
                                        {"low", "medium", "high", "veryhigh"}, "existing_ng_row.route_accuracy"),
        minimum_line_length_m=_require_positive_number(table, "minimum_line_length_m", "existing_ng_row"),
    )


@dataclass(frozen=True)
class GeospatialBuildConfig:
    """Immutable shared configuration for the geospatial preprocessing workflow.

    Attributes
    ----------
    build_id : str
        Short filename-safe identity for artifacts produced by this profile.
    study_area : StudyAreaConfig
        Study-area identity and included province or territory codes.
    basemaps : BasemapConfig
        Basemap grid families, resolutions, retention method, and coordinate
        precision.
    adjacency : AdjacencyConfig
        Region-adjacency construction method and related identifier settings.
    roads : RoadConfig
        Processed road-network representations, road classes, export behaviour, and
        output CRS.
    road_connectivity : RoadConnectivityConfig
        Road layer, connectivity methods, and diagnostic plotting preferences.
    schema : SchemaConfig
        Schema-selection, boundary-processing, and point-snapping settings.
    storage : StorageConfig
        Geological storage eligibility and capacity-bound settings.
    hydrography : HydrographyConfig
        Registered source and feature-selection rules for Silver hydrography.
    pipeline_impedance : PipelineImpedanceConfig
        Versioned penalty registry and profile used by pipeline-routing layers.
    gasoline_demand : GasolineDemandConfig
        Provincial sales year and configurable spatial proxy strategy.
    source_path : Path
        Path to the TOML build profile from which the configuration was loaded.
    """

    build_id: str
    study_area: StudyAreaConfig
    basemaps: BasemapConfig
    adjacency: AdjacencyConfig
    roads: RoadConfig
    road_connectivity: RoadConnectivityConfig
    schema: SchemaConfig
    storage: StorageConfig
    hydrography: HydrographyConfig
    pipeline_impedance: PipelineImpedanceConfig
    gasoline_demand: GasolineDemandConfig
    source_path: Path
    renewables_enabled: bool = False
    renewables_config: str = "config/renewables/atlite.toml"
    h2_pipeline_costs_config: str = "data_files/models/cost_models/transport/h2_pipeline.toml"
    existing_ng_row: ExistingNGROWConfig = ExistingNGROWConfig()


# =============================================================================
# Validation helpers
# =============================================================================

def _require_positive_number(
    table: dict,
    key: str,
    section: str,
) -> float:
    """Return a required numeric setting, enforcing a strictly positive value."""

    value = require_number(table, key, section)

    if value <= 0:
        raise ValueError(f"[{section}].{key} must be greater than zero.")

    return value


def _require_string_list(
    table: dict,
    key: str,
    section: str,
) -> tuple[str, ...]:
    """Return a required list of non-empty strings from a TOML section.

    The requested value is validated as a non-empty list whose elements are all
    non-empty strings. Each string is stripped of leading and trailing whitespace,
    and the normalized values are returned as an immutable tuple.

    Parameters
    ----------
    table : dict
        Parsed TOML section containing the requested setting.
    key : str
        Name of the required string-list setting.
    section : str
        TOML section name used to construct validation error messages.

    Returns
    -------
    tuple[str, ...]
        Normalized non-empty strings stored under ``key``.

    Raises
    ------
    ValueError
        If the setting is missing, is not a non-empty list, or contains a value
        that is not a non-empty string.
    """

    value = table.get(key)

    if not isinstance(value, list) or not value:
        raise ValueError(
            f"[{section}].{key} must be a non-empty list."
        )

    if not all(
        isinstance(item, str) and item.strip()
        for item in value
    ):
        raise ValueError(
            f"[{section}].{key} must contain only non-empty strings."
        )

    return tuple(item.strip() for item in value)


def _require_string_list_allow_empty(
    table: dict,
    key: str,
    section: str,
) -> tuple[str, ...]:
    """Return a possibly empty list of unique, normalized strings."""

    value = table.get(key)
    if not isinstance(value, list):
        raise ValueError(f"[{section}].{key} must be a list.")
    if not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"[{section}].{key} must contain only non-empty strings.")
    normalized = tuple(item.strip() for item in value)
    if len(normalized) != len(set(normalized)):
        raise ValueError(f"[{section}].{key} must not contain duplicates.")
    return normalized


def _validate_measure_thresholds(
    table: dict,
    classes: tuple[str, ...],
    section: str,
) -> dict[str, float]:
    """Validate one non-negative source-measure threshold per selected class."""

    if set(table) != set(classes):
        raise ValueError(
            f"[{section}] keys must exactly match the selected classes: "
            f"{list(classes)}."
        )
    thresholds: dict[str, float] = {}
    for feature_class, value in table.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"[{section}].{feature_class} must be numeric.")
        if value < 0:
            raise ValueError(f"[{section}].{feature_class} must be non-negative.")
        thresholds[feature_class] = float(value)
    return thresholds


def _require_positive_number_list(
    table: dict,
    key: str,
    section: str,
) -> tuple[float, ...]:
    """Return a required list containing unique positive numbers.

    The list may be empty to disable the associated basemap grid family. Boolean
    values are rejected explicitly, each numeric entry is normalized to ``float``,
    positivity is enforced, and duplicate numeric values are not permitted.

    Parameters
    ----------
    table : dict
        Parsed TOML section containing the requested setting.
    key : str
        Name of the required numeric-list setting.
    section : str
        TOML section name used to construct validation error messages.

    Returns
    -------
    tuple[float, ...]
        Normalized unique positive values stored under ``key``.

    Raises
    ------
    ValueError
        If the setting is missing or is not a list, contains a boolean or
        non-numeric value, contains a value less than or equal to zero, or
        contains duplicate numeric values.
    """

    value = table.get(key)

    if not isinstance(value, list):
        raise ValueError(
            f"[{section}].{key} must be a list."
        )

    normalized: list[float] = []

    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(
                f"[{section}].{key} must contain only numbers."
            )

        numeric_value = float(item)

        if numeric_value <= 0:
            raise ValueError(
                f"[{section}].{key} values must be positive."
            )

        normalized.append(numeric_value)

    if len(normalized) != len(set(normalized)):
        raise ValueError(
            f"[{section}].{key} contains duplicate values."
        )

    return tuple(normalized)


def _validate_choice(
    value: str,
    allowed: set[str],
    field_name: str,
) -> str:
    """Validate and return a single enumerated configuration value.

    Parameters
    ----------
    value : str
        Configuration value to validate.
    allowed : set[str]
        Permitted values for the configuration field.
    field_name : str
        Human-readable field name used to construct validation error messages.

    Returns
    -------
    str
        The validated configuration value.

    Raises
    ------
    ValueError
        If ``value`` is not present in ``allowed``.
    """

    if value not in allowed:
        raise ValueError(
            f"{field_name} must be one of {sorted(allowed)}; "
            f"received {value!r}."
        )

    return value


def _validate_choices(
    values: tuple[str, ...],
    allowed: set[str],
    field_name: str,
) -> tuple[str, ...]:
    """Validate and return a sequence of unique enumerated values.

    The supplied values are checked for duplicates before being compared with the
    set of permitted values. Unsupported entries are reported in sorted order to
    produce deterministic validation messages.

    Parameters
    ----------
    values : tuple[str, ...]
        Ordered configuration values to validate.
    allowed : set[str]
        Permitted values for the configuration field.
    field_name : str
        Human-readable field name used to construct validation error messages.

    Returns
    -------
    tuple[str, ...]
        The original validated tuple, preserving its input order.

    Raises
    ------
    ValueError
        If ``values`` contains duplicate entries or any value not present in
        ``allowed``.
    """

    if len(values) != len(set(values)):
        raise ValueError(
            f"{field_name} contains duplicate values: {values}"
        )

    unknown = sorted(set(values) - allowed)

    if unknown:
        raise ValueError(
            f"{field_name} contains unsupported values: {unknown}. "
            f"Valid values are: {sorted(allowed)}"
        )

    return values


def _normalize_study_area_label(label: str) -> str:
    """Normalize and validate a filename-safe study-area label.

    Leading and trailing whitespace is removed, letters are converted to lowercase,
    and spaces and hyphens are replaced with underscores. Consecutive underscores
    are collapsed before the normalized label is validated.

    Parameters
    ----------
    label : str
        User-provided study-area label.

    Returns
    -------
    str
        Normalized lowercase label containing only letters, numbers, and
        underscores.

    Raises
    ------
    ValueError
        If the normalized label contains characters other than lowercase letters,
        numbers, or underscores.
    """

    normalized = label.strip().lower().replace("-", "_").replace(" ", "_")
    normalized = re.sub(r"_+", "_", normalized)

    if not re.fullmatch(r"[a-z0-9_]+", normalized):
        raise ValueError(
            "study_area.label may contain only letters, numbers, "
            "underscores, spaces, and hyphens."
        )

    return normalized


def _validate_provinces(
    provinces: tuple[str, ...],
) -> tuple[str, ...]:
    """Normalize and validate province and territory abbreviations.

    Each supplied code is stripped of surrounding whitespace and converted to
    uppercase. The normalized codes are then checked for duplicates and validated
    against the complete set of supported Canadian province and territory
    abbreviations.

    Parameters
    ----------
    provinces : tuple[str, ...]
        Province and territory abbreviations to normalize and validate.

    Returns
    -------
    tuple[str, ...]
        Normalized uppercase province and territory codes, preserving the original
        input order.

    Raises
    ------
    ValueError
        If the normalized sequence contains duplicate codes or any code not present
        in ``ALL_PROVINCE_CODES``.
    """

    normalized = tuple(
        code.upper().strip()
        for code in provinces
    )

    if len(normalized) != len(set(normalized)):
        raise ValueError(
            f"study_area.provinces contains duplicate codes: {normalized}"
        )

    unknown = sorted(
        set(normalized) - set(ALL_PROVINCE_CODES)
    )

    if unknown:
        raise ValueError(
            f"Unknown province or territory codes: {unknown}. "
            f"Valid codes are: {list(ALL_PROVINCE_CODES)}"
        )

    return normalized


def _validate_road_classes(
    backbone: tuple[str, ...],
    primary_freight: tuple[str, ...],
    freight_access: tuple[str, ...],
) -> None:
    """Validate uniqueness and nesting of configured road classes.

    Each road-class sequence must contain unique values. The configured
    networks must also form the nested hierarchy:

    ``backbone`` ⊆ ``primary_freight`` ⊆ ``freight_access``

    Parameters
    ----------
    backbone : tuple[str, ...]
        Ordered road classes included in the backbone network.
    primary_freight : tuple[str, ...]
        Ordered road classes included in the primary-freight network.
    freight_access : tuple[str, ...]
        Ordered road classes included in the freight-access network.

    Raises
    ------
    ValueError
        If any sequence contains duplicate values or the configured road
        classes do not follow the required nested hierarchy.
    """

    road_class_groups = {
        "backbone": backbone,
        "primary_freight": primary_freight,
        "freight_access": freight_access,
    }

    for network_name, road_classes in road_class_groups.items():
        if len(road_classes) != len(set(road_classes)):
            raise ValueError(
                f"roads.classes.{network_name} contains duplicate values."
            )

    missing_backbone_classes = sorted(
        set(backbone) - set(primary_freight)
    )

    if missing_backbone_classes:
        raise ValueError(
            "roads.classes.primary_freight must include every backbone "
            f"class. Missing: {missing_backbone_classes}"
        )

    missing_primary_freight_classes = sorted(
        set(primary_freight) - set(freight_access)
    )

    if missing_primary_freight_classes:
        raise ValueError(
            "roads.classes.freight_access must include every "
            "primary-freight class. "
            f"Missing: {missing_primary_freight_classes}"
        )


# =============================================================================
# Configuration loading
# =============================================================================

def load_geospatial_build_config(
    config_path: Path | str,
) -> GeospatialBuildConfig:
    """Load, validate, and normalize a geospatial preprocessing build profile.

    The TOML file is resolved to an absolute path, parsed into its required
    configuration sections, and converted into immutable configuration dataclasses.
    Individual settings are type-checked, normalized, and validated against the
    supported grid, adjacency, road-network, and connectivity options.

    Cross-section consistency is also enforced. The schema road-connectivity method
    must be enabled by the road-connectivity configuration, and the selected
    road-connectivity layer must be included among the processed road networks.

    Parameters
    ----------
    config_path : Path
        Path to the TOML geospatial preprocessing build profile.

    Returns
    -------
    GeospatialBuildConfig
        Fully validated and normalized build configuration containing study-area,
        basemap, adjacency, road, road-connectivity, schema, and source-path
        settings.

    Raises
    ------
    FileNotFoundError
        If ``config_path`` does not exist.
    ValueError
        If ``config_path`` is not a file, a required TOML section or setting is
        missing or invalid, an enumerated value is unsupported, configured lists
        contain duplicates, province or territory codes are invalid, road classes
        are inconsistently nested, or related settings across configuration
        sections are incompatible.
    tomllib.TOMLDecodeError
        If the configuration file contains invalid TOML syntax.
    """

    config_path = Path(config_path).expanduser().resolve()

    if not config_path.exists():
        raise FileNotFoundError(
            f"Geospatial build configuration not found: {config_path}"
        )

    if not config_path.is_file():
        raise ValueError(
            f"Geospatial build configuration is not a file: {config_path}"
        )

    with config_path.open("rb") as config_file:
        raw = tomllib.load(config_file)

    profile_raw = require_table(raw, "profile")
    study_area_raw = require_table(raw, "study_area")
    basemaps_raw = require_table(raw, "basemaps")
    adjacency_raw = require_table(raw, "adjacency")
    roads_raw = require_table(raw, "roads")
    road_connectivity_raw = require_table(
        raw,
        "road_connectivity",
    )
    schema_raw = require_table(raw, "schema")
    storage_raw = require_table(raw, "storage")
    hydrography_raw = require_table(raw, "hydrography")
    pipeline_impedance_raw = require_table(raw, "pipeline_impedance")
    gasoline_demand_raw = require_table(raw, "gasoline_demand")

    geographic_raw = require_table(
        basemaps_raw,
        "geographic",
    )
    projected_raw = require_table(
        basemaps_raw,
        "projected",
    )
    road_classes_raw = require_table(
        roads_raw,
        "classes",
    )
    hydrography_polygons_raw = require_table(hydrography_raw, "polygons")
    hydrography_lines_raw = require_table(hydrography_raw, "lines")
    gasoline_proxies_raw = require_table(gasoline_demand_raw, "proxies")
    gasoline_additional_hubs_raw = require_table(
        gasoline_proxies_raw,
        "additional_hubs",
    )
    polygon_area_thresholds_raw = require_table(
        hydrography_polygons_raw,
        "minimum_source_area_km2",
    )
    line_length_thresholds_raw = require_table(
        hydrography_lines_raw,
        "minimum_source_length_km",
    )

    build_id = require_string(profile_raw, "id", "profile")
    if not ARTIFACT_ID_PATTERN.fullmatch(build_id):
        raise ValueError(
            "[profile].id must contain 1-16 lowercase letters, numbers, or "
            "hyphens, and must start and end with a letter or number."
        )

    study_area = StudyAreaConfig(
        label=_normalize_study_area_label(
            require_string(
                study_area_raw,
                "label",
                "study_area",
            )
        ),
        provinces=_validate_provinces(
            _require_string_list(
                study_area_raw,
                "provinces",
                "study_area",
            )
        ),
    )

    if "grid_types" in basemaps_raw:
        raise ValueError(
            "[basemaps].grid_types is derived from the geographic and projected "
            "resolution lists; remove the grid_types setting."
        )

    geographic_resolutions = _require_positive_number_list(
        geographic_raw,
        "resolutions",
        "basemaps.geographic",
    )
    projected_resolutions = _require_positive_number_list(
        projected_raw,
        "resolutions_km",
        "basemaps.projected",
    )

    if not geographic_resolutions and not projected_resolutions:
        raise ValueError(
            "At least one basemap resolution must be configured in "
            "[basemaps.geographic].resolutions or "
            "[basemaps.projected].resolutions_km."
        )

    basemaps = BasemapConfig(
        keep_method=_validate_choice(
            require_string(
                basemaps_raw,
                "keep_method",
                "basemaps",
            ),
            SUPPORTED_KEEP_METHODS,
            "basemaps.keep_method",
        ),
        coordinate_precision=require_int(
            basemaps_raw,
            "coordinate_precision",
            "basemaps",
            minimum=0,
        ),
        geographic=BasemapGridFamilyConfig(
            resolutions=geographic_resolutions
        ),
        projected=BasemapGridFamilyConfig(
            resolutions=projected_resolutions
        ),
    )

    adjacency = AdjacencyConfig(
        method=_validate_choice(
            require_string(
                adjacency_raw,
                "method",
                "adjacency",
            ),
            SUPPORTED_ADJACENCY_METHODS,
            "adjacency.method",
        ),
        coordinate_precision=require_int(
            adjacency_raw,
            "coordinate_precision",
            "adjacency",
            minimum=0,
        ),
        no_neighbor_id=require_string(
            adjacency_raw,
            "no_neighbor_id",
            "adjacency",
        ),
    )

    backbone_classes = _require_string_list(
        road_classes_raw,
        "backbone",
        "roads.classes",
    )

    primary_freight_classes = _require_string_list(
        road_classes_raw,
        "primary_freight",
        "roads.classes",
    )

    freight_access_classes = _require_string_list(
        road_classes_raw,
        "freight_access",
        "roads.classes",
    )

    _validate_road_classes(
        backbone=backbone_classes,
        primary_freight=primary_freight_classes,
        freight_access=freight_access_classes,
    )

    roads = RoadConfig(
        networks=_validate_choices(
            _require_string_list(
                roads_raw,
                "networks",
                "roads",
            ),
            SUPPORTED_ROAD_NETWORKS,
            "roads.networks",
        ),
        export_individual_provinces=require_bool(
            roads_raw,
            "export_individual_provinces",
            "roads",
        ),
        output_crs=require_string(
            roads_raw,
            "output_crs",
            "roads",
        ),
        classes=RoadClassConfig(
            backbone=backbone_classes,
            primary_freight=primary_freight_classes,
            freight_access=freight_access_classes,
        ),
    )

    road_connectivity = RoadConnectivityConfig(
        road_layer=_validate_choice(
            require_string(
                road_connectivity_raw,
                "road_layer",
                "road_connectivity",
            ),
            SUPPORTED_ROAD_LAYERS,
            "road_connectivity.road_layer",
        ),
        methods=_validate_choices(
            _require_string_list(
                road_connectivity_raw,
                "methods",
                "road_connectivity",
            ),
            SUPPORTED_ROAD_CONNECTIVITY_METHODS,
            "road_connectivity.methods",
        ),
        plot_outputs=require_bool(
            road_connectivity_raw,
            "plot_outputs",
            "road_connectivity",
        ),
    )

    basemap_stem_value = schema_raw.get("basemap_stem")

    if basemap_stem_value is not None:
        if (
            not isinstance(basemap_stem_value, str)
            or not basemap_stem_value.strip()
        ):
            raise ValueError(
                "[schema].basemap_stem must be a non-empty string "
                "or omitted."
            )

        basemap_stem = basemap_stem_value.strip()
    else:
        basemap_stem = None

    interactive_basemap_selection = schema_raw.get(
        "interactive_basemap_selection",
        False,
    )
    if not isinstance(interactive_basemap_selection, bool):
        raise ValueError(
            "[schema].interactive_basemap_selection must be a boolean "
            "when provided."
        )

    schema = SchemaConfig(
        road_connection_method=_validate_choice(
            require_string(
                schema_raw,
                "road_connection_method",
                "schema",
            ),
            SUPPORTED_ROAD_CONNECTIVITY_METHODS,
            "schema.road_connection_method",
        ),
        interactive_basemap_selection=interactive_basemap_selection,
        basemap_stem=basemap_stem,
        boundary_buffer_km=_require_positive_number(
            schema_raw,
            "boundary_buffer_km",
            "schema",
        ),
        boundary_simplify_tolerance_km=_require_positive_number(
            schema_raw,
            "boundary_simplify_tolerance_km",
            "schema",
        ),
        max_snap_distance_factor=_require_positive_number(
            schema_raw,
            "max_snap_distance_factor",
            "schema",
        ),
    )

    storage_eligibility = _validate_choice(
        require_string(storage_raw, "eligibility", "storage"),
        SUPPORTED_STORAGE_ELIGIBILITY_MODES,
        "storage.eligibility",
    )
    mode_raw = storage_raw.get(storage_eligibility, {})
    if not isinstance(mode_raw, dict):
        raise ValueError(f"storage.{storage_eligibility} must be a TOML table")
    for key in ("sources", "capacity_mapping", "use_capacity_bound"):
        if key in storage_raw and key in mode_raw:
            raise ValueError(f"Define storage.{key} only once: parent or {storage_eligibility} subtable")
    storage_options = {**storage_raw, **mode_raw}
    legacy_capacity_bound = require_bool(
        {"use_capacity_bound": storage_options.get("use_capacity_bound", False)},
        "use_capacity_bound", "storage",
    )
    capacity_mapping = _validate_choice(
        storage_options.get("capacity_mapping", "equal_weighted" if legacy_capacity_bound else "unlimited"),
        {"unlimited", "equal_weighted", "shared"},
        "storage.capacity_mapping",
    )
    if legacy_capacity_bound and capacity_mapping == "unlimited":
        raise ValueError("storage.use_capacity_bound=true conflicts with capacity_mapping=unlimited")
    storage = StorageConfig(
        eligibility=storage_eligibility,
        use_capacity_bound=capacity_mapping != "unlimited",
        capacity_mapping=capacity_mapping,
    )
    if storage.use_capacity_bound and storage.eligibility != "quantitative":
        raise ValueError("Capped storage capacity_mapping requires storage.eligibility=quantitative")
    allowed_sources = {
        "quantitative": {"NATCARB", "BC_STORAGE_ATLAS"},
        "qualitative": {"ATLANTIC_COS"},
        "all_mapped": {"NATCARB", "BC_STORAGE_ATLAS", "ATLANTIC_COS"},
    }[storage.eligibility]
    source_names = storage_options.get("sources", sorted(allowed_sources))
    if not isinstance(source_names, list) or not source_names or any(
        not isinstance(source, str) for source in source_names
    ):
        raise ValueError("storage.sources must be a nonempty list of source names")
    if len(set(source_names)) != len(source_names):
        raise ValueError("storage.sources contains duplicate source names")
    if not set(source_names).issubset(allowed_sources):
        raise ValueError(f"storage.sources for {storage.eligibility} must be drawn from {sorted(allowed_sources)}")
    storage = StorageConfig(
        eligibility=storage.eligibility,
        use_capacity_bound=storage.use_capacity_bound,
        capacity_mapping=storage.capacity_mapping,
        sources=tuple(sorted(source_names)),
    )

    polygon_classes = _validate_choices(
        _require_string_list_allow_empty(
            hydrography_polygons_raw,
            "classes",
            "hydrography.polygons",
        ),
        SUPPORTED_HYDROGRAPHY_CLASSES,
        "hydrography.polygons.classes",
    )
    line_classes = _validate_choices(
        _require_string_list_allow_empty(
            hydrography_lines_raw,
            "classes",
            "hydrography.lines",
        ),
        SUPPORTED_HYDROGRAPHY_CLASSES,
        "hydrography.lines.classes",
    )
    hydrography = HydrographyConfig(
        enabled=require_bool(hydrography_raw, "enabled", "hydrography"),
        source_id=require_string(hydrography_raw, "source_id", "hydrography"),
        output_crs=require_string(hydrography_raw, "output_crs", "hydrography"),
        permanency=_validate_choices(
            _require_string_list(
                hydrography_raw,
                "permanency",
                "hydrography",
            ),
            SUPPORTED_HYDROGRAPHY_PERMANENCY,
            "hydrography.permanency",
        ),
        polygons=HydrographyFeatureFamilyConfig(
            enabled=require_bool(
                hydrography_polygons_raw,
                "enabled",
                "hydrography.polygons",
            ),
            classes=polygon_classes,
            minimum_source_measure=_validate_measure_thresholds(
                polygon_area_thresholds_raw,
                polygon_classes,
                "hydrography.polygons.minimum_source_area_km2",
            ),
        ),
        lines=HydrographyFeatureFamilyConfig(
            enabled=require_bool(
                hydrography_lines_raw,
                "enabled",
                "hydrography.lines",
            ),
            classes=line_classes,
            minimum_source_measure=_validate_measure_thresholds(
                line_length_thresholds_raw,
                line_classes,
                "hydrography.lines.minimum_source_length_km",
            ),
        ),
    )

    pipeline_impedance = PipelineImpedanceConfig(
        enabled=require_bool(
            pipeline_impedance_raw,
            "enabled",
            "pipeline_impedance",
        ),
        penalty_registry=require_string(
            pipeline_impedance_raw,
            "penalty_registry",
            "pipeline_impedance",
        ),
        penalty_profile=require_string(
            pipeline_impedance_raw,
            "penalty_profile",
            "pipeline_impedance",
        ),
        output_crs=require_string(
            pipeline_impedance_raw,
            "output_crs",
            "pipeline_impedance",
        ),
    )

    minimum_population = require_int(
        gasoline_proxies_raw,
        "minimum_population",
        "gasoline_demand.proxies",
        minimum=1,
    )
    candidate_minimum_population = require_int(
        gasoline_proxies_raw,
        "candidate_minimum_population",
        "gasoline_demand.proxies",
        minimum=1,
    )
    for key, value in (
        ("minimum_population", minimum_population),
        ("candidate_minimum_population", candidate_minimum_population),
    ):
        if value not in SUPPORTED_POPULATION_CENTRE_THRESHOLDS:
            raise ValueError(
                f"[gasoline_demand.proxies].{key} must be one of "
                f"{sorted(SUPPORTED_POPULATION_CENTRE_THRESHOLDS)} because "
                "the current Bronze boundary supplies population classes "
                "rather than exact population counts."
            )

    additional_hubs: dict[str, int] = {}
    for province, value in gasoline_additional_hubs_raw.items():
        normalized_province = str(province).upper().strip()
        if normalized_province not in ALL_PROVINCE_CODES:
            raise ValueError(
                "[gasoline_demand.proxies.additional_hubs] contains an "
                f"unsupported jurisdiction: {province!r}."
            )
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(
                "[gasoline_demand.proxies.additional_hubs]."
                f"{normalized_province} must be a non-negative integer."
            )
        additional_hubs[normalized_province] = value

    gasoline_proxy_strategy = _validate_choice(
        require_string(
            gasoline_proxies_raw,
            "strategy",
            "gasoline_demand.proxies",
        ),
        SUPPORTED_GASOLINE_PROXY_STRATEGIES,
        "gasoline_demand.proxies.strategy",
    )
    if (
        gasoline_proxy_strategy == "population_threshold"
        and any(additional_hubs.values())
    ):
        raise ValueError(
            "gasoline_demand.proxies.additional_hubs must be empty or zero "
            "when strategy is 'population_threshold'."
        )

    gasoline_demand = GasolineDemandConfig(
        sales_year=require_int(
            gasoline_demand_raw,
            "sales_year",
            "gasoline_demand",
            minimum=1987,
        ),
        gasoline_density_t_per_litre=_require_positive_number(
            gasoline_demand_raw,
            "gasoline_density_t_per_litre",
            "gasoline_demand",
        ),
        proxies=GasolineProxyConfig(
            strategy=gasoline_proxy_strategy,
            minimum_population=minimum_population,
            candidate_minimum_population=candidate_minimum_population,
            empty_jurisdiction_policy=_validate_choice(
                require_string(
                    gasoline_proxies_raw,
                    "empty_jurisdiction_policy",
                    "gasoline_demand.proxies",
                ),
                SUPPORTED_GASOLINE_EMPTY_JURISDICTION_POLICIES,
                "gasoline_demand.proxies.empty_jurisdiction_policy",
            ),
            anchor_registry=require_string(
                gasoline_proxies_raw,
                "anchor_registry",
                "gasoline_demand.proxies",
            ),
            additional_hubs=additional_hubs,
        ),
    )

    if hydrography.enabled and not (
        hydrography.polygons.enabled or hydrography.lines.enabled
    ):
        raise ValueError(
            "When hydrography.enabled is true, at least one feature family "
            "must be enabled."
        )
    for family_name, family in (
        ("polygons", hydrography.polygons),
        ("lines", hydrography.lines),
    ):
        if family.enabled and not family.classes:
            raise ValueError(
                f"hydrography.{family_name}.classes must not be empty when "
                f"hydrography.{family_name}.enabled is true."
            )

    if (
        schema.road_connection_method
        not in road_connectivity.methods
    ):
        raise ValueError(
            "schema.road_connection_method must also appear in "
            "road_connectivity.methods."
        )

    if (
        road_connectivity.road_layer
        not in roads.networks
    ):
        raise ValueError(
            "road_connectivity.road_layer must also appear in "
            "roads.networks."
        )

    return GeospatialBuildConfig(
        existing_ng_row=load_existing_ng_row(raw.get("existing_ng_row", {})),
        build_id=build_id,
        study_area=study_area,
        basemaps=basemaps,
        adjacency=adjacency,
        roads=roads,
        road_connectivity=road_connectivity,
        schema=schema,
        storage=storage,
        hydrography=hydrography,
        pipeline_impedance=pipeline_impedance,
        gasoline_demand=gasoline_demand,
        source_path=config_path,
        renewables_enabled=require_bool(raw.get("renewables", {"enabled": False}), "enabled", "renewables"),
        renewables_config=require_string({"config": "config/renewables/atlite.toml", **raw.get("renewables", {})}, "config", "renewables"),
        h2_pipeline_costs_config=require_string(
            {"model_config": "data_files/models/cost_models/transport/h2_pipeline.toml", **raw.get("h2_pipeline_costs", {})},
            "model_config", "h2_pipeline_costs",
        ),
    )


def print_build_config(
    config: GeospatialBuildConfig,
) -> None:
    """Print a compact summary of a loaded geospatial build profile.

    The summary reports the configuration source, study-area membership, enabled
    grid families and resolutions, processed road networks, road-connectivity
    methods, and key schema point-assignment settings.

    Parameters
    ----------
    config : GeospatialBuildConfig
        Validated geospatial preprocessing configuration to summarize.
    """

    print("\n" + "=" * 78)
    print("Geospatial-CANOE build profile")
    print("=" * 78)
    print(f"Source:                  {config.source_path}")
    print(f"Build ID:                {config.build_id}")
    print(f"Study area:              {config.study_area.label}")
    print(
        "Provinces/territories:  "
        + ", ".join(config.study_area.provinces)
    )
    print(
        "Grid types:             "
        + ", ".join(config.basemaps.grid_types)
    )
    print(
        "Geographic resolutions: "
        + ", ".join(
            f"{value:g}°"
            for value in config.basemaps.geographic_resolutions_deg
        )
    )
    print(
        "Projected resolutions:  "
        + ", ".join(
            f"{value:g} km"
            for value in config.basemaps.projected_resolutions_km
        )
    )
    print(
        "Road networks:          "
        + ", ".join(config.roads.networks)
    )
    print(
        "Connectivity methods:   "
        + ", ".join(config.road_connectivity.methods)
    )
    print(
        "Schema road method:     "
        f"{config.schema.road_connection_method}"
    )
    print(
        "Storage eligibility:    "
        f"{config.storage.eligibility}"
    )
    print(
        "Storage capacity bound: "
        f"{config.storage.use_capacity_bound}"
    )
    print(f"Hydrography enabled:     {config.hydrography.enabled}")
    print(f"Storage capacity mapping: {config.storage.capacity_mapping}")
    print(f"Storage sources:          {', '.join(config.storage.sources)}")
    print(f"Hydrography source:      {config.hydrography.source_id}")
    print(
        "Hydrography polygons:    "
        + ", ".join(config.hydrography.polygons.classes)
    )
    print(
        "Hydrography lines:       "
        + ", ".join(config.hydrography.lines.classes)
    )
    print(f"Pipeline impedance:      {config.pipeline_impedance.enabled}")
    print(f"Penalty profile:         {config.pipeline_impedance.penalty_profile}")
    print(
        "Point boundary buffer:  "
        f"{config.schema.boundary_buffer_km:g} km"
    )
    print(
        "Buffer simplification:  "
        f"{config.schema.boundary_simplify_tolerance_km:g} km"
    )
    print(
        "Max snap factor:        "
        f"{config.schema.max_snap_distance_factor:g} × grid resolution"
    )


def default_config_path(
    project_root: Path | str,
) -> Path:
    """Return the canonical path to the default preprocessing build profile.

    Parameters
    ----------
    project_root : Path | str
        Root directory of the Geospatial-CANOE project.

    Returns
    -------
    Path
        Path formed by joining ``project_root`` with
        ``DEFAULT_CONFIG_RELATIVE_PATH``.
    """

    return Path(project_root) / DEFAULT_CONFIG_RELATIVE_PATH

__all__ = [
    "AdjacencyConfig",
    "BasemapConfig",
    "BasemapGridFamilyConfig",
    "GeospatialBuildConfig",
    "HydrographyConfig",
    "HydrographyFeatureFamilyConfig",
    "RoadClassConfig",
    "RoadConfig",
    "RoadConnectivityConfig",
    "SchemaConfig",
    "StorageConfig",
    "StudyAreaConfig",
    "default_config_path",
    "load_geospatial_build_config",
    "print_build_config",
]
