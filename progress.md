# Progress Log

This document records the work completed in this session for the Houston-Galveston-Brazoria benzene AERMOD setup. It is written chronologically, from the initial handoff through the successful AERMET Stage 1 and Stage 2 runs.

## Starting State

The workspace already contained benzene-only processed emissions and receptor products. All emissions products were already filtered to benzene only, `poll = 71432`.

Processed files already present:

- `outputs/point_nonegu_benzene_HGB.parquet`
- `outputs/point_oilgas_benzene_HGB.parquet`
- `outputs/nonpoint_benzene_HGB.parquet`
- `outputs/onroad_benzene_HGB.parquet`
- `outputs/receptors_HGB_centroids.csv`
- `outputs/receptors_HGB_centroids.parquet`
- `outputs/receptors_AERMOD.dat`

Point-source AERMOD QA outputs already present:

- `outputs/point_nonegu_benzene_HGB_AERMOD_point_ready.csv`
- `outputs/point_oilgas_benzene_HGB_AERMOD_point_ready.csv`
- `outputs/point_nonegu_benzene_HGB_AERMOD_fugitive_pending.csv`
- `outputs/point_oilgas_benzene_HGB_AERMOD_fugitive_pending.csv`

Important interpretation preserved:

- The point-ready files are only stack-like point sources for a first diagnostic AERMOD run.
- Fugitive pending files are `erptype = 1` records and must not be forced into stack-style `POINT` records.
- Run 1 is point-ready benzene only, not full benzene.
- Run 2 will need fugitive/non-stack, nonpoint, and onroad representation decisions.

## Initial Workspace and Toolchain Checks

I inventoried the workspace and confirmed the following:

- Current working directory: `/Users/neevpratap/Downloads/emmisionsdata`
- `aermap.exe` was present in the workspace.
- AERMOD source code was present under `aermod_source_code_24142`.
- `aermod` and `aermet` were not initially visible in the tool shell PATH.
- `gfortran` was available as Homebrew GCC 15.2.0.

Later, after the user confirmed compilation had been completed, I verified both executables from a fresh shell:

```text
/Users/neevpratap/aermod_build/executables/aermod
/Users/neevpratap/aermod_build/executables/aermet
```

Both executable checks behaved correctly:

- `aermod` returned the expected missing input/runstream error.
- `aermet` returned `Input file aermet.inp not found`.

I also ran a stricter clean-shell test using `env -i` and `source ~/.zshrc`; that confirmed the PATH addition persisted in a new shell.

Toolchain status locked:

- AERMOD version: 24142
- AERMET version: 24142
- AERMAP executable: 24142-era executable present

## Raw Meteorology File Inspection

I inspected the two raw met inputs:

- `KHOU_12918_2022.csv`
- `LCH_03937_2022_RAOB.txt`

Findings:

- `KHOU_12918_2022.csv` was NOAA ISD/global-hourly CSV, not fixed-width ISHD.
- `LCH_03937_2022_RAOB.txt` was IGRA2 format, not AERMET FSL.
- The RAOB file did not begin at 2022; it began with historical 1940 records.
- First 2022 Lake Charles sounding header found at line `5028584`:

```text
#USM00072240 2022 01 01 00 2311  226 ncdc-nws ncdc-nws  301253  -932161
```

I ran a diagnostic script on the existing KHOU and RAOB files. Results:

```text
KHOU confirmed NOAA ISD CSV format.
RAOB total 2022 header records found: 771.
First 2022 record at line 5028583.
```

## NOAA Fixed-Width ISHD Download

The user supplied a direct NCEI fixed-width ISHD URL. I downloaded it:

```text
https://www.ncei.noaa.gov/pub/data/noaa/2022/722440-12918-2022.gz
```

Created:

- `met/KHOU_2022_ishd.gz`

Confirmed:

- File size: about 653K compressed.
- Decompressed first lines are fixed-width/no commas.
- This is genuine NCEI ISD fixed-width format.

I decompressed it into the AERMET run directory:

- `aermet_run/KHOU_2022.ishd`

I also removed the earlier converted KHOU intermediate:

- Deleted `met/KHOU_2022_aermet.dat`

## First KHOU Conversion Attempt

Before finding the fixed-width ISHD download, I created a converter:

- `convert_khou.py`

It converted the NOAA CSV into a CD144/HUSWO-like file:

- `met/KHOU_2022_aermet.dat`

Converter output was:

```text
Rows: 10622
After FM-15/FM-16 filter: 10246 rows
After hourly dedup: 8758 rows
Wind direction missing: 890
Wind speed missing: 5
Temperature missing: 1
Dew point missing: 1
Pressure missing: 33
Lines written: 8758
```

This path was abandoned after the genuine fixed-width ISHD file was successfully downloaded. The old converted file in `met/` was deleted. A stale copy remained in `aermet_run/` but was not used for the final AERMET runs.

## KHOU Wind QA

I ran a wind-direction breakdown on the raw CSV.

Raw-file check:

```text
Direction 999 total: 1350
True calm: 0
Variable direction: 246
Genuinely missing direction only: 577
```

After FM-15/FM-16 filtering and hourly dedup:

```text
Direction 999 total: 890
True calm: 0
Variable direction: 223
Genuinely missing direction only: 180
```

Later, using AERMET and the true ISHD file, Stage 1/Stage 2 QA reported:

```text
Surface obs: 8752
PRES missing: 84
WDIR missing: 177
WSPD missing: 9
Calm winds: 710
Variable winds: 168 or 182 depending processing summary context
```

The 177 missing wind direction hours and 710 calm winds were documented as QA items, not fatal blockers.

## First RAOB Conversion Attempt

I created:

- `convert_raob.py`

Initial intent:

- Convert IGRA2 to FSL-like AERMET input.

First run failed logically:

```text
2022 soundings found: 0
Soundings written: 0
```

Reason:

- The parser assumed a 13-field IGRA2 data line layout.
- The actual Lake Charles file used a compact 9-field layout.

I inspected the first 2022 sounding block and saw rows like:

```text
21     0 100932B    5   236B  860    25   173    62
10    17 100000    86B  230B  900    17   183    71
```

I patched `convert_raob.py` to parse the observed compact layout:

- Pressure at field 3 in the original human description, but field index 2 after splitting.
- Height at field index 3.
- Temperature at field index 4.
- Dewpoint depression at field index 6.
- Wind direction at field index 7.
- Wind speed at field index 8.

After patch:

```text
2022 soundings found: 771
Soundings written: 771
```

Output:

- `met/LCH_2022_aermet_fsl.dat`

This file was later superseded by `convert_raob_v2.py` and `met/LCH_2022_aermet_v2.dat`.

## AERMET Documentation and Source Investigation

I downloaded the EPA AERMET user guide:

- `aermet_run/aermet_userguide.pdf`

The local AERMET source directory was:

- `/Users/neevpratap/aermod_build/aermet/aermet_source_code_24142/`

I found that the source distribution was source-only and did not include example `.inp` files.

Important source findings:

- Valid path names are:
  - `JOB`
  - `UPPERAIR`
  - `SURFACE`
  - `ONSITE`
  - `PROG`
  - `METPREP`
  - `MERGE`
- The older `SURFACE_DATA` and `UPPER_AIR_DATA` pathway names are invalid for AERMET 24142.
- Surface formats include `CD144`, `SCRAM`, `SAMSON`, `3280VB`, `3280FB`, `HUSWO`, `ISHD`, `EXTRACT`, `CD144FB`.
- Upper-air formats include `6201FB`, `6201VB`, `FSL`, `IGRA`, `EXTRACT`.

I inspected `GETLOC` in `mod_main1.f90`. Important findings:

- Coordinates must include hemisphere suffixes.
- Example valid location fields:
  - `29.646N`
  - `95.282W`
- `LOCATION` order:
  - station ID
  - latitude
  - longitude
  - GMT-to-LST time adjustment
  - elevation, if used
- For Houston/Lake Charles, GMT-to-LST offset is `6`, not `-6`.

## AERMET Stage 1 Control File Iterations

### Failed Stage 1 Attempt 1

I first wrote:

- `aermet_run/aermet_s1.inp`

with invalid 24142 syntax:

```text
SURFACE_DATA HUSWO
UPPER_AIR_DATA FSL
ONSITE_DATA NONE
```

AERMET rejected all those keywords:

```text
INVALID KEYWORD: SURFACE_DATA
INVALID KEYWORD: SURF_FILE
INVALID KEYWORD: UPPER_AIR_DATA
INVALID KEYWORD: UA_FILE
INVALID KEYWORD: ONSITE_DATA
```

This confirmed the need to use 24142 source syntax.

### Failed Stage 1 Attempt 2

I rewrote Stage 1 using `SURFACE` and `UPPERAIR`, but with:

- 2-digit years in `XDATES`
- decimal coordinates without hemisphere suffixes
- elevation in the wrong `LOCATION` field
- invalid `ONSITE DATA NONE`

AERMET errors:

```text
XDATES: INVALID START YEAR: 22
INVALID FORMAT FOR STATION COORDINATE 29.646
14 EXCEEDS 12 HOUR ADJUSTMENT FOR TIME ZONE ADJUSTMENT
ONSITE INVALID DATA FILENAME: NONE
```

### Corrected Stage 1 Control File

Final Stage 1 control file:

- `aermet_run/aermet_s1.inp`

Final important syntax:

```text
JOB
   REPORT    aermet_s1.rpt
   MESSAGES  aermet_s1.msg

SURFACE
   DATA      KHOU_2022.ishd  ISHD
   EXTRACT   khou_extract.dat
   XDATES    2022/01/01  TO  2022/12/31
   LOCATION  722440  29.646N  95.282W  6  14
   AUDIT     WDIR WSPD TMPD DPTP PRES

UPPERAIR
   DATA      /Users/neevpratap/Downloads/emmisionsdata/met/LCH_2022_aermet_v2.dat  FSL
   EXTRACT   lch_extract.dat
   XDATES    2022/01/01  TO  2022/12/31
   LOCATION  72240  30.13N  93.22W  6  9
   AUDIT     UAPR UAHT UATD UAWD UAWS
```

The `ONSITE` block was omitted entirely.

## FSL Format Debugging

I inspected `READ_FSL` in `mod_upperair.f90`.

Important findings:

- Line type `254` expected format:

```text
254 HH DD MON YYYY
```

where `MON` is a three-letter month abbreviation like `JAN`.

- Line type `1` station line is read mostly for station ID.
- Line type `2` includes `nlevs`.
- AERMET compares data line count to `nlevs - 4`.
- Line type `3` wind units are read from columns 48-49 and must be `kt` or `ms`.
- First data line must be type `9`, or the sounding is skipped.
- AERMET does not use `999` as a sounding terminator. The next `254` begins the next sounding.

## RAOB Converter Version 2

I created:

- `convert_raob_v2.py`

Output:

- `met/LCH_2022_aermet_v2.dat`

### First v2 Attempt

Initial v2 script wrote structured FSL records, but still assumed the wrong split-based field parsing.

Result:

```text
2022 soundings parsed: 771
Soundings written: 23
Skipped no surface level: 748
```

This was wrong.

### Compact Layout Patch

I patched `convert_raob_v2.py` for the compact 9-field layout. That improved output:

```text
Soundings written: 524
Skipped no surface level: 247
```

Still wrong because later rows had fused flag fields like:

```text
101300B-9999
254B-9999
```

Whitespace splitting failed.

### Fixed-Width Parser Patch

I replaced `parse_igra2_level()` with a fixed-width parser based on IGRA2 column positions.

Key fixed-width fields:

- Columns 1-2: `LVLTYP`
- Columns 9-15: pressure
- Column 16: pressure flag
- Columns 17-21: height
- Column 22: height flag
- Columns 23-27: temperature
- Column 28: temperature flag
- Columns 29-33: RH
- Columns 34-38: dewpoint depression
- Columns 39-43: wind direction
- Columns 44-49: wind speed

This recovered October-December soundings.

Converter output after fixed-width parser:

```text
2022 soundings parsed: 771
Soundings written: 765
Skipped no surface level: 6
Skipped no levels at all: 0

JAN: 61
FEB: 55
MAR: 71
APR: 68
MAY: 61
JUN: 58
JUL: 62
AUG: 60
SEP: 79
OCT: 62
NOV: 66
DEC: 62
```

### Missing Value Patch

The fixed-width parser initially left some `-999` values in the output.

I patched `read_int()` so `-999` is treated as missing, along with `-9999` and `-8888`.

After patch, missing values wrote as AERMET FSL missing codes:

- `99999` for pressure/height/temp/dewpoint fields
- `999` for wind direction/speed

## AERMET Stage 1 Final Success

Final Stage 1 run completed successfully.

Files created:

- `aermet_run/khou_extract.dat`
- `aermet_run/lch_extract.dat`
- `aermet_run/aermet_s1.msg`
- `aermet_run/aermet_s1.rpt`

Final Stage 1 status:

```text
AERMET FINISHED SUCCESSFULLY
Errors: 0
Warnings: 8
```

Final upper-air Stage 1 status:

```text
Number of extracted soundings: 764 or 765 conversion-side, 764 retained/extracted by AERMET in final run context
Unique valid soundings: 764
Duplicate soundings: 0
Skipped soundings: 0
```

Final surface Stage 1 status:

```text
Number of extracted surface observations: 8752
Number of retained observations: 8752
Number of observations flagged as calm: 710
```

Stage 1 report key surface QA:

```text
PRES missing: 84
TMPD missing: 0
DPTP missing: 0
WDIR missing: 177
WSPD missing: 9
Calm winds: 710
Variable winds: 182 in Stage 1 report context
```

## AERMET Stage 2 Control File Iterations

### Initial Stage 2 Attempt

I created:

- `aermet_run/aermet_s2.inp`

Initial user-supplied content included:

- `ONSITE DATA NONE`
- `SITE_CHAR 0.6 0.18 1.5`
- `OUTPUT houston_2022.sfc houston_2022.pfl`

AERMET rejected these:

```text
ONSITE E02 INVALID DATA FILENAME: NONE
METPREP E03 invalid number of fields for SITE_CHAR
METPREP E03 invalid number of fields for OUTPUT
```

I inspected `PBL_PATH` and related routines in `mod_pbl.f90`.

Source findings:

- `ONSITE DATA NONE` is invalid; omit `ONSITE` entirely if no onsite data.
- `OUTPUT` accepts one filename only.
- `PROFILE` accepts the profile filename separately.
- `SITE_CHAR` requires 6 fields total, including keyword:
  - frequency index
  - sector number
  - albedo
  - Bowen ratio
  - roughness length
- A fixed `SITE_CHAR` setup also requires:
  - `FREQ_SECT`
  - `SECTOR`
  - `SITE_CHAR`

### Corrected Stage 2 Control File

Final `aermet_run/aermet_s2.inp` used:

```text
JOB
   REPORT    aermet_s2.rpt
   MESSAGES  aermet_s2.msg

SURFACE
   EXTRACT   khou_extract.dat
   XDATES    2022/01/01  TO  2022/12/31
   LOCATION  12918  29.646N  95.282W  6  14

UPPERAIR
   EXTRACT   lch_extract.dat
   XDATES    2022/01/01  TO  2022/12/31
   LOCATION  72240  30.13N  93.22W  6  9

METPREP
   XDATES    2022/01/01  TO  2022/12/31
   LOCATION  12918  29.646N  95.282W  6
   METHOD    REFLEVEL  SUBNWS
   METHOD    WIND_DIR  RANDOM
   NWS_HGT   WIND      10.0
   FREQ_SECT ANNUAL  1
   SITE_CHAR 1  1  0.18  1.5  0.6
   SECTOR    1  0  360
   OUTPUT    houston_2022.sfc
   PROFILE   houston_2022.pfl
```

Important ordering in `SITE_CHAR`:

- `0.18` is albedo
- `1.5` is Bowen ratio
- `0.6` is surface roughness `z0`

The user originally gave these as z0, albedo, Bowen. AERMET expects albedo, Bowen, z0 after frequency and sector fields.

## AERMET Stage 2 Final Success

Final Stage 2 run completed successfully.

Files created:

- `aermet_run/houston_2022.sfc`
- `aermet_run/houston_2022.pfl`
- `aermet_run/aermet_s2.msg`
- `aermet_run/aermet_s2.rpt`

File sizes:

```text
houston_2022.sfc  1.5M
houston_2022.pfl  565K
aermet_s2.msg     213K
aermet_s2.rpt     23K
```

Final Stage 2 status:

```text
AERMET FINISHED SUCCESSFULLY
Errors: 0
Warnings: 462
Informational: 1271
QA messages: 896
```

Important Stage 2 report highlights:

```text
NUMBER OF TOTAL CALMS: 710
NUMBER OF VARIABLE WINDS: 168
NUMBER OF SUBSTITUTIONS FOR MISSING CLOUD COVER: 1
NUMBER OF SUBSTITUTIONS FOR MISSING TEMPERATURE: 0
NUMBER OF BAD SURFACE RECORDS IN SURFACE FILE: 0
NUMBER OF BAD PROFILE RECORDS IN SURFACE FILE: 0
```

Warnings:

- `W70 LOCATION KEYWORD NOT NEEDED` for METPREP location. This is non-fatal.
- `W40` station ID mismatch advisory due to WBAN/WMO handling in extract file context.
- `W54` ASOS internal list advisories. Non-fatal.
- `W76` sounding top warnings. Non-fatal.

The final AERMOD-ready met files are:

- `aermet_run/houston_2022.sfc`
- `aermet_run/houston_2022.pfl`

## Files Created or Modified This Session

Created:

- `convert_khou.py`
- `convert_raob.py`
- `convert_raob_v2.py`
- `progress.md`
- `met/KHOU_2022_ishd.gz`
- `met/LCH_2022_aermet_fsl.dat`
- `met/LCH_2022_aermet_v2.dat`
- `aermet_run/KHOU_2022.ishd`
- `aermet_run/LCH_2022_aermet_fsl.dat`
- `aermet_run/aermet_userguide.pdf`
- `aermet_run/aermet_s1.inp`
- `aermet_run/aermet_s1.msg`
- `aermet_run/aermet_s1.rpt`
- `aermet_run/khou_extract.dat`
- `aermet_run/lch_extract.dat`
- `aermet_run/aermet_s2.inp`
- `aermet_run/aermet_s2.msg`
- `aermet_run/aermet_s2.rpt`
- `aermet_run/houston_2022.sfc`
- `aermet_run/houston_2022.pfl`

Deleted:

- `met/KHOU_2022_aermet.dat`

Superseded but still present:

- `convert_khou.py`, because true ISHD was later downloaded.
- `convert_raob.py`, because `convert_raob_v2.py` replaced it.
- `met/LCH_2022_aermet_fsl.dat`, because `met/LCH_2022_aermet_v2.dat` replaced it.
- `aermet_run/KHOU_2022_aermet.dat`, a stale copied file from early conversion testing, not used in final AERMET runs.

## Final Status

AERMET is complete for the 2022 Houston setup.

Final AERMOD met inputs:

- `aermet_run/houston_2022.sfc`
- `aermet_run/houston_2022.pfl`

Both are non-zero and were produced by AERMET 24142.

Next major workflow steps:

1. Run AERMAP for receptors and terrain/elevation handling.
2. Build first-run point-source `SO` records from:
   - `outputs/point_nonegu_benzene_HGB_AERMOD_point_ready.csv`
   - `outputs/point_oilgas_benzene_HGB_AERMOD_point_ready.csv`
3. Build `AERMOD.INP` for Run 1:
   - benzene point-ready stack sources only
   - `houston_2022.sfc`
   - `houston_2022.pfl`
   - AERMAP-processed receptor elevations
4. Keep documenting that Run 1 excludes fugitive/non-stack, nonpoint, and onroad benzene emissions.

## Phase 4 AERMAP Work - 2026-05-23

Native AERMAP executable confirmed:

```text
/Users/neevpratap/aermod_build/executables/aermap
```

No-argument behavior:

```text
+Error Opening Input File: AERMAP.INP   Aborting.
```

This is expected behavior and confirms AERMAP 24142 is runnable.

Initial check found a Windows executable in the workspace:

```text
aermap.exe: PE32+ executable (console) x86-64, for MS Windows
```

That file was not used for Phase 4. The native Apple Silicon executable from `~/aermod_build/executables/aermap` was used instead.

### First AERMAP Attempt

Created:

- `aermap_run/aermap_flat.inp`
- `aermap_run/flat_receptors.inc`

The first receptor include file was made directly from:

- `outputs/receptors_AERMOD.dat`

That file had 3,337 receptor records plus a header. This corrected the older roadmap estimate of 2,285 receptors.

The first AERMAP run failed because AERMAP 24142 requires the following `CO` pathway keywords even when `TERRHGTS PROVIDED` is selected:

- `DATATYPE`
- `DATAFILE`
- `ANCHORXY`

After adding those keywords, a placeholder terrain file still failed because AERMAP physically opens and validates the `DATAFILE`.

### Flat GeoTIFF Terrain File

Created a local flat terrain GeoTIFF:

- `aermap_run/flat_hgb_3arcsec_nad83.tif`

Details:

- Coordinate system: NAD83 geographic, EPSG:4269
- Extent: Houston-Galveston-Brazoria domain buffer
- Resolution: 3 arc-seconds
- Elevation value: 0 m everywhere
- Compression: none

A compressed LZW version was rejected by AERMAP with unsupported TIFF compression value 5, so the GeoTIFF was rewritten uncompressed.

Warnings from AERMAP for this flat GeoTIFF:

- `W450`: TIFF orientation tag 274 not found; AERMAP used the default orientation.
- `W473`: elevation units not found; AERMAP assumed meters.

Both warnings are acceptable for this generated flat-terrain GeoTIFF.

### Important Coordinate Correction

The existing file:

- `outputs/receptors_AERMOD.dat`

contains longitude/latitude coordinates but labels them as:

```text
RE DISCCART
```

AERMAP interprets `DISCCART` as Cartesian/UTM-style coordinates, not lon/lat. The first terrain-backed run therefore interpreted Houston longitudes as meter coordinates and assigned receptors to the wrong zone/hemisphere.

To fix this, block-group centroid receptors were converted from lon/lat to NAD83 UTM Zone 15N.

Created:

- `outputs/receptors_HGB_centroids_utm15.csv`
- `outputs/receptors_AERMOD_utm15.dat`
- `aermap_run/flat_receptors_utm15.inc`

UTM coordinate range:

```text
Easting:  221240.23 to 361147.30 m
Northing: 3197743.38 to 3338554.03 m
```

The corrected AERMAP control file uses:

```text
ANCHORXY 0.0 0.0 0.0 0.0 15 0
TERRHGTS PROVIDED
INCLUDED flat_receptors_utm15.inc
```

### Final AERMAP Result

Final successful files:

- `aermap_run/aermap_flat.inp`
- `aermap_run/flat_receptors_utm15.inc`
- `aermap_run/flat_hgb_3arcsec_nad83.tif`
- `aermap_run/aermap_flat.out`
- `aermap_run/aermap_receptors_flat.rou`

AERMAP final message summary:

```text
A Total of          0 Fatal Error Message(s)
A Total of          2 Warning Message(s)
A Total of          0 Informational Message(s)
*** AERMAP Finishes Successfully ***
```

Output receptor file:

```text
aermap_run/aermap_receptors_flat.rou
```

QA checks:

```text
DISCCART receptor rows: 3337
Rows with non-zero elevation or hill height: 0
```

The output starts with:

```text
RE ELEVUNIT METERS
   DISCCART     306712.07   3257131.06       0.00       0.00
```

Phase 4 is complete under the flat-terrain assumption.

Important downstream implication:

All AERMOD source coordinates for Run 1 must also be converted to NAD83 UTM Zone 15N. Do not mix the original lon/lat receptor file with UTM source coordinates, and do not use lon/lat directly as `DISCCART`.

## Phase 5 Source Pathway Work - 2026-05-23

Created Run 1 point-source pathway generator:

- `build_run1_point_sources.py`

Inputs:

- `outputs/point_nonegu_benzene_HGB_AERMOD_point_ready.csv`
- `outputs/point_oilgas_benzene_HGB_AERMOD_point_ready.csv`

QA confirmed:

```text
point nonegu rows: 3,081
point oil/gas rows: 168
total Run 1 point sources: 3,249
total annual emissions: 179.189823779 tons/year
total emissions: 5.154689044 g/s
missing longitude/latitude: 0
missing stkhgt/stkdiam/stktemp/stkvel: 0
missing emis_gps: 0
```

Generated:

- `aermod_run/run1_point_sources.so`
- `aermod_run/run1_point_source_map.csv`

Source IDs:

- Generated as `P0000001` through `P0003249`
- Exactly 8 characters
- Unique across both point-ready files

Coordinate handling:

- Source longitude/latitude converted to NAD83 UTM Zone 15N to match the AERMAP receptor output.

Unit handling:

- `emis_gps` used directly as grams per second.
- Stack height converted from feet to meters.
- Stack diameter converted from feet to meters.
- Stack velocity converted from feet per second to meters per second.
- Stack temperature converted from Fahrenheit to Kelvin.

This unit conversion is important because the point-ready CSVs had emissions converted to AERMOD units, but the stack parameters still appeared to be FF10-style imperial/Fahrenheit fields.

Warning candidates:

- AERMOD setup flagged 72 `SO W320` warnings for out-of-range stack velocity or diameter values.
- These are not fatal, but they should be QA-reviewed before treating Run 1 as final.
- Source map fields `stkvel`, `stkvel_mps`, `stkdiam`, and `stkdiam_m` can be used to identify the flagged records.

## Phase 6 AERMOD Setup and Smoke Test - 2026-05-23

Created AERMOD control files:

- `aermod_run/aermod_run1_point_setup.inp`
- `aermod_run/aermod_run1_point_smoke.inp`
- `aermod_run/aermod_run1_point_full.inp`

Created smoke-test include files:

- `aermod_run/run1_point_sources_smoke.so`
- `aermod_run/receptors_smoke.rou`

The setup input uses:

```text
RUNORNOT NOT
```

The full input uses:

```text
RUNORNOT RUN
```

Important AERMOD 24142 syntax correction:

- `MODELOPT CONC URBAN` failed.
- AERMOD 24142 accepts `MODELOPT CONC`.
- Urban mode is activated by `CO URBANOPT` plus `SO URBANSRC ALL`.
- The successful setup output shows `MODELOPTs: CONC ELEV URBAN`.

Current urban option:

```text
URBANOPT 5853575 HOUSTON
URBANSRC ALL
```

This population should be documented and, if needed, replaced with the final regulatory urban population choice before final runs.

Meteorology pathway correction:

- Initial `SURFDATA 12918 2022 KHOU` produced a station ID mismatch.
- The AERMET `.sfc` header contains `SF_ID: 722440`.
- Updated all AERMOD control files to:

```text
SURFDATA 722440 2022 KHOU
UAIRDATA 72240 2022 LCH
```

Full setup check:

```text
A Total of 0 Fatal Error Message(s)
A Total of 72 Warning Message(s)
AERMOD Finishes Successfully
```

The 72 setup warnings are `SO W320` source-parameter range warnings.

Smoke run:

- 10 point sources
- 20 receptors
- Full 2022 meteorology
- Annual output pathways exercised

Smoke run result:

```text
A Total of 0 Fatal Error Message(s)
A Total of 0 Warning Message(s)
A Total of 959 Informational Message(s)
A Total of 8760 Hours Were Processed
A Total of 710 Calm Hours Identified
A Total of 249 Missing Hours Identified (2.84 Percent)
AERMOD Finishes Successfully
```

Smoke output files:

- `aermod_run/smoke_annual.plt`
- `aermod_run/smoke_annual.post`
- `aermod_run/smoke_summary.sum`
- `aermod_run/aermod_run1_point_smoke.out`

The smoke concentrations were all printed as `0.00000`, likely because the first 10 sources and first 20 receptors are not colocated and values are below displayed precision. This confirms execution mechanics, not concentration plausibility.

Ready full-run input:

- `aermod_run/aermod_run1_point_full.inp`

The full run was prepared but not launched in this step because it contains:

```text
3,249 sources x 3,337 receptors x 8,760 hours
```

That is a large full-year AERMOD job and should be launched intentionally, ideally with runtime monitoring.

## Full Run Pre-Launch Checks - 2026-05-23

Checked the output pathway in:

- `aermod_run/aermod_run1_point_full.inp`

Confirmed:

```text
OU STARTING
   PLOTFILE ANNUAL ALL run1_point_annual.plt
   POSTFILE ANNUAL ALL PLOT run1_point_annual.post
   SUMMFILE run1_point_summary.sum
OU FINISHED
```

Confirmed the receptor include points to the AERMAP UTM receptor output:

```text
INCLUDED ../aermap_run/aermap_receptors_flat.rou
```

Confirmed the met files are referenced relative to the `aermod_run` working directory:

```text
SURFFILE ../aermet_run/houston_2022.sfc
PROFFILE ../aermet_run/houston_2022.pfl
```

Timed the existing smoke test:

```text
/Users/neevpratap/aermod_build/executables/aermod aermod_run1_point_smoke.inp  1.26s user 0.01s system 98% cpu 1.286 total
```

Important caveat:

- The smoke case has 10 sources and 20 receptors.
- The full case has 3,249 sources and 3,337 receptors.
- Scaling only by sources gives about 418 seconds, or about 7 minutes, but that ignores the receptor increase.
- Scaling by both sources and receptors gives roughly 19 hours if runtime were linear.
- A better estimate before launching the full job would time a 10-source/full-receptor or 100-source/full-receptor subset.

## One-Hour AERMOD Runner - 2026-05-26

Created:

- `run_aermod_hour.py`

Purpose:

- Generate a Run 1 point-source AERMOD control file for one specified hour only.
- Optionally execute AERMOD immediately.
- Reuse existing prepared artifacts:
  - `aermod_run/run1_point_sources.so`
  - `aermap_run/aermap_receptors_flat.rou`
  - `aermet_run/houston_2022.sfc`
  - `aermet_run/houston_2022.pfl`

Command pattern:

```bash
python run_aermod_hour.py YYYY-MM-DD HH --run
```

Hour convention:

- AERMOD/AERMET hours are `1` through `24`.
- Hour `1` is the first modeled hour of the day.
- Hour `24` is the final modeled hour of the day.

Default behavior:

- Full Run 1 point-source set
- Full AERMAP receptor set
- One-hour `AVERTIME 1`
- `ME STARTEND YYYY MM DD HH YYYY MM DD HH`

Optional smoke mode:

```bash
python run_aermod_hour.py 2022-01-01 1 --sources smoke --receptors smoke --run
```

Smoke validation result:

```text
A Total of 0 Fatal Error Message(s)
A Total of 0 Warning Message(s)
A Total of 1 Hours Were Processed
AERMOD Finishes Successfully
```

Generated smoke output files for the test hour:

- `aermod_run/aermod_run1_point_20220101_hr01.inp`
- `aermod_run/aermod_run1_point_20220101_hr01.out`
- `aermod_run/run1_point_20220101_hr01.post`
- `aermod_run/run1_point_20220101_hr01.sum`

Output pathway for hourly runs:

```text
OU STARTING
   RECTABLE 1 FIRST
   POSTFILE 1 ALL PLOT run1_point_YYYYMMDD_hrHH.post
   SUMMFILE run1_point_YYYYMMDD_hrHH.sum
OU FINISHED
```

Important syntax lesson:

- `PLOTFILE 1 ALL filename` is invalid for short-term averages because short-term `PLOTFILE` requires a high-value rank.
- `POSTFILE 1 ALL PLOT filename` gives all receptor values for the specified hour and is the right output for per-hour receptor concentration extraction.

## 2021 meteorology raw pull and RAOB conversion

Date: 2026-05-26

User asked to pull the 2021 meteorology inputs while they gather the remaining 2021 emissions files.

Created a separate 2021 met working folder:

- `met_2021/`

Downloaded 2021 KHOU surface meteorology:

- Source requested by user: `https://www.ncei.noaa.gov/pub/data/noaa/2021/722440-12918-2021.gz`
- Local gzipped raw file: `met_2021/KHOU_2021_ishd.gz`
- Local decompressed fixed-width ISHD file: `met_2021/KHOU_2021.ishd`
- File check: first lines are genuine fixed-width ISHD records with no commas, matching the AERMET `SURFACE DATA ... ISHD` pathway expectation.

Downloaded Lake Charles IGRA2 upper-air data:

- User-provided `.gz` URL returned a 196-byte HTML page, not data.
- Checked the NOAA IGRA `data-por` directory and confirmed the current period-of-record station file is distributed as `.zip`, not `.gz`.
- Correct source used: `https://www.ncei.noaa.gov/pub/data/igra/data/data-por/USM00072240-data.txt.zip`
- Local zipped raw file: `met_2021/USM00072240-data.txt.zip`
- Local extracted full period-of-record IGRA2 text file: `met_2021/USM00072240-data.txt`

Created a 2021-specific RAOB converter:

- Copied known-good 2022 converter to `convert_raob_2021.py`
- Changed input path to `met_2021/USM00072240-data.txt`
- Changed output path to `met_2021/LCH_2021_aermet_v2.dat`
- Added `TARGET_YEAR = 2021`
- Kept the fixed-width IGRA2 parser and AERMET 24142 FSL writer logic unchanged from the successful 2022 workflow.

Ran the 2021 RAOB conversion:

```text
Reading USM00072240-data.txt...
  2021 soundings parsed: 734

  Soundings written:          725
  Skipped (no surface level): 9
  Skipped (no levels at all): 0

  Monthly breakdown:
    JAN: 62
    FEB: 53
    MAR: 62
    APR: 61
    MAY: 60
    JUN: 56
    JUL: 62
    AUG: 67
    SEP: 61
    OCT: 61
    NOV: 58
    DEC: 62
```

Assessment:

- 2021 upper-air coverage is acceptable for AERMET preprocessing.
- Every month has more than 50 written soundings.
- Only 9 of 734 parsed 2021 soundings were skipped due to missing surface levels.
- The existing 2022 receptor/domain setup can be reused for 2021 unless the user later provides a reason to change geometry.
- The existing flat AERMAP receptor output `aermap_run/aermap_receptors_flat.rou` can be reused for 2021 if receptors remain identical.

## 2021 AERMET processing

Date: 2026-05-26

Created a parallel AERMET working directory:

- `aermet_run_2021/`

Created Stage 1 and Stage 2 control files using the same AERMET 24142 syntax that passed for 2022:

- `aermet_run_2021/aermet_s1_2021.inp`
- `aermet_run_2021/aermet_s2_2021.inp`

Stage 1 inputs:

- Surface: `met_2021/KHOU_2021.ishd`
- Upper-air: `met_2021/LCH_2021_aermet_v2.dat`
- Surface station: KHOU, USAF/WMO-style station id `722440`
- Upper-air station: Lake Charles, WMO `72240`
- Dates: `2021/01/01 TO 2021/12/31`
- Location syntax: hemisphere suffix coordinates, GMT offset `6`, elevation in meters.

Initial Stage 1 issue:

- AERMET stopped on `UPPERAIR E35 FSL_VERSN MULTIPLE MISSING VALUE INDICATORS`.
- Problem line included `32767`/`32766` in an upper-air height field.
- These are IGRA2 missing/sentinel values that were not encountered in the 2022 case.
- Patched `convert_raob_2021.py` so `read_int()` treats `32766` and `32767` as missing and emits the AERMET FSL missing value `99999`.
- Rebuilt `met_2021/LCH_2021_aermet_v2.dat`.
- Verified no `32766` or `32767` remain in the converted FSL file.

Stage 1 rerun:

- Command used: `/Users/neevpratap/aermod_build/executables/aermet aermet_s1_2021.inp`
- Result: `AERMET FINISHED SUCCESSFULLY`
- Stage 1 outputs:
  - `aermet_run_2021/khou_extract_2021.dat`
  - `aermet_run_2021/lch_extract_2021.dat`
  - `aermet_run_2021/aermet_s1_2021.msg`
  - `aermet_run_2021/aermet_s1_2021.rpt`

Stage 1 key message-file counts:

```text
UPPERAIR NUMBER OF EXTRACTED SOUNDINGS:      724
UPPERAIR NUMBER OF UNIQUE VALID SOUNDINGS:   724
UPPERAIR NUMBER OF DUPLICATE SOUNDINGS:        0
UPPERAIR NUMBER OF SKIPPED SOUNDINGS:          0
UPPERAIR 20210531 NO SOUNDINGS FOR THE DAY
UPPERAIR 20210601 NO SOUNDINGS FOR THE DAY

SURFACE NUMBER OF EXTRACTED SURFACE OBSERVATIONS: 11240
SURFACE NUMBER OF RETAINED OBSERVATIONS:           8750
SURFACE NUMBER OF OBSERVATIONS FLAGGED AS CALM:     888
SURFACE NUMBER OF OBSERVATIONS FLAGGED AS VARIABLE: 165
```

Stage 2 inputs:

- `khou_extract_2021.dat`
- `lch_extract_2021.dat`
- Same fixed urban surface characteristics as 2022:
  - roughness `z0 = 0.6`
  - Bowen ratio `1.5`
  - albedo `0.18`
- Same `METHOD REFLEVEL SUBNWS`
- Same `METHOD WIND_DIR RANDOM`
- Same 10 m NWS wind height.

Stage 2 run:

- Command used: `/Users/neevpratap/aermod_build/executables/aermet aermet_s2_2021.inp`
- Result: `AERMET FINISHED SUCCESSFULLY`
- Final 2021 AERMOD-ready met files:
  - `aermet_run_2021/houston_2021.sfc`
  - `aermet_run_2021/houston_2021.pfl`

Stage 2 key QA:

```text
E0 coded errors: 0
W0 coded warnings: 0
UPPERAIR NUMBER OF EXTRACTED SOUNDINGS: 724
SURFACE NUMBER OF EXTRACTED SURFACE OBSERVATIONS: 8750
SURFACE NUMBER OF RETAINED OBSERVATIONS: 8750
SURFACE NUMBER OF OBSERVATIONS FLAGGED AS CALM: 805
NO SOUNDING AVAILABLE notes during PBL processing: 12
WINDS CALM OR MISSING / skip-calculation notes: 824
```

The 2021 `.sfc` header begins with:

```text
29.646N   95.282W          UA_ID: 72240     SF_ID: 722440    VERSION: 24142
```

Current 2021 pipeline status:

- 2021 meteorology is processed and ready for AERMOD.
- Receptors/AERMAP can be reused from 2022 if the same HGB centroid geometry is selected.
- 2021 emissions processing cannot be completed yet because no 2021 point, nonpoint, oil/gas, or on-road inventory files are present in the workspace.
- Local inventory still shows only 2022 emissions files plus the new 2021 met files.

## 2021 emissions source search guidance

Date: 2026-05-26

User clarified that the candidate `inln_mole_*.ncf` files are not suitable for this AERMOD workflow.

Assessment:

- `inln_mole_*.ncf` files are SMOKE inline mole emissions, already processed for CMAQ.
- They are gridded NetCDF outputs, not raw source inventories.
- They lack individual source latitude, longitude, stack height, diameter, temperature, and velocity.
- They may only cover representative modeling days rather than a complete 365-day inventory.
- They should not be downloaded or used for AERMOD source-pathway construction.

Confirmed locally that the 2022 AERMOD workflow used raw FF10-style CSV inventories, not gridded NetCDF files.

Local 2022 point inventory sources are defined in `preprocess.py`:

```text
inputs/ptnonipm/nonegu_norail_2022_POINT_20250812_14aug2025_nf_v1.csv
inputs/pt_oilgas/oilgas_2022_POINT_20250812_14aug2025_v0.csv
```

Local 2022 nonpoint/on-road candidates are defined in `extract_hgb_benzene.py`:

```text
2022he_cb6_22m/inputs/nonpt/2022hc_proj_2020NEI_NONPOINT_20230222_05aug2025_nf_v4.csv
2022he_cb6_22m/inputs/np_solvents/np_solvents_2022v1_20240221_HAPs_31mar2025_nf_v2.csv
2022he_cb6_22m/inputs/np_oilgas/2022hc_np_oilgas_abandoned_wells_all_wHAPs_14jun2024_v0.csv
2022he_cb6_22m/inputs/np_oilgas/2022hc_proj_np_oilgas_2020NEI_NONPOINT_20230222_OK_WY_production_03apr2024_nf_v1.csv
2022he_cb6_22m/inputs/np_oilgas/2022hd_np_oilgas_OGTool_plusPA_29apr2025_nf_v1.csv
2022he_cb6_22m/inputs/np_oilgas/2022hd_np_oilgas_Colorado_22apr2025_nf_v1.csv
2022he_cb6_22m/inputs/np_oilgas/2022hd_np_oilgas_blowdown_pigging_23apr2025_nf_v1.csv
2022he_cb6_22m/inputs/openburn/openburn_2022hc_proj_2020NEI_NONPOINT_20230222_08apr2025_nf_v1.csv
2022he_cb6_22m/inputs/rwc/rwc_2022v2_platform_EPA_09apr2025_nf_v1.csv
2022he_cb6_22m/inputs/rwc/2022hd_from_rwc_2020NEI_NONPOINT_20230222_SLT_05aug2025_nf_v1.csv
2022he_cb6_22m/inputs/rail/2022v1_platform_rail_2022_04jun2024_nf_v1.csv
2022he_cb6_22m/inputs/afdust/2022hc_proj_afdust_2020NEI_NONPOINT_20230222_24apr2025_nf_v3.csv
2022he_cb6_22m/inputs/livestock/*.csv
2022hd_cb6_22m/inputs/onroad/2022hd_onroad_SMOKE_MOVES_MOVES5_FF10_HAPCAP_28may2025_v0.csv
```

Cluster search recommendation:

```bash
grep -r "nonegu_norail_2022" /path/to/your/2022/project/
```

Once the cluster path is found, navigate up to the parent inventory directory and look for a parallel 2021 folder containing analogous raw CSV inventory files, likely with names containing:

```text
nonegu_norail_2021_POINT
oilgas_2021_POINT
2021*_NONPOINT
np_solvents_2021
np_oilgas
openburn
rwc
rail
afdust
livestock
2021*_onroad_SMOKE_MOVES_MOVES5_FF10_HAPCAP
```

Do not substitute CMAQ `inln_mole` NetCDF files for these CSVs.

## 2021 raw emissions inventory downloads

Date: 2026-05-26

Downloaded the EPA 2021 raw FF10-style inventory archives from:

```text
https://gaftp.epa.gov/Air/emismod/2021/2021emissions/
```

Created local download directory:

```text
downloads_2021/
```

Downloaded and verified point inventory:

```text
downloads_2021/point_inventory_2021hb_24may2024.zip
```

Source URL:

```text
https://gaftp.epa.gov/Air/emismod/2021/2021emissions/point_inventory_2021hb_24may2024.zip
```

Verification:

```text
unzip -t downloads_2021/point_inventory_2021hb_24may2024.zip
No errors detected
```

Important files inside the point archive:

```text
2021hb_cb6_21k/inputs/ptnonipm/nonegu_norailyard_2021_POINT_20240502_17may2024_v0.csv
2021hb_cb6_21k/inputs/pt_oilgas/cy2020_proj2021_oilgas_2021_POINT_20240502_17may2024_v0.csv
2021hb_cb6_21k/inputs/pt_oilgas/cy2021_oilgas_2021_POINT_20240502_17may2024_v0.csv
2021hb_cb6_21k/inputs/ptegu/ptegu_2021_POINT_20240502_2021cems_20may2024_nf_v1.csv
2021hb_cb6_21k/inputs/airports/2021proj_airports_2020NEI_POINT_20230128_19feb2024_nf_v1.csv
2021hb_cb6_21k/inputs/ptnonipm/railyard_projected_2021_POINT_20240502_08may2024_v0.csv
```

Downloaded and verified nonpoint inventory:

```text
downloads_2021/nonpoint_inventory_2021hb_20may2026.zip
```

Source URL:

```text
https://gaftp.epa.gov/Air/emismod/2021/2021emissions/nonpoint_inventory_2021hb_20may2026.zip
```

Verification:

```text
unzip -t downloads_2021/nonpoint_inventory_2021hb_20may2026.zip
No errors detected
```

Important files inside the nonpoint archive include:

```text
2021hb_cb6_21k/inputs/nonpt/2020NEI_NONPOINT_20230222_18jan2024_nf_v3.csv
2021hb_cb6_21k/inputs/np_oilgas/2021hb_np_oilgas_18apr2024_nf_v3.csv
2021hb_cb6_21k/inputs/np_solvents/VCPy_solvents_2021_wPSS_21nov2023_nf_v2.csv
2021hb_cb6_21k/inputs/rail/2021hb_proj_rail_2020NEI_NONPOINT_20230222_newHAPaug_23apr2024_v0.csv
2021hb_cb6_21k/inputs/afdust/2021hb_proj_afdust_2020NEI_NONPOINT_20230222_01dec2023_v0.csv
2021hb_cb6_21k/inputs/rwc/2021hb_proj_rwc_2020NEI_NONPOINT_20230222_18jan2024_nf_v1.csv
2021hb_cb6_21k/inputs/livestock/*.csv
```

Downloaded and verified on-road inventory:

```text
downloads_2021/onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip
```

Source URL:

```text
https://gaftp.epa.gov/Air/emismod/2021/2021emissions/onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip
```

The first on-road download stalled at about 1.1 GB. It was resumed successfully with:

```bash
curl -L -C - -o downloads_2021/onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip https://gaftp.epa.gov/Air/emismod/2021/2021emissions/onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip
```

Verification:

```text
unzip -t downloads_2021/onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip
No errors detected
```

On-road archive contents:

```text
2021hb_cb6_21k/inputs/onroad/2021hb_onroad_SMOKE_MOVES_MOVES4_hapcap_04dec2023_v0.csv
```

Note:

```text
downloads_2021/nonpoint_inventory_2021hb_24may2024.zip
```

is only a 355-byte failed/guessed download and should be ignored. The correct nonpoint archive is:

```text
downloads_2021/nonpoint_inventory_2021hb_20may2026.zip
```

Current status:

- 2021 meteorology is processed and ready.
- 2021 raw point, nonpoint, and on-road inventory archives are present and pass zip integrity checks.
- Next processing step is to extract only the needed 2021 inventory CSVs and adapt the 2022 benzene extraction scripts to the 2021 archive paths.

## 2021 benzene preprocessing and Run 1 package

Date: 2026-05-26

Created 2021-specific extraction and QA scripts:

```text
extract_hgb_benzene_2021.py
qa_point_for_aermod_2021.py
build_run1_point_sources_2021.py
run_aermod_hour_2021.py
```

Important implementation note:

- The 2021 raw inventory files were streamed directly from the zip archives.
- The 7.8 GB uncompressed on-road CSV was not extracted to disk.
- Output names include `_2021` so the established 2022 outputs remain untouched.
- The first pass through nonpoint falsely found zero benzene rows because the generic pollutant-column detector matched `shape_id` as a HAP-like field. Fixed the script to prefer exact `poll`.

Created 2021 benzene-only HGB parquet outputs:

```text
outputs/point_nonegu_benzene_HGB_2021.parquet
outputs/point_oilgas_benzene_HGB_2021.parquet
outputs/nonpoint_benzene_HGB_2021.parquet
outputs/onroad_benzene_HGB_2021.parquet
```

2021 extracted totals:

```text
Point nonEGU:  3,285 rows, 259.231414 tons/year
Point oil/gas:   156 rows,   6.165912 tons/year
Nonpoint:        562 rows,  99.000586 tons/year
On-road:         849 rows, 155.288749 tons/year
```

2021 point oil/gas source composition:

```text
pt_oilgas/cy2021_oilgas_2021_POINT_20240502_17may2024_v0.csv:           155 rows, 5.780212 tons/year
pt_oilgas/cy2020_proj2021_oilgas_2021_POINT_20240502_17may2024_v0.csv:   1 row,  0.385700 tons/year
```

2021 nonpoint benzene source composition:

```text
nonpt/2020NEI_NONPOINT_20230222_18jan2024_nf_v3.csv:                                             120 rows, 49.460725 tons/year
np_oilgas/2021hb_proj_np_oilgas_2020NEI_NONPOINT_20230222_6states_production_18apr2024_nf_v2.csv: 99 rows, 30.335276 tons/year
rwc/2021hb_proj_rwc_2020NEI_NONPOINT_20230222_18jan2024_nf_v1.csv:                                36 rows, 14.995299 tons/year
np_oilgas/2021hb_np_oilgas_abandoned_wells_13nov2023_nf_v2.csv:                                   24 rows,  2.006989 tons/year
rail/2021hb_proj_rail_2020NEI_NONPOINT_20230222_newHAPaug_23apr2024_v0.csv:                        6 rows,  1.224093 tons/year
Other nonpoint members combined:                                                                 277 rows,  0.978204 tons/year
```

Created 2021 AERMOD point QA split:

```text
outputs/point_nonegu_benzene_HGB_2021_AERMOD_point_ready.csv
outputs/point_nonegu_benzene_HGB_2021_AERMOD_fugitive_pending.csv
outputs/point_oilgas_benzene_HGB_2021_AERMOD_point_ready.csv
outputs/point_oilgas_benzene_HGB_2021_AERMOD_fugitive_pending.csv
```

2021 AERMOD point QA totals:

```text
Point nonEGU point-ready:       2,607 rows, 169.032687 tons/year
Point nonEGU fugitive pending:    678 rows,  90.198727 tons/year
Point oil/gas point-ready:        135 rows,   5.774412 tons/year
Point oil/gas fugitive pending:    21 rows,   0.391500 tons/year
```

The fugitive-pending rows are still non-stack `erptype = 1` sources and should not be forced into `POINT` records.

Built 2021 Run 1 point-source AERMOD package:

```text
aermod_run_2021/run1_point_sources_2021.so
aermod_run_2021/run1_point_sources_2021_smoke.so
aermod_run_2021/run1_point_source_map_2021.csv
aermod_run_2021/receptors_smoke.rou
aermod_run_2021/aermod_run1_point_full_2021.inp
aermod_run_2021/aermod_run1_point_smoke_2021.inp
```

2021 Run 1 point-source package totals:

```text
Point-ready sources: 2,742
Point-ready emissions: 174.807098694 tons/year
Point-ready emissions: 5.028612772 g/s summed across sources
```

The 2021 full Run 1 input references:

```text
../aermap_run/aermap_receptors_flat.rou
../aermet_run_2021/houston_2021.sfc
../aermet_run_2021/houston_2021.pfl
SURFDATA 722440 2021 KHOU
UAIRDATA 72240 2021 LCH
```

Ran 2021 annual AERMOD smoke test:

```bash
cd /Users/neevpratap/Downloads/emmisionsdata/aermod_run_2021
/Users/neevpratap/aermod_build/executables/aermod aermod_run1_point_smoke_2021.inp aermod_run1_point_smoke_2021.out
```

Smoke-test result:

```text
0 fatal errors
0 warnings
8,760 hours processed
805 calm hours
293 missing hours (3.34%)
AERMOD finishes successfully
```

Smoke-test outputs:

```text
aermod_run_2021/smoke_annual_2021.plt
aermod_run_2021/smoke_annual_2021.post
aermod_run_2021/smoke_summary_2021.sum
```

Ran 2021 one-hour smoke test:

```bash
python run_aermod_hour_2021.py 2021-01-01 1 --sources smoke --receptors smoke --run
```

One-hour smoke-test result:

```text
0 fatal errors
0 warnings
1 hour processed
0 calm hours
0 missing hours
AERMOD finishes successfully
```

One-hour smoke-test outputs:

```text
aermod_run_2021/aermod_run1_point_20210101_hr01.inp
aermod_run_2021/aermod_run1_point_20210101_hr01.out
aermod_run_2021/run1_point_20210101_hr01.post
aermod_run_2021/run1_point_20210101_hr01.sum
```

Current 2021 status:

- Meteorology is ready.
- Raw emissions archives are downloaded and verified.
- Benzene-only HGB parquet outputs are ready.
- Point-source AERMOD QA split is ready.
- 2021 point-only Run 1 AERMOD source pathway and control files are ready.
- Annual smoke test and one-hour smoke test both pass.
- Full 2021 annual point-only AERMOD run has not been launched yet.
- Run 2 source treatment for fugitive, nonpoint, and on-road sectors is still a modeling-design decision, same as 2022.

## 2021 hourly AERMOD and EDF sampling interval match

Date: 2026-05-26

Confirmed hourly AERMOD operation for 2021 with both smoke and full receptor/source configurations.

Smoke hourly command:

```bash
python run_aermod_hour_2021.py 2021-01-01 1 --sources smoke --receptors smoke --run
```

Smoke hourly result:

```text
0 fatal errors
0 warnings
1 hour processed
0 calm hours
0 missing hours
AERMOD finishes successfully
```

Full hourly command:

```bash
python run_aermod_hour_2021.py 2021-01-05 3 --sources full --receptors full --run
```

Full hourly result:

```text
0 fatal errors
25 warnings
1 hour processed
1 calm hour
0 missing hours
AERMOD finishes successfully
```

The 25 warnings are `SO W320 PPARM: Input Parameter May Be Out-of-Range` warnings for `VS`/`DS` on specific point sources. These are source-parameter QA warnings, not hourly-control or meteorology failures.

Full hourly output files:

```text
aermod_run_2021/aermod_run1_point_20210105_hr03.inp
aermod_run_2021/aermod_run1_point_20210105_hr03.out
aermod_run_2021/run1_point_20210105_hr03.post
aermod_run_2021/run1_point_20210105_hr03.sum
```

Created EDF interval matcher:

```text
match_edf_sampling_intervals_2021.py
```

Input EDF file:

```text
benzene_edf_2019_2021 copy.csv
```

EDF columns used:

```text
site_id
reading_datetime
benzene_ppb
```

Temporal alignment convention:

- EDF `2021-01-01T00:00:00` maps to AERMOD `2021 01 01 hour 01`.
- EDF `2021-01-01T01:00:00` maps to AERMOD `2021 01 01 hour 02`.
- In general, AERMOD hour = EDF timestamp hour + 1.
- This follows AERMOD/AERMET hour numbering, where hours are 1-24.

Met availability rule:

- Parse `aermet_run_2021/houston_2021.sfc`.
- Mark hours with SFC status `NAD` as unavailable.
- All other SFC rows are treated as available for interval matching.

Created EDF/AERMOD matching outputs:

```text
outputs/edf_aermod_hourly_match_2021.csv
outputs/edf_sampling_intervals_2021.csv
outputs/edf_sampling_summary_2021.csv
```

Match results:

```text
EDF 2021 rows: 105,120
EDF 2021 sites: 12
SFC hours: 8,760
Met available hours: 8,731
All-data site-hours: 84,682
Continuous sampling intervals: 5,095
```

Per-site interval summary:

```text
site_id    all_data_available_hours    interval_count    longest_interval_hours
482010026  7242                        439               24
482010036  6386                        369               43
482010057  7249                        467               43
482010069  7461                        442               45
482010617  7292                        433               46
482010803  7542                        440               32
482010807  6538                        402               46
482011015  7357                        446               58
482011035  7027                        410               24
482011039  6996                        406               24
482011614  6804                        395               48
482016000  6788                        446               42
```

Coordinates are not assigned yet. The interval outputs are keyed by `site_id` and timestamp/AERMOD-hour only; site coordinates can be joined later once provided.

## EDF sensor coordinate attachment

Date: 2026-05-27

User provided sensor coordinates for 12 named CAMS/site locations. Created:

```text
attach_sensor_coordinates_2021.py
```

The EDF file is keyed by EPA/AQS-style `site_id`, not by CAMS ID or site name. A crosswalk was built where the provided CAMS/site names could be tied to EDF `site_id` values.

Created coordinate/crosswalk outputs:

```text
outputs/sensor_coordinates_provided_2021.csv
outputs/edf_sensor_site_crosswalk_2021.csv
outputs/provided_sensor_coordinates_not_in_edf_2021.csv
outputs/edf_sites_without_provided_coordinates_2021.csv
```

Created coordinate-enriched EDF outputs:

```text
outputs/edf_aermod_hourly_match_2021_with_coords.csv
outputs/edf_sampling_intervals_2021_with_coords.csv
outputs/edf_sampling_summary_2021_with_coords.csv
```

Coordinate columns attached:

```text
site_name
cams_id
longitude
latitude
utm_e_m
utm_n_m
status
mapping_note
has_provided_coordinates
```

UTM coordinates use NAD83 / UTM Zone 15N (`EPSG:26915`) to match the AERMOD/AERMAP Cartesian coordinate system already used in this workspace.

Matched provided coordinates to EDF sites:

```text
482010026  Channelview         C15        -95.126  29.802
482010057  Galena Park         A167       -95.238  29.734
482010069  Houston Milby Park  A169       -95.261  29.706
482011035  Clinton             C403/C304  -95.257  29.734
482011039  Deer Park 2         C35        -95.128  29.670
482016000  Cesar Chavez        C1020/175  -95.253  29.684
```

Match totals:

```text
Provided coordinate rows: 12
Provided coordinate rows matched to EDF site_id: 6
EDF sites with provided coordinates: 6 of 12
Hourly EDF rows with coordinates: 52,560 of 105,120
Sampling interval rows with coordinates: 2,610 of 5,095
```

Provided sites not present in the EDF `site_id` list:

```text
Houston East          C1        mapped AQS 482011034
Houston Aldine        C8        EDF site_id not identified locally
Houston Bayland Park  C53       mapped AQS 482010055
Manchester            C1029     mapped AQS 482010307
Park Place            C416      mapped AQS 482010416
Houston Westhollow    C410      mapped AQS 482010066
```

EDF 2021 sites that still lack provided coordinates:

```text
482010036
482010617
482010803
482010807
482011015
482011614
```

Do not assign coordinates to these six unmatched EDF sites until a confirmed crosswalk/coordinate source is provided.

## EDF sensor coordinate attachment update from user-provided search results

Date: 2026-05-27

User provided additional site metadata and likely matches for previously unresolved EDF sites. No new search was performed in this step; the crosswalk was updated from the user-provided information only.

Updated:

```text
attach_sensor_coordinates_2021.py
outputs/sensor_coordinates_provided_2021.csv
outputs/edf_sensor_site_crosswalk_2021.csv
outputs/edf_aermod_hourly_match_2021_with_coords.csv
outputs/edf_sampling_intervals_2021_with_coords.csv
outputs/edf_sampling_summary_2021_with_coords.csv
outputs/edf_sites_without_provided_coordinates_2021.csv
outputs/provided_sensor_coordinates_not_in_edf_2021.csv
```

Added `coordinate_confidence` to distinguish confirmed/provided matches from likely user-supplied matches:

```text
provided_matched
provided_not_in_edf
user_supplied_likely
unresolved
```

Newly filled EDF site coordinates from user-provided likely matches:

```text
482010036  Channelview Drive Water Tower  C1036      -95.105  29.776
482010617  Wallisville Road               C617       -94.990  29.821
482010803  HRM-3 Haden Road               C603/A114  -95.181  29.765
482010807  HRM-7 W Baytown                C607       -95.018  29.769
482011015  Lynchburg Ferry                C1015      -95.078  29.764
```

Coordinate attachment status after update:

```text
Coordinate/crosswalk rows: 18
Coordinate/crosswalk rows matched to EDF site_id: 12
EDF sites with coordinates: 11 of 12
Hourly rows with coordinates: 96,360 of 105,120
Interval rows with coordinates: 4,700 of 5,095
```

Currently coordinate-attached EDF sites:

```text
482010026  Channelview
482010036  Channelview Drive Water Tower
482010057  Galena Park
482010069  Houston Milby Park
482010617  Wallisville Road
482010803  HRM-3 Haden Road
482010807  HRM-7 W Baytown
482011015  Lynchburg Ferry
482011035  Clinton
482011039  Deer Park 2
482016000  Cesar Chavez
```

Still unresolved:

```text
482011614
```

User noted `482011614` is possibly a newer site not in the 2022 SIP; no coordinates were provided, so the pipeline leaves it unmatched.

Provided sites still not present in the EDF `site_id` list:

```text
Houston East          C1     AQS 482011034
Houston Aldine        C8     AQS 482010024
Houston Bayland Park  C53    AQS 482010055
Manchester            C1029  AQS 482010307
Park Place            C416   AQS 482010416
Houston Westhollow    C410   AQS 482010066
```

## EDF-aligned 2021 hourly AERMOD scenario generation

Date: 2026-05-27

Goal:

- Generate one-hour AERMOD scenarios that line up exactly with EDF 2021 sensor reading timestamps.
- Use EDF sensor receptor coordinates instead of full block-group receptors.
- Produce a comparison-ready table where AERMOD modeled concentrations can be joined to real sensor readings.

Updated:

```text
run_aermod_hour_2021.py
```

Added receptor mode:

```text
--receptors edf_sensors
```

EDF-sensor receptor mode writes/uses filenames with `_edf_sensors` suffix to avoid collisions with full-domain hourly tests:

```text
aermod_run_2021/aermod_run1_point_YYYYMMDD_hrHH_edf_sensors.inp
aermod_run_2021/run1_point_YYYYMMDD_hrHH_edf_sensors.post
aermod_run_2021/run1_point_YYYYMMDD_hrHH_edf_sensors.sum
```

Created:

```text
generate_edf_aermod_scenarios_2021.py
collect_edf_aermod_results_2021.py
run_edf_aermod_scenarios_2021.py
```

Generated EDF sensor receptor files:

```text
aermod_run_2021/receptors_edf_sensors_2021.rou
aermod_run_2021/receptors_edf_sensors_2021_map.csv
```

The receptor file contains 11 coordinate-resolved EDF sensor sites in flat-terrain AERMAP/AERMOD `DISCCART` format.

Generated scenario/comparison files:

```text
outputs/edf_aermod_hourly_scenarios_2021.csv
outputs/edf_aermod_compare_template_2021.csv
outputs/edf_aermod_modeled_sensor_results_2021.csv
outputs/edf_aermod_hourly_run_status_2021.csv
outputs/edf_aermod_compare_2021.csv
```

Scenario generation counts:

```text
EDF sensor receptors: 11
Unique EDF/AERMOD hourly scenarios: 8,581
EDF sensor site-hour comparison rows: 77,878
```

Each scenario row includes:

```text
reading_datetime
aermod_date
aermod_hour
scenario_id
stamp
aermod_input
aermod_output
aermod_postfile
aermod_sumfile
run_command
```

Ran one EDF-sensor scenario:

```bash
python run_aermod_hour_2021.py 2021-01-01 1 --sources full --receptors edf_sensors --run
```

Result:

```text
0 fatal errors
25 warnings
1 hour processed
0 calm hours
0 missing hours
AERMOD finishes successfully
```

The warnings are the existing `SO W320` source parameter warnings for stack velocity/diameter, not scenario alignment failures.

Collector result after the first EDF-sensor hourly scenario:

```text
Scenarios with parsed postfiles: 1
Modeled receptor-result rows parsed: 11
Comparison rows with AERMOD result: 6 of 77,878
```

Only 6 comparison rows were filled for the first hour because only 6 coordinate-matched sensors had valid EDF benzene readings for `2021-01-01 00:00`.

Dry-run test for the batch runner:

```bash
python run_edf_aermod_scenarios_2021.py --limit 3 --dry-run
```

Result:

```text
SKIP existing EDF2021_00001
RUN EDF2021_00002 ...
RUN EDF2021_00003 ...
attempted=2 skipped=1 failed=0
```

Use this to run aligned hourly scenarios in batches:

```bash
python run_edf_aermod_scenarios_2021.py --start 1 --limit 100
python collect_edf_aermod_results_2021.py
```

The collector can be rerun after any batch to refresh:

```text
outputs/edf_aermod_compare_2021.csv
```

## 2021 All-Sector Status Clarification

The 2021 emissions extraction is all-sector, but the current runnable AERMOD setup is not all-sector yet.

Extracted 2021 benzene inventory products:

```text
point nonEGU:  3,285 rows, 259.231414 tons/year
point oil/gas:   156 rows,   6.165912 tons/year
nonpoint:        562 rows,  99.000586 tons/year
on-road:         849 rows, 155.288749 tons/year
```

Current 2021 AERMOD Run 1 source file:

```text
aermod_run_2021/run1_point_sources_2021.so
```

This contains only the point-ready stack subset:

```text
point nonEGU point-ready: 2,607 rows, 169.032687 tons/year
point oil/gas point-ready: 135 rows,   5.774412 tons/year
combined Run 1 modeled:   2,742 rows, 174.807099 tons/year
```

Sectors not yet represented in AERMOD:

```text
point nonEGU fugitive pending: 678 rows, 90.198727 tons/year
point oil/gas fugitive pending: 21 rows,  0.391500 tons/year
nonpoint:                       562 rows, 99.000586 tons/year
on-road:                        849 rows,155.288749 tons/year
```

The `--sources full` option in `run_aermod_hour_2021.py` means full point-ready source file, not full all-sector benzene. A Run 2 source-pathway generator is still needed for fugitive, nonpoint, and on-road sources before sensor comparisons can be called all-source.

## 2021 Run 2 All-Sector Screening Package

Created:

```text
build_run2_all_sources_2021.py
aermod_run_2021/run2_all_sources_2021.so
aermod_run_2021/run2_all_sources_2021_smoke.so
aermod_run_2021/run2_all_source_map_2021.csv
aermod_run_2021/aermod_run2_all_full_2021.inp
aermod_run_2021/aermod_run2_all_smoke_2021.inp
aermod_run_2021/aermod_run2_all_smoke_20210101_hr01.inp
```

Run 2 source representation:

```text
POINT:  point-ready stack sources
VOLUME: fugitive pending point sources, using fugitive height/width/length dimensions
AREA:   county-area proxy sources for nonpoint and on-road sectors
```

Run 2 represented 100% of the extracted 2021 benzene inventory mass:

```text
POINT:  2,742 sources, 174.807099 tons/year
VOLUME:   699 sources,  90.590227 tons/year
AREA:       6 sources, 254.289335 tons/year
TOTAL:  3,447 sources, 519.686661 tons/year
```

The six `AREA` sources are screening proxies:

```text
nonpoint by county: 3 area sources
on-road by county:  3 area sources
```

They preserve county-sector annual mass but do not yet use true census tract polygons, facility footprints, roadway links, `RLINE`, or `AREALINE` geometry.

Updated `run_aermod_hour_2021.py` source options:

```text
full               Run 1 point-ready stacks, legacy alias
point_ready_full   Run 1 point-ready stacks, explicit alias
smoke              Run 1 point-ready smoke subset
run2_all           Run 2 all-sector screening source file
run2_smoke         Run 2 smoke subset
```

Validated Run 2 with a one-hour smoke run:

```bash
python run_aermod_hour_2021.py 2021-01-01 1 --sources run2_smoke --receptors smoke --run
```

Result:

```text
0 fatal errors
12 warnings
1 hour processed
0 calm hours
0 missing hours
AERMOD finishes successfully
20 receptor rows written to run2_all_smoke20_20210101_hr01.post
```

The warnings are `SO W320 APARM` warnings for large county-area proxy dimensions (`XINIT`/`YINIT`), expected for the interim county-area representation.

Updated the Run 2 annual control files to also write hourly output:

```text
aermod_run_2021/aermod_run2_all_full_2021.inp
aermod_run_2021/aermod_run2_all_smoke_2021.inp
```

Both now use:

```text
AVERTIME 1 ANNUAL
```

Full Run 2 outputs:

```text
run2_all_hourly_2021.post
run2_all_annual_2021.plt
run2_all_annual_2021.post
run2_all_summary_2021.sum
```

Smoke Run 2 outputs:

```text
run2_smoke_hourly_2021.post
run2_smoke_annual_2021.plt
run2_smoke_annual_2021.post
run2_smoke_summary_2021.sum
```

The generator `build_run2_all_sources_2021.py` was updated too, so regenerating Run 2 preserves these hourly output settings.

## 2021 EDF Sensor Validation - AERMOD Only

Created and ran:

```text
validate_aermod_2021_sensors.py
aermod_run_2021/aermod_run1_point_edf_sensors_2021.inp
aermod_run_2021/aermod_run2_all_edf_sensors_2021.inp
aermod_run_2021/run1_point_edf_sensors_hourly_2021.post
aermod_run_2021/run2_all_edf_sensors_hourly_2021.post
```

Both AERMOD configurations completed full-year hourly sensor-receptor runs for 2021.

Validation outputs:

```text
outputs/aermod_2021_sensor_validation_compare.csv
outputs/aermod_2021_sensor_validation_overall_metrics.csv
outputs/aermod_2021_sensor_validation_sensor_metrics.csv
outputs/aermod_2021_sensor_validation_calm_analysis.csv
outputs/aermod_2021_sensor_validation_dropout_summary.csv
outputs/aermod_2021_sensor_validation_run_status.csv
outputs/aermod_2021_sensor_hourly_modeled.csv
```

Dropout summary:

```text
included:                   77,878 rows, 8,581 unique hours
missing sensor reading:     18,316 rows
missing sensor coordinates:  8,760 rows
missing met hour:              166 rows
```

Included calm-hour readings:

```text
6,394 sensor-hour rows across 786 calm hours
observed mean during calm rows: 2.836633 ug/m3
observed p95 during calm rows:  8.976484 ug/m3
AERMOD predicted zero for all calm rows in both Run 1 and Run 2
```

Overall all-row metrics:

```text
Run 1 point: mean obs 1.429175 ug/m3, mean pred 0.049670 ug/m3, FB 1.865652, FAC2 0.023254, r 0.124333
Run 2 all:   mean obs 1.429175 ug/m3, mean pred 0.104062 ug/m3, FB 1.728516, FAC2 0.078097, r 0.104818
```

Run 2 increases mean predicted concentration relative to Run 1, but both configurations strongly underpredict EDF sensor observations. Calm-hour zeroing is a major validation finding, not a nuisance filter.

## Baseline v0 Freeze and Troubleshooting Matrix

Created a frozen baseline snapshot before making new diagnostic changes:

```text
baseline_v0/
baseline_v0/outputs/
baseline_v0/aermod_run_2021/
baseline_v0/loocv_outputs/
```

The snapshot preserves current Run 1 and Run 2 EDF-sensor validation tables, AERMOD controls, outputs, hourly POSTFILEs, source maps, and LOOCV scalar-correction outputs.

Locked baseline metrics:

```text
Run 1 all rows: mean pred 0.049670 ug/m3, mean obs 1.429175 ug/m3, FAC2 0.023254, Pearson r 0.124333
Run 2 all rows: mean pred 0.104062 ug/m3, mean obs 1.429175 ug/m3, FAC2 0.078097, Pearson r 0.104818
Run 2 non-calm: mean pred 0.113370 ug/m3, mean obs 1.303283 ug/m3, FAC2 0.085082, Pearson r 0.161412, NMB -0.913012
```

Created:

```text
troubleshooting.md
baseline_v0/README.md
```

The troubleshooting ledger initializes the E0-E10 controlled experiment matrix and records the ordered checks for inputs, geometry, meteorology, source apportionment, background handling, STEERS events, and AERMOD structural limitations.

Started the first post-baseline diagnostic:

```text
run_run1_srcgroup_diagnostic_2021.py
```

This script ranks the top 20 Run 1 point-source facilities by annual benzene tons/year, writes per-facility `SRCGROUP` definitions, runs Run 1 against the 11 EDF sensor receptors, writes one hourly POSTFILE for total point-source concentration plus one per facility group, parses source-group contributions, builds sensor dominance summaries, and makes daily sensor plots of observed EDF benzene vs total Run 1 prediction vs the dominant facility group.

E2 Run 1 + top-20 `SRCGROUP` diagnostic completed successfully:

```text
input:    aermod_run_2021/aermod_run1_point_edf_sensors_srcgroups_2021.inp
output:   aermod_run_2021/aermod_run1_point_edf_sensors_srcgroups_2021.out
postfiles: 21 hourly POSTFILE streams
runtime: 255.5 seconds
fatal errors: 0
warnings: 38
hours processed: 8,760
calm hours: 805
missing hours: 293
```

Generated:

```text
outputs/run1_top20_benzene_facilities_2021.csv
outputs/run1_top20_facility_srcgroup_members_2021.csv
outputs/run1_point_srcgroup_hourly_contrib_2021.csv
outputs/run1_point_srcgroup_sensor_dominance_2021.csv
outputs/run1_point_srcgroup_total_metrics_2021.csv
outputs/plots/run1_srcgroups/
```

The `SRCGROUP ALL` totals exactly reproduce baseline Run 1, confirming that the source-group diagnostic changed attribution only:

```text
E2 all rows:     mean pred 0.049670, mean obs 1.429175, FAC2 0.023254, Pearson r 0.124333, NMB -0.965246
E2 non-calm:     mean pred 0.054113, mean obs 1.303283, FAC2 0.025334, Pearson r 0.184109, NMB -0.958480
```

Dominant top-20 facility groups by sensor:

```text
Channelview: FAC002 CHANNELVIEW PLANT, 40.0% of mean Run 1 total
Channelview Drive Water Tower: FAC005 DEER PARK TERMINAL, 24.7%
Galena Park: FAC016 GALENA PARK TERMINAL, 65.3%
Houston Milby Park: FAC019 HOUSTON REFINING, 11.4%
Wallisville Road: FAC006 BAYTOWN REFINERY, 15.5%
HRM-3 Haden Road: FAC008 DEER PARK CHEMICALS, 12.3%
HRM-7 W Baytown: FAC011 BAYTOWN OLEFINS PLANT, 27.8%
Lynchburg Ferry: FAC004 DEER PARK TERMINAL, 25.4%
Clinton: FAC016 GALENA PARK TERMINAL, 19.9%
Deer Park 2: FAC008 DEER PARK CHEMICALS, 18.3%
Cesar Chavez: FAC019 HOUSTON REFINING, 11.5%
```

Started STEERS event collection targeting by creating:

```text
build_steers_collection_targets_2021.py
outputs/steers_collection_targets_2021.csv
```

The target queue crosses the five worst Run 2 KHOU sensors by Pearson/FAC2 with nearby top-20 benzene facilities and flags whether the facility is also that sensor's E2 dominant top-20 group.

## E3 Top-20 Isolation

Created and ran:

```text
build_run1_top20_isolation_2021.py
outputs/run1_top20_isolation_by_sensor_2021.csv
```

The script sums `FAC001` through `FAC020` from the E2 `SRCGROUP` hourly contribution file and divides by `SRCGROUP ALL` at each EDF sensor. This gives the top-20-only fraction without rerunning AERMOD.

Top-20 fraction of total Run 1 modeled concentration:

```text
Wallisville Road: 0.914
Channelview: 0.913
Channelview Drive Water Tower: 0.905
Lynchburg Ferry: 0.904
HRM-7 W Baytown: 0.890
Galena Park: 0.844
Deer Park 2: 0.840
HRM-3 Haden Road: 0.719
Cesar Chavez: 0.583
Clinton: 0.515
Houston Milby Park: 0.384
```

Decision from E3: proceed to STEERS collection before stack QA. The near-field Ship Channel sensors are dominated by the top-20 facilities, so episodic event data from those facilities can plausibly affect temporal validation. Houston Milby Park, Clinton, and Cesar Chavez appear more transported/background or diffuse-source influenced and should be secondary for the first STEERS pass.

## STEERS Bulk Download Attempt

Read the required project state files and printed the top-20 facility list plus ID-like columns from `outputs/steers_collection_targets_2021.csv`.

Important finding:

```text
steers_collection_targets_2021.csv has no RN numbers and no TCEQ regulated entity IDs.
Available facility fields are srcgroup, NEI facility_id, and facility_name.
```

Attempted the requested TCEQ STEERS bulk/event pages:

```text
HTTP 404 https://www.tceq.texas.gov/assets/public/compliance/monops/air/qmbact/qmbact.html
HTTP 404 https://www.tceq.texas.gov/compliance/monops/air/emission_event_air.html
HTTP 200 https://www2.tceq.texas.gov/oce/eer/
```

Saved response captures under:

```text
downloads_steers_2021/qmbact.html
downloads_steers_2021/emission_event_air.html
downloads_steers_2021/eer_search.html
```

Stopped before parsing or HOUREMIS generation because the requested bulk quarterly files were not reachable, and RN numbers are not present locally. No STEERS event records, benzene masses, or HOUREMIS files were fabricated.

## FRS API Facility Crosswalk

Stopped manual TCEQ page matching after FAC016 ambiguity proved unreliable. Created and ran:

```text
frs_crosswalk_from_eis.py
outputs/frs_eis_top20_raw.json
outputs/frs_top20_rn_candidates.csv
facility_crosswalk.csv
```

The script queries EPA FRS `get_facilities` using each top-20 NEI/EIS facility ID as `pgm_sys_id` with `pgm_sys_acrnm=EIS`, then extracts linked `TX-TCEQ ACR` program IDs as RN candidates.

Result summary:

```text
single_rn: 1 facility
multiple_rn_candidates: 11 facilities
no_tceq_rn in FRS API result: 8 facilities
```

Important correction: the previous manual coordinate/address match for FAC016 should not be used as the authoritative crosswalk. The FRS API links NEI/EIS `3737711` to FRS registry `110037844376`, facility `KM LIQUIDS TERMINALS LP`, address `906 CLINTON DR`, and RN candidates `RN100237452; RN101921781; RN103019691; RN104722525; RN105177414; RN105534648`.

## Final STEERS RN Crosswalk

Created and ran:

```text
resolve_steers_rn_crosswalk.py
outputs/frs_rn_coordinate_raw.json
outputs/frs_rn_coordinate_candidates.csv
outputs/steers_rn_crosswalk_final.csv
facility_crosswalk.csv
```

The resolver queried EPA FRS by each candidate `TX-TCEQ ACR` RN and compared RN-level coordinates to the Run 1 NEI emission-weighted centroid for each top-20 facility. The final crosswalk preserves user-confirmed overrides for FAC002, FAC016, and FAC019.

Resolved or confirmed RN selections:

```text
FAC001 GALVESTON BAY REFINERY -> RN102532975
FAC002 CHANNELVIEW PLANT -> RN100633650
FAC003 DOW TEXAS OPERATIONS FREEPORT -> RN104542428
FAC004 DEER PARK TERMINAL -> RN100223007
FAC005 DEER PARK TERMINAL -> RN100210806
FAC006 BAYTOWN REFINERY -> RN105784532
FAC009 DEER PARK FACILITY -> RN100223007
FAC010 TEXAS CITY CHEMICAL PLANT -> RN104579487
FAC013 CHANNELVIEW COMPLEX -> RN100542281
FAC016 GALENA PARK TERMINAL -> RN100237452
FAC017 PASADENA PLANT -> RN100213958
FAC019 HOUSTON REFINING -> RN100218130
```

Eight top-20 facilities remain excluded from EER query for now because the FRS EIS lookup returned no linked TCEQ RN: FAC007, FAC008, FAC011, FAC012, FAC014, FAC015, FAC018, and FAC020.

Important caveat: coordinate distance alone can select an administratively odd RN label when a large complex has multiple linked RNs. FAC003 selected `RN104542428` (`THE DOW CHEMICAL COMPANY BORROW PIT`) by nearest coordinate, and FAC006 selected `RN105784532` (`EXXON MOBIL BAYTOWN REFINERY EAST PARKING LOT`). Treat these as coordinate-selected targets for EER lookup and verify report availability before HOUREMIS generation.

## EER 2021 Feasibility Check

Created and ran:

```text
build_eer_2021_event_summary.py
check_suspicious_eer_candidate_rns_2021.py
outputs/eer_2021_event_summary.csv
outputs/eer_2021_events_resolved_rns.csv
outputs/eer_2021_contaminants_resolved_rns.csv
outputs/eer_2021_suspicious_candidate_rn_check.csv
```

The public TCEQ Air Emission Event Report search is scriptable by RN and event-start date range. Search/detail HTML captures are saved under:

```text
downloads_steers_2021/eer_2021_resolved_rns/
```

The first selected RNs for FAC003 and FAC006 returned zero 2021 events, so their alternate candidate RNs were checked. The crosswalk was revised:

```text
FAC003 DOW TEXAS OPERATIONS FREEPORT: RN104542428 -> RN100225945
FAC006 BAYTOWN REFINERY: RN105784532 -> RN102579307
```

Final EER feasibility result across the 12 selected/confirmed RNs:

```text
60 events
8 of 12 facilities have at least one 2021 EER event
7 of 12 facilities have explicit benzene mass
6,030.2905 lb explicitly reported VOC
34,914.28962 lb explicitly reported benzene
1,969,567.54945 lb total reported contaminant mass
```

Interpretation: STEERS/EER is worth pursuing. This is not hundreds of events, but the explicit benzene mass is large enough to matter, especially at Dow Freeport, Baytown Refinery, Channelview Complex, Houston Refining, Texas City Chemical Plant, ITC Deer Park, and Galena Park Terminal.

## Pre-HOUREMIS Event Triage

Created and ran:

```text
analyze_dow_freeport_and_eer_inventory_2021.py
outputs/dow_freeport_sensor_attribution_2021.csv
outputs/eer_2021_benzene_event_inventory.csv
outputs/eer_2021_benzene_event_mass_ranking.csv
```

Dow Freeport has the largest explicit EER benzene mass, but FAC003 contributes little to the EDF Ship Channel sensor validation locations in baseline Run 1 attribution. Its maximum mean contribution fraction is only 0.0085 of total point-source modeled concentration, and only 0.0146 of top-20 modeled concentration. At Channelview, HRM-7, Channelview Drive Water Tower, Galena Park, and Lynchburg Ferry, FAC003 is only about 0.0015-0.0019 of total point-source concentration and ranks 16th-17th among the top-20 facilities.

Event mass is highly concentrated:

```text
12 events >= 100 lb benzene: 34,450.26862 lb
11 events 10-100 lb benzene: 450.36100 lb
37 events <10 lb benzene: 13.66000 lb
Top 2 events: 81.99% of benzene mass
Top 10 events: 97.62% of benzene mass
```

Decision: for EDF validation, do not let Dow Freeport's large event mass dominate the next experiment design. The first event-augmented AERMOD test should prioritize Ship Channel-relevant episodic sources (`FAC006` Baytown Refinery, `FAC013` Channelview Complex, `FAC019` Houston Refining, plus local smaller events at `FAC005`/`FAC016` if easy). Dow can be included in a sensitivity run, but it is unlikely to explain the core Channelview/Galena Park/HRM validation gap by itself.

## Event-Augmented AERMOD H0/H1/H2 Validation

Created and ran:

```text
build_event_houremis_scenarios_2021.py
validate_event_augmented_aermod_2021.py
```

Outputs:

```text
aermod_run_2021/houremis/h1_shipchannel_explicit_benzene_2021.hre
aermod_run_2021/houremis/h2_shipchannel_plus_dow_explicit_benzene_2021.hre
aermod_run_2021/aermod_h1_shipchannel_events_edf_sensors_2021.inp
aermod_run_2021/aermod_h2_shipchannel_plus_dow_events_edf_sensors_2021.inp
outputs/event_augmented_houremis_summary_2021.csv
outputs/event_augmented_houremis_event_allocation_2021.csv
outputs/event_augmented_aermod_compare_2021.csv
outputs/event_augmented_aermod_overall_metrics_2021.csv
outputs/event_augmented_aermod_sensor_metrics_2021.csv
outputs/event_augmented_aermod_selected_sensor_metrics_2021.csv
outputs/event_augmented_aermod_sensor_delta_summary_2021.csv
```

Scenarios:

| Scenario | Facilities | Explicit benzene events | 2021 event mass used |
| --- | --- | ---: | ---: |
| H0 | baseline Run 1 point sources | 0 | 0 lb |
| H1 | FAC006 Baytown Refinery, FAC013 Channelview Complex, FAC019 Houston Refining, FAC016 Galena Park Terminal | 17 | 4,628.9117 lb |
| H2 | H1 plus FAC003 Dow Freeport sensitivity | 25 | 34,546.7117 lb |

Both H1 and H2 smoke tests finished with 0 fatal errors, then full-year EDF sensor runs finished with 0 fatal errors. Each full postfile has 96,368 lines, matching the H0 baseline postfile.

Overall non-calm validation:

| Scenario | Mean pred ug/m3 | NMB | FAC2 | Pearson r | Spearman rho | Peak capture |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| H0 baseline point | 0.054113 | -0.958480 | 0.025334 | 0.184109 | 0.400479 | 0.208032 |
| H1 Ship Channel events | 0.054651 | -0.958067 | 0.025740 | 0.183175 | 0.400783 | 0.210336 |
| H2 Ship Channel + Dow | 0.054780 | -0.957968 | 0.025782 | 0.183265 | 0.400823 | 0.211982 |

Interpretation: explicit 2021 EER benzene events slightly improve mean magnitude, FAC2, Spearman, and peak capture, but the changes are tiny. Pearson correlation does not improve; H1 is slightly lower than H0 and H2 remains below H0 in the all-sensor non-calm comparison. The central hypothesis that missing EER/STEERS episodic benzene mass explains the AERMOD timing failure is not supported by this first experiment.

Site-level notes:

| Sensor | Main H1/H2 result |
| --- | --- |
| Channelview | Pearson improves from 0.0919 to 0.0955 in H1 and 0.0971 in H2, but magnitude remains ~96% low. |
| Channelview Drive Water Tower | Essentially unchanged; Pearson remains ~0.010. |
| Galena Park | Essentially unchanged; Pearson remains ~0.270 and Spearman slightly decreases. |
| HRM-7 W Baytown | Small useful improvement: Pearson 0.0504 to 0.0530/0.0533, peak capture 0.0612 to 0.0826/0.0856. |
| Lynchburg Ferry | Small improvement in Pearson and peak capture, but still strongly low-biased. |
| Houston Milby Park | Essentially unchanged, consistent with it being background/diffuse rather than point-event dominated. |

Event concentration increments were small in mean terms. H1 added only 0.00152 ug/m3 on average at Channelview and HRM-7, 0.00049 ug/m3 at Lynchburg Ferry, 0.00016 ug/m3 at Galena Park, and 0.00010 ug/m3 at Milby Park. H2/Dow added very little mean concentration at Ship Channel sensors, confirming the earlier attribution triage.

Decision: do not prioritize a broader HOUREMIS build from VOC-only EER records unless defensible benzene speciation factors are available. The next likely bottleneck is meteorology/sub-hourly transport and/or nonpoint/fugitive spatial allocation, not missing explicit EER benzene events alone.
