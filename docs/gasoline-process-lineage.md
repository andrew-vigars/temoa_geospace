# Phase 10.1.1 — What process does CANOE call gasoline?

**The archived plant is a methanol-to-olefins (MTO) plant coupled to Mobil olefins-to-gasoline-and-distillate (MOGD).** Diesel and kerosene together account for 71.30% of its five hydrocarbon streams. The model label hides a distillate-rich methanol pathway. Neither dedicated methanol-to-gasoline (MtG) nor Fischer–Tropsch (FT) describes this simulation.

## Evidence for the identification

[Avidan (1988), pp. 307–323](https://www.sciencedirect.com/science/article/pii/S0167299109605243) describes the combined Mobil processes. [Ruokonen et al. (2021), *Processes* 9, 1046](https://doi.org/10.3390/pr9061046) use Avidan as the design reference for their Aspen Plus simulation. Their [Table 4, p. 9](https://oulurepo.oulu.fi/server/api/core/bitstreams/99b9960a-edd4-49f2-9334-9ff8f7a4ad9b/content#page=9) distinguishes calculated yields from earlier reference yields. CANOE matches the **calculated mass flows**. For example, the simulation yields about 45% diesel against 57% in the reference column. These are simulated flows for a specific design, not measurements from a Canadian plant or universal yields.

The decisive evidence is the combination of all five outputs, two separately entered hydrogen flows, methanol feed, operating hours and purchased equipment cost. No explicit Ruokonen citation was found in the archived workbook XML. The match identifies the process with high confidence but cannot establish whether an intermediary supplied the numbers.

In [Figures 2–3 and §2.1](https://oulurepo.oulu.fi/server/api/core/bitstreams/99b9960a-edd4-49f2-9334-9ff8f7a4ad9b/content#page=4), methanol supplies olefins, which are combined into longer hydrocarbons. The plant separates and upgrades the fractions, including hydrogenation of distillates. Dedicated MtG targets gasoline as the principal product (paper, pp. 2–3). [FT synthesis](https://www.netl.doe.gov/sites/default/files/netl-file/BMassGasFinal_0.pdf#page=22) builds hydrocarbons from carbon monoxide and hydrogen. Several routes can produce similar boiling ranges. The reaction sequence and exact stream matches identify this one.

## Reconstructing the reference plant

The three archives in `data_files/old_files/` are `Copy of Gasoline_model_Draft_V3.xlsx`, `Copy of Gasoline_model_Draft_V4.xlsx` and `Gasoline_model_simple.xlsx`. All three agree on the following Gasoline sheet formulas and cached reference capacities. D17:D21 convert kg/h to t/h and multiply by 8,000 h/year (paper, Table 3).

| Table 4 output | Stream | kg/h | Share of five streams | Workbook cell | t/year |
|---|---:|---:|---:|---|---:|
| Gasoline | 30 | 224 | 16.86% | D17 | 1,792 |
| Diesel | 53 | 591 | 44.50% | D18 | 4,728 |
| Kerosene | 55 | 356 | 26.80% | D19 | 2,848 |
| Fuel gas | 70 | 98.1 | 7.39% | D20 | 784.8 |
| LPG | 72 | 59.1 | 4.45% | D21 | 472.8 |
| **Total** | | **1,328.2** | **100%** | | **10,625.6** |

I17 uses 3,000 kg/h methanol (stream 1). I18 adds 7.17 and 0.19 kg/h hydrogen (streams 66 and 64). Table 4 also reports water (stream 69, 1,679 kg/h) and two purges (56 and 71, 1.43 and 0.04 kg/h). These three streams sit outside the workbook denominator. Total reported outputs are 3,008.67 kg/h against 3,007.36 kg/h in. The 1.31 kg/h excess (0.044% of inputs) is consistent with reporting precision. Retain the discrepancy until higher precision flows are available.

Gasoline D22 matches the €6.82 million equipment purchase estimate in [Tables 7–8, p. 12](https://oulurepo.oulu.fi/server/api/core/bitstreams/99b9960a-edd4-49f2-9334-9ff8f7a4ad9b/content#page=12). The paper reports €48.4 million fixed capital. V4 D23:D25 apply separate scaling and installation factors. The equipment match alone cannot justify the workbook investment curve.

## Where the accounting changes

| Output basis | kg/h | Methanol t/t | Direct H₂ kg/t | Gasoline share |
|---|---:|---:|---:|---:|
| Five workbook streams | 1,328.2 | 2.25870 | 5.541 | 16.86% |
| Three liquid fuels | 1,171 | 2.56191 | 6.285 | 19.13% |
| Gasoline alone, concurrent products retained | 224 | 13.39286 | 32.857 | 100% |

Each row divides the same gross feeds by a different output. The last row describes plant throughput to obtain one tonne of gasoline alongside 2.638 t diesel and 1.589 t kerosene, plus gas and LPG. It assigns no costs or emissions to individual products.

The three liquid cuts give 9,368 t/year and 39.03% of methanol feed by mass, consistent with the paper's 39% fuel yield on p. 13. In contrast, D11:D16 scale every stream from a gasoline target of 200,000 t/year to 1,185,893 t/year combined. D28 divides annual charges by that combined mass. I17:I18 use the same five-stream basis despite the CO₂ label in J17 and methanol label in E28.

V4 Sheet1 E42 simplifies the ratios to 2.25 and 0.005. Their reciprocals appear in `registry/generation_efficiency.csv` for `GSL_PLANT`, with only `gsl` as output. At fixed reference throughput, labelling all five streams gasoline gives 5.93 times the gasoline cut. The [annual joint-input issue](methanol-temoa-audit.md) separately halves the simplified feed requirements in the isolated solve. Correcting that issue leaves the product definition unchanged.

## Implications for the next review

[Phase 10.1.2](gasoline-literature.md) compares the three routes, their utility boundaries and the treatment of fuel gas and LPG.

- **Retain MTO–MOGD as a distinct comparator.** Compare dedicated MtG and FT using their own feeds, upgrading, yields and plant costs. Replacing this process with FT would change the upstream pathway as well as the product slate.
- **Check fuel quality before assigning demand.** [Table 6 and accompanying discussion, pp. 10–11](https://oulurepo.oulu.fi/server/api/core/bitstreams/99b9960a-edd4-49f2-9334-9ff8f7a4ad9b/content#page=10) flag further gasoline hydrogenation and shortcomings in the simplified kerosene fraction. The reported kerosene mass cannot establish certified aviation fuel output.
- **Reconcile internal energy before defining waste.** H20 leaves utilities incomplete. The paper includes fuel gas combustion in heat integration and considers sales of LPG and excess steam. Check the conflicting credit descriptions in Table 9 and Figure 7 before applying any revenue. A blanket waste flow of 157.2 kg/h would ignore these uses.
- **Resolve the electricity basis.** Table 5 lists 75 kW of electricity and 39 kW of refrigeration, then reports 114 kW total electricity (98 kWh/t fuels). Verify how refrigeration is converted to electrical load before adopting a coefficient. Avoid adding both rows to the reported total.

This provenance review leaves [Gold and TEMOA accounting](production-audit.md), costs and commodity definitions unchanged.
