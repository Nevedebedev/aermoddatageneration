from __future__ import annotations

import sys

import pandas as pd
from pyproj import Transformer

from pinn_common import BASE, PINN, detect_column, read_csv_required, to_numeric, write_parquet


COMPARE = BASE / "aermod_2021_sensor_validation_compare.csv"


def main() -> None:
    PINN.mkdir(parents=True, exist_ok=True)
    df = read_csv_required(COMPARE)
    print("Columns in sensor validation compare:")
    for c in df.columns:
        print(f"  {c}")

    cols = df.columns
    dt_col = detect_column(cols, ["datetime", "date_time"], label="datetime")
    sensor_col = detect_column(cols, ["sensor_id", "site_id", "sensor_name"], label="sensor_id")
    name_col = detect_column(cols, ["sensor_name", "site_name"], required=False, label="sensor_name")
    obs_col = detect_column(cols, ["c_obs_ugm3", "obs_ugm3", "observed"], label="observed benzene")
    run1_col = detect_column(cols, ["c_model_run1_ugm3", "run1"], label="AERMOD Run 1 prediction")
    run2_col = detect_column(cols, ["c_model_run2_ugm3", "run2"], required=False, label="AERMOD Run 2 prediction")
    calm_col = detect_column(cols, ["is_calm_hour_run1", "is_calm_hour"], required=False, label="calm flag")
    e_col = detect_column(cols, ["sensor_utm_easting", "utm_easting", "easting"], required=False, label="UTM easting")
    n_col = detect_column(cols, ["sensor_utm_northing", "utm_northing", "northing"], required=False, label="UTM northing")
    lat_col = detect_column(cols, ["latitude", "lat"], required=False, label="latitude")
    lon_col = detect_column(cols, ["longitude", "lon"], required=False, label="longitude")

    print("\nDetected sensor columns:")
    for label, col in [
        ("datetime", dt_col),
        ("sensor_id", sensor_col),
        ("sensor_name", name_col),
        ("obs", obs_col),
        ("run1", run1_col),
        ("run2", run2_col),
        ("calm", calm_col),
        ("utm_easting", e_col),
        ("utm_northing", n_col),
        ("latitude", lat_col),
        ("longitude", lon_col),
    ]:
        print(f"  {label:12s}: {col}")

    out = pd.DataFrame()
    out["datetime"] = pd.to_datetime(df[dt_col], errors="coerce")
    out["sensor_id"] = df[sensor_col].astype(str)
    out["sensor_name"] = df[name_col].astype(str) if name_col else out["sensor_id"]
    out["c_obs_ugm3"] = to_numeric(df[obs_col])
    out["c_model_run1_ugm3"] = to_numeric(df[run1_col])
    if run2_col:
        out["c_model_run2_ugm3"] = to_numeric(df[run2_col])
    if calm_col:
        out["is_calm_hour"] = df[calm_col].astype(bool)
    else:
        out["is_calm_hour"] = False

    if e_col and n_col:
        out["utm_easting"] = to_numeric(df[e_col])
        out["utm_northing"] = to_numeric(df[n_col])
    elif lat_col and lon_col:
        transformer = Transformer.from_crs("EPSG:4326", "EPSG:32615", always_xy=True)
        lon = to_numeric(df[lon_col])
        lat = to_numeric(df[lat_col])
        out["utm_easting"], out["utm_northing"] = transformer.transform(lon.values, lat.values)
    else:
        print("STOP: no usable sensor coordinates")
        sys.exit(1)

    if lat_col:
        out["latitude"] = to_numeric(df[lat_col])
    if lon_col:
        out["longitude"] = to_numeric(df[lon_col])

    site = (
        out.groupby(["sensor_id", "sensor_name"], dropna=False)
        .agg(
            utm_easting=("utm_easting", "median"),
            utm_northing=("utm_northing", "median"),
            latitude=("latitude", "median") if "latitude" in out.columns else ("utm_easting", "size"),
            longitude=("longitude", "median") if "longitude" in out.columns else ("utm_northing", "size"),
            valid_observation_count=("c_obs_ugm3", lambda s: int(s.notna().sum())),
            mean_observed_benzene_ugm3=("c_obs_ugm3", "mean"),
            p95_observed_benzene_ugm3=("c_obs_ugm3", lambda s: s.quantile(0.95)),
        )
        .reset_index()
    )
    if "latitude" not in out.columns:
        site = site.drop(columns=["latitude", "longitude"], errors="ignore")

    print("\nFull sensor table:")
    print(site.to_string(index=False))
    print(f"\nCoordinate-resolved sites: {len(site)}")
    if len(site) < 11:
        print("STOP: fewer than 11 sensor sites found with valid coordinates")
        sys.exit(1)
    if len(site) != 11:
        print("WARNING: expected 11 coordinate-resolved sites.")

    csv_path = PINN / "sensors_utm_2021.csv"
    hourly_path = PINN / "sensor_hourly_obs_2021.parquet"
    site.to_csv(csv_path, index=False)
    write_parquet(out, hourly_path)
    print(f"\nSaved: {csv_path}")
    print(f"Saved: {hourly_path}")


if __name__ == "__main__":
    main()

