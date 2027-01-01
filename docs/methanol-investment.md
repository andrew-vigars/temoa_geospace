# Phase 9.2.1 — Methanol equipment, investment and scale

**Phase 9.2.2 update.** The [underlying reference review](methanol-scaling.md) traces Pratschner's exponent to a specific interval. The seven-segment result below measures numerical precision for a constant exponent. It does not validate the cost assumptions across plant sizes.

**Use Nyári to define the plant and keep two capital scenarios for evaluation.** The V4 equipment schedule reproduces the paper exactly. The V4 chart measures an annual cost per tonne, so Gold needs a separate curve of total investment against capacity. Pratschner provides an alternative specifically for synthesis at a much smaller scale. This analysis leaves the production recipe, model prices and TEMOA unchanged.

## Reconstructing the reference plant

[Nyári et al. (2020)](https://doi.org/10.1016/j.jcou.2020.101166), supplied as `Methanol_CCU_TEA_v4modelmatch.pdf`, Table A4 (p. 12), reports the final equipment estimates in 2018 EUR. The reconstruction starts with that column. Repeating the paper's historical exchange and Chemical Engineering Plant Cost Index adjustments would double count escalation. The corresponding V4 cells are on the Methanol sheet of `data_files/old_files/Copy of Gasoline_model_Draft_V4.xlsx`.

| Equipment | V4 cell | Nyári and V4, million EUR 2018 | Share | Nyári estimation method |
|---|---|---:|---:|---|
| Heat exchanger network | D10 | 19.34 | 31.97% | Aspen Energy Analyzer |
| Distillation columns | D11 | 4.68 | 7.74% | Aspen Process Economic Analyzer |
| Compressors | D12 | 17.95 | 29.67% | Aspen Process Economic Analyzer |
| Flash separators | D13 | 0.42 | 0.69% | Aspen Process Economic Analyzer |
| Reactor | D14 | 16.43 | 27.16% | Methanol output raised to 0.6 |
| Gas furnace | D15 | 1.67 | 2.76% | Heat duty raised to 0.6 |
| **Purchased equipment cost (PEC)** | **D16** | **60.49** | **100%** | |

Heat exchange, compression and the reactor account for 88.8% of PEC. The [synthesis boundary](methanol-boundaries.md) includes CO₂ compression from 2 to 50 bar, reaction, separation, heat recovery and purification. It excludes upstream capture and electrolysis. Keep H₂ delivery at 50 bar for the reference. No incremental booster cost was added.

### Three different capital measures

At 5,000 t/day and 8,760 hours/year (Table 4, p. 6) the reference is 1,825,000 t/year. Equations 14 and 17 give the following values.

| Measure | Calculation | Million EUR 2018 | Million CAD 2020 |
|---|---|---:|---:|
| Purchased equipment | Sum of Table A4 | 60.49 | 94.93 |
| Total project CAPEX | 6.32 × PEC | 382.30 | 599.95 |
| Fixed capital investment (FCI) | CAPEX / 1.47 | 260.07 | 408.13 |

Total project CAPEX covers installation, piping, civil works and land as well as start-up, working capital and R&D. The €122.23 million difference between CAPEX and FCI is an aggregate. The paper does not itemize it sufficiently to assign it entirely to working capital. FCI is the closest available comparison to Pratschner's fixed capital. Retain full CAPEX as a separate scope sensitivity, 47% above FCI. Do not add these measures together. Decide which costs GeoCANOE should finance before adopting an investment schedule.

## Reproducing the V4 workbook

V4 D9 is the paper reference. **D8 sets the displayed example to twice that capacity.** D17 scales the entire PEC by (Q / 1,825,000)^0.6, D18 multiplies by 6.32 and D19 divides D18 by 1.47. Nyári only reports explicit 0.6 factors for the reactor and furnace. The four Aspen estimates comprise 70.1% of PEC and have no published exponent in Table A4. Scaling the entire basket this way is a V4 assumption.

| Quantity | Reference, 1.825 Mt/year | V4 displayed case, 3.650 Mt/year |
|---|---:|---:|
| Scaled PEC, million EUR | 60.490 | 91.686 |
| Project CAPEX, million EUR | 382.297 | 579.454 |
| FCI, million EUR | 260.066 | 394.186 |
| Annualized CAPEX, million EUR/year | 30.808 | 46.696 |
| Fixed expenses, million EUR/year | 10.870 | 18.591 |
| Combined charge, EUR/t | 22.837 | 17.887 |

The annual rows follow V4, including at reference size. V4 D4:D6 uses 7% over 30 years, giving a capital recovery factor of 0.0805864. Nyári assumes three years of construction and 25 years of operation at 7%. V4 H4:H11 scales 56 workers linearly with capacity at €60,000 plus €18,000 overhead per worker, then adds 1.5% maintenance, 0.5% insurance and 0.5% taxes on FCI. Labour scaling and financing are workbook assumptions. These rows reproduce the chart only.

The reconstruction matches **all 40 cached chart values** from 100,000 to 4 million t/year at relative tolerance 1e−10. D22 and H20 calculate (annualized CAPEX + fixed expenses) / Q. The fitted curve is approximately 4,500.50 × Q^−0.366219 EUR/t. The [legacy Gold implementation](production-audit.md) integrates a rounded version as marginal investment, producing about 45.03 million model units at 1 Mt/year. Even multiplying the chart by Q would yield an annual expense. For a replacement, supply cumulative capital directly and handle annual fixed costs separately.

## Alternative from Pratschner

[Pratschner et al. (2023)](https://doi.org/10.1016/j.jcou.2023.102563), supplied as `Methanol_PtX_TEA.pdf`, separates synthesis from biomass CHP, capture, electrolysis and grid connection. Use only the synthesis line. Tables 3 and 5 (pp. 4 and 7) give €18.3 million FCI in 2022 and 43,663 t/year at 8,000 hours. The second design doubles the nominal rate and reports €31.8 million. Equation 6 with exponent 0.80 yields €31.86 million using the rounded anchor. These are linked design estimates, not two independent price observations.

Table A3 (p. 11) rescales five literature estimates to approximately 30.2 MW of methanol. The resulting €13.8–24.4 million range describes uncertainty at one size. Do not treat it as five sizes or multiply the reported FCI again by the 5.04 installation factor in Eq. 7.

### Comparable investment curves

For this comparison Q is annual nameplate capacity at 8,760 hours, consistent with the current [Gold annual accounting](methanol-temoa-audit.md). A plant rated at 43,663 / 8,000 t/h has equivalent nameplate capacity of 47,810.985 t/year. This conversion preserves throughput per hour. It does not increase Pratschner's reported annual production. Revisit this mapping if an explicit availability constraint is introduced.

The [project conversion policy](economics.md) gives 1.569320 CAD 2020 per EUR 2018 and 1.177653 per EUR 2022. Neither multiplier adjusts for regional construction conditions or different equipment coverage. Use the following **total FCI in millions of CAD 2020**.

- Nyári reference with V4 scaling: **408.1266 × (Q / 1,825,000)^0.60**
- Pratschner synthesis: **21.5510 × (Q / 47,810.985)^0.80**

| Capacity (t/year) | Nyári / V4 FCI (M CAD) | Pratschner FCI (M CAD) |
|---:|---:|---:|
| 10,000 | 17.95 | 6.16 |
| 47,811 | 45.89 | 21.55 |
| 100,000 | 71.46 | 38.89 |
| 250,000 | 123.82 | 80.95 |
| 500,000 | 187.68 | 140.94 |
| 1,000,000 | 284.47 | 245.38 |
| 1,825,000 | 408.13 | 397.06 |

The last row is outside Gold's current upper bound. At the smaller study's size V4 scaling gives over twice its FCI. The apparent agreement near 1.825 Mt/year relies on extrapolating Pratschner about 38-fold from its reference. Treat both relationships as scenarios. Avoid splicing them or fitting one exponent through two plants with different cost boundaries.

## Piecewise-linear experiment

![Unit capital cost and relative interpolation error for both scenarios](assets/methanol-investment.png)

Test total capital at zero and geometrically spaced positive capacities between 10,000 and 1,000,000 t/year. The upper bound matches Gold. The lower knot is a numerical assumption below the smallest positive build in the historical `49ce81c6` run (18,030 t/year across 100 active sites). That run predates the balance correction. It provides a stress test, not a minimum feasible plant size.

| Intervals including zero | Maximum shortfall, Nyári / V4 | Maximum shortfall, Pratschner |
|---:|---:|---:|
| 4 | 6.67% | 4.49% |
| 6 | 2.49% | 1.67% |
| 7 | 1.74% | 1.16% |
| 9 | 0.99% | 0.66% |

**Seven intervals** are the smallest tested common choice below an illustrative 2% relative error over the positive range. Use nine for a 1% target. With seven, the rounded knots are 0, 10,000, 21,544, 46,416, 100,000, 215,443, 464,159 and 1,000,000 t/year. For each adjacent pair, pass the two capacities and their corresponding total investments to `cost_invest_eos`. Use full precision. The marginal slope is the increase in investment divided by the increase in capacity. Keep the zero-build cost at zero.

The chord underestimates both concave curves. For a positive segment with line mQ + b and exponent α, maximum relative error occurs at Q = αb / ((1 − α)m). The percentages exclude the interval from zero to the first knot. At 5,000 t/year that interval understates FCI by **24.2% and 12.9%** respectively. Check small builds and solve time before choosing a production configuration. Reducing the first knot or explicitly modelling a minimum build are distinct decisions.

Run `python scripts/compare_methanol_segments.py` to regenerate the plot and print cumulative knots. Run `python -m pytest -q tests/test_methanol_costs.py` to check the workbook, the published reference sizes and interpolation error. The standalone functions are in `src/geocanoe/costs/production/methanol.py`.
