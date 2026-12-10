# Wind curves and historical reference evidence

## Production curves: T1-T4

Production conversion reads `turbine-models==0.2.2` through its `Turbines` API.
Each design has its own packaged CSV power curve and YAML specifications:

| Design | Package model | Rated power (MW) | Rotor diameter (m) | Hub height (m) | Default representative ATB class |
|---|---|---|---|---|---|
| T1 | `2023NREL_Bespoke_6MW_170` | 6.0 | 170 | 115 | 7 |
| T2 | `2023NREL_Bespoke_8.3MW_196` | 8.3 | 196 | 130 | 8 |
| T3 | `2023NREL_Bespoke_3.3MW_148` | 3.3 | 148 | 100 | 9 |
| T4 | `2023NREL_Bespoke_6MW_196` | 6.0 | 196 | 140 | 10 |

The authoritative design definitions are in
[`wind_options.py`](../../../src/geocanoe/preprocessing/wind_options.py).
[`renewables_weather.turbine_config`](../../../src/geocanoe/preprocessing/renewables_weather.py)
loads the requested design's curve and validates its class, rating, rotor, and
hub height. It does not reuse or rescale T1 to represent the other designs.
All four curve files have distinct checksums and distinct normalized power
responses in the installed package.

The adapter converts kW to MW, caps output at the design's own rated power,
and appends a zero-output endpoint as an explicit shutdown assumption. Package
version and each selected design's original CSV/YAML hashes are recorded in
run identities. No adjacent checkout or runtime network access is required.

These physical reference models are separate from the ATB cost-class mapping.
They do not establish an exact physical match for every ATB projection year;
no ATB capacity-factor uplift is applied.

## Local files: historical T1 snapshots

`T1_curve.csv` and `T1_specs.yaml` remain unchanged historical evidence for
earlier bundles. They are not the production curve source, and their presence
alone does not imply T1-only conversion. Current builds and parameter refreshes
do not read or hash these snapshots. They retain provenance only for the
historical files themselves; active package curves and specifications remain
checksummed. Old manifests may still contain local `curve`/`specs` hashes;
refresh ignores those fields and requires matching `wind_designs` package
provenance. A run without that package provenance needs a fresh Silver conversion.

A wheel built directly from the historical commit below omitted package data
during verification, so production pins the published release instead.

NREL turbine-models reference `2023NREL_Bespoke_6MW_170`, T1:
6 MW, 170 m rotor, 115 m hub. Snapshotted from the Notebook 21 source evidence.
Upstream: https://github.com/NatLabRockies/turbine-models
Pinned source commit: e9e4ccc6a87f50c0c65d236154a2897e752c47c9.
Snapshot CSV units are m/s and kW.
