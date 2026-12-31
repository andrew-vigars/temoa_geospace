# Contributing

## Keep changes reviewable

Separate implementation, generated artifacts and documentation decisions into
coherent commits. Do not commit raw downloads, processed model databases or
solver outputs unless a project policy explicitly requires a small fixture.
Preserve the tracked GEM source package, its attribution and its checksums.
Commit pipeline equations, TOML assumptions, source observations and tests.
Keep generated CSVs and manifests under `transport/prepared/` and
`transport/reviews/` local. Follow the [preparation steps](quickstart.md)
before running Silver on a new checkout.

## Update documentation with the model

- Update the relevant Data Guide when a source, transformation or final-data contract changes.
- Add or revise a structural-sensitivity record when testing a different representation.
- Add a decision record when that evidence changes the maintained model.
- Regenerate the source catalogue after changing `registry/geospatial_sources.yaml` or its supplements.
- Regenerate open items after adding or resolving documentation markers.

```powershell
python docs/tools/gen_sources.py
python docs/tools/gen_open_items.py
```

## Reading the core workflow

Start at the public entry points below, then follow the stage functions they
call. A Python background is sufficient: the docstrings should supply the
GeoCANOE-specific meaning of the data and the boundary between stages.

| Read in this order | Entry points | What to understand |
|---|---|---|
| Configuration | [project_config.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/config/project_config.py), [model_config.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/config/model_config.py) | Silver build profiles select evidence construction; model defaults and scenario overlays select Gold assumptions. |
| Bronze and Silver | [bronze.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/bronze.py), [silver.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/silver.py) | Orchestrators select stages and enforce dependencies; acquisition/domain modules own the transformations. |
| Gold construction | [build.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/schema/build.py), starting at `run_schema_build` | Compatible Silver evidence and scenario assumptions become validated TEMOA database tables. |
| Experiment preparation | [experiment.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/experiment.py), [temoa_runset.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/temoa_runset.py) | Planning snapshots inputs; preparation builds Gold; runset generation maps prepared databases to solver configurations. |
| Execution | [run.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/run.py), [batch.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/batch.py), [temoa_backend.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/temoa_backend.py) | Isolated database copies, diagnostics and provenance surround the call into the installed optimizer. |
| Desktop interface | [configure_workflow.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/execution/configure_workflow.py), `SilverPanel`, `TemoaPanel` | The UI assembles validated settings and launches those workflows; worker threads send events back to Tk rather than updating widgets directly. |
| Analysis | [selections.py](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/src/geocanoe/analysis/selections.py), `analysis.exports`, `analysis.maps` | Solved data are inspected and exported without changing the source model database. |

Use the [model architecture](what-is-geocanoe/model-architecture.md) and domain
guides for the scientific assumptions behind these interfaces. Function
docstrings explain the local contract; they do not replace source citations or
methodology records. Common terms in the code include capital expenditure
(CAPEX), operating expenditure (OPEX), economies of scale (EOS), and right of
way (ROW). GEM is Global Energy Monitor, the existing-pipeline source. A
capacity factor is a dimensionless utilization fraction, while a capacity
bound is an upper limit on installed capacity. See the
[glossary](what-is-geocanoe/glossary.md) for broader model terminology.

## Document public interfaces for an onboarding developer

New or changed public functions and classes should be understandable to a
programmer who has not read the surrounding implementation. Use the existing
NumPy-style sections where a substantial contract needs them:

- Begin with the function's role in the workflow, rather than repeating its name.
- In **Parameters**, explain meaning as well as type: required DataFrame columns,
  row granularity, coordinate systems, units, fractions versus percentages,
  path resolution and important defaults.
- In **Returns**, describe the result's structure and meaning. State explicitly
  when a function returns the same object after modifying it in place.
- In **Raises**, document important validation failures and their recovery action.
- In **Notes**, explain file writes, overwriting, cache reuse, required upstream
  products, interactive prompts and consequential model assumptions.
- For classes, explain responsibilities, persistent state and lifecycle. Document
  important attributes or callbacks when their meaning is not clear from typing.

A small formatting helper or UI callback can have a concise docstring. Longer
descriptions belong on the public stage, conversion, validation and orchestration
boundaries. Avoid boilerplate such as “config: the configuration,” unexplained
acronyms and promises that the implementation does not enforce.

Examples of fuller contracts are `load_model_config`, `map_row_connections`,
`conversion_basis` and `create_runset`. Type annotations describe allowed Python
values; docstrings explain what those values mean in the model. Keep both aligned
with actual behavior, and review documentation when changing a function's contract.

## Validate before committing

- run the tests relevant to the changed configuration or module;
- verify local Markdown links;
- run `git diff --check`;
- inspect staged files so unrelated generated products are not included; and
- record any known pre-existing test failure separately from the change.

The repository README remains the authoritative installation, testing and
release reference. This page records the documentation-specific contribution
workflow.
