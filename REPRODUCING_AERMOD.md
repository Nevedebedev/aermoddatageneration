# Reproducing the Houston Benzene AERMOD/PINN Data Build

This repository should contain the code, documentation, small provenance tables,
and run recipes. It should not contain the raw EPA inventories, full AERMOD work
folders, hourly outputs, shapefiles, model weights, or generated PINN arrays.

## What to Commit

Commit these because they are the source of truth for reproducing the work:

- Python workflow scripts at the repository root.
- `pinn_data/*.py`, because these generate the PINN-ready tables and scenarios.
- Documentation: `overview.md`, `progress.md`, `lessons.md`, `roadmap.md`,
  `troubleshooting.md`, and this file.
- Small provenance/crosswalk CSVs:
  - `facility_crosswalk.csv`
  - `top10_2021_benzene_emitters_for_cems.csv`
  - small validation metric summaries, if desired.
- AERMOD/AERMET control-file logic in the scripts that write `.inp` files.

## What Not to Commit

These are reproducible or external data and should stay out of normal Git:

- Raw EPA inventory zips and expanded platform folders:
  `downloads_2021/`, `inputs/`, `2022hd_cb6_22m/`, `2022he_cb6_22m/`.
- Raw meteorology archives and shapefiles:
  `met/`, `met_2021/`, `tiger_shapefiles/`.
- Generated AERMET/AERMOD run folders:
  `aermet_run_2021/`, `aermet_run_kgls_2021/`, `aermod_run_2021/`,
  `aermap_run/`.
- Derived result folders:
  `outputs/`, `loocv_outputs/`, `benchmark_outputs_curriculum_lowwind/`.
- PINN training arrays/packages:
  `pinn_data/scenarios_*`, `pinn_houston_2021*`.
- Model weights: `*.pth`.
- Binary tabular artifacts: `*.parquet`, `*.npz`, `*.npy`.

If a binary artifact must be shared, put it in a GitHub Release, an object store,
or Git LFS. Keep normal Git for text recipes and small audit outputs.

## Exact AERMOD Setup

The regulatory model chain used:

- AERMOD version 24142.
- AERMET version 24142.
- AERMAP version 24142-era executable/source.
- Native arm64 build on macOS using Homebrew `gfortran` 15.2.0.
- Compile flags used during the project:
  `-O2 -ffixed-line-length-none -ffree-line-length-none -frecord-marker=4`.

The executable paths in the working machine were:

```text
/Users/neevpratap/aermod_build/executables/aermod
/Users/neevpratap/aermod_build/executables/aermet
```

A future user does not need those exact absolute paths, but their `aermod` and
`aermet` executables must resolve on `PATH`, and they should confirm the version
banner is 24142 before running the scripts.

## External Inputs to Download

The workflow expects the user to obtain these external inputs locally:

- 2021 EPA emissions-platform inventories:
  - `downloads_2021/point_inventory_2021hb_24may2024.zip`
  - `downloads_2021/nonpoint_inventory_2021hb_20may2026.zip`
  - `downloads_2021/onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip`
- NOAA/NCEI 2021 ISD fixed-width surface data for KHOU:
  - `722440-12918-2021.gz`, decompressed/placed for AERMET as `KHOU_2021.ishd`.
- NOAA/NCEI 2021 ISD fixed-width surface data for KGLS if running the coastal
  sensitivity:
  - `722420-12923-2021.gz`, decompressed/placed as `KGLS_2021.ishd`.
- Lake Charles 2021 upper-air data, converted to AERMET-readable format by
  `convert_raob_2021.py` or `convert_raob_v2.py`.
- Census/TIGER block-group shapefiles for Harris, Galveston, and Brazoria
  counties if rebuilding receptors from scratch.
- EDF benzene sensor observations, if rebuilding validation tables.

## Rebuild Order

Run the scripts in this order from the repository root after placing the raw
downloads in the expected local paths.

```bash
python extract_hgb_benzene_2021.py
python qa_point_for_aermod_2021.py
python build_run1_point_sources_2021.py
python build_run2_all_sources_2021.py
```

Prepare meteorology with AERMET 24142:

```bash
python convert_raob_2021.py
# Then run AERMET stage 1 and stage 2 using the generated/checked control files.
```

Run AERMOD validation/scenario generation:

```bash
python validate_aermod_2021_sensors.py
python validate_aermod_kgls_2021_sensors.py
python compare_khou_kgls_ensemble_2021.py
```

Build the PINN staging tables and training scenarios:

```bash
python pinn_data/parse_aermet_sfc.py
python pinn_data/build_sensor_table.py
python pinn_data/build_source_table.py
python pinn_data/build_coordinate_frame.py
python pinn_data/build_pinn_dataset_aermod_only.py
```

The final AERMOD-only training package is regenerated at:

```text
pinn_houston_2021_aermod_only/
```

The actual training inputs are the compressed scenario arrays:

```text
pinn_houston_2021_aermod_only/scenarios_houston_2021/scenario_000001/collocation_points.npz
...
pinn_houston_2021_aermod_only/scenarios_houston_2021/scenario_000020/collocation_points.npz
```

Each `collocation_points.npz` contains float32 rows with columns:

```text
t, x, y, cx, cy, d, Q, u, v, kappa, phi
```

For the AERMOD-only package, `ic_points.npz` is intentionally empty. Sensor
observations are used for validation/staging, not as labels in that training
package.

## Small Outputs Worth Keeping

For readers who want confidence without rerunning the full chain, keep small
summary artifacts in the repo or attach them to a release:

- `facility_crosswalk.csv`
- `outputs/run1_top20_benzene_facilities_2021.csv`
- `outputs/aermod_2021_sensor_validation_overall_metrics.csv`
- `outputs/aermod_2021_sensor_validation_sensor_metrics.csv`
- `outputs/aermod_2021_sensor_validation_calm_analysis.csv`
- `pinn_data/scenario_row_counts_aermod_only.csv`

Do not commit the full hourly comparison CSVs unless using Git LFS or Releases.

## Expected PINN Dataset Check

The AERMOD-only build should produce:

- 20 scenario folders.
- 77,878 AERMOD-labeled rows per scenario.
- 0 sensor-labeled rows per scenario.
- About 1.56 million total AERMOD collocation rows.
- 11 float32 columns per row.

