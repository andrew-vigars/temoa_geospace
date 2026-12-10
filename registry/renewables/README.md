# Renewable registry

The active run settings are in
[`config/renewables/atlite.toml`](../../config/renewables/atlite.toml).
This directory supplies technology-selection metadata, currency metadata, and
historical source evidence. It is not the complete inventory of wind designs.

| File | Role |
|---|---|
| `technology_crosswalk.csv` | One base row per model technology (`WIND_GEN`, `SOLAR_GEN`), supplying ATB selector fields, lifetime, capacity basis, and reference metadata. The wind row is a template; its T1 label does not restrict the active wind designs. |
| `currency_basis.toml` | Identifies source currency/year and points to the shared economic conversion policy. |
| `resources/T1_curve.csv`, `resources/T1_specs.yaml` | Historical T1 reference snapshots, unused by current conversion, run identity, and refresh checks. Production loads and hashes design-specific curves from the pinned `turbine-models` package. |

## How the wind template becomes T1-T4

`renewables.select_costs` reads the base wind row, then expands it using
`[wind_mapping.classes]` in the run settings and the design definitions in
[`wind_options.py`](../../src/geocanoe/preprocessing/wind_options.py).
The canonical settings map T1/T2/T3/T4 to ATB Classes 7/8/9/10 and select each
design's own OCC, GCC, and fixed O&M rows.

Physical conversion independently loads each design's own power curve and
specifications from `turbine-models==0.2.2`. The T1 curve is not copied or scaled
to represent T2, T3, or T4. See [the curve inventory](resources/README.md).

In the default `resource_assigned` mode, annual ERA5 wind determines the design
at each native weather cell. The regional output combines these physical
profiles using eligible-capacity weights and remains one `WIND_GEN` option per
region. Its costs use the same regional design fractions.

The exported run's `technology_crosswalk.csv` describes the resolved regional
wind mixture; `canoe_wind_class_mapping.csv` and `atb_selected_rows.csv` retain
the design mappings and selected cost evidence. The registry crosswalk is an
input template, not that resolved output.
