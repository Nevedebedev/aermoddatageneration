#!/usr/bin/env python3
"""
LOOCV emission correction for 2021 Houston Ship Channel benzene validation.

SRCGROUP path taken:
Both inspected AERMOD controls contain only "SRCGROUP ALL". No per-facility
source groups or source-contribution files are available, so this script
implements only the defensible scalar correction methods requested here:
global leave-one-sensor-out correction and spatial IDW-interpolated scalar
correction. It does not attempt per-source or per-facility inverse modeling.

This script first regenerates the root-level validation CSVs from the existing
2021 EDF-sensor validation outputs and hourly AERMOD postfiles, then immediately
runs the LOOCV correction framework.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from scipy.spatial import Delaunay, QhullError, cKDTree


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = BASE / "outputs"
AERMOD_2021 = BASE / "aermod_run_2021"
LOOCV_OUT = BASE / "loocv_outputs"

ROOT_COMPARE = BASE / "aermod_2021_sensor_validation_compare.csv"
ROOT_OVERALL = BASE / "aermod_2021_sensor_validation_overall_metrics.csv"
ROOT_SENSOR = BASE / "aermod_2021_sensor_validation_sensor_metrics.csv"
ROOT_CALM = BASE / "aermod_2021_sensor_validation_calm_analysis.csv"

SOURCE_COMPARE_LONG = OUTPUTS / "aermod_2021_sensor_validation_compare.csv"
SOURCE_RECEPTOR_MAP = AERMOD_2021 / "receptors_edf_sensors_2021_map.csv"
SOURCE_RECEPTOR_GRID = OUTPUTS / "receptors_HGB_centroids_utm15.csv"

RUNS = {
    "run1": {
        "source_model_config": "run1_point",
        "baseline_name": "baseline_run1",
        "global_name": "corrected_global_run1",
        "idw_name": "corrected_idw_run1",
        "model_col": "c_model_run1_ugm3",
        "calm_col": "is_calm_hour_run1",
        "alpha_col": "alpha_run1",
    },
    "run2": {
        "source_model_config": "run2_all",
        "baseline_name": "baseline_run2",
        "global_name": "corrected_global_run2",
        "idw_name": "corrected_idw_run2",
        "model_col": "c_model_run2_ugm3",
        "calm_col": "is_calm_hour_run2",
        "alpha_col": "alpha_run2",
    },
}


def fail(message: str) -> None:
    print(f"STOP: {message}", file=sys.stderr)
    raise SystemExit(1)


def require_file(path: Path) -> None:
    if not path.exists():
        fail(f"Required file missing: {path}")
    if path.stat().st_size == 0:
        fail(f"Required file is empty: {path}")


def find_col(columns: Iterable[str], include: Iterable[str], exclude: Iterable[str] = ()) -> str:
    names = list(columns)
    for col in names:
        low = col.lower()
        if all(token.lower() in low for token in include) and not any(token.lower() in low for token in exclude):
            return col
    fail(f"Could not detect required column containing {list(include)} excluding {list(exclude)} in {names}")


def print_inventory() -> None:
    print("\nPHASE 1 FILE INVENTORY")
    for pattern in ("*.csv", "*.parquet", "*.post", "*.plt"):
        print(f"\n{pattern}")
        for path in sorted(BASE.rglob(pattern)):
            print(path)


def print_postfile_samples() -> None:
    postfiles = sorted(BASE.rglob("*.post"))
    if not postfiles:
        for control in [BASE / "aermod_run/aermod_run1_point_full.inp", AERMOD_2021 / "aermod_run2_all_full_2021.inp"]:
            require_file(control)
            print(control)
            for line in control.read_text(errors="replace").splitlines():
                if any(token in line.lower() for token in ["postfile", "plotfile", "hourly"]):
                    print(line)
        fail("No .post files found; hourly AERMOD output is unavailable.")
    print("\nFirst 10 lines of first .post file found:")
    with postfiles[0].open(errors="replace") as f:
        for idx, line in enumerate(f):
            if idx >= 10:
                break
            print(line.rstrip())


def season_from_month(month: int) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "fall"


def regenerate_validation_tables() -> pd.DataFrame:
    print("\nPHASE 2/3 REGENERATING VALIDATION TABLES")
    for path in [SOURCE_COMPARE_LONG, SOURCE_RECEPTOR_MAP, SOURCE_RECEPTOR_GRID]:
        require_file(path)

    long_df = pd.read_csv(SOURCE_COMPARE_LONG, parse_dates=["reading_datetime"], low_memory=False)
    receptor_map = pd.read_csv(SOURCE_RECEPTOR_MAP, dtype={"site_id": str})
    receptor_grid = pd.read_csv(SOURCE_RECEPTOR_GRID)

    print("\nEDF/AERMOD source comparison columns:")
    print(list(long_df.columns))
    print(long_df.head().to_string(index=False))
    print("\nEDF sensor receptor map columns:")
    print(list(receptor_map.columns))
    print(receptor_map.head().to_string(index=False))
    print("\nReceptor grid columns:")
    print(list(receptor_grid.columns))
    print(receptor_grid.head().to_string(index=False))

    site_col = find_col(long_df.columns, ["site", "id"])
    name_col = find_col(long_df.columns, ["site", "name"])
    obs_col = find_col(long_df.columns, ["obs", "ugm3"])
    model_col = find_col(long_df.columns, ["aermod", "conc"])
    config_col = find_col(long_df.columns, ["model", "config"])
    east_col = find_col(long_df.columns, ["utm", "e"])
    north_col = find_col(long_df.columns, ["utm", "n"])
    lon_col = find_col(long_df.columns, ["longitude"])
    lat_col = find_col(long_df.columns, ["latitude"])
    calm_col = find_col(long_df.columns, ["calm"])

    long_df[site_col] = long_df[site_col].astype(str)
    if long_df[obs_col].isna().any() or long_df[model_col].isna().any():
        fail("Source comparison contains null observed or modeled concentrations.")

    id_cols = [site_col, name_col, "reading_datetime", east_col, north_col, lon_col, lat_col, obs_col]
    wide = (
        long_df.pivot_table(index=id_cols, columns=config_col, values=model_col, aggfunc="first")
        .reset_index()
        .rename_axis(None, axis=1)
    )
    for run_key, run in RUNS.items():
        source = run["source_model_config"]
        if source not in wide.columns:
            fail(f"Could not find modeled output for {source} in {SOURCE_COMPARE_LONG}")
        wide = wide.rename(columns={source: run["model_col"]})

    calm_by_hour = (
        long_df.groupby("reading_datetime")[calm_col]
        .first()
        .astype(bool)
        .rename("is_calm_hour")
        .reset_index()
    )
    wide = wide.merge(calm_by_hour, on="reading_datetime", how="left", validate="many_to_one")

    grid_e = find_col(receptor_grid.columns, ["utm", "e"])
    grid_n = find_col(receptor_grid.columns, ["utm", "n"])
    grid_id = "block_group_id" if "block_group_id" in receptor_grid.columns else receptor_grid.columns[0]
    tree = cKDTree(receptor_grid[[grid_e, grid_n]].astype(float).to_numpy())
    dist, idx = tree.query(wide[[east_col, north_col]].astype(float).to_numpy(), k=1)
    wide["nearest_receptor_id"] = receptor_grid.iloc[idx][grid_id].astype(str).to_numpy()
    wide["nearest_receptor_distance_m"] = dist
    far = int((wide["nearest_receptor_distance_m"] > 5000).sum())
    if far:
        print(f"WARNING: {far} sensor-hour rows have nearest grid receptor distance > 5000 m.")

    out = pd.DataFrame(
        {
            "datetime": wide["reading_datetime"],
            "sensor_name": wide[name_col].astype(str),
            "sensor_id": wide[site_col].astype(str),
            "sensor_utm_easting": pd.to_numeric(wide[east_col], errors="raise"),
            "sensor_utm_northing": pd.to_numeric(wide[north_col], errors="raise"),
            "longitude": pd.to_numeric(wide[lon_col], errors="raise"),
            "latitude": pd.to_numeric(wide[lat_col], errors="raise"),
            "c_obs_ugm3": pd.to_numeric(wide[obs_col], errors="raise"),
            "c_model_run1_ugm3": pd.to_numeric(wide["c_model_run1_ugm3"], errors="raise"),
            "c_model_run2_ugm3": pd.to_numeric(wide["c_model_run2_ugm3"], errors="raise"),
            "nearest_receptor_id": wide["nearest_receptor_id"],
            "nearest_receptor_distance_m": wide["nearest_receptor_distance_m"],
            "is_calm_hour_run1": wide["is_calm_hour"].astype(bool),
            "is_calm_hour_run2": wide["is_calm_hour"].astype(bool),
        }
    )
    out["hour_of_day"] = out["datetime"].dt.hour
    out["month"] = out["datetime"].dt.month
    out["season"] = out["month"].map(season_from_month)

    expected_sensors = 11
    expected_hours = 8581
    if out["sensor_name"].nunique() != expected_sensors:
        fail(f"Expected {expected_sensors} coordinate-resolved EDF sites, found {out['sensor_name'].nunique()}.")
    if out["datetime"].nunique() != expected_hours:
        fail(f"Expected {expected_hours} unique hours, found {out['datetime'].nunique()}.")
    if len(out) != 77878:
        fail(f"Expected 77,878 comparison rows, found {len(out)}.")

    out.to_csv(ROOT_COMPARE, index=False)
    print(f"\nSaved {ROOT_COMPARE} rows={len(out)}")
    print(list(out.columns))
    print(out.head().to_string(index=False))
    return out


def metric_dict(obs: np.ndarray, pred: np.ndarray, prefix: str = "") -> dict[str, float | int]:
    obs = np.asarray(obs, dtype=float)
    pred = np.asarray(pred, dtype=float)
    finite = np.isfinite(obs) & np.isfinite(pred)
    obs = obs[finite]
    pred = pred[finite]
    n = len(obs)
    if n == 0:
        fail("Metric subset is empty; cannot compute required validation metrics.")
    mean_o = float(obs.mean())
    mean_p = float(pred.mean())
    if mean_o <= 0 or mean_p <= 0:
        fail("Metric subset has non-positive observed or predicted mean; NaN metrics would result.")
    pos = (obs > 0) & (pred > 0)
    if not pos.any():
        fail("Metric subset has no paired positive observations/predictions for geometric metrics.")
    ratio = pred[pos] / obs[pos]
    high = obs > 5.0
    pearson = float(np.corrcoef(obs, pred)[0, 1]) if n > 1 and np.std(obs) > 0 and np.std(pred) > 0 else 0.0
    try:
        spearman = float(pd.Series(obs).corr(pd.Series(pred), method="spearman"))
    except Exception:
        spearman = 0.0
    if not np.isfinite(spearman):
        spearman = 0.0
    fac2_ratio = np.full(n, np.inf, dtype=float)
    positive_obs = obs > 0
    fac2_ratio[positive_obs] = pred[positive_obs] / obs[positive_obs]
    values = {
        "n": int(n),
        "mean_obs": mean_o,
        "mean_pred": mean_p,
        "FB": float(2.0 * (mean_p - mean_o) / (mean_p + mean_o)),
        "NMSE": float(np.mean((pred - obs) ** 2) / (mean_o * mean_p)),
        "FAC2": float(np.mean((fac2_ratio >= 0.5) & (fac2_ratio <= 2.0))),
        "MG": float(np.exp(np.mean(np.log(ratio)))),
        "VG": float(np.exp(np.var(np.log(ratio)))),
        "Pearson_r": pearson,
        "Spearman_rho": spearman,
        "RMSE": float(np.sqrt(np.mean((pred - obs) ** 2))),
        "NMB": float(np.sum(pred - obs) / np.sum(obs)),
        "NME": float(np.sum(np.abs(pred - obs)) / np.sum(obs)),
        "peak_capture_rate": float(np.mean(pred[high] > 2.5)) if high.any() else 0.0,
    }
    return {f"{prefix}{k}": v for k, v in values.items()}


def metrics_for_subsets(df: pd.DataFrame, pred_col: str) -> dict[str, float | int]:
    obs = pd.to_numeric(df["c_obs"], errors="raise").to_numpy()
    pred = pd.to_numeric(df[pred_col], errors="raise").to_numpy()
    all_metrics = metric_dict(obs, pred, "all_")
    noncalm = ~df["is_calm_hour"].astype(bool).to_numpy()
    high = obs > 5.0
    all_metrics.update(metric_dict(obs[noncalm], pred[noncalm], "noncalm_"))
    all_metrics.update(metric_dict(obs[high], pred[high], "high_"))
    return all_metrics


def correction_rows(compare: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for run_key, run in RUNS.items():
        model_col = run["model_col"]
        ratio = compare["c_obs_ugm3"] / compare[model_col]
        base = compare.assign(ratio=ratio, log_ratio=np.log(ratio.replace([np.inf, -np.inf], np.nan)))
        valid = (
            compare["c_obs_ugm3"].notna()
            & compare[model_col].notna()
            & (compare["c_obs_ugm3"] > 0)
            & (compare[model_col] > 0)
            & ~compare[run["calm_col"]].astype(bool)
            & (ratio >= 0.001)
            & (ratio <= 1000)
        )
        outlier = (
            compare["c_obs_ugm3"].notna()
            & compare[model_col].notna()
            & (compare["c_obs_ugm3"] > 0)
            & (compare[model_col] > 0)
            & ~compare[run["calm_col"]].astype(bool)
            & ((ratio < 0.001) | (ratio > 1000))
        )
        grouped = base[valid].groupby(["month", "sensor_name"])["log_ratio"].mean().reset_index()
        counts = base[valid].groupby(["month", "sensor_name"]).size().rename("n_hours_included").reset_index()
        excluded = base[outlier].groupby(["month", "sensor_name"]).size().rename("n_hours_excluded_outlier").reset_index()
        grouped[run["alpha_col"]] = np.exp(grouped["log_ratio"])
        grouped = grouped.merge(counts, on=["month", "sensor_name"], how="left")
        grouped = grouped.merge(excluded, on=["month", "sensor_name"], how="left")
        grouped["n_hours_excluded_outlier"] = grouped["n_hours_excluded_outlier"].fillna(0).astype(int)
        grouped["year"] = 2021
        rows.append(grouped[["year", "month", "sensor_name", run["alpha_col"], "n_hours_included", "n_hours_excluded_outlier"]])

    merged = rows[0].merge(rows[1], on=["year", "month", "sensor_name"], how="outer", suffixes=("_run1", "_run2"))
    merged["n_hours_included"] = merged[["n_hours_included_run1", "n_hours_included_run2"]].min(axis=1).astype(int)
    merged["n_hours_excluded_outlier"] = merged[["n_hours_excluded_outlier_run1", "n_hours_excluded_outlier_run2"]].sum(axis=1).astype(int)
    merged = merged[["year", "month", "sensor_name", "alpha_run1", "alpha_run2", "n_hours_included", "n_hours_excluded_outlier"]]
    if ((merged[["alpha_run1", "alpha_run2"]] < 1).any().any() or (merged[["alpha_run1", "alpha_run2"]] > 200).any().any()):
        fail("A monthly correction factor falls outside [1, 200], indicating a data alignment problem.")
    return merged.sort_values(["month", "sensor_name"])


def outside_hull(train_xy: np.ndarray, point_xy: np.ndarray) -> bool:
    try:
        return bool(Delaunay(train_xy).find_simplex(point_xy.reshape(1, -1))[0] < 0)
    except QhullError:
        return True


def idw_alpha(train: pd.DataFrame, held_xy: np.ndarray, run: dict[str, str]) -> float:
    sensor_alpha = train.groupby("sensor_name")["log_ratio"].mean().pipe(np.exp).reset_index(name="alpha")
    coords = train.groupby("sensor_name")[["sensor_utm_easting", "sensor_utm_northing"]].first().reset_index()
    sensor_alpha = sensor_alpha.merge(coords, on="sensor_name", how="inner", validate="one_to_one")
    xy = sensor_alpha[["sensor_utm_easting", "sensor_utm_northing"]].to_numpy(float)
    dist = np.linalg.norm(xy - held_xy, axis=1)
    if (dist == 0).any():
        return float(sensor_alpha.loc[dist == 0, "alpha"].iloc[0])
    weights = 1.0 / np.power(dist, 2)
    return float(np.sum(weights * sensor_alpha["alpha"].to_numpy(float)) / np.sum(weights))


def valid_ratio_frame(compare: pd.DataFrame, run: dict[str, str]) -> tuple[pd.DataFrame, int]:
    model_col = run["model_col"]
    ratio = compare["c_obs_ugm3"] / compare[model_col]
    positive = (
        compare["c_obs_ugm3"].notna()
        & compare[model_col].notna()
        & (compare["c_obs_ugm3"] > 0)
        & (compare[model_col] > 0)
        & ~compare[run["calm_col"]].astype(bool)
    )
    valid = positive & (ratio >= 0.001) & (ratio <= 1000)
    outliers = int((positive & ~valid).sum())
    out = compare.loc[valid].copy()
    out["ratio"] = ratio.loc[valid]
    out["log_ratio"] = np.log(out["ratio"])
    counts = out.groupby("sensor_name").size()
    insufficient = counts[counts < 500]
    if len(counts) < 8 or not insufficient.empty:
        fail(f"Fewer than 8 sensors or unstable sensors have >=500 valid hours for {model_col}: {insufficient.to_dict()}")
    return out, outliers


def run_loocv(compare: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, float]]:
    print("\nPHASE 5 LOOCV EMISSION CORRECTION")
    sensors = sorted(compare["sensor_name"].unique())
    print(f"Sensors ({len(sensors)}): {sensors}")
    if len(sensors) != 11:
        fail(f"Expected 11 sensors, found {len(sensors)}.")

    print("\nHourly transfer matrices")
    for col_name in ["c_obs_ugm3", "c_model_run1_ugm3", "c_model_run2_ugm3"]:
        mat = compare.pivot(index="datetime", columns="sensor_name", values=col_name)
        print(f"{col_name}: shape={mat.shape}")
        print(mat.head().to_string())
        if mat.shape != (8581, 11):
            fail(f"{col_name} matrix shape {mat.shape} does not match expected (8581, 11).")

    calm_hours = int(compare.groupby("datetime")["is_calm_hour_run2"].first().sum())
    print(f"Calm hours excluded from factor fitting but retained for reporting: {calm_hours}")

    alpha_globals = {}
    outlier_counts = {}
    valid_frames = {}
    for run_key, run in RUNS.items():
        vf, outliers = valid_ratio_frame(compare, run)
        alpha = float(np.exp(vf["log_ratio"].mean()))
        alpha_globals[run_key] = alpha
        outlier_counts[run_key] = outliers
        valid_frames[run_key] = vf
        print(f"{run_key} alpha_global={alpha:.6f}; outlier rows excluded={outliers}")
        if not (5 <= alpha <= 50):
            fail(f"{run_key} alpha_global {alpha:.6f} outside required [5, 50].")

    corr = correction_rows(compare)
    print("\nMonthly geometric correction surface:")
    print(corr.to_string(index=False))

    fold_rows = []
    sensor_metric_rows = []
    extrapolations = []
    fold_alpha_records = []
    for fold_number, sensor in enumerate(sensors, start=1):
        held = compare[compare["sensor_name"] == sensor].copy()
        held_xy = held[["sensor_utm_easting", "sensor_utm_northing"]].iloc[0].to_numpy(float)
        pred_base = pd.DataFrame(
            {
                "datetime": held["datetime"],
                "sensor_name": held["sensor_name"],
                "c_obs": held["c_obs_ugm3"],
                "is_high_conc_hour": held["c_obs_ugm3"] > 5,
                "fold_number": fold_number,
            }
        )
        for run_key, run in RUNS.items():
            train = valid_frames[run_key][valid_frames[run_key]["sensor_name"] != sensor].copy()
            alpha_global = float(np.exp(train["log_ratio"].mean()))
            held_outside = outside_hull(
                train.groupby("sensor_name")[["sensor_utm_easting", "sensor_utm_northing"]].first().to_numpy(float),
                held_xy,
            )
            alpha_spatial = idw_alpha(train, held_xy, run)
            if not (1 <= alpha_global <= 200 and 1 <= alpha_spatial <= 200):
                fail(f"Fold {fold_number} {sensor} {run_key} alpha outside [1, 200].")
            if held_outside:
                extrapolations.append(f"{sensor} {run_key}")
            fold_alpha_records.append(
                {
                    "run": run_key,
                    "fold_number": fold_number,
                    "sensor_name": sensor,
                    "alpha_global": alpha_global,
                    "alpha_idw": alpha_spatial,
                    "outside_training_hull": held_outside,
                }
            )
            fold = pred_base.copy()
            fold["run"] = run_key
            fold["c_model_baseline"] = held[run["model_col"]].to_numpy(float)
            fold["c_model_corrected_global"] = alpha_global * fold["c_model_baseline"]
            fold["c_model_corrected_idw"] = alpha_spatial * fold["c_model_baseline"]
            fold["alpha_global_applied"] = alpha_global
            fold["alpha_idw_applied"] = alpha_spatial
            fold["is_calm_hour"] = held[run["calm_col"]].to_numpy(bool)
            fold["outside_training_hull"] = held_outside
            fold_rows.append(fold)
            for config, pred_col in [
                (run["baseline_name"], "c_model_baseline"),
                (run["global_name"], "c_model_corrected_global"),
                (run["idw_name"], "c_model_corrected_idw"),
            ]:
                metrics = metrics_for_subsets(fold, pred_col)
                metrics.update({"sensor_name": sensor, "fold_number": fold_number, "model_configuration": config, "run": run_key})
                if any(pd.isna(v) for v in metrics.values() if isinstance(v, (int, float, np.number))):
                    fail(f"NaN metric produced for fold {fold_number}, sensor {sensor}, config {config}.")
                sensor_metric_rows.append(metrics)

    fold_predictions = pd.concat(fold_rows, ignore_index=True)
    if len(fold_predictions) != 77878 * 2:
        fail(f"Internal run-specific fold predictions expected 155,756 rows, found {len(fold_predictions)}.")

    overall_rows = []
    for run_key, run in RUNS.items():
        subset = fold_predictions[fold_predictions["run"] == run_key]
        for config, pred_col in [
            (run["baseline_name"], "c_model_baseline"),
            (run["global_name"], "c_model_corrected_global"),
            (run["idw_name"], "c_model_corrected_idw"),
        ]:
            metrics = metrics_for_subsets(subset, pred_col)
            metrics.update({"model_configuration": config, "run": run_key})
            if any(pd.isna(v) for v in metrics.values() if isinstance(v, (int, float, np.number))):
                fail(f"NaN metric produced for overall config {config}.")
            overall_rows.append(metrics)

    overall = pd.DataFrame(overall_rows)
    sensor_metrics = pd.DataFrame(sensor_metric_rows)
    alpha_df = pd.DataFrame(fold_alpha_records)

    for run_key, run in RUNS.items():
        baseline = overall.loc[overall["model_configuration"] == run["baseline_name"], "all_FAC2"].iloc[0]
        best = overall.loc[
            overall["model_configuration"].isin([run["global_name"], run["idw_name"]]), "all_FAC2"
        ].max()
        if best <= baseline:
            print(f"WARNING: {run_key} corrected FAC2 ({best:.6f}) does not exceed baseline FAC2 ({baseline:.6f}).")
    if overall.shape[0] != 6:
        fail(f"loocv_overall_metrics must contain exactly 6 rows; computed {overall.shape[0]}.")
    if sensor_metrics["sensor_name"].nunique() != 11:
        fail("Not all 11 sensors appear in LOOCV sensor metrics.")

    return corr, overall, sensor_metrics, fold_predictions, {
        "alpha_global_run1": alpha_globals["run1"],
        "alpha_global_run2": alpha_globals["run2"],
        "outliers_run1": outlier_counts["run1"],
        "outliers_run2": outlier_counts["run2"],
        "calm_hours": calm_hours,
        "extrapolation_count": len(extrapolations),
    }


def calm_analysis(compare: pd.DataFrame) -> pd.DataFrame:
    calm_hours = compare.groupby("datetime")["is_calm_hour_run2"].first()
    calm_datetimes = set(calm_hours[calm_hours].index)
    rows = []
    total_obs = compare["c_obs_ugm3"].sum()
    for sensor, grp in compare.groupby("sensor_name"):
        calm = grp[grp["datetime"].isin(calm_datetimes)]
        obs = calm["c_obs_ugm3"]
        model_nonzero = calm["c_model_run2_ugm3"].replace(0, np.nan)
        rows.append(
            {
                "sensor_name": sensor,
                "calm_sensor_hour_rows": len(calm),
                "calm_unique_hours": calm["datetime"].nunique(),
                "obs_mean_ugm3": obs.mean(),
                "obs_p25_ugm3": obs.quantile(0.25),
                "obs_p50_ugm3": obs.quantile(0.50),
                "obs_p75_ugm3": obs.quantile(0.75),
                "obs_p95_ugm3": obs.quantile(0.95),
                "correction_factor_needed_if_not_zeroed": np.nan if model_nonzero.notna().sum() == 0 else float((obs / model_nonzero).mean()),
                "fraction_total_observed_exposure_during_calm": float(obs.sum() / total_obs),
                "regulatory_interpretation": "AERMOD structural calm-hour zeroing limitation, not an EDF data-quality issue.",
            }
        )
    return pd.DataFrame(rows)


def save_validation_metrics(compare: pd.DataFrame) -> None:
    rows = []
    sensor_rows = []
    for run_key, run in RUNS.items():
        base = pd.DataFrame(
            {
                "c_obs": compare["c_obs_ugm3"],
                "pred": compare[run["model_col"]],
                "is_calm_hour": compare[run["calm_col"]],
                "sensor_name": compare["sensor_name"],
            }
        )
        m = metrics_for_subsets(base, "pred")
        m.update({"model_configuration": run["baseline_name"]})
        rows.append(m)
        for sensor, grp in base.groupby("sensor_name"):
            sm = metrics_for_subsets(grp, "pred")
            sm.update({"model_configuration": run["baseline_name"], "sensor_name": sensor})
            sensor_rows.append(sm)
    pd.DataFrame(rows).to_csv(ROOT_OVERALL, index=False)
    pd.DataFrame(sensor_rows).to_csv(ROOT_SENSOR, index=False)
    calm_analysis(compare).to_csv(ROOT_CALM, index=False)
    print("\nValidation overall metrics:")
    print(pd.DataFrame(rows).to_string(index=False))
    print("\nValidation sensor metrics:")
    print(pd.DataFrame(sensor_rows).to_string(index=False))
    print("\nValidation calm analysis:")
    print(calm_analysis(compare).to_string(index=False))


def write_summary(overall: pd.DataFrame, info: dict[str, float], calm_df: pd.DataFrame) -> str:
    def fac2(config: str) -> float:
        return float(overall.loc[overall["model_configuration"] == config, "all_FAC2"].iloc[0])

    run1_best_name = max(["corrected_global_run1", "corrected_idw_run1"], key=fac2)
    run2_best_name = max(["corrected_global_run2", "corrected_idw_run2"], key=fac2)
    calm_exposure = float(calm_df["fraction_total_observed_exposure_during_calm"].sum())
    text = f"""LOOCV emission correction summary

SRCGROUP context: both control files used SRCGROUP ALL only, so this implementation uses global and IDW-interpolated scalar correction factors. Per-facility inverse modeling was not attempted.

Global geometric mean correction factors:
Run 1 point-ready stacks alpha_global = {info['alpha_global_run1']:.3f}
Run 2 all-sector screening alpha_global = {info['alpha_global_run2']:.3f}

LOOCV FAC2:
Run 1 baseline FAC2 = {fac2('baseline_run1'):.4f}; best corrected = {fac2(run1_best_name):.4f} ({run1_best_name}).
Run 2 baseline FAC2 = {fac2('baseline_run2'):.4f}; best corrected = {fac2(run2_best_name):.4f} ({run2_best_name}).

Calm-hour finding:
The comparison includes {int(info['calm_hours'])} calm hours. AERMOD predicts zero during these hours in both runs, so scalar emission correction cannot recover calm-hour exposure; it only scales nonzero dispersion predictions. Observed calm-hour benzene represents {calm_exposure:.3%} of annual observed sensor exposure in this comparison.

Limitations:
The correction is an empirical inverse-modeling screen, not a replacement for source-specific emissions reconciliation. Run 2 uses interim county AREA proxies for nonpoint/on-road emissions, EDF coordinates include several user-supplied likely matches, and IDW correction is spatial interpolation from 10 monitors per fold. Calm-hour zeroing remains a regulatory model limitation rather than a sensor data-quality issue.
"""
    (LOOCV_OUT / "loocv_summary.txt").write_text(text)
    return text


def final_checks() -> None:
    required = [
        ROOT_COMPARE,
        ROOT_OVERALL,
        ROOT_SENSOR,
        ROOT_CALM,
        LOOCV_OUT / "loocv_correction_factors.csv",
        LOOCV_OUT / "loocv_overall_metrics.csv",
        LOOCV_OUT / "loocv_sensor_metrics.csv",
        LOOCV_OUT / "loocv_fold_predictions.csv",
        LOOCV_OUT / "loocv_calm_analysis.csv",
        LOOCV_OUT / "loocv_summary.txt",
    ]
    print("\nFINAL DELIVERABLE CHECKLIST")
    for path in required:
        require_file(path)
        print(f"{path} {path.stat().st_size} bytes")
    overall = pd.read_csv(LOOCV_OUT / "loocv_overall_metrics.csv")
    if len(overall) != 6:
        fail("loocv_overall_metrics.csv does not contain exactly 6 rows.")
    sensors = pd.read_csv(LOOCV_OUT / "loocv_sensor_metrics.csv")["sensor_name"].nunique()
    if sensors != 11:
        fail(f"loocv_sensor_metrics.csv contains {sensors} sensors, expected 11.")
    fold_rows = len(pd.read_csv(LOOCV_OUT / "loocv_fold_predictions.csv"))
    if fold_rows != 77878:
        fail(f"loocv_fold_predictions.csv row count {fold_rows} does not match 77,878.")
    run2_base = float(overall.loc[overall["model_configuration"] == "baseline_run2", "all_FAC2"].iloc[0])
    run2_best = float(overall.loc[overall["model_configuration"].isin(["corrected_global_run2", "corrected_idw_run2"]), "all_FAC2"].max())
    if run2_best <= run2_base:
        fail(f"Run 2 corrected FAC2 {run2_best:.6f} does not exceed baseline FAC2 {run2_base:.6f}.")


def main() -> None:
    for path in [BASE / "progress.md", BASE / "lessons.md"]:
        require_file(path)
        _ = path.read_text(errors="replace")
    print_inventory()
    print_postfile_samples()

    compare = regenerate_validation_tables()
    save_validation_metrics(compare)

    require_file(ROOT_COMPARE)
    require_file(ROOT_OVERALL)
    require_file(ROOT_SENSOR)
    require_file(ROOT_CALM)

    LOOCV_OUT.mkdir(exist_ok=True)
    corr, overall, sensor_metrics, fold_predictions_long, info = run_loocv(compare)
    calm_df = calm_analysis(compare)

    corr.to_csv(LOOCV_OUT / "loocv_correction_factors.csv", index=False)
    overall.to_csv(LOOCV_OUT / "loocv_overall_metrics.csv", index=False)
    sensor_metrics.to_csv(LOOCV_OUT / "loocv_sensor_metrics.csv", index=False)
    calm_df.to_csv(LOOCV_OUT / "loocv_calm_analysis.csv", index=False)

    # Required prediction table is one row per held-out sensor-hour. Include both
    # runs' baseline/corrected predictions side by side to preserve the documented
    # 77,878-row comparison surface.
    wide_parts = []
    for run_key in RUNS:
        sub = fold_predictions_long[fold_predictions_long["run"] == run_key].copy()
        rename = {
            "c_model_baseline": f"c_model_baseline_{run_key}",
            "c_model_corrected_global": f"c_model_corrected_global_{run_key}",
            "c_model_corrected_idw": f"c_model_corrected_idw_{run_key}",
            "alpha_global_applied": f"alpha_global_applied_{run_key}",
            "alpha_idw_applied": f"alpha_idw_applied_{run_key}",
        }
        keep = ["datetime", "sensor_name", "c_obs", "is_calm_hour", "is_high_conc_hour", "fold_number"] + list(rename)
        wide_parts.append(sub[keep].rename(columns=rename))
    fold_wide = wide_parts[0].merge(
        wide_parts[1],
        on=["datetime", "sensor_name", "c_obs", "is_calm_hour", "is_high_conc_hour", "fold_number"],
        how="inner",
        validate="one_to_one",
    )
    fold_wide.to_csv(LOOCV_OUT / "loocv_fold_predictions.csv", index=False)

    summary = write_summary(overall, info, calm_df)
    final_checks()
    print("\n" + summary)


if __name__ == "__main__":
    main()
