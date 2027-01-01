# Provincial pipeline benchmark

The 30 December 2026 solve of `pipe-eos-nt-0001` reached a 3.9180% gap
against a 5% target. Use it to check changes to pipeline representation.
It does not establish real-world modal competitiveness. Road transport
was disabled and CO₂ operating costs still use H₂ proxies.

## Reproduce the inputs

Use the archived [build profile](build.toml) together with the
[scenario overlay](schema.toml). These are exact copies of the run's
`configs/build.toml` and `configs/schema.toml`. The archived build file
retains a historical sample header. Its operative profile is `prov-default`.
The registry default is a projected 25 km grid. This run needs the
**30 km provincial grid** with 6,787 regions. A 25 km scenario cannot
select a 30 km Silver basemap.

1. Use the same controlled engineering inputs and source releases, including
   the GEM snapshot named in the build profile. The source datasets and
   processed geospatial layers are external prerequisites.
2. For a fresh build, first run `python -m geocanoe.costs.pipelines.prepare`.
   Git excludes the generated data and manifests. Regeneration can change
   timestamps and downstream fingerprints even when CSV checksums match.
   In the project environment, use matching Silver outputs or prepare them
   with the archived build profile. Check the local profile before reusing
   its ID. The configuration UI can use a matching local
   `config/build_profiles/prov-default.toml`. Avoid replacing a different
   local profile. The CLI accepts the archived paths directly.
3. Build Gold from the repository root. This step writes a fresh database.

```powershell
python -m geocanoe.schema.build --config docs/benchmarks/pipeline-eos/build.toml --scenario docs/benchmarks/pipeline-eos/schema.toml
```

4. Use the newly generated database in the normal TEMOA run workflow.
   Choose perfect foresight, the EOS extension and Gurobi. The archived
   solver options are `MIPGap = 0.05` and `NodefileStart = 0.5`.
   The log reports Gurobi 12.0.3 with up to 20 threads. The output
   thresholds for capacity and activity were both 0.001.
5. Check the resolved Gold configuration and post-solve diagnostics below.
   A new barcode is expected. An implementation or input change can also
   change the fingerprint. A tolerance-based solve can return a different
   feasible network even with the same inputs.

## Configuration and comparison

| Setting | Completed run |
|---|---|
| Horizon and rates | 2025–2050, 3% global discount and 3% default loan rate |
| Storage | 50% of included annual point-source emissions, quantitative eligibility, equal-weighted P50 limits |
| Gasoline and emissions | 20% minimum synthetic share, no emissions price |
| Transport | Pipelines on, roads and electricity transmission off |
| Investment | Three piecewise-linear intervals per stack including the interval from zero |
| Stacks | CO₂ 3, H₂ 2, gasoline 1, methanol 1 |
| Operating costs | Linear H₂ fixed O&M, H₂ proxy rates for other fuels, linear variable costs |
| Route treatment | Gold `literature_screening_v1`, `eos_capex_only`, `no_row_curve`, `retain` |

The Silver preview profile is `legacy_reference_v1`. Gold selects the
economic weights independently. Keep the two selections distinct when
comparing earlier runs that weighted operating costs as well.

## Reference results

The solver explored 19,548 nodes in 13,473.45 seconds with 328,871 initial
binary variables. The objective was CAD 361,194,381,936.92 in discounted
2020 dollars. The best bound was approximately CAD 347.04 billion.
The 1,831 node balance checks passed, every reported positive EOS edge flow
had capacity, and the discounted cost components reconciled to the objective.
Injection was 139,356,785 t/year. Synthetic supply met all reported gasoline
demand. The [production audit](../../production-audit.md) identifies issues
with absolute feedstock quantities and plant costs. Use this result as a
software benchmark until those issues are resolved.

| Technology | Built corridors | Corridors with reported flow | Largest installed t/year |
|---|---:|---:|---:|
| CO₂ | 875 | 873 | 10,503,210 |
| H₂ | 180 | 180 | 107,959 |
| Gasoline | 18 | 18 | 1,500,387 |
| Methanol | 5 | 5 | 175,205 |

For this single vintage, group `output_built_capacity` by technology and
unordered endpoint pair. Check that reverse capacities agree, then keep one
value. Compare against distinct pairs with positive `output_flow_out`.
The map shows operating links. CO₂ corridors `R4545-R4676` and `R4676-R4802`
each had about 190,799 t/year installed with no reported flow.

At the CO₂ first breakpoint of 190,799.2336 t/year, a tolerance of
±0.01 t/year gives 544 corridors below, 276 at and 55 above the breakpoint.
This concentration warrants sensitivity testing. It does not establish
which assumptions caused the route pattern. All four technologies stayed
within one stack in this solution.

Each pipeline technology had 26,150 directional efficiency regions and
13,075 shared cost owners. See [pricing warnings](../../pipeline-fixed-om-decision.md)
before interpreting missing reverse-direction fixed costs.

## Archive identifiers

- Run directory under `output_files/` was `2026-12-30_194513_gold_prov-default_pipe-eos-nt-0001_49ce81c6_39ed751e`.
- Gold fingerprint `49ce81c6`, original barcode `39ed751e`.
- Build SHA-256 `2303601940a357ad42a3a782cc95862d6900339d1de107cc4ccf5dd405288001`.
- Scenario SHA-256 `592eabbc508589554147d69f0be210a5402c030f00ce989eb949a038fadbe4dc`.
- Original input SQLite SHA-256 `f17770d16b95f842600bc82531225c4ac94cfbcf4adb480980a322ebc2a6eec2`.

The local run archive contains the effective solver configuration, input
and solved databases, `temoa-run.log` and `diagnostics/post_solve_report.json`.
Only the build and scenario snapshots accompany this note.
