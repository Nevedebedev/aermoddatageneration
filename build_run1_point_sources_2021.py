from __future__ import annotations

from pathlib import Path

import pandas as pd
from pyproj import Transformer


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run_2021"

INPUTS = [
    ("nonegu", OUTPUTS / "point_nonegu_benzene_HGB_2021_AERMOD_point_ready.csv"),
    ("oilgas", OUTPUTS / "point_oilgas_benzene_HGB_2021_AERMOD_point_ready.csv"),
]

SOURCE_BLOCK = AERMOD_RUN / "run1_point_sources_2021.so"
SOURCE_SMOKE_BLOCK = AERMOD_RUN / "run1_point_sources_2021_smoke.so"
SOURCE_MAP = AERMOD_RUN / "run1_point_source_map_2021.csv"
RECEPTOR_SMOKE = AERMOD_RUN / "receptors_smoke.rou"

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
    out["run1_srcid"] = [f"Q{i:07d}" for i in range(1, len(out) + 1)]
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

    numeric_cols = ["longitude", "latitude", "stkhgt", "stkdiam", "stktemp", "stkvel", "emis_gps", "ann_value"]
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

    if df["run1_srcid"].str.len().gt(8).any():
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


def write_source_block(path: Path, df: pd.DataFrame) -> None:
    with path.open("w") as f:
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
        "source_file",
        "source_member",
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
    present = [col for col in cols if col in df.columns]
    df[present].to_csv(SOURCE_MAP, index=False)


def write_smoke_receptors() -> None:
    source = WORKSPACE / "aermap_run/aermap_receptors_flat.rou"
    lines = source.read_text().splitlines()
    header = [line for line in lines if not line.strip().startswith("RE DISCCART")]
    receptors = [line for line in lines if line.strip().startswith("RE DISCCART")][:20]
    RECEPTOR_SMOKE.write_text("\n".join(header + receptors) + "\n")


def write_control_files() -> None:
    common = """   MODELOPT CONC
   AVERTIME ANNUAL
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN"""

    full = f"""CO STARTING
   TITLEONE HGB benzene Run 1 - 2021 point sources only
   TITLETWO AERMOD 24142 full point-source run
{common}
CO FINISHED

SO STARTING
   INCLUDED {SOURCE_BLOCK.name}
   URBANSRC ALL
   SRCGROUP ALL
SO FINISHED

RE STARTING
   INCLUDED ../aermap_run/aermap_receptors_flat.rou
RE FINISHED

ME STARTING
   SURFFILE ../aermet_run_2021/houston_2021.sfc
   PROFFILE ../aermet_run_2021/houston_2021.pfl
   SURFDATA 722440 2021 KHOU
   UAIRDATA 72240 2021 LCH
   PROFBASE 0.0 METERS
ME FINISHED

OU STARTING
   PLOTFILE ANNUAL ALL run1_point_annual_2021.plt
   POSTFILE ANNUAL ALL PLOT run1_point_annual_2021.post
   SUMMFILE run1_point_summary_2021.sum
OU FINISHED
"""

    smoke = f"""CO STARTING
   TITLEONE HGB benzene Run 1 - 2021 smoke test
   TITLETWO 10 point sources and 20 receptors
{common}
CO FINISHED

SO STARTING
   INCLUDED {SOURCE_SMOKE_BLOCK.name}
   URBANSRC ALL
   SRCGROUP ALL
SO FINISHED

RE STARTING
   INCLUDED {RECEPTOR_SMOKE.name}
RE FINISHED

ME STARTING
   SURFFILE ../aermet_run_2021/houston_2021.sfc
   PROFFILE ../aermet_run_2021/houston_2021.pfl
   SURFDATA 722440 2021 KHOU
   UAIRDATA 72240 2021 LCH
   PROFBASE 0.0 METERS
ME FINISHED

OU STARTING
   PLOTFILE ANNUAL ALL smoke_annual_2021.plt
   POSTFILE ANNUAL ALL PLOT smoke_annual_2021.post
   SUMMFILE smoke_summary_2021.sum
OU FINISHED
"""

    (AERMOD_RUN / "aermod_run1_point_full_2021.inp").write_text(full)
    (AERMOD_RUN / "aermod_run1_point_smoke_2021.inp").write_text(smoke)


def main() -> None:
    AERMOD_RUN.mkdir(exist_ok=True)
    df = load_sources()
    validate(df)
    df = add_aermod_units(df)

    write_source_block(SOURCE_BLOCK, df)
    write_source_block(SOURCE_SMOKE_BLOCK, df.head(10))
    write_source_map(df)
    write_smoke_receptors()
    write_control_files()

    print(f"rows: {len(df)}")
    print(f"emissions_gps_total: {df['emis_gps'].sum():.9f}")
    print(f"tons_per_year_total: {df['ann_value'].sum():.9f}")
    print(f"source_block: {SOURCE_BLOCK}")
    print(f"source_map: {SOURCE_MAP}")
    print(f"smoke_source_block: {SOURCE_SMOKE_BLOCK}")
    print(f"smoke_receptors: {RECEPTOR_SMOKE}")
    print(f"full_input: {AERMOD_RUN / 'aermod_run1_point_full_2021.inp'}")
    print(f"smoke_input: {AERMOD_RUN / 'aermod_run1_point_smoke_2021.inp'}")


if __name__ == "__main__":
    main()
