# Existing NG ROW integration

Notebook 26 is implemented as separate source, evidence and Gold cost policies.
ROW does not add edges, infer pipeline capacity, or change the NRN workflow.

## Controlled cost model

The H₂ and CO₂ configurations under `data_files/models/cost_models/transport/`
have separate greenfield and no-ROW observations in `prepared/current/h2/`
and `prepared/current/co2/`. Git excludes these generated directories.
Prepare both from the repository root before the first Silver build.

```powershell
.venv/Scripts/python.exe -m geocanoe.costs.pipelines.prepare
```

The CO₂ Silver stage prepares its own cost bundle for McCoy and Rubin.
For H₂, Silver C1 verifies and incorporates those observations. C2 independently fits
greenfield and no-ROW EOS templates on the same capacity grid and binds them to
their inputs in `h2_cost_models_manifest.json`. Gold rejects changed or mixed
cost files. Excel remains an independent numerical reference: 507 comparisons
across 13 diameters. See the [engineering model](h2-pipeline-engineering-model.md).

The no-ROW model removes the acquisition component and its dependent indirect
CAPEX. It preserves compressor CAPEX, capacities, energy and baseline OPEX.
The reduction varies with diameter; a constant 30% saving is a separate scenario.

## Source and Silver evidence

The original GEM October 2026 GeoJSON payload is packaged without changing its
bytes in `data_files/raw/existing_natural_gas_pipelines/gem/2026-10-1fce928e32c1/`, alongside
the original pipeline workbook, manifest and attribution. LNG and the separate
ownership workbook are excluded. No scraper or network request is used.

```powershell
.venv/Scripts/python.exe -m geocanoe.execution.bronze --stages gem_pipelines
```

The manually supplied source package is tracked directly under raw. By default,
Bronze verifies it in place and records ingestion time; it does not create a
second source copy. An explicit local `--source` package can still be imported
through `geocanoe.acquisition.gem_pipelines`. Repeated verification preserves the
first ingestion record; conflicting imported bytes fail. `.gitignore` retains
the five source-package files while ignoring the generated `ingestion.json`
and other raw datasets.

Silver profile settings:

```toml
[h2_pipeline_costs]
model_config = "data_files/models/cost_models/transport/h2_pipeline.toml"

[existing_ng_row]
enabled = true
snapshot_id = "2026-10-1fce928e32c1"
statuses = ["operating"]
route_accuracy = ["medium", "high", "veryhigh"]
minimum_line_length_m = 1.0
```

GEM's original `very high (within meters)` value maps to the `veryhigh` selection.
The original source strings remain in the catalog. Older profiles default to
disabled ROW evidence and must enable it before requesting a Gold ROW policy.

`existing_ng_pipelines`, after basemaps, builds a resolution-independent catalog
of Canada-tagged or study-intersecting projects, retaining unmapped records,
ownership strings/IDs, quality reasons, and deterministic original source-part
IDs. Source multipart geometries are exploded before grid clipping; they are not
dissolved by pipeline name or project. Original untrimmed parts preserve continuity.

`existing_ng_row`, after the catalog and adjacency, maps these parts onto each
matching graph under `data_files/processed/existing_ng_row/<build_id>/<basemap>/`:

| Product | Grain |
|---|---|
| `pipeline_region_overlay.csv` | Part × cell with more than the minimum line length |
| `region_row_presence.csv` | Every cell, with counts and union line length |
| `row_edge_connections.csv` | Every directed graph edge, including false flags |
| `row_edge_projects.csv` | Qualifying edge × original project/part |
| `row_edges.gpkg` | Enabled centroid links, distinct from actual route geometry |
| `manifest.json` | Source, filters, method and exact graph/basemap/output hashes |

The same continuous part must occupy both cells (>1 m initially) and intersect
their shared boundary. Boundary-following routes can qualify; point-only presence
cannot. Shared-part-only and both-cell presence comparisons remain in the edge
CSV. Reverse edges agree. Matching original project IDs alone is insufficient.

The initial 25 km run reproduces notebook 25's selected result: 3,010 directed
edges / 1,505 corridors out of 37,554 directed edges.

## Gold and configure workflow

```toml
[pipeline_costs]
row_cost_model = "no_row_curve"
row_penalty_policy = "retain"
row_capex_multiplier = 0.7
row_technologies = ["CO2_PIPE", "GSL_PIPE", "H2_PIPE", "METOH_PIPE"]
```

The committed model defaults to `no_row_curve` and `retain`. Existing
`impedance_scope` continues to select which costs use geographic penalties.

| Option | ROW CAPEX | Other edges / OPEX |
|---|---|---|
| `none` | Greenfield curve | Existing behavior |
| `no_row_curve`, `retain` | No-ROW curve × selected CAPEX cost distance | Existing behavior |
| `no_row_curve`, `override` | No-ROW curve × physical distance | Existing behavior |
| `multiplier`, `retain` | Greenfield curve × configured multiplier × CAPEX cost distance | Existing behavior |
| `multiplier`, `override` | Greenfield curve × multiplier × physical distance | Existing behavior |

The multiplier is used only in `multiplier` mode. The override sensitivity removes
all spatial penalties from eligible ROW **CAPEX**; it leaves the selected OPEX
impedance policy intact. Curve capacity bounds, zero-build origin, stacking and
canonical investment orientation are unchanged. CO₂ uses McCoy and Rubin. Gasoline and methanol use the H₂
investment proxy. `row_technologies` restricts eligibility for savings.

Committed example overlays are `registry/scenarios/existing-ng-row.toml` (retained
penalties) and `registry/scenarios/row-override.toml` (override sensitivity).
Gold manifests include the policy, source evidence and cost bundle checksums.

Configure workflow exposes the source filters in **Silver construction**, a
**Prepare pipeline CSVs** action, and all four Gold ROW fields in **Gold scenario
settings → pipeline_costs**. `retain + override` produces a sensitivity matrix;
numeric multiplier lists likewise become axes. Saving and reloading uses the
ordinary TOML workflow.
