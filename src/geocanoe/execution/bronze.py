"""Bronze-layer execution orchestration for Geospatial-CANOE.

This module contains the reusable execution logic for coordinating raw-data
acquisition for Geospatial-CANOE. It is the importable implementation used by
the command-line entry point in ``scripts/build_bronze.py``.

The bronze layer downloads or copies the external, unmodified source data that
every later stage depends on: Statistics Canada basemap and dissemination-area
boundaries, Census population data, Aboriginal Lands boundaries, National Road
Network GeoPackages, National Hydro Network hydrography, large-facility
emissions data, and an acquired CanCO2 unified-storage release.
Other registered stages acquire renewable siting/weather, ATB and economic
evidence, import conventional fuel-price captures, and verify the manually
supplied GEM pipeline package. ``STAGE_MODULE_NAMES`` and
``BRONZE_STAGE_ORDER`` are the authoritative dispatch inventory.
The gasoline-demand stage acquires provincial and territorial motor-fuel sales
and population-centre boundaries while reusing dissemination-area population
from the independent residential stage.
Unlike the silver workflow, bronze stages are
mutually independent: none of them reads another stage's output, so this
module runs them without a dependency graph or a build profile.

Individual acquisition logic remains implemented in ``geocanoe.acquisition``.
This module owns the Bronze command-line interface and reusable orchestration:
argument parsing, stage registration, module import, stage execution, timing,
and final reporting.

Inputs
------
Command-line options
    Optional stage subset, overwrite behaviour, and per-stage output
    directories or CanCO2 source paths.

Outputs
-------
data_files/raw/
    Raw-layer inputs written by the individual acquisition modules.

Notes
-----
ERA5 renewable weather is registered as ``era5_renewables``. It verifies local
caches and writes a request plan by default; ``--era5-download`` enables bounded
sequential acquisition using an explicit geographic extent in configuration.

The bronze layer does not build any silver or gold product. Preprocessing
these raw inputs into standardized intermediate products is a downstream
silver-layer transformation handled by ``geocanoe.execution.silver``.
"""

from __future__ import annotations

import argparse
import importlib
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from types import ModuleType
from typing import Mapping, Sequence, TypedDict

from geocanoe.execution.bronze_cache import BronzeCacheSession, capture_cache, load_bronze_lock
from geocanoe.paths import find_project_root

# =============================================================================
# Project discovery
# =============================================================================

PROJECT_ROOT = find_project_root()
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
DATA_FILES = PROJECT_ROOT / "data_files"


# =============================================================================
# Stage registry
# =============================================================================

STAGE_MODULE_NAMES: dict[str, str] = {
    "gem_pipelines": "geocanoe.acquisition.gem_pipelines",
    "basemaps": "geocanoe.acquisition.basemaps",
    "residential": "geocanoe.acquisition.residential",
    "gasoline_demand": "geocanoe.acquisition.gasoline_demand",
    "fuel_supply": "geocanoe.acquisition.fuel_supply",
    "aboriginal_lands": "geocanoe.acquisition.aboriginal_lands",
    "nrn": "geocanoe.acquisition.nrn",
    "nhn": "geocanoe.acquisition.nhn",
    "emissions": "geocanoe.acquisition.emissions",
    "co2_storage": "geocanoe.acquisition.co2_storage",
    "era5_renewables": "geocanoe.acquisition.era5_renewables",
    "atb": "geocanoe.acquisition.atb",
    "economics": "geocanoe.acquisition.economics",
    "land_cover": "geocanoe.acquisition.land_cover",
    "protected_areas": "geocanoe.acquisition.protected_areas",
    "wind_turbines": "geocanoe.acquisition.wind_turbines",
    "solar_facilities": "geocanoe.acquisition.solar_facilities",
}

BRONZE_STAGE_ORDER = (
    "gem_pipelines",
    "land_cover",
    "protected_areas",
    "wind_turbines",
    "solar_facilities",
    "basemaps",
    "residential",
    "gasoline_demand",
    "fuel_supply",
    "aboriginal_lands",
    "nrn",
    "nhn",
    "emissions",
    "co2_storage",
    "era5_renewables",
    "atb",
    "economics",
)


class WorkflowHistoryRecord(TypedDict):
    """One completed bronze-stage execution record."""

    stage: str
    status: str
    elapsed_seconds: float


@dataclass
class BronzeStageOptions:
    """Per-stage arguments threaded through from the command line.

    Attributes
    ----------
    overwrite : bool
        Whether every stage should redownload or recopy outputs that already
        exist.
    raw_basemap_dir : Path | None
        Output directory override for the ``basemaps`` stage.
    raw_residential_dir : Path | None
        Output directory override for the ``residential`` stage.
    raw_gasoline_demand_dir : Path | None
        Output directory override for the ``gasoline_demand`` stage.
    raw_aboriginal_lands_dir : Path | None
        Output directory override for the ``aboriginal_lands`` stage.
    keep_aboriginal_lands_archive : bool
        Whether the ``aboriginal_lands`` stage should retain its source ZIP.
    raw_nrn_dir : Path | None
        Output directory override for the ``nrn`` stage.
    raw_nhn_dir : Path | None
        Output directory override for the ``nhn`` stage.
    keep_nhn_archive : bool
        Whether the ``nhn`` stage should retain its approximately 15 GB ZIP.
    co2_source_gpkg : Path | None
        Exact CanCO2 unified-storage GeoPackage for the ``co2_storage`` stage.
    co2_source_repo : Path | None
        CanCO2 repository root for the ``co2_storage`` stage.
    """

    overwrite: bool = False
    raw_basemap_dir: Path | None = None
    raw_residential_dir: Path | None = None
    raw_gasoline_demand_dir: Path | None = None
    raw_aboriginal_lands_dir: Path | None = None
    keep_aboriginal_lands_archive: bool = False
    raw_nrn_dir: Path | None = None
    raw_nhn_dir: Path | None = None
    keep_nhn_archive: bool = False
    co2_source_gpkg: Path | None = None
    co2_source_repo: Path | None = None
    economics_config: Path | None = None
    fuel_supply_config: Path | None = None
    atb_config: Path | None = None
    era5_config: Path | None = None
    era5_download: bool = False
    era5_max_new_requests: int | None = None


# =============================================================================
# Console helpers
# =============================================================================


def print_header(title: str, character: str = "=") -> None:
    """Print a formatted console section heading."""

    rule = character * max(len(title), 8)
    print(f"\n{rule}\n{title}\n{rule}")


def print_stage_timing(history: Sequence[WorkflowHistoryRecord]) -> None:
    """Print stage status and elapsed time from workflow history."""

    print("\nStage timing summary")
    print("-" * 78)
    for record in history:
        print(
            f"{record['stage']:<28}"
            f"{record['status']:<12}"
            f"{record['elapsed_seconds']:>12,.2f} seconds"
        )


# =============================================================================
# Module import
# =============================================================================


def import_stage_modules(
    module_names: Mapping[str, str],
) -> dict[str, ModuleType]:
    """Import every module registered in the bronze workflow.

    All imports are attempted so the resulting error reports every unavailable
    stage module rather than stopping at the first failure.

    Parameters
    ----------
    module_names : Mapping[str, str]
        Mapping from canonical bronze-stage names to importable module names.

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

    print_header("Bronze-stage module imports")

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

    if failures:
        raise ImportError(
            "One or more bronze-stage modules could not be imported:\n  - "
            + "\n  - ".join(failures)
        )

    return imported_modules


# =============================================================================
# Stage execution
# =============================================================================


def execute_bronze_stage(
    stage_name: str,
    module: ModuleType,
    options: BronzeStageOptions,
) -> object:
    """Run one bronze acquisition stage and return its acquisition result.

    Each acquisition module exposes a differently shaped entry function, so
    this dispatcher supplies the arguments appropriate to the requested stage
    rather than assuming a uniform call signature.

    Parameters
    ----------
    stage_name : str
        Canonical bronze-stage name.
    module : ModuleType
        Imported acquisition module for ``stage_name``.
    options : BronzeStageOptions
        Overwrite behaviour and per-stage path overrides.

    Returns
    -------
    object
        The acquisition result returned by the underlying stage function
        (acquired file paths, or a mapping of them).

    Raises
    ------
    ValueError
        If ``stage_name`` is not a recognized bronze stage.
    """

    if stage_name == "gem_pipelines":
        return module.acquire_gem_pipelines()

    if stage_name == "basemaps":
        kwargs: dict[str, object] = {"overwrite": options.overwrite}
        if options.raw_basemap_dir is not None:
            kwargs["raw_basemaps"] = options.raw_basemap_dir
        return module.acquire_basemap(**kwargs)

    if stage_name == "residential":
        kwargs = {"overwrite": options.overwrite}
        if options.raw_residential_dir is not None:
            kwargs["raw_residential"] = options.raw_residential_dir
        return module.acquire_residential(**kwargs)

    if stage_name == "gasoline_demand":
        kwargs = {"overwrite": options.overwrite}
        if options.raw_gasoline_demand_dir is not None:
            kwargs["raw_gasoline_demand"] = options.raw_gasoline_demand_dir
        return module.acquire_gasoline_demand(**kwargs)

    if stage_name == "aboriginal_lands":
        kwargs = {
            "overwrite": options.overwrite,
            "keep_archive": options.keep_aboriginal_lands_archive,
        }
        if options.raw_aboriginal_lands_dir is not None:
            kwargs["raw_aboriginal_lands"] = options.raw_aboriginal_lands_dir
        return module.acquire_aboriginal_lands(**kwargs)

    if stage_name == "nrn":
        kwargs = {"overwrite": options.overwrite}
        if options.raw_nrn_dir is not None:
            kwargs["raw_nrn"] = options.raw_nrn_dir
        return module.acquire_nrn(**kwargs)

    if stage_name == "nhn":
        kwargs = {
            "overwrite": options.overwrite,
            "keep_archive": options.keep_nhn_archive,
        }
        if options.raw_nhn_dir is not None:
            kwargs["raw_nhn"] = options.raw_nhn_dir
        return module.acquire_nhn(**kwargs)

    if stage_name == "emissions":
        return module.get_raw_emissions_data(overwrite=options.overwrite)

    if stage_name == "co2_storage":
        return module.acquire_canco2_storage(
            source_gpkg=options.co2_source_gpkg,
            source_repo=options.co2_source_repo,
            overwrite=options.overwrite,
        )

    if stage_name == "economics":
        return module.acquire_economics(options.economics_config)

    if stage_name == "fuel_supply":
        return module.acquire_fuel_supply(options.fuel_supply_config)

    if stage_name == "land_cover":
        return module.acquire_land_cover()

    if stage_name == "protected_areas":
        return module.acquire_protected_areas()

    if stage_name == "wind_turbines":
        return module.acquire_wind_turbines()

    if stage_name == "solar_facilities":
        return module.acquire_solar_facilities()

    if stage_name == "atb":
        return module.acquire_atb(options.atb_config)

    if stage_name == "era5_renewables":
        return module.acquire_era5_renewables(
            options.era5_config,
            allow_download=options.era5_download,
            max_new_requests=options.era5_max_new_requests,
        )

    raise ValueError(f"Unknown bronze stage: {stage_name!r}")


def validate_requested_stages(stages: Sequence[str]) -> tuple[str, ...]:
    """Validate and order a requested subset of bronze stages.

    Parameters
    ----------
    stages : Sequence[str]
        Requested stage names in any order.

    Returns
    -------
    tuple[str, ...]
        The requested stages in canonical ``BRONZE_STAGE_ORDER``.

    Raises
    ------
    ValueError
        If ``stages`` contains an unrecognized stage name.
    """

    unknown = sorted(set(stages) - set(BRONZE_STAGE_ORDER))
    if unknown:
        raise ValueError(
            f"Unknown bronze stage(s): {unknown}. "
            f"Expected a subset of {list(BRONZE_STAGE_ORDER)}."
        )

    return tuple(stage for stage in BRONZE_STAGE_ORDER if stage in stages)


def run_bronze_workflow(
    stages: Sequence[str],
    options: BronzeStageOptions,
    *,
    continue_on_failure: bool = False,
    cache_session: BronzeCacheSession | None = None,
) -> list[WorkflowHistoryRecord]:
    """Run the requested bronze acquisition stages and report their timing.

    Stages are independent, so each is attempted regardless of whether an
    earlier stage failed when ``continue_on_failure`` is true. When it is
    false, the first stage failure is raised immediately.

    Parameters
    ----------
    stages : Sequence[str]
        Ordered subset of ``BRONZE_STAGE_ORDER`` to run.
    options : BronzeStageOptions
        Overwrite behaviour and per-stage path overrides.
    continue_on_failure : bool, default=False
        Whether later stages should still run after an earlier stage fails.

    Returns
    -------
    list[WorkflowHistoryRecord]
        Execution history in the order stages were attempted.

    Raises
    ------
    ImportError
        If one or more requested stage modules cannot be imported.
    Exception
        Propagates the first stage failure when ``continue_on_failure`` is
        false.
    RuntimeError
        If one or more stages failed and ``continue_on_failure`` is true.
    """

    cache_only = cache_session is not None and cache_session.policy == "cache-only"
    stage_modules = {}
    if not cache_only:
        stage_modules = import_stage_modules(
            {name: STAGE_MODULE_NAMES[name] for name in stages}
        )

    print_header("Geospatial-CANOE bronze build")

    history: list[WorkflowHistoryRecord] = []
    failures: list[str] = []

    for stage_name in stages:
        print(f"\n--- {stage_name} ---")
        start = perf_counter()

        try:
            if cache_session is not None:
                cache_session.prepare(stage_name)
            if not cache_only:
                execute_bronze_stage(stage_name, stage_modules[stage_name], options)
                if cache_session is not None:
                    cache_session.finish(stage_name)
        except Exception as exc:
            elapsed = perf_counter() - start
            history.append(
                WorkflowHistoryRecord(
                    stage=stage_name,
                    status="failed",
                    elapsed_seconds=elapsed,
                )
            )
            failures.append(f"{stage_name}: {type(exc).__name__}: {exc}")

            if not continue_on_failure:
                print_stage_timing(history)
                raise

            print(f"Stage {stage_name!r} failed: {exc}")
            continue

        elapsed = perf_counter() - start
        history.append(
            WorkflowHistoryRecord(
                stage=stage_name,
                status="success",
                elapsed_seconds=elapsed,
            )
        )

    print_stage_timing(history)

    if failures:
        raise RuntimeError(
            "One or more bronze stages failed:\n  - " + "\n  - ".join(failures)
        )

    return history


# =============================================================================
# Command-line interface
# =============================================================================


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse Bronze-layer command-line options."""

    parser = argparse.ArgumentParser(
        description="Acquire the Geospatial-CANOE bronze-layer raw inputs."
    )
    parser.add_argument(
        "--stages",
        nargs="+",
        choices=BRONZE_STAGE_ORDER,
        help="Subset of Bronze stages to run. Omit to acquire every stage.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Redownload or recopy outputs even when they already exist.",
    )
    parser.add_argument(
        "--continue-on-failure",
        action="store_true",
        help=(
            "Attempt every requested stage after a failure, then raise one "
            "error summarizing all failures."
        ),
    )
    parser.add_argument(
        "--lock",
        type=Path,
        help="Version lock for cache-backed Bronze stages.",
    )
    parser.add_argument(
        "--source-policy",
        choices=("prefer-cache", "cache-only", "refresh"),
        default="prefer-cache",
        help="Use locked cache first, require it, or bypass it and refresh acquisition.",
    )
    parser.add_argument(
        "--cache-root",
        type=Path,
        help="Versioned cache root; defaults to data_files/cache/bronze.",
    )
    parser.add_argument(
        "--import-legacy",
        action="store_true",
        help="With --lock, copy snapshots from data_files/raw/cache into the versioned cache.",
    )
    parser.add_argument(
        "--raw-basemap-dir",
        type=Path,
        help="Output directory for basemaps; defaults to data_files/raw/basemaps.",
    )
    parser.add_argument(
        "--raw-residential-dir",
        type=Path,
        help=(
            "Output directory for residential inputs; defaults to "
            "data_files/raw/residential."
        ),
    )
    parser.add_argument(
        "--raw-gasoline-demand-dir",
        type=Path,
        help=(
            "Output directory for gasoline-demand inputs; defaults to "
            "data_files/raw/gasoline_demand."
        ),
    )
    parser.add_argument(
        "--raw-aboriginal-lands-dir",
        type=Path,
        help=(
            "Output directory for Aboriginal Lands; defaults to "
            "data_files/raw/aboriginal_lands."
        ),
    )
    parser.add_argument(
        "--keep-aboriginal-lands-archive",
        action="store_true",
        help="Retain the Aboriginal Lands source ZIP after validation.",
    )
    parser.add_argument(
        "--raw-nrn-dir",
        type=Path,
        help="Output directory for NRN data; defaults to data_files/raw/nrn.",
    )
    parser.add_argument(
        "--raw-nhn-dir",
        type=Path,
        help="Output directory for NHN data; defaults to data_files/raw/nhn.",
    )
    parser.add_argument(
        "--keep-nhn-archive",
        action="store_true",
        help="Retain the approximately 15 GB NHN source ZIP after validation.",
    )
    parser.add_argument(
        "--co2-source-gpkg",
        type=Path,
        help="Exact CanCO2 unified-storage GeoPackage for the co2_storage stage.",
    )
    parser.add_argument(
        "--co2-source-repo",
        type=Path,
        help="CanCO2 repository root for the co2_storage stage.",
    )
    parser.add_argument(
        "--era5-config",
        type=Path,
        help="ERA5 TOML config; defaults to config/era5/canada.toml.",
    )
    parser.add_argument(
        "--era5-download",
        action="store_true",
        help="Allow missing ERA5 downloads; default only plans and verifies local caches.",
    )
    parser.add_argument(
        "--era5-max-new-requests",
        type=int,
        help="Optional cap on new ERA5 data requests; default acquires all missing.",
    )
    parser.add_argument("--economics-config", type=Path, help="Economic source acquisition TOML.")
    parser.add_argument("--fuel-supply-config", type=Path, help="Pinned EIA fuel source TOML.")
    parser.add_argument(
        "--atb-config",
        type=Path,
        help="ATB acquisition config; defaults to config/atb/electricity_2025.toml.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Acquire the selected Geospatial-CANOE Bronze inputs."""

    args = parse_args(argv)
    stages = validate_requested_stages(args.stages or BRONZE_STAGE_ORDER)
    cache_root = args.cache_root
    if cache_root is not None and not cache_root.is_absolute():
        cache_root = PROJECT_ROOT / cache_root

    if args.import_legacy:
        if args.lock is None:
            raise SystemExit("--import-legacy requires --lock")
        entries = load_bronze_lock(
            args.lock, project_root=PROJECT_ROOT, requested_stages=stages, cache_root=cache_root
        )
        imported = 0
        failures: list[str] = []
        for entry in entries.values():
            if args.stages is None and not entry.legacy_path.is_dir():
                print(f"[Skip] {entry.stage}: no legacy snapshot")
                continue
            try:
                capture_cache(entry, entry.legacy_path, allow_cached_superset=True)
            except (OSError, ValueError) as exc:
                if not args.continue_on_failure:
                    raise SystemExit(str(exc)) from exc
                failures.append(f"{entry.stage}: {exc}")
            else:
                imported += 1
        print(f"Legacy Bronze snapshots imported or verified: {imported}")
        if failures:
            raise SystemExit("Legacy Bronze import failures:\n  - " + "\n  - ".join(failures))
        if not imported:
            raise SystemExit("No legacy Bronze snapshots found")
        return

    print_header("Geospatial-CANOE bronze build")
    print(f"Project root: {PROJECT_ROOT}")
    print(f"Scripts:      {SCRIPTS_DIR}")
    print(f"Data files:   {DATA_FILES}")
    print(f"Stages:       {', '.join(stages)}")

    options = BronzeStageOptions(
        overwrite=args.overwrite or (args.lock is not None and args.source_policy == "refresh"),
        raw_basemap_dir=args.raw_basemap_dir,
        raw_residential_dir=args.raw_residential_dir,
        raw_gasoline_demand_dir=args.raw_gasoline_demand_dir,
        raw_aboriginal_lands_dir=args.raw_aboriginal_lands_dir,
        keep_aboriginal_lands_archive=args.keep_aboriginal_lands_archive,
        raw_nrn_dir=args.raw_nrn_dir,
        raw_nhn_dir=args.raw_nhn_dir,
        keep_nhn_archive=args.keep_nhn_archive,
        co2_source_gpkg=args.co2_source_gpkg,
        co2_source_repo=args.co2_source_repo,
        economics_config=args.economics_config,
        fuel_supply_config=args.fuel_supply_config,
        atb_config=args.atb_config,
        era5_config=args.era5_config,
        era5_download=args.era5_download,
        era5_max_new_requests=args.era5_max_new_requests,
    )
    cache_session = None
    if args.lock is not None:
        cache_session = BronzeCacheSession(
            entries=load_bronze_lock(
                args.lock,
                project_root=PROJECT_ROOT,
                requested_stages=stages,
                cache_root=cache_root,
            ),
            policy=args.source_policy,
        )
    run_bronze_workflow(
        stages,
        options,
        continue_on_failure=args.continue_on_failure,
        cache_session=cache_session,
    )


if __name__ == "__main__":
    main()
