# 10. Pipeline cost models

*Layer: Silver (cost templates) → Gold (EOS curves and OPEX rows). Code: `geocanoe.costs.pipelines.h2.capacity_costs`
(stage `C1`), `geocanoe.costs.pipelines.h2.cost_models` (stage `C2`); Gold `build_generalized_pipeline_eos_investment_curves`,
`build_generalized_pipeline_opex_rows`.*

> **Draft status.** Conventions are in [00-conventions.md](../../conventions.md).

## 10.1 Purpose and role in the model

Pipeline cost depends on both **distance** and **capacity**. Larger pipelines cost more in total but less per unit of
capacity. This chapter fits cost functions to engineering data for hydrogen pipelines and converts them to a
**piecewise-linear capacity-cost curve per kilometre** (economies of scale, "EOS") that Temoa can use.

Gold uses the [McCoy CO₂ baseline](../../co2-pipeline-engineering-model.md)
for CO₂ investment. H₂ uses Transition Accelerator and supplies investment
proxies for gasoline and methanol. [Annual CO₂ line charges remain deferred](../../pipeline-fixed-om-decision.md).

## 10.2 Source

The H₂ cost observations are calculated by the Python engineering model using
`data_files/models/cost_models/transport/h2_pipeline.toml`, based on the Transition Accelerator pipeline and
compression briefs (2021). The controlled workbook remains the pinned verification
reference. [Source assumptions, discrepancies and verification](../../h2-pipeline-engineering-model.md)
document the exact Excel reproduction and the separately exported no-ROW CAPEX variant.

## 10.3 Silver transformation

### C1. Normalization (`capacity_costs`)

Verify and incorporate the fixed CSVs from explicit engineering model preparation,
then export `h2_pipeline_normalized_capacity_costs.csv` to
`data_files/processed/costs/transport/pipelines/h2_pipeline/`. The Silver profile
selects `[h2_pipeline_costs].model_config`; the configuration UI exposes this path.
Variant observations and component audits are exported separately. Explicit legacy
workbook imports remain available for comparison; Excel is not needed at runtime.

### C2. Fit and select (`cost_models`)

1. **Fit** linear and power-law functions of capacity to each cost component (CAPEX, fixed OPEX, variable OPEX) with
   regression diagnostics (R², RMSE, MAE) computed in the original cost units.
2. **Select** a model form per component. Defaults:

   | Component | Form |
   |---|---|
   | CAPEX | **power** (`cost = coefficient × capacity^exponent`, per km) |
   | Fixed OPEX | linear |
   | Variable OPEX | linear |

3. **EOS template** (`build_h2_eos_template`): convert the CAPEX power model to a piecewise-linear cumulative
   cost curve.
   - Default **5 segments**, **log** spacing (`DEFAULT_EOS_SEGMENT_COUNT`, `DEFAULT_EOS_SPACING`).
   - The first segment runs from zero capacity at zero cost to the smallest observed capacity, so a corridor can
     remain unbuilt. Temoa's EOS formulation requires one segment to be active, so a zero-build segment is required.
   - The remaining breakpoints span the observed capacity range, and the cost at each breakpoint is the power-model
     value (per km). Contiguity and monotonicity are validated.
4. **OPEX template** (`build_h2_pipeline_opex_coefficient_template`): export the fixed and variable OPEX
   slope and intercept as a two-row coefficient table.

Outputs: `h2_pipeline_cost_model_selection.csv`, `h2_pipeline_eos_template.csv`, `h2_pipeline_opex_coefficients.csv`.

### CO₂ baseline (`co2_pipeline_costs`)

Silver verifies the prepared McCoy and Rubin designs, selects case B at
100 km and writes normalized observations, power fits, investment templates
and per-line O&M in `co2_pipeline/`. Gold uses the CO₂ investment data.
It retains proxy operating costs pending a separate decision on line charges.

## 10.4 How Gold uses the templates

(See also [Gold technology costs](12-gold-technology-cost-scenario.md).)

Gold verifies the Silver normalized observations and fits the selected form
for greenfield and, when requested, no-ROW investment. It scales by route
distance and applies each technology's stack count after choosing intervals.
Investment and fixed O&M are encoded once per shared corridor. Variable O&M
follows directional throughput. See the [Gold controls](../../pipeline-fixed-om-decision.md)
for forms, defaults, segment counts, capacity limits and cost sources.

## 10.5 Assumptions and limitations

| # | Assumption | Consequence |
|---|---|---|
| 1 | H₂ operating proxies apply to other fuels. | CO₂ results exclude McCoy's annual line charge. |
| 2 | Linear investment and H₂ fixed rates pass through zero. | Small designs may be underpriced. |
| 3 | Piecewise-linear forms have independent segment counts. | More intervals increase the binary count. |
| 4 | Capacity beyond the observed range is only reachable by stacking whole curves. | Extrapolates by repetition, not by modeled cost. |
| 5 | Per-km CAPEX scales with the selected cost distance. | Scope and eligible ROW treatment can change route ranking. |
| 6 | Non-H₂ fixed O&M and all variable costs use H₂ slopes. | Gold omits those regression intercepts. H₂ fixed O&M has its own form. |
| 7 | Costs are in CAD 2020 per km. | No escalation to the model year. Currency basis versus the other Temoa costs is not reconciled (chapter 9, assumption 8). **[confirm]** |
| 8 | Truck technologies have zero investment cost on road-enabled edges. | Road construction is not modeled, and truck fleet capital is not represented. The README lists truck costs as incomplete. |

## 10.6 Validation

Column and sheet checks in C1, regression-array and monotonicity checks in C2, and Gold's
`validate_h2_eos_template`, `validate_h2_opex_coefficients` and `validate_generalized_pipeline_cost_layer`.

## 10.7 Controlled model preparation and existing ROW

After checkout, prepare both local bundles before Silver. Git excludes the
generated tables and manifests. Use
`python -m geocanoe.costs.pipelines.prepare` or **Prepare pipeline CSVs**
in the Silver panel. Keep the manifests and CSVs under
`data_files/models/cost_models/transport/prepared/current/` together.
Excel is a verification fixture. The [benchmark](../../benchmarks/pipeline-eos/index.md)
records the settings used for a completed Gold solve.

Gold's `row_cost_model = "no_row_curve"` selects the component-derived no-ROW
CAPEX curve on eligible existing-NG corridors. `row_penalty_policy = "retain"`
keeps other penalties; `override` removes them from ROW CAPEX as a sensitivity.
The optional constant `row_capex_multiplier = 0.7` applies only when
`row_cost_model = "multiplier"`; it is never stacked with no-ROW component savings.
OPEX follows its existing impedance scope. See the [integration guide](../../existing-ng-row-integration.md).
