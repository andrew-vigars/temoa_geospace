# Phase 9.4 — Methanol costs in Gold

Gold replaces the historical V4 annual-cost fit for `METOH_PLANT`. Choose the formulation in `registry/model.toml`, a scenario overlay or the Gold configurator. Existing scenarios without this section inherit the new default when rebuilt. Previously built databases retain their original costs.

```toml
[methanol_production]
form = "piecewise-linear"
segments = 5
```

Use `form = "linear"` for IEA. In a sensitivity matrix, select both forms and enter `5,7,9` in the methanol segments field. This produces one linear case and three hybrid cases with other settings held constant. Segment count includes the origin interval. Four is the minimum to retain both exponent changes and the first positive knot. The [five-segment approximation](methanol-comparison.md) can understate investment by 7.423% between 10,000 and 1,000,000 t/year and by more below that range.

Hydrogen, methanol and pipeline selectors remain independent. A future common plant count can supply this field for active piecewise cases. Pipeline counts, H₂ settings and the legacy gasoline curve keep their existing defaults.

## Encoded costs

Both cases use a 25-year synthesis life and a 1,000,000 t/year ceiling per region. Linear builds enforce the ceiling with `limit_capacity`. Hybrid builds use the final segment bound. Annual capacity and production use tonnes of methanol. Monetary values are CAD 2020.

| Gold table | IEA linear | Nyári–Schemme hybrid |
|---|---|---|
| `cost_invest` | 247.2931 per annual tonne | Empty for methanol |
| `cost_invest_eos` | Empty for methanol | Cumulative FCI plus capitalized FCI-linked expenses |
| `cost_fixed` | 7.41879 per annual tonne each year | Payroll of 3.75605 per annual tonne each year |
| `cost_fixed_eos` | Empty for methanol | Empty for methanol |
| `cost_variable` | 1.42917 per tonne produced | 1.42917 per tonne produced |

The [operating schedule](methanol-operating.md) charges cooling and catalyst once on combined methanol output. The [physical recipe](methanol-temoa-audit.md) still draws CO₂, hydrogen and synthesis electricity from their own supply technologies. Hydrogen production, transport and any future delivery booster remain separate.

## Why one set of segments works

TEMOA allocates separate binary variables for investment and annual fixed EOS, even at identical capacities. Here annual fixed expenses are exactly 2.5% of interpolated FCI plus linear payroll. A constant multiplier on every investment endpoint reproduces the FCI-linked expense for every capacity. Payroll remains an annual charge, including during idle periods.

Let A(r,n) be the present value of one unit paid annually for n years at rate r, equal to n when r is zero. With loan rate i, social discount rate d, horizon H and equal process and loan lives L = 25, TEMOA gives each investment dollar weight A(d,min(H,L)) / A(i,L). Each annual fixed dollar gets weight A(d,H). Gold therefore multiplies FCI by

```text
1 + 0.025 × A(i,L) × A(d,H) / A(d,min(H,L))
```

**Reporting matters.** At 3% financing over 25 years, divide the hybrid investment amount by **1.4353286923** to recover installed capital. Apply 2.5% to that capital and add payroll to report annual fixed costs. Never add that 2.5% again to the solved objective. For other rates use the manifest's `methanol_production_evidence.multiplier`. The same record retains the raw FCI knots, rates and capacity bounds. Effective costs enter the Gold fingerprint.

This equivalence assumes a single investment period, no existing synthesis capacity, no survival curves and TEMOA's default loan life equal to the plant life. The encoder rejects conflicting charges and overrides. Rebuild Gold after changing financing. Revisit the formulation before introducing multiple vintages or retirements.

## Verification

Two provincial audit builds with roads off covered 6,787 nodes each. Four offshore facilities beyond the 60 km snap tolerance were excluded. This was a test profile only. Hybrid methanol with linear H₂ produced 33,935 methanol investment intervals. Linear methanol with piecewise H₂ produced 6,787 linear investment rows. Both supplied one payroll or fixed bill and one variable price per node.

Run the following on an audit build with the default H₂ pipeline settings and an eligible pair of nodes.

```powershell
python scripts/validate_methanol_gold.py $database R10 R14 --demand 100000 --costs
```

The script reads Gold without modifying it and solves temporary TEMOA cases. It checks local, imported and half-imported hydrogen supply. Subtracting a control with synthesis charges removed isolates synthesis NPV. At 100,000 t/year and 3% loan and discount rates, the linear case yielded CAD 40.1364 million and the hybrid CAD 55.8912 million. Both passed half-load and idle checks at the same installed capacity. The idle control includes an independent 1 MWh load so the TEMOA flow writer has a nonempty result.

The hybrid objective matched a separate investment and fixed EOS control with five investment and five fixed binaries. The shared formulation used five investment binaries and zero fixed binaries. The linear case used zero methanol binaries. These counts precede solver presolve. National solve time and sensitivity of site choices remain untested.
