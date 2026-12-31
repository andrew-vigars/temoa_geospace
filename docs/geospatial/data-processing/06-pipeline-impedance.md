# 6. Pipeline-routing impedance

*Layer: Silver, consumed in Gold. Code: `geocanoe.geospatial.aboriginal_lands`,
`population_impedance`, `nhn_impedance`, `hydrography`, `pipeline_impedance`,
`pipeline_edge_impedance`. Silver stages `H1`, `H2`, `A0`, `P0`, `I1`.
Penalty assumptions: [registry/pipeline_impedance_penalties.yaml](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/registry/pipeline_impedance_penalties.yaml).*

> **Draft status.** Conventions are in [00-conventions.md](../../conventions.md).

## 6.1 Purpose and role in the model

Pipelines in the model do not follow a routed least-cost path. A pipeline uses
the straight line between two neighbouring region centroids (chapter 4). This
chapter adds a **cost-distance multiplier** to each of those edges, so that
building through lakes, Aboriginal Lands or dense population centres is more
expensive than building through open land. The multiplier is applied in Gold to
pipeline costs. The physical graph distance is never altered.

**[cite-method]** Representing routing difficulty as an additive equivalent-distance
penalty on a fixed candidate edge, rather than through least-cost-path analysis over a
cost surface, is a modelling simplification. Candidate references: least-cost
corridor and pipeline-siting literature, and GIS-based cost-surface methods.

## 6.2 Sources

| Layer | Catalogue profile |
|---|---|
| Aboriginal Lands boundaries | [NRCan Aboriginal Lands](../data-sources/nrcan-aboriginal-lands.md) |
| Waterbodies | [NRCan National Hydro Network](../data-sources/nrcan-nhn.md) |
| Population density | [StatCan DA boundaries and population](../data-sources/statcan-da-population.md) |
| Population-centre mask | [StatCan fuel sales and population centres](../data-sources/statcan-fuel-sales-and-population-centres.md) |
| Penalty values | [Impedance penalty profiles](../data-sources/controlled-inputs.md) (controlled input; inherited and unvalidated) |

## 6.3 Configuration

Build profile `[pipeline_impedance]` and `[hydrography]`:

| Parameter | Sample | Meaning |
|---|---|---|
| `pipeline_impedance.enabled` | `true` | Master switch |
| `penalty_registry` | `registry/pipeline_impedance_penalties.yaml` | Penalty assumptions file |
| `penalty_profile` | `literature_screening_v1` | Silver evidence preview profile; both DA coverage scopes are prepared |
| `output_crs` | `EPSG:3347` | Projected CRS for lengths and areas |
| `hydrography.polygons.classes` | `["lake"]` | NHN classes used |
| `hydrography.polygons.minimum_source_area_km2.lake` | `50.0` | Minimum lake area |
| `hydrography.permanency` | unknown, permanent, intermittent | Permanency classes retained |
| `hydrography.lines.enabled` | `false` | Watercourse lines not used |

Scenario level (`registry/scenarios/*.toml`, `[pipeline_costs]`): `impedance_scope`
selects whether the multiplier applies to CAPEX only (default `eos_capex_only`) or to all
kilometre-dependent pipeline cost tables. Gold rejects a non-`none` scope if
`pipeline_impedance.enabled` is false (schema/build.py, around line 750).

`[pipeline_costs].penalty_profile` selects the economic penalty weights in Gold.
The default is `literature_screening_v1`; select `literature_screening_masked_v1`,
`legacy_reference_v1`, `morgan_screening_v1`, or `no_penalties` individually or
together in a sensitivity matrix in `geocanoe-config`. The Silver
pipeline edge impedance stage measures intersections by layer and
population-density band, and publishes those physical distances with source
and geometry identity under `pipeline_impedance/<build-id>/exposures/`.
Profiles sharing the same density thresholds and DA coverage scope reuse that exposure. Gold
applies the chosen weights to the stored distances, and stores the weighted
tables separately under `gold_profiles/`. For older builds, the first Gold
case can prepare a missing Silver exposure table from existing polygons.
To use the full-DA literature profile with a pre-existing masked-only build,
rerun population impedance (P0) and edge impedance (I1); no graph rebuild is needed.
Geographic changes, such as adding wetland
features or changing the hydrography selection, still require appropriate Silver
evidence.

## 6.4 Silver transformation

### Default profile `literature_screening_v1`

The default uses Weißenburger et al.'s HyTROM population bands and water
construction multipliers (2025 preprint, Table A-1 and section 1.2.5;
[published 2026 article](https://doi.org/10.1038/s41560-026-02141-3)).
The source's unitless total multipliers are converted to additional-distance
factors by subtracting one. The masked variant uses identical weights with
population-centre-clipped DA geometry.

| Feature | Total multiplier | Additional factor | Source |
|---|---:|---:|---|
| Density <250 persons/km² | 1.0 | 0.0 | [HyTROM preprint Table A-1](https://arxiv.org/pdf/2505.01124v1) |
| 250 ≤ density <500 | 1.3 | 0.3 | Same table |
| 500 ≤ density <2,000 | 2.0 | 1.0 | Same table |
| 2,000 ≤ density ≤4,000 | 4.0 | 3.0 | Same table |
| Density >4,000 | 99.0 | 98.0 | Same table; soft avoidance proxy |
| Selected NHN waterbody polygons (sample: lakes) | 5.0 | 4.0 | HyTROM Table A-1; [HyTROM+ Table B.1 note 2](https://doi.org/10.1016/j.esr.2026.102146) |
| Aboriginal Lands | 1.0 | 0.0 | No calibrated construction penalty; audit exposure only |

HyTROM's population classification is based on 42.5 km² tiles, using Global
Human Settlement Layer density and expert-adapted thresholds. Applying the
same factors to 2021 Canadian DAs is a spatial-resolution adaptation, not
Canadian engineering calibration. The 99.0 factor can make individual urban
edges very expensive, so compare both DA scopes and inspect urban connectivity.
The 5.0 water factor is a screening proxy for the selected lake footprint;
long or deep lake crossings require project-specific assessment. The default
uses additive CAPEX increments, consistent with HyTROM+ Eq. 11. Physical
distance is retained for fixed and variable OPEX under `eos_capex_only`.

**Deferred source-backed factors:** the NETL CO₂ Transport Cost Model (2023),
[Exhibit 4-4, p. 43](https://www.netl.doe.gov/projects/files/FECMNETLCO2TransportCostModel2023DescriptionandUsersManual_072623.pdf),
reports 6.0 total (5.0 additional) for rivers. HyTROM Table A-1 and HyTROM+
Table B.1 report 4.0 total (3.0 additional) for wetlands outside existing
corridors. Neither is active until spatial preprocessing establishes crossing
widths or polygons, land-cover wetland classification, and overlap handling.
Existing-corridor discounts in HyTROM+ are not added to the separate ROW model.

### Penalty profile `legacy_reference_v1`

| Layer | Method | Value |
|---|---|---|
| Aboriginal Lands | additional-distance factor | 9.0 |
| NHN waterbodies | additional-distance factor | 9.0 |
| Population exposure | population-density band factor | 0.11 / 0.43 / 0.82 for density bands |

Density bands (persons/km²): `<157` → 0.0; `157–703` → 0.11; `703–1199` → 0.43; `>1199` → 0.82.

A factor of 9.0 means one kilometre through the layer adds nine equivalent
kilometres, so ten effective kilometres in total.

All of these values retain their historical `legacy_model_assumption_unvalidated`
status. Wei (2026), *Evaluating Environmental and Economic Trade-offs in
Centralized and Decentralized Hydrogen Production*, MSc thesis, University of
Calgary, pp. 67–68 and Table 2.12, used tenfold water and reserve avoidance in
path finding and derived the population factors from CSA Z662:23 pipe wall
thickness location factors. The legacy model's use of those values as actual
construction cost increments is retained for reproducibility.

### Penalty profile `morgan_screening_v1`

This selectable profile is an explicitly partial implementation of the
Morgan/NETL screening draft. It applies the reported high-population ratio of
2.0 as an added-distance factor of 1.0 to the existing highest population band
(`>1199 persons/km²`). Aboriginal Lands and NHN lakes are retained as auditable
evidence but receive no penalty. Wetlands, rivers and mountainous terrain are
not yet classified by the current Silver engine and therefore do not contribute
to this profile. Its evidence status and manifests identify it as provisional.

### Evidence layers

**Aboriginal Lands** (`normalize_aboriginal_lands`)
1. Require projected `output_crs` so lengths and areas are metric. **[cite-gis]**
2. Keep source features whose legislative jurisdiction fields (`JUR1`–`JUR4`)
   include a study-area jurisdiction. Complete polygons are kept, not clipped to
   the census boundary.
3. Reproject, repair invalid geometries (`make_valid`), explode multipart geometries, keep polygons.
4. Dissolve overlapping polygons into non-overlapping components
   (`dissolve_area_overlaps`) so overlap is not double counted.
5. Write `applied_scalar` (configured value if the penalty is enabled, else 0).

**NHN waterbodies** (`hydrography` then `nhn_impedance`)
1. Hydrography stage selects the configured NHN classes (sample: lakes) and permanency, keeping
   features above the area threshold (sample: 50 km² per lake). Thresholds apply to the complete
   source geometry *before* clipping to the study area.
2. Impedance stage validates source ID and study area, reprojects, repairs geometry, dissolves
   overlaps, and writes `applied_scalar`.

**Population exposure** (`build_population_exposure`)
1. Join 2021 DA polygons to the population table on `DGUID` (one-to-one). Missing rows are an error;
   missing density is set to 0.
2. Publish full DA geometry for `statcan_full_da` in `population_exposure_full_da.gpkg`.
3. Publish the intersection with population-centre polygons for `statcan_population_centres`
   in the historical `population_exposure.gpkg`, dropping cross-province fragments.
4. Classify density into bands (`classify_population_density`) and assign `applied_factor`
   for preview. Gold selects the appropriate scope and reclassifies densities for its profile.
   Both products have independent manifests, summaries and exposure caches.

### Edge aggregation (`pipeline_edge_impedance`)

1. Require all three evidence GeoPackages for the build.
2. Treat each **undirected** pair once. The directed edges `A-B` and `B-A` share one result.
3. For each evidence layer, intersect the straight edge `LineString` with the layer
   (`geopandas.overlay`) and sum intersected length in km. Constant-factor layers are
   dissolved first so overlap within a layer is not double counted. Feature-specific factors
   (population bands) are additive.
4. Compute for each edge:

   ```text
   layer_penalty_km        = layer_intersection_km × layer_factor
   total_penalty_km        = Σ layer_penalty_km
   effective_distance_km   = physical_distance_km + total_penalty_km
   cost_distance_multiplier = effective_distance_km / physical_distance_km
   ```
5. Write `edges/{basemap_stem}_pipeline_impedance_edges.csv` and previews for Silver QA.
   Gold reads the profile-specific table under `gold_profiles/`.

Gold sets the multiplier to 1.0 for every edge when `impedance_scope = "none"`.

## 6.5 Assumptions and limitations

| # | Assumption | Consequence |
|---|---|---|
| 1 | Penalties are additive equivalent distance, summed across active layers. | HyTROM+ Eq. 11 uses the same additive construction-cost form. Overlapping legacy lake/reserve penalties can add 18 km per km. |
| 2 | The edge geometry is the straight centroid-to-centroid line. | Penalties depend on whether that one line crosses a feature, not on the best route through the cell. A nearby feature missed by the line has no effect. The multiplier is sensitive to grid resolution and alignment. **[cite-method]** |
| 3 | Literature multipliers are screening estimates transferred to Canadian geometries. | Results scale directly with these numbers. Run sensitivities using `no_penalties`, legacy, Morgan and masked literature profiles. |
| 4 | Aboriginal Lands are recorded but unweighted in the literature profile; legacy uses a routing heuristic. | The model may select intersecting edges; neither treatment establishes permission or route feasibility. |
| 5 | Only lakes at or above 50 km² are used in the sample. | Smaller lakes, rivers and wetlands have no effect. Watercourse crossings need a separate width/crossing model (stated in the registry). **[cite-data]** |
| 6 | Default density applies to all 2021 DAs; the masked profile applies it only within population centres. | Density uses 2021 counts and areas, with no projection to 2050. The 99× dense-area multiplier warrants connectivity sensitivity. |
| 7 | Intersection lengths are computed in EPSG:3347 planar units. | Small distortion relative to geodesic length. **[cite-gis]** |
| 8 | Invalid geometries are repaired with `make_valid` without logging counts. | Repairs can slightly change area. **[confirm]** whether repair counts are reported. **[cite-gis]** |
| 9 | One multiplier per undirected pair applies to both directions. | Impedance is symmetric. |

## 6.6 Repository text out of date

[registry/pipeline_impedance_sources.yaml](https://github.com/andrew-vigars/temoa_geospace/blob/geo-dev/registry/pipeline_impedance_sources.yaml)
states `status: research_only_not_consumed` and says impedance is "not implemented"
for each source. The code, `model_workflow.md` and the penalties file show that
impedance is implemented and consumed by Gold. **[stale]**

## 6.7 Outputs and consumers

| Product | Path | Consumer |
|---|---|---|
| Evidence polygons | `data_files/processed/pipeline_impedance/{build-id}/evidence/*.gpkg` | Edge aggregation |
| Edge preview | `data_files/processed/pipeline_impedance/{build-id}/edges/{basemap_stem}_pipeline_impedance_edges.csv` | Silver QA |
| Profile-weighted edge multipliers | `data_files/processed/pipeline_impedance/{build-id}/gold_profiles/{graph-stem}/` | Gold (`cost_distance_multiplier`) |

## 6.8 Validation

Required-field and CRS checks in each normalizer, source-identity checks for NHN, one-to-one DA join
validation, unique-edge-ID checks, and a final check that every directed edge has a result.
Audit columns (`*_intersection_km`, `*_penalty_km`) let any edge be recomputed by hand.
