from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr

from pinn_common import BASE, PINN, require_file, write_parquet
from pinn_assimilation_layer import assimilate_sensors, run_hourly_inference


MODEL_CODE_PATH = Path("/path/to/parametric_ade_pinn_model.py")
MODEL_WEIGHTS_PATH = Path("/path/to/trained_pinn_weights.pt")
MODEL_CLASS_NAME = "ParametricADEPINN"
RUN_ASSIMILATION = False


def metrics(obs, pred):
    obs = np.asarray(obs, dtype=float)
    pred = np.asarray(pred, dtype=float)
    mask = np.isfinite(obs) & np.isfinite(pred)
    obs = obs[mask]
    pred = pred[mask]
    if len(obs) == 0:
        return {}
    eps = 1e-12
    ratio = pred / np.maximum(obs, eps)
    peak_threshold = np.nanpercentile(obs, 95) if len(obs) else np.nan
    high = obs >= peak_threshold
    return {
        "n": int(len(obs)),
        "mean_obs": float(np.mean(obs)),
        "mean_pred": float(np.mean(pred)),
        "FB": float(2 * (np.mean(pred) - np.mean(obs)) / (np.mean(pred) + np.mean(obs) + eps)),
        "NMSE": float(np.mean((pred - obs) ** 2) / (np.mean(pred) * np.mean(obs) + eps)),
        "FAC2": float(np.mean((ratio >= 0.5) & (ratio <= 2.0))),
        "Pearson_r": float(pearsonr(obs, pred)[0]) if len(obs) > 2 and np.std(pred) > 0 and np.std(obs) > 0 else np.nan,
        "Spearman_rho": float(spearmanr(obs, pred).correlation) if len(obs) > 2 else np.nan,
        "RMSE": float(np.sqrt(np.mean((pred - obs) ** 2))),
        "NMB": float(np.sum(pred - obs) / (np.sum(obs) + eps)),
        "NME": float(np.sum(np.abs(pred - obs)) / (np.sum(obs) + eps)),
        "peak_capture": float(np.mean(pred[high] > 0)) if high.any() else np.nan,
    }


def load_model(device):
    if not MODEL_CODE_PATH.exists() or not MODEL_WEIGHTS_PATH.exists():
        print("PINN model code/weights path is not configured.")
        print(f"  MODEL_CODE_PATH: {MODEL_CODE_PATH}")
        print(f"  MODEL_WEIGHTS_PATH: {MODEL_WEIGHTS_PATH}")
        print("Edit constants at the top of this script before running model comparison.")
        sys.exit(1)
    import torch

    spec = importlib.util.spec_from_file_location("pinn_model_module", MODEL_CODE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    model_cls = getattr(mod, MODEL_CLASS_NAME)
    model = model_cls()
    model.load_state_dict(torch.load(MODEL_WEIGHTS_PATH, map_location=device))
    model.to(device)
    model.eval()
    return model


def source_params_from_scenarios():
    sources = pd.read_parquet(require_file(PINN / "sources_utm_2021.parquet"), engine="pyarrow")
    top = sources[sources["srcgroup"].notna()].copy()
    rows = []
    for srcgroup, g in top.groupby("srcgroup"):
        w = g["ann_value_gs"].clip(lower=0).to_numpy()
        if w.sum() <= 0:
            w = np.ones(len(g))
        rows.append(
            {
                "srcgroup": srcgroup,
                "cx_utm": float(np.average(g["utm_easting"], weights=w)),
                "cy_utm": float(np.average(g["utm_northing"], weights=w)),
                "Q_gs": float(g["ann_value_gs"].sum()),
                "d_m": float(g["d"].mean()),
            }
        )
    return sorted(rows, key=lambda r: r["srcgroup"])


def main():
    import torch

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = load_model(device)
    met = pd.read_parquet(require_file(PINN / "aermet_2021_hourly.parquet"), engine="pyarrow")
    sensors = pd.read_csv(require_file(PINN / "sensors_utm_2021.csv"))
    obs = pd.read_parquet(require_file(PINN / "sensor_hourly_obs_2021.parquet"), engine="pyarrow")
    baseline = pd.read_csv(require_file(BASE / "aermod_2021_sensor_validation_overall_metrics.csv"))
    with open(require_file(PINN / "coordinate_frame.json")) as f:
        coord_frame = json.load(f)
    source_params = source_params_from_scenarios()

    sensor_coords = {
        str(r.sensor_id): (float(r.utm_easting), float(r.utm_northing)) for r in sensors.itertuples()
    }
    receptor_coords = sensors[["utm_easting", "utm_northing"]].to_numpy(dtype=float)
    met = met.set_index(pd.to_datetime(met["datetime"]))
    obs["datetime"] = pd.to_datetime(obs["datetime"])

    predictions = []
    for dt, hour_df in obs.groupby("datetime"):
        if dt not in met.index:
            continue
        m = met.loc[dt]
        met_params = {"u_eff": float(m["u_eff"]), "v_eff": float(m["v_eff"]), "kappa": float(m["kappa"])}
        scalers = np.ones(len(source_params))
        if RUN_ASSIMILATION:
            sensor_obs = dict(zip(hour_df["sensor_id"].astype(str), hour_df["c_obs_ugm3"]))
            scalers, _ = assimilate_sensors(
                model, sensor_obs, sensor_coords, met_params, source_params, coord_frame, device=device
            )
        pred, _ = run_hourly_inference(
            model, receptor_coords, met_params, source_params, scalers, coord_frame, device=device
        )
        for sensor_id, conc in zip(sensors["sensor_id"].astype(str), pred):
            predictions.append({"datetime": dt, "sensor_id": sensor_id, "pinn_pred_ugm3": conc, "assimilated": RUN_ASSIMILATION})

    pred_df = pd.DataFrame(predictions)
    merged = obs.merge(pred_df, on=["datetime", "sensor_id"], how="left")
    write_parquet(merged, PINN / "pinn_hourly_predictions.parquet")

    rows = []
    for label, filt in [
        ("all", np.ones(len(merged), dtype=bool)),
        ("noncalm", ~merged["is_calm_hour"].astype(bool).to_numpy()),
        ("high", merged["c_obs_ugm3"].to_numpy() > 5.0),
    ]:
        vals = metrics(merged.loc[filt, "c_obs_ugm3"], merged.loc[filt, "pinn_pred_ugm3"])
        vals["subset"] = label
        vals["model_configuration"] = "PINN with assimilation" if RUN_ASSIMILATION else "PINN no-assimilation"
        rows.append(vals)

    metrics_df = pd.DataFrame(rows)
    metrics_df.to_csv(PINN / "pinn_vs_aermod_metrics.csv", index=False)
    print("Loaded AERMOD baseline rows:")
    print(baseline[["model_configuration", "all_mean_obs", "all_mean_pred", "all_FAC2", "all_Pearson_r"]].to_string(index=False))
    print("\nPINN metrics:")
    print(metrics_df.to_string(index=False))
    print(f"\nSaved: {PINN / 'pinn_vs_aermod_metrics.csv'}")
    print(f"Saved: {PINN / 'pinn_hourly_predictions.parquet'}")


if __name__ == "__main__":
    main()

