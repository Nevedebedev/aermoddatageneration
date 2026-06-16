from __future__ import annotations

from pathlib import Path

import pandas as pd
from pyproj import Transformer


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run_2021"

POINT_READY_INPUTS = [
    ("point_nonegu", OUTPUTS / "point_nonegu_benzene_HGB_2021_AERMOD_point_ready.csv"),
    ("point_oilgas", OUTPUTS / "point_oilgas_benzene_HGB_2021_AERMOD_point_ready.csv"),
]

FUGITIVE_INPUTS = [
    ("fugitive_nonegu", OUTPUTS / "point_nonegu_benzene_HGB_2021_AERMOD_fugitive_pending.csv"),
    ("fugitive_oilgas", OUTPUTS / "point_oilgas_benzene_HGB_2021_AERMOD_fugitive_pending.csv"),
]

AREA_INPUTS = [
    ("nonpoint", OUTPUTS / "nonpoint_benzene_HGB_2021.parquet"),
    ("onroad", OUTPUTS / "onroad_benzene_HGB_2021.parquet"),
]

SOURCE_BLOCK = AERMOD_RUN / "run2_all_sources_2021.so"
SOURCE_SMOKE_BLOCK = AERMOD_RUN / "run2_all_sources_2021_smoke.so"
SOURCE_MAP = AERMOD_RUN / "run2_all_source_map_2021.csv"
RUN2_FULL_INP = AERMOD_RUN / "aermod_run2_all_full_2021.inp"
RUN2_SMOKE_INP = AERMOD_RUN / "aermod_run2_all_smoke_2021.inp"
RUN2_HOURLY_SMOKE_INP = AERMOD_RUN / "aermod_run2_all_smoke_20210101_hr01.inp"
RECEPTOR_SMOKE = AERMOD_RUN / "receptors_smoke.rou"

FT_TO_M = 0.3048
TONS_TO_GRAMS = 907_184.74
SECONDS_PER_YEAR = 31_536_000


def tons_per_year_to_gps(value: pd.Series) -> pd.Series:
    return pd.to_numeric(value, errors="coerce").fillna(0.0) * TONS_TO_GRAMS / SECONDS_PER_YEAR


def fahrenheit_to_kelvin(value: pd.Series) -> pd.Series:
    return (value - 32.0) * 5.0 / 9.0 + 273.15


def transformer() -> Transformer:
    return Transformer.from_crs("EPSG:4326", "EPSG:26915", always_xy=True)


def add_utm(df: pd.DataFrame, lon_col: str = "longitude", lat_col: str = "latitude") -> pd.DataFrame:
    xform = transformer()
    x, y = xform.transform(df[lon_col].to_numpy(), df[lat_col].to_numpy())
    out = df.copy()
    out["utm_e_m"] = x
    out["utm_n_m"] = y
    return out


def load_point_sources() -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for sector, path in POINT_READY_INPUTS:
        df = pd.read_csv(path)
        df["run2_sector"] = sector
        df["run2_source_type"] = "POINT"
        df["input_file"] = path.name
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["run2_srcid"] = [f"P{i:07d}" for i in range(1, len(df) + 1)]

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
        raise ValueError(f"Invalid point-ready rows: {len(bad)}")

    df = add_utm(df)
    df["src_elev_m"] = 0.0
    df["stkhgt_m"] = df["stkhgt"] * FT_TO_M
    df["stkdiam_m"] = df["stkdiam"] * FT_TO_M
    df["stktemp_k"] = fahrenheit_to_kelvin(df["stktemp"])
    df["stkvel_mps"] = df["stkvel"] * FT_TO_M
    return df


def load_fugitive_sources(start_index: int) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for sector, path in FUGITIVE_INPUTS:
        df = pd.read_csv(path)
        df["run2_sector"] = sector
        df["run2_source_type"] = "VOLUME"
        df["input_file"] = path.name
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["run2_srcid"] = [f"V{i:07d}" for i in range(start_index, start_index + len(df))]

    numeric_cols = [
        "longitude",
        "latitude",
        "ann_value",
        "emis_gps",
        "fug_height",
        "fug_width_xdim",
        "fug_length_ydim",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    bad = df[df[["longitude", "latitude", "ann_value", "emis_gps"]].isna().any(axis=1) | (df["emis_gps"] < 0)]
    if len(bad):
        raise ValueError(f"Invalid fugitive rows: {len(bad)}")

    # These are FF10-style dimensions in feet. Treat fugitives as ground-based
    # volume sources: release height at mid-height, sigma-y from equivalent
    # horizontal side length, and sigma-z from vertical dimension.
    df["fug_height"] = df["fug_height"].fillna(10.0).clip(lower=1.0)
    df["fug_width_xdim"] = df["fug_width_xdim"].fillna(50.0).clip(lower=1.0)
    df["fug_length_ydim"] = df["fug_length_ydim"].fillna(df["fug_width_xdim"]).clip(lower=1.0)

    df = add_utm(df)
    df["src_elev_m"] = 0.0
    df["release_hgt_m"] = (df["fug_height"] * FT_TO_M / 2.0).clip(lower=0.5)
    equiv_side_m = ((df["fug_width_xdim"] * df["fug_length_ydim"]) ** 0.5) * FT_TO_M
    df["syinit_m"] = (equiv_side_m / 4.3).clip(lower=0.1)
    df["szinit_m"] = (df["fug_height"] * FT_TO_M / 2.15).clip(lower=0.1)
    return df


def county_area_boxes() -> pd.DataFrame:
    receptors = pd.read_csv(OUTPUTS / "receptors_HGB_centroids.csv", dtype={"block_group_id": str})
    receptors["region_cd"] = receptors["block_group_id"].str[:5]
    receptors = receptors.rename(columns={"lon": "longitude", "lat": "latitude"})
    receptors = add_utm(receptors)

    rows = []
    for region_cd, grp in receptors.groupby("region_cd"):
        xmin, xmax = grp["utm_e_m"].min(), grp["utm_e_m"].max()
        ymin, ymax = grp["utm_n_m"].min(), grp["utm_n_m"].max()
        rows.append(
            {
                "region_cd": region_cd,
                "xmin": xmin,
                "ymin": ymin,
                "xdim_m": max(1_000.0, xmax - xmin),
                "ydim_m": max(1_000.0, ymax - ymin),
                "area_m2": max(1_000.0, xmax - xmin) * max(1_000.0, ymax - ymin),
            }
        )
    return pd.DataFrame(rows)


def load_area_proxy_sources(start_index: int) -> pd.DataFrame:
    boxes = county_area_boxes()
    frames: list[pd.DataFrame] = []
    idx = start_index

    for sector, path in AREA_INPUTS:
        df = pd.read_parquet(path, engine="fastparquet")
        df["ann_value"] = pd.to_numeric(df["ann_value"], errors="coerce").fillna(0.0)
        grouped = (
            df.groupby("region_cd", dropna=False)
            .agg(ann_value=("ann_value", "sum"), row_count=("ann_value", "size"))
            .reset_index()
        )
        grouped["run2_sector"] = sector
        grouped["run2_source_type"] = "AREA"
        grouped["input_file"] = path.name
        grouped = grouped.merge(boxes, on="region_cd", how="left")
        if grouped[["xmin", "ymin", "xdim_m", "ydim_m", "area_m2"]].isna().any(axis=None):
            missing = grouped[grouped["xmin"].isna()]["region_cd"].tolist()
            raise ValueError(f"No county receptor box for area proxy regions: {missing}")
        grouped["emis_gps"] = tons_per_year_to_gps(grouped["ann_value"])
        grouped["area_q_gps_m2"] = grouped["emis_gps"] / grouped["area_m2"]
        grouped["release_hgt_m"] = 0.0
        grouped["angle_deg"] = 0.0
        grouped["szinit_m"] = 0.0
        grouped["run2_srcid"] = [f"A{i:07d}" for i in range(idx, idx + len(grouped))]
        idx += len(grouped)
        frames.append(grouped)

    return pd.concat(frames, ignore_index=True)


def write_source_block(path: Path, point_df: pd.DataFrame, fug_df: pd.DataFrame, area_df: pd.DataFrame) -> None:
    with path.open("w") as f:
        f.write("SO ELEVUNIT METERS\n")

        for row in point_df.itertuples(index=False):
            f.write(
                f"SO LOCATION {row.run2_srcid:<8s} POINT "
                f"{row.utm_e_m:12.2f} {row.utm_n_m:12.2f} {row.src_elev_m:8.2f}\n"
            )
            f.write(
                f"SO SRCPARAM {row.run2_srcid:<8s} "
                f"{row.emis_gps:13.6E} {row.stkhgt_m:8.2f} "
                f"{row.stktemp_k:8.2f} {row.stkvel_mps:8.3f} {row.stkdiam_m:8.3f}\n"
            )

        for row in fug_df.itertuples(index=False):
            f.write(
                f"SO LOCATION {row.run2_srcid:<8s} VOLUME "
                f"{row.utm_e_m:12.2f} {row.utm_n_m:12.2f} {row.src_elev_m:8.2f}\n"
            )
            f.write(
                f"SO SRCPARAM {row.run2_srcid:<8s} "
                f"{row.emis_gps:13.6E} {row.release_hgt_m:8.2f} "
                f"{row.syinit_m:8.2f} {row.szinit_m:8.2f}\n"
            )

        for row in area_df.itertuples(index=False):
            f.write(
                f"SO LOCATION {row.run2_srcid:<8s} AREA "
                f"{row.xmin:12.2f} {row.ymin:12.2f} {0.0:8.2f}\n"
            )
            f.write(
                f"SO SRCPARAM {row.run2_srcid:<8s} "
                f"{row.area_q_gps_m2:13.6E} {row.release_hgt_m:8.2f} "
                f"{row.xdim_m:9.2f} {row.ydim_m:9.2f} {row.angle_deg:7.2f} {row.szinit_m:7.2f}\n"
            )


def write_source_map(point_df: pd.DataFrame, fug_df: pd.DataFrame, area_df: pd.DataFrame) -> None:
    point_cols = [
        "run2_srcid",
        "run2_sector",
        "run2_source_type",
        "input_file",
        "source_file",
        "facility_id",
        "facility_name",
        "region_cd",
        "scc",
        "longitude",
        "latitude",
        "utm_e_m",
        "utm_n_m",
        "ann_value",
        "emis_gps",
    ]
    fug_cols = point_cols + [
        "fug_height",
        "fug_width_xdim",
        "fug_length_ydim",
        "release_hgt_m",
        "syinit_m",
        "szinit_m",
    ]
    area_cols = [
        "run2_srcid",
        "run2_sector",
        "run2_source_type",
        "input_file",
        "region_cd",
        "row_count",
        "ann_value",
        "emis_gps",
        "area_q_gps_m2",
        "xmin",
        "ymin",
        "xdim_m",
        "ydim_m",
        "area_m2",
    ]

    point_map = point_df[[c for c in point_cols if c in point_df.columns]].copy()
    fug_map = fug_df[[c for c in fug_cols if c in fug_df.columns]].copy()
    area_map = area_df[[c for c in area_cols if c in area_df.columns]].copy()
    pd.concat([point_map, fug_map, area_map], ignore_index=True, sort=False).to_csv(SOURCE_MAP, index=False)


def write_smoke_receptors() -> None:
    source = WORKSPACE / "aermap_run/aermap_receptors_flat.rou"
    lines = source.read_text().splitlines()
    header = [line for line in lines if not line.strip().startswith("DISCCART")]
    receptors = [line for line in lines if line.strip().startswith("DISCCART")][:20]
    RECEPTOR_SMOKE.write_text("\n".join(header + receptors) + "\n")


def write_control_files() -> None:
    common = """   MODELOPT CONC
   AVERTIME 1 ANNUAL
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN"""

    full = f"""CO STARTING
   TITLEONE HGB benzene Run 2 - 2021 all-sector screening
   TITLETWO POINT + fugitive VOLUME + county AREA proxies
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
   POSTFILE 1 ALL PLOT run2_all_hourly_2021.post
   PLOTFILE ANNUAL ALL run2_all_annual_2021.plt
   POSTFILE ANNUAL ALL PLOT run2_all_annual_2021.post
   SUMMFILE run2_all_summary_2021.sum
OU FINISHED
"""

    smoke = f"""CO STARTING
   TITLEONE HGB benzene Run 2 - 2021 all-sector smoke
   TITLETWO 10 stack + 10 volume + all area proxies + 20 receptors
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
   POSTFILE 1 ALL PLOT run2_smoke_hourly_2021.post
   PLOTFILE ANNUAL ALL run2_smoke_annual_2021.plt
   POSTFILE ANNUAL ALL PLOT run2_smoke_annual_2021.post
   SUMMFILE run2_smoke_summary_2021.sum
OU FINISHED
"""

    hourly_smoke = f"""CO STARTING
   TITLEONE HGB benzene Run 2 - 2021 all-sector hourly smoke
   TITLETWO 10 stack + 10 volume + all area proxies + 20 receptors
   MODELOPT CONC
   AVERTIME 1
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN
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
   STARTEND 2021 01 01 01 2021 01 01 01
ME FINISHED

OU STARTING
   POSTFILE 1 ALL PLOT run2_smoke_20210101_hr01.post
   SUMMFILE run2_smoke_20210101_hr01.sum
OU FINISHED
"""

    RUN2_FULL_INP.write_text(full)
    RUN2_SMOKE_INP.write_text(smoke)
    RUN2_HOURLY_SMOKE_INP.write_text(hourly_smoke)


def main() -> None:
    AERMOD_RUN.mkdir(exist_ok=True)
    point_df = load_point_sources()
    fug_df = load_fugitive_sources(1)
    area_df = load_area_proxy_sources(1)

    write_source_block(SOURCE_BLOCK, point_df, fug_df, area_df)
    write_source_block(SOURCE_SMOKE_BLOCK, point_df.head(10), fug_df.head(10), area_df)
    write_source_map(point_df, fug_df, area_df)
    write_smoke_receptors()
    write_control_files()

    modeled_tpy = (
        point_df["ann_value"].sum()
        + fug_df["ann_value"].sum()
        + area_df["ann_value"].sum()
    )
    print(f"point sources:      {len(point_df):5d} rows, {point_df['ann_value'].sum():12.6f} tons/year")
    print(f"fugitive volumes:   {len(fug_df):5d} rows, {fug_df['ann_value'].sum():12.6f} tons/year")
    print(f"area proxy sources: {len(area_df):5d} rows, {area_df['ann_value'].sum():12.6f} tons/year")
    print(f"total represented:  {len(point_df) + len(fug_df) + len(area_df):5d} sources, {modeled_tpy:12.6f} tons/year")
    print(f"source block: {SOURCE_BLOCK}")
    print(f"source map:   {SOURCE_MAP}")
    print(f"full inp:     {RUN2_FULL_INP}")
    print(f"smoke inp:    {RUN2_SMOKE_INP}")
    print(f"hour smoke:   {RUN2_HOURLY_SMOKE_INP}")


if __name__ == "__main__":
    main()
