from __future__ import annotations

from pathlib import Path

import pandas as pd
from pyproj import Transformer


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run"

INPUTS = [
    ("nonegu", OUTPUTS / "point_nonegu_benzene_HGB_AERMOD_point_ready.csv"),
    ("oilgas", OUTPUTS / "point_oilgas_benzene_HGB_AERMOD_point_ready.csv"),
]

SOURCE_BLOCK = AERMOD_RUN / "run1_point_sources.so"
SOURCE_MAP = AERMOD_RUN / "run1_point_source_map.csv"


FT_TO_M = 0.3048


def fahrenheit_to_kelvin(value: pd.Series) -> pd.Series:
    return (value - 32.0) * 5.0 / 9.0 + 273.15


def load_sources() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for sector, path in INPUTS:
        df = pd.read_csv(path)
        df["sector"] = sector
        df["input_file"] = path.name
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    out["run1_srcid"] = [f"P{i:07d}" for i in range(1, len(out) + 1)]
    return out


def validate(df: pd.DataFrame) -> None:
    required = [
        "run1_srcid",
        "aermod_srcid",
        "longitude",
        "latitude",
        "stkhgt",
        "stkdiam",
        "stktemp",
        "stkvel",
        "emis_gps",
    ]
    missing_cols = [col for col in required if col not in df.columns]
    if missing_cols:
        raise ValueError(f"Missing required columns: {missing_cols}")

    numeric_cols = ["longitude", "latitude", "stkhgt", "stkdiam", "stktemp", "stkvel", "emis_gps"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    bad = df[
        df[numeric_cols].isna().any(axis=1)
        | (df["emis_gps"] < 0)
        | (df["stkhgt"] <= 0)
        | (df["stkdiam"] <= 0)
        | (df["stktemp"] <= 0)
        | (df["stkvel"] <= 0)
    ]
    if len(bad):
        raise ValueError(f"Invalid point-source rows found: {len(bad)}")

    if df["run1_srcid"].duplicated().any():
        raise ValueError("Duplicate generated Run 1 source IDs")

    too_long = df[df["run1_srcid"].str.len() > 8]
    if len(too_long):
        raise ValueError("Generated Run 1 source IDs exceed 8 characters")


def add_aermod_units(df: pd.DataFrame) -> pd.DataFrame:
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:26915", always_xy=True)
    x, y = transformer.transform(df["longitude"].to_numpy(), df["latitude"].to_numpy())

    df = df.copy()
    df["utm_e_m"] = x
    df["utm_n_m"] = y
    df["src_elev_m"] = 0.0
    df["stkhgt_m"] = df["stkhgt"] * FT_TO_M
    df["stkdiam_m"] = df["stkdiam"] * FT_TO_M
    df["stktemp_k"] = fahrenheit_to_kelvin(df["stktemp"])
    df["stkvel_mps"] = df["stkvel"] * FT_TO_M
    return df


def write_source_block(df: pd.DataFrame) -> None:
    AERMOD_RUN.mkdir(exist_ok=True)
    with SOURCE_BLOCK.open("w") as f:
        f.write("SO ELEVUNIT METERS\n")
        for row in df.itertuples(index=False):
            f.write(
                f"SO LOCATION {row.run1_srcid:<8s} POINT "
                f"{row.utm_e_m:12.2f} {row.utm_n_m:12.2f} {row.src_elev_m:8.2f}\n"
            )
            f.write(
                f"SO SRCPARAM {row.run1_srcid:<8s} "
                f"{row.emis_gps:13.6E} {row.stkhgt_m:8.2f} "
                f"{row.stktemp_k:8.2f} {row.stkvel_mps:8.3f} {row.stkdiam_m:8.3f}\n"
            )


def write_source_map(df: pd.DataFrame) -> None:
    cols = [
        "run1_srcid",
        "sector",
        "input_file",
        "aermod_srcid",
        "facility_id",
        "facility_name",
        "region_cd",
        "erptype",
        "unit_id",
        "rel_point_id",
        "process_id",
        "scc",
        "poll",
        "longitude",
        "latitude",
        "utm_e_m",
        "utm_n_m",
        "src_elev_m",
        "ann_value",
        "emis_gps",
        "stkhgt",
        "stkhgt_m",
        "stkdiam",
        "stkdiam_m",
        "stktemp",
        "stktemp_k",
        "stkvel",
        "stkvel_mps",
    ]
    df[cols].to_csv(SOURCE_MAP, index=False)


def main() -> None:
    df = load_sources()
    validate(df)
    df = add_aermod_units(df)
    write_source_block(df)
    write_source_map(df)

    print(f"rows: {len(df)}")
    print(f"emissions_gps_total: {df['emis_gps'].sum():.9f}")
    print(f"tons_per_year_total: {df['ann_value'].sum():.9f}")
    print(f"source_block: {SOURCE_BLOCK}")
    print(f"source_map: {SOURCE_MAP}")


if __name__ == "__main__":
    main()

