# Shared cost conversion policy

`registry/economics.toml` defines CAD2020 dollars as the target. Like CANOE's
`conv_curr`, look up CAD per source currency by the original cost dollar year,
then rebase using the Canadian GDP implicit price index:

`cost * exchange[source_year, source_currency] * GDP[2020] / GDP[source_year]`

Monetary scales are converted separately; physical units must be normalized
by the calling adapter. Model vintage and technology projection year do not
select the exchange rate. CAD exchange entries are 1.

## Cost terminology in Gold

Use **linear** and **piecewise-linear** for the form of the total cost function.
With `linear`, a constant unit rate multiplies new capacity for investment,
installed capacity for annual fixed O&M, or actual output for variable O&M.
Here “fixed” means independent of utilization at a given installed capacity.

With `piecewise-linear`, TEMOA interpolates between total costs at successive
capacity or output levels. The slope of each segment is the incremental cost
per unit within that interval. It can differ from the average cost per unit.
See the [methanol example](methanol-gold.md) for the distinction between the
cost source and the selected form.

## Master price year and coverage

The master setting is `target_year` in `registry/economics.toml`. Keep it at 2020 for current model tables. The general converter accepts other covered years. The model-facing `model_conversion` checks that the selected year, currency and scale agree with the CAD2020 column and unit contracts. A different year requires coordinated schema migration and regeneration. The preconverted workbook must also match the target. Changing `last_year` only extends source coverage.

## Bronze acquisition and explicit refresh

The 2000–2025 registry is generated from three pinned full downloads. The acquisition config `config/economics/sources.toml` records the URLs, original payload hashes, source windows and series identifiers. Bronze preserves all source columns before selecting registry observations. There are no interpolated rates or repeated fallback years.

| Source | Selection |
| --- | --- |
| [Bank of Canada historical annual averages](https://www.bankofcanada.ca/rates/exchange/legacy-noon-and-closing-rates/) | 2000–2016, legacy annual group, including the USD noon average |
| [Bank of Canada annual averages](https://www.bankofcanada.ca/rates/exchange/annual-average-exchange-rates/) | 2017–2025, current annual group. The [2017 methodology change](https://www.bankofcanada.ca/2017/03/bank-canada-begins-publishing-new-foreign-exchange/) is a series break. |
| [Statistics Canada 36-10-0223-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3610022301) | 2026-11-05 release, Canada, implicit GDP price index at market prices, 2017=100, vector `v62788999`. The 2020 value remains 104.3. The 2023 and 2024 observations changed to 123.0 and 126.5. The 2025 index is 129.7. |

Rates are CAD per unit of USD, EUR, GBP or AUD. CAD is the identity. Preserve the original precision and select annual observations directly. Each year must occur once across the two windows. Acquisition verifies the raw payload and manifest. Preprocessing rechecks those identities, selects observations and rebuilds the registry and provenance. Normal cost calculations work offline from the committed registry.

```powershell
python -m geocanoe.acquisition.economics
python -m geocanoe.preprocessing.economics
python -m geocanoe.costs.pipelines.prepare
python -m geocanoe.costs.production.prepare
```

To import already downloaded originals with matching filenames and digests, the acquisition command also accepts `--source-dir`. For a future refresh choose a fresh raw directory, update the current Valet query end date, source window and registry coverage together, verify any revised payloads and update pins. Review changes to historical years. Bump controlled cost model versions before replacing prior publications. Refresh the affected Silver exports and verify each bundle. Do not edit single observations in the derived tables.

## Effect of the 2000–2025 refresh

The previous FX snapshot matched CANOE and repeated its 2022 values in 2023 and 2024. These comparisons use the same engineering inputs and original CAD2020 target. Renewable values use 2030 Moderate ATB rows and the existing 30 km resource mix. Gasoline uses the 2050 EIA endpoint in USD2024. The new H₂ production costs had no prior Gold benchmark.

| Cost, CAD2020 | Previous | Refreshed | Change |
| --- | ---: | ---: | ---: |
| H₂ 16-inch greenfield capital per km | 2,217,453 | 2,111,718 | −4.77% |
| H₂ 16-inch fixed O&M per km/year | 64,607 | 61,858 | −4.26% |
| CO₂ case B, 100 km, NPS 16 capital per km | 593,160 | 626,295 | +5.59% |
| CO₂ reference fixed O&M per km/year | 5,296 | 5,592 | +5.59% |
| Solar capital per MW | 1,168,389 | 1,289,376 | +10.35% |
| Wind T1 capital per MW | 1,603,178 | 1,769,186 | +10.35% |
| Wind T2 and T3 capital per MW | 1,676,005 | 1,849,555 | +10.35% |
| Wind T4 capital per MW | 1,850,331 | 2,041,932 | +10.35% |
| Conventional gasoline per tonne | 957.54 | 1,071.54 | +11.90% |

H₂ greenfield investment drops 4.39–4.91% across diameters. CAD2019 compression electricity is unchanged. Wind and solar fixed O&M follow the same percentage as capital. The CO₂ per-line amount remains deferred in Gold. USD2025 had no previous conversion. Both IEA scenarios now use the same multiplier, 1.124060. The comparison isolates the economic refresh and makes no claim about the optimal technology mix.

## H2 workbook exception

The current H2 workbook embeds currency conversion and inflation adjustments.
Its exported normalized costs are already CAD2020 dollars. The source entry
`sources.h2_pipeline_workbook` explicitly records this exception. The importer
validates CAD/2020 and passes values through unchanged, rejecting attempts to
relabel them with another currency/year. Do not apply the original USD year's
conversion again. Embedded factors have not been independently reconciled.
The Python engineering model now retains native 2009 USD pipeline components and
2019 CAD compressor costs. Its default `shared_policy` applies the same converter
as the CO₂ engineering study. The separate `h2_pipeline_workbook.toml` profile
preserves the workbook's FX and index factors for validation.
Prepared CSVs are already CAD2020, so Silver and
Gold do not convert them again. See the [engineering model](h2-pipeline-engineering-model.md).

## Migration scope

Renewable exports use the shared converter and retain its index and policy
provenance in their contract. Use the explicit parameter refresh for a selected renewable bundle after verifying weather inputs.

This does not certify legacy capture, transport, backup-fuel, inherited template
or carbon-price costs. Their source metadata and physical units still require
reconciliation before a framework-wide Gold consistency gate can be enabled.
Do not assume an unlabeled cost is CAD2020. The current unit diagnostics do not
verify economic basis. The H2 pass-through exception is not an independent
verification of workbook conversions.
