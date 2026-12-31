# Model Architecture

GeoCANOE is organized as a staged pipeline so expensive acquisition and spatial
processing can be reused across scenarios.

```text
External sources and controlled inputs
                ↓
             Bronze
                ↓
              Silver
                ↓
   model defaults + scenario overlay
                ↓
               Gold
                ↓
        isolated Temoa run
                ↓
 diagnostics, exports and maps
```

## Bronze

Bronze captures source bytes, metadata, acquisition manifests and checksums.
It avoids modelling transformations. Rolling and immutable sources have
different refresh rules, documented in the source catalogue.
The pinned GEM pipeline package is a tracked manual source verified in place.
Git tracks the H₂ and CO₂ engineering code and assumptions. A separate
[preparation step](../quickstart.md) generates the local CSVs and checksum
manifests under `data_files/models/cost_models/transport/prepared/current/`.

## Silver

Silver creates model-ready evidence while remaining reusable across Gold
scenarios. Products include basemaps, adjacency, roads, impedance, demand,
storage mappings, renewable profiles, capacity bounds and normalized costs.
Existing-pipeline catalogs and shared-boundary ROW evidence annotate the
candidate graph without adding edges. H2 cost preparation supplies separate
greenfield and no-ROW observations for independent curve fitting. Renewable
bundles retain their source identity, reuse matching runs, and record dated
directories and completion history.

## Gold

Gold chooses one compatible set of Silver products, merges global defaults with
a scenario overlay, and writes a validated Temoa SQLite database. The sidecar
manifest records the resolved configuration, source identities and
implementation fingerprint.
ROW curve selection and spatial penalty policy are independent Gold settings.
They affect eligible corridor CAPEX while preserving the selected OPEX policy.
Electricity transmission is disabled by default and can be enabled per scenario.

## Solve and analysis

The run wrapper copies Gold into an isolated run directory, invokes Temoa,
archives provenance, and produces diagnostics, table exports and maps. The
original Gold database is not modified.

See the complete [data-processing guide](../geospatial/data-processing/index.md)
for stage-level methodology and assumptions.
