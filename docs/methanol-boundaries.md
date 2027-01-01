# Phase 9.1.3 — Methanol energy and plant boundaries

**Selected engineering default.** Use Nyári et al. (2020) as a complete recipe per tonne of reported methanol. Use **1.397 t CO₂, 0.192 t H₂ and 0.175 MWh electricity** at the study inlet conditions. Retain the IEA electricity value as a sensitivity. The [Phase 9.1.5 reconciliation](methanol-temoa-audit.md) implements this default for Gold builds.

Verified against the supplied publisher PDF `Methanol_CCU_TEA_v4modelmatch.pdf`, [DOI 10.1016/j.jcou.2020.101166](https://doi.org/10.1016/j.jcou.2020.101166). Page 4 specifies the feeds, Table 6 on p. 7 gives the performance data, pp. 7–8 describe heat recovery and Table A4 on p. 12 gives equipment costs. The linked repository copy below has an extra cover page. The paper supports the engineering inputs. Their historical transfer into CANOE is inferred from the matching values.

## What the 0.175 MWh/t represents

[Nyári et al. (2020), Fig. 4, Table 6, §3.1.1 and Table A4](https://acris.aalto.fi/ws/portalfiles/portal/44588057/ENG_Nyari_et_al_Techno_economic_barriers_Journal_of_CO2_Utilization.pdf#page=5) match all three V4 inputs and all six equipment costs. This is strong evidence of the process underlying V4, although the matching cells alone cannot establish how the workbook authors obtained it. The study models 5,000 t/day of 99.9 wt% methanol. Use tonnes of reported product throughout this comparison.

| Process stage | Modelled by Nyári et al. | Implication for GeoCANOE |
|---|---|---|
| CO₂ feed | 1.397 t/t at 2 bar, four compression stages with intercooling to 50 bar | A second full CO₂ feed compressor would duplicate this service. Check actual arrival pressure. |
| H₂ feed | 0.192 t/t supplied at 50 bar | The synthesis case assumes the upstream system supplies this pressure. |
| Synthesis loop | Feed heated to 230 °C, reactor effluent cooled to 30 °C, unreacted gas recycled after a 0.1 wt% purge | Recycle is internal. The paper gives no separate electricity allocation for a recycle booster in Table 6. |
| Purification | Flash to 1 bar and two distillation columns | Distillation is present in both V4's matching process and the IEA description. |
| Heating | Heat recovery and combustion of off-gases supply the hot utilities | Preserve the feed allowance and internal fuel use together. Do not also sell the same heat or purge gas. |
| Cooling | External cooling duty of 0.81 MWh thermal/t | Cooling water removes heat. Pump and fan electricity cannot be inferred directly from this duty. |

At 208.33 t/h, the pre-integration heating and cooling loads of 502 and 671 MW correspond to **2.41 and 3.22 MWh thermal/t**. Heat exchange reduces external heating to zero and cooling to 168.8 MW. The separate 0.175 MWh electrical/t implies 36.46 MW. The [standard reaction heat](methanol-balances.md) is only one part of the heat balance. Internal heat exchange reuses heat between streams, and off-gases supply additional heat.

The reported 0.023 t CO₂ emission per tonne closely matches 1.397 minus 1.3735 t incorporated on the pure-product basis. Treat this as an approximate carbon check. The paper reports 98.37% CO₂ conversion. Neither the 0.1% loop purge nor the excess H₂ requirement is a standalone fresh-feed loss fraction.

## Why the electricity estimates diverge

The [IEA 2026 annex, p. 8](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=8) assigns 4.00 GJ/t to synthesis with distillation in both years. V4 uses 0.630 GJ/t. The difference is **3.370 GJ/t or 0.9361 MWh/t**, a factor of 6.35 between the totals. The annex supplies no inlet pressures, equipment duties, heating technology or heat recovery assumptions for this row. It does not establish an electric reboiler, capture load or a particular compression train.

Independent comparisons show why these details matter.

- The [Danish Energy Agency catalogue, methanol note E](https://ens.dk/media/5413/download#page=109) cites 0.50 MWh/t including both feed compressors and assumes 0.10 MWh/t for auxiliaries alone. The split is an estimate.
- The [LBST review, discussion of Table 5](https://www.rvo.nl/sites/default/files/2023-12/GHG_EF_including_conversion_efficiencies_for_RFNBO_GHG_calculations_LBST.pdf#page=17) cites 1.00 MWh/t with H₂ at 1.6 bar and 0.298 MWh/t with H₂ at 30 bar in different designs. Plant scale and process design also differ. These cases establish a plausible spread without identifying the IEA source.
- [Mu et al. and Zhang et al.](methanol-literature.md) illustrate how electric distillation, capture and purchased feedstocks shift the accounting boundary. Mu's integrated electricity cannot be assigned to synthesis.

### How much could pressure explain?

For a screening calculation use ideal gas isothermal work divided by an assumed overall isothermal efficiency of 75% at 298.15 K. For mass m in kg/t, molar mass M in kg/kmol, absolute pressures in matching units and R = 8.314 kJ/(kmol K), electricity in MWh/t is `(m/M) × R × T × ln(Pout/Pin) / (0.75 × 3,600,000)`. These are illustrative estimates. They omit real-gas effects, pressure losses and detailed stage design.

| Feed and pressure change | MWh electrical/t MeOH | Treatment |
|---|---:|---|
| CO₂, 2 → 50 bar | 0.094 | Already within the reference flowsheet. Do not add or subtract this estimate as a measured duty. |
| H₂, 50 → 50 bar | 0 | Reference inlet |
| H₂, 28 → 50 bar | 0.051 | Potential incremental delivery requirement if supplied at 28 bar |
| H₂, 1.6 → 50 bar | 0.301 | Alternative low-pressure inlet |
| H₂, 1 → 50 bar | 0.342 | Alternative atmospheric inlet |

At 28 bar, the estimated lift explains only **5.4%** of the IEA–V4 difference. Even from 1 bar it explains about 37% under these assumptions. The remaining difference could involve electric heating, different heat integration, recycle work or auxiliary loads. For scale, supplying 0.936 MWh/t by resistance heating at 100% conversion would cover 39% of the reference gross heating duty. This is an equivalence, not evidence for the IEA design.

### Decision on the final H₂ pressure increase

Document a **separate, optional delivery adjustment** and keep it off in the source case. The current pipeline model provides a design pressure, not an observation of each site's inlet. A booster serves the H₂ consumed at synthesis, so its load belongs at the receiving plant once per tonne delivered. It should never be multiplied by pipeline length or charged on every edge.

| Supply to the synthesis site | Pressure to use in a future pressure-aware case |
|---|---|
| Pipeline | Read `[pipeline].outlet_pressure_kpa / 100` from the active H₂ pipeline design. The current 2,800 kPa gives 28 bar. Recalculate when that design changes. |
| Local electrolysis, including the same 25 km cell | Use the actual electrolyser delivery assumption independently of pipeline settings. There is no modelled intercell haul. At 28 bar the same booster is required, at 50 bar none is required. |
| Both sources share a node | If both deliver at the same pressure, use that common pressure. Otherwise preserve distinct delivery flows or impose an explicit common pressure assumption. |
| Delivery at or above 50 bar | Set booster work to zero. Assume no electricity recovery from pressure reduction. |

The pipeline parameters are in `data_files/models/cost_models/transport/h2_pipeline.toml`. The compressor suction and discharge settings are separate from pipeline outlet pressure. A design change must check their consistency. Use absolute pressures, reject nonpositive values, and use the positive part of the logarithm above. The receiving booster is distinct from transmission compression. Its investment and maintenance would also need review before treating the sensitivity as a fully costed case.

With the screening assumptions above, 28 → 50 bar requires **0.2641 MWh/t H₂**, or **0.0507 MWh/t methanol**. With source-specific delivery, sum each flow multiplied by its own compression work. For example, equal supplies at 28 and 50 bar add 0.02535 MWh/t methanol. A shared annual `h2` balance loses source identity. Do not infer the mix from pipeline availability or whether the cell has an electrolyser. For future implementation, use separate delivery commodities and conditioning processes feeding a common 50-bar supply if pressures differ. Preserve ordinary H₂ for other uses. Test that changing pipeline pressure leaves local-only supply unchanged.

## Where GeoCANOE pays for energy

The distinction between buying energy through a monetary rate and drawing electricity from the model matters for siting and power capacity.

| Component | Present accounting | Boundary to preserve |
|---|---|---|
| H₂ production | `H2_PLANT` draws 51.2 MWh/t H₂ through `registry/generation_efficiency.csv`. At the intended V4 ratio this is 9.8304 MWh/t MeOH. | The [electrolyser review](electrolyser-costs.md) uses 28 bar for comparison. The coefficient does not certify an outlet pressure. Charge electrolysis once. |
| H₂ pipeline | [Engineering design](h2-pipeline-engineering-model.md) includes 28 → 70 bar compression and delivery at 28 bar over a 250 km reference. Station capital and energy costs scale with distance. | Power is priced through variable transport cost. It creates no explicit electricity draw. Leave this lift with transport. A local plant has no pipeline station. |
| CO₂ capture | `CO2_CAP` draws from `ethos` in the base registry and `co2_raw` under emissions accounting. It carries investment and site variable costs. | No explicit electricity or steam input. Energy embedded in the rate and delivery pressure remain unresolved. |
| CO₂ pipeline | [CO₂ design](co2-pipeline-engineering-model.md) excludes inlet compression and pumping. [Gold](pipeline-fixed-om-decision.md) applies the H₂ variable cost proxy to all four pipeline commodities. | A proxy charge cannot establish physical CO₂ compression. Verify conditioning upstream and pressure at delivery before including another full lift. |
| Synthesis | `METOH_PLANT` has CO₂, H₂ and electricity inputs. No separate steam, cooling water, furnace fuel, heat export or pressure commodity. | Retain the internal heat balance for the reference design. Reassess feed compressor capital as well as power if changing pressure. |

Code trace: `src/geocanoe/costs/pipelines/h2/engineering.py` prices station power. `src/geocanoe/schema/build.py` builds capture costs, annual input splits and `build_generalized_pipeline_opex_rows`. Pipeline variable costs follow actual flow and distance. The [Phase 8 audit](production-audit.md) documents why solved legacy synthesis input quantities were about one third of the intended recipe.

### Comparable electricity cases

Hold H₂ fixed at 0.192 t/t to isolate direct electricity. Exclude CO₂ supply and transport. Each row is an alternative, with no additional generic compressor load.

| Case | Direct MWh/t | With electrolysis MWh/t |
|---|---:|---:|
| V4, H₂ at 50 bar | 0.175 | 10.0054 |
| V4 plus illustrative 28 → 50 bar lift | 0.226 | 10.0561 |
| Zhang electricity | 0.320 | 10.1504 |
| IEA electricity | 1.111 | 10.9415 |

The high case increases combined electricity by 9.36% at fixed H₂. Using the IEA's own 0.190 t/t instead gives 10.8391 MWh/t, an 8.33% increase. The difference matters when changing two assumptions at once.

## A path to piecewise-linear investment

[Phase 9.2.1](methanol-investment.md) reconstructs V4 and compares both candidates at matched hourly output. The Pratschner equation below uses the paper's 8,000-hour convention.

Fixed recipes are linear in throughput. Plant investment can independently exhibit economies of scale. The IEA's USD 220 per annual tonne gives a linear comparison but supplies no plant size for calibrating a nonlinear curve.

**Preferred candidate for Phase 9.2.** [Pratschner et al. (2023)](https://repositum.tuwien.at/handle/20.500.12708/188902), [Tables 3, 5 and A3 in the reproduced article](https://repositum.tuwien.at/bitstream/20.500.12708/197558/1/Pratschner%20Simon%20-%202024%20-%20Holistic%20evaluation%20of%20power-to-liquid%20processes...pdf#page=153), separate synthesis fixed capital from capture, electrolysis, grid and biomass equipment. Table A3 normalizes five literature estimates to 30.2 MW of methanol output. The range is EUR 13.8–24.4 million in 2022 prices. Table 3 uses EUR 18.3 million at 30.2 MW and EUR 31.8 million at 60.4 MW with an assumed synthesis exponent of 0.80. Table 5 gives 43,663 t/year at 8,000 hours for the smaller case.

For Q in t/year on that operating basis, a candidate fixed capital curve in EUR 2022 is **18,300,000 × (Q / 43,663)^0.80**. Doubling capacity gives EUR 31.86 million, close to the reported rounded result. The two sizes reflect one scaling assumption. They are not two independent plant quotes. Check the fixed capital scope and annual capacity convention before transferring the curve to Gold.

**Historical cross-check.** [Nyári et al., Table A4](https://acris.aalto.fi/ws/portalfiles/portal/44588057/ENG_Nyari_et_al_Techno_economic_barriers_Journal_of_CO2_Utilization.pdf#page=13) give EUR 60.49 million purchased equipment in 2018 prices and a 6.32 multiplier, about EUR 382.3 million at 5,000 t/day. The source uses 0.6 for reactor and furnace scaling. V4 extends 0.6 to **all** equipment and uses 365 days/year. Treat that extension as a sensitivity. The [historical chart](production-audit.md) combines financed capital and fixed expenses per tonne. Using it as investment would repeat annualization.

For the next cost phase, reconcile location, currency year, equipment scope and operating hours first. Sample total installed investment at capacity knots, use adjacent differences for segment slopes and keep fixed O&M separate. Test the first segment below the smallest supported plant and flag extrapolation toward 1 Mt/year. No evidence here supports making the electricity coefficient size-dependent. No TEMOA changes are needed for this distinction.
