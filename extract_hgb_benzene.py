from __future__ import annotations

from pathlib import Path

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
TARGET_FIPS = {"48201", "48167", "48039"}
BENZENE_HAP = "71432"


def find_fips_col(columns: list[str]) -> str | None:
    return next((c for c in columns if "fips" in c or "region_cd" in c), None)


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    return df


def extract_filtered_rows(input_paths: list[Path], output_path: Path, label: str) -> None:
    OUTPUTS.mkdir(exist_ok=True)
    filtered_parts: list[pd.DataFrame] = []
    total_rows = 0

    print(f"\n=== {label} ===")
    print(f"Scanning {len(input_paths)} file(s)")

    for path in input_paths:
        print(f"  -> {path.relative_to(WORKSPACE)}")
        file_rows = 0
        for chunk in pd.read_csv(
            path,
            chunksize=250_000,
            dtype=str,
            low_memory=False,
            comment="#",
        ):
            normalize_columns(chunk)
            fips_col = find_fips_col(chunk.columns.tolist())
            if not fips_col or "poll" not in chunk.columns:
                continue
            mask = (
                chunk[fips_col].astype(str).str.zfill(5).isin(TARGET_FIPS)
                & (chunk["poll"].astype(str).str.strip() == BENZENE_HAP)
            )
            filtered = chunk.loc[mask].copy()
            if len(filtered):
                filtered_parts.append(filtered)
                file_rows += len(filtered)
                total_rows += len(filtered)
        print(f"     kept {file_rows:,} rows")

    if not filtered_parts:
        raise SystemExit(f"No benzene rows found for {label}")

    result = pd.concat(filtered_parts, ignore_index=True)
    result.to_parquet(output_path, index=False, engine="fastparquet")

    ann_col = next((c for c in result.columns if "ann" in c and ("val" in c or "emis" in c)), None)
    total = pd.to_numeric(result[ann_col], errors="coerce").fillna(0).sum() if ann_col else 0
    counties = sorted(result[find_fips_col(result.columns.tolist())].astype(str).str.zfill(5).unique().tolist())

    print(f"Saved {total_rows:,} rows to {output_path.relative_to(WORKSPACE)}")
    print(f"Counties: {counties}")
    print(f"Annual benzene total: {total:.6f}")


def main() -> None:
    nonpoint_candidates = [
        WORKSPACE / "2022he_cb6_22m/inputs/nonpt/2022hc_proj_2020NEI_NONPOINT_20230222_05aug2025_nf_v4.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/np_solvents/np_solvents_2022v1_20240221_HAPs_31mar2025_nf_v2.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/np_oilgas/2022hc_np_oilgas_abandoned_wells_all_wHAPs_14jun2024_v0.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/np_oilgas/2022hc_proj_np_oilgas_2020NEI_NONPOINT_20230222_OK_WY_production_03apr2024_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/np_oilgas/2022hd_np_oilgas_OGTool_plusPA_29apr2025_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/np_oilgas/2022hd_np_oilgas_Colorado_22apr2025_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/np_oilgas/2022hd_np_oilgas_blowdown_pigging_23apr2025_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/openburn/openburn_2022hc_proj_2020NEI_NONPOINT_20230222_08apr2025_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/rwc/rwc_2022v2_platform_EPA_09apr2025_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/rwc/2022hd_from_rwc_2020NEI_NONPOINT_20230222_SLT_05aug2025_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/rail/2022v1_platform_rail_2022_04jun2024_nf_v1.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/afdust/2022hc_proj_afdust_2020NEI_NONPOINT_20230222_24apr2025_nf_v3.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/livestock/livestock_2022hd_daily_prevdec_31mar2025_v0.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/livestock/livestock_2022hd_FEM_daily_31mar2025_v0.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/livestock/livestock_2022hd_FEM_monthly_31mar2025_v0.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/livestock/2022hd_proj_nonFEM_livestock_2020NEI_NONPOINT_20230222_daily_31mar2025_v0.csv",
        WORKSPACE / "2022he_cb6_22m/inputs/livestock/2022hd_proj_nonFEM_livestock_2020NEI_NONPOINT_20230222_monthly_31mar2025_v0.csv",
    ]
    nonpoint_inputs = [path for path in nonpoint_candidates if path.exists()]

    onroad_inputs = [
        WORKSPACE / "2022hd_cb6_22m/inputs/onroad/2022hd_onroad_SMOKE_MOVES_MOVES5_FF10_HAPCAP_28may2025_v0.csv"
    ]

    extract_filtered_rows(nonpoint_inputs, OUTPUTS / "nonpoint_benzene_HGB.parquet", "Nonpoint benzene extraction")
    extract_filtered_rows(onroad_inputs, OUTPUTS / "onroad_benzene_HGB.parquet", "On-road benzene extraction")


if __name__ == "__main__":
    main()
