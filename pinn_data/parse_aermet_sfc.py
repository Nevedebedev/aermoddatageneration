from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from pinn_common import BASE, PINN, require_file, write_parquet


SFC = BASE / "aermet_run_2021" / "houston_2021.sfc"


def parse_year(two_digit_year: int) -> int:
    return 2000 + two_digit_year if two_digit_year < 70 else 1900 + two_digit_year


def main() -> None:
    path = require_file(SFC)
    PINN.mkdir(parents=True, exist_ok=True)

    with path.open(errors="replace") as f:
        preview = [next(f).rstrip("\n") for _ in range(20)]
    print("FIRST 20 LINES OF SFC:")
    for i, line in enumerate(preview, 1):
        print(f"{i:2d}: {line!r}")

    fields = [
        "year",
        "month",
        "day",
        "jday",
        "hour",
        "h_sensible",
        "ustar",
        "wstar",
        "dthdz",
        "ziconv",
        "zimech",
        "monin_obukhov",
        "z0",
        "bowen",
        "albedo",
        "wspd",
        "wdir",
        "zref",
        "temperature_k",
        "ipsw",
        "precip_code",
        "precip",
        "rh",
        "pressure_mb",
        "cloud_cover",
        "status",
        "substitution",
    ]
    first_data = preview[1].split()
    print("\nDetected SFC whitespace fields and positions:")
    for i, name in enumerate(fields[: len(first_data)]):
        print(f"  {i:02d}: {name}")
    if len(first_data) != 27:
        print(f"WARNING: expected 27 fields in this AERMET 24142 SFC, found {len(first_data)}")

    rows = []
    with path.open(errors="replace") as f:
        header = next(f, None)
        for lineno, line in enumerate(f, 2):
            parts = line.split()
            if not parts:
                continue
            if len(parts) < 20:
                print(f"Skipping short SFC line {lineno}: {line.rstrip()!r}")
                continue
            rec = dict(zip(fields, parts + [None] * (len(fields) - len(parts))))
            rows.append(rec)

    df = pd.DataFrame(rows)
    if len(df) < 8000:
        print(f"STOP: houston_2021.sfc parsed to only {len(df)} records (<8000)")
        sys.exit(1)

    for col in fields[:24]:
        if col in {"status", "substitution"}:
            continue
        df[col] = pd.to_numeric(df[col], errors="coerce")

    year = df["year"].astype("Int64").map(lambda y: parse_year(int(y)) if pd.notna(y) else np.nan)
    hour0 = df["hour"] - 1
    df["datetime"] = pd.to_datetime(
        {
            "year": year,
            "month": df["month"],
            "day": df["day"],
            "hour": hour0,
        },
        errors="coerce",
    )

    df["raw_wspd"] = df["wspd"]
    df["raw_wdir"] = df["wdir"]
    invalid_wspd = df["wspd"].isna() | (df["wspd"] < 0) | (df["wspd"] >= 90)
    invalid_wdir = df["wdir"].isna() | (df["wdir"] < 0) | (df["wdir"] > 360)
    df["met_filled"] = invalid_wspd | invalid_wdir
    df.loc[invalid_wspd, "wspd"] = np.nan
    df.loc[invalid_wdir, "wdir"] = np.nan
    df["wspd"] = df["wspd"].interpolate(limit_direction="both").ffill().bfill()
    df["wdir"] = df["wdir"].interpolate(limit_direction="both").ffill().bfill()

    ziconv = df["ziconv"].where(df["ziconv"] > 0)
    zimech = df["zimech"].where(df["zimech"] > 0)
    df["zi"] = pd.concat([ziconv, zimech], axis=1).max(axis=1).fillna(50.0)

    wdir_rad = np.deg2rad(df["wdir"].astype(float))
    df["u"] = -df["wspd"] * np.sin(wdir_rad)
    df["v"] = -df["wspd"] * np.cos(wdir_rad)
    df["kappa"] = df["ustar"] * 0.4 * np.maximum(df["zi"], 50.0)
    df["kappa"] = np.clip(df["kappa"], 0.1, 500.0)
    df["is_calm"] = df["wspd"] <= 0.5
    df["u_eff"] = np.where(np.abs(df["u"]) < 0.5, 0.5 * np.sign(df["u"] + 1e-6), df["u"])
    df["v_eff"] = np.where(np.abs(df["v"]) < 0.5, 0.5 * np.sign(df["v"] + 1e-6), df["v"])
    df["u_eff"] = np.clip(df["u_eff"], -15.0, 15.0)
    df["v_eff"] = np.clip(df["v_eff"], -15.0, 15.0)

    out_cols = [
        "datetime",
        "year",
        "month",
        "day",
        "jday",
        "hour",
        "ustar",
        "wstar",
        "dthdz",
        "ziconv",
        "zimech",
        "zi",
        "z0",
        "bowen",
        "albedo",
        "wspd",
        "wdir",
        "raw_wspd",
        "raw_wdir",
        "u",
        "v",
        "u_eff",
        "v_eff",
        "kappa",
        "is_calm",
        "met_filled",
        "ipsw",
        "status",
        "substitution",
    ]
    out = df[out_cols].sort_values("datetime").reset_index(drop=True)

    print("\nAERMET SFC QA:")
    print(f"  Records parsed: {len(out)}")
    print(f"  Expected full-year records: 8760")
    print(f"  Null datetimes: {out['datetime'].isna().sum()}")
    print(f"  Calm hours: {int(out['is_calm'].sum())}")
    print(f"  Mean wspd: {out['wspd'].mean():.3f} m/s")
    print(f"  Mean zi: {out['zi'].mean():.3f} m")
    print(f"  u range: {out['u'].min():.3f} to {out['u'].max():.3f} m/s")
    print(f"  v range: {out['v'].min():.3f} to {out['v'].max():.3f} m/s")
    print(f"  kappa range: {out['kappa'].min():.3f} to {out['kappa'].max():.3f} m2/s")
    if len(out) != 8760:
        print("WARNING: SFC record count is not exactly 8760.")
    if out["datetime"].isna().any():
        print("STOP: null datetime values detected")
        sys.exit(1)

    csv_path = PINN / "aermet_2021_hourly.csv"
    parquet_path = PINN / "aermet_2021_hourly.parquet"
    out.to_csv(csv_path, index=False)
    write_parquet(out, parquet_path)

    print("\nOutput columns:")
    print(list(out.columns))
    print("\nFirst 5 rows:")
    print(out.head().to_string(index=False))
    print(f"\nSaved: {csv_path}")
    print(f"Saved: {parquet_path}")


if __name__ == "__main__":
    main()
