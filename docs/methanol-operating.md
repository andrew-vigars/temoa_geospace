# Phase 9.3 — Methanol operating costs

**Carry forward two annual fixed-cost schedules and one common variable allowance of CAD 1.4292/t produced.** This is a synthesis-only comparison in CAD 2020. The common allowance holds cooling and catalyst assumptions constant when comparing investment cases. It is a GeoCANOE assumption for the IEA case. The [investment comparison](methanol-comparison.md) uses five intervals by default, with seven and nine reserved for later sensitivity runs.

## Fixed expenses follow installed capacity

Let Q denote nameplate t/year and I(Q) total synthesis fixed capital in CAD 2020. Annual fixed expenses continue during idle periods. A site with zero capacity incurs zero expense.

* **Nyári–Schemme** uses 0.025 × I(Q) + 3.75605 × Q CAD/year. [Nyári et al. (2020)](https://doi.org/10.1016/j.jcou.2020.101166), Eq. 18 and Table 5, assign 1.5% to annual O&M, 0.5% to insurance and 0.5% to property taxes and fees. The 56 workers each cost €60,000 plus €18,000 overhead per year. At 1,825,000 t/year payroll is €4.368 million and the FCI-based bill is €6.502 million. Together they give €10.870 million or CAD 17.058 million per year. This reference lies above the model ceiling.
* **IEA linear** uses 3% of installed capital annually, or 7.41879 × Q CAD/year. The [IEA 2026 annex, p. 8](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=8) gives a single fixed rate for synthesis including distillation. Apply it once without adding Nyári payroll or maintenance.

The original V4 Methanol H4:H11 scales staffing in proportion to nameplate. Retain that approximation for the hybrid while replacing V4's capital scaling. Nyári supplies only one staffing observation. At 10,000 t/year this rule implies 0.31 full-time equivalents, which could understate stand-alone staffing. Treat it as an allocation of labour cost. [Pratschner et al. (2023)](https://doi.org/10.1016/j.jcou.2023.102563), Table 4, bracket synthesis maintenance at 1.5–3% of synthesis FCI. Their wider labour and other expenses cover multiple plants, including electrolysis and capture.

| Nameplate t/year at default knots | Hybrid fixed CAD/year | IEA fixed CAD/year |
|---:|---:|---:|
| 0 | 0 | 0 |
| 10,000 | 216,019 | 74,188 |
| 56,235 | 799,781 | 417,195 |
| 316,236 | 3,128,883 | 2,346,090 |
| 474,792 | 4,470,160 | 3,522,384 |
| 1,000,000 | 9,377,176 | 7,418,794 |

At 1 Mt/year the hybrid saves about CAD 22.45 million upfront versus IEA but costs CAD 1.96 million more each year in fixed expenses. Compare financed totals before drawing conclusions from the capital crossover.

## Variable expenses follow actual production

Nyári Eq. 19 and Tables 2 and 5 give the following reconstruction. Use the study's 2018 reference year for operating prices as an assumption because Table 4 specifically identifies the equipment year. The [currency conversion](economics.md) is 1.56932016 CAD 2020 per 2018 EUR. Divide annual expenses by reference output at 8,760 hours.

| Component | Reference EUR/year | CAD 2020/t produced |
|---|---:|---:|
| Cooling water | 1,131,214 | 0.97273 |
| Catalyst replacement | 530,803 | 0.45644 |
| Total | 1,662,017 | 1.42917 |

The 4,000 tubes have 4,000 × π × (0.1/2)² × 12 = 376.99 m³ of bed. Interpreting 1,500 kg/m³ as particle density and deducting 68% voidage gives 180,956 kg per charge. Apply €8.8/kg every three years. This is an inferred inventory. A bulk-density interpretation would remove the voidage adjustment and raise the catalyst term to CAD 1.4264/t. As in the paper's variable classification, scaling with tonnes assumes replacement tracks use. Calendar-driven replacement would increase unit costs at low utilization. Cooling is a utility bill for heat rejection, with no extra electrical demand.

At full output the two residuals total CAD 2.608 million/year. For a source check only, restore Nyári's H₂, CO₂ and electricity prices at the [recipe](methanol-balances.md) quantities. Adding 0.192 × 4,100 + 1.397 × 25 + 0.175 × 30 EUR/t to residual and fixed expenses gives €834.24/t or €1,522.49 million/year, consistent with section 3.2's total above €1,500 million. Exclude those three purchases from the residual because the model already supplies them. V4 H14:H16 contains only their quantities. Keep hydrogen delivery compression deferred and exclude oxygen credits.

## Gold implementation boundary

Phase 9.4 implemented the [Gold cost schedules and shared segment decisions](methanol-gold.md). The observations below describe the earlier audit and implementation plan.

Both Phase 9.1.6 audit databases have 27,148 methanol investment rows across 6,787 regions and zero methanol rows in each of `cost_fixed`, `cost_fixed_eos` and `cost_variable`. The [legacy curve](production-audit.md) already includes annual fixed expenses in its source data. Replace it when introducing these charges. Leave upstream H₂ and gasoline untouched.

For future Gold integration, evaluate fixed expenses at the same capacity knots as investment. Linear payroll interpolates exactly, so the five-interval peak absolute investment error of CAD 3.357 million implies up to CAD 83,936/year fixed understatement over the comparison range. Verify that TEMOA shares the segment decisions before assuming there is no extra computational cost. Charge the residual once per tonne of joint output. Test idle, partial-load and full-load cases. Keep seven- and nine-interval solves optional pending full-scale performance.

Run `python scripts/compare_methanol_investment.py` to reproduce the knot bills and residual rates. Run `python -m pytest -q tests/test_methanol_costs.py` to check the reconstruction. These calculations leave Gold and TEMOA unchanged.
