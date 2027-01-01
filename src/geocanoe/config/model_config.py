"""Load canonical non-spatial model settings from the registry TOML."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import math
import re
import tomllib

from ._toml import require_bool, require_int, require_number, require_table


SUPPORTED_STORAGE_REQUIREMENTS = {
    "none",
    "minimum_cumulative_activity",
    "minimum_point_source_fraction",
}
SUPPORTED_EMISSIONS_PROJECTION_METHODS = {"constant"}
SUPPORTED_BASEMAP_GRID_TYPES = {"geographic", "projected"}
SUPPORTED_PIPELINE_IMPEDANCE_SCOPES = {
    "none",
    "eos_capex_only",
    "all_km_dependent",
}
PIPELINE_EOS_STACK_TECHNOLOGIES = {
    "CO2_PIPE",
    "GSL_PIPE",
    "H2_PIPE",
    "METOH_PIPE",
}
MODEL_SECTIONS = {
    "time",
    "finance",
    "emissions",
    "storage",
    "synthetic_gasoline",
    "conventional_gasoline",
    "h2_production",
    "methanol_production",
    "basemap",
    "transport_modes",
    "pipeline_costs",
}
SCENARIO_ID_PATTERN = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,18}[a-z0-9])?$"
)


def normalize_pipeline_form(value):
    """Read legacy scenario and matrix settings using the current form name."""
    return "piecewise-linear" if value == "concave" else value


def validate_row_cost_options(raw: dict) -> dict:
    """Normalize the independent ROW savings and spatial-penalty policies.

    ``raw`` is the pipeline-costs table. Missing ROW fields receive defaults;
    the returned dictionary contains a validated mode, penalty policy,
    floating-point CAPEX multiplier and tuple of supported technologies.
    The multiplier must lie in ``(0, 1]`` even when another mode is selected.
    Invalid or duplicate choices raise ``ValueError``. No input is modified
    and no costs are calculated here.
    """
    mode = raw.get("row_cost_model", "none")
    policy = raw.get("row_penalty_policy", "retain")
    multiplier = raw.get("row_capex_multiplier", 0.7)
    techs = raw.get("row_technologies", sorted(PIPELINE_EOS_STACK_TECHNOLOGIES))
    if mode not in {"none", "no_row_curve", "multiplier"}:
        raise ValueError("pipeline_costs.row_cost_model must be none, no_row_curve or multiplier")
    if policy not in {"retain", "override"}:
        raise ValueError("pipeline_costs.row_penalty_policy must be retain or override")
    if isinstance(multiplier, bool) or not isinstance(multiplier, (float, int)) or not math.isfinite(multiplier) or not 0 < multiplier <= 1:
        raise ValueError("pipeline_costs.row_capex_multiplier must be in (0, 1]")
    if not isinstance(techs, list) or not techs or any(not isinstance(t, str) or t not in PIPELINE_EOS_STACK_TECHNOLOGIES for t in techs) or len(set(techs)) != len(techs):
        raise ValueError("pipeline_costs.row_technologies must be unique supported pipeline technologies")
    return dict(row_cost_model=mode, row_penalty_policy=policy,
                row_capex_multiplier=float(multiplier), row_technologies=tuple(techs))


@dataclass(frozen=True)
class ModelTimeConfig:
    """Single optimization-period boundaries, expressed as integer years.

    ``start_year`` is the period label and ``end_year`` is exclusive. Their
    difference is the duration used to translate cumulative policy targets
    into annual model constraints; it does not create multiple solve periods.
    """

    start_year: int
    end_year: int

    @property
    def period_years(self) -> int:
        """Return the duration of the single optimization period."""

        return self.end_year - self.start_year


@dataclass(frozen=True)
class ModelFinanceConfig:
    """Real discount and default loan rates supplied to Gold.

    Both fields are fractions, so ``0.03`` means three percent. The loader
    requires rates in ``[0, 1)``. Financing is encoded for TEMOA rather than
    folded into the engineering pipeline investment observations.
    """

    global_discount_rate: float
    default_loan_rate: float


@dataclass(frozen=True)
class ModelEmissionsConfig:
    """Annual facility-carbon projection and optional atmospheric pricing.

    ``projection_method`` selects how Silver observations are represented in
    the modeled year. ``price_per_tonne`` is CAD2020 per tonne of released
    facility-origin CO2e. ``fallback_gasoline_emission_factor`` expresses
    tonnes CO2e per tonne of conventional gasoline for the optional fallback
    accounting route. The policy controls whether pricing is active.
    """

    projection_method: str
    policy: str = "none"
    price_per_tonne: float = 0.0
    fallback_gasoline_emission_factor: float = 0.0


@dataclass(frozen=True)
class ModelStorageConfig:
    """Optional minimum geological-injection target for the model horizon.

    ``minimum_cumulative_activity`` is tonnes CO2e across the complete period;
    ``point_source_fraction`` is a fraction of included point-source emissions.
    ``requirement`` chooses which, if either, is enforced. These targets do
    not themselves establish whole-system net-zero emissions or injectivity.
    """

    requirement: str
    minimum_cumulative_activity: float
    point_source_fraction: float = 0.0


@dataclass(frozen=True)
class ModelBasemapConfig:
    """Resolution selected from the Silver basemaps generated by a build profile.

    Attributes
    ----------
    grid_type : str
        Basemap grid family to select from: ``"geographic"`` (EPSG:4326,
        decimal degrees) or ``"projected"`` (EPSG:3347, kilometres).
    resolution : float
        Resolution value, in the selected grid family's native unit, that must
        exactly match a resolution actually generated for the active build
        profile's Silver basemaps.
    """

    grid_type: str
    resolution: float


@dataclass(frozen=True)
class ModelTransportModesConfig:
    """Select transport representations without changing Silver evidence.

    Road, pipeline and transmission switches control their Gold technologies
    and exchange processes. ``disabled_technologies`` removes individual
    registered technologies in addition to those master switches. Electricity
    transmission defaults to disabled; local generation remains available.
    """

    roads_enabled: bool
    pipelines_enabled: bool
    disabled_technologies: tuple[str, ...] = ()
    transmission_enabled: bool = False


@dataclass(frozen=True)
class ModelPipelineCostsConfig:
    """Gold pipeline CAPEX, operating-distance and capacity-curve policies.

    ``impedance_scope`` selects which cost tables use weighted kilometres.
    ``eos_stack_counts`` tiles each technology's economies-of-scale (EOS)
    capacity curve. ROW eligibility comes from Silver evidence:
    ``row_cost_model`` chooses component-derived or multiplier savings,
    ``row_penalty_policy`` retains or overrides other CAPEX penalties, and
    ``row_technologies`` limits the affected technologies. The two savings
    modes never stack, and the ROW policy does not change OPEX distances.
    """

    impedance_scope: str
    eos_stack_counts: dict[str, int]
    capex_form: str = "piecewise-linear"
    capex_segments: int = 5
    h2_fixed_om_form: str = "linear"
    h2_fixed_om_segments: int = 3
    penalty_profile: str = "legacy_reference_v1"
    row_cost_model: str = "none"
    row_penalty_policy: str = "retain"
    row_capex_multiplier: float = 0.7
    row_technologies: tuple[str, ...] = ("CO2_PIPE", "GSL_PIPE", "H2_PIPE", "METOH_PIPE")


@dataclass(frozen=True)
class ModelScenarioConfig:
    """Identity of the overlay whose effective settings are encoded in Gold.

    ``scenario_id`` participates in artifact naming; ``description`` explains
    the case in manifests. ``source_path`` is absent when only global defaults
    were loaded. This record identifies configuration, not a solved run.
    """

    scenario_id: str
    description: str
    source_path: Path | None


@dataclass(frozen=True)
class H2ProductionConfig:
    """One production technology with independent investment and scale cases."""
    form: str = "linear"
    level: str = "middle"
    shape: str = "ALK"
    segments: int = 8
    maximum_mw: float = 1000.0

    def __post_init__(self):
        for key, choices in {
            "form": ("linear", "piecewise-linear"),
            "level": ("low", "middle", "high"),
            "shape": ("ALK", "PEM"),
        }.items():
            if getattr(self, key) not in choices:
                raise ValueError(f"[h2_production].{key} must be one of {choices}")
        if type(self.segments) is not int or self.segments < 2:
            raise ValueError("[h2_production].segments must be an integer of at least 2")
        if (type(self.maximum_mw) not in (float, int) or not math.isfinite(self.maximum_mw)
                or self.maximum_mw <= 20):
            raise ValueError("[h2_production].maximum_mw must exceed 20 MW")


@dataclass(frozen=True)
class MethanolProductionConfig:
    """Synthesis technology, independent of hydrogen and transport choices."""
    form: str = "piecewise-linear"
    segments: int = 5

    def __post_init__(self):
        if self.form not in ("linear", "piecewise-linear"):
            raise ValueError("[methanol_production].form must be linear or piecewise-linear")
        if type(self.segments) is not int or self.segments < 4:
            raise ValueError("[methanol_production].segments must be an integer of at least 4")


@dataclass(frozen=True)
class ModelConfig:
    """Validated non-spatial inputs shared by Gold construction and diagnostics.

    The grouped records describe time, financing, carbon policies, selected
    basemap, transport and pipeline costs. Source and scenario paths preserve
    provenance. The synthetic-gasoline requirement is a national mass fraction
    in ``[0, 1]``; the conventional-price configuration points to separately
    prepared Silver evidence. Construct this through ``load_model_config``
    rather than bypassing its validation with ad hoc dictionaries.
    """

    time: ModelTimeConfig
    finance: ModelFinanceConfig
    emissions: ModelEmissionsConfig
    storage: ModelStorageConfig
    basemap: ModelBasemapConfig
    transport_modes: ModelTransportModesConfig
    pipeline_costs: ModelPipelineCostsConfig
    scenario: ModelScenarioConfig
    source_path: Path
    synthetic_gasoline_minimum_national_share: float = 0.0
    h2_production: H2ProductionConfig = H2ProductionConfig()
    methanol_production: MethanolProductionConfig = MethanolProductionConfig()
    conventional_gasoline_silver_config: str = "config/canoe_fuel/silver.toml"


def _require_rate(table: dict, key: str, section: str) -> float:
    value = require_number(table, key, section)
    if not 0 <= value < 1:
        raise ValueError(f"[{section}].{key} must satisfy 0 <= rate < 1.")
    return value


def _require_nonnegative_number(table: dict, key: str, section: str) -> float:
    value = require_number(table, key, section)
    if value < 0:
        raise ValueError(f"[{section}].{key} must be nonnegative.")
    return value


def _require_positive_number(table: dict, key: str, section: str) -> float:
    value = require_number(table, key, section)
    if value <= 0:
        raise ValueError(f"[{section}].{key} must be greater than 0.")
    return value


def _apply_scenario_overrides(
    base: dict,
    scenario_path: Path,
) -> tuple[dict, ModelScenarioConfig]:
    """Overlay validated scenario fields onto global model defaults."""

    if not scenario_path.is_file():
        raise FileNotFoundError(f"Model scenario not found: {scenario_path}")

    with scenario_path.open("rb") as scenario_file:
        scenario_raw = tomllib.load(scenario_file)

    unknown_sections = set(scenario_raw) - (MODEL_SECTIONS | {"scenario"})
    if unknown_sections:
        raise ValueError(
            "Scenario contains unsupported sections: "
            f"{sorted(unknown_sections)}."
        )

    identity = require_table(scenario_raw, "scenario")
    unknown_identity_keys = set(identity) - {"id", "description"}
    if unknown_identity_keys:
        raise ValueError(
            "[scenario] contains unsupported settings: "
            f"{sorted(unknown_identity_keys)}."
        )

    scenario_id = identity.get("id")
    if not isinstance(scenario_id, str) or not SCENARIO_ID_PATTERN.fullmatch(
        scenario_id
    ):
        raise ValueError(
            "[scenario].id must contain 1-20 lowercase letters, numbers, or "
            "hyphens, and must start and end with a letter or number."
        )
    description = identity.get("description", "")
    if not isinstance(description, str):
        raise ValueError("[scenario].description must be a string.")

    effective = deepcopy(base)
    for section in MODEL_SECTIONS:
        if section not in scenario_raw:
            continue
        overrides = scenario_raw[section]
        if not isinstance(overrides, dict):
            raise ValueError(f"Scenario section [{section}] must be a table.")
        unknown_keys = set(overrides) - set(require_table(base, section))
        if unknown_keys:
            raise ValueError(
                f"Scenario [{section}] contains unsupported settings: "
                f"{sorted(unknown_keys)}."
            )
        for key, value in overrides.items():
            base_value = effective[section].get(key)
            if isinstance(base_value, dict) and isinstance(value, dict):
                unknown_nested_keys = set(value) - set(base_value)
                if unknown_nested_keys:
                    raise ValueError(
                        f"Scenario [{section}].{key} contains unsupported "
                        f"settings: {sorted(unknown_nested_keys)}."
                    )
                base_value.update(value)
            else:
                effective[section][key] = value

    return effective, ModelScenarioConfig(
        scenario_id=scenario_id,
        description=description.strip(),
        source_path=scenario_path,
    )


def load_model_config(
    config_path: Path | str,
    scenario_path: Path | str | None = None,
) -> ModelConfig:
    """Load and validate the non-spatial settings used to construct Gold.

    Parameters
    ----------
    config_path : Path or str
        Global defaults, normally ``registry/model.toml``. Paths are expanded
        and resolved against the current working directory.
    scenario_path : Path or str, optional
        Scenario TOML applied over the defaults. Nested tables are merged;
        replacement values such as technology lists come from the scenario.

    Returns
    -------
    ModelConfig
        Frozen configuration records containing effective policy, transport,
        time, finance and scenario identity values, with resolved source paths.

    Raises
    ------
    FileNotFoundError
        A requested configuration file does not exist.
    ValueError
        A section, scenario identity, value or policy combination is invalid.

    Notes
    -----
    This reads configuration only. It does not rebuild Silver, create a
    database or invoke TEMOA. Gold records these effective settings in its
    manifest so that a scenario can be interpreted independently of the UI.
    """

    config_path = Path(config_path).expanduser().resolve()
    if not config_path.is_file():
        raise FileNotFoundError(f"Model registry configuration not found: {config_path}")

    with config_path.open("rb") as config_file:
        raw = tomllib.load(config_file)

    # Make the optional setting available to overlays of older defaults files.
    require_table(raw, "transport_modes").setdefault("disabled_technologies", [])
    require_table(raw, "transport_modes").setdefault("transmission_enabled", False)
    require_table(raw, "storage").setdefault("point_source_fraction", 0.0)
    require_table(raw, "pipeline_costs").setdefault("penalty_profile", "legacy_reference_v1")
    for field in ("capex_form", "capex_segments", "h2_fixed_om_form", "h2_fixed_om_segments"):
        raw["pipeline_costs"].setdefault(field, getattr(ModelPipelineCostsConfig, field))
    raw.setdefault("methanol_production", {})
    methanol = require_table(raw, "methanol_production")
    if set(methanol) - vars(MethanolProductionConfig()).keys():
        raise ValueError("Unsupported settings in [methanol_production]")
    for key, value in vars(MethanolProductionConfig()).items():
        methanol.setdefault(key, value)
    production = raw.setdefault("h2_production", {})
    require_table(raw, "h2_production")
    if "scenario" in production:
        raise ValueError("Remove [h2_production].scenario. Silver uses IEA 2025 only.")
    for key, value in vars(H2ProductionConfig()).items():
        production.setdefault(key, value)
    raw.setdefault("synthetic_gasoline", {"minimum_national_share": 0.0})
    raw.setdefault("conventional_gasoline", {"silver_config": "config/canoe_fuel/silver.toml"})

    if scenario_path is None:
        scenario = ModelScenarioConfig(
            scenario_id="defaults",
            description="Global model defaults without a scenario overlay",
            source_path=None,
        )
    else:
        resolved_scenario_path = Path(scenario_path).expanduser().resolve()
        raw, scenario = _apply_scenario_overrides(
            raw,
            resolved_scenario_path,
        )

    time_raw = require_table(raw, "time")
    gasoline_config = require_table(raw, "conventional_gasoline").get("silver_config")
    if not isinstance(gasoline_config, str) or not gasoline_config.strip():
        raise ValueError("[conventional_gasoline].silver_config must be a non-empty path.")
    synthetic_share = require_number(require_table(raw, "synthetic_gasoline"), "minimum_national_share", "synthetic_gasoline")
    if not math.isfinite(synthetic_share) or not 0 <= synthetic_share <= 1:
        raise ValueError("[synthetic_gasoline].minimum_national_share must be finite and between 0 and 1.")
    finance_raw = require_table(raw, "finance")
    emissions_raw = require_table(raw, "emissions")
    storage_raw = require_table(raw, "storage")
    basemap_raw = require_table(raw, "basemap")
    transport_modes_raw = require_table(raw, "transport_modes")
    disabled_technologies = transport_modes_raw["disabled_technologies"]
    if not isinstance(disabled_technologies, list) or any(
        not isinstance(tech, str) or not tech.strip()
        for tech in disabled_technologies
    ):
        raise ValueError(
            "[transport_modes].disabled_technologies must be an array of "
            "non-empty technology names."
        )
    if len(set(disabled_technologies)) != len(disabled_technologies):
        raise ValueError("[transport_modes].disabled_technologies contains duplicates.")
    pipeline_costs_raw = require_table(raw, "pipeline_costs")

    start_year = require_int(time_raw, "start_year", "time")
    end_year = require_int(time_raw, "end_year", "time")
    if end_year <= start_year:
        raise ValueError("[time].end_year must be greater than [time].start_year.")

    projection_method = emissions_raw.get("projection_method")
    if projection_method not in SUPPORTED_EMISSIONS_PROJECTION_METHODS:
        raise ValueError(
            "[emissions].projection_method must be one of "
            f"{sorted(SUPPORTED_EMISSIONS_PROJECTION_METHODS)}."
        )

    emissions_policy = emissions_raw.get("policy", "none")
    if emissions_policy not in {"none", "emissions_price"}:
        raise ValueError("[emissions].policy must be 'none' or 'emissions_price'.")
    emission_values = {}
    for key in ["price_per_tonne", "fallback_gasoline_emission_factor"]:
        number = require_number({key: emissions_raw.get(key, 0)}, key, "emissions")
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"[emissions].{key} must be finite and nonnegative.")
        emission_values[key] = number
    if emissions_policy == "none" and any(emission_values.values()):
        raise ValueError("[emissions] price and fallback factor must be 0 when policy is 'none'.")

    requirement = storage_raw.get("requirement")
    if requirement not in SUPPORTED_STORAGE_REQUIREMENTS:
        raise ValueError(
            "[storage].requirement must be one of "
            f"{sorted(SUPPORTED_STORAGE_REQUIREMENTS)}."
        )
    minimum_cumulative_activity = _require_nonnegative_number(
        storage_raw,
        "minimum_cumulative_activity",
        "storage",
    )
    point_source_fraction = require_number(storage_raw, "point_source_fraction", "storage")
    if not math.isfinite(point_source_fraction) or not 0 <= point_source_fraction <= 1:
        raise ValueError("[storage].point_source_fraction must be finite and between 0 and 1.")
    if requirement != "minimum_cumulative_activity" and minimum_cumulative_activity != 0:
        raise ValueError(
            "[storage].minimum_cumulative_activity must be 0 unless the requirement "
            "is 'minimum_cumulative_activity'."
        )
    if requirement == "minimum_cumulative_activity" and minimum_cumulative_activity <= 0:
        raise ValueError(
            "[storage].minimum_cumulative_activity must be greater than 0 when "
            "the requirement is 'minimum_cumulative_activity'."
        )
    if requirement == "minimum_point_source_fraction":
        if point_source_fraction <= 0:
            raise ValueError("[storage].point_source_fraction must be greater than 0 for a fractional target.")
    elif point_source_fraction != 0:
        raise ValueError("[storage].point_source_fraction must be 0 unless using minimum_point_source_fraction.")

    basemap_grid_type = basemap_raw.get("grid_type")
    if basemap_grid_type not in SUPPORTED_BASEMAP_GRID_TYPES:
        raise ValueError(
            "[basemap].grid_type must be one of "
            f"{sorted(SUPPORTED_BASEMAP_GRID_TYPES)}."
        )
    basemap_resolution = _require_positive_number(
        basemap_raw,
        "resolution",
        "basemap",
    )

    impedance_scope_raw = pipeline_costs_raw.get("impedance_scope")
    if impedance_scope_raw not in SUPPORTED_PIPELINE_IMPEDANCE_SCOPES:
        raise ValueError(
            "[pipeline_costs].impedance_scope must be one of "
            f"{sorted(SUPPORTED_PIPELINE_IMPEDANCE_SCOPES)}."
        )
    impedance_scope = impedance_scope_raw
    penalty_profile = pipeline_costs_raw.get("penalty_profile", "legacy_reference_v1")
    if not isinstance(penalty_profile, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", penalty_profile):
        raise ValueError("[pipeline_costs].penalty_profile must be a named penalty registry profile.")

    for key in ("capex_form", "h2_fixed_om_form"):
        pipeline_costs_raw[key] = normalize_pipeline_form(pipeline_costs_raw[key])
        if pipeline_costs_raw[key] not in ("linear", "piecewise-linear"):
            raise ValueError(f"pipeline_costs.{key} must be linear or piecewise-linear")
    eos_stack_counts_raw = pipeline_costs_raw.get("eos_stack_counts")
    if not isinstance(eos_stack_counts_raw, dict):
        raise ValueError(
            "[pipeline_costs].eos_stack_counts must be a table."
        )
    configured_stack_techs = set(eos_stack_counts_raw)
    if configured_stack_techs != PIPELINE_EOS_STACK_TECHNOLOGIES:
        missing = sorted(
            PIPELINE_EOS_STACK_TECHNOLOGIES - configured_stack_techs
        )
        unknown = sorted(
            configured_stack_techs - PIPELINE_EOS_STACK_TECHNOLOGIES
        )
        raise ValueError(
            "[pipeline_costs].eos_stack_counts must define exactly the "
            "supported pipeline technologies. "
            f"Missing: {missing}; unsupported: {unknown}."
        )
    eos_stack_counts = {
        tech: require_int(
            eos_stack_counts_raw,
            tech,
            "pipeline_costs.eos_stack_counts",
            minimum=1,
        )
        for tech in sorted(PIPELINE_EOS_STACK_TECHNOLOGIES)
    }

    return ModelConfig(
        h2_production=H2ProductionConfig(**raw["h2_production"]),
        methanol_production=MethanolProductionConfig(**raw["methanol_production"]),
        conventional_gasoline_silver_config=gasoline_config.strip(),
        synthetic_gasoline_minimum_national_share=synthetic_share,
        time=ModelTimeConfig(start_year=start_year, end_year=end_year),
        finance=ModelFinanceConfig(
            global_discount_rate=_require_rate(
                finance_raw,
                "global_discount_rate",
                "finance",
            ),
            default_loan_rate=_require_rate(
                finance_raw,
                "default_loan_rate",
                "finance",
            ),
        ),
        emissions=ModelEmissionsConfig(
            projection_method=projection_method,
            policy=emissions_policy,
            **emission_values,
        ),
        storage=ModelStorageConfig(
            requirement=requirement,
            minimum_cumulative_activity=minimum_cumulative_activity,
            point_source_fraction=point_source_fraction,
        ),
        basemap=ModelBasemapConfig(
            grid_type=basemap_grid_type,
            resolution=basemap_resolution,
        ),
        transport_modes=ModelTransportModesConfig(
            transmission_enabled=require_bool(
                transport_modes_raw, "transmission_enabled", "transport_modes",
            ),
            disabled_technologies=tuple(disabled_technologies),
            roads_enabled=require_bool(
                transport_modes_raw,
                "roads_enabled",
                "transport_modes",
            ),
            pipelines_enabled=require_bool(
                transport_modes_raw,
                "pipelines_enabled",
                "transport_modes",
            ),
        ),
        pipeline_costs=ModelPipelineCostsConfig(
            **validate_row_cost_options(pipeline_costs_raw),
            impedance_scope=impedance_scope,
            eos_stack_counts=eos_stack_counts,
            capex_form=pipeline_costs_raw["capex_form"],
            capex_segments=require_int(pipeline_costs_raw, "capex_segments", "pipeline_costs", minimum=2),
            h2_fixed_om_form=pipeline_costs_raw["h2_fixed_om_form"],
            h2_fixed_om_segments=require_int(pipeline_costs_raw, "h2_fixed_om_segments", "pipeline_costs", minimum=2),
            penalty_profile=penalty_profile,
        ),
        scenario=scenario,
        source_path=config_path,
    )
