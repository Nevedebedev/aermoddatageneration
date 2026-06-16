from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
DOWNLOADS = WORKSPACE / "downloads_2021"
TARGET_FIPS = {"48201", "48167", "48039"}
BENZENE_HAP = "71432"


POINT_ZIP = DOWNLOADS / "point_inventory_2021hb_24may2024.zip"
NONPOINT_ZIP = DOWNLOADS / "nonpoint_inventory_2021hb_20may2026.zip"
ONROAD_ZIP = DOWNLOADS / "onroad_emissions_SMOKE-MOVES_FF10_2021hb_26mar2024.zip"


POINT_NONEGU_MEMBERS = [
    "2021hb_cb6_21k/inputs/ptnonipm/nonegu_norailyard_2021_POINT_20240502_17may2024_v0.csv",
]

POINT_OILGAS_MEMBERS = [
    "2021hb_cb6_21k/inputs/pt_oilgas/cy2020_proj2021_oilgas_2021_POINT_20240502_17may2024_v0.csv",
    "2021hb_cb6_21k/inputs/pt_oilgas/cy2021_oilgas_2021_POINT_20240502_17may2024_v0.csv",
]

NONPOINT_MEMBERS = [
    "2021hb_cb6_21k/inputs/afdust/2021hb_proj_afdust_2020NEI_NONPOINT_20230222_01dec2023_v0.csv",
    "2021hb_cb6_21k/inputs/livestock/livestock_2021hb_FEM_monthly_19jan2024_v0.csv",
    "2021hb_cb6_21k/inputs/livestock/2021hb_proj_nonFEM_livestock_2020NEI_NONPOINT_20230222_monthly_22jan2024_v0.csv",
    "2021hb_cb6_21k/inputs/nonpt/2020NEI_NONPOINT_20230222_18jan2024_nf_v3.csv",
    "2021hb_cb6_21k/inputs/np_oilgas/2021hb_np_oilgas_18apr2024_nf_v3.csv",
    "2021hb_cb6_21k/inputs/np_oilgas/2021hb_np_oilgas_abandoned_wells_13nov2023_nf_v2.csv",
    "2021hb_cb6_21k/inputs/np_oilgas/2021hb_np_oilgas_blowdown_pigging_18apr2024_nf_v1.csv",
    "2021hb_cb6_21k/inputs/np_oilgas/2021hb_np_oilgas_Colorado_exploration_production_18apr2024_v0.csv",
    "2021hb_cb6_21k/inputs/np_oilgas/2021hb_proj_np_oilgas_2020NEI_NONPOINT_20230222_6states_production_18apr2024_nf_v2.csv",
    "2021hb_cb6_21k/inputs/np_solvents/np_solvents_2020NEI_NONPOINT_20230222_carry_forward_21nov2023_v0.csv",
    "2021hb_cb6_21k/inputs/np_solvents/VCPy_solvents_2021_wPSS_21nov2023_nf_v2.csv",
    "2021hb_cb6_21k/inputs/rail/2021hb_proj_rail_2020NEI_NONPOINT_20230222_newHAPaug_23apr2024_v0.csv",
    "2021hb_cb6_21k/inputs/rwc/2021hb_proj_rwc_2020NEI_NONPOINT_20230222_18jan2024_nf_v1.csv",
    "2021hb_cb6_21k/inputs/livestock/livestock_2021hb_daily_prevdec_29jan2024_v0.csv",
    "2021hb_cb6_21k/inputs/livestock/livestock_2021hb_FEM_daily_19jan2024_v0.csv",
    "2021hb_cb6_21k/inputs/livestock/livestock_2021hb_nonFEM_daily_29jan2024_v0.csv",
]

ONROAD_MEMBERS = [
    "2021hb_cb6_21k/inputs/onroad/2021hb_onroad_SMOKE_MOVES_MOVES4_hapcap_04dec2023_v0.csv",
]


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    return df


def find_fips_col(columns: list[str]) -> str | None:
    return next((c for c in columns if "fips" in c or "region_cd" in c), None)


def find_poll_col(columns: list[str]) -> str | None:
    if "poll" in columns:
        return "poll"
    return next((c for c in columns if c in {"hap", "hap_cd", "pollutant", "pollutant_cd"}), None)


def source_label(member: str) -> str:
    path = Path(member)
    return f"{path.parent.name}/{path.name}"


def iter_filtered_from_zip(zip_path: Path, members: list[str], label: str) -> pd.DataFrame:
    if not zip_path.exists():
        raise FileNotFoundError(zip_path)

    filtered_parts: list[pd.DataFrame] = []
    total_kept = 0

    print(f"\n=== {label} ===")
    print(f"Archive: {zip_path.relative_to(WORKSPACE)}")
    print(f"Scanning {len(members)} member file(s)")

    with ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        missing = [member for member in members if member not in names]
        if missing:
            raise FileNotFoundError(f"{zip_path.name} missing members: {missing}")

        for member in members:
            kept = 0
            print(f"  -> {member}")
            with zf.open(member) as fh:
                for chunk in pd.read_csv(
                    fh,
                    chunksize=500_000,
                    dtype=str,
                    low_memory=False,
                    comment="#",
                ):
                    normalize_columns(chunk)
                    fips_col = find_fips_col(chunk.columns.tolist())
                    poll_col = find_poll_col(chunk.columns.tolist())
                    if not fips_col or not poll_col:
                        continue

                    mask = (
                        chunk[fips_col].astype(str).str.zfill(5).isin(TARGET_FIPS)
                        & (chunk[poll_col].astype(str).str.strip() == BENZENE_HAP)
                    )
                    filtered = chunk.loc[mask].copy()
                    if len(filtered):
                        filtered["source_archive"] = zip_path.name
                        filtered["source_member"] = member
                        filtered["source_file"] = source_label(member)
                        filtered_parts.append(filtered)
                        kept += len(filtered)
                        total_kept += len(filtered)
            print(f"     kept {kept:,} rows")

    if not filtered_parts:
        raise SystemExit(f"No benzene rows found for {label}")

    result = pd.concat(filtered_parts, ignore_index=True)
    print(f"Total kept for {label}: {total_kept:,} rows")
    return result


def save_result(df: pd.DataFrame, output_name: str) -> None:
    OUTPUTS.mkdir(exist_ok=True)
    output_path = OUTPUTS / output_name
    df.to_parquet(output_path, index=False, engine="fastparquet")

    fips_col = find_fips_col(df.columns.tolist())
    ann_col = next((c for c in df.columns if "ann" in c and ("val" in c or "emis" in c)), None)
    total = pd.to_numeric(df[ann_col], errors="coerce").fillna(0).sum() if ann_col else 0.0
    counties = sorted(df[fips_col].astype(str).str.zfill(5).unique().tolist()) if fips_col else []

    print(f"Saved {len(df):,} rows to {output_path.relative_to(WORKSPACE)}")
    print(f"Counties: {counties}")
    print(f"Annual benzene total: {total:.6f} tons/year")


def main() -> None:
    nonegu = iter_filtered_from_zip(
        POINT_ZIP,
        POINT_NONEGU_MEMBERS,
        "2021 point nonEGU benzene extraction",
    )
    save_result(nonegu, "point_nonegu_benzene_HGB_2021.parquet")

    oilgas = iter_filtered_from_zip(
        POINT_ZIP,
        POINT_OILGAS_MEMBERS,
        "2021 point oil/gas benzene extraction",
    )
    save_result(oilgas, "point_oilgas_benzene_HGB_2021.parquet")

    nonpoint = iter_filtered_from_zip(
        NONPOINT_ZIP,
        NONPOINT_MEMBERS,
        "2021 nonpoint benzene extraction",
    )
    save_result(nonpoint, "nonpoint_benzene_HGB_2021.parquet")

    onroad = iter_filtered_from_zip(
        ONROAD_ZIP,
        ONROAD_MEMBERS,
        "2021 on-road benzene extraction",
    )
    save_result(onroad, "onroad_benzene_HGB_2021.parquet")


if __name__ == "__main__":
    main()
