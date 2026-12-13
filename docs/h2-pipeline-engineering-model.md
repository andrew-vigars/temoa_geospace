# H2 pipeline engineering model

`geocanoe.costs.pipelines.h2.engineering` replaces Excel calculations in the
controlled model preparation step. Inputs and named variants are defined in
`data_files/models/cost_models/transport/h2_pipeline.toml`. C2 continues fitting the established normalized
capacity-cost CSV, so this replacement preserves baseline numerical behaviour.
Model preparation writes fixed component and normalized CSVs under
`data_files/models/cost_models/transport/prepared/<config-sha256-prefix>/`, with
checksums and the exact TOML identity. Silver C1 verifies and incorporates those
CSVs; it does not evaluate engineering equations, read Excel, or scrape sources.
Changing the TOML requires explicitly preparing a new fixed model dataset.
Excel is not opened or required by the default build.

The Silver configuration UI exposes `[h2_pipeline_costs].model_config`. Saving a
profile preserves that path. Existing profiles default to the committed model;
alternate assumption sets should use their own TOML path and model version.

## Source and reproduction boundary

The primary sources are Transition Accelerator's *The Techno-Economics of Hydrogen
Pipelines* (2021, Table 5.1 and capital/operating cost sections) and *The
Techno-Economics of Hydrogen Compression* (2021, Table 4.1 and power/operating cost
sections). Source URLs are recorded in the TOML. Ziqi Wei's
`ZW_Thesis_Committee_Version.pdf`, Sections 2.5.1–2.5.4 (printed pp. 53–64),
provides the secondary implementation and the 250 km pipeline/compressor unit.
The workbook's Source_Index provides additional equation-level lineage.

The unchanged controlled workbook is
`data_files/models/cost_models/transport/master_files/h2_pipeline_costs_master_v2.xlsx`.
Its SHA256 is pinned in the TOML. It is byte-identical to the supplied copy in
`Research/Potential data/Costs/Transition Accelerator H2/` at initial verification.

Python first reproduces the **actual calculation cells**, not all of the prose:

| Item | Current Excel calculation | Source/documentation difference |
|---|---|---|
| Cost diameter | Inner diameter + one wall thickness | Workbook prose says twice the thickness; a future corrected variant must be explicit |
| H2 cost adjustment | 1.1 on materials, construction labour and miscellaneous; none on ROW | Accelerator Table 5.1 includes it; the thesis equations omit it. Accelerator attributes it to weld inspection and leak-free seals |
| Indirect CAPEX | 40% of installed cost for pipe and compressor | Thesis lists 28%; workbook compressor assumptions also describe 28% |
| Compressor molar mass | 0.002 kg/mol | Assumptions sheet describes 0.002016 |
| Compressor coefficient | 3083.35, 2019 CAD | Descriptive entries use 3083.3; the thesis describes USD, while the primary source correlation is CAD |
| Compressor maintenance | 4% of total capital investment | Workbook assumptions describe installed cost |
| OPEX observations | Right-endpoint integration over capacity increments | Normalized Transmission Costs G21:G32 and J38:J49 accumulate rates rather than simply multiplying each rate by that design's capacity |
| Distance normalization | Hydraulic equivalent length for compressor and labour | Approximately 250 km, but not precisely the physical 250 km |

None of these differences is silently corrected. Diameter, coefficients,
indirect fractions, maintenance basis and normalization method are configurable.
These are model conventions for reproducing the workbook, not engineering
validation of the underlying correlations. Compressor unit splitting above
16 MW is not represented in this reproduction.

Native pipeline costs are retained in 2009 USD and compressor costs in 2019 CAD.
The default `workbook_reproduction` economic mode explicitly preserves the
workbook's 0.75 USD/CAD exchange rate and GDP ratios. It is not the same as the
shared source-year FX policy. `shared_policy` uses `geocanoe.costs.economics`
instead; switching policy intentionally changes Excel parity. No second FX
conversion is applied to the already-CAD compressor coefficient. Financing and
capital recovery remain in TEMOA, rather than being embedded in investment costs.

## ROW variant

`greenfield` includes the ROW correlation. `no_row_capex` sets its contribution
to zero and recalculates pipeline installed and indirect CAPEX. It keeps baseline
OPEX, capacity, compression energy and compressor CAPEX unchanged. A fractional
ROW cost can also be retained. `recalculate_fixed_opex = true` explicitly enables
recalculation of CAPEX-dependent pipeline OPEX if that scenario is wanted later.

For inner diameters 8, 20 and 32 inches, eliminating ROW reduces combined
pipeline/compressor CAPEX by approximately 19.74%, 11.66% and 8.24%, respectively.
This produces a diameter-dependent curve rather than a universal discount.
An additional 0.7 discount is not applied to this variant.

Gold now assigns the independently fitted `no_row_capex` curve to eligible GEM
corridors when `pipeline_costs.row_cost_model = "no_row_curve"` (the committed
model default). `row_penalty_policy = "retain"` preserves the selected impedance
scope. Capacity bounds, stacking, compressor cost and baseline OPEX remain
unchanged. `row_technologies` controls which of the four generalized pipeline
technologies receive the policy. See [ROW integration](existing-ng-row-integration.md).
This costing assumption does not establish usable land rights or reuse of pipe.

## Verification and use

```powershell
# Explicit preparation before Silver (also available in configure workflow UI).
.venv/Scripts/python.exe -m geocanoe.costs.pipelines.h2.engineering --prepare-model

# Independent numerical verification and review artifacts.
.venv/Scripts/python.exe -m geocanoe.costs.pipelines.h2.engineering --output-dir .tmp/h2-engineering-review --verify-workbook data_files/models/cost_models/transport/master_files/h2_pipeline_costs_master_v2.xlsx --fit
```

This checks 507 cached Excel observations across all 13 sizes: hydraulics, wall
thickness, component costs, compression power/efficiency, labour, CAPEX and
normalized OPEX. Comparison tolerance is relative 1e-9 / absolute 1e-6. A changed
workbook hash or missing numeric cache is rejected; failed comparisons are
written to the report and cause a nonzero exit. No Excel formulas are evaluated
by the verifier, and the reference is never modified.

The command exports component audits, normalized observations, independent EOS
fits and OPEX templates for each variant, plus a manifest and comparison CSV.
The normal Silver C1 stage exports the default dataset, variant observations and
component audits under the existing H2 processed-cost directory. C2 fits the default and both exported variants independently, with matching
capacity breakpoints. Gold rejects stale or mixed cost bundles using their checksums.
