# Phase 9.1.1 — Theoretical methanol mass and energy balances

Producing **1 t of pure liquid methanol** from CO₂ and H₂ ideally consumes **1.37350 t CO₂ and 0.18874 t H₂** and generates **0.56224 t water**. With both products returned to liquid at 25 °C, the reaction releases **4.114 GJ/t**. The balance alone cannot determine a plant electricity requirement or a usable heat credit.

## Synthesis boundary

Count fresh, pure gaseous feeds and separate pure products at 298.15 K and standard pressure (1 bar). Assume steady state, complete overall conversion to methanol, no purge, no side products and no accumulation. Internal recycle cancels across this boundary. A reactor can have low conversion per pass even when the plant achieves high overall conversion.

**CO₂(g) + 3 H₂(g) → CH₃OH(l) + H₂O(l)**

Each side contains one carbon atom, six hydrogen atoms and two oxygen atoms. For every mole of methanol, four hydrogen atoms enter the methanol and two enter water. Counting only hydrogen in the fuel would omit one third of the H₂ requirement.

### Mass balance per tonne

Divide 1,000 kg by 32.04186 kg/kmol to obtain 31.20917 kmol of methanol. Multiply by each stoichiometric coefficient and molar mass. For exact closure before rounding, use common atomic masses of 12.0107 for C, 1.00794 for H and 15.9994 for O in kg/kmol of atoms. The resulting molecular masses agree with the rounded NIST values linked below.

| Stream | Molar mass (kg/kmol) | Amount (kmol) | Input (kg) | Output (kg) |
|---|---:|---:|---:|---:|
| CO₂ | 44.00950 | 31.20917 | 1,373.500 | — |
| H₂ | 2.01588 | 93.62752 | 188.742 | — |
| CH₃OH | 32.04186 | 31.20917 | — | 1,000.000 |
| H₂O | 18.01528 | 31.20917 | — | 562.242 |
| **Total** | | | **1,562.242** | **1,562.242** |

The carbon enters the fuel. This balance establishes CO₂ incorporation at the plant gate and makes no claim about permanent storage or lifecycle emissions.

## Energy balance

The following standard molar enthalpies of formation are in kJ/mol. The links identify the NIST Chemistry WebBook records and the selected entries where several values are listed.

| Substance | Gas | Liquid | Basis |
|---|---:|---:|---|
| [CO₂](https://webbook.nist.gov/cgi/cbook.cgi?ID=C124389&Mask=1) | −393.51 | — | CODATA |
| [H₂](https://webbook.nist.gov/cgi/cbook.cgi?ID=C1333740&Mask=1) | 0 | — | Element in its reference state |
| CH₃OH | [−201.49](https://webbook.nist.gov/cgi/cbook.cgi?ID=C67561&Mask=1) | [−239.5](https://webbook.nist.gov/cgi/cbook.cgi?ID=C67561&Mask=2) | NIST values derived from Rossini (1932) and Chao and Rossini (1965) combustion measurements, respectively |
| H₂O | [−241.826](https://webbook.nist.gov/cgi/cbook.cgi?ID=C7732185&Mask=1) | [−285.830](https://webbook.nist.gov/cgi/cbook.cgi?ID=C7732185&Mask=2) | CODATA |

Subtract the reactant enthalpies from the product enthalpies. At constant pressure with no shaft work the negative sign indicates heat leaving the system. Divide kJ/mol by 32.04186 to obtain GJ/t, then divide by 3.6 for MWh of heat per tonne.

| Reference step at 25 °C | ΔH° (kJ/mol CH₃OH) | Heat released (GJ/t) | Heat released (MWh thermal/t) |
|---|---:|---:|---:|
| Form gaseous CH₃OH and H₂O | −201.49 − 241.826 + 393.51 = −49.806 | 1.554 | 0.432 |
| Condense both products | −38.010 − 44.004 = −82.014 | 2.560 | 0.711 |
| **Overall to liquid products** | **−239.5 − 285.830 + 393.51 = −131.82** | **4.114** | **1.143** |

The first two rows sum to the third. These are reference states for Hess's law. Actual reactor duty depends on temperature, pressure and composition. Much of the total is condensation heat, whose usefulness depends on the temperature required by the receiving process. A plant may still need steam for distillation and electricity for compression, recycle and pumps. Do not subtract thermal MWh from electrical MWh.

### Independent check using combustion

Heating value measures the heat released by complete combustion of a fuel when the products return to the reference temperature. The convention specifies what happens to the water formed during combustion.

- **Higher heating value (HHV)** includes the heat recovered by condensing that water to liquid.
- **Lower heating value (LHV)** excludes that heat because the water leaves as vapour.

For liquid methanol at 25 °C the difference is 2.747 GJ/t of fuel. Both values describe the same fuel. Compare efficiencies using the same convention for both fuels. Neither value measures electricity consumed by the synthesis plant.

On a higher heating value (HHV) basis, combustion produces liquid water. The three moles of H₂ supply 3 × 285.830 = 857.490 kJ. Methanol combustion releases 393.51 + 2 × 285.830 − 239.5 = 725.670 kJ/mol, consistent with the [measured 725.7 kJ/mol](https://webbook.nist.gov/cgi/cbook.cgi?ID=C67561&Mask=2). The difference reproduces the synthesis heat.

**26.762 GJ of H₂ = 22.648 GJ of methanol + 4.114 GJ of heat** per tonne of methanol.

On a lower heating value (LHV) basis, combustion produces water vapour. The corresponding values are 22.642 GJ of H₂ and 19.901 GJ of liquid methanol. The 2.741 GJ difference corresponds to leaving the one mole of synthesis water as vapour. The fuel energy retained is 84.6% HHV or 87.9% LHV. Both ratios exclude electrolysis and all other utilities.

## Extending the boundary to electrolysis

Adding 3 H₂O(l) → 3 H₂(g) + 1.5 O₂(g) cancels the intermediate H₂ and one mole of water in the net equation.

**CO₂(g) + 2 H₂O(l) → CH₃OH(l) + 1.5 O₂(g)**

Ideal electrolysis consumes 1.68673 t water and produces 1.49798 t oxygen per tonne of methanol. Net chemical water consumption is 1.12448 t after accounting for synthesis water. Actual freshwater withdrawal depends on recovery, treatment and cooling. No oxygen or water credit is assumed.

The combined standard enthalpy change is **+725.67 kJ/mol**, or **+6.291 MWh/t**. This is the net enthalpy increase across both steps. Minimum reversible electrical work would require a Gibbs energy calculation and a specified heat exchange boundary.

## Comparison with GeoCANOE

The [Phase 8 audit](production-audit.md) traces the detailed V4 Methanol H14:H16 recipe and rounded summary to the registry. The figures below describe intended requirements per tonne of methanol, before TEMOA allocates output across inputs.

| Quantity | Ideal synthesis | V4 detailed | Registry recipe |
|---|---:|---:|---:|
| CO₂ (t) | 1.37350 | 1.397 | 1.400 |
| H₂ (t) | 0.18874 | 0.192 | 0.192 |
| Direct electricity (MWh) | Undetermined | 0.175 | 0.175 |
| Upstream electricity at 51.2 MWh/t H₂ (MWh) | 9.664 | 9.8304 | 9.8304 |

V4 feeds exceed stoichiometry by 1.71% for CO₂ and 1.73% for H₂. The detailed inputs exceed the combined ideal methanol and water outputs by **26.76 kg/t**. Closing the actual balance requires measured or reported outlet streams. This residual alone cannot identify purge, byproducts, feed purity or rounding. Rounding CO₂ to 1.400 raises its excess to 1.93%.

The [existing electrolyser](electrolyser-costs.md) uses 51.2 MWh/t H₂. Applying that engineering assumption to ideal H₂ demand gives 9.664 MWh/t methanol upstream. Applying it to the intended registry recipe and adding synthesis electricity gives **0.192 × 51.2 + 0.175 = 10.0054 MWh/t** before CO₂ supply, transport and other external utilities. Neither estimate is a thermodynamic minimum. Keep electrolysis electricity on H₂ production to avoid charging it twice.

The current annual split encoding consumes about one third of the intended recipe in the isolated [accounting test](production-audit.md). That discrepancy is separate from the roughly 1.7% engineering allowance. This reference calculation changes no coefficients.

### Questions for Phase 9.1.2

See the [literature comparison](methanol-literature.md) for findings and unresolved boundaries.

1. Do studies report fresh feeds per tonne of pure methanol, including purge composition and water output, or total circulating reactor flows?
2. What feed pressures, compression stages, separation duties and auxiliary loads are included in the 0.175 MWh/t comparison?
3. What heat is recovered internally, at what temperature, and how much external heating or cooling remains?
4. Are water reuse, oxygen export and CO₂ conditioning already included in another process boundary?
