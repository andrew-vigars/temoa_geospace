# Phase 8.1–8.4 · Production costs and material balances

**Methanol update.** [Phase 9.1.5](methanol-temoa-audit.md) supersedes the historical methanol encoding below. [Phase 9.1.3](methanol-boundaries.md) identifies matching 2018 EUR equipment estimates and a separate synthesis scaling study. The historical workbook applies broader scaling assumptions than the equipment source.

**Decision.** Keep the [provincial benchmark](benchmarks/pipeline-eos/index.md) as a historical software test. Its synthetic share and network sizes are unsuitable as engineering calibration targets. The priority is to reconcile the product definition and joint inputs before fitting costs. The existing TEMOA annual equations can reproduce the historical input quantities in isolation.

This review uses GeoCANOE `4ce8564`, run `pipe-eos-nt-0001` (fingerprint `49ce81c6`), and the archived input and solved SQLite tables. No production equations, solver options, costs, policy defaults or databases were changed. All cost illustrations retain the original units unless identified as discounted model values.

## 8.1 · What the model pays for

The 2025–2050 benchmark has one investment vintage, 3% discount and default loan rates, no emissions price and no roads. The table covers production and final delivery. A dash means no explicit entry for that component. Purchased intermediates still draw on upstream production and transport.

| Technology | Investment | Fixed O&M | Direct variable cost | Evidence and concern |
|---|---|---|---|---|
| Solar | 1,168,389 CAD2020/MW | 21,163 CAD2020/MW-year | 0 | Resource and capacity limits. 95 built nodes. |
| Wind | Location-specific, up to 1,850,331 CAD2020/MW | Up to 41,605 CAD2020/MW-year | 0 | 48 built nodes. None of the 83 zero-investment-rate locations built positive wind capacity. |
| CO₂ capture | 1,000 per capacity unit, unlabelled | — | 50, labelled M$/t | One unit of `ethos` per tonne in this scenario. Reconcile plant boundary, unit label and energy requirements before using either value. |
| CO₂ injection | — | — | — | One tonne captured CO₂ yields one tonne stored. Eligibility and storage limits constrain siting. No explicit well, monitoring or injection energy charges. |
| H₂ electrolysis | — | — | — | 51.2 MWh/t H₂. Electricity is paid upstream. No explicit equipment, fixed service, water or replacement charge. 101 built nodes. |
| Methanol | Four EOS intervals to 1 Mt/year | — | — | 100 built nodes. Three upstream commodities. Fixed costs appear inside the *source* curve, with a unit mismatch described below. |
| Gasoline | Four EOS intervals to 1 Mt/year | — | — | 99 built nodes. Two upstream commodities. Source product mix differs from the sole model output. |
| Conventional gasoline | — | — | 957.54035 CAD2020/t | Delivered directly to all 89 demand nodes. [Price boundary](canoe_fuel_silver.md) retains US taxes and assumes delivery. |
| Synthetic delivery | — | — | — | `GSL_DEMAND` converts gasoline to the same demand commodity at 1:1. Pipeline transport is charged separately. |

Gold sources are `registry/techs.csv`, `registry/generation_efficiency.csv`, `src/geocanoe/schema/build.py` (technology sets, node costs, input splits and legacy EOS), `renewables.py` and `fuel_policy.py`. Check actual numeric entries, including zero rows, rather than treating a pricing warning as proof of missing costs. In this run there were no plant-specific lifetime or loan overrides. The pinned TEMOA defaults are 40 years for a technology and process lifetime for the loan. Distinguish these from the 25-year horizon and the source workbooks' financing.

### Why 100% synthetic supply was possible

Annual demand was 30,915,579.4 t. The national policy groups only `GSL_BACKUP` and imposes an upper bound of 24,732,463.52 t/year (80% of demand). There is no minimum conventional purchase. All demand nodes have a conventional route and a price. The solved output contains 30,915,579.4 t of synthetic delivery and no reported conventional activity. The 50% storage target was met separately by injecting 139,356,785 t/year. Carbon used in fuel does not count toward that target.

At the reported price, buying the entire *allowed* conventional volume would cost about CAD 412.38 billion discounted, using the model's 25-year, 3% factor of 17.41315. That one expenditure alone exceeds the CAD 361.19 billion incumbent for the whole system. This rules out the exact 20% synthetic endpoint as a cheaper solution with these nonnegative costs. It does not establish the marginal cost of gasoline, rule out intermediate shares or prove a unique optimum. The reported MIP gap was 3.918%.

The low feedstock requirements, absent electrolyzer charges, plant cost treatment and delivered conventional price all favour investigating the economics. A 100% result cannot be attributed to any single factor without controlled reruns. The storage policy also affects the joint system objective. Do not allocate the entire cost of mandated storage to gasoline.

## 8.2 · One-tonne reconciliation

Values below come from the benchmark's `output_flow_in` and `output_flow_out`, aggregated by technology and input, and a separate isolated solve. The reference column is the **rounded legacy recipe**, pending engineering validation. Inputs are tonnes except electricity in MWh.

| One tonne of output | Input | Solved | Legacy recipe |
|---|---|---:|---:|
| H₂ | Electricity | 51.2 | 51.2 |
| Methanol | CO₂ | 0.466667 | 1.400 |
| Methanol | H₂ | 0.064 | 0.192 |
| Methanol | Electricity | 0.058333 | 0.175 |
| Gasoline-labelled output | Methanol | 1.125 | 2.250 |
| Gasoline-labelled output | Direct H₂ | 0.0025 | 0.005 |
| Captured CO₂ | Dummy resource | 1 | 1 in the model, no physical energy recipe established |
| Stored CO₂ | Captured CO₂ | 1 | 1 in the model, injection costs unresolved |

Methanol output has three contributions of about 11.593 Mt each. Gasoline has two contributions of about 15.458 Mt each. Each plant consumes the expected *relative* proportions, but these contributions sum to the full output. A commodity balance check can therefore pass with the wrong absolute recipe.

| Upstream input for one tonne of final output | Current | Legacy recipe | Annual current → recipe at 30.916 Mt/year |
|---|---:|---:|---:|
| Methanol | 1.125 | 2.25 | 34.78 → 69.56 Mt |
| Feedstock CO₂ | 0.525 | 3.15 | 16.23 → 97.38 Mt |
| Total H₂ | 0.0745 | 0.437 | 2.30 → 13.51 Mt |
| Process electricity | 3.880025 | 22.76815 | 119.95 → 703.89 TWh |

For the reference case, H₂ equals `2.25 × 0.192 + 0.005`. Electricity equals `51.2 × 0.437 + 2.25 × 0.175`. These are fixed-output calculations excluding capture, transport and other unmodelled loads. They are not a prediction of a subsequent solve.

## 8.3 · Source lineage

### Original CANOE geospatial model

The earliest reviewed revision `a4e86d7` already has the same reciprocal coefficients in `data_files/generation_efficiency.csv`, input shares in `model_run.py` lines 51–54, investment curves at lines 59–60 and investment rows for electricity and capture at lines 67–70. The retained implementation is in `legacy_workflow/model_run.py` lines 48–79 and `legacy_workflow/model_rules.py` functions `var_cost_production`, `input_split_fillout` and `invest_costs`. The historical backup coefficient was a 500,000 penalty. It is not the current delivered price.

Repository workbook paths below are relative to `data_files/old_files/`. They are provenance evidence, separate from current Gold inputs.

- `generation_efficiency.xlsx`, Sheet1 D3:D9, explicitly takes reciprocals of 51.2, 1.4, 0.192, 0.175, 2.25 and 0.005. The archived name `METH_PLANT` maps to `METOH_PLANT`.
- `Copy of Gasoline_model_Draft_V4.xlsx`, Sheet1 D40:J42, labels the two scale curves as capital plus fixed operating costs and lists the input recipes. J3 and J42 give **3.26 + 51.2 × electricity price** in EUR/kg H₂ with electricity in EUR/kWh. The non-electric intercept has no matching direct charge in the geospatial implementation. Its decomposition and price year are unresolved. Adding the entire expression would charge electricity twice.
- `CANOE_geospatial.xlsx` confirms that CostInvest covers electricity and capture, ETLSegment covers the two synthesis plants and transport, and CostVariable has no H₂ production entry. The plant split rows survive in LimitTechInputSplitAnnual. No evidence was found that an electrolyzer was costed in either synthesis curve. The omission predates the recent pipeline work. The reason it was omitted is undocumented.
- The separate local `CANOE misc/canoe-v4-master.sqlite` has a different product and sector taxonomy, including delivered H₂ in 2020 M$/PJ. Its efficiency table has none of the three geospatial plant IDs. That fuel price is not an electrolyzer CAPEX observation.
- `Costs.docx` describes a levelized capture relationship in USD/t indexed by thousands of tonnes/year. It does not validate the current pair of 1,000 and 50. Never add an all-in capture price to separately modelled capture CAPEX without decomposition.

### The gasoline denominator needs a decision

**[Phase 10.1.1 update](gasoline-process-lineage.md).** The five streams match Ruokonen et al.'s MTO–MOGD simulation. The paper distinguishes three liquid fuels from fuel gas and LPG. The historical Gold coefficients below still use the combined slate.

V4 Methanol H14:H16 specifies 1.397 t CO₂, 0.192 t H₂ and 0.175 MWh per tonne. The summary rounds CO₂ to 1.4. Gasoline D11:D21 and I17:I18 divide by the combined gasoline, diesel, kerosene, fuel gas and LPG output. The sum is 1,328.2 mass units, of which gasoline is 224 (16.86%). The detailed ratios are 3,000/1,328.2 = 2.25870 and 7.36/1,328.2 = 0.005541. Sheet1 uses 2.25 and 0.005. Gasoline J17 and E28 also contain inconsistent labels. The formulas and chart denominator matter more than those labels.

Decide whether the reference process is a dedicated methanol-to-gasoline plant, a liquid product blend or a multi-product plant. In the last case, establish saleable outputs, internal fuel use, displacement and any credits explicitly. Do not send all products to gasoline demand or simply divide all costs by the gasoline fraction without accounting for the coproducts.

### Why the two plant cost curves need reconstruction

I refitted the 40 cached chart points for each product in the V3, V4 and simple workbooks by regressing log cost on log capacity. All three give the same coefficients. V4 Methanol G21:H60 covers 0.1–4 Mt/year. Gasoline G24:G63 and I24:I63 cover 0.119–4.744 Mt/year of **all products**.

| Plant | Workbook fit in EUR/t | Gold parameters (a, b) |
|---|---|---|
| Methanol | 4,500.5036 × Q^−0.366219 | 4,500 and −0.3663 |
| Gasoline-labelled product | 23,333.7448 × Q^−0.400000 | 23,334 and −0.4 |

The workbook calculates **(annualized CAPEX + annual fixed O&M) / annual output**. Methanol D4:D22 and H4:H11 and Gasoline D7:D28 and I7:I14 separate equipment, scaling, installed capital, labour and overhead, maintenance, insurance and taxes. The annualization uses 7% over 30 years. Both use an equipment scaling exponent of 0.6 and an installed cost multiplier of 6.32. Gasoline scales equipment from gasoline capacity but divides the annual bill by total products. Neither curve is a full fuel price including its feedstocks.

Gold integrates `a × Q^b` as marginal investment, producing `a × Q^(b+1)/(b+1)`, and passes the result to investment EOS. TEMOA then finances it. Matching the chart coefficients does not resolve the unit mismatch. The integration alone multiplies the simple average-times-output value by about 1.58 or 1.67. Even multiplying by output would only recover an annual bill in euros. It would not recover overnight CAPEX. At 1 Mt/year the encoded investment endpoints are about 45.03 million and 154.82 million in model units. The original price year and exchange conversion remain unverified.

The first positive Gold knot is 86,475 t/year, below both chart ranges. Nine methanol and thirteen gasoline locations built below that knot. Reconstruct investment and annual fixed charges from separate equipment and cost schedules before fitting new curves. Do not append fixed O&M to the present integrated curves.

### Zi Qi Wei's hydrogen model

The supplied June 2026 committee thesis concerns centralized and decentralized H₂ for Canadian steel. It is independent evidence for electrolysis and distribution. It does not establish the vintage, scope or derivation of the legacy gasoline workbook's EUR 3.26/kg intercept.

Section 2.4, equation 2.5 and Tables 2.6–2.7 (printed pp. 50–51, PDF pp. 69–70) use the [Reksten et al. electrolyzer model](https://doi.org/10.1016/j.ijhydene.2022.08.306). For installed electrical capacity Q in kW and installation year V, the unit capital curve is `(k0 + k × Q^(alpha−1)) × (V/2020)^beta`. Multiply by kW once to obtain total equipment cost. The learning year and currency conversion year serve different purposes.

| Parameter | AWE table | PEM table | Supplied Main_File.py lines 176–193 |
|---|---:|---:|---|
| k0 | 301.04 | 585.85 | 301.04 for both |
| k | 11,603 | 9,458.2 | 11,603 for both |
| alpha | 0.649 | 0.622 | Varies by technology |
| beta | −27.33 | −158.9 | −27.33 for both |
| Efficiency | 65% | 60% | Same defaults |
| Installation and indirect costs | Table 2.7 | Table 2.7 | Multiplier 1.381 |
| Annual non-energy costs | 11.1% before adders | Same | 11.1% after adders |

Table 2.7 percentages sum to 0.431% as printed. Interpreting the listed numbers as fractions would give 43.1%. Neither matches the script's 38.1% markup. Verify the included items and denominator before using any of the three. The thesis separates compression into pipeline costs.

Two independent checks help distinguish the thesis method from the results.

1. Using the script's production scale endpoints of 1 and 6,000 million Nm³/year, the ratio of small to large unit CAPEX cancels common price multipliers. Table 3.6 gives 2.78/0.633 ≈ 4.39 for AWE, consistent with the script. Table 3.7 gives 2.57/0.645 ≈ 3.98 for PEM. The script gives 3.98, while the printed PEM coefficients give 2.34. This supports separate reproduction and engineering variants.
2. A 5%, ten-year recovery factor is approximately 0.12950. At 90 t/year, Table 3.7 gives non-energy O&M divided by annualized capital of 2.20/2.57 ≈ 0.856, close to 0.111/0.12950 ≈ 0.857. The outputs are consistent with a common cost basis for both components.

The script assumes 8,760 hours and uses 0.75 USD/CAD, CEPCI and a 2025 CAD output basis. Its defaults imply about 51.2 and 55.5 MWh/t for AWE and PEM. That numerical similarity does not establish the technology selected by historical CANOE. The supplied `Pipelines.py` (pipeline TEA at line 338) prices transport. Do not attribute it to electrolyzer investment. Neither script was executed. The supplied pair lacks the imported CEPCI and LowkeyElec modules and associated inputs. The checks above use equations and ratios only.

## 8.4 · TEMOA mathematics and tests

### Upstream, CANOE and the external checkout

- The [upstream mathematical formulation](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/docs/source/mathematical_formulation.rst#L1057-L1072) defines input consumption from output divided by efficiency. Its [annual split description](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/docs/source/mathematical_formulation.rst#L797-L812) specifies shares. The [computational implementation](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/docs/source/computational_implementation.rst#L55-L141) illustrates how Pyomo sums annual demand contributions.
- Compared GitHub `TemoaProject/temoa` unstable revision `a269e352` with the external `temoa-v4` checkout at [c815003](https://github.com/andrew-vigars/temoa/tree/c815003ecfb91e25f74a3681d61453c5c07d5962). Its Git remote named upstream points to [CANOE-main/temoa](https://github.com/CANOE-main/temoa/blob/d84f8de52ba53a000d543e5d1f136099b0605d6b/temoa/temoa_model/temoa_rules.py#L3397), a distinct lineage. At `d84f8de5`, the older annual balance and split rules use the same output/efficiency convention.
- The [annual split](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/limits.py#L536-L559) and [annual capacity](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/capacity.py#L381-L411) functions match the external implementation. The [upstream annual balance](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/commodities.py#L543-L690) writes the difference equal to zero. The [external version](https://github.com/andrew-vigars/temoa/blob/c815003ecfb91e25f74a3681d61453c5c07d5962/temoa/components/commodities.py#L539-L687) equates both sides directly. For the ordinary annual commodities here, the algebra is equivalent. This finding is specific to these rules.
- The external and installed copies of `commodities.py`, `capacity.py`, `limits.py` and `costs.py` matched after newline normalization. The installed copy supplied the diagnostic rules. The [investment EOS definition](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/docs/source/extensions/eos.rst#L87-L130) concerns cumulative capacity. In the checkout, `temoa/extensions/economies_of_scale/components/cost_invest_eos.py` applies financing to the incremental investment.

### Mechanism and alternatives

For one output commodity let yᵢ be the output contribution assigned to input i, ηᵢ its efficiency and xᵢ the input. TEMOA uses

- `xᵢ = yᵢ / ηᵢ` for each input,
- `Y = Σ yᵢ` for total output and annual capacity accounting,
- `xᵢ ≥ sᵢ Σ xⱼ` for the configured lower-bound shares.

The shares sum to one within rounding. For a recipe requiring aᵢ per unit output, the current shares are proportional to aᵢ and efficiencies approximate 1/aᵢ. Thus xᵢ ≈ k aᵢ and each yᵢ ≈ k. With n inputs the sum Y ≈ n k. This produces aᵢ/n per unit. The methanol shares combine tonnes and MWh numerically. Changing mass or electricity units requires recomputing both shares and efficiencies.

| Candidate | Implications |
|---|---|
| Keep current encoding | Historical reproduction only. Relative proportions agree but absolute consumption fails the recipe check. |
| Normalize contribution weights in input data | For fixed positive requirements and one output, choose positive weights summing to one and set ηᵢ = wᵢ/aᵢ. Equal weights give the tested divisor n. Recompute shares from consistent numeric units. No extra binaries. |
| Use auxiliary commodities or explicit joint production equations | Consider when inputs can substitute, coefficients vary, or coproducts have independent demands. Validate production, capacity, cost, emissions and output allocation across time slices before deciding on any TEMOA extension. |

The equal-weight test is a diagnostic, not a blanket rule for technologies with multiple inputs. Do not apply it to alternative fuels. The annual split controls total annual quantities and cannot by itself enforce simultaneous hourly availability.

### Repeat isolated tests

```powershell
python -m pytest -q -s tests/test_production_audit.py
```

Use the project environment with Pyomo and HiGHS (`highspy`). Without the solver, the solve cases skip. Two checks refit the archived V4 chart caches. The current tests solve H₂, methanol, coupled H₂ and methanol, gasoline and the full chain with Gold coefficients. A separate control normalizes gasoline only. Three more cases use deliberately reversed synthetic and conventional prices. The 20% floor allows 100% synthetic when cheaper and gives 20% when conventional supply is cheaper. Removing the floor then permits 0%. The fixture calls the real Gold split and policy builders and installed TEMOA constraint functions. It supplies a single region, annual indices, unit source options and precomputed group membership. These are isolated linear programs, not a rerun of the national MIP.

## Technology-specific evidence for the next phase

Keep native currency, price year, site, scale, utilization, system boundary, lifetime and provenance with each observation. Convert verified costs to real 2020 CAD through the [shared policy](economics.md). Treat reported levelized costs as validation outputs unless the underlying cost components can be recovered.

| Technology | Linear candidate | Piecewise-linear evidence and unresolved items |
|---|---|---|
| AWE and PEM | Installed cost per electrical kW at a declared design. For E MWh/t and utilization u, electrical kW per annual tonne at that utilization is 1,000 E/(8,760 u). Avoid adjusting utilization twice. | Evaluate the separate Reksten curves as **total** installed cost over verified sizes. Resolve adders, replacements, capacity factor and price year. Separate installation year effects from monetary conversion. |
| Methanol | Dedicated synthesis equipment per t/year plus fixed expenses. | Rebuild equipment, indirect costs and annual staffing separately. Verify hydrogen and compression boundaries, omitted utilities and original EUR year. |
| Gasoline | Dedicated gasoline basis or explicit product slate before costing. | Recover individual equipment and O&M schedules. Confirm yields and coproduct treatment first. |
| Capture | Distinguish source streams, recovery and energy demand. | Fit only comparable sources and scales. [IEA's capture discussion](https://www.iea.org/commentaries/is-carbon-capture-too-expensive) explains why a single national rate deserves review. |
| Injection | Separate wells, operation, monitoring and closure from pipeline transport. | Compare site-specific injection capacity and well counts using the [NETL saline storage model overview](https://www.netl.doe.gov/projects/files/CO2SalineStorageTalkattheUniversityofWyoming_102324.pdf). Avoid stacking a bundled transport-and-storage rate on pipeline costs. |
| Conventional supply and renewables | Retain separate delivered fuel and power generation accounting. | Match tax, delivery and energy boundaries. Count electrolyzer electricity once via the electricity balance. |

The [IEA Global Hydrogen Review 2025 assumptions annex, pp. 5–8](https://www.iea.org/files/15673ab3-a86a-4434-bff4-490bb42d3563/GlobalHydrogenReview2025AssumptionsAnnex.pdf#page=6) gives a 2024 global installed electrolysis benchmark of USD 2,000–2,600/kWe, 3% annual OPEX and a 50,000 operating-hour stack assumption. Power generation assets are excluded. This provides a scale check, not a selected Canadian rate. Verify replacement coverage before adding a stack provision. The methanol table contains inconsistent pathway and output-unit labels. Resolve those before adopting any coefficient.

### Next decision

First confirm the intended product and tracing of coproduct carbon. Then test the verified material recipe alone, electrolyzer cost alone, both together, and finally the separate plant cost schedules. Repeat with the synthetic floor removed. Hold storage, roads, grid, pipeline settings and finance fixed. Report achieved shares, annual inputs, build sizes, operating hours, costs by component and solver bounds. Revisit truck and pipeline demand after those comparisons.
