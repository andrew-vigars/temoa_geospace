# Phase 9.2.4 — IEA linear and Nyári–Schemme investment

**Five intervals are the default for the candidate hybrid** to limit full-scale solve complexity. Seven and nine are optional future Gold sensitivity runs. They are the smallest counts meeting 2% and 1% maximum relative error respectively over 10,000–1,000,000 t/year with both exponent changes pinned. See [operating costs](methanol-operating.md) for the corresponding annual charges. The [hybrid](methanol-scaling.md) remains tentative. No active Gold or TEMOA inputs changed.

## Investment at the same nameplate capacity

The [IEA Global Hydrogen Review 2026 annex, p. 8](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=8) gives USD 220 per annual tonne for synthesis including distillation, excluding electrolysis. Apply the [inferred USD 2025 basis used for H₂](electrolyser-costs.md) and the [project currency policy](economics.md). The result is 220 × 1.3978 × 104.3 / 129.7 = **247.2931 CAD 2020 per t/year**. Use the quoted annual capacity directly because the table gives no operating hours for a separate adjustment.

Compare this installed CAPEX with Nyári fixed capital of CAD 408.127 million at 1.825 Mt/year scaled by Schemme's three exponents. The IEA does not itemize enough costs to establish identical capital coverage. Hold the Nyári recipe fixed. Exclude annual O&M, feedstocks, electrolysis investment, capture and transport from both columns.

| Nameplate t/year | IEA, M CAD 2020 | Continuous hybrid, M CAD 2020 | Hybrid relative to IEA |
|---:|---:|---:|---:|
| 10,000 | 2.47 | 7.14 | +188.7% |
| 50,000 | 12.36 | 21.71 | +75.6% |
| 100,000 | 24.73 | 35.04 | +41.7% |
| 250,000 | 61.82 | 66.00 | +6.8% |
| 316,236 | 78.20 | 77.64 | −0.7% |
| 500,000 | 123.65 | 113.13 | −8.5% |
| 1,000,000 | 247.29 | 224.85 | −9.1% |

The continuous curves cross at **308,971 t/year**. IEA charges the same total investment for five 100,000 t/year plants as for one 500,000 t/year plant. The hybrid charges CAD 175.21 million versus CAD 113.13 million, a CAD 62.09 million difference before transport and site-specific costs.

![Unit investment and error of five, seven and nine cumulative investment segments](assets/methanol-hybrid.png)

## How the approximation is constructed

Count the zero-to-first-knot segment. Retain 316,236 and 474,792 t/year, where the exponent changes. At each positive knot evaluate total FCI directly. Within a power-law band, maximum relative chord error depends only on the ratio of capacities. Use equal ratios within each band, allocating additional intervals to the band with the largest peak error. For a chord mQ + b and exponent d, the interior peak is at d × b / ((1 − d) × m). A separate 100,001-point grid checks the analytic maximum.

| Intervals | Maximum shortfall | Largest absolute shortfall, M CAD | Approximate crossover, t/year |
|---:|---:|---:|---:|
| 4 | 24.718% | 7.285 | 283,439 |
| **5** | **7.423%** | 3.357 | 301,966 |
| 6 | 3.428% | 1.833 | 305,107 |
| **7** | **1.955%** | **1.142** | **306,335** |
| 8 | 1.259% | 0.777 | 306,982 |
| **9** | **0.877%** | **0.562** | **307,380** |
| 10 | 0.646% | 0.425 | 307,648 |

For five intervals the rounded endpoints are **0, 10,000, 56,235, 316,236, 474,792 and 1,000,000 t/year**. Use full precision in calculations. The first positive band gets two intervals, the next two get one each. The last marginal slope rises from 188.13 to 223.48 CAD per annual tonne. Retain that transition when encoding cumulative costs. The [Phase 9.2.1 comparison](methanol-investment.md) used different knots for constant exponents.

**Small plants.** The first interval has zero absolute error at zero but approaches 100% relative understatement as positive capacity approaches zero. At 5,000 t/year the shortfall is 19.28% with all three counts. If plants that small matter, move the first knot to 5,000 and use eight intervals for 2% or ten for 1%. No minimum build is imposed. Extrapolation of engineering costs outside 78,840–698,172 t/year remains a separate uncertainty.

## Check using historical plant sizes

Repricing the unchanged 100 positive capacities in `pipe-eos-nt-0001` (fingerprint `49ce81c6`) gives CAD 8,600.86 million for IEA and CAD 8,614.13 million for the continuous hybrid. Five intervals yield CAD 8,455.84 million (1.838% low). Seven intervals yield CAD 8,568.88 million (0.525% low), nine CAD 8,593.19 million (0.243% low). All three preserve the cheaper option at every individual site, yet reverse the aggregate ranking. The original run predates the balance correction.

For close comparisons, recompute continuous investment at each solved capacity and check whether the conclusion survives. Repricing fixes the build decisions. A higher-resolution solve is needed to check whether locations or sizes change. These tests measure interpolation, not solve time or national system cost.

Run `python scripts/compare_methanol_investment.py` to regenerate the figure and endpoints. Add `--historical path/to/solved.sqlite` for the read-only comparison. Run `python -m pytest -q tests/test_methanol_costs.py` to check the rates, breakpoints, crossover and errors.
