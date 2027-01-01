# Methanol investment scaling

## Phase 9.2.3 — Tentative Nyári reference with Schemme scaling

**Carry one hybrid curve forward for screening.** Keep the [Nyári plant and its fixed capital](methanol-investment.md) at 1,825,000 t/year. Use Schemme's ratios between sizes. This preserves Nyári's equipment scope without adding a second installation factor. The curve is continuous and remains outside Gold.

| Decision | Treatment |
|---|---|
| Investment basis | Nyári Table A4 and Eqs. 14 and 17 give €60.49 million × 6.32 / 1.47 = €260.066 million FCI in 2018. The project conversion gives **CAD 408.127 million in 2020 prices**. |
| Capital boundary | Use FCI for both studies. Nyári's broader project CAPEX is 1.47 times FCI. Schemme adds 15% working capital to FCI. Applying either uplift to the hybrid would change the selected scope. |
| Process boundary | Retain Nyári's synthesis, compression, heat recovery and purification, including H₂ delivered at 50 bar. Schemme models an 80-bar reactor. Transfer only the scale response, with no automatic pressure adjustment, capture or electrolyser investment. |
| Annualization | Use nameplate tonnes per year at 8,760 hours. Exclude financing and annual O&M. No Canadian construction location adjustment was inferred from currency conversion. |

Starting at Nyári's reference, move down to 474,792 t/year using d = 0.991, then to 316,236 using d = 0.800, then to smaller capacities using d = 0.691. At each step multiply the preceding investment by the capacity ratio raised to d. Carry the resulting investment into the next interval to avoid jumps.

| Nameplate t/year | FCI, million CAD 2020 | CAD 2020 per t/year |
|---:|---:|---:|
| 10,000 | 7.14 | 713.83 |
| 78,840 | 29.73 | 377.14 |
| 100,000 | 35.04 | 350.43 |
| 250,000 | 66.00 | 264.02 |
| 316,236 | 77.64 | 245.52 |
| 474,792 | 107.47 | 226.36 |
| 698,172 | 157.49 | 225.57 |
| 1,000,000 | 224.85 | 224.85 |
| 1,825,000 | 408.13 | 223.63 |

**What remains uncertain.** Schemme's largest costed plant is 698,172 t/year. Continuing 0.991 up to Nyári's reference spans a factor of 2.61 in capacity and affects every smaller estimate. Continuing 0.691 below 78,840 t/year is also extrapolation. The 10,000–1,000,000 range remains an experiment. The Nyári reference does not raise Gold's existing capacity ceiling.

At Schemme's five sizes the hybrid is 16.94–17.30% above Schemme's own FCI after currency conversion. The nearly constant difference follows from borrowing the same scaling shape. It provides no independent validation or justification for a further 17% markup. At 100,000 t/year the V4 0.60 assumption would give CAD 71.46 million at the same reference, versus CAD 35.04 million here.

Run `python scripts/review_methanol_scaling.py` to reproduce the comparison. Tests check the reference, zero cost at zero capacity, continuity and exponents. No segment count has been selected for this curve.

## Phase 9.2.2 — Where does the 0.80 exponent apply?

**Keep Pratschner's constant 0.80 curve as a sensitivity.** Its cited engineering study supports 0.80 between roughly 316,000 and 475,000 t/year. Across the wider 10,000–1,000,000 t/year experiment, first test a curve that retains the source's changes in scale economies. Treat investment level and scaling as separate choices.

## Tracing the exponent

[Pratschner et al. (2023)](https://doi.org/10.1016/j.jcou.2023.102563), supplied as `Methanol_PtX_TEA.pdf`, apply Eq. 6 to total investment. Table 3 on p. 4 cites **reference 28, Steffen Schemme's 2020 RWTH Aachen dissertation**, for the methanol synthesis exponent. The other cited engineering texts describe cost estimation more generally. The paper gives no separate fit or justification for using this particular interval at the smaller design sizes.

[Schemme, Eq. 3-11](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=98) obtains the exponent between two costed designs as **d = ln(FCI₂ / FCI₁) / ln(Q₂ / Q₁)**. FCI is total fixed capital investment. The exponent on investment *per unit of capacity* is d − 1. A doubling at d = 0.80 increases total investment by 74.1% and lowers unit investment by 12.9%.

Schemme calculated five designs from equipment estimates. [Table 6-4 and the following discussion](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=179) and [Appendix Table A-62](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=371) report three intervals. MW denotes methanol output power. The annual equivalents below use the individual mass flows in [Table A-60](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=366) multiplied by 8,760 hours. This is GeoCANOE's current nameplate convention.

| Methanol MW | Annual equivalent (t/year) | Published d | d from rounded MW and FCI | Unit cost reduction per doubling implied by d |
|---|---:|---:|---:|---:|
| 50–200 | 78,840–316,236 | 0.691 | 0.6915 | 19.3% |
| 200–300 | 316,236–474,792 | 0.800 | 0.7996 | 12.9% |
| 300–441 | 474,792–698,172 | 0.991 | 0.9894 | 0.6% |

The doubling column illustrates the mathematical effect only. The upper two intervals are narrower than a doubling. Table 6-4 prints 445 MW at the upper end. Tables A-60 and A-62 and §6.3.2 use 441 MW. A-62 rounds the upper mass flow to 80 t/h, whereas A-60 gives 79.7. Retain the published exponents and the A-60 cost points separately.

For the middle interval, ln(60.02 / 43.40) / ln(300 / 200) = **0.7996**. At 218 MW, €43.40 million × (218/200)^0.8 gives €46.50 million, within 0.2% of €46.57 million. This is an internal check on the engineering estimates. The five designs are simulations, not independent vendor quotes.

The [equipment sizing method and Table 3-5](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=97) impose minimum equipment sizes and parallel units beyond maximum equipment sizes. Replicating trains limits further unit-cost reductions. The nearly linear upper interval therefore has an engineering explanation. The precise transition depends on the flowsheet.

![Relative investment per tonne of annual capacity at a shared 300 MW reference. Labels show published interval exponents.](assets/methanol-scaling.png)

## Auditing the investment level

Pratschner Table A3 (p. 11) converts five estimates to about 30.2 MW of methanol. Their arithmetic mean is €18.28 million, consistent with the selected €18.3 million. The individual observations have different origins. They are not five independent validations of the exponent.

| Reference in Table A3 | Converted FCI, M EUR 2022 | Evidence check |
|---|---:|---|
| [5] [Decker et al. (2019)](https://doi.org/10.1016/j.apenergy.2019.05.085) | 14.2 | Pratschner lists €350/kW. The original capacity and treatment of auxiliaries could not be independently confirmed. |
| [28] Schemme, €60 million | 13.8 | Consistent with €60.02 million FCI at 300 MW before resizing. |
| [28] Schemme, €390/kW | 16.9 | Unresolved. The entry appears under the same 299.6 MW capacity heading. At 300 MW Schemme reports €230.1/kW including working capital. |
| [4] [Brynolf et al. (2018)](https://doi.org/10.1016/j.rser.2017.05.288) | 22.1 | A [coauthor's synthesis comparison](https://www.innovatum.se/wp-content/uploads/2017/03/cthmaria-grahnliquid-wind.pdf#page=16) associates €500/kW with 50 MW, so verify the denominator before resizing from 299.6 MW. |
| [24] Peters, Timmerhaus and West (2003), fifth edition | 24.4 | Pratschner gives €15 million in 2000 at 41.5 MW. The source table and equipment boundary remain unverified. |

[Schemme's Eq. 3-12](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=99) adds 15% working capital to FCI. Thus €60.02 million / 300,000 kW = €200.07/kW FCI and €230.08/kW including working capital. The 50 MW design's €382.8/kW is closer to €390/kW, but assigning the latter to that design would be speculative. Treat both [28] entries as related evidence. A second quotation from the same source adds no independent plant observation.

Pratschner uses CEPCI escalation to 2022, a 1.11 US Gulf Coast to Germany location adjustment where relevant, 1.05 USD/EUR and a 5.04 equipment-to-FCI factor. The reported FCI should not receive that factor again. The paper does not provide enough intermediate calculations to reproduce every row unambiguously. In contrast, Schemme's [Eq. 3-9](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=97) uses a greenfield component estimate with contingencies, fees and site facilities. [Section 5.3.1](https://publications.rwth-aachen.de/record/803938/files/803938.pdf#page=133) uses 80 bar synthesis, compared with 50 bar in the [Nyári reference](methanol-boundaries.md). Keep the existing physical recipe unchanged.

Pratschner's two plant sizes correspond to 30.2 and 60.4 MW of product, distinct from the 50 and 100 MW electrolyser ratings. Table 5's 43,663 t over 8,000 hours corresponds to 47,811 t/year nameplate and double that is 95,622 t/year. The smaller plant is below Schemme's study and the larger lies in the 0.691 interval. Their €18.3 million and €31.8 million imply d = 0.797, as expected from the chosen scaling assumption.

## Separate the cost level from the curve shape

The table converts Schemme's 2017 EUR FCI at 1.527995 CAD 2020 per EUR with the [project policy](economics.md). The Pratschner column uses the [Phase 9.2.1 alternative](methanol-investment.md). The last column instead holds Schemme's 300 MW investment fixed and changes only the exponent to 0.80 across the full range, using the reported mass flows. A negative value indicates underestimation.

| Capacity t/year | Schemme FCI, M EUR 2017 | Schemme M CAD 2020 | Pratschner M CAD 2020 | Same-reference 0.80 error |
|---:|---:|---:|---:|---:|
| 78,840 | 16.64 | 25.43 | 32.15 | −14.23% |
| 316,236 | 43.40 | 66.31 | 97.69 | −0.09% |
| 346,020 | 46.57 | 71.16 | 104.98 | +0.06% |
| 474,792 | 60.02 | 91.71 | 135.22 | 0% |
| 698,172 | 87.87 | 134.26 | 184.08 | −7.01% |

At 474,792 t/year the published 0.80 slope is well supported locally, yet the Pratschner cost level is about 47% higher than Schemme's. Price conversion alone cannot reconcile equipment, plant location or scope.

## Consequences for GeoCANOE

In historical run `pipe-eos-nt-0001` (fingerprint `49ce81c6`), the five size bands below, within and above the three intervals contained **8, 57, 10, 7 and 18** positive methanol sites respectively. Only **10.6%** of installed capacity fell in the 0.80 band. Sites above the study range accounted for **48.7%**. This predates the production balance correction and is useful only for testing coverage.

1. Evaluate a synthesis-only investment curve through the five A-60 fixed capital points alongside constant 0.80 and historical V4 0.60 cases. For a shape-only sensitivity, apply the same cost at 300 MW to all alternatives. Preserve the original price levels in a separate comparison.
2. Retain the measured changes of slope when choosing breakpoints. The marginal investment between the last two points rises relative to the preceding interval. A globally concave power-law fit would hide that transition. Test the interval bounds and cumulative investment directly in TEMOA.
3. Below 78,840 t/year, test explicit small-plant costs or minimum-size assumptions. Above 698,172 t/year, test proportional replication at the last unit cost against continuing the upper exponent. Label both tails as extrapolations. No new minimum or maximum is adopted here.

Run `python scripts/review_methanol_scaling.py` to recreate the figure and checks. Pass `--historical path/to/solved.sqlite` to calculate site and capacity shares for a single scenario and period. This review changes no investment coefficients.
