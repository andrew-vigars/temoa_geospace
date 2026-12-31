# Pipeline fixed O&M decision

Gold charges investment and annual fixed costs on one canonical direction
of each capacity-tied corridor. Efficiency and linear variable costs remain
on both directions so actual transported tonnes incur the variable charge.
All costs use real 2020 CAD. This mapping uses existing TEMOA tables.

## Gold controls

In geocanoe-config, set the following under Gold pipeline costs. The TOML
keys belong to `[pipeline_costs]`.

| Key | Default | Applies to |
|---|---|---|
| `capex_form` | `piecewise-linear` | McCoy and Rubin CO₂, Transition Accelerator H₂, H₂ proxies for gasoline and methanol |
| `capex_segments` | 5 | Investment intervals before stacking |
| `h2_fixed_om_form` | `linear` | H₂ annual fixed costs only |
| `h2_fixed_om_segments` | 3 | H₂ annual cost intervals before stacking |

Both forms accept `linear` or `piecewise-linear`. In sensitivity matrices choose
`linear + piecewise-linear` and enter comma-separated segment counts. Counts include
the interval from zero to the smallest design. Piecewise-linear mode requires at
least two. Each component has its own TEMOA segment decisions. For example,
two H₂ stacks with five investment and three fixed intervals create ten
investment and six fixed segment choices per corridor in this single-period
model. Linear costs add no segment binaries. Linear CAPEX has an explicit
capacity ceiling equal to the largest design times the stack count.

Gold fits proportional costs by least squares through zero. Piecewise-linear CAPEX
samples the Silver observations' power fit at geometrically spaced capacities.
ROW savings affect only CAPEX. Both forms cost zero at zero capacity.

## Shared corridors and TEMOA pricing warnings

For an exchange technology with both directions present, TEMOA's
`regional_exchange_capacity_constraint` equates the capacity variables
for each period, technology and vintage. Gold sorts the two endpoint
identifiers as strings and puts investment and fixed O&M on that orientation.
Flow can use the opposite direction alone and still incur both charges.
A zero-build corridor incurs neither. Variable costs follow each direction.

Pricing check 1b compares fixed-cost coverage against directed efficiency
records. Check 1a can also flag rows where the ordinary investment table
is empty because investment is represented by EOS. Before treating a
warning as expected, verify all of the following for the technology and vintage.

1. The technology has `exchange = 1` and both directed efficiency records.
2. Each unordered pair has one investment owner and one fixed-cost owner.
   Count each segmented curve once, regardless of segment count. Check that
   no component also has a duplicate ordinary charge.
3. Both directions have variable rates. In solved results, paired installed
   capacities agree within tolerance.

Investigate missing pairs, unmatched costs and non-exchange warnings separately.
The [provincial benchmark](benchmarks/pipeline-eos/index.md) distinguishes
installed capacity from reported flow and records the observed counts.

## H₂

The annual design costs include labour, maintenance, insurance, property
taxes and permits. The linear fit through zero gives about 0.10421 CAD per
km per year per tonne/year of installed capacity. The earlier regression
had slope 0.06564 and intercept 42,016 CAD/km/year. Gold previously dropped
that intercept. Non-H₂ technologies retain this earlier slope as an interim
fixed cost proxy. All four use the H₂ linear variable rate.

Piecewise-linear H₂ fixed O&M samples the upper concave envelope of annual design
observations to smooth small slope reversals from equipment sizing.
The first interval starts at zero. This approximation changes the Gold
representation only. The engineering equations and workbook validation
profile remain separate.

## CO₂

McCoy and Rubin Table 2 assigns 3,250 USD 2004 per installed km-year
(5,295.84 CAD 2020). Silver stores this as an annual line cost. Multiplying
that number by capacity or charging every candidate edge would change the
model. Capture compression, injection and intermediate pumping are outside
this dataset. Their energy costs remain unassigned here.

For 100 km, one installed line costs about 529,584 CAD/year even when
idle. Two parallel lines cost about 1,059,168 CAD/year. An unbuilt corridor
costs zero. Reverse flow shares the same pipe. A second cost segment on
the first pipe does not imply a second physical line. The stack limit
specifies how many lines are available to build, not how many were built.

Gold currently uses a capacity-proportional H2 proxy. When the line charge
is enabled, it should replace the CO2 fixed proxy to avoid double counting.

## Before activating the CO₂ line charge

1. Check whether the existing TEMOA formulation can distinguish an unbuilt
   corridor from the first positive investment on the zero-origin segment.
   Selecting a segment alone may also allow zero investment.
2. Count each installed CO₂ line once, including partial use of the last parallel line.
   Establish how bidirectional links and operating vintages share a line.
3. Compare exact annual charges with any proposed approximation over the
   actual capacity range. Do not capitalize O&M without reconciling financing,
   lifetime, discounting and salvage.
4. Test zero build, one line, parallel lines, opposite flow directions and
   ROW variants before switching CO₂ O&M. Compare route choices, installed
   capacity and total system cost against a pinned proxy run.
