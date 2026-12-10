# Renewable settings

`atlite.toml` is the canonical default, version **1.0.1**. Build profiles should
set `[renewables].config = "config/renewables/atlite.toml"`. Study-area provinces
and projected grid resolutions come from the build profile.

Version 1.0.0 adopts the former `canada.toml` modelling settings:

- Resource-assigned T1/T2/T3/T4 wind, including Class 10 / T4 below 5.90 m/s.
- Investment costs include ATB overnight capital cost (OCC) plus grid connection
  cost (GCC), as enforced by the renewable export code.
- Tracking PV with inverter loading ratio 1.32.
- Land exclusions and generated regional capacity bounds.
- Standard output root `data_files/processed/renewables` and shared weather cache.

Version 1.0.1 removes the unused `wind_resource_dir` setting. New builds and
parameter refreshes rely on the actual package curve/specification hashes,
without reading or hashing local historical T1 snapshots. Physical assumptions
and costs are unchanged.

`settings_version` is recorded in new run manifests, Gold export contracts, and
parameter-refresh provenance. The settings file checksum remains part of the
run identity. Increment the version when changing the canonical settings and
describe the change here. Existing completed runs retain their original identity.

The following files are unchanged reference snapshots, deprecated for new builds:

| Snapshot | Previous role |
|---|---|
| `atlite_old.toml` | Selectable T1/T2/T3 baseline, PV ILR 1.34 |
| `canada_old.toml` | Resource-assigned T1-T4 national settings adopted by v1.0.0 |
| `canada_t4_gcc_old.toml` | T1-T4 settings with a separate `renewables/t4-gcc` output root |
| `ontario_validation_old.toml` | Earlier selectable T1/T2/T3 validation settings |

Reference snapshots remain readable with an explicit `--settings` argument.
Settings without a version are labelled `unversioned` in new exports. They are
not used by the default build profiles.
