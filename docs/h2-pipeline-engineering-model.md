# H2 pipeline engineering model

`geocanoe.costs.pipelines.h2.engineering` replaces Excel calculations in the
controlled model preparation step. Inputs and named variants are defined in
`data_files/models/cost_models/transport/h2_pipeline.toml`. C2 continues fitting the established normalized
capacity-cost CSV. The shared economic policy changes costs while retaining the hydraulic capacity bounds.
The implementation lives in `src/geocanoe/costs/pipelines/h2/engineering.py`.
Before the first Silver build, run `python -m geocanoe.costs.pipelines.prepare`
to generate both fuel bundles locally. Git excludes the generated CSVs and manifests.
Silver C1 verifies the H₂ data under
`data_files/models/cost_models/transport/prepared/current/h2/`. C2 fits
both ROW cases. See [work checkpoints](pipeline-model-work.md) for preparation
and [fixed O&M](pipeline-fixed-om-decision.md) before using Gold results.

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

## Production equations and validation differences

The original workbooks are retained for audit. Ziqi's Pipelines.py and
Main_File.py were reviewed as supporting implementations. Their CEPCI/ECI,
2025 CAD conversion and annualization are excluded. The Python production
path needs neither script, their local data nor a spreadsheet engine.

1. Use the pipeline brief's general flow equation with ID in mm and hydraulic
   equivalent length in km. Retain the existing 250 km, 70 to 28 bar case
   from Wei. The brief's 1,500 km example is a distinct scenario.
2. Solve the existing pressure-based wall equation with outside diameter
   equal to ID plus two wall thicknesses. This estimates a continuous OD
   for costing, without introducing commercial wall schedules.
3. Apply transmission Table 5.1 to OD in inches. Apply 1.1 to materials,
   labour and miscellaneous, and leave ROW unadjusted. Use 40% indirect
   costs as in Table 6.4. Section 5.1 lists items totalling 28%.
4. Use the compression brief section 4 assumption of 80% isentropic efficiency
   and 95% motor efficiency. Calculate station rated kW after the motor loss.
   Stages determine the thermodynamic duty. Parallel units determine equipment
   capital. For each full 16,000 kW unit and any smaller final unit, calculate
   3,083.3 times rated kW raised to 0.8335 in 2019 CAD (Table 4.1).
   Sum before applying installation factor 2 and 40% indirect costs.
   At 111,659.98 kW, six full units and one 15,659.98 kW unit cost
   CAD 68,729,870 uninstalled, within CAD 3 of pipeline Table 6.5.
   Apply station electricity consumption to total rated power once.
5. Annual pipeline labour uses 8,320 base hours (Eq. 19), compressor labour
   288. Both scale with the fourth root of daily kg divided by 100,000.
   Compressor maintenance uses 4% of installed capital and the remaining
   2.1% uses total capital investment (compression section 4.3).
   Divide station costs and labour by physical length. Export each design's
   annual OPEX before fitting.

The validation profile retains the workbook's single wall addition, variable
efficiency capped at 88%, single compressor cost law with coefficient 3,083.35,
8,760 pipeline labour hours, maintenance on total capital, hydraulic distance
normalization and cumulative right-endpoint OPEX. Its 507 cached cells only
validate that profile. The production tests separately cover geometry, unit
boundaries, station costs and design O&M.

Native pipeline costs are retained in 2009 USD and compressor costs in 2019 CAD.
The production profile uses `shared_policy` from `geocanoe.costs.economics`,
as does the CO₂ study. USD 2009 pipe costs use source-year FX and the
Canadian GDP index ratio 104.3/87.6 (combined multiplier 1.359683).
CAD 2019 compressor, labour and power costs use 104.3/103.2 (1.010659).
Silver verifies both economic bases against the prepared manifest.
The separate `h2_pipeline_workbook.toml` validation profile preserves the
workbook's 0.75 USD/CAD and historical GDP ratios. The CLI selects the validation profile when `--verify-workbook` is given without an explicit profile. Financing and
capital recovery remain in TEMOA, rather than being embedded in investment costs.

## ROW variant

`greenfield` includes the ROW correlation. `no_row_capex` sets its contribution
to zero and recalculates pipeline installed and indirect CAPEX. It keeps baseline
OPEX, capacity, compression energy and compressor CAPEX unchanged. A fractional
ROW cost can also be retained. `recalculate_fixed_opex = true` explicitly enables
recalculation of CAPEX-dependent pipeline OPEX if that scenario is wanted later.

For inner diameters 8, 20 and 32 inches, eliminating ROW reduces combined
pipeline/compressor CAPEX by approximately 19.58%, 11.35% and 7.75%, respectively.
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
.venv/Scripts/python.exe -m geocanoe.costs.pipelines.prepare

# Independent numerical verification and review artifacts.
.venv/Scripts/python.exe -m geocanoe.costs.pipelines.h2.engineering --config data_files/models/cost_models/transport/h2_pipeline_workbook.toml --output-dir .tmp/h2-engineering-review --verify-workbook data_files/models/cost_models/transport/master_files/h2_pipeline_costs_master_v2.xlsx --fit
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
