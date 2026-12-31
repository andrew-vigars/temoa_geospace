# Pipeline model checkpoints

The [30 km provincial benchmark](benchmarks/pipeline-eos/index.md) completed
on 30 December 2026. Keep its inputs fixed when testing individual changes.

| Work | State | Evidence or next step |
|---|---|---|
| 1. Controlled inputs | Complete | One locally generated dataset under `data_files/models/cost_models/transport/prepared/current/` with H₂ and CO₂ subdirectories. Each manifest records prepared_utc, TOML identity, economics and file hashes. |
| 2. Annual fixed costs | Assessed | [Formulation decision](pipeline-fixed-om-decision.md) records the remaining Gold mismatch. |
| 3. H₂ station sizing | Complete | [H₂ model](h2-pipeline-engineering-model.md) and tests cover full and partial 16 MW units. |
| 4. H₂ operating costs and geometry | Complete | Design totals, physical distance, two walls and separate Excel validation. |
| 5. CO₂ boundary | Selected for Silver | [McCoy case B](co2-pipeline-engineering-model.md) covers one 100 km segment at 13.79 to 10.3 MPa. No pump or capture energy added. |
| 6. Silver | Complete | Independent investment curves for each technology and ROW case. Inspect processed costs under transport/pipelines. |
| 7. Gold | Solved and checked | McCoy CO₂ investment, H₂ investment and selectable H₂ fixed costs. CO₂ line O&M remains deferred. |
| 8. Scenario comparison | Benchmark recorded | Compare one stack per technology with the archived 3/2/1/1 case. Keep three segments, storage and demand settings fixed. |
| 9. Economic evidence | Open | Independently verify registry FX provenance and assess regional construction cost transferability. |

## Questions for subsequent scenarios

- Check production and injection costs before interpreting the 100% synthetic
  gasoline share. The scenario required a minimum of 20%.
- Assess truck costs before interpreting the short pipeline links. Roads
  were disabled in the benchmark.
- Test breakpoint spacing, storage allocation and CO₂ operating costs
  separately. The observed route pattern alone cannot identify their effects.
- For historical comparisons, record the impedance scope, penalty profile,
  ROW policy, economics and fixed-cost treatment alongside the curve source.

## Repeat only the relevant stages

On a fresh checkout, prepare the ignored tables before Silver. From the
repository root in the project environment, use **Prepare pipeline CSVs**
in the Silver UI or run the first command below. The second command runs the
three pipeline stages only.

```powershell
python -m geocanoe.costs.pipelines.prepare
python scripts/build_silver.py --stages h2_pipeline_costs h2_pipeline_cost_models co2_pipeline_costs
python -m pytest -q tests/test_h2_engineering.py tests/test_co2_pipeline_engineering.py tests/test_economics.py tests/test_silver_workflow.py
```

Identical inputs preserve preparation times. Increment the affected TOML
model_version for changed data. The CO₂ comparison includes both H₂ profiles,
so update the CO₂ version when those comparison inputs change. Alternate
filenames prepare under reviews/ outside the active dataset. The production
workbooks remain read-only historical inputs. Git tracks assumptions and code. Archive the local manifests with a run when exact preparation timestamps matter.
