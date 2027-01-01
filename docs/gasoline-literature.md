# Phase 10.1.2 — Synthetic gasoline and distillates

**Keep three candidates.** Dedicated methanol-to-gasoline (MtG) best matches a gasoline-only demand study. The [historical MTO–MOGD plant](gasoline-process-lineage.md) has a diesel-rich slate and preserves the methanol network. Reverse water-gas shift followed by Fischer–Tropsch synthesis (RWGS–FT) offers a separate route to aviation and diesel cuts. The detailed FT case produces naphtha. Its contribution to gasoline demand depends on upgrading and blending.

The cases below are individual designs. They do not establish universal yields, commercial fuel specifications or a least-cost route. This review changes no model inputs.

## What leaves the plant?

The first table keeps the source denominators. Percentages are by mass where computed from flows. The Concawe rows retain the report's stated product percentages. A dash means no separate output reported on that basis.

| Design | Gasoline | Naphtha | Diesel | Kerosene / jet | LPG | Fuel gas |
|---|---:|---:|---:|---:|---:|---:|
| Fixed-bed MtG, including alkylate | 85% | — | — | — | 13.6% | 1.4% |
| Fluid-bed MtG, including alkylate | 88% | — | — | — | 6.4% | 5.6% |
| MtG, Concawe typical ranges | 78–80% | — | — | — | 18–20% | 1–2% |
| MTO–MOGD, five hydrocarbon streams | 16.86% | — | 44.50% | 26.80% | 4.45% | 7.39% |
| RWGS–FT, Argonne liquid products | — | 34.71% | 23.27% | 42.01% | — | Internal |
| FT with hydrocracking, Concawe | 37% | — | 28% | 32% | 3% | — |

**MtG.** [DOE report, Table 5.2-1](https://www.fischer-tropsch.org/DOE/DOE_reports/30076/30076-1/30076-1_sec2.pdf#page=42) gives fixed/fluid hydrocarbon yields of 43.4/43.5% per unit methanol and 56% reaction water for both. The remaining 0.6/0.5% covers carbon oxides, coke, other material and unconverted oxygenates. Count feed water in the 83/17 charge separately. Before alkylation the C5+ shares are only 79.9/60.0%. The downstream step matters. [Concawe/Aramco 4/24, p. 9](https://www.concawe.eu/wp-content/uploads/Rpt_24-4-1.pdf#page=41) gives separate typical ranges and includes hydrotreatment. Do not combine endpoints into a synthetic recipe.

**MTO–MOGD.** [Ruokonen et al. (2021), Tables 4–6](https://oulurepo.oulu.fi/server/api/core/bitstreams/99b9960a-edd4-49f2-9334-9ff8f7a4ad9b/content#page=9) feed 3,000 kg/h methanol and 7.36 kg/h H₂. The three liquid cuts total 1,171 kg/h. Adding 98.1 fuel gas and 59.1 LPG gives the workbook's 1,328.2 kg/h. Water and purges total 1,680.47 kg/h. The reported balance has 1.31 kg/h excess output. Further gasoline hydrogenation and kerosene quality remain open.

**FT.** [Argonne (2022), Fig. 2-2 and Table 2-2](https://publications.anl.gov/anlpubs/2022/05/175009.pdf#page=18) feed 1,580 t/day fresh CO₂ and 255 t/day H₂. Hydroprocessing yields 176 t/day naphtha, 213 jet and 118 diesel. [Tables 2-4, 2-5 and 3-2](https://publications.anl.gov/anlpubs/2022/05/175009.pdf#page=28) account for burning 325.30 t/day mixed tail gas with 266 t/day oxygen, recycling 445 t/day CO₂ and producing 1,400.9 t/day net water after internal use. The tail gas includes non-hydrocarbons. The recycled CO₂ is internal. The [Concawe FT slate, p. 11](https://www.concawe.eu/wp-content/uploads/Rpt_24-4-1.pdf#page=43) illustrates another upgrading design. Its gasoline percentage cannot be substituted for Argonne's naphtha.

## Common mass and electricity comparison

Use **one tonne of the main liquid cuts at the plant gate**, excluding LPG and fuel gas from the denominator while keeping their flows. Charge all inputs to the plant with no coproduct credits. Include naphtha in the FT liquid total. This is a throughput comparison, not a tonne of interchangeable road fuel.

| Design | Main liquids per tonne (kg) | MeOH (t) | CO₂ feed (t) | Total H₂ (kg) | Electricity (MWh) |
|---|---|---:|---:|---:|---:|
| Fixed-bed MtG | 1,000 gasoline | 2.711 | 3.787 | 520.5* | 27.12* |
| Fluid-bed MtG | 1,000 gasoline | 2.612 | 3.649 | 501.6* | 26.14* |
| MTO–MOGD | 191.3 gasoline, 504.7 diesel, 304.0 kerosene | 2.562 | 3.579 | 498.2 | 26.02–26.05 |
| RWGS–FT | 347.1 naphtha, 232.7 diesel, 420.1 jet | — | 3.116 | 503.0 | 26.46 |

\* MtG shows **upstream methanol requirements only**. The yield table does not pair plant utilities and upgrading hydrogen with those splits. The other rows include reported synthesis electricity. Do not rank the incomplete rows against the complete ones.

Calculation using the [Phase 9 feed recipe](methanol-boundaries.md) and 51.2 MWh/t H₂ electrolysis:

- Let m be methanol tonnes per tonne of main liquids. For fixed and fluid MtG use 1/(0.434 × 0.85) and 1/(0.435 × 0.88). For MTO–MOGD use 3,000/1,171.
- CO₂ = 1.397m. H₂ = 0.192m plus direct upgrading H₂ in tonnes. Electricity = 51.2 × total H₂ + 0.175m + plant electricity. For MTO–MOGD add 7.36/1,171 t H₂ and either 75/1,171 or 114/1,171 MWh.
- FT bypasses methanol. Divide external feeds by 507 t/day. Electricity = (255 × 51.2 + 14.9 × 24)/507. This substitutes GeoCANOE electrolysis for Argonne's high-temperature electrolysis. Preserve access to electrolyser oxygen or account separately for its supply when H₂ is imported.
- Exclude capture, transport, unreported pressure adjustments and external heat credits. Electricity alone does not measure total energy efficiency. The studies differ in feed pressure, heat integration and product quality.

For **one tonne of gasoline** the MTO–MOGD plant simultaneously produces 2.638 t diesel, 1.589 t kerosene, 0.438 t gross fuel gas and 0.264 t LPG. Its gross electricity draw is about 136 MWh per tonne of gasoline at that operating point (26.05 × 1,171/224). This is joint production. Assigning that entire burden to gasoline would obscure the other products. Argonne gives no corresponding finished gasoline yield.

## What the utility data support

| Source | Reported or derived quantities | Use in GeoCANOE |
|---|---|---|
| [Arias Gallego et al. (2024), Tables 5, 10–11 and §3.3](https://doi.org/10.1021/acsomega.4c01327) | Per tonne gasoline, Table 11 lists 3 t methanol and 1 kg H₂. Its methanol expenditure implies 714/250 = 2.856 t/t. Table 10 gives 8.57 MWh/year electricity, 1,254.43 MWh/year fired heat plus steam and 3,618.09 MWh/year cooling plus refrigeration. | At 4,916 t/year the electrical row is 1.74 kWh/t. Table 5 instead lists 4,217 t/year annual output. The six utility rows sum to 4,881.09 MWh/year across unlike duties, irreconcilable with the text's 10,197,840 MWh/year. Retain for sensitivity only. |
| [Ruokonen, Table 5](https://oulurepo.oulu.fi/server/api/core/bitstreams/99b9960a-edd4-49f2-9334-9ff8f7a4ad9b/content#page=10) | Electricity 75 kW, refrigeration 39 kW, reported total electricity 114 kW. Gross heating 806 kW and cooling 771 kW. Internal steam and fired heat cover heating in the integrated case. | 64–97 kWh/t liquids from the displayed rates (paper rounds the total to 98). These endpoints test the refrigeration accounting. Avoid adding refrigeration twice or converting thermal duty to power without a performance assumption. |
| [Argonne, Tables 3-1 and 4-1](https://publications.anl.gov/anlpubs/2022/05/175009.pdf#page=33) | 14.9 MW electricity = 0.705 MWh/t liquids. Liquid LHV output 257.7 MW from 353.2 MW H₂ plus 14.9 MW electricity gives 70% efficiency. Counting 79.8 MW steam gives 92%. | Keep the liquid-only numerator. Steam credit needs an identified user. The 70% starts with supplied H₂, before accounting for electrolysis losses. |

**Allocated checks.** [Concawe Table 5](https://www.concawe.eu/wp-content/uploads/Rpt_24-4-1.pdf#page=41) attributes 2.29 t methanol, 1 kg H₂, 0.197 MWh power and 1.298 GJ heat output to one tonne of gasoline. [Table 8](https://www.concawe.eu/wp-content/uploads/Rpt_24-4-1.pdf#page=44) attributes 3.715 t CO₂, 493 kg H₂, 0.528 MWh power and 9.22 GJ net heat output to one tonne of FT diesel including RWGS. Both tables allocate burdens to one product. Appending the full coproduct slate to these coefficients would overstate production.

## IEA 2026 sensitivity

The [Global Hydrogen Review 2026 Assumptions Annex, p. 8](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=8) gives identical physical parameters for 2025 and STEPS 2030.

- **Methanol including distillation** uses 190 kg H₂ and 4 GJ electricity (1.111 MWh) per tonne. Holding electrolysis constant gives 10.8391 MWh/t methanol versus 10.0054 in Gold. MTO–MOGD at 114 kW moves from **26.05 to 28.19 MWh/t liquids**, crossing the 26.46 FT case. Fixed/fluid MtG upstream electricity becomes 29.38/28.32 MWh/t gasoline. This changes only the methanol assumptions.
- **FT** lists 57% LHV efficiency and 0.77 GJ electricity (0.214 MWh) per tonne of liquid fuels. The annex gives no product split, detailed efficiency denominator, CO₂ or H₂ rate for this row. The difference from Argonne's 0.705 MWh/t merits a compression and process boundary check. Do not infer an FT recipe from 57% or combine that efficiency with Argonne's feeds.

## Keep fuel gas and LPG distinct

Retain **gross formation, internal consumption and net availability** for each stream. For a fixed design, only the net remainder can leave the plant. Record zero-credit annual disposition separately for unused fuel gas and LPG pending evidence for outlets. Record disposal or combustion emissions where relevant. No automatic displacement, revenue or storage credit.

| Per tonne of main liquids | Gross fuel gas | LPG | Implication |
|---|---:|---:|---|
| Fixed / fluid MtG | 16.5 / 63.6 kg | 160.0 / 72.7 kg | Check internal firing before assigning exports. |
| MTO–MOGD | 83.8 kg | 50.5 kg | Fuel gas supports heat integration. Resolve the burn fraction. Keep LPG identifiable even at zero price. |
| Argonne FT | 641.6 kg mixed tail gas internally burned | No separate recovery reported | No net tail gas export. An LPG recovery variant would need a revised heat and carbon balance. |

For Phase 10.1.3, prioritize a single consistent MtG stream and utility table, MTO–MOGD refrigeration and fuel gas use, and FT naphtha upgrading and oxygen supply. Keep a distinct kerosene cut until finishing and blending requirements are established. Test annual joint production in unchanged TEMOA only after those boundaries are defined.

## Other supplied evidence

The local [Ince et al. review, §§4.1.2 and 4.2.2](https://doi.org/10.1016/j.fuel.2021.121354) distinguishes FT configurations and operating conditions. DOE/NETL-2025/4893, Appendix C, tracks upstream electrochemical conversion to methanol. Exhibit C-2 reports carbon mass, not total methanol mass. [Poulsen et al.](https://doi.org/10.1016/j.jclepro.2025.145713) cover system LCA including ammonia and LPG shipping comparisons. The [maritime and aviation study](https://doi.org/10.1016/j.eist.2024.100854) discusses adoption and fuel pathways. The [Croatian planning model](https://doi.org/10.1016/j.rser.2022.112781) treats sector coupling and flexibility. These inform scope and end uses but supply no replacement joint recipe here. The accessible transport-fuel paper in the Power to Fuels folder is Ruokonen et al. The second supplied path in the parent folder was absent.
