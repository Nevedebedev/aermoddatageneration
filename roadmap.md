# Regulatory Benzene AERMOD Roadmap

This roadmap starts from the current state: AERMET Stage 1 and Stage 2 are complete, and the final 2022 Houston meteorology files have been generated:

- `aermet_run/houston_2022.sfc`
- `aermet_run/houston_2022.pfl`

The next goal is to move from meteorology readiness to a finished regulatory benzene model output.

---

## Phase 4 - AERMAP

Estimated time: 1-2 hours

Status: complete as of 2026-05-23 22:45 CDT.

AERMAP generates the receptor elevation file that AERMOD requires. For a flat Houston terrain setup, this should be fast.

Steps:

1. Confirm the `aermap` executable responds.
2. Write `aermap.inp` control file pointing to `outputs/receptors_AERMOD.dat`.
3. Set flat terrain with all elevations at 0 m MSL.
4. Run AERMAP.
5. Confirm `aermap.rou` output file is generated and non-zero.
6. Reference the AERMAP receptor output file in the AERMOD `RE` pathway.

Deliverables:

- `aermap_run/aermap_flat.inp`
- `aermap_run/aermap_receptors_flat.rou`
- `aermap_run/aermap_flat.out`
- `aermap_run/flat_hgb_3arcsec_nad83.tif`
- `outputs/receptors_AERMOD_utm15.dat`
- `outputs/receptors_HGB_centroids_utm15.csv`

Result:

- AERMAP 24142 finished successfully.
- Actual receptor count is 3,337.
- Flat terrain elevations and hill heights are all 0.00 m.
- Original `outputs/receptors_AERMOD.dat` is lon/lat mislabeled as `DISCCART`; use UTM Zone 15N receptor outputs downstream.

Immediate unblocker:

Completed. Native AERMAP executable used:

```text
/Users/neevpratap/aermod_build/executables/aermap
```

---

## Phase 5 - Build AERMOD Source Pathway

Estimated time: 2-4 hours

Status: complete for Run 1 point sources as of 2026-05-23 22:50 CDT.

Convert the two point-ready benzene CSV files into AERMOD `SO` pathway records.

Input files:

- `outputs/point_nonegu_benzene_HGB_AERMOD_point_ready.csv`
- `outputs/point_oilgas_benzene_HGB_AERMOD_point_ready.csv`

Steps:

1. Confirm a grams-per-second emissions column exists in both point-ready CSVs.
2. If needed, apply conversion:

   ```text
   grams_per_second = tons_per_year * 907185 / 31536000
   ```

3. Confirm `stkhgt`, `stkdiam`, `stktemp`, and `stkvel` are non-null for all records.
4. Flag any records with missing stack parameters.
5. Assign stable source IDs:
   - Short alphanumeric
   - Maximum 8 characters
   - Unique across both point-ready files
6. Write AERMOD `SO` pathway block:
   - One `LOCATION` line per source
   - One `SRCPARAM` line per source
7. Document this as Run 1: benzene point sources only.

Run 1 source inventory:

- Point nonEGU point-ready: 3,081 rows, 172.991410 tons/year
- Point oil/gas point-ready: 168 rows, 6.198414 tons/year
- Total Run 1 point sources: 3,249 rows

Completed deliverables:

- `build_run1_point_sources.py`
- `aermod_run/run1_point_sources.so`
- `aermod_run/run1_point_source_map.csv`

Important implementation notes:

- Source IDs are `P0000001` through `P0003249`.
- Source coordinates were converted to NAD83 UTM Zone 15N.
- Stack fields were converted from likely FF10 units to AERMOD units:
  - feet to meters
  - Fahrenheit to Kelvin
  - feet per second to meters per second
- AERMOD setup reports 72 non-fatal `SO W320` range warnings for stack velocity/diameter values that need QA review.

Deferred to Run 2:

- Fugitive pending nonEGU: 691 records, 96.068703 tons/year
- Fugitive pending oil/gas: 29 records, 0.535952 tons/year
- Nonpoint benzene
- On-road benzene

Important caution:

Do not force `erptype = 1` fugitive records into stack-style `POINT` sources.

---

## Phase 6 - Write AERMOD.INP and Run 1

Estimated time: 2-3 hours

Status: setup and smoke test complete; full input prepared but full job not launched.

Run 1 is the diagnostic benzene point-source-only AERMOD run.

Required AERMOD pathways:

### CO Pathway

Model options:

```text
MODELOPT CONC
AVERTIME ANNUAL
POLLUTID BENZENE
RUNORNOT RUN
```

For AERMOD 24142, urban treatment is applied with:

```text
URBANOPT 5853575 HOUSTON
URBANSRC ALL
```

### SO Pathway

Use point sources only from Phase 5.

Inputs:

- `outputs/point_nonegu_benzene_HGB_AERMOD_point_ready.csv`
- `outputs/point_oilgas_benzene_HGB_AERMOD_point_ready.csv`

### RE Pathway

Use receptors from:

- `outputs/receptors_AERMOD.dat`
- AERMAP elevation output from Phase 4

Expected receptor count:

- 2,285 receptors

### ME Pathway

Meteorology files:

```text
SURFFILE houston_2022.sfc
PROFFILE houston_2022.pfl
SURFDATA 722440 2022 KHOU
UAIRDATA 72240 2022 LakeCharles
PROFBASE 0.0 METERS
```

### OU Pathway

Create annual-average concentration output.

Steps:

1. Build `AERMOD.INP`.
2. Run AERMOD.
3. Check the error/message file.
4. Confirm annual concentration output is produced.

Deliverables:

- `aermod_run/aermod_run1_point_setup.inp`
- `aermod_run/aermod_run1_point_smoke.inp`
- `aermod_run/aermod_run1_point_full.inp`
- `aermod_run/aermod_run1_point_setup.out`
- `aermod_run/aermod_run1_point_smoke.out`
- `aermod_run/smoke_annual.plt`
- `aermod_run/smoke_annual.post`
- `aermod_run/smoke_summary.sum`

Smoke test result:

- 10 sources
- 20 receptors
- 8,760 hours processed
- 0 fatal errors
- 0 warnings after `SURFDATA` correction
- 710 calm hours
- 249 missing hours, 2.84 percent

Full Run 1 launch command:

```bash
cd /Users/neevpratap/Downloads/emmisionsdata/aermod_run
/Users/neevpratap/aermod_build/executables/aermod aermod_run1_point_full.inp aermod_run1_point_full.out
```

Do not launch casually: the full case is 3,249 sources by 3,337 receptors for 8,760 hours.

---

## Phase 7 - Run 1 QA

Estimated time: 1-2 hours

QA checks:

1. Confirm all 3,249 point sources were read.
2. Confirm all 2,285 receptors produced output.
3. Check for zero-concentration receptors.
4. Confirm receptors near the Houston Ship Channel are not incorrectly zero.
5. Check maximum concentration location.
6. Maximum should occur near the Ship Channel industrial corridor, not in the Gulf of Mexico or northern suburbs.
7. Confirm annual average concentrations are plausible:
   - Single-digit to low tens of micrograms per cubic meter near sources
   - Sub-1 microgram per cubic meter at distant receptors
8. Stop and diagnose before Run 2 if results look spatially or numerically wrong.

Deliverables:

- Run 1 QA notes
- Source count check
- Receptor count check
- Maximum concentration location
- Summary concentration statistics

---

## Phase 8 - Run 2 Source Expansion

Estimated time: 3-5 hours

Run 2 expands from point sources only to fuller benzene sector coverage.

### Fugitive Sources

Records:

- 691 nonEGU `erptype = 1` records
- 29 oil/gas `erptype = 1` records

Steps:

1. Decide `VOLUME` or `AREA` source type.
2. For `VOLUME`, define:
   - Release height
   - Lateral dimension
   - Vertical dimension
3. If facility footprints are unavailable, use default dimensions from EPA guidance.
4. Add fugitive sources to the `SO` pathway.

### Nonpoint Area Sources

Steps:

1. Determine area geometry:
   - Census tract polygons
   - Facility footprints
   - Other defensible spatial allocation
2. Calculate emission rate in grams per second per square meter:

   ```text
   g/s/m2 = annual grams per second / source area in m2
   ```

3. Add to the `SO` pathway as `AREA` sources.

### On-Road Sources

Steps:

1. Obtain roadway link geometry, likely from TIGER roads shapefiles.
2. Model as `RLINE` sources if supported by the selected AERMOD version/options.
3. Define road width.
4. Calculate emission rate per meter.

Note:

On-road is the most complex sector to add and can be deferred if timeline is tight.

Run 2 deliverables:

- Expanded source-pathway generator
- Run 2 `AERMOD.INP`
- Run 2 AERMOD outputs
- Run 2 QA summary

---

## Phase 9 - Post-Processing

Estimated time: 2-3 hours

Write a Python post-processing script to process AERMOD annual outputs.

Steps:

1. Read AERMOD annual output file.
2. Join concentrations back to block group GEOIDs using receptor coordinates.
3. Add county-specific background concentrations:
   - Harris: 0.46 micrograms per cubic meter
   - Galveston: 0.42 micrograms per cubic meter
   - Brazoria: 0.36 micrograms per cubic meter
4. Calculate total concentration:

   ```text
   total concentration = modeled concentration + background concentration
   ```

5. Summarize:
   - Maximum
   - 95th percentile
   - Mean by county
6. Identify top 20 highest-exposure receptors with:
   - Block group ID
   - Coordinates
   - Modeled concentration
   - Background concentration
   - Total concentration
7. Write summary CSV and full receptor output CSV.

Deliverables:

- Full receptor concentration CSV
- County summary CSV
- Top 20 receptor table
- QA maps and hotspot tables

---

## Phase 10 - HAPEM6 Exposure Modeling

Estimated time: 3-4 hours

Steps:

1. Download HAPEM6 from EPA.
2. Prepare HAPEM6 inputs:
   - AERMOD annual concentrations per census tract
   - Census demographics by age group
   - Commuting flow data
3. Run HAPEM6 to generate time-weighted average inhalation exposure per tract.
4. Apply near-road gradient correction for receptors within 200 m of major roads.

Deliverables:

- HAPEM6-ready input tables
- Tract-level inhalation exposure outputs
- Near-road corrected exposure estimates

---

## Phase 11 - Health Risk Characterization

Estimated time: 1-2 hours

Steps:

1. Apply benzene inhalation unit risk:

   ```text
   2.2 to 7.8 x 10^-6 per microgram per cubic meter
   ```

2. Calculate excess lifetime leukemia risk per census tract.
3. Multiply tract risk by population to estimate expected excess cases.
4. Apply life-table model with 10-year cessation lag.
5. Monetize avoided cases using value of statistical life assumptions.
6. Calculate monetized results at:
   - 3 percent discount rate
   - 7 percent discount rate
7. Produce final summary table by county.

Deliverables:

- Tract-level excess lifetime risk table
- Expected excess cases table
- County-level health risk summary
- Monetized benefits table

---

## Estimated Remaining Time

Phases 4-6:

- Half a day if no major blockers.

Phases 7-8:

- One day including debugging.

Phases 9-11:

- One day.

Realistic total:

- 2-3 working days to a complete defensible Run 2 output with post-processing.
- Run 1 point-source-only output is achievable today.

---

## Immediate Next Action

Confirm the `aermap` executable and capture its no-argument output.

Command:

```bash
aermap
```

If AERMAP responds correctly, Phase 4 can begin immediately.
