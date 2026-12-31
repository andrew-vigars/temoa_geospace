# CO₂ pipeline engineering study

The standalone Bronze study reproduces the Midwest case in McCoy and Rubin (2008)
and tests candidate hydraulic segment lengths. Silver selects case B at 100 km with 13.79 MPa inlet and 10.3 MPa minimum outlet. Gold uses this case for CO₂ investment and retains H₂ operating proxies. All figures describe a single
pipe with no intermediate pump. The cost equations are construction proxies
derived from US natural gas pipelines. Conversion to Canadian dollars does
not establish Canadian construction costs.

![CO₂ pipeline hydraulic and economic sensitivity](co2-pipeline-study.png)

## Reproduce the study

From the repository root with the project environment active, run

```powershell
python -m geocanoe.costs.pipelines.prepare
python -m geocanoe.costs.pipelines.co2.plot_study
python -m pytest -q tests/test_co2_pipeline_engineering.py tests/test_h2_engineering.py tests/test_economics.py
```

The assumptions in `data_files/models/cost_models/transport/co2_pipeline.toml`
and calculations in `src/geocanoe/costs/pipelines/co2/engineering.py`
follow the [H₂ workflow](h2-pipeline-engineering-model.md). The
study runner `geocanoe.costs.pipelines.co2.study` accepts
`--config PATH` for separately versioned experiments. Keep the reproduction
case and flat terrain fixed when comparing with the paper. No Excel file or
external data download is required. The manifest records its UTC preparation time,
model version and input hashes. See [preparation](pipeline-model-work.md).

On a fresh checkout, run the preparation command above before Silver. Git excludes
the generated tables and manifests. The prepared study under `data_files/models/cost_models/transport/prepared/current/co2/` includes the following files.

| File | Interpretation |
|---|---|
| `manifest.json` | Input hashes, output checksums, economic provenance and Table 2 case |
| `greenfield_components.csv` | 588 pressure-limited observations, total native USD and converted CAD/km |
| `greenfield_capacity_costs.csv` | Capacity, capital cost and fixed annual O&M by experiment |
| `no_row_capex_*.csv` | Identical hydraulics and O&M with ROW cost removed |
| `designs.csv` | 168 requested flows, selected sizes, outlet pressures, levelized costs and reference length errors |
| `figure3.csv` | 13 commercial size transitions against approximate visual readings |
| `power_fits.csv` | Diagnostic log-log regressions over all sizes for each of 42 experiments |
| `comparison_cad2020_per_km.csv` | H₂ and CO₂ capital cost decomposition at 250 km |

Keep each pressure and length combination separate. Concatenated observations
are a sensitivity dataset, not one capacity-cost curve.

## Engineering boundary and checks

McCoy and Rubin, *An engineering-economic model of pipeline transport of CO₂
with application to carbon capture and storage*, IJGGC 2 (2008), pp. 219–229,
Eqs. 2–7 and Tables 1–3, is the primary source. NETL's 2023 CO₂ Transport
Cost Model manual, Eq. 3-12 and Exhibit 3-3, independently gives the base-10
cost equation and coefficients.

- Dry pure CO₂ at 12 °C. Use Eq. 3 mean absolute pressure, Peng–Robinson
  compressibility and density, and [Chung et al. (1988)](https://doi.org/10.1021/ie00076a024)
  viscosity using the nonpolar dense-fluid terms. SI units internally.
  The study restricts temperatures to 0–30 °C and minimum pressures to
  at least 8.6 MPa. These are calculation limits, not a mixture phase check.
- Solve Eq. 2 with Fanning friction from Eq. 4 and Reynolds number from Eq. 5.
  Size forward from kg/s or invert for capacity, using 365 days/year.
  Select the smallest adequate internal diameter and solve again for outlet
  pressure after rounding. Hold the minimum delivery pressure fixed for
  inverse sizing. All study cases have zero elevation change.
- Eq. 6 gives wall thickness as maximum operating pressure times OD divided
  by twice yield strength, joint factor and design factor. Use 15.3 MPa,
  X70 at 483 MPa, 1.0 and 0.72 respectively. Subtract two walls from OD.
  The paper mentions eleven sizes without listing all of them. This study
  uses 14 even NPS labels from 4 to 30 including the sizes visible in Fig. 3.
  Actual OD differs from NPS below 14. No wall schedule rounding is added.
- For each construction component use 10^intercept × length_km^b × NPS^c.
  Sum before dividing by physical kilometres. The no-ROW case removes
  only land costs. No H₂ indirect uplift is added to the published regressions.
- O&M is 3,250 USD (2004) per installed km per year, independent of throughput.
  The 15% recovery factor and 100% utilization appear only in levelized
  comparisons. No inlet compression, pumping, injection, variable energy,
  geographic penalties or financing charge is added to investment observations.

### Paper reproduction

At 5 Mt/year, 100 km and 13.79 to 10.3 MPa, required ID is 0.38138 m
(published 0.38 m). NPS 16 gives 0.38852 m (published about 0.39 m),
10.628 MPa delivery and 5.248 Mt/year limiting flow. The levelized denominator
is the requested 5 Mt/year. Total investment is USD 36.402 million in 2004
prices or CAD 59.316 million in 2020 prices.

| USD 2004 per tonne | Calculated | Table 3 |
|---|---:|---:|
| Material | 0.20215 | 0.20 |
| Labour | 0.54450 | 0.54 |
| ROW | 0.10242 | 0.10 |
| Miscellaneous | 0.24299 | 0.24 |
| O&M | 0.06500 | 0.07 |
| Total before component rounding | 1.15705 | 1.16 |

The regional differences calculated from Table 1 also reproduce the five
Table 3 totals relative to the Midwest to the nearest cent. Figure 3 uses
13.8 MPa inlet. Across 1, 2, 5 and 10 Mt/year, the largest difference from
a visually read transition is 1.24 km (test tolerance 2 km). These checks
do not imply exact parity with the authors' unpublished spreadsheet.

## Distance sensitivity

Case B holds 13.79 and 10.3 MPa fixed. The first three result columns are
for 5 Mt/year. Maximum flow is for NPS 30. The final columns pool pressures
and flows to test using each row's reference length for every segment.

| km | NPS | CAD/km | CAD/t | Max Mt/year | Mean absolute error | Worst absolute error |
|---:|---:|---:|---:|---:|---:|---:|
| 25 | 12 | 557,654 | 0.445 | 53.99 | 6.4% | 20.7% |
| 30 | 12 | 541,784 | 0.519 | 49.27 | 6.4% | 26.1% |
| 50 | 14 | 579,612 | 0.922 | 38.12 | 6.1% | 19.8% |
| 100 | 16 | 593,160 | 1.885 | 26.89 | 5.3% | 19.4% |
| 150 | 18 | 626,498 | 2.978 | 21.92 | 5.8% | 24.7% |
| 250 | 20 | 645,019 | 5.102 | 16.93 | 5.7% | 19.1% |
| 500 | 22 | 642,140 | 10.162 | 11.91 | 8.3% | 26.1% |

The signed error is 100 × (reference CAD/km divided by actual CAD/km − 1)
at the same flow and pressure pair, using discrete sizing. Means weight
each feasible pair equally, including the reference itself. There are 167
comparisons per candidate except 500 km with 161. Case A at 500 km and
10 Mt/year exceeds NPS 30 (8.24 Mt/year maximum). Missing costs indicate
infeasibility and are excluded. These are experimental weights, not expected
network expenditures.

For context, the local `provinces_basemap_30km_centroid_graph_edges.csv`
snapshot contains 26,150 directed distances averaging 30.34 km (29.01–30.93 km).
This motivates the 30 km sensitivity only. Pressure does not reset at every
graph node. A chain of ten links without pumps needs a pressure budget for
the entire chain.

## Pressure sensitivity

At 100 km and 5 Mt/year, several pressure pairs select the same pipe.
Inlet pressure affects upstream compression, which is outside this study.

| Case | Inlet / minimum MPa | NPS | CAD/km | NPS 30 Mt/year |
|---|---|---:|---:|---:|
| A | 12 / 10.3 | 20 | 739,657 | 18.65 |
| B | 13.79 / 10.3 | 16 | 593,160 | 26.89 |
| C | 15 / 10.3 | 16 | 593,160 | 31.29 |
| D | 13.79 / 9 | 16 | 593,160 | 31.31 |
| E | 15 / 9 | 16 | 593,160 | 35.11 |
| F | 15 / 12 | 18 | 665,992 | 25.15 |

The power fit CAD/km = a × (Mt/year)^b gives b = 0.383–0.392 over
42 cases. Maximum absolute error at the discrete capacity limits is 4.52%
or less. This does not measure rounding cost between diameters. The largest
hydraulic velocity in the grid is 5.78 m/s. No additional velocity constraint
has been imposed, so the high-flow limits need screening before model use.

## Comparison with H₂ and real 2020 CAD

Both technologies use the repository's [economic policy](economics.md) (`registry/economics.toml`)
for the harmonized comparison. Apply the source-year CAD exchange rate once
and multiply by the Canadian GDP implicit price index ratio.

| Source | Shared conversion to CAD 2020 | H₂ workbook mode |
|---|---:|---:|
| CO₂ USD 2004 | 1.232662 × 104.3 / 78.9 = 1.629489 | No 2004 basis |
| H₂ USD 2009 pipe | 1.431439 | 1.581921 |
| H₂ CAD 2019 compressor | 1.010659 | 1.016457 |

The active H₂ profile uses the shared policy. The comparison evaluates the current
production profile and the separate Excel validation profile. Differences
include both engineering assumptions and currency conversions.
The registry flags market FX provenance as unverified. The shared conversion
is internally consistent with the controlled sources, not independent FX validation.

At 250 km with size label 16, CO₂ uses NPS 16 (388.5 mm ID) and H₂ uses
406.4 mm ID. H₂ uses 7 to 2.8 MPa. Capacities are 3.298 Mt CO₂/year
and 0.305 Mt H₂/year. The comparison illustrates cost structure, not equal
service or a commodity conversion factor.

| Real CAD/km | CO₂ shared | H₂ shared | H₂ validation workbook |
|---|---:|---:|---:|
| Material | 100,278 | 192,491 | 210,256 |
| Construction labour | 250,781 | 697,887 | 763,665 |
| ROW | 58,185 | 210,282 | 231,660 |
| Miscellaneous | 108,183 | 405,964 | 444,516 |
| Installed | 517,427 | 1,506,624 | 1,650,097 |
| Additional indirect | 0 | 602,650 | 660,039 |
| Compression | Excluded | 108,178 | 100,558 |
| Total in scope | 517,427 | 2,217,453 | 2,410,694 |

H₂ applies a 1.1 multiplier to material, labour and miscellaneous costs
and adds 40% indirect capital. CO₂ miscellaneous already includes engineering,
contingencies and overhead. Across common size labels 8–30 at 250 km,
log-log installed cost slopes against each commodity's capacity are 0.399 for
CO₂ and 0.354 for H₂ (0.386 with H₂ indirect and compressor capital).
H₂'s capacity-dependent O&M and compression energy cannot represent the
flat CO₂ O&M of CAD 5,296/km/year without a separate modelling decision.

## Silver baseline and remaining Gold decision

The `co2_pipeline_costs` stage verifies the prepared observations and selects
the 14 diameters for the configured case. Separate power fits and five-segment
investment templates use tonnes/year and real 2020 CAD/km. Greenfield outputs
are under `data_files/processed/costs/transport/pipelines/co2_pipeline/` and
the alternative under `variants/no_row_capex/`. The annual O&M table retains
the per-line basis. See the [Gold decision](pipeline-fixed-om-decision.md).

Carry forward 100 km as the paper benchmark and 250 km as the H₂ comparison.
The mean error advantage of 100 km is small, while switching from 100 to
250 km cuts case B maximum capacity by 37%. Assess the distribution of actual
source-to-storage runs, compression at capture, required injection pressure
and pump spacing before fixing a capacity bound or applying parallel stacks.
Retain separate distance classes if the single-curve errors materially change
routes or investment choices.
