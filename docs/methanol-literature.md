# Phase 9.1.2 — Methanol production evidence

**Follow-up.** The [Phase 9.1.3 source trace](methanol-boundaries.md) identifies a published flowsheet matching the detailed V4 recipe. It includes distillation, takes H₂ at 50 bar and supplies heating internally. Preserve the three inputs together when reproducing that case.

**Keep the original recipe as a comparison case.** Published H₂ ratios cluster close to theory. Electricity varies much more, and the sources cover different equipment. No source reviewed here closes every stream and utility for the GeoCANOE synthesis plant.

## Comparison per tonne of methanol

The [theoretical balance](methanol-balances.md) uses pure liquid methanol. The studies use their reported methanol output without a purity correction. Only the CO₂ hydrogenation route is compared. A dash means the source does not isolate that quantity. Electricity is in MWh per tonne of methanol.

| Basis | CO₂ (t) | H₂ (t) | H₂ above theory | Direct process electricity | Electricity including H₂ at 51.2 MWh/t H₂ |
|---|---:|---:|---:|---:|---:|
| Ideal reaction | 1.37350 | 0.188742 | 0% | Undetermined | 9.664 for H₂ alone |
| CANOE V4 detailed | 1.397 | 0.192 | 1.73% | 0.175 | 10.0054 |
| CANOE summary and historical registry | 1.400 | 0.192 | 1.73% | 0.175 | 10.0054 |
| Zhang et al. (2025), Table 4 | 1.460 | 0.191 | 1.20% | 0.320 | 10.0992 |
| Mu et al. (2026), Table 2 | — | 0.18940 | 0.35% | — | 9.697 for H₂ alone |
| IEA (2026), p. 8 | — | 0.190 | 0.67% | 1.111 | 10.8391 |

The last column is a GeoCANOE calculation using the [current electrolyser](electrolyser-costs.md). Multiply each source's H₂ ratio by 51.2 and add its direct electricity where available. These calculations add no separate CO₂ supply, transport or external steam. They do not establish identical compression or separation boundaries. The IEA reports H₂ to only two decimal places, so its apparent excess over theory is within rounding precision.

### CANOE workbook and registry

In the archived V4 gasoline workbook, Methanol H14:H16 contains 1.397, 0.192 and 0.175. Sheet1 H42 already prints the same recipe with 1.4 for CO₂. The difference is consistent with rounding to one decimal place, equivalent to **3 kg CO₂/t methanol** or 0.215% of the detailed feed. Treat these as one historical case. The previous registry reciprocals reproduced the summary. [Phase 9.1.5](methanol-temoa-audit.md) uses the detailed V4 values. The [annual output allocation issue](production-audit.md) affects solved consumption independently of rounding.

## What each source supports

### Zhang et al. (2025) — purchased hydrogen and captured CO₂

[A Review of Green Methanol Production](https://doi.org/10.1021/acs.energyfuels.5c03278), Energy & Fuels 39, §4.1 and Tables 4–5, p. 18739 (PDF p. 7), §5.1.3 and Table 11, p. 18743 (PDF p. 11).

The authors summarize a 100,000 t/yr case attributed to Shu et al. (reference 60). Divide 146,000 t CO₂, 19,100 t H₂ and 32 million kWh by annual methanol output. Table 11 confirms the normalized values. The CO₂ input is 6.30% above theory. Table 5 prints a conflicting CO₂ exponent, but the annual cost of USD 43.8 million at USD 300/t supports Table 4. Hydrogen and CO₂ are purchased separately. The electricity line is useful for comparison, although the review gives no compressor or steam breakdown.

Two checks limit how far we can use the inventory.

- **Carbon.** The lifecycle example assumes 80% methanol selectivity and 0.125 t methane per tonne of methanol. That methane alone needs about 0.343 t CO₂ equivalent in carbon. Together with methanol this requires about 1.716 t CO₂, above the reported 1.460 t. At most about 0.032 t methane could form from the excess carbon with no other carbon outlet. Exclude this methane estimate from the physical recipe.
- **Water.** Table 4 implies 60 m³ circulating water and 0.60 m³ demineralized water per tonne. Table 11 lists 0.06 t water input. These cannot be reconciled by water density alone. None measures the 0.562 t reaction water produced in the ideal balance.

### Mu et al. (2026) — integrated renewable plant

[Techno-economic analysis of a green methanol plant integrated with hybrid renewable energy and energy storage technologies](https://doi.org/10.1016/j.cherd.2026.07.068), Chemical Engineering Research and Design 233, §§2.2–2.5, 3 and 5.2, Table 2 (PDF pp. 2–7).

Both storage designs produce 134,080 t H₂ and 707,920 t methanol annually. Assuming all annual H₂ production feeds synthesis, their ratio is **0.18940 t/t**. Using the approximate prose values of 134,000 and 700,000 instead would give 0.19143. Prefer the matched table values.

Section 5.2 reports about 8.81 TWh annual consumption. Dividing by Table 2 output gives **12.44 MWh/t** (12.59 using nominal output). This covers an integrated system with PEM electrolysis, electrically heated solvent regeneration for CO₂ capture and heat pump distillation. The 10.15 and 10.87 TWh in Table 2 are generation. They cannot replace consumption. Subtracting GeoCANOE's assumed electrolysis load would leave about 2.75 MWh/t across several processes and modelling differences. Assigning that remainder to synthesis would risk charging capture twice.

The authors discuss water recycling and oxygen sales. The supplied article refers detailed simulations to supplementary information, which was unavailable for this review. Leave the CO₂ flow, water recovery, heat duties and synthesis electricity unassigned.

### IEA Global Hydrogen Review 2026 — synthesis including distillation

The [Assumptions Annex, p. 8](https://www.iea.org/files/87b916e3-4dc8-422b-be82-f5ffebe543ff/GlobalHydrogenReview2026_AssumptionsAnnex.pdf#page=8) gives the same inputs for 2025 and STEPS 2030. The synthesis row includes distillation. Its **4.00 GJ of electricity per tonne equals 1.111 MWh/t**. It omits a CO₂ feed coefficient and separate thermal duties. The annex excludes electrolysers from synthesis investment. It gives no detailed allocation of feed compression. Treat the electricity as an alternative synthesis assumption and keep the H₂ supply separate.

## Implications for the next review

1. Preserve V4's 0.192 t H₂ as the legacy case. The available data support testing 0.190 t/t. Neither the apparent 1.7% V4 excess nor a study's rounded ratio establishes a purge rate.
2. Keep CO₂ paired with each source's H₂ where reported. Check 1.397 against 1.460 t/t using carbon outlets and fresh feed composition. Neither Mu nor the IEA independently validates a CO₂ coefficient.
3. Compare 0.175, 0.320 and 1.111 MWh/t as distinct cases. Holding V4 H₂ fixed isolates the electricity effect and yields 10.0054, 10.1504 and 10.9415 MWh/t including electrolysis. Investigate feed pressures, recycle, distillation and external heating before choosing a default.
4. The theoretical 1.143 MWh **thermal** release includes 0.711 MWh from condensation. None of these sources establishes how much can meet a specific heat demand. Leave heat, water and oxygen credits unassigned. No TEMOA or registry changes follow from this review.
