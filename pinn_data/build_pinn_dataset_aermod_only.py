from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from pinn_common import BASE, PINN, require_file, write_parquet
from build_pinn_dataset import COLS, facility_table, make_rows


SCENARIO_DIR = PINN / "scenarios_houston_2021_aermod_only"
PACKAGE_DIR = BASE / "pinn_houston_2021_aermod_only"


def compute_normalization(scenario_base: Path, out_path: Path, code_path: Path) -> dict:
    arrays = []
    for scenario_dir in sorted(scenario_base.iterdir()):
        if scenario_dir.is_dir():
            arr = np.load(scenario_dir / "collocation_points.npz")["data"]
            if arr.size:
                arrays.append(arr)
    if not arrays:
        print("STOP: no AERMOD-only collocation arrays found")
        sys.exit(1)
    combined = np.vstack(arrays)
    norm_meta = {}
    for i, col in enumerate(COLS):
        values = combined[:, i]
        norm_meta[col] = {
            "min": float(np.percentile(values, 0.1)),
            "max": float(np.percentile(values, 99.9)),
            "mean": float(np.mean(values)),
            "std": float(np.std(values)),
            "p50": float(np.median(values)),
        }
    with out_path.open("w") as f:
        json.dump(norm_meta, f, indent=2)
    with code_path.open("w") as f:
        f.write("import torch\n\n")
        f.write("# AERMOD-only normalization buffers for ParametricADEPINN.__init__().\n")
        for col, meta in norm_meta.items():
            if col == "phi":
                continue
            f.write(f"self.register_buffer('{col}_min', torch.tensor({meta['min']:.6f}))\n")
            f.write(f"self.register_buffer('{col}_max', torch.tensor({meta['max']:.6f}))\n")
    return norm_meta


def write_notebook(path: Path) -> None:
    notebook = {
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": [
                    "# Houston PINN Training - AERMOD Only\n",
                    "\n",
                    "This package uses only AERMOD Run 1 labels. `ic_points.npz` files are empty `(0, 11)` arrays by design."
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "from pathlib import Path\n",
                    "import numpy as np\n",
                    "\n",
                    "DATA_ROOT = Path.cwd()\n",
                    "scenario_base = DATA_ROOT / 'scenarios_houston_2021'\n",
                    "scenarios = sorted([p for p in scenario_base.iterdir() if p.is_dir()])\n",
                    "print('scenario_count:', len(scenarios))\n",
                    "first = scenarios[0]\n",
                    "for name in ['collocation_points.npz', 'ic_points.npz']:\n",
                    "    arr = np.load(first / name)['data']\n",
                    "    print(first.name, name, arr.shape, arr.dtype)\n",
                ],
            },
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "pygments_lexer": "ipython3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    with path.open("w") as f:
        json.dump(notebook, f, indent=2)


def build_package() -> None:
    if PACKAGE_DIR.exists():
        shutil.rmtree(PACKAGE_DIR)
    (PACKAGE_DIR / "scenarios_houston_2021").mkdir(parents=True, exist_ok=True)
    for name in [
        "coordinate_frame.json",
        "normalization_metadata_aermod_only.json",
        "aermet_2021_hourly.parquet",
        "sources_utm_2021.parquet",
    ]:
        src_name = "normalization_metadata_aermod_only.json" if "normalization" in name else name
        dst_name = "normalization_metadata.json" if "normalization" in name else name
        shutil.copy2(PINN / src_name, PACKAGE_DIR / dst_name)

    for src in sorted(SCENARIO_DIR.glob("scenario_FAC*")):
        num = int(src.name.replace("scenario_FAC", ""))
        dst = PACKAGE_DIR / "scenarios_houston_2021" / f"scenario_{num:06d}"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "collocation_points.npz", dst / "collocation_points.npz")
        shutil.copy2(src / "ic_points.npz", dst / "ic_points.npz")
    write_notebook(PACKAGE_DIR / "houston_pinn_training.ipynb")


def main() -> None:
    met = pd.read_parquet(require_file(PINN / "aermet_2021_hourly.parquet"), engine="pyarrow")
    sources = pd.read_parquet(require_file(PINN / "sources_utm_2021.parquet"), engine="pyarrow")
    sensors = pd.read_csv(require_file(PINN / "sensors_utm_2021.csv"))
    obs = pd.read_parquet(require_file(PINN / "sensor_hourly_obs_2021.parquet"), engine="pyarrow")

    print("AERMOD-only configuration:")
    print("  Labels: c_model_run1_ugm3 only")
    print("  Sensor observations: excluded")
    print("  collocation_points.npz: all AERMOD rows")
    print("  ic_points.npz: empty float32 array with shape (0, 11)")
    print("  Scenarios: 20 top-20 facility folders, one source-group per folder")
    print("  Columns: [t, x, y, cx, cy, d, Q, u, v, kappa, phi]")

    fac = facility_table(sources)
    met["datetime"] = pd.to_datetime(met["datetime"])
    obs["datetime"] = pd.to_datetime(obs["datetime"])
    obs["sensor_id"] = obs["sensor_id"].astype(str)
    sensors_small = sensors[["sensor_id", "x_local", "y_local"]].copy()
    sensors_small["sensor_id"] = sensors_small["sensor_id"].astype(str)

    base = obs.merge(sensors_small, on="sensor_id", how="left", suffixes=("", "_sensor"))
    base = base.merge(met[["datetime", "u_eff", "v_eff", "kappa", "is_calm"]], on="datetime", how="left")
    missing_met = base[["u_eff", "v_eff", "kappa"]].isna().any(axis=1)
    if missing_met.any():
        print(f"WARNING: dropping {int(missing_met.sum())} sensor-hour rows without met match")
        base = base.loc[~missing_met].copy()
    aermod_base = base[base["c_model_run1_ugm3"].notna() & (base["c_model_run1_ugm3"] >= 0)].copy()
    if aermod_base.empty:
        print("STOP: no AERMOD rows available")
        sys.exit(1)
    if aermod_base[["x_local", "y_local"]].isna().any().any():
        print("STOP: sensor local coordinates missing after merge")
        sys.exit(1)

    if SCENARIO_DIR.exists():
        shutil.rmtree(SCENARIO_DIR)
    SCENARIO_DIR.mkdir(parents=True, exist_ok=True)

    empty_ic = np.empty((0, len(COLS)), dtype=np.float32)
    summaries = []
    arrays = []
    for _, frow in fac.iterrows():
        scenario_dir = SCENARIO_DIR / f"scenario_{frow['srcgroup']}"
        scenario_dir.mkdir(parents=True, exist_ok=True)
        coll = make_rows(aermod_base, frow, "c_model_run1_ugm3", "aermod")
        coll = coll[np.isfinite(coll[COLS]).all(axis=1)]
        arr = coll[COLS].to_numpy(dtype=np.float32)
        np.savez_compressed(scenario_dir / "collocation_points.npz", data=arr)
        np.savez_compressed(scenario_dir / "ic_points.npz", data=empty_ic)
        write_parquet(coll.drop(columns=COLS), scenario_dir / "collocation_metadata.parquet")
        pd.DataFrame(columns=["datetime", "sensor_id", "sensor_name", "srcgroup", "data_source", "is_calm"]).to_parquet(
            scenario_dir / "ic_metadata.parquet", index=False, engine="pyarrow"
        )
        arrays.append(arr)
        summaries.append(
            {
                "srcgroup": frow["srcgroup"],
                "collocation_rows": int(arr.shape[0]),
                "ic_rows": 0,
                "facility_id": frow["facility_id"],
                "facility_name": frow["facility_name"],
            }
        )
        if arr.shape[0] == 0:
            print(f"STOP: empty AERMOD collocation output for {frow['srcgroup']}")
            sys.exit(1)

    combined = np.vstack(arrays)
    summary = pd.DataFrame(summaries)
    summary.to_csv(PINN / "scenario_row_counts_aermod_only.csv", index=False)

    norm_meta = compute_normalization(
        SCENARIO_DIR,
        PINN / "normalization_metadata_aermod_only.json",
        PINN / "pinn_normalization_update_aermod_only.py",
    )
    build_package()

    total_rows = int(combined.shape[0])
    print("\nAERMOD-only dataset QA:")
    print(f"  Scenario folders: {len(summary)}")
    print(f"  Total AERMOD rows: {total_rows:,}")
    print(f"  Sensor rows: 0")
    print(f"  Per-scenario rows: {summary['collocation_rows'].min():,} to {summary['collocation_rows'].max():,}")
    print(f"  Array dtype: {combined.dtype}")
    print(f"  Shape columns: {combined.shape[1]}")
    print(f"  phi range: {combined[:, 10].min():.6e} to {combined[:, 10].max():.6e}")
    print(f"  Q range: {combined[:, 6].min():.6e} to {combined[:, 6].max():.6e}")
    print(f"  u range: {combined[:, 7].min():.3f} to {combined[:, 7].max():.3f}")
    print(f"  v range: {combined[:, 8].min():.3f} to {combined[:, 8].max():.3f}")
    print(f"  kappa range: {combined[:, 9].min():.3f} to {combined[:, 9].max():.3f}")
    print(f"  NaN count: {int(np.isnan(combined).sum())}")
    print(f"  Negative phi count: {int((combined[:, 10] < 0).sum())}")
    print("\nScenario rows:")
    print(summary[["srcgroup", "collocation_rows", "ic_rows", "facility_id", "facility_name"]].to_string(index=False))
    print("\nAERMOD-only normalization phi:")
    print(json.dumps(norm_meta["phi"], indent=2))
    print(f"\nSaved raw scenarios: {SCENARIO_DIR}")
    print(f"Saved upload package: {PACKAGE_DIR}")

    if total_rows < 100000:
        print("STOP: total AERMOD training rows are less than 100,000")
        sys.exit(1)
    if combined.shape[1] != 11:
        print("STOP: column count is not 11")
        sys.exit(1)
    if combined.dtype != np.float32:
        print("STOP: dtype is not float32")
        sys.exit(1)
    if np.isnan(combined).any():
        print("STOP: NaN found")
        sys.exit(1)
    if (combined[:, 10] < 0).any():
        print("STOP: negative phi found")
        sys.exit(1)


if __name__ == "__main__":
    main()
