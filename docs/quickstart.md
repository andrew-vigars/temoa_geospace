# Quickstart

This is the shortest path through the GeoCANOE workflow. It assumes the
required raw inputs are already available or will be acquired explicitly for
the selected build profile.

## 1. Install GeoCANOE

Use Python 3.12 in a project-local virtual environment; see the
[README installation instructions](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/README.md#installation) for setup.
From the repository root:

```powershell
python -m pip install -e .
```

Use `python -m pip install -e ".[dev]"` when running tests, notebooks, linting,
or type checking.

Renewable conversion additionally needs `.[renewables]`; ERA5 acquisition needs
`.[era5]`. Use `.[renewables,era5,cloud,dev]` for the full contributor environment.

## 2. Choose a build profile

Start with `config/build_profiles/sample_build_profile.toml`, or use
`config/build_profiles/sample_renewables.toml` for the Ontario renewable
example. A build profile fixes the study area, spatial resolution, Silver
processing choices, and optional renewable representation.

## 3. Acquire the required Bronze inputs

Bronze stages can involve large or controlled sources. Select only the inputs
required by the chosen profile:

```powershell
geocanoe-build-bronze --help
geocanoe-build-bronze --stages <stage> [<stage> ...]
```

Review [Bronze acquisition](geospatial/data-processing/03-bronze-acquisition.md)
and the [data-source catalogue](geospatial/data-sources/index.md) before running
large ERA5, ATB, NHN, or snapshot acquisitions.

The sample build profile enables existing natural-gas ROW evidence. Verify its
committed, pinned GEM source package before Silver:

```powershell
geocanoe-build-bronze --stages gem_pipelines
```

This verifies local source bytes and records ingestion; it does not download a
new release. See [ROW integration](existing-ng-row-integration.md).

## 4. Build Silver

On a fresh checkout, generate the H₂ and CO₂ tables before running Silver.
Repeat after updating engineering assumptions, calculations or shared economic
inputs. Run from the repository root with the project environment active.

```powershell
python -m geocanoe.costs.pipelines.prepare
```

Git tracks the equations and TOMLs. The command writes local CSVs and
`manifest.json` files to `data_files/models/cost_models/transport/prepared/current/`
under `h2/` and `co2/`. Silver verifies both bundles. Preparation does not
require Excel. For an alternate H₂ profile use `--h2-config <path>` and select
the same TOML in Silver. Alternate filenames write under `reviews/`.

Keep each manifest with its CSVs. Identical inputs preserve the existing
timestamp. A fresh preparation can produce the same CSV hashes with a new
timestamp. If an outdated or incomplete bundle blocks preparation, move that
fuel's entire generated folder outside `prepared/` for review and rerun.
Version deliberate model changes in the corresponding TOML.

```powershell
geocanoe-build-silver --config config/build_profiles/sample_build_profile.toml
```

Silver writes durable spatial and tabular products under
`data_files/processed/`. Renewable profiles can be built independently with
`--stages renewables_atlite` when enabled by the selected profile.

## 5. Build Gold

```powershell
geocanoe-build-schema --config config/build_profiles/sample_build_profile.toml --scenario registry/scenarios/baseline.toml
```

Use the exact database path printed by the build. Gold filenames include the
resolved configuration identity and an invocation barcode.

The committed model defaults use the component-derived no-ROW CAPEX curve on
eligible corridors and retain other spatial penalties. A profile with ROW
disabled needs a scenario with `[pipeline_costs].row_cost_model = "none"`.
Electricity transmission is disabled by default; local electricity supply
remains available. Review these choices before interpreting a baseline solve.

## 6. Configure and run Temoa

```powershell
geocanoe-init-temoa-config
geocanoe-run --database <printed-gold.sqlite> --config config/temoav4/config_sample.toml --non-interactive
```

The run wrapper archives the input database, manifest, effective solver
configuration, environment and solved outputs in a timestamped directory under
`output_files/`.

## Next steps

- [Get Started](get-started.md) explains installation and configuration choices.
- [Model architecture](what-is-geocanoe/model-architecture.md) explains what each layer owns.
- [Data Guide](data-guide/index.md) documents sources, assumptions and final products.
- [Structural sensitivity runs](model-runs/structural-sensitivity/index.md) records why alternative model structures were tested.
