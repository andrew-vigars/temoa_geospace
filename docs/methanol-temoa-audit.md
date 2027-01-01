# Phase 9.1.4 — Methanol accounting in TEMOA

**One tonne of methanol demand sizes the synthesis plant correctly but draws only one third of the intended inputs.** The issue is how GeoCANOE encodes a fixed recipe using several output contributions. The [selected Nyári recipe](methanol-boundaries.md) also differs from the current registry by 3 kg CO₂/t due to rounding.

## Trace from registry to annual activity

1. In `registry/techs.csv`, `METOH_PLANT` is annual. In `registry/commodities.csv`, CO₂, H₂ and methanol use tonnes and electricity uses MWh. There is one H₂ commodity with no pressure or origin field.
2. In `registry/generation_efficiency.csv`, each of the three routes to `ch3oh` uses approximately the reciprocal of its intended requirement. In `src/geocanoe/schema/build.py`, `rebuild_input_splits` separately specifies minimum shares of 0.79230333899, 0.10865874363 and 0.09903791737. These sum to one within rounding and enforce the numeric proportions 1.4 : 0.192 : 0.175.
3. For output contribution yᵢ and efficiency ηᵢ, the [annual split rule](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/limits.py#L536-L559) uses input xᵢ = yᵢ / ηᵢ. The [annual balance](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/commodities.py#L543-L690) sums output contributions. Consequently each route supplies about one third of a tonne when total demand is one tonne.
4. The [annual capacity rule](https://github.com/TemoaProject/temoa/blob/a269e352f7996775f38656a50a615fca72a75ea8/temoa/components/capacity.py#L381-L411) bounds that same sum by capacity times the capacity-to-activity factor. TEMOA defaults this factor to one. The isolated test uses one and minimizes capacity. No extra factor of three belongs in plant size or its investment curve.

## Isolated one-tonne solve

Run `python -m pytest -q -s tests/test_production_audit.py` with Pyomo and HiGHS. The direct plant case measures individual inputs. The coupled H₂ and methanol case measures electricity including electrolysis and verifies both plant capacities. The control divides each of the three synthesis efficiencies by three in memory, keeping the actual Gold shares. The final column is the engineering target, calculated separately.

| Quantity | Registry solve | Normalized control | Selected source target |
|---|---:|---:|---:|
| Methanol capacity (t/year) | 1 | 1 | 1 |
| CO₂ input (t) | 0.466667 | 1.400 | 1.397 |
| H₂ input and minimum H₂ capacity for one year (t, t/year) | 0.064 | 0.192 | 0.192 |
| Direct electricity (MWh) | 0.058333 | 0.175 | 0.175 |
| Combined electricity at 51.2 MWh/t H₂ (MWh) | 3.335133 | 10.0054 | 10.0054 |

The understated flows also reduce upstream capacity needs and exposure to power and feed costs. In the full chain, gasoline synthesis has its own two-input issue. Check the two plants separately before interpreting downstream demand, transport or emissions. See the [production audit](production-audit.md) for the historical integrated case.

## Implications for Phase 9.1.5

Generate the efficiencies and annual shares together from one recipe, including the exact 1.397 CO₂ coefficient. A change in electricity units or a common-pressure adjustment also changes the shares. These are numeric ratios of mixed units, not mass fractions. Test one tonne at the source boundary first. Then test delivery cases separately and charge each pressure increase once. If using a distinct conditioning process, keep synthesis at 0.175 MWh/t.

The one-region tests verify annual accounting. They do not enforce simultaneous hourly operation, distinguish local from imported H₂ or validate a national network solve. No pressure adjustment or normalized coefficient is active in production.
