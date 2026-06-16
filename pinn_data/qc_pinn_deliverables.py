from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
PINN = BASE / "pinn_data"


def main() -> None:
    required_files = [
        "pinn_data/aermet_2021_hourly.parquet",
        "pinn_data/aermet_2021_hourly.csv",
        "pinn_data/sources_utm_2021.parquet",
        "pinn_data/sources_utm_2021.csv",
        "pinn_data/sensors_utm_2021.csv",
        "pinn_data/sensor_hourly_obs_2021.parquet",
        "pinn_data/coordinate_frame.json",
        "pinn_data/normalization_metadata.json",
        "pinn_data/pinn_normalization_update.py",
        "pinn_data/pinn_assimilation_layer.py",
        "pinn_data/run_pinn_vs_aermod_comparison.py",
    ]
    scenario_base = PINN / "scenarios_houston_2021"
    print("FILE CHECKLIST:")
    all_ok = True
    for f in required_files:
        p = BASE / f
        exists = p.exists()
        size = p.stat().st_size if exists else 0
        status = "OK" if exists and size > 0 else "MISSING OR EMPTY"
        if status != "OK":
            all_ok = False
        print(f"  {status:20s} {p.name} ({size/1024:.1f} KB)")

    total_coll = 0
    total_ic = 0
    scenario_count = 0
    print("\nSCENARIO FOLDERS:")
    if scenario_base.exists():
        for scenario_dir in sorted(scenario_base.iterdir()):
            if scenario_dir.is_dir():
                scenario_count += 1
                coll = scenario_dir / "collocation_points.npz"
                ic = scenario_dir / "ic_points.npz"
                coll_rows = np.load(coll)["data"].shape[0] if coll.exists() else 0
                ic_rows = np.load(ic)["data"].shape[0] if ic.exists() else 0
                total_coll += coll_rows
                total_ic += ic_rows
                if coll_rows == 0 or ic_rows == 0:
                    all_ok = False
                print(f"  {scenario_dir.name}: collocation={coll_rows:,} rows, ic={ic_rows:,} rows")
    else:
        print("  MISSING: scenarios_houston_2021 directory")
        all_ok = False

    print("\nDATA SUMMARY:")
    met = None
    src = None
    sensors = None
    coord = {}
    if (PINN / "aermet_2021_hourly.parquet").exists():
        met = pd.read_parquet(PINN / "aermet_2021_hourly.parquet", engine="pyarrow")
        print(f"  AERMET hours: {len(met)} (expected 8760)")
        print(f"  Calm hours: {met['is_calm'].sum()} ({met['is_calm'].mean()*100:.1f}%)")
        print(f"  Wind speed range: {met['wspd'].min():.2f} to {met['wspd'].max():.2f} m/s")
        print(f"  Kappa range: {met['kappa'].min():.1f} to {met['kappa'].max():.1f} m2/s")

    if (PINN / "sources_utm_2021.parquet").exists():
        src = pd.read_parquet(PINN / "sources_utm_2021.parquet", engine="pyarrow")
        top = src[src["srcgroup"].notna()]
        print(f"  Sources: {len(src)} total, {src['facility_id'].nunique()} unique facilities")
        print(f"  Top-20 sources: {len(top)} total, {top['srcgroup'].nunique()} srcgroups")
        print(f"  Emission rate range: {src['ann_value_gs'].min():.4e} to {src['ann_value_gs'].max():.4e} g/s")
        if "outside_houston_domain_flag" in src.columns:
            print(f"  Outside fixed Houston box flags: {int(src['outside_houston_domain_flag'].sum())}")

    if (PINN / "sensors_utm_2021.csv").exists():
        sensors = pd.read_csv(PINN / "sensors_utm_2021.csv")
        print(f"  Sensor sites: {len(sensors)}")

    if (PINN / "coordinate_frame.json").exists():
        with open(PINN / "coordinate_frame.json") as f:
            coord = json.load(f)
        print(f"  Coordinate center: {coord['x_center_utm']:.1f}E {coord['y_center_utm']:.1f}N")
        print(f"  Local domain size: {(coord['x_local_max']-coord['x_local_min'])/1000:.1f} x {(coord['y_local_max']-coord['y_local_min'])/1000:.1f} km")

    register_code = PINN / "pinn_normalization_update.py"
    if register_code.exists() and "register_buffer" not in register_code.read_text():
        all_ok = False

    ready = all_ok and scenario_count == 20 and (total_coll + total_ic) >= 100000
    print("\nPINN DATASET SUMMARY")
    print("====================")
    print(f"AERMET hours parsed:          {len(met) if met is not None else 0} / 8760")
    if met is not None:
        print(f"Calm hours:                   {int(met['is_calm'].sum())} ({met['is_calm'].mean()*100:.1f}%)")
    else:
        print("Calm hours:                   0 (0.0%)")
    top_count = int(src['srcgroup'].notna().sum()) if src is not None else 0
    print(f"Sources (top-20):             {top_count}")
    print(f"Sensor sites:                 {len(sensors) if sensors is not None else 0} / 11")
    print(f"Total training rows:          {total_coll + total_ic:,}")
    print(f"  - AERMOD-labeled rows:      {total_coll:,}")
    print(f"  - Sensor-labeled rows:      {total_ic:,}")
    print(f"Scenario folders created:     {scenario_count} / 20")
    if coord:
        print(f"Coordinate frame center:      {coord['x_center_utm']:.0f}E {coord['y_center_utm']:.0f}N UTM 15N")
        print(f"Local domain size:            {(coord['x_local_max']-coord['x_local_min'])/1000:.1f} x {(coord['y_local_max']-coord['y_local_min'])/1000:.1f} km")
    else:
        print("Coordinate frame center:      missing")
        print("Local domain size:            missing")
    print(f"Dataset ready for retraining: {'YES' if ready else 'NO'}")


if __name__ == "__main__":
    main()

