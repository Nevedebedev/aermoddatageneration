from __future__ import annotations

import math
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run_2021"
AERMET_RUN = WORKSPACE / "aermet_run_2021"
AERMOD_EXE = Path("/Users/neevpratap/aermod_build/executables/aermod")

EDF_HOURLY = OUTPUTS / "edf_aermod_hourly_match_2021_with_coords.csv"
RECEPTOR_MAP = AERMOD_RUN / "receptors_edf_sensors_2021_map.csv"
SENSOR_RECEPTORS = AERMOD_RUN / "receptors_edf_sensors_2021.rou"
SFC_FILE = AERMET_RUN / "houston_2021.sfc"

BENZENE_UGM3_PER_PPB = 78.11 / 24.45

CONFIGS = {
    "run1_point": {
        "title": "Run 1 point-ready stacks",
        "source_file": "run1_point_sources_2021.so",
        "input": "aermod_run1_point_edf_sensors_2021met.inp",
        "output": "aermod_run1_point_edf_sensors_2021met.out",
        "post": "run1_point_edf_sensors_hourly_2021met.post",
        "summary": "run1_point_edf_sensors_2021met.sum",
    },
    "run2_all": {
        "title": "Run 2 all-sector screening",
        "source_file": "run2_all_sources_2021.so",
        "input": "aermod_run2_all_edf_sensors_2021met.inp",
        "output": "aermod_run2_all_edf_sensors_2021met.out",
        "post": "run2_all_edf_sensors_hourly_2021met.post",
        "summary": "run2_all_edf_sensors_2021met.sum",
    },
}


def parse_sfc_flags() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    with SFC_FILE.open(errors="replace") as f:
        header = next(f)
        for line in f:
            parts = line.split()
            if len(parts) < 27:
                continue
            try:
                yy, mo, dy, hr = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[4])
                ref_ws = float(parts[15])
                ref_wd = float(parts[16])
                met_status = parts[25]
            except (ValueError, IndexError):
                continue
            rows.append(
                {
                    "aermod_date": f"20{yy:02d}-{mo:02d}-{dy:02d}",
                    "aermod_hour": hr,
                    "reading_datetime": pd.Timestamp(year=2000 + yy, month=mo, day=dy) + pd.Timedelta(hours=hr - 1),
                    "sfc_ref_ws": ref_ws,
                    "sfc_ref_wd": ref_wd,
                    "sfc_status": met_status,
                    "calm_hour_flag": ref_ws <= 0.0,
                    "missing_met_hour_flag": met_status == "NAD",
                }
            )
    return pd.DataFrame(rows)


def write_control_files() -> None:
    for model_config, cfg in CONFIGS.items():
        text = f"""CO STARTING
   TITLEONE HGB benzene 2021 EDF sensor validation with rerun 2021 met
   TITLETWO {cfg['title']}
   MODELOPT CONC
   AVERTIME 1 ANNUAL
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN
CO FINISHED

SO STARTING
   INCLUDED {cfg['source_file']}
   URBANSRC ALL
   SRCGROUP ALL
SO FINISHED

RE STARTING
   INCLUDED {SENSOR_RECEPTORS.name}
RE FINISHED

ME STARTING
   SURFFILE ../aermet_run_2021/houston_2021.sfc
   PROFFILE ../aermet_run_2021/houston_2021.pfl
   SURFDATA 722440 2021 KHOU
   UAIRDATA 72240 2021 LCH
   PROFBASE 0.0 METERS
ME FINISHED

OU STARTING
   POSTFILE 1 ALL PLOT {cfg['post']}
   POSTFILE ANNUAL ALL PLOT {model_config}_edf_sensors_annual_2021met.post
   SUMMFILE {cfg['summary']}
OU FINISHED
"""
        (AERMOD_RUN / cfg["input"]).write_text(text)


def run_aermod_configs() -> list[dict[str, object]]:
    statuses: list[dict[str, object]] = []
    for model_config, cfg in CONFIGS.items():
        inp = AERMOD_RUN / cfg["input"]
        out = AERMOD_RUN / cfg["output"]
        post = AERMOD_RUN / cfg["post"]
        if post.exists() and post.stat().st_size > 0 and out.exists() and out.stat().st_size > 0:
            statuses.append(
                {
                    "model_config": model_config,
                    "returncode": 0,
                    "elapsed_seconds": 0.0,
                    "input_file": str(inp.relative_to(WORKSPACE)),
                    "output_file": str(out.relative_to(WORKSPACE)),
                    "postfile": str(post.relative_to(WORKSPACE)),
                    "run_action": "skipped_existing_postfile",
                }
            )
            continue
        start = time.time()
        proc = subprocess.run([str(AERMOD_EXE), inp.name, out.name], cwd=AERMOD_RUN)
        elapsed = time.time() - start
        statuses.append(
            {
                "model_config": model_config,
                "returncode": proc.returncode,
                "elapsed_seconds": elapsed,
                "input_file": str(inp.relative_to(WORKSPACE)),
                "output_file": str(out.relative_to(WORKSPACE)),
                "postfile": str(post.relative_to(WORKSPACE)),
                "run_action": "ran_aermod",
            }
        )
        if proc.returncode != 0:
            raise SystemExit(f"{model_config} AERMOD failed with exit code {proc.returncode}")
    return statuses


def parse_postfile(model_config: str, post_path: Path) -> pd.DataFrame:
    receptor_map = pd.read_csv(RECEPTOR_MAP, dtype={"site_id": str}).reset_index(drop=True)
    rows: list[dict[str, object]] = []
    data_started = False
    with post_path.open(errors="replace") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            if "____________" in stripped:
                data_started = True
                continue
            if not data_started or stripped.startswith("*"):
                continue
            parts = stripped.split()
            if len(parts) < 9:
                continue
            try:
                conc = float(parts[2])
                date_code = parts[8]
            except ValueError:
                continue
            rows.append({"post_row": len(rows) + 1, "aermod_conc_ugm3": conc, "post_date_code": date_code})

    parsed = pd.DataFrame(rows)
    if parsed.empty:
        return parsed
    parsed["receptor_index"] = (parsed["post_row"] - 1) % len(receptor_map)
    parsed["hour_index"] = (parsed["post_row"] - 1) // len(receptor_map)
    parsed = parsed.merge(
        receptor_map.reset_index().rename(columns={"index": "receptor_index"}),
        on="receptor_index",
        how="left",
    )
    # AERMOD date code is YYMMDDHH for 1-hour postfiles.
    parsed["yy"] = parsed["post_date_code"].astype(str).str.slice(0, 2).astype(int)
    parsed["mo"] = parsed["post_date_code"].astype(str).str.slice(2, 4).astype(int)
    parsed["dy"] = parsed["post_date_code"].astype(str).str.slice(4, 6).astype(int)
    parsed["hr"] = parsed["post_date_code"].astype(str).str.slice(6, 8).astype(int)
    parsed["aermod_date"] = parsed.apply(lambda r: f"20{int(r.yy):02d}-{int(r.mo):02d}-{int(r.dy):02d}", axis=1)
    parsed["aermod_hour"] = parsed["hr"]
    parsed["reading_datetime"] = pd.to_datetime(parsed["aermod_date"]) + pd.to_timedelta(parsed["aermod_hour"] - 1, unit="h")
    parsed["model_config"] = model_config
    keep = [
        "model_config",
        "site_id",
        "site_name",
        "cams_id",
        "reading_datetime",
        "aermod_date",
        "aermod_hour",
        "aermod_conc_ugm3",
        "post_date_code",
        "utm_e_m",
        "utm_n_m",
        "coordinate_confidence",
    ]
    return parsed[[c for c in keep if c in parsed.columns]]


def build_dropout_summary(sfc_flags: pd.DataFrame) -> pd.DataFrame:
    df = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, parse_dates=["reading_datetime"], low_memory=False)
    df = df.merge(
        sfc_flags[["reading_datetime", "calm_hour_flag", "missing_met_hour_flag"]],
        on="reading_datetime",
        how="left",
    )
    df["dropout_reason"] = "included"
    df.loc[~df["has_provided_coordinates"].astype(bool), "dropout_reason"] = "missing_sensor_coordinates"
    df.loc[df["has_provided_coordinates"].astype(bool) & ~df["sensor_available"].astype(bool), "dropout_reason"] = "missing_sensor_reading"
    df.loc[
        df["has_provided_coordinates"].astype(bool)
        & df["sensor_available"].astype(bool)
        & ~df["met_available"].astype(bool),
        "dropout_reason",
    ] = "missing_met_hour"
    df.loc[
        df["has_provided_coordinates"].astype(bool)
        & df["sensor_available"].astype(bool)
        & df["met_available"].astype(bool),
        "dropout_reason",
    ] = "included"
    out = (
        df.groupby("dropout_reason", dropna=False)
        .agg(
            rows=("site_id", "size"),
            unique_hours=("reading_datetime", "nunique"),
            calm_rows=("calm_hour_flag", "sum"),
            sensor_available_rows=("sensor_available", "sum"),
            met_available_rows=("met_available", "sum"),
        )
        .reset_index()
    )
    out["share_of_all_rows"] = out["rows"] / len(df)
    return out


def chang_hanna_metrics(df: pd.DataFrame) -> dict[str, object]:
    obs = df["obs_ugm3"].astype(float).to_numpy()
    pred = df["aermod_conc_ugm3"].astype(float).to_numpy()
    n = len(df)
    mean_o = float(np.mean(obs)) if n else np.nan
    mean_p = float(np.mean(pred)) if n else np.nan
    eps = 1e-9
    pos = (obs > 0) & (pred > 0)
    return {
        "n": n,
        "mean_obs_ugm3": mean_o,
        "mean_pred_ugm3": mean_p,
        "fractional_bias_fb": float(2.0 * (mean_o - mean_p) / (mean_o + mean_p)) if mean_o + mean_p > 0 else np.nan,
        "nmse": float(np.mean((pred - obs) ** 2) / (mean_p * mean_o)) if mean_p > 0 and mean_o > 0 else np.nan,
        "fac2": float(np.mean((pred / np.maximum(obs, eps) >= 0.5) & (pred / np.maximum(obs, eps) <= 2.0))) if n else np.nan,
        "mg": float(np.exp(np.mean(np.log(np.maximum(pred[pos], eps)) - np.log(np.maximum(obs[pos], eps))))) if pos.any() else np.nan,
        "vg": float(np.exp(np.mean((np.log(np.maximum(pred[pos], eps)) - np.log(np.maximum(obs[pos], eps))) ** 2))) if pos.any() else np.nan,
        "pearson_r": float(np.corrcoef(obs, pred)[0, 1]) if n > 1 and np.std(obs) > 0 and np.std(pred) > 0 else np.nan,
        "rmse_ugm3": float(np.sqrt(np.mean((pred - obs) ** 2))) if n else np.nan,
        "mean_bias_ugm3": float(np.mean(pred - obs)) if n else np.nan,
    }


def add_peak_capture(compare: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for (model_config, site_id), grp in compare.groupby(["model_config", "site_id"]):
        grp = grp.copy()
        obs_thr = grp["obs_ugm3"].quantile(0.95)
        pred_thr = grp["aermod_conc_ugm3"].quantile(0.95)
        grp["obs_peak_event"] = grp["obs_ugm3"] >= obs_thr
        grp["model_peak_event"] = grp["aermod_conc_ugm3"] >= pred_thr
        grp["peak_event_captured"] = grp["obs_peak_event"] & grp["model_peak_event"]
        grp["obs_peak_threshold_ugm3"] = obs_thr
        grp["model_peak_threshold_ugm3"] = pred_thr
        frames.append(grp)
    return pd.concat(frames, ignore_index=True)


def build_metrics(compare: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    overall_rows = []
    for model_config, grp in compare.groupby("model_config"):
        for calm_filter, subset in [
            ("all_rows", grp),
            ("noncalm_only", grp[~grp["calm_hour_flag"]]),
            ("calm_only", grp[grp["calm_hour_flag"]]),
        ]:
            metrics = chang_hanna_metrics(subset)
            metrics["model_config"] = model_config
            metrics["calm_filter"] = calm_filter
            if len(subset):
                obs_peaks = subset["obs_peak_event"].sum()
                metrics["peak_event_capture_rate"] = (
                    subset["peak_event_captured"].sum() / obs_peaks if obs_peaks else np.nan
                )
                metrics["obs_peak_events"] = int(obs_peaks)
            overall_rows.append(metrics)

    sensor_rows = []
    for (model_config, site_id), grp in compare.groupby(["model_config", "site_id"]):
        metrics = chang_hanna_metrics(grp)
        metrics["model_config"] = model_config
        metrics["site_id"] = site_id
        metrics["site_name"] = grp["site_name"].iloc[0]
        obs_peaks = grp["obs_peak_event"].sum()
        metrics["peak_event_capture_rate"] = grp["peak_event_captured"].sum() / obs_peaks if obs_peaks else np.nan
        metrics["obs_peak_events"] = int(obs_peaks)
        sensor_rows.append(metrics)

    calm = (
        compare.groupby(["model_config", "calm_hour_flag"])
        .agg(
            rows=("site_id", "size"),
            unique_hours=("reading_datetime", "nunique"),
            mean_obs_ugm3=("obs_ugm3", "mean"),
            median_obs_ugm3=("obs_ugm3", "median"),
            p95_obs_ugm3=("obs_ugm3", lambda s: s.quantile(0.95)),
            mean_pred_ugm3=("aermod_conc_ugm3", "mean"),
            zero_pred_rows=("aermod_conc_ugm3", lambda s: int((s == 0).sum())),
        )
        .reset_index()
    )
    return pd.DataFrame(overall_rows), pd.DataFrame(sensor_rows), calm


def main() -> None:
    print("Writing AERMOD sensor validation controls...")
    write_control_files()
    print("Running AERMOD Run 1 and Run 2 at EDF sensor receptors...")
    statuses = run_aermod_configs()

    print("Parsing AERMOD postfiles...")
    modeled = []
    for model_config, cfg in CONFIGS.items():
        modeled.append(parse_postfile(model_config, AERMOD_RUN / cfg["post"]))
    modeled_df = pd.concat(modeled, ignore_index=True)

    sfc_flags = parse_sfc_flags()
    dropout = build_dropout_summary(sfc_flags)

    edf = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, parse_dates=["reading_datetime"], low_memory=False)
    edf = edf[
        edf["has_provided_coordinates"].astype(bool)
        & edf["sensor_available"].astype(bool)
        & edf["met_available"].astype(bool)
    ].copy()
    edf["obs_ugm3"] = pd.to_numeric(edf["benzene_ppb_num"], errors="coerce") * BENZENE_UGM3_PER_PPB
    edf = edf.dropna(subset=["obs_ugm3"])

    compare = modeled_df.merge(
        edf[
            [
                "site_id",
                "reading_datetime",
                "benzene_ppb_num",
                "obs_ugm3",
                "categorization",
                "longitude",
                "latitude",
            ]
        ],
        on=["site_id", "reading_datetime"],
        how="inner",
    )
    compare = compare.merge(
        sfc_flags[["reading_datetime", "sfc_ref_ws", "sfc_ref_wd", "sfc_status", "calm_hour_flag", "missing_met_hour_flag"]],
        on="reading_datetime",
        how="left",
    )
    compare = add_peak_capture(compare)

    overall, sensor, calm = build_metrics(compare)

    status_df = pd.DataFrame(statuses)
    status_df.to_csv(WORKSPACE / "aermod_2021met_sensor_validation_run_status.csv", index=False)
    modeled_df.to_csv(WORKSPACE / "aermod_2021met_sensor_hourly_modeled.csv", index=False)
    compare.to_csv(WORKSPACE / "aermod_2021met_sensor_validation_compare.csv", index=False)
    dropout.to_csv(WORKSPACE / "aermod_2021met_sensor_validation_dropout_summary.csv", index=False)
    overall.to_csv(WORKSPACE / "aermod_2021met_sensor_validation_overall_metrics.csv", index=False)
    sensor.to_csv(WORKSPACE / "aermod_2021met_sensor_validation_sensor_metrics.csv", index=False)
    calm.to_csv(WORKSPACE / "aermod_2021met_sensor_validation_calm_analysis.csv", index=False)

    print("\nRun status:")
    print(status_df.to_string(index=False))
    print("\nDropout summary:")
    print(dropout.to_string(index=False))
    print("\nOverall metrics:")
    cols = [
        "model_config",
        "calm_filter",
        "n",
        "mean_obs_ugm3",
        "mean_pred_ugm3",
        "fractional_bias_fb",
        "nmse",
        "fac2",
        "pearson_r",
        "rmse_ugm3",
        "peak_event_capture_rate",
    ]
    print(overall[[c for c in cols if c in overall.columns]].to_string(index=False))
    print("\nCalm analysis:")
    print(calm.to_string(index=False))


if __name__ == "__main__":
    main()
