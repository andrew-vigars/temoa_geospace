"""Silver-layer execution orchestration for Geospatial-CANOE.

This module contains the reusable execution logic for coordinating the
Geospatial-CANOE silver preprocessing layer. It is the importable implementation
used by the command-line entry point in ``scripts/build_silver.py``.

The silver workflow coordinates the transformations that convert raw and
controlled project inputs into standardized intermediate products under
``data_files/processed/``. The workflow currently includes renewable resource
processing, gasoline proxy selection, demand allocation and basemap
mapping, emissions preprocessing, hydrogen-pipeline cost processing, basemap
construction, onshore CO2 storage integration, regional adjacency, processed
road networks, and road-to-region connectivity.

Individual scientific and geospatial transformations remain implemented in
their stage-specific modules. This module owns the Silver command-line
interface and orchestration: build-profile loading, stage registration,
execution-target construction, dependency validation, external-input
validation, stage execution, workflow state, timing, and final verification.

Stage implementations are selected through ``STAGE_MODULE_NAMES`` and remain
package-native domain modules. For example, H2 cost stage C1 verifies and exports
explicitly prepared engineering tables, while C2 fits their capacity-cost curves.
Existing-gas stages build source catalogs and shared-boundary ROW evidence; the
Gold scenario later decides how that evidence affects CAPEX. Orchestration does
not itself supply the domain equations or choose the Gold cost policy.

Inputs
------
GeospatialBuildConfig
    Validated geospatial preprocessing configuration supplied by the caller.
Raw and controlled project inputs
    Files consumed by the registered silver preprocessing stages.

Outputs
-------
SilverWorkflowState
    In-memory record of completed stages, stage results, and execution history.
data_files/processed/
    Standardized silver-layer products written by the individual stage
    implementations.

Notes
-----
The silver layer does not encode the final CANOE/TEMOA SQLite database. Schema
construction remains a downstream gold-layer transformation.
"""

from __future__ import annotations

import argparse
import importlib
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from types import ModuleType
from typing import Any, Literal, TypedDict, cast

from geocanoe.config import (
    GeospatialBuildConfig,
    load_geospatial_build_config,
    print_build_config,
)
from geocanoe.paths import find_project_root
from geocanoe.registry.geospatial_sources import GeospatialSourceRegistry
from geocanoe.registry.pipeline_impedance import PipelinePenaltyRegistry

# =============================================================================
# Project discovery and import path
# =============================================================================

PROJECT_ROOT = find_project_root()
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
DATA_FILES = PROJECT_ROOT / "data_files"
CONFIG_DIR = PROJECT_ROOT / "config"


# =============================================================================
# Workflow type definitions
# =============================================================================

StageMethod = Literal["function", "script"]
StageCallable = Callable[..., Any]


class ExternalInputCheck(TypedDict):
    """One external-input validation result.

    Attributes
    ----------
    stage : str
        Silver stage that consumes the external input.
    input : str
        Human-readable name of the required input.
    path : Path
        Expected input file or directory path.
    status : str
        Validation status, such as ``"found"``, ``"missing"``, or ``"invalid"``.
    details : str | None
        Optional explanation for a missing or invalid result.
    """

    stage: str
    input: str
    path: Path
    status: str
    details: str | None


class WorkflowHistoryRecord(TypedDict):
    """Execution record for one attempted silver stage.

    Attributes
    ----------
    stage : str
        Canonical stage name.
    status : str
        Final stage status, either ``"completed"`` or ``"failed"``.
    elapsed_seconds : float
        Wall-clock execution duration in seconds.
    exception_type : str | None
        Exception class name when execution failed, otherwise ``None``.
    exception_message : str | None
        Exception message when execution failed, otherwise ``None``.
    """

    stage: str
    status: str
    elapsed_seconds: float
    exception_type: str | None
    exception_message: str | None


@dataclass(frozen=True)
class FunctionExecutor:
    """Execution definition for an in-process silver stage.

    Attributes
    ----------
    callable : StageCallable
        Stage function invoked by the silver workflow.
    pass_config : bool, default=True
        Whether to pass the loaded geospatial build profile to ``callable``.
        Config-independent stages use their own canonical project paths and are
        invoked without arguments.
    """

    callable: StageCallable
    pass_config: bool = True
    method: StageMethod = "function"


@dataclass(frozen=True)
class ScriptExecutor:
    """Execution definition for an isolated silver-stage script.

    Attributes
    ----------
    path : Path
        Path to the standalone Python script.
    arguments : tuple[str, ...]
        Additional command-line arguments passed after the script path.
    """

    path: Path
    arguments: tuple[str, ...] = ()
    method: StageMethod = "script"


StageExecutor = FunctionExecutor | ScriptExecutor


@dataclass(frozen=True)
class SilverWorkflowDefinition:
    """Validated registry describing the complete silver workflow.

    Attributes
    ----------
    stage_order : tuple[str, ...]
        Canonical dependency-compatible order in which stages are run.
    stage_modules : Mapping[str, str]
        Imported module name associated with each stage.
    dependencies : Mapping[str, tuple[str, ...]]
        Upstream silver-stage dependencies for each registered stage.
    external_dependencies : Mapping[str, tuple[str, ...]]
        Human-readable raw or controlled inputs produced outside this workflow.
    executors : Mapping[str, StageExecutor]
        Execution strategy and target for each stage.
    """

    stage_order: tuple[str, ...]
    stage_modules: Mapping[str, str]
    dependencies: Mapping[str, tuple[str, ...]]
    external_dependencies: Mapping[str, tuple[str, ...]]
    executors: Mapping[str, StageExecutor]


@dataclass
class SilverWorkflowState:
    """Mutable state accumulated during one orchestrated silver build.

    Attributes
    ----------
    completed_stages : set[str]
        Stages that completed successfully during the current workflow state.
    stage_results : dict[str, Any]
        Return values from function stages and ``CompletedProcess`` records from
        script stages, keyed by stage name.
    history : list[WorkflowHistoryRecord]
        Ordered execution history containing stage status, timing, and exception
        metadata.
    """

    completed_stages: set[str]
    stage_results: dict[str, Any]
    history: list[WorkflowHistoryRecord]

    @classmethod
    def empty(cls) -> SilverWorkflowState:
        """Create an empty workflow state container.

        Returns
        -------
        SilverWorkflowState
            New state with no completed stages, results, or history records.
        """

        return cls(completed_stages=set(), stage_results={}, history=[])

    def reset(self) -> None:
        """Clear all completion markers, results, and history records.

        Returns
        -------
        None
        """

        self.completed_stages.clear()
        self.stage_results.clear()
        self.history.clear()


# =============================================================================
# Canonical workflow registration
# =============================================================================

STAGE_MODULE_NAMES = {
    "existing_ng_pipelines": "geocanoe.geospatial.existing_ng_row",
    "existing_ng_row": "geocanoe.geospatial.existing_ng_row",
    "atb_subset": "geocanoe.preprocessing.atb",
    "fuel_supply": "geocanoe.preprocessing.fuel_supply",
    "gasoline_proxies": "geocanoe.preprocessing.gasoline_demand",
    "gasoline_demand": "geocanoe.preprocessing.gasoline_demand",
    "gasoline_basemap": "geocanoe.preprocessing.gasoline_demand",
    "emissions": "geocanoe.emissions.facilities",
    "h2_pipeline_costs": "geocanoe.costs.pipelines.h2.capacity_costs",
    "h2_pipeline_cost_models": "geocanoe.costs.pipelines.h2.cost_models",
    "h2_production_costs": "geocanoe.costs.production.h2.silver",
    "co2_pipeline_costs": "geocanoe.costs.pipelines.co2.silver",
    "basemaps": "geocanoe.geospatial.basemaps",
    "aboriginal_lands": "geocanoe.geospatial.aboriginal_lands",
    "population_impedance": "geocanoe.geospatial.population_impedance",
    "hydrography": "geocanoe.geospatial.hydrography",
    "nhn_impedance": "geocanoe.geospatial.nhn_impedance",
    "pipeline_edge_impedance": "geocanoe.geospatial.pipeline_edge_impedance",
    "co2_storage": "geocanoe.geospatial.co2_storage",
    "adjacency": "geocanoe.geospatial.adjacency",
    "roads": "geocanoe.geospatial.roads",
    "road_connectivity": "geocanoe.geospatial.road_connectivity",
    "renewables_atlite": "geocanoe.preprocessing.renewables",
}

SILVER_STAGE_ORDER = (
    "atb_subset",
    "fuel_supply",
    "gasoline_proxies",
    "gasoline_demand",
    "emissions",
    "h2_pipeline_costs",
    "h2_pipeline_cost_models",
    "h2_production_costs",
    "co2_pipeline_costs",
    "roads",
    "basemaps",
    "gasoline_basemap",
    "existing_ng_pipelines",
    "aboriginal_lands",
    "population_impedance",
    "hydrography",
    "nhn_impedance",
    "co2_storage",
    "adjacency",
    "existing_ng_row",
    "pipeline_edge_impedance",
    "road_connectivity",
    "renewables_atlite",
)

SILVER_STAGE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "existing_ng_pipelines": ("basemaps",),
    "existing_ng_row": ("existing_ng_pipelines", "adjacency"),
    "atb_subset": (),
    "fuel_supply": (),
    "gasoline_proxies": (),
    "gasoline_demand": ("gasoline_proxies",),
    "gasoline_basemap": ("gasoline_demand", "basemaps"),
    "emissions": (),
    "h2_pipeline_costs": (),
    "h2_pipeline_cost_models": ("h2_pipeline_costs",),
    "h2_production_costs": (),
    "co2_pipeline_costs": (),
    "basemaps": ("roads",),
    "aboriginal_lands": ("basemaps",),
    "population_impedance": ("basemaps",),
    "hydrography": ("basemaps",),
    "nhn_impedance": ("hydrography",),
    "co2_storage": ("basemaps",),
    "adjacency": ("basemaps",),
    "pipeline_edge_impedance": (
        "adjacency",
        "aboriginal_lands",
        "population_impedance",
        "nhn_impedance",
    ),
    "roads": (),
    "road_connectivity": ("basemaps", "adjacency", "roads"),
    "renewables_atlite": ("basemaps", "atb_subset"),
}

EXTERNAL_INPUT_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "existing_ng_pipelines": ("verified manual GEM Bronze package",),
    "existing_ng_row": (),
    "atb_subset": ("verified ATB Bronze source and selection config",),
    "fuel_supply": ("verified EIA Bronze and controlled economic/physical inputs",),
    "emissions": (
        "raw emissions CSV",
        "raw emissions GeoJSON",
    ),
    "h2_pipeline_costs": ("H2 Python engineering model TOML assumptions",),
    "h2_pipeline_cost_models": (),
    "h2_production_costs": ("verified H2 production costs",),
    "co2_pipeline_costs": ("verified CO2 engineering observations",),
    "basemaps": ("raw provincial boundary shapefile",),
    "aboriginal_lands": (
        "pipeline penalty registry",
        "geospatial source registry",
        "registered Bronze Aboriginal Lands shapefile",
        "registered Aboriginal Lands metadata XML",
        "registered Aboriginal Lands acquisition manifest",
    ),
    "population_impedance": (
        "pipeline penalty registry",
        "geospatial source registry",
        "registered Bronze DA boundaries",
        "registered Bronze DA population table",
        "registered Bronze population-centre boundaries",
    ),
    "hydrography": (
        "geospatial source registry",
        "registered Bronze NHN GeoPackage",
        "registered NHN metadata XML",
        "registered NHN acquisition manifest",
    ),
    "nhn_impedance": ("pipeline penalty registry",),
    "gasoline_proxies": (
        "registered Bronze population-centre boundaries",
        "registered Bronze DA boundaries and population",
        "controlled supply-anchor registry when hybrid selection is enabled",
    ),
    "gasoline_demand": ("registered Bronze provincial fuel-sales table",),
    "gasoline_basemap": (),
    "co2_storage": ("acquired CanCO2 unified-storage GeoPackage",),
    "adjacency": (),
    "pipeline_edge_impedance": (),
    "roads": ("raw provincial and territorial NRN GeoPackages",),
    "road_connectivity": (),
    "renewables_atlite": (
        "verified ERA5 national Bronze",
        "ATB selected source and subset",
        "renewable technology crosswalk and physical resources",
    ),
}


# =============================================================================
# Console helpers
# =============================================================================


def print_header(title: str, character: str = "=") -> None:
    """Print a formatted console section heading.

    Parameters
    ----------
    title : str
        Heading text to print.
    character : str, default="="
        Single-character separator used above and below the heading.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If ``character`` does not contain exactly one character.
    """

    if len(character) != 1:
        raise ValueError("Header separator must contain exactly one character.")

    print("\n" + character * 78)
    print(title)
    print(character * 78)


# =============================================================================
# Module loading and executor construction
# =============================================================================


def import_stage_modules(
    module_names: Mapping[str, str],
) -> dict[str, ModuleType]:
    """Import every module registered in the silver workflow.

    All imports are attempted so the resulting error reports every unavailable
    stage module rather than stopping at the first failure. Successfully imported
    modules are returned under their canonical stage names.

    Parameters
    ----------
    module_names : Mapping[str, str]
        Mapping from canonical silver-stage names to importable module names.

    Returns
    -------
    dict[str, ModuleType]
        Imported modules keyed by canonical stage name.

    Raises
    ------
    ImportError
        If one or more registered stage modules cannot be imported.
    """

    imported_modules: dict[str, ModuleType] = {}
    failures: list[str] = []

    print_header("Silver-stage module imports")

    for stage_name, module_name in module_names.items():
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:  # Imports may raise dependency-specific errors.
            status = f"failed: {type(exc).__name__}: {exc}"
            failures.append(f"{stage_name} ({module_name}): {status}")
        else:
            imported_modules[stage_name] = module
            status = "imported"

        print(f"{stage_name:<25}{status:<45}{module_name}")

    print("\nImport summary")
    print("-" * 78)
    print(f"Configured modules: {len(module_names):,}")
    print(f"Imported modules:   {len(imported_modules):,}")
    print(f"Import failures:    {len(failures):,}")

    if failures:
        raise ImportError(
            "One or more silver-stage modules could not be imported:\n  - "
            + "\n  - ".join(failures)
        )

    return imported_modules


def require_stage_callable(
    module: ModuleType,
    callable_name: str,
    stage_name: str,
) -> StageCallable:
    """Return and validate a stage function exposed by an imported module.

    Parameters
    ----------
    module : ModuleType
        Imported stage module expected to expose the requested function.
    callable_name : str
        Attribute name of the required stage function.
    stage_name : str
        Canonical stage name used in validation error messages.

    Returns
    -------
    StageCallable
        Validated callable stage function.

    Raises
    ------
    AttributeError
        If the module does not expose ``callable_name``.
    TypeError
        If the exposed attribute is not callable.
    """

    stage_callable = getattr(module, callable_name, None)

    if stage_callable is None:
        raise AttributeError(
            f"Stage {stage_name!r} module {module.__name__!r} does not expose "
            f"{callable_name!r}."
        )

    if not callable(stage_callable):
        raise TypeError(
            f"Stage {stage_name!r} attribute {callable_name!r} is not callable."
        )

    return stage_callable


def build_stage_executors(
    stage_modules: Mapping[str, ModuleType],
) -> dict[str, StageExecutor]:
    """Construct the canonical execution registry for all silver stages.

    Function executors are resolved from imported stage modules. Script executors
    point to the existing standalone scripts and intentionally receive no extra
    command-line arguments because those scripts use their own canonical input and
    output paths.

    Parameters
    ----------
    stage_modules : Mapping[str, ModuleType]
        Imported modules keyed by canonical stage name.

    Returns
    -------
    dict[str, StageExecutor]
        Stage executor definitions keyed by canonical stage name.
    """

    return {
        "existing_ng_pipelines": FunctionExecutor(require_stage_callable(stage_modules["existing_ng_pipelines"], "build_pipeline_catalog", "existing_ng_pipelines")),
        "existing_ng_row": FunctionExecutor(require_stage_callable(stage_modules["existing_ng_row"], "build_row_graphs", "existing_ng_row")),
        "atb_subset": FunctionExecutor(
            require_stage_callable(stage_modules["atb_subset"], "run_atb_subset_build", "atb_subset")
        ),
        "fuel_supply": FunctionExecutor(
            require_stage_callable(stage_modules["fuel_supply"], "run_fuel_supply_build", "fuel_supply"),
            pass_config=False,
        ),
        "emissions": FunctionExecutor(
            require_stage_callable(
                stage_modules["emissions"],
                "run_emissions_build",
                "emissions",
            ),
            pass_config=False,
        ),
        "h2_pipeline_costs": FunctionExecutor(
            require_stage_callable(
                stage_modules["h2_pipeline_costs"],
                "run_h2_pipeline_engineering_build",
                "h2_pipeline_costs",
            ),
            pass_config=True,
        ),
        "h2_production_costs": FunctionExecutor(
            require_stage_callable(
                stage_modules["h2_production_costs"], "build", "h2_production_costs"
            ),
            pass_config=False,
        ),
        "co2_pipeline_costs": FunctionExecutor(
            require_stage_callable(
                stage_modules["co2_pipeline_costs"], "run_co2_pipeline_build", "co2_pipeline_costs"
            ),
            pass_config=False,
        ),
        "h2_pipeline_cost_models": FunctionExecutor(
            require_stage_callable(
                stage_modules["h2_pipeline_cost_models"],
                "run_h2_pipeline_cost_model_build",
                "h2_pipeline_cost_models",
            ),
            pass_config=False,
        ),
        "renewables_atlite": FunctionExecutor(
            require_stage_callable(
                stage_modules["renewables_atlite"],
                "run_renewables_build",
                "renewables_atlite",
            )
        ),
        "basemaps": FunctionExecutor(
            require_stage_callable(
                stage_modules["basemaps"],
                "run_basemap_build",
                "basemaps",
            )
        ),
        "gasoline_proxies": FunctionExecutor(
            require_stage_callable(
                stage_modules["gasoline_proxies"],
                "run_gasoline_proxy_build",
                "gasoline_proxies",
            )
        ),
        "gasoline_demand": FunctionExecutor(
            require_stage_callable(
                stage_modules["gasoline_demand"],
                "run_gasoline_demand_build",
                "gasoline_demand",
            )
        ),
        "gasoline_basemap": FunctionExecutor(
            require_stage_callable(
                stage_modules["gasoline_basemap"],
                "run_gasoline_basemap_build",
                "gasoline_basemap",
            )
        ),
        "aboriginal_lands": FunctionExecutor(
            require_stage_callable(
                stage_modules["aboriginal_lands"],
                "run_aboriginal_lands_build",
                "aboriginal_lands",
            )
        ),
        "population_impedance": FunctionExecutor(
            require_stage_callable(
                stage_modules["population_impedance"],
                "run_population_impedance_build",
                "population_impedance",
            )
        ),
        "hydrography": FunctionExecutor(
            require_stage_callable(
                stage_modules["hydrography"],
                "run_hydrography_build",
                "hydrography",
            )
        ),
        "nhn_impedance": FunctionExecutor(
            require_stage_callable(
                stage_modules["nhn_impedance"],
                "run_nhn_impedance_build",
                "nhn_impedance",
            )
        ),
        "co2_storage": FunctionExecutor(
            require_stage_callable(
                stage_modules["co2_storage"],
                "run_co2_storage_build",
                "co2_storage",
            )
        ),
        "adjacency": FunctionExecutor(
            require_stage_callable(
                stage_modules["adjacency"],
                "run_adjacency_build",
                "adjacency",
            )
        ),
        "pipeline_edge_impedance": FunctionExecutor(
            require_stage_callable(
                stage_modules["pipeline_edge_impedance"],
                "run_pipeline_edge_impedance_build",
                "pipeline_edge_impedance",
            )
        ),
        "roads": FunctionExecutor(
            require_stage_callable(
                stage_modules["roads"],
                "run_road_build",
                "roads",
            )
        ),
        "road_connectivity": FunctionExecutor(
            require_stage_callable(
                stage_modules["road_connectivity"],
                "run_road_connectivity_build",
                "road_connectivity",
            )
        ),
    }


# =============================================================================
# Workflow-definition validation
# =============================================================================


def validate_workflow_definition(
    definition: SilverWorkflowDefinition,
) -> None:
    """Validate stage registration, dependencies, order, and execution targets.

    The validation requires every ordered stage to have a module, dependency
    entry, external-dependency entry, and executor. It rejects unknown or
    unordered registry entries, dependencies on unknown stages, dependencies that
    appear after their consumers, missing scripts, and unsupported executor
    objects.

    Parameters
    ----------
    definition : SilverWorkflowDefinition
        Workflow registry to validate before external inputs or processing are
        evaluated.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If stage registries are inconsistent or dependency order is invalid.
    TypeError
        If an executor has an unsupported type or invalid callable.
    FileNotFoundError
        If a script executor points to a missing file.
    """

    ordered = set(definition.stage_order)
    registries: dict[str, set[str]] = {
        "module registry": set(definition.stage_modules),
        "dependency registry": set(definition.dependencies),
        "external-input registry": set(definition.external_dependencies),
        "executor registry": set(definition.executors),
    }

    errors: list[str] = []

    if len(definition.stage_order) != len(ordered):
        errors.append("The canonical stage order contains duplicate stages.")

    for registry_name, registered in registries.items():
        missing = sorted(ordered - registered)
        extra = sorted(registered - ordered)

        if missing:
            errors.append(f"{registry_name} is missing stages: {missing}")
        if extra:
            errors.append(f"{registry_name} contains unordered stages: {extra}")

    unknown_dependencies = sorted(
        {
            dependency
            for dependencies in definition.dependencies.values()
            for dependency in dependencies
            if dependency not in ordered
        }
    )
    if unknown_dependencies:
        errors.append(
            f"The dependency graph references unknown stages: {unknown_dependencies}"
        )

    positions = {
        stage_name: index for index, stage_name in enumerate(definition.stage_order)
    }
    invalid_order = [
        (stage_name, dependency)
        for stage_name, dependencies in definition.dependencies.items()
        for dependency in dependencies
        if (
            stage_name in positions
            and dependency in positions
            and positions[dependency] >= positions[stage_name]
        )
    ]
    if invalid_order:
        errors.append(
            "Dependencies must precede their dependent stages: "
            + ", ".join(
                f"{stage} depends on {dependency}"
                for stage, dependency in invalid_order
            )
        )

    if errors:
        raise ValueError(
            "Invalid silver workflow definition:\n  - " + "\n  - ".join(errors)
        )

    for stage_name, executor in definition.executors.items():
        if isinstance(executor, FunctionExecutor):
            if not callable(executor.callable):
                raise TypeError(
                    f"Function executor for {stage_name!r} is not callable."
                )
        elif isinstance(executor, ScriptExecutor):
            if not executor.path.is_file():
                raise FileNotFoundError(
                    f"Script executor for {stage_name!r} does not exist: "
                    f"{executor.path}"
                )
        else:
            raise TypeError(
                f"Unsupported executor type for {stage_name!r}: "
                f"{type(executor).__name__}"
            )


def print_workflow_summary(definition: SilverWorkflowDefinition) -> None:
    """Print the validated stage order, targets, and dependencies.

    Parameters
    ----------
    definition : SilverWorkflowDefinition
        Validated workflow definition to summarize.

    Returns
    -------
    None
    """

    print_header("Silver workflow definition")

    for index, stage_name in enumerate(definition.stage_order, start=1):
        executor = definition.executors[stage_name]
        stage_dependencies = definition.dependencies[stage_name]
        external_dependencies = definition.external_dependencies[stage_name]

        if isinstance(executor, FunctionExecutor):
            execution_target = executor.callable.__name__
        else:
            execution_target = str(executor.path)

        print(f"\n{index:>2}. {stage_name}")
        print(f"    Execution method:    {executor.method}")
        print(f"    Execution target:    {execution_target}")
        print("    Silver dependencies: " + (", ".join(stage_dependencies) or "none"))
        print(
            "    External inputs:     " + (", ".join(external_dependencies) or "none")
        )

    function_count = sum(
        isinstance(executor, FunctionExecutor)
        for executor in definition.executors.values()
    )
    script_count = len(definition.executors) - function_count

    print("\nWorkflow validation complete.")
    print(f"Registered stages: {len(definition.stage_order):,}")
    print(f"Function stages:   {function_count:,}")
    print(f"Script stages:     {script_count:,}")


# =============================================================================
# External-input validation
# =============================================================================


def add_external_input_check(
    checks: list[ExternalInputCheck],
    *,
    stage_name: str,
    input_name: str,
    path: Path,
    status: str,
    details: str | None = None,
) -> None:
    """Append one structured external-input validation result.

    Parameters
    ----------
    checks : list[ExternalInputCheck]
        Validation result list to update.
    stage_name : str
        Silver stage that consumes the external input.
    input_name : str
        Human-readable input description.
    path : Path
        Expected file or directory path.
    status : str
        Validation result, such as ``"found"``, ``"missing"``, or ``"invalid"``.
    details : str | None, optional
        Additional explanation for the validation result.

    Returns
    -------
    None
    """

    checks.append(
        {
            "stage": stage_name,
            "input": input_name,
            "path": path,
            "status": status,
            "details": details,
        }
    )


def check_required_file(
    checks: list[ExternalInputCheck],
    *,
    stage_name: str,
    input_name: str,
    path: Path,
) -> None:
    """Validate and record one required external file.

    Parameters
    ----------
    checks : list[ExternalInputCheck]
        Validation result list to update.
    stage_name : str
        Silver stage that consumes the file.
    input_name : str
        Human-readable input description.
    path : Path
        Required file path.

    Returns
    -------
    None
    """

    add_external_input_check(
        checks,
        stage_name=stage_name,
        input_name=input_name,
        path=path,
        status="found" if path.is_file() else "missing",
    )


def validate_external_inputs(
    config: GeospatialBuildConfig,
    stage_modules: Mapping[str, ModuleType],
) -> list[ExternalInputCheck]:
    """Validate raw and controlled inputs consumed by silver stages.

    The validation checks for exactly one raw province-boundary shapefile,
    both emissions source files, the controlled H2 engineering TOML,
    and exactly one English NRN GeoPackage for every province
    or territory selected by the build profile.

    Parameters
    ----------
    config : GeospatialBuildConfig
        Loaded build profile defining the selected jurisdictions.
    stage_modules : Mapping[str, ModuleType]
        Imported stage modules used to resolve canonical emissions and cost input
        paths.

    Returns
    -------
    list[ExternalInputCheck]
        Complete validation report in stage and input order.

    Raises
    ------
    AttributeError
        If a stage module does not expose a path constant or helper required to
        resolve its canonical external inputs.
    FileNotFoundError
        If one or more required files are missing or ambiguous.
    """

    checks: list[ExternalInputCheck] = []
    raw_boundary_dir = DATA_FILES / "raw" / "basemaps"
    raw_boundary_paths = sorted(raw_boundary_dir.glob("*.shp"))

    if len(raw_boundary_paths) == 1:
        boundary_path = raw_boundary_paths[0]
        boundary_status = "found"
        boundary_details = None
    else:
        boundary_path = raw_boundary_dir
        boundary_status = "invalid"
        boundary_details = (
            "Expected exactly one boundary shapefile, found "
            f"{len(raw_boundary_paths)}: "
            f"{[path.name for path in raw_boundary_paths]}"
        )

    for dependent_stage in ("basemaps",):
        add_external_input_check(
            checks,
            stage_name=dependent_stage,
            input_name="raw provincial boundary shapefile",
            path=boundary_path,
            status=boundary_status,
            details=boundary_details,
        )

    gasoline_module = stage_modules["gasoline_proxies"]
    for input_name, attribute in (
        ("Bronze population-centre boundary", "POPULATION_CENTRES_PATH"),
        ("Bronze DA boundary", "DA_BOUNDARIES_PATH"),
        ("Bronze DA population table", "DA_POPULATION_PATH"),
    ):
        check_required_file(
            checks,
            stage_name="gasoline_proxies",
            input_name=input_name,
            path=Path(getattr(gasoline_module, attribute)),
        )
    if config.gasoline_demand.proxies.strategy == "supply_anchors_plus_fill":
        anchor_resolver = getattr(gasoline_module, "resolve_anchor_registry")
        check_required_file(
            checks,
            stage_name="gasoline_proxies",
            input_name="controlled gasoline supply-anchor registry",
            path=Path(anchor_resolver(config)),
        )
    check_required_file(
        checks,
        stage_name="gasoline_demand",
        input_name="Bronze provincial fuel-sales table",
        path=Path(getattr(gasoline_module, "FUEL_SALES_PATH")),
    )

    emissions_module = stage_modules["emissions"]
    raw_emissions_csv = Path(getattr(emissions_module, "CO2_CSV_PATH"))
    raw_emissions_geojson = Path(getattr(emissions_module, "CO2_JSON_PATH"))

    check_required_file(
        checks,
        stage_name="emissions",
        input_name="raw emissions CSV",
        path=raw_emissions_csv,
    )
    check_required_file(
        checks,
        stage_name="emissions",
        input_name="raw emissions GeoJSON",
        path=raw_emissions_geojson,
    )

    check_required_file(
        checks,
        stage_name="h2_pipeline_costs",
        input_name="H2 Python engineering model TOML assumptions",
        path=PROJECT_ROOT / config.h2_pipeline_costs_config,
    )

    from geocanoe.costs.pipelines.h2.engineering import load_controlled_tables
    try:
        load_controlled_tables(PROJECT_ROOT / config.h2_pipeline_costs_config)
        status, details = "found", None
    except (OSError, ValueError, KeyError) as error:
        status, details = "invalid", str(error)
    checks.append({"stage": "h2_pipeline_costs", "input": "verified fixed H2 model CSVs", "path": PROJECT_ROOT / config.h2_pipeline_costs_config,
                   "status": status, "details": details})

    plants = stage_modules["h2_production_costs"]
    try:
        plants.bronze_inputs()
        status, details = "found", None
    except (OSError, ValueError, KeyError) as error:
        status, details = "invalid", str(error)
    checks.append({"stage": "h2_production_costs", "input": "verified H2 production costs",
                   "path": plants.default_config_path(), "status": status, "details": details})

    co2 = stage_modules["co2_pipeline_costs"]
    try:
        co2.load_baseline(co2.default_config_path())
        status, details = "found", None
    except (OSError, ValueError, KeyError) as error:
        status, details = "invalid", str(error)
    checks.append({"stage": "co2_pipeline_costs", "input": "verified CO2 engineering observations",
                   "path": co2.default_config_path(), "status": status, "details": details})

    storage_module = stage_modules["co2_storage"]
    raw_storage_resolver = getattr(
        storage_module,
        "find_latest_raw_storage_gpkg",
        None,
    )
    raw_storage_dir = Path(getattr(storage_module, "RAW_CO2_STORAGE"))
    if not callable(raw_storage_resolver):
        raise AttributeError(
            "geocanoe.geospatial.co2_storage must expose "
            "find_latest_raw_storage_gpkg()."
        )
    raw_storage_resolver = cast(Callable[[Path], str | Path], raw_storage_resolver)
    try:
        raw_storage_gpkg = Path(raw_storage_resolver(raw_storage_dir))
    except FileNotFoundError as exc:
        add_external_input_check(
            checks,
            stage_name="co2_storage",
            input_name="acquired CanCO2 unified-storage GeoPackage",
            path=raw_storage_dir,
            status="missing",
            details=str(exc),
        )
    else:
        check_required_file(
            checks,
            stage_name="co2_storage",
            input_name="acquired CanCO2 unified-storage GeoPackage",
            path=raw_storage_gpkg,
        )

    if config.hydrography.enabled:
        source_registry = GeospatialSourceRegistry()
        check_required_file(
            checks,
            stage_name="hydrography",
            input_name="geospatial source registry",
            path=source_registry.path,
        )
        check_required_file(
            checks,
            stage_name="hydrography",
            input_name="registered Bronze NHN GeoPackage",
            path=source_registry.resolve_bronze_path(config.hydrography.source_id),
        )
        check_required_file(
            checks,
            stage_name="hydrography",
            input_name="registered NHN metadata XML",
            path=source_registry.resolve_metadata_path(config.hydrography.source_id),
        )
        check_required_file(
            checks,
            stage_name="hydrography",
            input_name="registered NHN acquisition manifest",
            path=source_registry.resolve_acquisition_manifest_path(
                config.hydrography.source_id
            ),
        )

    if config.pipeline_impedance.enabled:
        penalty_registry_path = Path(
            config.pipeline_impedance.penalty_registry
        ).expanduser()
        if not penalty_registry_path.is_absolute():
            penalty_registry_path = PROJECT_ROOT / penalty_registry_path
        check_required_file(
            checks,
            stage_name="aboriginal_lands",
            input_name="pipeline penalty registry",
            path=penalty_registry_path.resolve(),
        )
        penalty_registry = PipelinePenaltyRegistry(penalty_registry_path)
        penalty = penalty_registry.get_layer(
            config.pipeline_impedance.penalty_profile,
            "aboriginal_lands",
        )
        nhn_penalty = penalty_registry.get_layer(
            config.pipeline_impedance.penalty_profile,
            "nhn_waterbodies",
        )
        population_penalty = penalty_registry.get_layer(
            config.pipeline_impedance.penalty_profile,
            "population_exposure",
        )
        source_registry = GeospatialSourceRegistry()
        check_required_file(
            checks,
            stage_name="aboriginal_lands",
            input_name="geospatial source registry",
            path=source_registry.path,
        )
        check_required_file(
            checks,
            stage_name="aboriginal_lands",
            input_name="registered Bronze Aboriginal Lands shapefile",
            path=source_registry.resolve_bronze_path(penalty.source_id),
        )
        check_required_file(
            checks,
            stage_name="aboriginal_lands",
            input_name="registered Aboriginal Lands metadata XML",
            path=source_registry.resolve_metadata_path(penalty.source_id),
        )
        check_required_file(
            checks,
            stage_name="aboriginal_lands",
            input_name="registered Aboriginal Lands acquisition manifest",
            path=source_registry.resolve_acquisition_manifest_path(penalty.source_id),
        )
        check_required_file(
            checks,
            stage_name="nhn_impedance",
            input_name="pipeline penalty registry",
            path=penalty_registry_path.resolve(),
        )
        check_required_file(
            checks,
            stage_name="population_impedance",
            input_name="pipeline penalty registry",
            path=penalty_registry_path.resolve(),
        )
        check_required_file(
            checks,
            stage_name="population_impedance",
            input_name="geospatial source registry",
            path=source_registry.path,
        )
        check_required_file(
            checks,
            stage_name="population_impedance",
            input_name="registered Bronze DA boundaries",
            path=source_registry.resolve_bronze_path(population_penalty.source_id),
        )
        check_required_file(
            checks,
            stage_name="population_impedance",
            input_name="registered Bronze DA population table",
            path=source_registry.resolve_artifact_paths(
                population_penalty.source_id, "population_table"
            )[0],
        )
        check_required_file(
            checks,
            stage_name="population_impedance",
            input_name="registered Bronze population-centre boundaries",
            path=source_registry.resolve_artifact_paths(
                "statcan_gasoline_demand_inputs", "population_centres"
            )[0],
        )
        if nhn_penalty.source_id != config.hydrography.source_id:
            raise ValueError(
                "NHN penalty source_id must match [hydrography].source_id: "
                f"{nhn_penalty.source_id!r} != {config.hydrography.source_id!r}."
            )
    raw_nrn_dir = DATA_FILES / "raw" / "nrn"
    for province in config.study_area.provinces:
        province_directory = raw_nrn_dir / province
        matches = (
            sorted(province_directory.glob("*_en.gpkg"))
            if province_directory.is_dir()
            else []
        )

        if len(matches) == 1:
            nrn_path = matches[0]
            status = "found"
            details = None
        elif not province_directory.is_dir():
            nrn_path = province_directory
            status = "missing"
            details = "Province or territory NRN directory does not exist."
        else:
            nrn_path = province_directory
            status = "invalid"
            details = (
                "Expected exactly one English NRN GeoPackage matching "
                f"'*_en.gpkg', found {len(matches)}: "
                f"{[path.name for path in matches]}"
            )

        add_external_input_check(
            checks,
            stage_name="roads",
            input_name=f"{province} English NRN GeoPackage",
            path=nrn_path,
            status=status,
            details=details,
        )

    if "fuel_supply" in stage_modules:
        fuel = stage_modules["fuel_supply"]
        path = PROJECT_ROOT / "config/canoe_fuel/silver.toml"
        try:
            fuel.prepare_inputs(path)
            status, details = "found", None
        except (OSError, ValueError, KeyError) as exc:
            status, details = "invalid", str(exc)
        add_external_input_check(
            checks, stage_name="fuel_supply",
            input_name="verified EIA Bronze and controlled economic/physical inputs",
            path=path, status=status, details=details,
        )

    if config.renewables_enabled and "atb_subset" in stage_modules:
        path = PROJECT_ROOT / "config/atb/renewable_families_2025.toml"
        try:
            stage_modules["atb_subset"].validate_atb_inputs(path)
            status, details = "found", None
        except (OSError, ValueError, KeyError) as exc:
            status, details = "invalid", str(exc)
        add_external_input_check(
            checks, stage_name="atb_subset", input_name="verified ATB Bronze source",
            path=path, status=status, details=details,
        )
        settings_path = PROJECT_ROOT / config.renewables_config
        try:
            settings = tomllib.loads(settings_path.read_text(encoding="utf-8"))
            for key in ("technology_crosswalk", "atb_subset", "atb_selection_manifest"):
                if not isinstance(settings[key], str) or not settings[key]:
                    raise ValueError(f"Renewable {key} must be a nonempty path.")
            check_required_file(
                checks, stage_name="renewables_atlite", input_name="renewable technology crosswalk",
                path=PROJECT_ROOT / settings["technology_crosswalk"],
            )
            status, details = "found", None
        except (OSError, ValueError, KeyError) as exc:
            status, details = "invalid", str(exc)
        add_external_input_check(
            checks, stage_name="renewables_atlite", input_name="renewable settings",
            path=settings_path, status=status, details=details,
        )

    if config.existing_ng_row.enabled:
        from geocanoe.acquisition.gem_pipelines import verify_package
        package = PROJECT_ROOT / "data_files/raw/existing_natural_gas_pipelines/gem" / config.existing_ng_row.snapshot_id
        try:
            verify_package(package)
            status, details = "found", None
        except (OSError, ValueError, KeyError) as error:
            status, details = "invalid", f"{error}; run Bronze gem_pipelines first"
        checks.append({"stage": "existing_ng_pipelines", "input": "verified manual GEM Bronze package", "path": package, "status": status, "details": details})

    print_external_input_report(checks)

    failures = [check for check in checks if check["status"] != "found"]
    if failures:
        failure_details = "\n".join(
            f"  - {check['stage']} | {check['input']} | {check['path']}"
            for check in failures
        )
        raise FileNotFoundError(
            "One or more required external silver-stage inputs are missing "
            f"or invalid:\n{failure_details}"
        )

    return checks


def print_external_input_report(
    checks: Sequence[ExternalInputCheck],
) -> None:
    """Print a grouped report of external-input validation results.

    Parameters
    ----------
    checks : Sequence[ExternalInputCheck]
        External-input validation records to report.

    Returns
    -------
    None
    """

    print_header("External silver-input validation")
    current_stage: str | None = None

    for result in checks:
        if result["stage"] != current_stage:
            print(f"\n{result['stage']}")
            current_stage = result["stage"]

        print(f"  [{result['status'].upper():<7}] {result['input']}")
        print(f"            {result['path']}")
        if result["details"] is not None:
            print(f"            {result['details']}")

    failures = sum(result["status"] != "found" for result in checks)
    print("\nExternal-input summary")
    print("-" * 78)
    print(f"Input checks:   {len(checks):,}")
    print(f"Inputs found:   {len(checks) - failures:,}")
    print(f"Input failures: {failures:,}")


# =============================================================================
# Stage and workflow execution
# =============================================================================


def validate_stage_dependencies(
    stage_name: str,
    definition: SilverWorkflowDefinition,
    state: SilverWorkflowState,
) -> None:
    """Confirm that all upstream silver stages have completed.

    Parameters
    ----------
    stage_name : str
        Stage that is about to execute.
    definition : SilverWorkflowDefinition
        Validated workflow definition containing the dependency graph.
    state : SilverWorkflowState
        Current workflow state containing completed-stage markers.

    Returns
    -------
    None

    Raises
    ------
    KeyError
        If ``stage_name`` is not registered in the dependency graph.
    RuntimeError
        If one or more required upstream stages have not completed.
    """

    if stage_name not in definition.dependencies:
        raise KeyError(f"Unknown silver stage: {stage_name!r}")

    incomplete = [
        dependency
        for dependency in definition.dependencies[stage_name]
        if dependency not in state.completed_stages
    ]
    if incomplete:
        raise RuntimeError(
            f"Cannot execute {stage_name!r}. The following upstream stages "
            f"have not completed: {incomplete}"
        )


def execute_silver_stage(
    stage_name: str,
    *,
    config: GeospatialBuildConfig,
    definition: SilverWorkflowDefinition,
    state: SilverWorkflowState,
    enforce_dependencies: bool = True,
) -> Any:
    """Execute one registered silver preprocessing stage.

    Function stages execute in the current process. Config-aware functions receive
    ``config``; config-independent functions are invoked without arguments. Script
    stages execute with the active Python interpreter in a subprocess whose working
    directory is the repository root. Successful results are written to ``state``
    before being returned.

    Parameters
    ----------
    stage_name : str
        Canonical silver-stage name to execute.
    config : GeospatialBuildConfig
        Loaded build profile passed to function stages.
    definition : SilverWorkflowDefinition
        Validated workflow definition containing stage executors and dependencies.
    state : SilverWorkflowState
        Mutable workflow state updated after successful execution.
    enforce_dependencies : bool, default=True
        Whether all registered upstream dependencies must already be completed.

    Returns
    -------
    Any
        Function return value or ``subprocess.CompletedProcess`` record.

    Raises
    ------
    KeyError
        If no executor is registered for ``stage_name``.
    RuntimeError
        If an upstream dependency is incomplete.
    subprocess.CalledProcessError
        If a script stage exits with a nonzero return code.
    """

    if stage_name not in definition.executors:
        raise KeyError(f"No executor is registered for stage {stage_name!r}.")

    if enforce_dependencies:
        validate_stage_dependencies(stage_name, definition, state)

    executor = definition.executors[stage_name]
    print_header(f"Executing silver stage: {stage_name}")
    print(f"Execution method: {executor.method}")

    start_time = perf_counter()
    try:
        if isinstance(executor, FunctionExecutor):
            result = (
                executor.callable(config)
                if executor.pass_config
                else executor.callable()
            )
        else:
            result = subprocess.run(
                [sys.executable, str(executor.path), *executor.arguments],
                cwd=PROJECT_ROOT,
                check=True,
            )
    except Exception:
        elapsed_seconds = perf_counter() - start_time
        print_header(f"Stage failed: {stage_name}", character="-")
        print(f"Elapsed time: {elapsed_seconds:,.2f} seconds")
        raise

    elapsed_seconds = perf_counter() - start_time
    state.completed_stages.add(stage_name)
    state.stage_results[stage_name] = result

    print_header(f"Stage completed: {stage_name}", character="-")
    print(f"Elapsed time: {elapsed_seconds:,.2f} seconds")
    return result


def validate_requested_stages(
    stages: Sequence[str],
    canonical_order: Sequence[str],
) -> tuple[str, ...]:
    """Validate and normalize a requested stage sequence.

    Parameters
    ----------
    stages : Sequence[str]
        Requested stage names in intended execution order.
    canonical_order : Sequence[str]
        Complete canonical stage order.

    Returns
    -------
    tuple[str, ...]
        Validated stage sequence.

    Raises
    ------
    ValueError
        If unknown or duplicate stages are requested, or if their order differs
        from the canonical workflow order.
    """

    selected = tuple(stages)
    unknown = [stage for stage in selected if stage not in canonical_order]
    if unknown:
        raise ValueError(f"Requested workflow contains unknown stages: {unknown}")

    if len(selected) != len(set(selected)):
        raise ValueError(f"Requested workflow contains duplicate stages: {selected}")

    positions = [canonical_order.index(stage) for stage in selected]
    if positions != sorted(positions):
        raise ValueError(
            f"Requested stages must follow the canonical silver-stage order: {selected}"
        )

    return selected


def validate_runtime_dependencies(
    config: GeospatialBuildConfig, stages: Sequence[str]
) -> None:
    """Load optional native dependencies before any selected stage does work."""
    if "renewables_atlite" not in stages or not getattr(config, "renewables_enabled", False):
        return
    try:
        importlib.import_module("atlite")
    except (ImportError, OSError) as exc:
        raise ImportError(
            "Atlite runtime preflight failed before Silver processing. "
            "Check the renewable dependencies in this Python environment. "
            "If Windows reports an Application Control policy block, review "
            "Windows Security and the CodeIntegrity event log for the blocked file. "
            f"Original error: {exc}"
        ) from exc

    settings_path = PROJECT_ROOT / config.renewables_config
    with settings_path.open("rb") as stream:
        engine = tomllib.load(stream).get("netcdf_engine", "netcdf4")
    if engine not in ("h5netcdf", "netcdf4"):
        raise ValueError("netcdf_engine must be h5netcdf or netcdf4.")
    modules = ("h5netcdf", "h5py") if engine == "h5netcdf" else ("netCDF4",)
    for module in modules:
        try:
            importlib.import_module(module)
        except (ImportError, OSError) as exc:
            raise ImportError(
                f"NetCDF runtime preflight failed for {engine!r} in {settings_path}: "
                f"could not load {module}. Check the renewable dependencies and "
                f"Windows Code Integrity log if Application Control reports a block. "
                f"Original error: {exc}"
            ) from exc


def run_silver_workflow(
    *,
    config: GeospatialBuildConfig,
    definition: SilverWorkflowDefinition,
    state: SilverWorkflowState,
    stages: Sequence[str] | None = None,
    reset_state: bool = True,
) -> dict[str, Any]:
    """Execute the selected silver stages in canonical dependency order.

    Every registered stage runs when ``stages`` is omitted. A subset may be
    supplied, but its dependencies must either appear earlier in the requested
    sequence or already exist in ``state`` when ``reset_state`` is false. Execution
    stops immediately on failure while preserving records for stages that already
    completed.

    Parameters
    ----------
    config : GeospatialBuildConfig
        Loaded build profile used by function stages.
    definition : SilverWorkflowDefinition
        Validated workflow definition.
    state : SilverWorkflowState
        Mutable execution state.
    stages : Sequence[str] | None, optional
        Ordered subset of stages to execute. When omitted, the complete canonical
        workflow is run.
    reset_state : bool, default=True
        Whether prior completion markers, results, and history are cleared first.

    Returns
    -------
    dict[str, Any]
        Results for all stages currently stored in ``state``.

    Raises
    ------
    ValueError
        If the requested stage sequence is invalid.
    RuntimeError
        If a required upstream dependency is incomplete.
    Exception
        Propagates the original exception raised by a failed stage.
    """

    selected_stages = validate_requested_stages(
        definition.stage_order if stages is None else stages,
        definition.stage_order,
    )

    validate_runtime_dependencies(config, selected_stages)

    if reset_state:
        state.reset()

    workflow_start = perf_counter()
    print_header("Starting silver-layer workflow")
    print(f"Build profile: {config.source_path}")
    print(f"Study area:    {config.study_area.label}")
    print(f"Stage count:   {len(selected_stages):,}")

    for index, stage_name in enumerate(selected_stages, start=1):
        print(f"\nWorkflow stage {index:,}/{len(selected_stages):,}: {stage_name}")
        stage_start = perf_counter()

        try:
            execute_silver_stage(
                stage_name,
                config=config,
                definition=definition,
                state=state,
            )
        except Exception as exc:
            stage_elapsed = perf_counter() - stage_start
            state.history.append(
                {
                    "stage": stage_name,
                    "status": "failed",
                    "elapsed_seconds": stage_elapsed,
                    "exception_type": type(exc).__name__,
                    "exception_message": str(exc),
                }
            )

            print_header("Silver-layer workflow failed")
            print(f"Failed stage:   {stage_name}")
            print(f"Exception type: {type(exc).__name__}")
            print(f"Exception:      {exc}")
            print(f"Total elapsed:  {perf_counter() - workflow_start:,.2f} seconds")
            raise

        state.history.append(
            {
                "stage": stage_name,
                "status": "completed",
                "elapsed_seconds": perf_counter() - stage_start,
                "exception_type": None,
                "exception_message": None,
            }
        )

    print_header("Silver-layer workflow completed")
    print(f"Completed stages: {len(state.completed_stages):,}/{len(selected_stages):,}")
    print(f"Total elapsed:    {perf_counter() - workflow_start:,.2f} seconds")
    print_stage_timing(state.history)

    return dict(state.stage_results)


def print_stage_timing(history: Sequence[WorkflowHistoryRecord]) -> None:
    """Print stage status and elapsed time from workflow history.

    Parameters
    ----------
    history : Sequence[WorkflowHistoryRecord]
        Ordered stage execution records.

    Returns
    -------
    None
    """

    print("\nStage timing summary")
    print("-" * 78)
    for record in history:
        print(
            f"{record['stage']:<28}"
            f"{record['status']:<12}"
            f"{record['elapsed_seconds']:>12,.2f} seconds"
        )


# =============================================================================
# Post-run verification
# =============================================================================


def verify_silver_build(
    *,
    config: GeospatialBuildConfig,
    definition: SilverWorkflowDefinition,
    state: SilverWorkflowState,
    expected_stages: Sequence[str],
) -> None:
    """Verify stage completion and populated processed-layer directories.

    Verification checks that each expected stage completed exactly once, produced a
    stored result, and did not create a failed history record. It also confirms the
    existence of the processed root and the major silver-layer subdirectories, then
    inventories all processed files by suffix.

    Parameters
    ----------
    config : GeospatialBuildConfig
        Build profile used for the completed workflow.
    definition : SilverWorkflowDefinition
        Validated workflow definition used to order the stage report.
    state : SilverWorkflowState
        Final execution state to verify.
    expected_stages : Sequence[str]
        Stages expected to have completed during this invocation.

    Returns
    -------
    None

    Raises
    ------
    RuntimeError
        If completion records, results, processed directories, or processed files
        fail verification.
    """

    expected = set(expected_stages)
    missing_completed = sorted(expected - state.completed_stages)
    missing_results = sorted(expected - set(state.stage_results))
    failed_records = [
        record for record in state.history if record["status"] != "completed"
    ]

    history_stage_counts = {
        stage: sum(record["stage"] == stage for record in state.history)
        for stage in expected
    }
    duplicate_history = sorted(
        stage for stage, count in history_stage_counts.items() if count > 1
    )

    processed_root = DATA_FILES / "processed"
    processed_directories = {
        "processed root": processed_root,
        "emissions": processed_root / "emissions",
        "costs": processed_root / "costs",
        "basemaps": processed_root / "basemaps",
        "CO2 storage": processed_root / "co2_storage",
        "graph": processed_root / "graph",
        "road networks": processed_root / "nrn",
        "road connectivity": processed_root / "road_connectivity",
    }
    if config.hydrography.enabled and "hydrography" in expected:
        processed_directories["hydrography"] = processed_root / "nhn"
    if config.pipeline_impedance.enabled and expected.intersection(
        {
            "aboriginal_lands",
            "population_impedance",
            "nhn_impedance",
            "pipeline_edge_impedance",
        }
    ):
        processed_directories["pipeline impedance"] = (
            processed_root / "pipeline_impedance" / config.build_id / "evidence"
        )
    if expected.intersection(
        {"gasoline_proxies", "gasoline_demand", "gasoline_basemap"}
    ):
        processed_directories["gasoline demand"] = (
            processed_root / "gasoline_demand" / config.build_id
        )
    missing_directories = {
        label: path
        for label, path in processed_directories.items()
        if not path.is_dir()
    }
    processed_files = (
        sorted(path for path in processed_root.rglob("*") if path.is_file())
        if processed_root.is_dir()
        else []
    )

    files_by_suffix: dict[str, int] = {}
    for path in processed_files:
        suffix = path.suffix.lower() or "<no suffix>"
        files_by_suffix[suffix] = files_by_suffix.get(suffix, 0) + 1

    print_header("Silver build verification")
    print(f"Build profile:    {config.source_path}")
    print(f"Study area:       {config.study_area.label}")
    print(f"Completed stages: {len(state.completed_stages):,}/{len(expected):,}")
    print(f"Workflow records: {len(state.history):,}")
    print(f"Stored results:   {len(state.stage_results):,}")
    print(f"Processed files:  {len(processed_files):,}")

    print("\nStage status")
    print("-" * 78)
    for stage_name in definition.stage_order:
        if stage_name not in expected:
            status = "not requested"
        elif stage_name in state.completed_stages:
            status = "completed"
        else:
            status = "missing"
        print(f"{stage_name:<28}{status}")

    print_stage_timing(state.history)

    print("\nProcessed directories")
    print("-" * 78)
    for label, path in processed_directories.items():
        status = "found" if path.is_dir() else "missing"
        print(f"{label:<24}{status:<10}{path}")

    print("\nProcessed file types")
    print("-" * 78)
    if files_by_suffix:
        for suffix, count in sorted(files_by_suffix.items()):
            print(f"{suffix:<16}{count:>8,}")
    else:
        print("No processed files found.")

    errors: list[str] = []
    if missing_completed:
        errors.append(f"Missing completed stages: {missing_completed}")
    if missing_results:
        errors.append(f"Missing stage-result entries: {missing_results}")
    if failed_records:
        errors.append(f"Failed workflow records: {failed_records}")
    if duplicate_history:
        errors.append(f"Duplicate workflow records: {duplicate_history}")
    if missing_directories:
        errors.append(
            "Missing processed directories: "
            + ", ".join(
                f"{label}={path}" for label, path in missing_directories.items()
            )
        )
    if not processed_files:
        errors.append(f"No files were found under {processed_root}")

    if errors:
        raise RuntimeError(
            "Silver build verification failed:\n  - " + "\n  - ".join(errors)
        )

    print("\nSilver build verification passed.")


# =============================================================================
# Command-line interface
# =============================================================================


def default_config_path() -> Path:
    """Return the committed sample build profile, with legacy fallbacks."""

    candidates = (
        CONFIG_DIR / "build_profiles" / "sample_build_profile.toml",
        CONFIG_DIR / "provinces_only.toml",
        CONFIG_DIR / "build_profiles" / "provinces_only.toml",
    )
    return next((path for path in candidates if path.is_file()), candidates[0])


def validate_existing_renewable_basemaps(config, directory=None):
    """Validate persisted basemap inputs for an explicit renewables-only resume."""
    import geopandas as gpd
    import numpy as np
    from geocanoe.geospatial.basemaps import basemap_key

    directory = (
        Path(directory)
        if directory is not None
        else DATA_FILES / "processed" / "basemaps"
    )
    if (
        config.basemaps.geographic_resolutions_deg
        or not config.basemaps.projected_resolutions_km
    ):
        raise ValueError("Renewables resume requires projected basemap resolutions.")
    validated = []
    for resolution in config.basemaps.projected_resolutions_km:
        key = basemap_key(
            grid_type="projected",
            resolution=float(resolution),
            keep_method=config.basemaps.keep_method,
        )
        path = directory / f"{config.study_area.label}_basemap_{key}.gpkg"
        frame = gpd.read_file(path, layer="regions")
        expected = {
            "study_area": config.study_area.label,
            "province_codes": ",".join(config.study_area.provinces),
            "grid_type": "projected",
            "keep_method": config.basemaps.keep_method,
        }
        if frame.empty or frame.crs is None or frame.crs.to_epsg() != 3347:
            raise ValueError(f"Invalid persisted renewable basemap: {path}")
        for column, value in expected.items():
            if column not in frame or not frame[column].eq(value).all():
                raise ValueError(
                    f"Persisted basemap {column} does not match build profile: {path}"
                )
        if (
            "resolution_km" not in frame
            or not np.allclose(frame.resolution_km, resolution)
            or "region" not in frame
            or frame.region.isna().any()
            or frame.region.duplicated().any()
            or frame.geometry.isna().any()
            or frame.geometry.is_empty.any()
            or not frame.geometry.is_valid.all()
        ):
            raise ValueError(
                f"Invalid persisted renewable basemap regions/resolution: {path}"
            )
        print(f"Validated existing basemap: {path} ({len(frame):,} regions)")
        validated.append(path)
    return validated


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse Silver-layer command-line options."""

    parser = argparse.ArgumentParser(
        description=(
            "Validate and build the Geospatial-CANOE silver preprocessing layer."
        )
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=default_config_path(),
        help=(
            "Path to the shared geospatial TOML build profile. Defaults to "
            "config/build_profiles/sample_build_profile.toml."
        ),
    )
    parser.add_argument(
        "--stages",
        nargs="+",
        choices=SILVER_STAGE_ORDER,
        help=(
            "Ordered subset of Silver stages to run. Omit to execute the "
            "complete workflow."
        ),
    )
    parser.add_argument(
        "--reuse-existing-basemaps",
        action="store_true",
        help="For --stages renewables_atlite only: validate and reuse existing basemaps from this profile.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help=(
            "Validate modules, workflow registration, and external inputs "
            "without executing processing stages."
        ),
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Validate and execute the configured Silver workflow."""

    args = parse_args(argv)
    config_path = args.config.resolve()
    if not config_path.is_file():
        raise FileNotFoundError(f"Build-profile TOML file not found: {config_path}")

    print_header("Geospatial-CANOE silver build")
    print(f"Project root: {PROJECT_ROOT}")
    print(f"Scripts:      {SCRIPTS_DIR}")
    print(f"Data files:   {DATA_FILES}")
    print(f"Config:       {config_path}")

    build_config = load_geospatial_build_config(config_path)
    print_build_config(build_config)
    validate_runtime_dependencies(
        build_config, tuple(args.stages) if args.stages else SILVER_STAGE_ORDER
    )
    stage_modules = import_stage_modules(STAGE_MODULE_NAMES)
    definition = SilverWorkflowDefinition(
        stage_order=SILVER_STAGE_ORDER,
        stage_modules=STAGE_MODULE_NAMES,
        dependencies=SILVER_STAGE_DEPENDENCIES,
        external_dependencies=EXTERNAL_INPUT_DEPENDENCIES,
        executors=build_stage_executors(stage_modules),
    )

    validate_workflow_definition(definition)
    print_workflow_summary(definition)
    validate_external_inputs(build_config, stage_modules)

    selected_stages = tuple(args.stages) if args.stages else definition.stage_order
    if args.reuse_existing_basemaps:
        if selected_stages != ("renewables_atlite",):
            raise ValueError(
                "--reuse-existing-basemaps requires --stages renewables_atlite only."
            )
        validate_existing_renewable_basemaps(build_config)

    if args.validate_only:
        print("\nSilver workflow validation passed. No stages were executed.")
        return

    selected_stages = tuple(args.stages) if args.stages else definition.stage_order
    state = SilverWorkflowState.empty()
    if args.reuse_existing_basemaps:
        state.completed_stages.add("basemaps")
        selected_stages = ("atb_subset", "renewables_atlite")
    run_silver_workflow(
        config=build_config,
        definition=definition,
        state=state,
        stages=selected_stages,
        reset_state=False,
    )
    verify_silver_build(
        config=build_config,
        definition=definition,
        state=state,
        expected_stages=selected_stages,
    )


if __name__ == "__main__":
    main()
