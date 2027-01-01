# Methanol accounting in TEMOA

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
