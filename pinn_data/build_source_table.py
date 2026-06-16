from __future__ import annotations

import sys

import numpy as np
import pandas as pd
from pyproj import Transformer

from pinn_common import BASE, PINN, detect_column, read_csv_required, to_numeric, write_parquet


SOURCE_FILES = [
    BASE / "outputs" / "point_nonegu_benzene_HGB_AERMOD_point_ready.csv",
    BASE / "outputs" / "point_oilgas_benzene_HGB_AERMOD_point_ready.csv",
]
TOP20 = BASE / "outputs" / "run1_top20_benzene_facilities_2021.csv"


def main() -> None:
    PINN.mkdir(parents=True, exist_ok=True)
    frames = []
    for path in SOURCE_FILES:
        df = read_csv_required(path)
        df["source_file"] = path.name
        frames.append(df)
        print(f"\nColumns in {path.name}:")
        for c in df.columns:
            print(f"  {c}")
    src = pd.concat(frames, ignore_index=True)

    cols = src.columns
    facility_col = detect_column(cols, ["facility_id", "facid"], label="facility_id")
    source_col = detect_column(cols, ["aermod_srcid", "source_id", "unit_id"], label="source_id")
    unit_col = detect_column(cols, ["unit_id", "source_id"], required=False, label="unit_id")
    lat_col = detect_column(cols, ["latitude", "lat"], label="latitude")
    lon_col = detect_column(cols, ["longitude", "lon"], label="longitude")
    h_col = detect_column(cols, ["stkhgt", "stack_height"], label="stack height")
    d_col = detect_column(cols, ["stkdiam", "stack_diameter"], label="stack diameter")
    temp_col = detect_column(cols, ["stktemp", "stack_temp"], label="stack temperature")
    vel_col = detect_column(cols, ["stkvel", "stack_velocity"], label="stack velocity")
    q_col = detect_column(cols, ["emis_gps", "ann_value_gs", "emission_gs", "gs"], label="g/s emission rate")

    print("\nDetected source columns:")
    for label, col in [
        ("facility_id", facility_col),
        ("source_id", source_col),
        ("unit_id", unit_col),
        ("latitude", lat_col),
        ("longitude", lon_col),
        ("stkhgt", h_col),
        ("stkdiam", d_col),
        ("stktemp", temp_col),
        ("stkvel", vel_col),
        ("g/s emission", q_col),
    ]:
        print(f"  {label:14s}: {col}")

    out = src.copy()
    out["facility_id"] = out[facility_col].astype(str)
    out["source_id"] = out[source_col].astype(str)
    if unit_col:
        out["unit_id_detected"] = out[unit_col].astype(str)
    out["latitude"] = to_numeric(out[lat_col])
    out["longitude"] = to_numeric(out[lon_col])
    out["stkhgt"] = to_numeric(out[h_col])
    out["stkdiam"] = to_numeric(out[d_col])
    out["stktemp"] = to_numeric(out[temp_col])
    out["stkvel"] = to_numeric(out[vel_col])
    out["ann_value_gs"] = to_numeric(out[q_col])

    missing_xy = out[["longitude", "latitude"]].isna().any(axis=1)
    if missing_xy.any():
        print(f"STOP: {int(missing_xy.sum())} sources have missing coordinates")
        sys.exit(1)

    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32615", always_xy=True)
    out["utm_easting"], out["utm_northing"] = transformer.transform(
        out["longitude"].values, out["latitude"].values
    )

    param_cols = ["stkhgt", "stkdiam", "stktemp", "stkvel"]
    out["has_missing_stack_param"] = out[param_cols].isna().any(axis=1) | (out[param_cols] <= 0).any(axis=1)
    out["d"] = out["stkdiam"].where(out["stkdiam"].notna() & (out["stkdiam"] > 0), 5.0)
    out["d"] = out["d"].clip(1.0, 500.0)

    top20 = read_csv_required(TOP20)
    top20["facility_id"] = top20["facility_id"].astype(str)
    top_cols = ["facility_id", "srcgroup", "rank", "facility_name", "emis_gps"]
    top20_small = top20[top_cols].rename(
        columns={"facility_name": "top20_facility_name", "emis_gps": "top20_facility_emis_gps"}
    )
    out = out.merge(top20_small, on="facility_id", how="left")

    outside = ~(
        out["utm_easting"].between(250000, 330000)
        & out["utm_northing"].between(3260000, 3360000)
    )
    out["outside_houston_domain_flag"] = outside

    print("\nSource QA:")
    print(f"  Total source count: {len(out)}")
    print(f"  Unique facility count: {out['facility_id'].nunique()}")
    print(f"  Top-20 source count: {out['srcgroup'].notna().sum()}")
    print(f"  Flagged missing/default stack params: {int(out['has_missing_stack_param'].sum())}")
    print(f"  Sources outside fixed Houston box: {int(outside.sum())}")
    print(f"  Total g/s: {out['ann_value_gs'].sum():.6e}")
    print(f"  Max single-source g/s: {out['ann_value_gs'].max():.6e}")
    print("\nTop 5 sources by emission:")
    print(out.sort_values("ann_value_gs", ascending=False)[
        ["facility_id", "facility_name", "source_id", "ann_value_gs", "srcgroup", "utm_easting", "utm_northing"]
    ].head(5).to_string(index=False))
    if outside.any():
        print("\nOutside-domain examples (flagged, retained):")
        print(out.loc[outside, ["facility_id", "facility_name", "srcgroup", "longitude", "latitude", "utm_easting", "utm_northing"]].head(20).to_string(index=False))

    csv_path = PINN / "sources_utm_2021.csv"
    parquet_path = PINN / "sources_utm_2021.parquet"
    out.to_csv(csv_path, index=False)
    write_parquet(out, parquet_path)
    print(f"\nSaved: {csv_path}")
    print(f"Saved: {parquet_path}")


if __name__ == "__main__":
    main()

