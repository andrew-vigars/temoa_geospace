# Electrolyser cost evidence

Implementation and research record for the [production audit](production-audit.md). Equipment capacity refers to electrical input. ALK, AEL and AWE denote alkaline electrolysis here. Keep the untraceable legacy workbook for a later comparison of complete hydrogen costs only.

## Running H₂ production through Silver and Gold

In `geocanoe-config`, select the Gold tab and expand the settings for `[h2_production]`. For the existing provincial grid use `config/build_profiles/prov-default.toml` and 30 km projected resolution. The general registry still uses 25 km. Generate a **new** plan to use these controls. Older recipes without the section inherit the new defaults when loaded. Previously solved databases remain historical results.

| Gold control | Default | Interpretation |
| --- | --- | --- |
| Plant CAPEX | linear | Ordinary investment or piecewise-linear EOS investment, mutually exclusive |
| Installed cost | middle | Low, middle or high at the reference size |
| Equipment reference | ALK | ALK or PEM curvature for one generic plant, only with EOS |
| Segments | 8 | Includes the origin interval. Comma-separated counts work in matrix mode. |
| Maximum electrical MW | 1,000 | Hard upper bound per region for EOS only. The linear case has no corresponding EOS bound. |

The single-period model uses the IEA 2025 installed costs for both CAPEX forms and fixed O&M. Bronze retains the 2030 STEPS projections for future comparisons. The cost year is independent of the simulation period. When migrating an older recipe, remove the H₂ production `scenario` field and any `h2_production.scenario` matrix axis before creating a new plan.

Sensitivity matrices combine levels and forms. For example, both forms, all three levels, two shapes and counts 4 and 8 produce 15 distinct cases. Linear cases ignore shape, segment count and upper bound. The preview displays each effective choice. Plant costs remain active when pipelines are disabled.

Gold converts the electrical rate to cost per annual tonne using `1,000 / (8,760 × efficiency)`, where the existing efficiency is 1/51.2 tonnes per MWh. The default investment is CAD2020 14,519.36 per tonne/year of capacity and fixed O&M is CAD2020 435.58 per tonne/year of capacity annually. The IEA efficiency metadata does not override the model energy balance. Power remains an upstream input. No second compression, stack replacement or variable cost is added.

Gold uses linear fixed O&M at 3% of the chosen reference rate for both investment forms. The piecewise-linear case uses cumulative investment endpoints only, running from zero through the 20 MW reference (3,421.875 tonnes/year). For three or more segments the first positive knot is 0.25 MW. Two segments join zero, the reference and the maximum. The default upper bound is 171,093.75 tonnes/year. It extrapolates beyond the supplemental quotes. Check sites near the upper bound when comparing forms and increase it if necessary. This wider domain differs from the 1–100 MW Bronze screening table.

Silver verifies the controlled input checksums and current monetary basis, then publishes the three 2025 cost levels in real 2020 CAD and both shape parameter sets to `data_files/processed/costs/production/h2/production.json`. Changing a Gold case does not require a Silver rebuild. Gold verifies the selected evidence, records it in the resolved manifest and includes it in the artifact fingerprint. To rebuild after changing source inputs, use **Prepare H2 production** in the Silver panel followed by Silver, or run the following commands.

```powershell
python -m geocanoe.costs.production.prepare
python scripts/build_silver.py --config config/build_profiles/prov-default.toml --stages h2_production_costs
```

## Standalone Bronze production costs

The single technology is `H2_PLANT`. Source choice and curve representation are separate decisions. The [IEA annex, p. 6](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=6) supplies installed prices. [Reksten et al.](https://doi.org/10.1016/j.ijhydene.2022.08.306) supply scale dependence for equipment. At a fixed installation year the normalized ratio cancels their learning factor. The installed piecewise-linear curve combines the two with the Phase 8.7 share proxies. It is a GeoCANOE scenario. Neither publication supplies these exact installed segments.

| IEA scenario | Low / middle / high installed USD/kWe | Fixed USD/kWe/year | LHV efficiency |
| --- | --- | --- | --- |
| 2025 | 1,920 / 2,210 / 2,500 | 57.60 / 66.30 / 75.00 | 63% |
| 2030 STEPS | 1,440 / 1,655 / 1,870 | 43.20 / 49.65 / 56.10 | 64% |

The endpoints come from IEA. Middle is an editable arithmetic midpoint. These deterministic cases are not estimated probabilities. If later using a triangular distribution, choose the mode explicitly and draw one rate per coherent price scenario. Reuse it at every capacity and scale fixed O&M with that same draw. Never draw separate breakpoint prices. Keep the choice of shape independent of price.

| Reference at 20 MW | ALK | PEM |
| --- | ---: | ---: |
| Reksten equipment USD2020/kW, installation in 2025 | 616.77 | 546.68 |
| Reksten equipment USD2020/kW, installation in 2030 | 576.57 | 369.45 |
| Pipeline-style linear fit of 2025 installed designs, USD/kW, low / middle / high | 1,757 / 2,022 / 2,288 | 1,824 / 2,099 / 2,375 |
| Pipeline-style linear fit of 2030 installed designs, USD/kW, low / middle / high | 1,318 / 1,515 / 1,711 | 1,368 / 1,572 / 1,776 |

### Pipeline comparison

In `src/geocanoe/schema/pipeline_curves.py`, pipeline CAPEX uses total cost per kilometre at each capacity. The linear slope is Σ(Q × C) / Σ(Q²), constrained through zero. Piecewise-linear investment uses a log–log power regression followed by cumulative endpoints at zero and geometrically spaced positive capacities. H₂ pipeline fixed O&M has its own optional interpolation. In production there is no length multiplier. The installed curve already has an analytical linear term plus a power term. Evaluate it directly to preserve the 20 MW reference. Fitting a second power regression would change this relationship.

The diagnostic linear fit uses the same zero-intercept estimator on **modelled installed totals** at 1, 2, 5, 10, 20, 30, 40, 50, 75 and 100 MW. Large plants carry greater weight, so the fitted rate falls below the reference. Do not pool historical equipment quotes and forecasts into a single installed rate. The IEA rate is the controlled linear comparison. Each representation includes an alternative fixed O&M schedule at 3% of its capital. Select one CAPEX and one fixed O&M representation, never sum the alternatives.

### Regeneration and scenarios

From the repository root run the following command with the project environment active.

```powershell
python -m geocanoe.costs.production.prepare
```

Inputs live in `data_files/models/cost_models/production/h2_production.toml`. The command prepares all combinations in one ignored `prepared/current/h2/` directory beneath that folder. Its timestamped manifest records config identity, source parameters and output checksums. The core build needs no Excel file. To experiment, copy the TOML to a new name such as `trial.toml` and pass its path with `--config`. The output goes under `reviews/trial/h2/`. Use a new model version when replacing changed results in the same folder. The design grid must include the reference and span the configured positive bounds. The segment count includes the zero interval.

| Generated table | Use |
| --- | --- |
| `iea_linear.csv` | Six flat installed rates with annual fixed rates and operating assumptions |
| `reksten_equipment.csv` | Published equipment equation evaluated at each design in USD2020 |
| `installed_designs.csv` | Linear and smooth total investment, average and marginal rates, annual smooth fixed cost |
| `linear_fit_diagnostics.csv` | Pipeline-style linear comparison alongside the IEA rate |
| `piecewise_linear.csv` | Cumulative capital and annual fixed endpoints in source USD, capacity in kWe and investment slopes in USD/kWe |

Optionally add `--supplement "path/to/PEM_ALK_Capex_supp.xlsx"` to verify the pinned workbook and extract the original records and reference crosswalk under `reviews/h2_production/supplement/`. Rows without cost inputs remain flagged. These records are independent of generated design points.

**Monetary basis.** Treat both IEA 2026 scenarios as **USD2025 (inferred)**. The [production assumptions, p. 6](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=6) label CAPEX in USD/kWe without specifying the price year. The same edition's [investment chart](https://www.iea.org/data-and-statistics/charts/investment-in-electrolyser-and-ccus-projects-2021-2026) and [summary dashboard](https://www.iea.org/reports/global-hydrogen-review-2026/progress-summary-dashboard) express investments in 2025 dollars. We adopt that convention for installed capital and associated fixed O&M. The 2030 STEPS column represents technology change at constant prices. Both scenarios require 2025 FX and GDP observations. Reksten equipment estimates remain in USD2020.

**Integration boundary.** The [shared policy](economics.md) applies the 2025 annual average and GDP ratio once. Installed tables retain USD and parallel CAD2020 columns. Low, middle and high investment rates in CAD2020/kW are 2,158.19 / 2,484.17 / 2,810.15 for 2025 and 1,618.65 / 1,860.32 / 2,101.99 for 2030 STEPS. Verify compression scope and convert electrical capacity to the Gold capacity basis consistently with the chosen efficiency and availability. The layer does not charge electricity, stack replacement, export compression or variable O&M separately. Silver and Gold use the 2025 rates only. Pipeline equations remain unchanged.

## Phase 8.8 — Piecewise-linear investment at a 20 MW reference

**Use seven segments for the 1–100 MW comparison and four as a lower-complexity case.** This is a numerical recommendation for one generic H₂ technology. Confirm the capacity domain before deployment. Use the [IEA 2026 annex, page 6](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=6) 2025 range midpoint of USD 2,210/kWe throughout. The two Phase 8.7 equipment shares and Reksten shapes are separate sensitivities. All three totals equal USD 44.2 million at 20 MW. Scaling the price to either IEA endpoint leaves relative fit errors unchanged.

![Total installed capital and marginal slopes at four and seven segments](assets/electrolysis/electrolyser-investment.png)

### What TEMOA prices

The earlier figures show **average** cost U(Q) in USD/kW. With Q in kW, **cumulative** capital is C(Q) = Q × U(Q) in USD. The smooth **marginal** cost is U(Q) + Q × U′(Q). Integrating U as though it were marginal would overstate total capital for these declining unit costs. Multiplying the last segment's slope by the entire capacity would understate it.

TEMOA v4 at commit `c815003`, in `temoa/extensions/economies_of_scale/components/cost_invest_eos.py`, uses cumulative cost endpoints. For the selected interval [L,H], it evaluates C(L) + [C(H) − C(L)] × (Q − L)/(H − L). The slope is the cost of an extra unit **within** the interval. At a breakpoint the slopes differ on either side, while total cost is continuous. The period cost subtracts prior cumulative investment before financing and discounting. The first period accounts for pre-existing capacity. In `core/model.py` each segment adds a binary per eligible cluster and period before presolve. No stacking is included here.

| Seven-segment interval (MW) | ALK slope (USD/kW) | PEM slope (USD/kW) |
| --- | ---: | ---: |
| 0–1 | 3,194 | 2,831 |
| 1–2.115 | 2,531 | 2,403 |
| 2.115–4.472 | 2,334 | 2,282 |
| 4.472–9.457 | 2,183 | 2,192 |
| 9.457–20 | 2,067 | 2,123 |
| 20–44.721 | 1,975 | 2,070 |
| 44.721–100 | 1,903 | 2,029 |

Expanding from 20 to 30 MW therefore adds about USD 19.75 million or 20.70 million, compared with USD 22.10 million linear. The smooth derivatives at 20 MW are USD 2,024 and 2,098/kW respectively. At 100 MW cumulative costs are USD 198.19 and 207.54 million versus 221 million linear. Electrical MW and thousands of USD make the plotted slopes numerically equal to USD/kW. Before model integration, convert both axes to the capacity and currency units actually used by Gold.

### Interpolation error

![Peak total investment and slope errors by segment count for two size ranges](assets/electrolysis/electrolyser-segments.png)

Run `python scripts/compare_electrolyser_segments.py` to regenerate the investment, segment and reference-size figures and print fit diagnostics. To also regenerate the Reksten observations figure, first run the optional workbook extraction above and then run `python scripts/compare_electrolyser_segments.py --records`. This checks the extracted files against their manifest. Ordinary Bronze preparation and model runs require no workbook. Counts include the origin interval. Two segments join 0, 20 and the upper limit. For three or more segments the lower scoring bound is the first positive knot. Split the remaining intervals geometrically on either side of 20 MW, choosing the integer allocation that minimizes the widest logarithmic interval. These are interpolating chords with exact anchor costs. They understate smooth investment between knots. A different placement rule could improve the fit.

Evaluate 50,001 log-spaced capacities over each range. Compare total costs with the smooth total and slopes with its derivative, using the right slope at interior knots. Entries are maximum absolute percentage errors, with ALK first and PEM second. The linear row measures the economic difference from each smooth curve. Other rows measure interpolation error.

| Segments | Total error, 1–100 MW | Slope error, 1–100 MW | Total error, 0.25–1,000 MW | Slope error, 0.25–1,000 MW |
| --- | ---: | ---: | ---: | ---: |
| IEA linear | 30.81 / 21.94 | 17.78 / 11.06 | 46.65 / 36.17 | 32.59 / 23.20 |
| 2 | 30.81 / 21.94 | 17.02 / 11.06 | 46.65 / 36.17 | 32.59 / 23.20 |
| 3 | 7.64 / 4.94 | 18.96 / 12.37 | 16.36 / 11.31 | 33.34 / 23.75 |
| 4 | 2.50 / 1.68 | 9.98 / 6.60 | 6.21 / 4.51 | 19.00 / 13.77 |
| 5 | 2.50 / 1.68 | 9.98 / 6.60 | 6.21 / 4.51 | 19.00 / 13.77 |
| 6 | 1.20 / 0.82 | 6.65 / 4.42 | 3.09 / 2.29 | 12.86 / 9.39 |
| 7 | 0.70 / 0.48 | 4.97 / 3.31 | 3.09 / 2.29 | 12.86 / 9.39 |
| 8 | 0.70 / 0.48 | 4.97 / 3.31 | 1.82 / 1.37 | 9.65 / 7.07 |
| 10 | 0.32 / 0.22 | 3.29 / 2.20 | 1.20 / 0.90 | 7.70 / 5.65 |
| 12 | 0.24 / 0.16 | 2.82 / 1.88 | 0.85 / 0.64 | 6.40 / 4.71 |
| 16 | 0.12 / 0.08 | 1.96 / 1.31 | 0.48 / 0.37 | 4.78 / 3.52 |

Seven segments first meet illustrative 1% total and 5% slope thresholds on the primary grid. Mean absolute percentage errors are 0.32% / 0.20% for totals and 1.46% / 0.87% for slopes. Total R² is 0.999990 / 0.999997. Even the IEA straight line scores 0.9854 / 0.9953, so R² alone obscures small-site errors. These statistics describe fidelity to the constructed curves, independent of how well the equations explain supplemental observations.

**Range limitation.** Below 1 MW, the first chord in the primary seven-segment fit underprices 0.25 MW by 22.9% / 18.2%. In the historical `pipe-eos-nt-0001` run, multiplying positive H₂ plant net capacity by 51.2 MWh/t and dividing by 8,760 h gives 2 of 101 sites below 1 MW and 38 above 100 MW, up to about 631 MW. These full-load equivalents only motivate the wider stress test. The historical balance and cost issues prevent calibration to these sizes. A 1 GW upper limit extrapolates beyond both supplemental datasets. Sixteen segments meet both illustrative thresholds on that wider grid at a higher binary count. No solve-time comparison was performed.

## Phase 8.7 — One H₂ production technology

Keep a single production option. Use the [IEA 2026 installed range](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=6) for a flat unit rate. USD 2,210/kWe is the arithmetic midpoint for 2025. Low and high price cases remain independent of scale. In separate scenarios apply either the ALK or PEM scale response to the same generic plant. The optimizer would never choose between two electrolyser technologies. These plots are a research comparison only.

![Supplemental quote and estimate records by capacity alongside the published 2020 curves](assets/electrolysis/reksten-records.png)

### Reference size

Use **20 MWe** for the first comparison. It is the largest exact size with a quote for each technology. Rows 53–54 link to [Nel's Fredericia contract](https://nelhydrogen.com/press-release/awarded-everfuel-contract-for-fredericia-hydrogen-project/) and [Iberdrola contract](https://nelhydrogen.com/press-release/awarded-iberdrola-contract-for-20-mw-green-fertilizer-project-in-spain/). Both lack delivery pressure in the workbook. The contract values support size selection only. The [Bécancour PEM installation](https://www.airliquide.com/group/press-releases-news/2021-01-26/air-liquide-inaugurates-worlds-largest-low-carbon-hydrogen-membrane-based-production-unit-canada) and [thyssenkrupp nucera alkaline module](https://www.thyssenkrupp-nucera.com/technologies/alkaline-water-electrolysis) also establish commercial relevance. Module rating and total site capacity can differ.

Test 10 MW near the scale transition described by Reksten and 100 MW as a central plant case studied by [Fraunhofer ISE](https://www.ise.fraunhofer.de/content/dam/ise/de/documents/presseinformationen/2022/2021-11-17_CATF_Report_Electrolysis_final.pdf). Only one PEM quote reaches 10 MW, compared with ten ALK quotes. Neither technology has a quote at 50 MW or above. IEA does not identify a reference size in the cited table. Check AC versus DC ratings and local plant sizes before fixing this convention.

### How much capital follows the curve?

The [European Hydrogen Observatory, pp. 81–82](https://observatory.clean-hydrogen.europa.eu/sites/default/files/2025-11/The%20European%20hydrogen%20market%20landscape_November%202025.pdf#page=81) gives stack plus balance of plant shares of (323 + 693)/2,310 = **44.0% ALK** and (563 + 647)/2,503 = **48.3% PEM**. These are broad equipment proxies. [IEA's alkaline breakdown](https://www.iea.org/commentaries/what-explains-the-cost-advantage-of-chinese-electrolysers) attributes 15–20% to stack components and 25–30% to other equipment, including compressors. Neither source establishes a compressor-free scalable share at 20 MW. The stack alone omits peripheral equipment that helps explain the size effect.

![Installed cost per kW relative to IEA with 10, 20 and 100 MW reference sizes](assets/electrolysis/reference-size.png)

The index is 100 times the installed unit cost divided by the common IEA rate, using the Phase 8.6 equation below. Only the equipment proxy scales. This is a continuous curve comparison before segment selection. The IEA line represents constant cost per kW and hence linear total investment.

| Plant MWe | ALK shape, 20 MW anchor | PEM shape, 20 MW anchor |
| ---: | ---: | ---: |
| 1 | 144.5 | 128.1 |
| 5 | 115.0 | 109.2 |
| 10 | 106.6 | 104.0 |
| 20 | 100.0 | 100.0 |
| 50 | 93.4 | 96.1 |
| 100 | 89.7 | 93.9 |

The ordering reverses at the anchor. Avoid labelling one shape as universally cheap. Changing the reference size changes the whole cost level. The shapes also use different equipment shares, so use an identical share in both cases if isolating curvature alone.

### Compression boundary

The [H₂ transport model](h2-pipeline-engineering-model.md) prices 28 to 70 bar compression and 70 to 28 bar transmission over 250 km. See `data_files/models/cost_models/transport/h2_pipeline.toml` and `src/geocanoe/costs/pipelines/h2/engineering.py`. Compressor capital, maintenance, labour and electricity are embedded per kilometre. A 30 km link therefore carries 12% of a reference station at the same design flow. This approximation does not guarantee one physical inlet station per site.

1. Define production at 28 bar for comparison. Atmospheric ALK needs upstream compression if missing from the package. A pressurized plant already delivering around 30 bar needs no additional lift to 28 bar. Verify absolute versus gauge basis, purification losses and auxiliaries. Fraunhofer compares 5 and 100 MW plants at 30 bar and includes 1 to 30 bar mechanical compression for atmospheric ALK. Reksten excludes compressors. The supplement's pressure field is predominantly 1 for ALK (56/74) and 30 for PEM (38/47), with no unit in the header.
2. Leave the entire 28 to 70 bar duty with transport. Do not add plant export compression to 70 bar, its maintenance or its electricity. Local consumption should incur no pipeline station cost. Check any downstream process pressure separately.
3. The IEA annex does not specify outlet pressure or itemize compressor duties. Before implementation, verify the package boundary for installed capital and electricity. Remove any documented overlapping export duty before computing fixed O&M or equipment shares. Do not add a generic compressor or subtract an arbitrary percentage. A normalized curve alone cannot resolve overlap in the IEA price.

## Phase 8.6 — Preferred sources

Use [Reksten et al. (2022), Eq. 1 and Table 1](https://doi.org/10.1016/j.ijhydene.2022.08.306) for the ALK and PEM **equipment size dependence**. Use the [IEA Global Hydrogen Review 2026 assumptions annex, p. 6](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=6) for **installed plant costs**. Retain the [2025 edition, p. 6](https://www.iea.org/files/15673ab3-a86a-4434-bff4-490bb42d3563/GlobalHydrogenReview2025AssumptionsAnnex.pdf#page=6) for comparison and provisional CAD2020 screening.

| IEA 2026 global water electrolysis | 2025 | 2030 STEPS |
| --- | ---: | ---: |
| Installed capital, USD/kWe | 1,920–2,500 | 1,440–1,870 |
| Fixed O&M at 3% of investment, USD/kWe/year | 57.60–75.00 | 43.20–56.10 |
| Efficiency, LHV | 63% | 64% |
| Stack life, operating hours | 50,000 | 50,000 |

The range covers generic electrolysis. Neither endpoint identifies a technology or a reference size. IEA includes electrical equipment, gas treatment, balance of plant and EPC. Power generation is separate. Water cost and oxygen revenue are omitted. Use the inferred USD2025 basis above. Do not substitute 2024 FX for 2025 or relabel these figures as CAD2020.

For a linear sensitivity use the IEA installed unit rate directly. For a piecewise-linear sensitivity, first agree on a reference capacity and an equipment share. Let A be installed cost per kWe at that size, s the matching equipment share and R the published unit equipment curve at one fixed vintage. A possible total cost in the same currency as A is

`I(Q) = Q × A × [(1 − s) + s × R(Q) / R(Qref)]` for positive Q, with `I(0) = 0`.

This proposed comparison keeps the remaining investment linear, recovers the same installed total at the reference size and cancels Reksten's year term. Apply future IEA changes once. Do not add equipment to an already installed price. A common A for both technologies tests scale alone and cannot establish a PEM premium. The sources do not fix s or Qref. If using 3% of actual investment, fixed O&M follows the capital curve. Using 3% of the reference unit cost times capacity is a separate linear approximation.

### Supplement check

The supplied Excel supplement to [Reksten et al.](https://www.sciencedirect.com/science/article/pii/S0360319922040253#appsec1) is `PEM_ALK_Capex_supp.xlsx`, SHA-256 `fea240129c74213d7bf2b6f32d0506ef376d674416a1586dd898867564c0050f`. Preserve the original externally. The audit used the following mapping.

- Join column A of `Electrolyser cost database!A2:K124` to column B of `References!A2:D17` for 16 source IDs. The paper reference number is a separate field.
- Use C for quote versus estimate, D for technology, E for kWe, F for installation/estimate year and H for USD2020/kWe. B is the source year and G is the unadjusted price. Omit rows 63–64 from costing because they lack capacity, target year and price.

| Complete records | Quotes | Estimates | Largest quoted MW | Largest estimated MW | Published curve R² | MAE, USD2020/kWe |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ALK | 61 | 13 | 43.97 | 400 | 0.587 | 751 |
| PEM | 11 | 36 | 20 | 116 | 0.460 | 1,561 |

These diagnostics score the printed equation on all 121 complete records without weighting. R² is one minus residual sum of squares divided by the within-technology sum of squared deviations from the mean unit price. The residual standard errors using n − 4 degrees of freedom are 1,298 and 4,687 USD2020/kWe versus Table 1's 547 and 510. Unweighted nonlinear least squares initialized at the printed parameters also failed to recover the published coefficients. The precise estimation sample, weighting and error convention remain unresolved. Keep all complete records for this check, including early small PEM quotes in rows 9–10. Do not infer an exclusion rule from the reported errors. At 100 MW the workbook offers estimates only for both technologies.

## Earlier installed plant comparisons

Use the IEA range for a first sensitivity on the current generic electrolysis technology. Use the paired rows below to investigate technology choice. Keep each pair together so that the comparison uses a common source. These are scenarios across studies, regions and dates, not Canadian vendor quotes or statistical bounds.

| Evidence and use | Source money per kWe | Approximate CAD2020/kWe |
| --- | ---: | ---: |
| [IEA 2025 assumptions, p. 6](https://www.iea.org/files/15673ab3-a86a-4434-bff4-490bb42d3563/GlobalHydrogenReview2025AssumptionsAnnex.pdf#page=6), global 2024, generic low / high | USD 2,000 / 2,600 | 2,259 / 2,936 |
| Same source, 2030 Stated Policies Scenario, separate future sensitivity | USD 1,400 / 1,820 | 1,581 / 2,056 |
| [IEA 2023, p. 74](https://www.iea.org/files/ecdfc3bb-d212-4a4c-9ff7-6ce5b1e19cef/GlobalHydrogenReview2023.pdf#page=74), historical lower case, ALK / PEM | USD 1,700 / 2,000 | 1,902 / 2,238 |
| [European Hydrogen Observatory 2025, pp. 81–82](https://observatory.clean-hydrogen.europa.eu/sites/default/files/2025-11/The%20European%20hydrogen%20market%20landscape_November%202025.pdf#page=81), European 2024 higher case, ALK / PEM | EUR 2,310 / 2,503 | 2,822 / 3,058 |

The paired PEM premiums are 17.6% and 8.4% respectively. The generic IEA endpoints do not identify specific technologies. For a controlled comparison within a single scenario, use the same power price, duty and delivery pressure first. Vary efficiency and lifetime separately. Check Canadian construction scope before treating either pair as a domestic estimate.

The [shared conversion](economics.md) uses source-year CAD exchange followed by Canadian GDP rebasing. Working price-year assumptions are USD2022 for IEA 2023, USD2024 for both IEA 2025 columns and EUR2024 for the European case. The respective multipliers are 1.118925, 1.129408 and 1.221753. Confirm the price bases before adoption. Treat converted figures as provisional. Never change the exchange year to the projected commissioning year.

The IEA includes electric equipment, gas treatment, balance of plant and EPC, excluding electricity generation. The European breakdown is particularly useful for checking scope.

| European 2024 component, EUR/kWe | ALK | PEM |
| --- | ---: | ---: |
| Stack | 323 | 563 |
| Balance of plant | 693 | 647 |
| Other utilities | 693 | 693 |
| Other capital | 601 | 601 |
| Reported total | 2,310 | 2,503 |
| Annual OPEX, EUR/kWe/year | 46.2 | 50.1 |

PEM components sum to 2,504 due to apparent rounding. Use the reported total. The utility and balance-of-plant descriptions allow for compression. Identify the pressure at the production gate and assign each pressure increase once across plant and pipeline. Do not add another installation factor to these installed estimates.

For annual O&M, compare the European approximately 2% with the IEA 3% of capital. Check labour, water, maintenance and stack coverage before classifying these as fixed or variable. IEA assumes a 50,000 operating-hour stack life and 63% LHV efficiency, about 52.9 kWh/kg at 33.33 kWh/kg LHV. Stack life differs from project life. Count electricity once through the energy balance and add a replacement provision only if excluded from O&M.

## Evidence for equipment and scale

- [IRENA, Green Hydrogen Cost Reduction](https://www.irena.org/-/media/Files/IRENA/Agency/Publication/2020/Dec/IRENA_Green_hydrogen_cost_2020.pdf) and [IRENA's comparative table, p. 14](https://www.irena.org/publications/2020/Nov/-/media/Files/IRENA/Agency/Publication/2020/Nov/IRENA_Green_Hydrogen_breakthrough_2021.pdf#page=14) give large-system estimates above 10 MW of USD 500–1,000/kWe ALK and 700–1,400 PEM. Stack-only figures have a different boundary. The 2020 reports substitute for the inaccessible interactive page.
- [DOE record 20004, p. 3](https://www.hydrogen.energy.gov/docs/hydrogenprogramlibraries/pdfs/20004-cost-electrolytic-hydrogen-production.pdf?Status=Master#page=3) reports OEM input of USD 800–1,500/kWe for uninstalled PEM systems. The 1,500 kg/day analysis uses 1,000–1,500. Do not include its electricity-inclusive hydrogen price in plant CAPEX.
- [Badruzzaman et al., Table 3](https://doi.org/10.3389/fceng.2025.1526331) lists PEM at 850, 880, 1,100 and 1,326 dollars/kW. Table 6 uses 880 as the low. Table 3 labels capacity in MWh. Verify the original studies, power rating and monetary bases before fitting. Exclude the integrated solar and water scenarios.
- [Yang et al., Tables 1–2](https://doi.org/10.1016/j.ijhydene.2022.12.204) compare 20 kW stacks. Use for materials, performance and durability sensitivities. A stack manufacturing estimate cannot establish installed multi-MW cost.
- [Frieden and Leker](https://doi.org/10.1039/D4SE00137K) aggregate 832 hydrogen price projections from 89 studies. Use for a later cost-per-kg check under matched electricity and utilization assumptions. [Borsboom-Hanson et al.](https://doi.org/10.1016/j.ijhydene.2022.07.093) assess export transport. Keep delivery costs separate.

## Trace through Wei's thesis

Section 2.4.4, printed pp. 49–51, identifies the following sources. The capital equation was checked directly against the original article. The other references below identify what Wei cites and still require independent scope checks.

| Reference | Use |
| --- | --- |
| [42, Reksten et al.](https://doi.org/10.1016/j.ijhydene.2022.08.306) | Equation 1 and Table 1 correspond to thesis Eq. 2.5 and Table 2.6. See the [supplement check](#supplement-check) for regression diagnostics. |
| [43, Zhao et al.](https://doi.org/10.1016/j.ijhydene.2020.05.282) | Wei uses 65% ALK and 60% PEM. Verify heating-value and auxiliary-power basis. |
| [138, Frassl](https://doi.org/10.34726/hss.2024.123200) | Auxiliary electricity and the role of scale. |
| [139, Paudel et al.](https://doi.org/10.1016/j.ijhydene.2024.06.117) | Nepal hydropower and alkaline electrolysis. Installation and maintenance assumptions. |
| [140, Nguyen et al.](https://doi.org/10.1016/j.enconman.2019.112108) | Grid-connected electrolysis. Indirect costs, labour, maintenance, insurance, tax and permits. |

Reksten excludes compression, civil works and installation and normalizes to USD2020. Use the published technology-specific parameters from the [audit](production-audit.md). Wei's Python mixes coefficients for PEM, and the printed adders and Python differ. Keep the thesis 11.1% non-energy OPEX calculation separate from the installed scenarios until cost bases are reconciled.

### Reproducing the published fit

For positive Q in kWe, unit cost is `(k0 + k × Q^(alpha−1)) × (V/2020)^beta`. The following values use the project's USD2020 multiplier of 1.3415 throughout. Each pair is ALK / PEM in CAD2020/kWe.

| Electrical MW | 2020 installation | 2025 installation | 2030 installation |
| ---: | ---: | ---: | ---: |
| 1 | 1,782 / 1,718 | 1,665 / 1,160 | 1,557 / 784 |
| 10 | 1,018 / 1,176 | 951 / 794 | 889 / 537 |
| 50 | 753 / 998 | 704 / 674 | 658 / 455 |
| 100 | 677 / 949 | 633 / 641 | 592 / 433 |

The fit's strong PEM learning reverses the ordering at some sizes. Figures 4–5 show sparse large-scale observations. Treat 100 MW as an illustrative reference. Avoid extending the learning term beyond 2030 or assuming it represents present procurement conditions.

## Proposed comparison design

1. Compare a flat unit cost at a common reference size with a piecewise-linear approximation of **total** investment. Start with 100 MW for comparison, then check the size distribution after correcting production balances. If using output capacity in tonnes/year, convert with the technology's specific electricity at rated operation. Apply availability once.
2. For equipment only, evaluate `(k0 × Q + k × Q^alpha) × (V/2020)^beta` and include zero total cost at zero capacity. A provisional grid of 0, 1, 10, 50 and 100 MW is for checking approximation error. The first segment underprices sub-MW builds. Check smaller sites and the maximum before choosing breakpoints.
3. For an installed scenario, attach the shape only to a verified matching equipment component. Hold the other components linear as an explicit sensitivity until separate scale evidence exists. Match the linear and piecewise totals at the reference size. Do not apply Reksten learning on top of IEA future prices.
4. For an independent regression, separate historical quotes from forecasts, record equipment scope, AC/DC rating, price year, location and outlet pressure, and remove duplicate source observations. Compare errors by size and hold out whole studies. Report MAE, relative errors and R² for unit and total costs separately. Generated curve points and literature range endpoints are not independent observations.
