

# Houston Ship Channel Benzene Dispersion Modeling
## Regulatory Baseline Characterization and Validation Against Community Sensor Observations
### Full Reproducibility Report — May 2026

---

## 1. Project Objective

This report documents the complete implementation of a regulatory-grade benzene dispersion model for the Houston Ship Channel (HSC) region, its validation against independent community sensor observations, and an inverse modeling framework to characterize emissions underreporting in the National Emissions Inventory. The work serves two purposes: first, to produce a fully characterized regulatory baseline using the EPA-mandated AERMOD modeling chain; second, to quantify the structural limitations of that baseline in preparation for a physics-informed neural network surrogate with real-time sensor assimilation.

The study domain covers Harris County (FIPS 48201), Galveston County (FIPS 48167), and Brazoria County (FIPS 48039). The pollutant modeled is benzene only, HAP code 71432. The validation period is calendar year 2021 using EDF community sensor observations at 11 coordinate-resolved sites across the Houston Ship Channel corridor.

---

## 2. Regulatory Framework

The modeling chain follows EPA's official risk assessment methodology as documented in the 2009 Benefits and Costs of the Clean Air Act study and implemented by TCEQ for Houston area assessments. The chain consists of five stages: emissions inventory processing via the 2022 National Emissions Inventory platform, meteorological preprocessing via AERMET, dispersion modeling via AERMOD, exposure modeling via HAPEM6, and health risk characterization using the benzene inhalation unit risk factor from the Pliofilm worker cohort study.

This report covers stages one through three in full. HAPEM6 and risk characterization are deferred to subsequent work.

The regulatory methodology is known to be flawed in specific documented ways. Facility self-reported emissions in the NEI have been measured at 7 to 28 times lower than actual fenceline concentrations at HSC refineries (EIP 2020). AERMOD sets concentration to zero during calm wind hours, which produces a systematic downward bias during stagnant air conditions that correlate with high-exposure events. Annual averaging obscures short-term emission spikes. These limitations are not corrected in this work — they are quantified and used to motivate the subsequent PINN surrogate.

---

## 3. Software and Computing Environment

Operating system: macOS, Apple Silicon (arm64), 18 GB RAM.

AERMOD version 24142, compiled from Fortran source using gfortran 15.2.0 on Apple Silicon. Source downloaded from EPA SCRAM. Compiled with flags: -O2 -ffixed-line-length-none -ffree-line-length-none -frecord-marker=4. Both AERMOD and AERMET compiled as native arm64 binaries. Executables placed at ~/aermod_build/executables/ and added to PATH via ~/.zshrc.

AERMET version 24142, compiled identically. Versions confirmed matched via header output.

AERMAP: used for flat terrain receptor elevation file generation. All elevations set to zero meters MSL.

Python 3 with packages: pandas, geopandas, pyarrow, shapely, pyproj, scipy. pyarrow used exclusively for all parquet operations. fastparquet not used.

---

## 4. Emissions Inventory

### 4.1 Data Source

All emissions data downloaded from EPA's public FTP server at gaftp.epa.gov/Air/emismod/2022/v2/. The 2022 National Emissions Inventory v2 platform was used as the emissions basis for both the 2021 and 2022 model years. A separate 2021 NEI extraction was performed for the 2021 AERMOD run.

### 4.2 Files Downloaded

From the point inventory archive (2022he_point_inventory_25sep2025.zip):
- ptnonipm/nonegu_norail_2022_POINT_20250812_14aug2025_nf_v1.csv — non-EGU industrial point sources, approximately 3.2 GB uncompressed
- pt_oilgas/oilgas_2022_POINT_20250812_14aug2025_v0.csv — oil and gas point sources, approximately 1.3 GB
- ptnonipm_hr/ — 12 monthly hourly temporal allocation files, nonegu-cems series only
- ptnonipm_hr/nonegu_norail_2022_POINT_forhourly_CEMs_2022cems_14aug2025_v0.csv

Additional inventory files:
- 2022he_nonpoint_inventory_25sep2025.zip — area sources including tank farms and fugitive leaks
- 2022he_onroad_SMOKE-MOVES_inventory_19jun2025.zip — on-road traffic benzene
- speciation_ge_dat_2022he_24sep2025.zip — chemical speciation profiles
- temporal_ge_dat_2022he_24sep2025.zip — temporal allocation profiles
- Surrogate_specifications_2022v2_platform_US_Can_Mex.xlsx — spatial surrogate specifications

### 4.3 Filtering Protocol

All NEI CSV files read with dtype=str to prevent FIPS leading-zero corruption. Comment lines starting with # skipped using comment='#' parameter. Column names detected dynamically using partial string matching — never hardcoded. FIPS codes zero-padded to 5 digits before filtering. Benzene filtered as string comparison on '71432' — never as integer.

Filtered to three target counties: 48201, 48167, 48039. Saved as parquet files using pyarrow engine.

### 4.4 Processed Emissions Outputs

Point nonEGU: 3,081 stack sources, stored in point_nonegu_benzene_HGB.parquet
Point oil and gas: 168 stack sources, stored in point_oilgas_benzene_HGB.parquet
Nonpoint area sources: stored in nonpoint_benzene_HGB.parquet
On-road sources: stored in onroad_benzene_HGB.parquet

### 4.5 Run Configurations

Run 1 — point sources only, 2022 emissions:
- 3,249 total sources (3,081 nonEGU + 168 oil and gas)
- 174.807 tons/year total benzene
- 5.154 g/s total emission rate
- Source type: POINT only

Run 2 — all sectors, 2021 screening:
- 2,742 POINT sources, 174.807 tons/year
- 699 VOLUME sources (fugitive emissions modeled as volume sources — screening geometry, not final regulatory geometry)
- 6 AREA sources (nonpoint and on-road modeled as county-level area proxies — screening geometry only)
- 3,447 total sources
- 519.687 tons/year total benzene

Important caveat on Run 2 geometry: fugitive records used erptype=1 classification and were modeled as VOLUME sources with default dimensions. Nonpoint and on-road sources were allocated to county-level AREA polygons, not tract-level polygons or roadway links. This is a screening approximation that inflates predicted concentrations away from actual source locations. It is explicitly documented as a limitation throughout this report.

### 4.6 Emission Rate Unit Conversion

NEI annual values in US short tons/year converted to AERMOD input in g/s using:
g_per_s = tons_per_year * 907185 / 31536000

### 4.7 Stack Parameter QA

All POINT sources checked for null values in stkhgt, stkdiam, stktemp, stkvel before AERMOD input generation. Sources with null stack parameters flagged and excluded from AERMOD runs. AERMOD rejects sources with zero or null stack parameters and can produce unrealistic plume behavior if these fields are not validated.

---

## 5. Receptor Grid

### 5.1 Source

Census TIGER/Line 2022 block group shapefiles for Harris, Galveston, and Brazoria counties downloaded from census.gov. Files: tl_2022_48201_bg.zip, tl_2022_48167_bg.zip, tl_2022_48039_bg.zip.

### 5.2 Processing

Shapefiles loaded using geopandas. Reprojected to UTM Zone 15N (EPSG:32615) before centroid computation — never computed in geographic coordinates (degrees) as this introduces positional error in coastal domains. After centroid computation, reprojected back to WGS84 (EPSG:4326) for lat/lon output.

### 5.3 QA Results

Total receptors: 3,337 census block group centroids
Latitude range: 28.5 to 30.5 degrees N — confirmed
Longitude range: -96.5 to -94.0 degrees W — confirmed
Duplicate block group IDs: zero (receptor file uses block_group_id column, not GEOID)
Null coordinates: zero
Gulf of Mexico check: not independently verified from receptor CSV — county column not present in receptor file; visual inspection of coordinate ranges is the available check

AERMOD receptor file format: DISCCART with UTM easting and northing coordinates. A labeling error in an early version of the receptor file (lon/lat labeled as DISCCART without UTM conversion) was caught during AERMAP processing and corrected. Final receptor file uses confirmed UTM Zone 15N coordinates.

---

## 6. Meteorological Preprocessing

### 6.1 Station Configuration — Primary (KHOU)

Surface station: William P. Hobby Airport
USAF: 722440, WBAN: 12918, ICAO: KHOU
Location: 29.646N, 95.282W, elevation 14 meters
Data source: NCEI ISD fixed-width format, downloaded from https://www.ncei.noaa.gov/pub/data/noaa/2021/722440-12918-2021.gz
Coverage: full year 2021. AERMET Stage 1 processed 8,752 surface observations (confirmed from Stage 1 report). An earlier processing step counted 8,758 rows after hourly deduplication of the raw CSV — this discrepancy reflects the difference between raw observation count and AERMET-accepted records after internal QA.

Upper-air station: Lake Charles, Louisiana
WMO: 72240, USAF: 722400
Location: 30.13N, 93.22W, elevation 9 meters
Data source: IGRA2 format, extracted from full station archive at NCEI
Coverage for 2021: 765 of 771 parsed 2021 soundings written; 6 skipped for missing surface level. All 12 months covered, no month below 50 soundings.

### 6.2 Station Configuration — Secondary (KGLS)

Surface station: Galveston Island Airport
USAF: 722420, WBAN: 12923 (note: the original implementation prompt specified WBAN 12935, which returned HTTP 404; the actual 2021 ISD file confirmed at NCEI is 722420-12923-2021.gz; AERMET surface file header confirms SF_ID: 722420)
Location: 29.265N, 94.860W, elevation 5 meters
Data source: NCEI ISD fixed-width format
Coverage: full year 2021

KGLS was added as a second surface station to capture sea breeze onset and coastal boundary layer characteristics not represented by the inland KHOU station. The sea breeze circulation is a dominant feature of Ship Channel dispersion on many days. KGLS sits at the coast 50 miles southeast of the Ship Channel and sees sea breeze onset before KHOU.

AERMET does not natively blend two surface stations. Two separate AERMET runs were executed — one with KHOU as primary and one with KGLS as primary — using identical Lake Charles upper-air data for both. Validation was run separately for each met configuration and for an unweighted 50/50 ensemble average.

### 6.3 KHOU Data Format Issues and Conversions

The NOAA Climate Data Online web interface exports ISD data in CSV format. AERMET requires fixed-width ISD format. Two format paths were attempted:

Path A — CSV to CD144/HUSWO conversion: A Python conversion script was written (convert_khou.py) that parsed the NOAA CSV and wrote CD144 fixed-width output. This was initially attempted but failed because AERMET 24142 rejected HUSWO format for post-1995 data. CD144 and HUSWO surface formats have hard date cutoffs at 19951231 in the AERMET 24142 source code (mod_surface.f90 lines 2142-2150).

Path B — Native ISHD format: The correct NCEI ISD fixed-width file was downloaded directly from the NCEI pub/data/noaa/ archive. This file is the authoritative format AERMET's ISHD reader expects. Used for all subsequent processing.

### 6.4 Lake Charles RAOB Format Issues and Conversions

The Lake Charles RAOB data was downloaded in IGRA2 format from NCEI. AERMET's upper-air reader supports FSL format and IGRA format natively (confirmed from mod_upperair.f90 source code). However the downloaded file used a compact 9-field IGRA2 layout where flag characters (A-Z) were fused directly to adjacent numeric values with no whitespace — for example 101300B-9999 — causing string-split parsers to fail silently.

A fixed-width column position parser was written (convert_raob_v2.py) using the exact IGRA2 column specification:
- Cols 1-2: LVLTYP (two digits)
- Cols 3-8: ETIME
- Cols 9-15: PRESS (Pa) with flag at col 16
- Cols 17-21: GPH (m) with flag at col 22
- Cols 23-27: TEMP (tenths C) with flag at col 28
- Cols 29-33: RH
- Cols 34-38: DPDP (tenths C)
- Cols 39-43: WDIR (degrees)
- Cols 44-49: WSPD (tenths m/s)

Soundings without a surface level (lvltyp2 == 1) were skipped. Output written in FSL format. Sounding terminator lines (999) were removed after confirming AERMET 24142 uses the next 254 header as the sounding delimiter. The NLEVS field on FSL line type 2 was set to total data lines plus 4.

### 6.5 AERMET Control File Syntax — Version 24142

AERMET 24142 uses a different pathway syntax from earlier versions. All pathway names and keyword formats were verified directly from the Fortran source code (mod_main1.f90) before writing control files. The following syntax changes from older documentation apply:

Pathway names: JOB, SURFACE, UPPERAIR, ONSITE, METPREP — not SURFACE_DATA or UPPER_AIR_DATA
XDATES: requires 4-digit years (2021/01/01) — not 2-digit (21/01/01)
LOCATION: format is station_id lat_with_hemisphere lon_with_hemisphere gmt_offset elevation — coordinates require N/S/E/W suffix, not decimal degrees alone
DATA keyword: takes both filename and format on same line
ONSITE DATA NONE: invalid — omit the ONSITE block entirely if no onsite data

Six earlier control file attempts failed before these syntax rules were confirmed from source. The correct control file was written only after reading mod_main1.f90 directly.

### 6.6 AERMET Stage 1 Results

KHOU 2021: zero E0x errors. W54 warning (KHOU not in internal ASOS list) — cosmetic, does not affect processing. 8,752 surface observations processed (AERMET Stage 1 report figure). Wind direction missing (999) for 177 hours. Wind speed missing for 9 hours. Calm winds flagged: 710 hours. Variable winds flagged: 182 hours.

Lake Charles 2021: 765 soundings extracted, 0 duplicates, 0 skipped after format fix. 109 no-sounding days interpolated by AERMET.

### 6.7 AERMET Stage 2 Results

Stage 2 configuration:
- REFLEVEL SUBNWS: NWS anemometer height used as wind reference level
- WIND_DIR RANDOM: random direction assigned to 182 variable-wind hours
- NWS_HGT WIND 10.0: standard 10-meter anemometer height
- SITE_CHAR: z0=0.6m, albedo=0.18, Bowen ratio=1.5 — fixed urban Houston regulatory values
- FREQ_SECT ANNUAL 1 with SECTOR 1 0 360: single annual sector for all-direction uniform surface characteristics

Output files confirmed non-zero:
- houston_2021.sfc — 1.5 MB
- houston_2021.pfl — 565 KB
- houston_kgls_2021.sfc and .pfl — generated equivalently for KGLS configuration

Zero bad surface records and zero bad profile records confirmed in Stage 2 report.

Note on SURFDATA station ID: Stage 2 used USAF 722440 for KHOU (matching the SFC file header SF_ID), not WBAN 12918. The W41 advisory from Stage 1 suggested considering WBAN for Stage 2, but the actual AERMOD controls use USAF 722440 to match the generated surface file header. KGLS Stage 2 used USAF 722420.

---

## 7. AERMAP

AERMAP was run with flat terrain option. All source and receptor elevations set to zero meters MSL. Houston is a coastal city with essentially level terrain — this is the correct regulatory configuration. AERMAP is required even for flat terrain because AERMOD reads the receptor elevation file it generates. Skipping AERMAP causes AERMOD to error on the RE pathway.

Receptor file input: UTM Zone 15N coordinates for all 3,337 block group centroids.
Output: aermap_receptors_flat.rou — 3,337 receptors processed, all elevations 0.00 m, all hill heights 0.00 m.

---

## 8. AERMOD Configuration

### 8.1 Control File Settings

Pollutant: BENZENE (inert, no chemical transformation)
Model options: The actual control file syntax used is MODELOPT CONC with a separate URBANOPT keyword specifying the Houston urban population (5,853,575). These are not combined as CONC URBAN on a single line — that is a conceptual shorthand, not the literal control file syntax.
Averaging period: ANNUAL (8,760 hourly runs aggregated)
Terrain: flat, all elevations zero meters MSL
Flagpole height: 1.5 meters (breathing height)
Source groups: SRCGROUP ALL — single group covering all sources. Per-facility source groups were not defined. This means source-specific contribution analysis is not possible from existing run outputs. Future runs should define per-facility SRCGROUP entries for the top 20 benzene emitters to enable source apportionment.

### 8.2 ME Pathway

KHOU runs:
- SURFFILE: houston_2021.sfc
- PROFFILE: houston_2021.pfl
- SURFDATA: 722440 2021 KHOU (USAF number, matching SFC file header)
- UAIRDATA: 72240 2021 LakeCharles

KGLS runs:
- SURFFILE: houston_kgls_2021.sfc
- PROFFILE: houston_kgls_2021.pfl
- SURFDATA: 722420 2021 KGLS (USAF number, matching SFC file header)
- UAIRDATA: 72240 2021 LakeCharles

### 8.3 Smoke Tests

Both Run 1 and Run 2 passed smoke tests before full validation:
- 10 sources, 20 receptors, full year met
- Zero fatal errors
- Zero warnings after SURFDATA correction
- 8,760 hours processed
- Output rows confirmed written

### 8.4 Validation Run Design

Rather than running a full gridded annual AERMOD job and post-processing, AERMOD was run in sensor-receptor validation mode. The EDF sensor locations (11 sites) were used as the receptor set. AERMOD computed hourly concentrations at exactly those 11 locations for all 8,760 hours of 2021. This is both faster and directly answers the validation question.

Hourly POSTFILE output was written and parsed for all comparison metrics.

---

## 9. Validation Data — EDF Community Sensors

### 9.1 Sensor Network

11 EDF sensor sites with confirmed coordinate resolution across the Houston Ship Channel corridor. Sites include: Channelview Drive Water Tower, Galena Park, HRM-3 Haden Road, Deer Park 2, Lynchburg Ferry, HRM-7 West Baytown, Houston Milby Park, and four additional sites.

Sensor observations originally in ppb. Converted to micrograms per cubic meter using:
ug_per_m3 = ppb * 78.11 / 24.45

(78.11 = molecular weight of benzene in g/mol; 24.45 = molar volume of ideal gas at 25 degrees C and 1 atm in L/mol)

### 9.2 Comparison Table Construction

For each sensor observation, nearest AERMOD receptor identified by Euclidean distance in UTM coordinates using scipy.spatial.cKDTree. Sensor-receptor pairs where distance exceeds 5,000 meters were flagged. Modeled and observed data joined by sensor ID and timestamp using inner join — only hours where both AERMOD and EDF had usable data included.

Total comparison rows before calm filtering: 77,878
Missing sensor readings: 18,316 rows
Missing sensor coordinates: 8,760 rows (one sensor with no coordinates excluded)
Missing met hours: 166 rows

### 9.3 Calm Hour Definition

Calm hours identified from the AERMET surface file, not from AERMOD output. Hours where AERMET reference wind speed was less than or equal to zero classified as calm. Calm classification performed separately for KHOU and KGLS configurations because calm-hour occurrence depends on the surface station. AERMOD sets concentration to zero for all calm hours in both configurations.

Calm hours in 2021 KHOU run: 786 unique hours
Calm rows in comparison table: 6,394 (786 hours times 11 sensors minus missing observations)

### 9.4 Fractional Bias Sign Convention

Two different FB sign conventions appear in the scripts used across this project. The validation scripts (validate_aermod_2021_sensors.py and compare_khou_kgls_ensemble_2021.py) compute FB as 2*(obs - pred)/(obs + pred), so underprediction produces positive FB. The LOOCV script (loocv_emission_correction.py) computes FB as 2*(pred - obs)/(pred + obs), so underprediction produces negative FB. All FB values in this report are labeled with their sign convention. The two conventions produce identical absolute magnitudes but opposite signs for the same data. This inconsistency exists in the codebase and is flagged here for any reader comparing numbers across output files.

---

## 10. AERMOD Validation Results

### 10.1 Baseline Results — All Hours

All metrics computed over 77,878 sensor-hour comparison rows. Mean observed benzene: 1.429 micrograms per cubic meter. FB reported here uses the validation script convention: positive FB indicates underprediction.

Run 1 (point sources, KHOU met): mean predicted 0.050, FB +1.866, NMSE 728.18, FAC2 0.023, Pearson r 0.124, RMSE 7.190, peak capture rate 0.162

Run 2 (all sectors, KHOU met): mean predicted 0.104, FB +1.729, NMSE 346.21, FAC2 0.078, Pearson r 0.105, RMSE 7.176, peak capture rate 0.143

### 10.2 Baseline Results — Calm Hours Removed

71,484 sensor-hour rows. Mean observed benzene: 1.303 micrograms per cubic meter. FB convention: positive = underprediction.

Run 2 KHOU: mean predicted 0.113, FB +1.680, FAC2 0.085, Pearson r 0.161, Spearman rho 0.371, RMSE 5.533, NMB -0.913, peak capture 0.001

Note on peak capture definition: the KGLS ensemble comparison used a fixed threshold of observed greater than 5 micrograms per cubic meter and predicted greater than 2.5 micrograms per cubic meter. Earlier validation scripts used per-site 95th percentile thresholds. These definitions are not equivalent. Peak capture figures should not be compared across scripts without verifying which definition was used.

### 10.3 Met Station Sensitivity — KGLS vs KHOU

All hours, FB convention: positive = underprediction.

Run 2 KHOU: FB +1.729, FAC2 0.078, Pearson r 0.105, Spearman rho 0.229, RMSE 7.176
Run 2 KGLS: FB +1.796, FAC2 0.039, Pearson r 0.093, Spearman rho 0.324, RMSE 7.186
Run 2 ensemble (unweighted 50/50): FB +1.762, FAC2 0.058, Pearson r 0.120, Spearman rho 0.357, RMSE 7.180

Non-calm hours:

Run 2 KHOU: FB +1.680, FAC2 0.085, Pearson r 0.161, Spearman rho 0.371, RMSE 5.533
Run 2 KGLS: FB +1.778, FAC2 0.041, Pearson r 0.135, Spearman rho 0.393, RMSE 5.525
Run 2 ensemble: FB +1.738, FAC2 0.060, Pearson r 0.160, Spearman rho 0.389, RMSE 5.512

Key finding: KGLS improves Spearman rank correlation substantially (0.229 to 0.324 all hours) because it captures sea breeze timing better than inland KHOU. However FAC2 degrades under KGLS alone because marine boundary layer parameters produce different plume rise behavior than the actual Ship Channel environment. The ensemble achieves the best Pearson r (0.120) and best all-hour Spearman (0.357) without the FAC2 penalty. All correlations remain far below the r = 0.5 target.

### 10.4 Calm Hour Analysis

Calm hours: 786 unique hours in 2021 KHOU run
Calm sensor rows included: 6,394
AERMOD prediction during calm hours: zero for all rows in both configurations
Observed mean during calm hours: 2.837 micrograms per cubic meter
Observed p95 during calm hours: 8.976 micrograms per cubic meter
Fraction of total annual observed benzene exposure occurring during calm hours: 16.3 percent

This is a critical regulatory limitation finding. AERMOD structurally misses 16.3 percent of observed annual benzene exposure by zeroing calm-hour concentrations. Observed benzene during calm hours (mean 2.837) exceeds observed benzene during non-calm hours (mean 1.303) — meaning calm hours are above-average exposure events, not below-average. The regulatory model inverts the exposure ranking during stagnant air conditions.

### 10.5 Site-Level Correlation

Best-performing sites by Pearson r (Run 2 KHOU): Houston Milby Park r=0.22, Deer Park 2 r=0.22, Galena Park r=0.23. These sites are further from the Ship Channel industrial corridor and more influenced by transported regional background, which AERMOD handles better than near-field releases.

Worst-performing site: Channelview Drive Water Tower, r approximately 0.01 for both Run 1 and Run 2. Channelview is directly adjacent to the Ship Channel industrial corridor — high episodic emission events, building downwash effects, and fugitive releases that are absent from the NEI. AERMOD has no predictive signal there.

### 10.6 Met Year Mismatch Test

A hypothesis was tested that poor temporal correlation might be partially explained by using mismatched meteorological year data for 2021 sensor observations. The 2021 AERMET was explicitly rerun and validation repeated. All metrics were identical to six decimal places — FB 1.728516, FAC2 0.078097, Pearson r 0.104818, RMSE 7.175633, calm hours 786. The AERMOD controls were already correctly pointing to 2021 meteorology before the rerun. The met year mismatch hypothesis is rejected. Poor temporal correlation is structural, not artifactual.

---

## 11. LOOCV Emissions Correction Framework

### 11.1 Purpose

The LOOCV framework addresses the defensibility question: is AERMOD's poor performance due to bad implementation or known structural limitations? It also quantifies the NEI emissions underreporting factor for this domain using sensor data as the constraint, without data leakage.

### 11.2 SRCGROUP Status

Both Run 1 and Run 2 control files used SRCGROUP ALL only. No per-facility source groups were defined. Therefore per-facility emission correction (linear inverse problem with source-receptor transfer matrix) was not attempted. Only global scalar and spatially-interpolated IDW scalar corrections were implemented. This is explicitly documented as a limitation — future runs with per-facility SRCGROUP definitions would enable source-specific inversion.

### 11.3 Correction Factor Computation

FB convention in this section: the LOOCV script uses 2*(pred - obs)/(pred + obs), so negative FB indicates underprediction. This is opposite to the validation script convention used in Section 10. Values from the LOOCV output files carry this sign.

For each sensor-hour pair where both observed and predicted concentrations were non-zero and non-null, the log ratio log(C_obs / C_model) was computed. Outlier ratios greater than 1000 or less than 0.001 were excluded. Remaining log ratios were aggregated to monthly geometric means per sensor, producing a 12-month by 11-sensor correction surface. The global geometric mean correction factor was computed as the exponential of the mean of all non-calm non-null log ratios.

Global correction factors:
- Run 1 (point sources only): alpha = 29.511
- Run 2 (all sectors): alpha = 10.156

Run 2 alpha of 10.2 falls within the 7 to 28 times range documented in the EIP 2020 literature for HSC refineries. Run 1 alpha of 29.5 is slightly above that range, consistent with point sources alone being a more incomplete representation of actual benzene releases than the full sector inventory. The difference between the two alphas — Run 1 at 29.5 and Run 2 at 10.2 — shows that adding fugitive, nonpoint, and on-road sectors in Run 2 closes a substantial portion of the magnitude gap. However this comparison conflates sector coverage with geometry changes (county-level area proxies were added in Run 2), so the alpha difference should not be interpreted as a precise quantification of the non-stack source contribution to the emissions gap.

### 11.4 LOOCV Protocol

For each of the 11 EDF sensor sites, held out one at a time:
1. Remove held-out sensor from training set entirely
2. Using remaining 10 sensors, compute global geometric mean alpha from monthly log ratios
3. Using remaining 10 sensors and their UTM coordinates, compute IDW-interpolated alpha at held-out location using inverse distance weighting with power parameter p=2
4. Apply each alpha to AERMOD prediction at held-out sensor
5. Compute all validation metrics at held-out sensor for baseline, global corrected, and IDW corrected
6. Repeat for all 11 sensors

Sensors outside the convex hull of training sensors were flagged as extrapolation cases for IDW correction.

### 11.5 LOOCV Results — Non-Calm Hours

Metric comparison across all six configurations (non-calm hours only, 71,484 rows, mean observed 1.303 micrograms per cubic meter). FB values here use the LOOCV script convention: negative FB indicates underprediction.

Baseline Run 1: mean pred 0.054, FB -1.841, FAC2 0.025, Pearson r 0.184, RMSE 5.553, NMB -0.958, peak capture 0.000

Corrected global Run 1: mean pred 1.616, FB +0.214, FAC2 0.305, Pearson r 0.185, RMSE 5.677, NMB +0.240, peak capture 0.576

Corrected IDW Run 1: mean pred 1.509, FB +0.146, FAC2 0.307, Pearson r 0.181, RMSE 5.614, NMB +0.158, peak capture 0.549

Baseline Run 2: mean pred 0.113, FB -1.680, FAC2 0.085, Pearson r 0.161, RMSE 5.533, NMB -0.913, peak capture 0.001

Corrected global Run 2: mean pred 1.151, FB -0.124, FAC2 0.381, Pearson r 0.161, RMSE 5.416, NMB -0.117, peak capture 0.398

Corrected IDW Run 2: mean pred 1.155, FB -0.121, FAC2 0.378, Pearson r 0.155, RMSE 5.430, NMB -0.114, peak capture 0.387

### 11.6 Key Finding — Two Independent Failure Modes

The scalar correction fixes magnitude bias almost perfectly. FB goes from -1.84 to +0.21 for Run 1 and from -1.68 to -0.12 for Run 2 (LOOCV convention). NMB goes from -0.96 to +0.24 and -0.91 to -0.12. Peak capture goes from essentially zero to 0.40 to 0.58.

Pearson r does not change at all after correction. Run 1: 0.184 before, 0.185 after. Run 2: 0.161 before, 0.161 after. Multiplying all predictions by a constant cannot change correlation because it does not change rank order or temporal pattern. RMSE barely changes because hourly errors remain large even after fixing the mean.

This demonstrates two independent failure modes. First, emissions magnitude: NEI underreports by 10 to 30 times. This is correctable via scalar inversion. Second, temporal placement: AERMOD cannot predict which specific hours have elevated benzene at which sensors. This is not correctable by any scalar transformation applied to steady-state Gaussian outputs.

---

## 12. CEMS Hourly Profile Investigation

An attempt was made to replace EPA generic temporal allocation profiles with CEMS-derived hourly emission profiles for the top 10 Ship Channel benzene emitters. Generic profiles assume average industrial operating schedules and cannot capture episodic emission events that dominate Ship Channel benzene exposure.

Top 10 emitters were identified from the point-ready benzene inventory. Texas 2021 CAMPD/MATS hourly data was downloaded via a Zenodo mirror (record 15053107, mats-hourly-2021-tx.csv) after EPA's bulk API endpoint returned AccessDenied. This dataset contains 13 Texas power-sector facilities only — electric generating units. No defensible facility match to refinery, terminal, or petrochemical emitters was found.

Decision: HOUREMIS files were not generated and CEMS profile configurations were not run. Fabricating a facility crosswalk between power-sector CEMS and refinery benzene emitters would not be defensible.

The correct data source for refinery hourly emission event data is TCEQ STEERS (State of Texas Environmental Electronic Reporting System), which contains quarterly emissions reports and upset/maintenance/startup event notifications. TCEQ STEERS access was not pursued in this work but is recommended for future improvement of temporal emission profiles.

---

## 13. Summary of Confirmed Findings

**Finding 1 — NEI underreporting quantified.** AERMOD with NEI point source emissions underpredicts observed benzene by a factor of approximately 29.5 times. Adding all screening sectors reduces this to approximately 10.2 times. Run 2 alpha falls within the 7 to 28 times range documented in EIP 2020 for HSC refineries; Run 1 alpha is slightly above that range. LOOCV validation confirms these correction factors are spatially coherent and predictive — IDW-interpolated corrections at held-out sensors improve FAC2 from 0.025 to 0.307 (Run 1) and 0.085 to 0.378 (Run 2).

**Finding 2 — Calm hour structural failure.** 16.3 percent of observed annual benzene exposure occurs during 786 calm hours that AERMOD zeros entirely. Observed mean benzene during calm hours (2.837 micrograms per cubic meter) exceeds observed mean during non-calm hours (1.303 micrograms per cubic meter). Calm hours are above-average exposure events. The regulatory model inverts the exposure ranking during the conditions most relevant to community health.

**Finding 3 — Temporal correlation failure is structural.** Pearson r = 0.10 to 0.12 against EDF sensors. This does not improve after scalar emissions correction (r unchanged to three decimal places). It does not improve after explicitly confirming correct meteorological year alignment (metrics identical to six decimal places). It improves modestly with KGLS coastal met ensemble (Spearman rho increases from 0.229 to 0.357) but Pearson r improvement is minimal (0.105 to 0.120). The temporal prediction failure is structural, attributable to the steady-state Gaussian assumption and its use of one average wind vector per hour with no mechanism for sub-hourly plume dynamics or episodic release events.

**Finding 4 — Magnitude and timing are independent problems.** Scalar correction resolves Finding 1 almost completely (NMB from -0.96 to +0.24) while leaving Finding 3 completely unaffected. These are separate failure modes requiring separate solutions. Magnitude is addressed by emissions inventory correction. Timing requires a different model architecture.

---

## 14. Known Limitations and Caveats

Single surface met station for primary runs. KHOU alone does not capture mesoscale circulation across the full three-county domain. The sea breeze, bay breeze, and urban heat island effects that dominate Ship Channel dispersion are partially captured by adding KGLS but a spatially-varying met field derived from WRF or HRRR would be more accurate. TCEQ uses MMIF-processed WRF output for its own Ship Channel regulatory modeling.

Lake Charles upper air at 140 miles distance. Upper-air wind profiles and mixing heights at Lake Charles may differ substantially from actual conditions over coastal Houston. No closer radiosonde station with comparable data quality and coverage exists in the operational network for this domain.

County-level area source geometry in Run 2. Nonpoint and on-road sources are modeled as county polygons, not tract polygons or roadway links. This is an explicit screening approximation. The spatial distribution of these emissions is wrong — they are uniformly spread across counties rather than concentrated along the Ship Channel and major highways. This degrades spatial accuracy for those sectors.

SRCGROUP ALL only. No per-facility source group contributions available. Source apportionment and facility-specific emission inversion are not possible from current AERMOD outputs without rerunning with per-facility SRCGROUP definitions.

EDF sensor validation uncertainty. The EDF sensors are community monitoring instruments, not federal reference method analyzers. Cross-sensitivity to other hydrocarbons, drift over the deployment period, and the absence of documented co-location periods with reference instruments are acknowledged uncertainties. The validation results reflect both model limitations and sensor limitations.

Generic temporal emission profiles. AERMOD runs use EPA platform temporal allocation profiles that assume average industrial schedules. Episodic emissions from upsets, startups, and maintenance events — which account for a large fraction of actual HSC benzene exposure — are absent from the model entirely. TCEQ STEERS event data would be the correct source for improving temporal profiles but was not incorporated.

Background concentrations not applied in validation. The regulatory workflow adds county-specific background concentrations in post-processing (Harris 0.46, Galveston 0.42, Brazoria 0.36 micrograms per cubic meter from 1999 NATA). These were not added to the validation comparison because they represent transported regional benzene not from modeled sources, and adding them would artificially improve magnitude metrics without improving temporal correlation. They would be added for final regulatory output and risk characterization.

Inconsistent peak capture definition. Peak capture rate was defined differently across scripts — fixed threshold (observed greater than 5, predicted greater than 2.5) in ensemble comparison scripts versus per-site 95th percentile threshold in earlier validation scripts. Figures should not be compared across these scripts without verifying which definition applies.

Inconsistent fractional bias sign convention. Two conventions exist across the codebase. Validation scripts use 2*(obs-pred)/(obs+pred) where positive means underprediction. LOOCV script uses 2*(pred-obs)/(pred+obs) where negative means underprediction. All FB values in this report are labeled with their convention but readers comparing raw output files should verify which convention each file uses.

---

## 15. Confirmed File Inventory

All files at base path: /Users/neevpratap/Downloads/emmisionsdata/

Emissions outputs (confirmed present):
- outputs/point_nonegu_benzene_HGB.parquet
- outputs/point_oilgas_benzene_HGB.parquet
- outputs/nonpoint_benzene_HGB.parquet
- outputs/onroad_benzene_HGB.parquet
- outputs/receptors_HGB_centroids.csv
- outputs/receptors_AERMOD.dat
- outputs/point_nonegu_benzene_HGB_AERMOD_point_ready.csv
- outputs/point_oilgas_benzene_HGB_AERMOD_point_ready.csv

Met conversion scripts (confirmed present):
- convert_raob_v2.py
- convert_raob_2021.py

Met data (confirmed present):
- met/2021/LCH_2021_aermet_v2.dat
- met/kgls/KGLS_2021.ishd

AERMET runs (confirmed present):
- aermet_run/aermet_s1.inp, aermet_s2.inp
- aermet_run/houston_2022.sfc, houston_2022.pfl
- aermet_run_2021/aermet_s1.inp, aermet_s2.inp
- aermet_run_2021/houston_2021.sfc, houston_2021.pfl
- aermet_run_kgls_2021/houston_kgls_2021.sfc, houston_kgls_2021.pfl

AERMOD runs (confirmed present):
- aermod_run/aermod_run1_point_full.inp
- aermod_run_2021/aermod_run2_all_full_2021.inp
- aermod_run_2021/run2_all_sources_2021.so
- aermod_run_2021/run2_all_source_map_2021.csv
- aermod_run_2021/build_run2_all_sources_2021.py
- aermod_run_2021/aermod_run2_kgls_2021.inp

Validation scripts (confirmed present):
- validate_aermod_2021_sensors.py
- validate_aermod_kgls_2021_sensors.py
- compare_khou_kgls_ensemble_2021.py

Validation outputs (confirmed present):
- aermod_2021_sensor_validation_compare.csv
- aermod_2021_sensor_validation_overall_metrics.csv
- aermod_2021_sensor_validation_sensor_metrics.csv
- aermod_2021_sensor_validation_calm_analysis.csv
- aermod_kgls_2021_sensor_validation_compare.csv
- khou_kgls_ensemble_metric_comparison_2021.csv
- aermod_2021met_sensor_validation_compare.csv
- aermod_2021met_sensor_validation_overall_metrics.csv

LOOCV (confirmed present):
- loocv_emission_correction.py
- loocv_outputs/loocv_correction_factors.csv
- loocv_outputs/loocv_overall_metrics.csv
- loocv_outputs/loocv_sensor_metrics.csv
- loocv_outputs/loocv_fold_predictions.csv
- loocv_outputs/loocv_calm_analysis.csv
- loocv_outputs/loocv_summary.txt

Project documentation (confirmed present):
- progress.md
- lessons.md

Files listed in earlier report version that do not exist locally and have been removed from this inventory:
- houston_benzene_processing.py (not found at base path)
- met/KHOU_2021.ishd (file is at met/2021/KHOU_2021.ishd)
- Houston_Benzene_Modeling_Guide.docx (not found at base path)
- aermod_run_2021/run_aermod_hour_2021.py (not found at confirmed path)

---

## 16. Next Steps

The regulatory baseline is fully characterized and documented. Two directions are planned:

First, TCEQ STEERS episodic emission data. Downloading upset and maintenance event reports for major Ship Channel facilities during 2021 and incorporating them as time-limited point source additions to AERMOD would improve temporal correlation by adding the episodic emission pulses that currently drive the largest sensor readings with zero corresponding model response.

Second, PINN surrogate development. A physics-informed neural network surrogate for the Gaussian plume dispersion kernel, trained on AERMOD output as supervised labels and the AERMET boundary layer parameters as inputs, with sensor assimilation via backpropagation through the differentiable concentration field. The target is Pearson r above 0.5 at Ship Channel proximal sensors and FAC2 above 0.5 after scalar correction — improvements that cannot be achieved within the steady-state Gaussian architecture regardless of input data quality.