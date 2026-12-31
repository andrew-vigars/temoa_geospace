# Geospatial-CANOE

[**GeoCANOE Documentation**](https://andrew-vigars.github.io/temoa_geospace/)

Geospatial-CANOE extends the CANOE/TEMOA energy-system modelling framework with
a modular Canadian geospatial data, schema, execution, and analysis pipeline.
It assembles spatial networks, energy demand, renewable-resource profiles,
technology costs, emissions, and geological-storage evidence; encodes them in a
TEMOA-compatible SQLite database; executes scenarios; and produces auditable
post-solve exports and maps.

The current development branch runs on the TEMOA v4 backend. New installations
obtain a pinned TEMOA v4 revision through the root package metadata, and model
execution uses the installed package's Python API rather than a vendored source
tree. The codebase remains active research software: workflow contracts are
versioned and tested, but the public API is not yet stable.

## Documentation

- Start with the [quickstart](docs/quickstart.md) for the shortest path through
  installation, data preparation, model construction, and execution.
- Use [Get started](docs/get-started.md) to choose the workflow that matches a
  new user, data developer, model developer, or sensitivity-analysis task.
- Read [What is GeoCANOE?](docs/what-is-geocanoe/overview.md) for the project
  boundary, [model architecture](docs/what-is-geocanoe/model-architecture.md)
  for the Bronze/Silver/Gold design, and the [data guide](docs/data-guide/index.md)
  for source-to-model transformations.
- Consult the detailed [geospatial methodology](docs/geospatial/index.md) and
  [model-run records](docs/model-runs/index.md) when reviewing assumptions or
  reproducing structural sensitivity decisions.

## Release and handoff history

The `v0.7.0` tag marks the completed orchestration and scenario-management
release. The current `geo-dev` branch is the `v0.8.0` release candidate. It
completes the operational transition to TEMOA v4 and substantially expands the
national data, renewable-resource, economic, carbon-policy, geological-storage,
provenance, and documentation workflows. Package metadata and the importable
version are now `0.8.0`; the release tag and upstream PR are separate steps.

| Version | Milestone |
| --- | --- |
| `v0.2.0` | Initial GIS-driven framework, regional graphs, schema encoding, diagnostics, and resolution-aware mapping |
| `v0.3.0` | Automated raw-data acquisition |
| `v0.3.1` | Reproducible model execution and improved command-line selection |
| `v0.3.2` | Environment and installation reproducibility |
| `v0.4.0` | Profile-driven study areas, dual coordinate systems, H2 pipeline costs, and solved-output mapping |
| `v0.4.1` | Reproducible batch model execution |
| `v0.5.0` | Migration of the active implementation into the `src/geocanoe` package |
| `v0.6.0` | Geological CO2 storage workflow, registry migration, diagnostics refactor, typing, and contract tests |
| `v0.7.0` | Bronze orchestration, scenario-aware Gold identities and manifests, scenario-selected resolutions, sample configurations, legacy gasoline opt-in, and multi-resolution batch scenarios |
| `v0.8.0` *(release candidate)* | Operational TEMOA v4 execution; national renewable resource and land-eligibility modelling; ATB technology and cost integration; shared CAD2020 economics; explicit carbon accounting and policy controls; quantitative geological-storage capacity mapping; expanded provenance, validation, and documentation |

This history describes research-code milestones rather than a stable public API.
The Git tags preserve the detailed commit boundaries, while this summary gives
new maintainers the architectural progression needed to interpret the current
workflow.

### `v0.8.0` release-candidate scope

The candidate release includes:

- execution against an installed, pinned TEMOA v4 package, with solver
  configuration generated from the active TEMOA installation;
- seventeen orchestrated Bronze acquisition and verification stages, including national land
  cover, protected areas, existing wind and solar facilities, ERA5 weather,
  ATB technology data, economics, hydrography, roads, emissions, storage,
  conventional fuel prices, and the pinned GEM gas-pipeline source;
- an Atlite-based national wind and solar workflow with auditable land
  exclusions, regional capacity bounds, hourly profiles, ATB 2025 technology
  options, and resource-assigned T1-T4 wind designs;
- shared currency conversion and inflation policy targeting CAD2020 costs;
- controlled Python H2 engineering inputs and independently fitted greenfield
  and no-ROW CAPEX curves, with shared-boundary GEM corridor evidence and
  scenario-selected ROW and spatial penalty policies;
- conventional gasoline-price normalization and national synthetic-gasoline
  share scenarios;
- explicit carbon-flow accounting, minimum-storage and emissions-price policy
  modes, and P50 geological-storage capacity bounds;
- stronger run identities, manifests, contracts, provenance, diagnostics, and
  independent renewable-output validation; and
- a CANOE-like documentation hierarchy with data guides, architecture notes,
  model-run records, and structural sensitivity rationale.

Before tagging, update `pyproject.toml` and `src/geocanoe/__init__.py` together,
regenerate the dependency lock if required, verify the installed TEMOA revision,
run linting and the agreed test suite, and confirm a representative end-to-end
build and solve. This README does not itself declare the release published.
The coordinated version bump prepares `0.8.0` for review; it does not create
a release tag or publish an upstream PR.

The release-preparation checks use the maintainer's local TEMOA checkout; the
portable TEMOA dependency pin is unchanged. Static typing passes with
`python -m mypy` across the package, compatibility scripts and diagnostics.
The version bump alone does not certify a clean release gate; retain the
test, dependency, documentation and build checks before tagging.

## Current capabilities

The workflow currently supports:

- configurable Canadian study areas defined by province and territory;
- geographic grids in EPSG:4326 and projected grids in EPSG:3347;
- centroid-based cell retention with eligible NRN road-corridor rescue, and rook adjacency;
- orchestrated Bronze acquisition for boundaries, Aboriginal Lands, roads,
  hydrography, emissions, geological-storage evidence, renewable siting,
  weather, ATB technology data, and economics;
- filtered National Road Network backbone, primary-freight, and freight-access layers;
- registered NHN waterbody and watercourse filtering, clipping, provenance,
  summaries, and previews;
- Silver impedance evidence derived from Aboriginal Lands, population density,
  and NHN hydrography, with resolution-matched edge cost multipliers;
- strong road-connectivity mapping, with the earlier weak heuristic retained
  for reproducibility;
- province assignment and graph-node snapping for legacy point inputs;
- preprocessing of 2024 large-facility greenhouse-gas emissions;
- acquisition of a selected CanCO₂ unified-storage release from a local sibling repository;
- mapping of unified geological-storage evidence onto each configured onshore basemap;
- quantitative P50 geological-storage eligibility and regional capacity bounds;
- national ERA5 weather preparation and Atlite wind/solar conversion;
- land-cover, protected-area, and existing-facility renewable exclusions;
- region-level renewable profiles, eligible-area capacity bounds, and ATB 2025
  wind and solar cost integration;
- selectable or resource-assigned T1-T4 wind power-curve representations;
- shared CAD2020 currency and inflation conversion with versioned source data;
- explicit carbon accounting with optional minimum-storage targets or
  atmospheric emissions prices;
- controlled Python H₂ and CO₂ engineering tables, H₂ workbook verification,
  and topology-independent greenfield/no-ROW curve fitting;
- existing natural-gas route catalogs and shared-boundary corridor evidence for
  configurable ROW CAPEX policies;
- conventional gasoline prices and configurable national synthetic supply shares;
- graph-based pipeline, truck, and optional electricity-transmission links;
- schema encoding into a CANOE/TEMOA SQLite database;
- timestamped single-scenario execution with archived inputs, solved databases, provenance records, and Excel exports;
- ordered batch execution of multiple CANOE/TEMOA configurations;
- interactive Folium mapping of solved process, demand, and transport flows;
- standalone Excel export of solved `Output*` tables.

## Design philosophy

The pipeline is intentionally staged. Expensive spatial and tabular transformations write durable intermediate products under `data_files/processed/`. These products act as checkpoints so downstream stages can be rerun without repeating raw-data acquisition or earlier GIS operations.

The architecture separates four concerns:

1. **Configuration and metadata** — TOML profiles and package configuration utilities define study areas and preprocessing choices.
2. **Model data construction** — acquisition, preprocessing, geospatial, emissions, cost, and schema modules construct the spatial model database.
3. **Model execution** — single-run and batch execution modules manage CANOE/TEMOA solves and run provenance.
4. **Analysis** — output exports and interactive maps decode solved scenarios without modifying upstream model products.

The importable implementation lives under `src/geocanoe/`. Files under `scripts/` are thin command-line entry points kept for convenient execution and compatibility.

The geospatial build profile is separate from the TEMOA solver configuration used during model execution.

## Repository structure

The tree below is intentionally curated. It shows the active project architecture and omits virtual environments, package metadata, caches, generated solver logs, and most individual data products.

```text
Geospatial-CANOE/
├── README.md
├── pyproject.toml                 Package metadata and authoritative dependencies
├── requirements.txt               Compatibility installer for the base project
├── requirements-dev.txt           Compatibility installer for the dev extra
├── requirements-lock.txt          Optional reproducibility constraints
│
├── config/
│   ├── build_profiles/
│   │   └── *.toml                 Geospatial preprocessing profiles
│   ├── batch_profiles/            Ordered model-run batches
│   ├── atb/                       ATB source and technology-family selections
│   ├── economics/                 Currency and inflation source policy
│   ├── era5/                      Weather acquisition extents and years
│   └── renewables/                Atlite, land, resource, and technology settings
│
├── data_files/
│   ├── raw/                       External and downloaded source datasets
│   │   ├── aboriginal_lands/        National legislative boundaries and metadata
│   │   ├── basemaps/
│   │   ├── canco2_storage/          Acquired external CanCO₂ Silver release
│   │   ├── emissions/
│   │   ├── economics/
│   │   ├── era5/
│   │   ├── land_cover/
│   │   ├── nhn/                      National NHN hydrographic features
│   │   ├── nrn/
│   │   ├── protected_areas/
│   │   └── residential/              Census DA boundaries and population table
│   ├── models/                    Engineering TOMLs, local generated tables and reference workbooks
│   │   └── cost_models/
│   ├── processed/                 Durable workflow checkpoints
│   │   ├── basemaps/
│   │   ├── co2_storage/              GeoCANOE storage crosswalk and regional evidence
│   │   ├── nhn/                      Filtered hydrography, manifests, summaries, and previews
│   │   ├── pipeline_impedance/       Polygon evidence and edge cost multipliers
│   │   ├── costs/
│   │   ├── emissions/
│   │   ├── graph/
│   │   ├── legacy_inputs/
│   │   ├── nrn/
│   │   ├── renewables/                Immutable national VRE run bundles
│   │   ├── road_connectivity/
│   │   └── schema/
│   ├── CANOE_geospatial.sqlite    Legacy v3 database retained for migration reference
│   ├── canoe_dataset_schema.sql   Legacy v3 schema retained for migration reference
│   └── *.csv                      Other model input tables
│
├── registry/                      User-managed registered model inputs
│   ├── bronze_registry.yaml       Dataset IDs, schemas, and source paths
│   ├── geospatial_sources.yaml    Bronze roots, named artifacts, layers, and domains
│   ├── model.toml                 Global Gold-model defaults
│   ├── scenarios/
│   │   └── baseline.toml          Named scenario overlays
│   ├── commodities.csv
│   ├── generation_efficiency.csv
│   ├── techs.csv
│   └── transport_techs.csv
│
├── src/
│   └── geocanoe/
│       ├── acquisition/           Seventeen orchestrated Bronze acquisition/verification modules
│       │   └── co2_storage.py     Local CanCO₂ release acquisition
│       ├── analysis/              Folium maps and output-table exports
│       ├── config/                Build-profile parsing and validation
│       ├── costs/
│       │   └── pipelines/
│       │       ├── h2/            Transition Accelerator hydrogen pipelines
│       │       └── co2/           McCoy and Rubin carbon dioxide pipelines
│       ├── emissions/             Facility-emissions preprocessing
│       ├── execution/             Silver orchestration, single runs, and batches
│       ├── geospatial/            Basemaps, impedance, adjacency, roads, connectivity
│       │   └── co2_storage.py     Storage-to-basemap integration and previews
│       ├── preprocessing/         Demand, economics, ATB, and renewable workflows
│       ├── registry/              Dataset/stage metadata
│       ├── schema/                CANOE/TEMOA encoding and database utilities
│       └── paths.py               Shared repository-root discovery
│
├── scripts/                       Thin CLI entry points
│   ├── batch_run.py
│   ├── build_bronze.py
│   ├── build_schema.py
│   ├── build_schema_set.py
│   ├── build_silver.py
│   ├── create_map_folium.py
│   ├── export_output_tables.py
│   ├── main_run.py
│   └── validate_renewables_run.py
│
├── docs/                         User guides, methods, sources, and run records
├── diagnostics/                  Input, balance, and run-audit utilities
├── notebooks/                    Exploratory and development notebooks
├── output_files/                 Timestamped optimization runs
├── legacy_workflow/              Superseded workflow implementations
└── requirements-lock.txt         Resolved direct and transitive environment
```

Active reusable code belongs under `src/geocanoe/`. Generated intermediate products belong under `data_files/processed/`, while solved scenarios and run provenance belong under `output_files/`.

## Installation

### What you need before starting

Use Python 3.12 for the documented and tested environment. Although the package
metadata accepts later Python releases, the pinned scientific dependencies and
TEMOA integration should not be assumed compatible with a newer interpreter
until that interpreter has been tested here.

You need:

- a 64-bit Python 3.12 installation;
- [Git](https://git-scm.com/downloads), because both the repository and the
  pinned TEMOA dependency are obtained from Git;
- enough disk space for the selected source data and generated products;
- internet access during installation and any Bronze acquisition that downloads
  external data; and
- optionally, a valid Gurobi licence for solver configurations that select
  Gurobi. Temoa's HiGHS backend does not require a Gurobi licence.

Do not install GeoCANOE packages into the system-wide Python environment. The
steps below create a project-local virtual environment named `.venv`. It keeps
GeoCANOE's pinned packages isolated from other Python projects, is already
ignored by Git, and can be deleted and recreated if an installation becomes
damaged.

### Windows: first-time installation

These instructions use PowerShell and are the recommended path for new users.

#### 1. Install Python 3.12 and Git

Install the official [Python install manager](https://www.python.org/downloads/)
from Python.org or the Microsoft Store. Open a **new** PowerShell window after
installation and install the Python 3.12 runtime:

```powershell
py install 3.12
py -V:3.12 --version
```

The second command must report `Python 3.12.x`. If `py install` is unavailable,
follow the official [Using Python on Windows](https://docs.python.org/3/using/windows.html)
instructions to install the manager, then reopen PowerShell.

Install [Git for Windows](https://git-scm.com/download/win), accept its normal
command-line integration, reopen PowerShell, and verify it:

```powershell
git --version
```

#### 2. Obtain the repository

Choose a parent folder for research repositories, clone GeoCANOE, and enter its
root directory:

```powershell
git clone https://github.com/andrew-vigars/temoa_geospace.git
Set-Location temoa_geospace
git switch geo-dev
```

If you received the repository by another method, open PowerShell in the folder
that contains `pyproject.toml` and `README.md`. All remaining installation
commands must be run from that folder. The `git switch geo-dev` command selects
the v0.8.0 release-candidate branch; after v0.8.0 is published, release users
should select the `v0.8.0` tag or the documented release branch instead.

#### 3. Create the virtual environment

Explicitly use Python 3.12 so another installed Python version is not selected:

```powershell
py -V:3.12 -m venv .venv
```

This creates `.venv` inside the repository. It does not install GeoCANOE yet.

#### 4. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

The prompt should now begin with `(.venv)`. If PowerShell reports that script
execution is disabled, allow activation for only the current PowerShell process
and try again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Verify that `python` now resolves inside this repository and is version 3.12:

```powershell
python --version
(Get-Command python).Source
```

The path from the second command should end in `.venv\Scripts\python.exe`. Stop
and correct the environment if it points to a global Python installation.

#### 5. Install GeoCANOE

First update the installer inside `.venv`:

```powershell
python -m pip install --upgrade pip
```

Choose one installation profile:

```powershell
# Core geospatial, schema, execution, diagnostics, export, and mapping workflow
python -m pip install -e .

# Full research workflow, including renewables, ERA5, and cloud-source support
python -m pip install -e ".[renewables,era5,cloud]"

# Full contributor environment, including tests, linting, typing, and notebooks
python -m pip install -e ".[renewables,era5,cloud,dev]"
```

Run only one of these commands. Most users reproducing the current national
model should choose the second. Developers should choose the third. The `-e`
means *editable*: changes made to this checkout are immediately visible to the
installed package.

Installation retrieves the pinned TEMOA v4 revision declared in
`pyproject.toml`; no separate TEMOA clone is needed for normal use.

#### 6. Verify the installation

```powershell
python -m pip check
python -c "import sys, geocanoe, temoa; print(sys.executable); print(sys.version); print('GeoCANOE', geocanoe.__version__); print('Temoa', temoa.__file__)"
geocanoe-build-bronze --help
```

Successful verification shows the `.venv` Python path, Python 3.12, the
GeoCANOE version, an installed TEMOA path, and the Bronze command help without
an import error. The candidate branch reports GeoCANOE `0.8.0`.

#### 7. Select `.venv` in Visual Studio Code

Install Microsoft's
[Python extension for VS Code](https://marketplace.visualstudio.com/items?itemName=ms-python.python)
if it is not already installed. Open the repository folder in VS Code, open the
Command Palette with `Ctrl+Shift+P`, run **Python: Select Interpreter**, and
select `.venv\Scripts\python.exe`. If the interpreter is not listed, choose
**Enter interpreter path** and browse to that file. Open a new terminal
afterward; VS Code should activate the environment automatically. Interpreter
selection controls running, debugging, notebooks, linting, and import discovery.

Every time you open an ordinary PowerShell terminal for this repository, enter
the repository root and reactivate the environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Use `deactivate` to leave it. Do not commit `.venv`, copy it to another machine,
or move it with the repository; recreate it instead.

### macOS and Linux: equivalent environment setup

Install Python 3.12 and Git using the platform's official installer or package
manager, then confirm that both commands are available. Some Linux
distributions package virtual-environment support separately, for example as
`python3.12-venv`.

From the repository root:

```bash
python3.12 --version
git --version
python3.12 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install --upgrade pip
python -m pip install -e ".[renewables,era5,cloud]"
python -m pip check
python -c "import sys, geocanoe, temoa; print(sys.executable); print(sys.version); print('GeoCANOE', geocanoe.__version__); print('Temoa', temoa.__file__)"
```

The activated `python` path should be under `.venv/bin/`. Contributors should
install `.[renewables,era5,cloud,dev]` instead. Shell and system-library details
vary by distribution; the Python 3.12 virtual-environment boundary and the
GeoCANOE installation commands remain the same.

### Troubleshooting installation

- **`python` opens the Microsoft Store or reports the wrong version:** use
  `py -V:3.12` while creating `.venv`, and use only `python` after activation.
- **`No module named venv`:** install the operating system's Python 3.12 venv
  package, then recreate `.venv`.
- **PowerShell refuses to run `Activate.ps1`:** use the process-scoped execution
  policy command shown above. It expires when that PowerShell window closes.
- **`git` is not recognized:** install Git, close all terminals, open a new one,
  and rerun `git --version` before installing GeoCANOE.
- **`pip` installs into a user or global directory:** the virtual environment is
  not active. Activate it and confirm the path returned by
  `(Get-Command python).Source` or `which python`.
- **A partial installation fails on a later retry:** keep `.venv` active and
  rerun the selected install command. If dependency state remains inconsistent,
  delete only `.venv`, recreate it, and reinstall; source data and code are
  outside that directory.
- **VS Code cannot import `geocanoe`:** select the repository's `.venv`
  interpreter rather than a global Python or another project's environment.
- **Gurobi reports a licence error:** select a HiGHS solver configuration or
  install/configure a valid Gurobi licence. Installing `gurobipy` alone does not
  provide a licence.

The official Python [virtual-environment documentation](https://docs.python.org/3.12/library/venv.html)
explains activation and environment isolation in more detail.

### Installation profiles and dependency policy

The root `pyproject.toml` is the canonical package and dependency interface for
Geospatial-CANOE. Runtime dependencies, Gurobi's Python package, the pinned
TEMOA v4 Git revision, and optional development dependencies are declared
there. The two
requirements files are compatibility installers only and do not duplicate the
dependency lists. TEMOA is no longer vendored in this repository.

Dependencies imported directly by `geocanoe` are declared in `pyproject.toml`
even when TEMOA currently requires the same package. This keeps the
GeoCANOE dependency boundary explicit and prevents a future TEMOA dependency
change from silently removing a package that GeoCANOE still uses. Direct and
transitive versions for the reproducible development environment are captured
in `requirements-lock.txt`.

### Core installation reference

The core installation supports the geospatial, schema, execution, diagnostics,
export, and mapping workflow. Renewable conversion, ERA5 acquisition, cloud
sources, and contributor tools are deliberately separated into optional extras.

From the repository root, install the core environment in editable mode:

```bash
python -m pip install -e .
```

The default installation includes both Temoa's HiGHS backend and the Gurobi
Python package. A valid Gurobi licence remains an external prerequisite when a
generated or local solver configuration selects Gurobi.

A successful installation should make the package importable without modifying `PYTHONPATH`:

```bash
python -c "import geocanoe; print(geocanoe.__version__)"
```

The candidate branch prints `0.8.0`. A tagged `v0.8.0` release must also print
`0.8.0`; a mismatched tag,
`pyproject.toml` version, and importable version is a release blocker.

Installation also provides the canonical workflow commands:

| Command | Purpose |
| --- | --- |
| `geocanoe-configure` | Open the Silver, Gold, and TEMOA configuration interface |
| `geocanoe-build-bronze` | Acquire Bronze source data |
| `geocanoe-build-silver` | Validate and build Silver products |
| `geocanoe-build-schema` | Encode a Gold CANOE/TEMOA database |
| `geocanoe-init-temoa-config` | Generate the starter solver config from the installed TEMOA package |
| `geocanoe-run` | Execute one encoded model scenario |
| `geocanoe-batch` | Execute an ordered scenario batch |
| `geocanoe-diagnostics` | Audit model inputs or solved outputs |
| `geocanoe-export` | Export solved output tables |
| `geocanoe-map` | Generate an interactive solved-output map |

The files under `scripts/` and `diagnostics/check.py` remain compatibility
wrappers for existing notebooks and automation. Package-module invocation with
`python -m` is also supported by the corresponding implementation modules.

### Contributor, testing, and notebook reference

Use this deeper environment when modifying the codebase, running the test suite,
checking or formatting code, using pre-commit hooks, or working interactively
with the development notebooks and Jupyter.

Install the development tools alone with:

```bash
python -m pip install -e ".[dev]"
```

The `dev` extra adds testing, coverage, linting, type-checking, pre-commit,
interactive Jupyter tooling, and notebook-oriented geospatial exploration
packages. It does not implicitly install the `renewables`, `era5`, or `cloud`
extras. Use `.[renewables,era5,cloud,dev]` for the complete contributor
environment.

#### Temporary local TEMOA v4 development override

While the TEMOA v4 model-construction patches are being developed, reviewed,
and prepared for an upstream release, use the
[`refactor/pyomo-model-construction`](https://github.com/andrew-vigars/temoa/tree/refactor/pyomo-model-construction)
branch from the temporary TEMOA fork as an editable dependency. Download that
branch with **Code > Download ZIP**, extract it beside `temoa_geospace`, and
rename the extracted `temoa-refactor-pyomo-model-construction` directory to
`temoa-v4`. The two repositories must have this sibling layout:

```text
temoa-upstream/
├── temoa_geospace/
└── temoa-v4/
```

Cloning the same branch directly into the expected sibling directory is
equivalent:

```bash
git clone --branch refactor/pyomo-model-construction --single-branch \
    https://github.com/andrew-vigars/temoa.git ../temoa-v4
```

From the Geospatial-CANOE repository root, install Geospatial-CANOE and its
remaining dependencies first, then install local TEMOA last:

```bash
python -m pip install -e ".[renewables,era5,cloud,dev]"
python -m pip install --no-deps -e "../temoa-v4"
```

Choose the same extras required by the intended workflow in the first command;
`-e .` is sufficient for the core workflow. The order is significant because
the second command replaces the pinned Git TEMOA installation in the active
virtual environment with the editable sibling checkout. Confirm the active
source with:

```bash
python -c "import temoa; print(temoa.__file__)"
```

The printed path should be under the sibling `temoa-v4` directory. Changes to a
Git checkout are then visible immediately without reinstalling; a ZIP-based
copy can be replaced with a freshly downloaded branch snapshot when required.
Repeat the local TEMOA command after rebuilding the environment or reinstalling
Geospatial-CANOE, because reinstalling the root project may restore its declared
TEMOA dependency. This override is temporary; `pyproject.toml` retains a
portable Git revision until the patched TEMOA version is available from the
upstream installation channel.

Mypy is the canonical static type checker. Its project policy is stored in
`pyproject.toml` and covers the importable package plus the compatibility CLI
and diagnostics adapters:

```bash
python -m mypy
```

Third-party exceptions are scoped to individual scientific and geospatial
libraries that do not publish complete PEP 561 typing information; first-party
GeoCANOE modules remain fully checked by the configured policy.

Verify the installation with:

```bash
python -c "import geocanoe; print(geocanoe.__version__)"
```

### Reproducing the pinned environment

Use this option if you need to reproduce the exact package versions captured in the current project environment as closely as possible.

Use the lock file as a constraints file while installing from `pyproject.toml`:

```bash
python -m pip install -c requirements-lock.txt -e ".[renewables,era5,cloud,dev]"
```

Verify the installation with:

```bash
python -c "import geocanoe; print(geocanoe.__version__)"
```

In general, use `-e .` for the core environment,
`-e ".[renewables,era5,cloud]"` for the full national research workflow, and
`-e ".[renewables,era5,cloud,dev]"` for full contributor, testing, and notebook
work. Add `-c requirements-lock.txt` when reproducing the currently pinned
environment.

When a direct dependency or TEMOA revision changes, update `pyproject.toml`,
regenerate `requirements-lock.txt`, install with the lock file as a constraint,
and run `python -m pip check`. The release tag should be created only after the
package version, importable `geocanoe.__version__`, lock file, lint checks, and
agreed test suite are consistent.

## Configuration

Geospatial preprocessing stages use a shared TOML build profile loaded through `geocanoe.config`. A typical profile defines:

- study-area label and included provinces or territories;
- geographic and projected grid resolutions;
- centroid retention and coordinate precision;
- rook-adjacency settings;
- road classes, processed road networks, and output CRS;
- strong road connectivity and optional diagnostic plots;
- the road layer used during schema construction; basemaps are selected by
  configured grid type and resolution;
- the Silver evidence rule used to enable geological CO2 injection and whether
  a numerical storage-capacity bound is requested;
- point-assignment boundary and snapping tolerances.

Example profile path:

```text
config/build_profiles/sample_build_profile.toml
```

The same profile should be used consistently across the basemap, hydrography,
CO₂-storage, adjacency, road, road-connectivity, legacy-input, emissions, cost,
and schema stages. Each profile also declares a short artifact identity:

```toml
[profile]
id = "onqc"  # 1-16 lowercase letters, numbers, or hyphens
```

Basemap grid families are enabled directly by their resolution lists; there is
no separate `grid_types` setting. A non-empty geographic list generates
EPSG:4326 grids, and a non-empty projected list generates EPSG:3347 grids. Leave
either list empty when that family is not required, but configure at least one:

```toml
[basemaps.geographic]
resolutions = []  # skip latitude/longitude grids

[basemaps.projected]
resolutions_km = [10, 25, 50]
```

Geological storage is configured in each build profile with:

```toml
[storage]
eligibility = "all_mapped"  # all_mapped, quantitative, or qualitative

[storage.quantitative]
sources = ["NATCARB", "BC_STORAGE_ATLAS"]
capacity_mapping = "unlimited"  # unlimited, equal_weighted, or shared

[storage.qualitative]
sources = ["ATLANTIC_COS"]

[storage.all_mapped]
sources = ["NATCARB", "BC_STORAGE_ATLAS", "ATLANTIC_COS"]
```

The eligibility setting filters the Silver storage footprints and preview and
controls which `regional_storage_evidence` regions receive `CO2_INJECT`.
`quantitative` requires a finite positive `storage_p50_tonnes` assessment at
feature or storage-unit scope; source membership alone does not qualify.
`qualitative` selects Atlantic chance-of-success evidence, and `all_mapped`
retains all mapped sources. Rebuild Silver after changing eligibility; Gold
also checks `has_p50_capacity` directly for quantitative profiles when reading
older Silver products.

Quantitative profiles support three capacity options:

- `unlimited`: P50 controls eligibility, with no numerical storage cap.
- `equal_weighted`: split each assessment's P50 equally across its distinct
  intersecting model cells, then sum the shares in each cell. Component polygons
  of one BC aquifer share one budget rather than repeating it.
- `shared`: sum each mapped assessment's P50 once into one system-wide budget
  shared by all eligible injection cells. This is a pooled scenario assumption,
  not separate aquifer budgets or a simulation of reservoir connectivity.

Both capped options require quantitative eligibility and the rebuilt Silver
`storage_capacity_mapping` table. They use the full P50 of assessments that
intersect the study area, including partial intersections, and assume that
distinct assessments represent additive resources. They do not resolve
potential geological overlap between assessments. The caps constrain total
injection over the current single model period by dividing tonnes by the period
duration when encoding annual activity limits. They are not injectivity limits.
Legacy `use_capacity_bound = false` remains unlimited when no mapping is given;
`true` defaults to equal weighting. An explicit `capacity_mapping` selects the
mode; remove the legacy switch in new profiles. The parent `eligibility` selects
which subtable is active. Other mode subtables can remain in the file for easy
switching. Flat legacy options remain supported, but defining the same option
in both the parent and its active subtable is rejected.

Source selection is independent of capacity mapping:

```toml
[storage]
eligibility = "quantitative"

[storage.quantitative]
sources = ["NATCARB", "BC_STORAGE_ATLAS"]
capacity_mapping = "equal_weighted"
```

| Source | Assessment representation | Equal weighting | Shared capacity |
| --- | --- | --- | --- |
| `NATCARB` | Feature-level P50: saline and coal resource cells, plus oil/gas resource features with valid P50 | Split each feature's total across its intersecting model cells; sum contributions within each model cell | Add each mapped feature assessment once to the global pool |
| `BC_STORAGE_ATLAS` | Unit-level P50 for aquifers, possibly represented by multiple polygons; pools without P50 are excluded | Split the aquifer's total across all distinct intersecting model cells, counting component polygons once | Add each mapped aquifer assessment once to the global pool |
| `ATLANTIC_COS` | Qualitative chance-of-success footprints, without P50 | Unavailable | Unavailable |

Thus a NATCARB feature entirely inside one 25 km cell contributes its full P50
to that cell. If it intersects two cells, equal weighting contributes half to
each, regardless of overlap area. A BC aquifer intersecting ten cells contributes
one tenth to each. These are equal-share assumptions rather than area-weighted
aggregation. `NATCARB` selects all of its valid-P50 feature layers, not only saline.

Omitting `sources` defaults to NATCARB and BC for quantitative, Atlantic for
qualitative, and all three for all_mapped. Unknown, duplicate, empty or
eligibility-incompatible source selections fail validation. Source selection
filters footprints, previews and capacity budgets before spatial mapping.
Rebuild Silver after changing sources or eligibility; Gold verifies the stored
selection to prevent accidental reuse of a differently filtered product.

Global non-spatial model defaults are configured once in
`registry/model.toml`, rather than repeated across geospatial build profiles:

```toml
[time]
start_year = 2025
end_year = 2050

[finance]
global_discount_rate = 0.03
default_loan_rate = 0.03

[emissions]
projection_method = "constant"
policy = "none"
price_per_tonne = 0

[storage]
requirement = "none"
minimum_cumulative_activity = 0
point_source_fraction = 0

[pipeline_costs]
impedance_scope = "eos_capex_only"
penalty_profile = "literature_screening_v1"
```

Every Gold build also selects one file from `registry/scenarios/`. A scenario
has a short identity and may override only recognized fields from `model.toml`:

```toml
[scenario]
id = "baseline"  # 1-20 lowercase letters, numbers, or hyphens
description = "Canonical baseline using all global model defaults"
```

The committed `baseline.toml` has no overrides. A sensitivity case can contain,
for example:

```toml
[scenario]
id = "optional-storage"
description = "No minimum geological-storage target"

[storage]
requirement = "none"
minimum_cumulative_activity = 0
```

`model.toml` is loaded first and the selected scenario is applied second.
Unknown scenario sections or settings fail validation, and the complete merged
configuration—not only the override—is recorded with the Gold artifact.

Pipeline scenarios can apply the Silver ``cost_distance_multiplier`` associated
with every directed ``Ri-Rj`` edge without changing the graph's physical
``distance_km``. The supported ``[pipeline_costs].impedance_scope`` values are:

- ``none``: use physical distance for all pipeline costs;
- ``eos_capex_only``: use weighted distance only for pipeline EOS CAPEX tables
  (``cost_invest`` and/or EOS ``cost_invest_eos``); and
- ``all_km_dependent``: use weighted distance for pipeline CAPEX tables, fixed
  OPEX, and variable OPEX.

For example, a scenario that applies the geographic bias only to pipeline CAPEX
contains:

```toml
[pipeline_costs]
impedance_scope = "eos_capex_only"
```

When weighting is enabled, schema construction requires exact one-to-one edge
coverage from the matching Silver artifact under
``data_files/processed/pipeline_impedance/<build-id>/edges/``. Truck and
electricity-transmission costs always retain physical distance.

Disable electricity transmission for a scenario with:

```toml
[transport_modes]
transmission_enabled = false
```

This omits transmission technologies, exchange processes, and costs from Gold;
local electricity supply remains available. The default is `false`, including for
older configuration files. Enable it explicitly with `transmission_enabled = true`
for exploratory scenarios; transmission costs remain unvalidated. Silver evidence
is reusable across both settings.

After building Bronze, run `geocanoe-configure` to open the unified interface for
Silver construction, Gold scenarios, and TEMOA run configuration. Use `--tab gold`
or `--tab temoa` to select a module directly.

Pipeline capacity ceilings can be increased independently by technology by
tiling the complete H2-derived EOS capacity-cost curve end-to-end. The default
count of one preserves the original curve. A scenario can override only the
technologies under study; unspecified technologies retain their global counts:

```toml
[pipeline_costs.eos_stack_counts]
CO2_PIPE = 3
```

For a count of three, the second and third copies are offset by one and two
times the original curve's terminal capacity and cumulative cost. This produces
one continuous EOS curve with three times the capacity ceiling. It does not add
an integer pipeline-count variable: solved capacity divided by the original
terminal capacity is a post-processed pipeline-equivalent count. Each repeated
segment continues to use TEMOA's existing EOS binary selection.

The two time boundaries define exactly one optimization period, `[2025, 2050)`,
with a 25-year duration. Temoa optimizes one representative year and assumes its
capacity and activity repeat in every year of that period. Accordingly, the
`constant` emissions projection leaves the Silver facility layer as an observed
annual baseline and encodes it unchanged, apart from converting kilotonnes to
tonnes. Thus `1 kt CO2e/year` in Silver becomes `1,000 t CO2e/year` of Gold
`LimitCapacity`. A conceptual 25-year total may be calculated as `1,000 x 25 =
25,000 t CO2e` for reporting, but that total must not be used as the annual
capacity limit. Physical CO2 quantities are not discounted. Temoa applies the
3% global rate only when converting annual costs to present value.

The only currently supported emissions projection is `constant`; any other
value fails configuration validation. It encodes the observed annual baseline
as representative-year availability without multiplying it by period length.

For a carbon-policy or net-zero study, explicitly choose a positive carbon
storage target OR a positive atmospheric emissions price in the scenario.
The global defaults select neither: a run with neither is an unpriced baseline,
not a net-zero policy. There is no default storage percentage or carbon price.
Choose values for the research question and modeled system. High carbon prices
or storage targets near 100% can result in long model solve times.

For example, the current comparison arbitrarily selects a 75% point-source
storage target; this is a run-specific choice, not a default or recommendation:

```toml
[storage]
requirement = "minimum_point_source_fraction"
point_source_fraction = 0.75  # Arbitrary value selected for this comparison.
minimum_cumulative_activity = 0
```

Gold resolves this share against the actual annual regional CO2 baseline after
study-area filtering and graph snapping, using the same included point-source
emissions as `CO2_CAP` availability. The annual injection minimum is the share
times that baseline; the cumulative target also multiplies by period duration.
Both the denominator and resolved target are recorded in the Gold manifest.
Excluded facilities and future DAC supply are not included. This avoids
overcommitting the point-source supply through a fixed tonnage chosen for a
different model, but network, fuel-production, and geological constraints can
still limit feasibility. Fractions must be greater than zero and at most one;
100% may leave insufficient carbon for fuel production. The current
`net_zero.toml` run selects 75%; choose a target or price for each new study.
Its historical filename does not imply full net zero.

For explicit absolute targets, `requirement = "minimum_cumulative_activity"` treats
`minimum_cumulative_activity` as a system-wide storage target over the complete
model period. Because Temoa's `LimitActivity` is annual, Gold divides that target
by the period length before encoding the `CO2_INJECT` lower bound. For example,
7.5 billion tonnes over 25 years is encoded as 300 million tonnes/year. The
configured target must be positive. With `requirement = "none"`, it must remain
zero and geological storage is available but optional.

The alternative `emissions_price` policy chooses storage in response to an
atmospheric emissions price using only the installed Temoa v4 schema. Create
a local, ignored scenario overlay with:

```toml
[emissions]
policy = "emissions_price"
price_per_tonne = 100
fallback_gasoline_emission_factor = 0

[storage]
requirement = "none"
minimum_cumulative_activity = 0
point_source_fraction = 0
```

The price is illustrative and must use the same currency basis as the other
Gold costs, per tonne of emissions. Temoa applies period duration and financial
discounting; Gold does not multiply the price by 25. `policy = "none"` preserves
the original model and requires a zero price and zero fallback factor. A zero
price with `emissions_price` keeps carbon accounting active for a comparison run.
The existing minimum-storage target remains separately configurable and can be
combined with a price, although pure price-driven runs should disable that floor.
Geological storage capacity upper bounds still apply in either policy mode.

Gold adds a bookkeeping `CO2_BASELINE` process whose annual output equals the
mapped facility baseline, fixed by `limit_capacity` and
`limit_annual_capacity_factor`. `CO2_CAP` draws from this conserved `co2_raw`
commodity, and `CO2_RELEASE` provides an explicit atmospheric release route for
raw or captured CO2. `emission_activity` and `cost_emission` charge releases;
`CO2_INJECT` receives no storage payment or negative emissions coefficient.
Existing capture and injection efficiencies must be one in this first version.
CO2 transport losses, if introduced through efficiency, are also charged.

All facility carbon entering fuel production is assumed eventually released
within the horizon, including conversion losses, and is charged once at the
CO2-consuming production process. This avoids crediting temporary utilization
as permanent storage and avoids charging that same carbon again at combustion.
The current Silver baseline is in CO2e and retains the existing model's CO2e-to-
physical-CO2 proxy; gas-specific capture fractions are not introduced here.
Upstream fuel and electricity emissions are outside this initial boundary.

`GSL_BACKUP` supplies gasoline demand directly from `ethos` when synthetic fuel
is not selected. Its combustion emissions remain
unpriced with `fallback_gasoline_emission_factor = 0`, as deliberately chosen
for the first scenario. A later scenario may specify a combustion factor in
tonnes CO2 per tonne gasoline to charge this route separately. An unpriced
fallback can be preferred when facility carbon is more valuable for storage.
This is a facility-abatement scenario, not a full-system net-zero claim.

Exports include `CO2AccountingSummary` with annual facility baseline, capture,
storage and atmospheric emissions, plus `GasolineSupplySummary` separating
synthetic delivery through `gsl` and direct conventional backup delivery.
Capture is an intermediate carbon metric. Across the system, annual baseline equals stored carbon plus
facility atmospheric emissions; regional balances additionally involve imports
and exports. Multiply annual physical totals by period years only for cumulative
reporting. Native `output_emission` and `output_cost` retain the solver's emissions
and cost results. A net-emissions-cap policy is not yet implemented in GeoCANOE;
Temoa v4's `limit_emission` table provides the future extension point.

See [emissions accounting and CANOE alignment](docs/emissions-accounting.md)
for the provincial-sector source comparison, confirmed schema conventions,
intentional boundary differences and remaining database-level verification.

Gasoline demand follows the same representative-year convention. Silver maps
population-centre proxy coordinates onto every configured basemap, aggregates
annual tonnes by region, and preserves zero-demand regions. Gold selects the
artifact matching its build ID and basemap, validates exact graph-region
coverage, and writes positive regional values unchanged to `Demand` in
`t/year`; it does not snap gasoline points again or multiply demand by 25.
Solved annual gasoline flow can be multiplied by 25 for a cumulative
single-period report, but the cumulative value must not be supplied as
`Demand`.

### CanCO₂ storage repository layout

The geological-storage workflow can read the unified CanCO₂
Silver GeoPackage directly from a local `canco2-storage` checkout. With no
environment-variable overrides, the repositories must use this layout:

```text
repos/
├── canco2-storage/
│   └── data/
│       └── processed/
│           └── unified_storage/
│               └── <timestamp>_CanadaGeologicalStorageUnified_<version>.gpkg
└── temoa-upstream/
    └── temoa_geospace/
```

For example, the current Windows development layout is:

```text
C:\Users\aviga\Research\repos\canco2-storage
C:\Users\aviga\Research\repos\temoa-upstream\temoa_geospace
```

The acquisition module and exploratory notebook derive the shared `repos/`
directory from the GeoCANOE project root and search:

```text
<canco2-storage>/data/processed/unified_storage/
```

CanCO₂ output filenames begin with a sortable `YYYYMMDD_HH` timestamp. When
the directory contains multiple matching GeoPackages, acquisition selects the
lexicographically newest filename and prints the selected path. This is
convenient for exploration but permits the input to change when CanCO₂ is
rebuilt.

For a reproducible model run, pin the exact GeoPackage for the current shell:

```powershell
$env:CANCO2_STORAGE_GPKG = "C:\Users\aviga\Research\repos\canco2-storage\data\processed\unified_storage\20260918_13_CanadaGeologicalStorageUnified_AV_v2.gpkg"
```

If the repositories do not use the default relative layout, configure the
CanCO₂ repository root instead:

```powershell
$env:CANCO2_STORAGE_REPO = "D:\Research\repos\canco2-storage"
```

`CANCO2_STORAGE_GPKG` takes precedence over `CANCO2_STORAGE_REPO`. The former
pins one immutable input; the latter retains automatic newest-file discovery.
These variables are consumed by the acquisition module and exploratory storage
notebook; they do not yet constitute a packaged inter-project API.

Acquire the selected release and its companion metadata files into the
GeoCANOE raw layer with:

```bash
python -m geocanoe.acquisition.co2_storage
```

The acquisition writes
`data_files/raw/canco2_storage/selected_release.txt`. The Silver transformation
uses that selection instead of re-evaluating timestamps, so an exact
`CANCO2_STORAGE_GPKG` pin remains reproducible even when the raw directory
contains several releases. Running acquisition again updates the selection.

## Workflow

On a fresh checkout, generate both pipeline datasets before running Silver.
Use the project environment from the repository root. The sample build also
requires its Bronze sources.

```bash
python -m geocanoe.costs.pipelines.prepare
geocanoe-build-silver \
    --config config/build_profiles/sample_build_profile.toml
```

The silver workflow validates dependencies and executes the configured preprocessing stages in dependency order.

NHN is transformed after basemaps because the configured study-area boundary
defines the spatial subset. `registry/geospatial_sources.yaml` inventories all
external geospatial Bronze sources using named fixed or globbed artifacts.
Optional source-layer mappings and coded domains support specialized Silver
stages; the build profile's `[hydrography]` tables select readable NHN classes
and minimum source area/length thresholds. Outputs are written to:

```text
data_files/processed/nhn/{study_area}_filtered_hydrography.gpkg
data_files/processed/nhn/{study_area}_hydrography_summary.csv
data_files/processed/nhn/{study_area}_hydrography_manifest.json
data_files/processed/nhn/preview/*.png
```

### Raw acquisition

The preferred entry point coordinates all seventeen registered Bronze stages:

```bash
geocanoe-build-bronze
```

Use `--stages` to run a subset, such as
`geocanoe-build-bronze --stages aboriginal_lands nhn`. Acquisition
modules may also be run independently when one source needs to be refreshed:

```bash
python -m geocanoe.acquisition.basemaps
python -m geocanoe.acquisition.residential
python -m geocanoe.acquisition.gasoline_demand
python -m geocanoe.acquisition.aboriginal_lands
python -m geocanoe.acquisition.nrn
python -m geocanoe.acquisition.nhn
python -m geocanoe.acquisition.emissions
python -m geocanoe.acquisition.co2_storage
python -m geocanoe.acquisition.land_cover
python -m geocanoe.acquisition.protected_areas
python -m geocanoe.acquisition.wind_turbines
python -m geocanoe.acquisition.solar_facilities
python -m geocanoe.acquisition.era5_renewables
python -m geocanoe.acquisition.atb
python -m geocanoe.acquisition.economics
python -m geocanoe.acquisition.fuel_supply
python -m geocanoe.acquisition.gem_pipelines
```

`gem_pipelines` verifies the tracked October 2026 source package in place; it
does not scrape or download GEM. `fuel_supply` imports a complete EIA response
through the configured CANOE_CLOUD source. See the
[ROW integration](docs/existing-ng-row-integration.md) and
[fuel-price workflow](docs/canoe_fuel_silver.md) for source and cache requirements.

Primary outputs:

```text
data_files/raw/basemaps/
data_files/raw/residential/lda_000b21a_e.shp
data_files/raw/residential/98100015.csv
data_files/raw/gasoline_demand/fuel_sales/23100066.csv
data_files/raw/gasoline_demand/fuel_sales/23100066_MetaData.csv
data_files/raw/gasoline_demand/population_centres/lpc_000b21a_e.shp
data_files/raw/gasoline_demand/population_centres/lpc_000b21a_e.xml
data_files/raw/gasoline_demand/gasoline_demand_acquisition_manifest.json
data_files/raw/aboriginal_lands/AL_TA_CA_*_eng.shp
data_files/raw/aboriginal_lands/aboriginal_lands_wms_capabilities.xml
data_files/raw/aboriginal_lands/aboriginal_lands_acquisition_manifest.json
data_files/raw/nrn/{PROVINCE}/
data_files/raw/nhn/rhn_nhn_hhyd.gpkg
data_files/raw/nhn/nhn_wms_capabilities.xml
data_files/raw/nhn/nhn_acquisition_manifest.json
data_files/raw/emissions/co2_large_facilities_2024/
data_files/raw/canco2_storage/
data_files/raw/land_cover/
data_files/raw/protected_areas/
data_files/raw/wind_turbines/
data_files/raw/solar_facilities/
data_files/raw/era5/
data_files/raw/atb/
data_files/raw/economics/
```

`registry/geospatial_sources.yaml` schema v2 inventories these sources by
stable ID. Each source declares a Bronze root and named artifacts using fixed
paths or globs; source-layer mappings and coded domains are optional extensions
used where downstream transformations require them.

#### Residential Census acquisition

The `residential` Bronze stage acquires the 2021 dissemination-area
cartographic boundary archive and Statistics Canada table 98-10-0015-01. It
validates the national boundary as the 57,932-feature EPSG:3347 cartographic
release and checks the table for the fields required by a later DGUID join.
Bronze preserves the national source records; Ontario filtering, population-
density selection, and impedance-factor derivation belong in Silver.

Run only this Bronze stage with:

```bash
geocanoe-build-bronze --stages residential
```

#### Gasoline-demand acquisition

The `gasoline_demand` Bronze stage groups its gasoline-specific inputs under
one domain root with separate source folders. It acquires Statistics Canada
table 23-10-0066-01, including its distributed metadata CSV, and the 2021
national population-centre cartographic boundary file, including its XML
metadata. The stage validates the presence of net-gasoline observations and
the EPSG:3347 population-centre release: 1,030 provincial-part records
representing 1,026 unique centres (four centres cross provincial boundaries).

The acquisition manifest records the Natural Resources Canada petroleum-
distribution page as methodological support for representing selected
population centres as regional bulk-terminal proxies. That page is not treated
as a geocoded terminal inventory. Dissemination-area population weights are
reused from the `residential` Bronze stage rather than copied into the gasoline
folder.

Run only this Bronze stage with:

```bash
geocanoe-build-bronze --stages gasoline_demand
```

#### National Hydro Network acquisition

The `nhn` Bronze stage acquires the Canada-wide English hydrographic-feature
archive, `rhn_nhn_hhyd.gpkg.zip`, from the official [NRCan GeoPackage download
directory](https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_nhn_rhn/gpkg_en/CA/).
It also snapshots the official [NHN WMS capabilities
XML](https://open.canada.ca/data/en/dataset/a4b190fe-e090-4e6d-881e-b87956c07977/resource/f6ca81dd-a1ee-4002-ac94-bfaa1118e8ea)
as source metadata.

Because the archive is approximately 15 GB, the stage validates and reuses an
existing `rhn_nhn_hhyd.gpkg` before attempting any archive download. New
downloads use resumable `.part` files and show byte progress, transfer rate,
and ETA. Extraction is atomic, and validation checks the expected NHN layer
family, EPSG:4617 source CRS, and required waterbody classification fields.
After successful GeoPackage and metadata validation, the approximately 15 GB
ZIP is deleted by default; pass `--keep-nhn-archive` to retain it.

Run only this Bronze stage with:

```bash
geocanoe-build-bronze --stages nhn
```

Use `--overwrite` only when the national archive should be downloaded and
extracted again.

#### Aboriginal Lands acquisition

The `aboriginal_lands` Bronze stage acquires the Canada-wide English
`AL_TA_CA_SHP_eng.zip` distribution from the official [NRCan Aboriginal Lands
download directory](https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_al_ta/shp_eng/).
It preserves the versioned source shapefile name, snapshots the official WMS
capabilities XML, validates polygon geometry, EPSG:4617, and identifying source
fields, and writes an acquisition manifest. The ZIP is deleted after successful
validation unless `--keep-aboriginal-lands-archive` is supplied.

Run only this Bronze stage with:

```bash
geocanoe-build-bronze --stages aboriginal_lands
```

The Silver `aboriginal_lands` stage normalizes the registered source polygons,
clips them to the study area, and converts the configured classes into pipeline-
impedance evidence. That evidence is combined with population and NHN evidence
by the later `pipeline_edge_impedance` stage; it is not currently a general
technology-siting exclusion layer.

### Silver preprocessing stages

The current Silver workflow includes eighteen stages in canonical dependency
order:

1. legacy site province mapping for the existing LCOE/electricity workflow;
2. gasoline-demand proxy selection and DA-to-proxy assignment;
3. provincial gasoline-sales allocation to the selected proxies;
4. emissions preprocessing;
5. hydrogen-pipeline capacity-cost preprocessing;
6. hydrogen-pipeline fitting and the separate CO₂ pipeline cost stage;
7. study-area basemap construction;
8. proxy-demand mapping onto every configured basemap resolution;
9. Aboriginal Lands pipeline-impedance preprocessing;
10. population-density pipeline-impedance preprocessing;
11. registered NHN hydrography filtering and clipping;
12. NHN pipeline-impedance preprocessing;
13. onshore CO₂ storage-to-basemap integration;
14. regional adjacency construction;
15. aggregation of polygon evidence onto graph-edge cost multipliers;
16. processed road-network construction;
17. road-connectivity mapping; and
18. renewable weather, land eligibility, resource assignment, profiles,
    capacity limits, costs, contracts, and previews.

These stages are implemented under `src/geocanoe/` and orchestrated by `geocanoe.execution.silver`.

Important silver outputs include:

```text
data_files/old_files/legacy_inputs/
data_files/processed/emissions/
data_files/processed/costs/
data_files/processed/basemaps/
data_files/processed/nhn/
data_files/processed/pipeline_impedance/<build-id>/
data_files/processed/co2_storage/
data_files/processed/graph/
data_files/processed/nrn/
data_files/processed/road_connectivity/
data_files/processed/gasoline_demand/<build-id>/
data_files/processed/renewables/<profile>/<resolution>/<run-id>/
```

The gasoline stages support all ten provinces and three territories. Configure
them in the build profile:

```toml
[gasoline_demand]
sales_year = 2024
gasoline_density_t_per_litre = 0.00074

[gasoline_demand.proxies]
strategy = "population_threshold"
minimum_population = 100000
candidate_minimum_population = 30000
empty_jurisdiction_policy = "largest_population_centre"
anchor_registry = "registry/gasoline_supply_anchors.csv"

[gasoline_demand.proxies.additional_hubs]
# Used by supply_anchors_plus_fill, for example:
# ON = 5
```

`population_threshold` selects the official 2021 population-centre class at or
above the configured threshold. `supply_anchors_plus_fill` begins with the
controlled anchor registry and greedily adds eligible centres that most reduce
population-weighted DA-to-proxy distance. A jurisdiction with no qualifying
centre or registered anchor receives its largest population centre, so a
national build always covers all 13 jurisdictions.

Every DA is assigned to the nearest selected proxy within its own jurisdiction.
Provincial net gasoline sales from Statistics Canada table 23-10-0066-01 are
then allocated by assigned 2021 DA population. The output audit reconciles both
allocation weights and litres to the source total. DAs whose published
population is unavailable remain in the crosswalk with zero allocation weight
and an explicit availability flag.

The NRCan distribution-network illustration is qualitative rather than a
terminal inventory. Accordingly, `registry/gasoline_supply_anchors.csv`
distinguishes centres explicitly named in NRCan text from centres inferred from
the map; these are modelling controls, not claims about physical terminal
locations. Silver outputs include selected proxy geometry, the DA crosswalk,
catchment diagnostics, demand by proxy, allocation audits, and a manifest. Gold
consumes the resolution-matched `regional_gasoline_demand` layer directly by
region. The legacy LCOE/electricity site workflow remains unchanged pending
separate research. The former `data_files/demand.csv` input is retained only as
`data_files/old_files/demand.csv` for provenance and is not consumed by Silver
or Gold.

The `gasoline_basemap` stage writes a source-point PNG before grid assignment,
then maps every proxy to a cell in each compatible basemap. Point-in-cell matches
are preferred; coastal or otherwise uncontained points fall back to the nearest
cell whose centroid belongs to the same jurisdiction. Multiple proxies in one
cell are aggregated. Each resolution receives a GeoPackage with
`regional_gasoline_demand` and `gasoline_region_crosswalk` layers, equivalent
CSVs, a conservation audit, and a mapping PNG under:

```text
data_files/processed/gasoline_demand/<build-id>/
    preview/gasoline_demand_proxies.png
    basemaps/<basemap-stem>_gasoline_demand.gpkg
    basemaps/<basemap-stem>_regional_gasoline_demand.csv
    basemaps/<basemap-stem>_gasoline_region_crosswalk.csv
    basemaps/<basemap-stem>_gasoline_mapping_audit.csv
    basemaps/preview/<basemap-stem>_gasoline_demand_mapping.png
```

The storage stage can also be run independently after basemap construction:

```bash
python -m geocanoe.geospatial.co2_storage \
    --config config/build_profiles/sample_build_profile.toml
```

For each compatible basemap, the stage writes one GeoPackage containing
`regional_storage_evidence` and `storage_region_crosswalk` layers, equivalent
inspection CSVs, and a mapping PNG. A separate PNG previews the normalized
source features. The crosswalk preserves feature and storage-unit lineage and
overlap metrics; it does not allocate or sum geological capacity by model
region.

The current basemaps represent the onshore model domain. Source features outside
that domain are retained in the source preview but do not create offshore model
regions. Offshore integration is deferred until an appropriate digital census
boundary and offshore regionalization are available.

### Schema encoding

Encode a selected geospatial configuration into a CANOE/TEMOA database:

```bash
geocanoe-build-schema \
    --config config/build_profiles/sample_build_profile.toml \
    --scenario registry/scenarios/baseline.toml
```

or:

```bash
python -m geocanoe.schema.build \
    --config config/build_profiles/sample_build_profile.toml \
    --scenario registry/scenarios/baseline.toml
```

If `--scenario` is omitted, the committed `baseline.toml` is used. The schema
workflow therefore combines three inputs:

```text
Silver build profile + registry/model.toml + selected scenario.toml
                                      ↓
                         validated effective configuration
                                      ↓
                              Gold SQLite + manifest
```

It resolves a compatible basemap, graph, road layer, and road-connectivity
product; snaps tabular and point inputs to graph nodes; rebuilds
topology-dependent CANOE/TEMOA tables; applies the effective model assumptions;
validates the encoded database; and writes:

```text
data_files/processed/schema/
    gold_<build-id>_<scenario-id>_<fingerprint>_<barcode>.sqlite
    gold_<build-id>_<scenario-id>_<fingerprint>_<barcode>.manifest.json
```

For example:

```text
gold_onqc_baseline_a1b2c3d4_c02c0de5.sqlite
gold_onqc_baseline_a1b2c3d4_c02c0de5.manifest.json
```

The eight-character fingerprint is deterministic and incorporates the complete
normalized build profile, the selected basemap, the effective merged model
configuration, and a digest of the GeoCANOE schema-builder and installed Temoa
backend source. A builder or backend change therefore produces a different Gold
filename even when the scenario and Silver configuration are unchanged. The
adjacent manifest stores the full implementation digest, resolved paths, and
values needed to interpret or reproduce the artifact. The final eight-character
barcode is unique to each build invocation, so an otherwise identical rebuild is
written beside earlier schemas instead of overwriting them.

Gold uses McCoy and Rubin for CO₂ investment and Transition Accelerator for
H₂ investment. Methanol and gasoline use H₂ investment proxies. All four
use H₂ variable O&M. Non-H₂ fixed costs still use a capacity-based proxy.
Gold assigns investment and fixed costs to one direction of a shared
corridor and charges variable costs on actual directional flow.

The [pipeline cost controls](docs/pipeline-fixed-om-decision.md) cover
linear and piecewise-linear investment, H₂ fixed O&M and pre-stack segment
counts. The default projected grid is 25 km. For the completed 30 km
provincial run, use the paired [benchmark inputs](docs/benchmarks/pipeline-eos/index.md).
See the [pipeline work plan](docs/pipeline-model-work.md) for open assumptions.

### Existing natural-gas ROW and controlled pipeline costs

The sample build profile enables GEM pipeline evidence. Bronze verifies the
tracked source package; Silver catalogs eligible source parts and flags existing
graph corridors where the same continuous part occupies both cells and crosses
their shared boundary. It adds no transport edges or existing capacity.

Git tracks `h2_pipeline.toml`, `co2_pipeline.toml` and the workbook validation
profile under `data_files/models/cost_models/transport/`. The generated CSVs
and manifests under `prepared/current/{h2,co2}/` stay local. Repeat preparation
after engineering or economic input changes. See the [quickstart](docs/quickstart.md)
for alternate profiles and recovery of stale bundles.

Silver verifies the fixed observations and fits greenfield and no-ROW cost curves
independently. Excel remains a pinned numerical reference and is not needed for
the default build. Gold validates evidence and cost-bundle checksums.

The committed Gold defaults select `row_cost_model = "no_row_curve"` and
`row_penalty_policy = "retain"`. Component-derived savings vary with diameter;
the separate `multiplier` mode never stacks its discount with that curve.
`override` removes spatial penalties from eligible ROW CAPEX only, preserving
the selected OPEX policy. A profile with ROW disabled requires a scenario with
`row_cost_model = "none"`.

See [ROW integration](docs/existing-ng-row-integration.md) for filters, evidence,
scenario overlays and UI controls, and the
[engineering model](docs/h2-pipeline-engineering-model.md) for equations,
workbook parity and remaining assumptions. Evidence does not establish usable
land rights or physical pipe reuse.

Conventional gasoline supply and synthetic share constraints are documented in
the [fuel-price workflow](docs/canoe_fuel_silver.md) and
[gasoline scenario guide](docs/synthetic-gasoline-share.md). Renewable runs use
dated directories, reuse existing source identities and expose completion
history; see [renewable outputs](docs/renewables_silver.md).

### Single-scenario execution

Scenarios can exclude individual transport technologies while retaining other
commodities and modes. For example, add this to a scenario's existing transport
settings to require local hydrogen supply at methanol and gasoline synthesis nodes:

```toml
[transport_modes]
disabled_technologies = ["H2_PIPE", "H2_TRUCK"]
```

The list replaces the global default list and applies in addition to the road
and pipeline master switches. Names must match `registry/transport_techs.csv`;
unknown names fail schema construction. This enforces supply within the same
model node, without combining plant technologies or costs. Rebuild the Gold
schema to apply the setting; existing databases and active solves are unaffected.

Generate the first TEMOA v4 run configuration after installing GeoCANOE:

```bash
geocanoe-init-temoa-config
```

The command reads the canonical `tutorial_assets/config_sample.toml` resource
from the active TEMOA package (including the editable sibling checkout) and
writes the adapted starter file to `config/temoav4/config_sample.toml`
automatically. GeoCANOE does not maintain a second copy of TEMOA's complete
configuration template and no changes to the TEMOA source checkout are
required. The generated config enables EOS, selects Gurobi, applies a 1% MIP
optimality gap (`MIPGap = 0.01`) over TEMOA's otherwise unchanged solver
defaults, and disables dual output for the mixed-integer EOS model.
`geocanoe-run` replaces its placeholder database paths with the selected
isolated working database before solving.

The generated file is intentionally ignored by Git. Regenerate it after
updating or switching the active TEMOA checkout, or replace an existing
generated copy, with:

```bash
geocanoe-init-temoa-config --force
```

Run CANOE/TEMOA from an encoded SQLite database:

```bash
geocanoe-run
```

or:

```bash
python -m geocanoe.execution.run
```

The execution workflow selects an encoded database and TEMOA configuration, creates a timestamped run directory, records provenance and file hashes, archives the input database, executes TEMOA, archives the solved database, and exports available `Output*` tables.

Typical outputs:

```text
output_files/<timestamped_run>/
    input_*.sqlite
    solved_*.sqlite
    manifest.json
    effective_*.toml
    configs/
        build.toml, model.toml, schema.toml, temoav4.toml, batch.toml
        index.json
    *_interactive_folium.html
    map_generation.log
    logs and provenance records
    excel_outputs/
        output_tables.xlsx
```

### Batch execution

Successful runs automatically generate an interactive map from the archived
solved database. Pass `--no-map` to the single-run command to skip this step.
Map failures are recorded separately in the run manifest and log and do not
change a successful solver result.

The `configs/` folder preserves the original build profile, model defaults,
schema scenario, solver configuration, and batch selection when available.
`index.json` records source paths, SHA-256 hashes, and whether each source came
from a schema-build snapshot or was copied at run time. New Gold manifests
embed build-time TOML snapshots; older schemas retain their resolved settings
and explicitly label copies of current source files. Missing sources are listed
as unavailable. The effective solver config remains alongside the archived
databases. Rerunning a solve uses the archived input database; rebuilding Silver
or Gold still requires the original datasets and matching software.

Run an ordered set of solver configurations:

```bash
geocanoe-batch --config config/batch_profiles/batch_run.toml
```

or:

```bash
python -m geocanoe.execution.batch     --config config/batch_profiles/batch_run.toml
```

Each model run is launched as an independent subprocess through `geocanoe.execution.run`. Batch state is written incrementally to:

```text
output_files/batches/<batch_name>_<timestamp>/
    batch_manifest.json
    batch_results.csv
    batch.log
```

### Diagnostics

Run the central diagnostics command and choose one of two workflows:

```powershell
geocanoe-diagnostics
```

Choose `inputs` to select a Silver build profile and its processed basemap. The
baseline model scenario is used by default; pass `--scenario` to audit another
Gold variant. The suite derives the same compact artifact identity and then runs
spatial, schema, technology-readiness, numeric, and unit checks.

Choose `outputs` to select a solved SQLite run and check commodity balance, edge
flow capacity, and objective-cost consistency. Both workflows write CSV evidence
by default.

For a scripted run, selections can be provided directly:

```powershell
geocanoe-diagnostics inputs --config config/build_profiles/sample_build_profile.toml --basemap provinces_only_basemap_25km_centroid --scenario registry/scenarios/baseline.toml
geocanoe-diagnostics outputs output_files/<run>
```

Unit findings remain warnings because legacy schemas contain incomplete unit
metadata.

Model execution runs pre- and post-solve diagnostics in non-blocking `report`
mode by default. Select the policy explicitly with
`scripts/main_run.py --diagnostics {off,report,strict}`. Strict mode stops before
the solve when input diagnostics fail and marks post-solve validation failures in
the run manifest. Failed solver runs retain their working database and record any
postmortem diagnostics that can still be evaluated.

### Export solved output tables

Export available `Output*` tables from a solved SQLite database:

```bash
geocanoe-export
```

or:

```bash
python -m geocanoe.analysis.exports
```

The exporter writes each selected table to a separate worksheet in a single
Excel workbook, adds a `CO2StorageSummary` worksheet when solved `CO2_INJECT`
flows are present, and validates worksheet dimensions against Excel limits. If
`OutputNetCapacity` and `cost_invest_eos` are available, it also writes a
`PipelineCapacitySummary` worksheet. That derived table reports installed
capacity, the original one-curve EoS capacity, and their ratio as a fractional
`eos_pipeline_count` (for example, `2.7`). Reverse transport orientations are
canonicalized before capacity is counted. The ratio measures capacity in units
of one full design. The pipeline map shows links with reported flow, so its
count can be smaller than the count of installed corridors.

### Interactive mapping

Generate an interactive Folium map from a solved scenario:

```bash
geocanoe-map
```

or:

```bash
python -m geocanoe.analysis.maps
```

The mapping workflow infers the associated geospatial products from the selected
solved database, decodes transport pseudo-regions back to graph edges, separates
parallel active transport corridors for visualization, and exports an interactive
Leaflet/Folium HTML map with layer controls, tooltips, and popups. Solved
`CO2_INJECT` output appears as a purple `CO2 storage` node layer. Pipeline
tooltips and popups include the same fractional EoS pipeline count when the
solved net-capacity and EoS curve tables are present.

New maps also include a region-selection panel with individual clicks, exact-ID
search, and rectangle/polygon tools. Open the map with
`python -m geocanoe.analysis.selections --db "output_files/RUN/model.sqlite"`
to save named selections under that run's `region_selections/` folder. Reuse them
for scoped Excel exports or read-only SQL queries; see
[region-selection instructions](docs/region_selections.md).

## Canonical execution order

```text
raw acquisition
    ├── basemaps
    ├── residential and gasoline-demand sources
    ├── Aboriginal Lands
    ├── NRN
    ├── NHN
    ├── emissions
    ├── CanCO₂ storage evidence
    ├── land cover, protected areas, and existing renewable facilities
    ├── ERA5 renewable weather and ATB technology data
    └── economics source snapshots
        │
        ▼
silver preprocessing
    ├── legacy inputs
    ├── emissions
    ├── verified prepared H2 greenfield/no-ROW cost observations
    ├── H₂ and CO₂ pipeline cost models
    ├── basemaps
    ├── gasoline proxy allocation and basemap mapping
    ├── Aboriginal Lands, population, and NHN impedance evidence
    ├── pipeline edge impedance
    ├── hydrography and CO₂ storage evidence
    ├── adjacency
    ├── existing NG pipeline catalog and shared-boundary ROW evidence
    ├── roads
    ├── road connectivity
    └── renewable land eligibility, resource assignment, profiles, and bounds
        │
        ▼
schema encoding
        │
        ▼
single-run or batch CANOE/TEMOA execution
        │
        ├── Excel output export
        └── interactive Folium mapping
```

The silver preprocessing branches are dependency-aware rather than strictly linear. For example, emissions and pipeline-cost preprocessing can be rerun independently when their source data change.

## Package architecture

The package is organized by semantic responsibility rather than by the libraries used internally:

- `geocanoe.acquisition` — raw external data retrieval and extraction;
- `geocanoe.preprocessing` — generic or transitional preprocessing;
- `geocanoe.geospatial` — spatial graph, basemap, road, and connectivity construction;
- `geocanoe.emissions` — emissions-domain processing;
- `geocanoe.costs` — engineering and economic cost-model preparation;
- `geocanoe.schema` — CANOE/TEMOA schema encoding and database persistence;
- `geocanoe.execution` — workflow orchestration and model execution;
- `geocanoe.analysis` — solved-output exports and visualization;
- `geocanoe.config` — configuration parsing and validation;
- `geocanoe.registry` — canonical dataset and stage metadata.

Shared repository-root discovery is provided by `geocanoe.paths`; package modules should not depend on hardcoded `Path(__file__).parents[...]` assumptions.

## Intermediate products

Important processed directories include:

```text
data_files/processed/basemaps/
data_files/processed/co2_storage/
data_files/processed/graph/
data_files/processed/nhn/
data_files/processed/pipeline_impedance/
data_files/processed/existing_ng_row/
data_files/processed/nrn/
data_files/processed/road_connectivity/
data_files/processed/gasoline_demand/
data_files/old_files/legacy_inputs/
data_files/processed/emissions/
data_files/processed/costs/
data_files/processed/renewables/
data_files/processed/schema/
```

These products are intended to be inspectable and reproducible. Rebuilding a stage may overwrite its own output files, but stages should not append duplicate records to existing GeoPackages or SQLite databases without first replacing or rebuilding the target product.

## Model formulation notes

Geospatial-CANOE represents model regions as graph nodes and candidate transport corridors as graph edges. Pipeline and electricity-transmission technologies may use the full candidate graph, while truck technologies are restricted to road-enabled edges under the selected connectivity method.

The current transport infrastructure formulation uses piecewise capacity-cost segments and therefore introduces integer or binary decisions. Development runs commonly use a non-zero MIP gap to reduce solve time. Scientific runs should document the selected solver, optimality gap, time limit, and termination status.

## Current limitations

- centroid retention and rook adjacency are the primary implemented basemap and neighbourhood methods;
- rail and marine transport are not implemented; existing natural-gas routes
  supply ROW evidence, not reusable pipe capacity or legal land rights;
- pipeline routing follows candidate graph corridors with configurable
  Aboriginal Lands, population-density, and hydrography cost impedance rather
  than least-cost pathfinding over a continuous routing surface;
- CO₂ operating costs and liquid-fuel pipeline costs still use H₂ proxies;
- national renewable profiles currently represent one configured ERA5 weather
  year rather than a long-term climatology or multi-weather-year ensemble;
- renewable capacity estimates use scenario-level deployment-density and land-
  eligibility assumptions rather than parcel-scale siting or transmission
  interconnection studies;
- resource-assigned wind fixes each region's T1-T4 design mixture before the
  solve, while selectable designs share an aggregate regional wind bound;
- current economic normalization covers adopted workflows, but inherited and
  unlabeled legacy costs still require source-by-source reconciliation;
- geological storage includes mapped P50 capacity bounds but not injection-rate,
  pressure, plume-migration, or offshore-storage constraints;
- the schema workflow targets the installed TEMOA v4 database contract and is
  not intended to remain backward compatible with legacy TEMOA schemas;
- multi-period scenario logic, uncertainty analysis, and multi-weather-year
  sensitivity analysis are still under development;
- batch resume/retry settings are present in configuration but full persistent resume semantics are not yet implemented.

## Planned development

Priority extensions include:

- CO₂ line charges and dedicated fuel and natural-gas pipeline models;
- geological CO₂ injectivity and rate constraints, offshore storage, DAC,
  BECCS, and additional carbon-management pathways;
- rail and marine transport, physical reuse of existing gas pipelines, and
  validated electricity-transmission costs;
- e-diesel, e-SAF, and e-methanol pathways;
- multi-period optimization, representative time slices, and multi-year weather
  sensitivity;
- terrain- and infrastructure-aware routing;
- multi-objective and modelling-to-generate-alternatives analysis;
- network robustness, hub persistence, and near-optimal corridor analysis;
- stronger automated input, balance, schema-integrity, and end-to-end release
  tests;
- continued decision records for structural sensitivities and consequential
  model-design choices.

## Status

The `v0.8.0` release candidate provides an operational end-to-end research
workflow on TEMOA v4: Bronze acquisition, Silver preprocessing, Gold database
construction, single and batch solves, diagnostics, exports, and interactive
mapping. It covers the current road, truck, pipeline, electricity-transmission,
renewable-generation, carbon-accounting, and geological-storage representations.
The workflow is suitable for documented research runs and structural
sensitivity analysis, but it remains active research software and should not be
treated as a stable public API.

For the workflow overview, see [`scripts/model_workflow.md`](scripts/model_workflow.md).
