# Methanol accounting in TEMOA

## Phase 9.1.6 — Integrated Gold and TEMOA validation

**Result.** Both Gold exports contained the expected input shares and efficiencies at all 6,787 nodes. All 21 controlled solves with the installed TEMOA v4, EOS extension and HiGHS passed. One tonne of methanol requires **1.397 t captured CO₂, 0.192 t H₂ and 10.0054 MWh of electricity including electrolysis**. Metered electricity in this test ends at the [selected synthesis boundary](methanol-boundaries.md).

### Annual balances

| Methanol (t) | Captured CO₂ (t) | H₂ (t) | Electrolysis (MWh) | Synthesis (MWh) | Total wind generation (MWh) |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 13,970 | 1,920 | 98,304 | 1,750 | 100,054 |
| 100,000 | 139,700 | 19,200 | 983,040 | 17,500 | 1,000,540 |
| 250,000 | 349,250 | 48,000 | 2,457,600 | 43,750 | 2,501,350 |

Each case uses one representative year. The plant capacities in t/year equal the corresponding annual quantities at the minimum-cost solution. TEMOA sums the three methanol output contributions once. The 100,000 t case requires 19,200 t/year of electrolysis capacity, equivalent to 112.22 MW at 8,760 full-load hours. This is the basis for H₂ investment conversion. It differs from installed wind capacity, which depends on local resource factors.

| H₂ supply to R14 at 100,000 t/year MeOH | H₂ capacity at R10 (t/year) | H₂ capacity at R14 (t/year) | Shared H₂ pipe (t/year) | R10 power (MWh) | R14 power (MWh) | Total wind (MW) |
|---|---:|---:|---:|---:|---:|---:|
| Local | 0 | 19,200 | 0 | 0 | 1,000,540 | 308.5007 |
| Half imported | 9,600 | 9,600 | 9,600 | 491,520 | 509,020 | 311.9588 |
| All imported | 19,200 | 0 | 19,200 | 983,040 | 17,500 | 315.4169 |

Wind generation divided by 8,760 and the exported annual wind factor at each node reproduces the solved MW. R10 has a lower factor (0.36197) than R14 (0.37023), so moving electrolysis to R10 increases installed wind capacity while total electricity stays constant. Pipeline electricity is priced through transport costs and creates no additional electricity commodity demand. The optional delivery booster remains excluded.

### Scope and reproduction

The test used two temporary `prov-default` Gold builds with pipelines on, roads off, no emissions price, and either linear or piecewise-linear H₂ investment (fingerprints `7240ddd8` and `f5bc7ef3`). The available 30 km provincial grid was a test input only. No baseline resolution has been selected. Four offshore Newfoundland and Labrador facilities 283–355 km from the graph were excluded from these builds under the 60 km snap rule.

The validator opens the supplied database read-only. For each solve it exports a temporary subset with the actual node and corridor coefficients, investment tables, wind factors and resource limits. Methanol becomes final demand to isolate it from gasoline production. The test restricts available routes and uses activity limits to force the mixed case while leaving capacities endogenous. It reads back `output_flow_in`, `output_flow_out` and `output_net_capacity` and checks the solved EOS capacities. Flow and capacity tolerances are 1e−7 relative and 1e−6 absolute.

For a single-period Gold build with wind, base CO₂ capture, piecewise pipeline CAPEX and linear pipeline fixed O&M, choose adjacent source and sink regions with adequate wind, sink CO₂ and bidirectional H₂ pipeline eligibility. Supply the path in `$database`. Node IDs below belong to the test build. The script assumes no grid spacing.

```powershell
foreach ($tonnes in 10000, 100000, 250000) {
    python scripts/validate_methanol_gold.py $database R10 R14 --demand $tonnes
}
```

Each invocation runs local, fully imported and half-imported H₂. Both investment forms passed these nine cases. The piecewise H₂ build also passed three cases with R14 and R10 reversed at 10,000 t/year. TEMOA's standard pricing checks flagged methanol's absent linear costs and the reverse pipeline's absent fixed charge. The methanol EOS capacity matches production. Both directions report the same pipeline capacity, with one investment and fixed-cost owner. Do not sum the two directional capacities.

These checks establish annual accounting for represented streams. They do not validate the historical methanol cost curve, a full national optimum, hourly operation, or physical water, purge gas and heat balances outside the encoded recipe.

## Phase 9.1.5 — Active Gold recipe

Gold reads `registry/methanol_recipe.csv` once and uses it for both node efficiencies and annual input shares. It checks the three input identities, units and positive finite quantities. A duplicate `METOH_PLANT` definition in `generation_efficiency.csv` is rejected. The Gold fingerprint includes both files. Rebuild Gold to apply this change to an existing scenario.

For a required amount aᵢ per tonne, the annual lower bound on its input share is aᵢ / Σaⱼ. The shares sum to one so all bind. In the fixed numeric units below, Σaⱼ = 1.764. This sum mixes tonnes and MWh and has no physical interpretation. Assign each required input one third of the output using efficiency ηᵢ = 1 / (3aᵢ). At one tonne of output, each route consumes (1/3) / ηᵢ = aᵢ. Gold uses full precision.

| Input | Requirement | Efficiency | Annual input share |
|---|---:|---:|---:|
| CO₂ | 1.397 t | 0.238606538 | 0.791950113 |
| H₂ | 0.192 t | 1.736111111 | 0.108843537 |
| Electricity | 0.175 MWh | 1.904761905 | 0.099206349 |

The [Nyári reference boundary](methanol-boundaries.md) assumes H₂ supplied at 50 bar. Additional compression remains deferred. The change applies only to joint inputs for methanol. Gasoline synthesis still has the historical two-input issue. The full chain therefore draws 1.571625 t CO₂ and 11.384075 MWh per tonne of gasoline-labelled output in the isolated test. Normalizing gasoline in memory as a control doubles both values.

## Phase 9.1.4 — Historical audit

Before reconciliation, one tonne of methanol demand sized the synthesis plant correctly but drew only one third of the intended inputs. The old registry also rounded CO₂ to 1.400 t/t.

### Historical trace from registry to annual activity

1. In `registry/techs.csv`, `METOH_PLANT` is annual. In `registry/commodities.csv`, CO₂, H₂ and methanol use tonnes and electricity uses MWh. There is one H₂ commodity with no pressure or origin field.
2. In `registry/generation_efficiency.csv`, each of the three routes to `ch3oh` uses approximately the reciprocal of its intended requirement. In `src/geocanoe/schema/build.py`, `rebuild_input_splits` separately specifies minimum shares of 0.79230333899, 0.10865874363 and 0.09903791737. These sum to one within rounding and enforce the numeric proportions 1.4 : 0.192 : 0.175.
3. For output contribution yᵢ and efficiency ηᵢ, the [annual split rule](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/limits.py#L536-L559) uses input xᵢ = yᵢ / ηᵢ. The [annual balance](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/commodities.py#L543-L690) sums output contributions. Consequently each route supplies about one third of a tonne when total demand is one tonne.
4. The [annual capacity rule](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/capacity.py#L381-L411) bounds that same sum by capacity times the capacity-to-activity factor. TEMOA defaults this factor to one. The isolated test uses one and minimizes capacity. No extra factor of three belongs in plant size or its investment curve.

## Isolated one-tonne solve

Run `python -m pytest -q -s tests/test_production_audit.py` with Pyomo and HiGHS. The first two columns preserve Phase 9.1.4 results. The final column shows the new direct and coupled solves with the actual Gold builders. Both use the installed TEMOA rules without changing any methanol coefficients in the fixture.

| Quantity | Historical solve | Historical control | Phase 9.1.5 solve |
|---|---:|---:|---:|
| Methanol capacity (t/year) | 1 | 1 | 1 |
| CO₂ input (t) | 0.466667 | 1.400 | 1.397 |
| H₂ input and minimum H₂ capacity for one year (t, t/year) | 0.064 | 0.192 | 0.192 |
| Direct electricity (MWh) | 0.058333 | 0.175 | 0.175 |
| Combined electricity at 51.2 MWh/t H₂ (MWh) | 3.335133 | 10.0054 | 10.0054 |

The understated flows also reduce upstream capacity needs and exposure to power and feed costs. In the full chain, gasoline synthesis has its own two-input issue. Check the two plants separately before interpreting downstream demand, transport or emissions. See the [production audit](production-audit.md) for the historical integrated case.

The one-region solves verify annual accounting. They do not enforce simultaneous hourly operation, distinguish local from imported H₂ or validate a national network solve.
