# Pipeline effective-distance profile drafts

`morgan_screening_v1.toml` documents a provisional profile. Its executable
existing-engine subset is mirrored in `registry/pipeline_impedance_penalties.yaml`
and can be selected as `morgan_screening_v1` in a Silver build profile.

The active subset applies Morgan's 2.0 high-population construction-cost ratio
as a 1.0 added-distance factor to the existing highest population-density band
(`>1199 persons/km2`). Aboriginal Lands and NHN lakes remain visible but
unweighted. Wetlands, rivers and mountainous terrain remain deferred because
the current engine does not yet produce their required exposure classifications.

The draft retains straight centroid edges and converts NETL-reported construction
cost ratios to equivalent-distance multipliers. References, original table values,
normalization and evidence limitations are recorded in the TOML. This conversion
is a model assumption, not a measured route detour. Offshore is excluded from the
proposed candidate network; inland lake crossings require a separate reference.

## Implementation after the active Silver run

1. Verify the NRCan raster legend and define the high-population density threshold.
   Treat missing density as unresolved rather than silently assigning zero.
2. Add a validated TOML loader while preserving existing YAML profiles. Validate
   source selections, multiplier arithmetic, class mappings, required inputs and draft
   activation gates. Reject unresolved required settings when activating a profile.
3. Build raster-to-edge exposure using windowed reads and measured pixel/segment
   intersection lengths. Do not polygonize the national raster or reuse renewable
   masks. Keep graph distance unchanged and report source/mapping gaps.
4. Partition overlaps along each edge. The proposed first implementation takes
   the maximum terrain/population multiplier on each segment; it does not add
   duplicated wetland, water or population representations. Record that rule as
   a modelling choice and preserve raw exposure for later sensitivity cases.
5. Keep lake, protected-area and Aboriginal Lands exposure visible in audits.
   Their unweighted status must be explicit. A draft run using those omissions
   is a partial sensitivity case, not a complete siting assessment.
6. Implement a land/sea classification that distinguishes inland lakes before
   excluding offshore edges. This is graph filtering, not a finite multiplier.
7. Namespace evidence and edges by build ID and profile ID (and record hashes).
   Update Gold resolution of the profile-specific edge table; reject mismatched
   profile/source provenance. Compare with legacy and no-penalty controls.
8. Validate exact length accounting on synthetic pixel/polygon overlaps, nodata,
   CRS conversion, direction mirroring, inland-water/offshore separation and Gold
   CAPEX scope. Run a small study-area comparison before a national build.

## Additional evidence

- **Slope:** acquire/register a DEM, then derive directional slope. Record version,
  resolution, CRS, horizontal/vertical units, nodata and coverage. The NETL
  mountainous ratio does not supply a slope threshold.
- **Lakes:** find a source defining crossing conditions, pipeline type, width or
  depth dependence, cost scope and comparison baseline. Do not substitute the
  river or offshore factor automatically.
- **Rivers:** inspect NHN watercourse polygons and coverage before choosing a width
  model. Centreline crossings alone have zero intersected length.
- **Corridors:** promote the exploratory existing-NG ROW work through registered
  Bronze/Silver provenance and define usable alignment before assigning benefits.

The remaining components stay inactive until these changes are implemented.

## Implementation contract

The TOML contains editable choices and a compact metadata section. Code should
derive additional factors as `multiplier - 1` and calculate effective distance as
physical graph distance plus the sum of resolved segment penalties. It must
preserve physical distance, mirror undirected results, enforce missing-data checks,
and always write exposure audits and input/profile hashes. Formula strings and
audit switches are unnecessary configuration.

Use `data_files/processed/pipeline_impedance/{build_id}/{profile_id}` for outputs.
Gold cost scope stays in the existing model configuration; CAPEX-only is the
proposed comparison for these construction-cost-derived equivalents. Offshore
exclusion belongs in graph/build configuration and requires distinguishing sea
from inland water. These are implementation requirements, not features currently
enabled by the draft.

River and mountainous multipliers are reference candidates, not active layers.
Population-centre DA density supplies the population classification; built-up
pixels are diagnostic rather than an extra penalty. Prefer NHN feature classes
for water attribution and use raster water to identify coverage gaps. The current
renewable code uses candidate classes 14 (wetland), 17 (built-up) and 18 (water);
verify those meanings against the source legend before use. Do not inherit legacy
population thresholds or land penalties implicitly.
