#!/usr/bin/env python3
"""Compare baseline and EER event-augmented AERMOD sensor validation runs."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from validate_aermod_2021_sensors import (
    AERMOD_RUN,
    BENZENE_UGM3_PER_PPB,
    EDF_HOURLY,
    OUTPUTS,
    add_peak_capture,
    parse_postfile,
    parse_sfc_flags,
)


CONFIGS = {
    "H0_baseline_point": "run1_point_edf_sensors_hourly_2021.post",
    "H1_shipchannel_events": "h1_shipchannel_events_edf_sensors_hourly_2021.post",
    "H2_shipchannel_plus_dow": "h2_shipchannel_plus_dow_events_edf_sensors_hourly_2021.post",
}

SELECTED_SENSORS = {
    "Channelview",
    "Channelview Drive Water Tower",
    "Galena Park",
    "HRM-7 W Baytown",
    "Lynchburg Ferry",
    "Houston Milby Park",
    "HRM-3 Haden Road",
}


def safe_corr(obs: pd.Series, pred: pd.Series, method: str = "pearson") -> float:
    if len(obs) < 2 or obs.std(ddof=0) == 0 or pred.std(ddof=0) == 0:
        return np.nan
    return float(obs.corr(pred, method=method))


def metrics(df: pd.DataFrame) -> dict[str, object]:
    obs = df["obs_ugm3"].astype(float)
    pred = df["aermod_conc_ugm3"].astype(float)
    n = len(df)
    eps = 1e-12
    ratio = pred / obs.clip(lower=eps)
    obs_sum = obs.sum()
    obs_peaks = int(df["obs_peak_event"].sum()) if "obs_peak_event" in df else 0
    return {
        "n": n,
        "mean_obs_ugm3": float(obs.mean()) if n else np.nan,
        "mean_pred_ugm3": float(pred.mean()) if n else np.nan,
        "nmb": float((pred.sum() - obs_sum) / obs_sum) if obs_sum > 0 else np.nan,
        "fractional_bias_fb": float(2.0 * (obs.mean() - pred.mean()) / (obs.mean() + pred.mean()))
        if n and (obs.mean() + pred.mean()) > 0
        else np.nan,
        "fac2": float(((ratio >= 0.5) & (ratio <= 2.0)).mean()) if n else np.nan,
        "pearson_r": safe_corr(obs, pred, "pearson"),
        "spearman_rho": safe_corr(obs, pred, "spearman"),
        "rmse_ugm3": float(np.sqrt(np.mean((pred - obs) ** 2))) if n else np.nan,
        "mean_bias_ugm3": float((pred - obs).mean()) if n else np.nan,
        "obs_peak_events": obs_peaks,
        "peak_event_capture_rate": float(df["peak_event_captured"].sum() / obs_peaks) if obs_peaks else np.nan,
    }


def build_metrics(compare: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    overall_rows = []
    for model_config, grp in compare.groupby("model_config"):
        for calm_filter, subset in [
            ("all_rows", grp),
            ("noncalm_only", grp[~grp["calm_hour_flag"]]),
            ("calm_only", grp[grp["calm_hour_flag"]]),
        ]:
            row = metrics(subset)
            row["model_config"] = model_config
            row["calm_filter"] = calm_filter
            overall_rows.append(row)

    sensor_rows = []
    for (model_config, site_id), grp in compare.groupby(["model_config", "site_id"]):
        row = metrics(grp)
        row["model_config"] = model_config
        row["site_id"] = site_id
        row["site_name"] = grp["site_name"].iloc[0]
        sensor_rows.append(row)

    event_delta = (
        compare.pivot_table(
            index=["site_id", "site_name", "reading_datetime", "obs_ugm3", "calm_hour_flag"],
            columns="model_config",
            values="aermod_conc_ugm3",
            aggfunc="first",
        )
        .reset_index()
        .rename_axis(None, axis=1)
    )
    if {"H0_baseline_point", "H1_shipchannel_events", "H2_shipchannel_plus_dow"}.issubset(event_delta.columns):
        event_delta["h1_minus_h0_ugm3"] = event_delta["H1_shipchannel_events"] - event_delta["H0_baseline_point"]
        event_delta["h2_minus_h0_ugm3"] = event_delta["H2_shipchannel_plus_dow"] - event_delta["H0_baseline_point"]
        event_delta["h2_minus_h1_ugm3"] = event_delta["H2_shipchannel_plus_dow"] - event_delta["H1_shipchannel_events"]

    overall = pd.DataFrame(overall_rows)
    sensor = pd.DataFrame(sensor_rows)
    selected = sensor[sensor["site_name"].isin(SELECTED_SENSORS)].copy()
    return overall, sensor, selected, event_delta


def main() -> None:
    print("Parsing H0/H1/H2 AERMOD postfiles...")
    modeled = []
    for model_config, post_name in CONFIGS.items():
        post_path = AERMOD_RUN / post_name
        if not post_path.exists() or post_path.stat().st_size == 0:
            raise FileNotFoundError(post_path)
        modeled.append(parse_postfile(model_config, post_path))
    modeled_df = pd.concat(modeled, ignore_index=True)

    print("Joining EDF hourly observations and met flags...")
    edf = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, parse_dates=["reading_datetime"], low_memory=False)
    edf = edf[
        edf["has_provided_coordinates"].astype(bool)
        & edf["sensor_available"].astype(bool)
        & edf["met_available"].astype(bool)
    ].copy()
    edf["obs_ugm3"] = pd.to_numeric(edf["benzene_ppb_num"], errors="coerce") * BENZENE_UGM3_PER_PPB
    edf = edf.dropna(subset=["obs_ugm3"])

    sfc_flags = parse_sfc_flags()
    compare = modeled_df.merge(
        edf[["site_id", "reading_datetime", "benzene_ppb_num", "obs_ugm3", "categorization"]],
        on=["site_id", "reading_datetime"],
        how="inner",
    )
    compare = compare.merge(
        sfc_flags[["reading_datetime", "sfc_ref_ws", "sfc_ref_wd", "sfc_status", "calm_hour_flag"]],
        on="reading_datetime",
        how="left",
    )
    compare = add_peak_capture(compare)

    overall, sensor, selected, event_delta = build_metrics(compare)

    compare.to_csv(OUTPUTS / "event_augmented_aermod_compare_2021.csv", index=False)
    modeled_df.to_csv(OUTPUTS / "event_augmented_aermod_hourly_modeled_2021.csv", index=False)
    overall.to_csv(OUTPUTS / "event_augmented_aermod_overall_metrics_2021.csv", index=False)
    sensor.to_csv(OUTPUTS / "event_augmented_aermod_sensor_metrics_2021.csv", index=False)
    selected.to_csv(OUTPUTS / "event_augmented_aermod_selected_sensor_metrics_2021.csv", index=False)
    event_delta.to_csv(OUTPUTS / "event_augmented_aermod_hourly_event_deltas_2021.csv", index=False)

    display_cols = [
        "model_config",
        "calm_filter",
        "n",
        "mean_obs_ugm3",
        "mean_pred_ugm3",
        "nmb",
        "fac2",
        "pearson_r",
        "spearman_rho",
        "rmse_ugm3",
        "peak_event_capture_rate",
    ]
    print("\nOverall metrics:")
    print(overall[display_cols].to_string(index=False))

    print("\nSelected sensor metrics:")
    sensor_cols = ["model_config", "site_name", "mean_pred_ugm3", "nmb", "fac2", "pearson_r", "spearman_rho", "peak_event_capture_rate"]
    print(selected[sensor_cols].sort_values(["site_name", "model_config"]).to_string(index=False))

    if {"h1_minus_h0_ugm3", "h2_minus_h0_ugm3", "h2_minus_h1_ugm3"}.issubset(event_delta.columns):
        print("\nEvent concentration deltas by sensor:")
        delta_summary = (
            event_delta.groupby("site_name")
            .agg(
                mean_h1_minus_h0_ugm3=("h1_minus_h0_ugm3", "mean"),
                max_h1_minus_h0_ugm3=("h1_minus_h0_ugm3", "max"),
                mean_h2_minus_h0_ugm3=("h2_minus_h0_ugm3", "mean"),
                max_h2_minus_h0_ugm3=("h2_minus_h0_ugm3", "max"),
                mean_h2_minus_h1_ugm3=("h2_minus_h1_ugm3", "mean"),
                max_h2_minus_h1_ugm3=("h2_minus_h1_ugm3", "max"),
            )
            .reset_index()
        )
        delta_summary.to_csv(OUTPUTS / "event_augmented_aermod_sensor_delta_summary_2021.csv", index=False)
        print(delta_summary.to_string(index=False))


if __name__ == "__main__":
    main()
