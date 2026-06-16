from __future__ import annotations

import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from pinn_common import PINN, require_file, write_parquet


COLS = ["t", "x", "y", "cx", "cy", "d", "Q", "u", "v", "kappa", "phi"]


def facility_table(sources: pd.DataFrame) -> pd.DataFrame:
    top = sources[sources["srcgroup"].notna()].copy()
    if top.empty:
        print("STOP: no top-20 sources found")
        sys.exit(1)
    top["w"] = top["ann_value_gs"].clip(lower=0)
    rows = []
    for srcgroup, g in top.groupby("srcgroup"):
        w = g["w"].to_numpy()
        if np.isfinite(w).sum() == 0 or w.sum() <= 0:
            w = np.ones(len(g))
        rows.append(
            {
                "srcgroup": srcgroup,
                "rank": int(g["rank"].dropna().iloc[0]) if g["rank"].notna().any() else None,
                "facility_id": str(g["facility_id"].iloc[0]),
                "facility_name": str(g["facility_name"].iloc[0]),
                "cx": float(np.average(g["x_local"], weights=w)),
                "cy": float(np.average(g["y_local"], weights=w)),
                "cx_utm": float(np.average(g["utm_easting"], weights=w)),
                "cy_utm": float(np.average(g["utm_northing"], weights=w)),
                "d": float(g["d"].mean()) if g["d"].notna().any() else 5.0,
                "Q": float(g["ann_value_gs"].sum()),
                "source_count": int(len(g)),
            }
        )
    fac = pd.DataFrame(rows).sort_values("srcgroup")
    fac["d"] = fac["d"].fillna(5.0).clip(1.0, 500.0)
    return fac


def make_rows(base: pd.DataFrame, fac: pd.Series, phi_col: str, data_source: str) -> pd.DataFrame:
    rows = pd.DataFrame(
        {
            "t": 3600.0,
            "x": base["x_local"].astype(float),
            "y": base["y_local"].astype(float),
            "cx": float(fac["cx"]),
            "cy": float(fac["cy"]),
            "d": float(fac["d"]),
            "Q": float(fac["Q"]),
            "u": base["u_eff"].astype(float),
            "v": base["v_eff"].astype(float),
            "kappa": base["kappa"].astype(float),
            "phi": base[phi_col].astype(float),
            "datetime": base["datetime"],
            "sensor_id": base["sensor_id"],
            "sensor_name": base["sensor_name"],
            "srcgroup": fac["srcgroup"],
            "data_source": data_source,
            "is_calm": base["is_calm"].astype(int),
        }
    )
    return rows


def main() -> None:
    met = pd.read_parquet(require_file(PINN / "aermet_2021_hourly.parquet"), engine="pyarrow")
    sources = pd.read_parquet(require_file(PINN / "sources_utm_2021.parquet"), engine="pyarrow")
    sensors = pd.read_csv(require_file(PINN / "sensors_utm_2021.csv"))
    obs = pd.read_parquet(require_file(PINN / "sensor_hourly_obs_2021.parquet"), engine="pyarrow")

    for name, df in [("met", met), ("obs", obs), ("sensors", sensors), ("sources", sources)]:
        print(f"{name} rows: {len(df):,}")

    fac = facility_table(sources)
    print("\nFacility centroid table:")
    print(fac.to_string(index=False))
    if len(fac) != 20:
        print(f"WARNING: expected 20 facility scenarios, found {len(fac)}")

    met["datetime"] = pd.to_datetime(met["datetime"])
    obs["datetime"] = pd.to_datetime(obs["datetime"])
    sensors_small = sensors[["sensor_id", "x_local", "y_local"]].copy()
    sensors_small["sensor_id"] = sensors_small["sensor_id"].astype(str)
    obs["sensor_id"] = obs["sensor_id"].astype(str)

    base = obs.merge(sensors_small, on="sensor_id", how="left", suffixes=("", "_sensor"))
    base = base.merge(met[["datetime", "u_eff", "v_eff", "kappa", "is_calm"]], on="datetime", how="left")
    missing_met = base[["u_eff", "v_eff", "kappa"]].isna().any(axis=1)
    if missing_met.any():
        print(f"WARNING: dropping {int(missing_met.sum())} sensor-hour rows without met match")
        base = base.loc[~missing_met].copy()
    if base[["x_local", "y_local"]].isna().any().any():
        print("STOP: sensor local coordinates missing after merge")
        sys.exit(1)

    scenario_base = PINN / "scenarios_houston_2021"
    if scenario_base.exists():
        shutil.rmtree(scenario_base)
    scenario_base.mkdir(parents=True, exist_ok=True)

    all_summary = []
    total_rows = 0
    total_aermod = 0
    total_sensor = 0
    all_meta_paths = []
    for _, frow in fac.iterrows():
        scenario_dir = scenario_base / f"scenario_{frow['srcgroup']}"
        scenario_dir.mkdir(parents=True, exist_ok=True)

        aermod_base = base[base["c_model_run1_ugm3"].notna() & (base["c_model_run1_ugm3"] >= 0)].copy()
        sensor_base = base[base["c_obs_ugm3"].notna() & (base["c_obs_ugm3"] >= 0)].copy()
        coll = make_rows(aermod_base, frow, "c_model_run1_ugm3", "aermod")
        ic = make_rows(sensor_base, frow, "c_obs_ugm3", "sensor")
        coll = coll[np.isfinite(coll[COLS]).all(axis=1)]
        ic = ic[np.isfinite(ic[COLS]).all(axis=1)]

        np.savez_compressed(scenario_dir / "collocation_points.npz", data=coll[COLS].to_numpy(dtype=np.float32))
        np.savez_compressed(scenario_dir / "ic_points.npz", data=ic[COLS].to_numpy(dtype=np.float32))
        write_parquet(coll.drop(columns=COLS), scenario_dir / "collocation_metadata.parquet")
        write_parquet(ic.drop(columns=COLS), scenario_dir / "ic_metadata.parquet")
        all_meta_paths.extend([scenario_dir / "collocation_metadata.parquet", scenario_dir / "ic_metadata.parquet"])

        n_coll = len(coll)
        n_ic = len(ic)
        total_aermod += n_coll
        total_sensor += n_ic
        total_rows += n_coll + n_ic
        all_summary.append({"srcgroup": frow["srcgroup"], "collocation_rows": n_coll, "ic_rows": n_ic})
        if n_coll == 0 or n_ic == 0:
            print(f"STOP: empty scenario output for {frow['srcgroup']}")
            sys.exit(1)

    summary = pd.DataFrame(all_summary)
    summary.to_csv(PINN / "scenario_row_counts.csv", index=False)

    arrays = []
    for sdir in sorted(scenario_base.iterdir()):
        if sdir.is_dir():
            arrays.append(np.load(sdir / "collocation_points.npz")["data"])
            arrays.append(np.load(sdir / "ic_points.npz")["data"])
    combined = np.vstack(arrays)

    print("\nPINN dataset QA:")
    print(f"  Total row count: {total_rows:,}")
    print(f"  AERMOD row count: {total_aermod:,}")
    print(f"  Sensor row count: {total_sensor:,}")
    print(f"  phi range: {combined[:, 10].min():.6e} to {combined[:, 10].max():.6e}")
    print(f"  Q range: {combined[:, 6].min():.6e} to {combined[:, 6].max():.6e}")
    print(f"  u range: {combined[:, 7].min():.3f} to {combined[:, 7].max():.3f}")
    print(f"  v range: {combined[:, 8].min():.3f} to {combined[:, 8].max():.3f}")
    print(f"  kappa range: {combined[:, 9].min():.3f} to {combined[:, 9].max():.3f}")
    calm_frac = float(base["is_calm"].mean()) if len(base) else 0.0
    print(f"  Calm base sensor-hour fraction: {calm_frac:.3%}")
    print(f"  Scenario folders created: {summary.shape[0]}")
    print("\nScenario rows:")
    print(summary.to_string(index=False))

    if total_rows < 100000:
        print("STOP: total training rows are less than 100,000")
        sys.exit(1)
    if (combined[:, 10] < 0).any():
        print("STOP: negative phi found")
        sys.exit(1)
    if not (combined[:, 6] > 0).all():
        print("STOP: non-positive Q found")
        sys.exit(1)
    if combined[:, 9].min() < 0.1 or combined[:, 9].max() > 500:
        print("STOP: kappa outside expected range")
        sys.exit(1)


if __name__ == "__main__":
    main()

