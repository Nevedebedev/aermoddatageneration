from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
KHOU_COMPARE = WORKSPACE / "aermod_2021met_sensor_validation_compare.csv"
KGLS_COMPARE = WORKSPACE / "aermod_kgls_2021_sensor_validation_compare.csv"

ENSEMBLE_COMPARE = WORKSPACE / "aermod_khou_kgls_ensemble_2021_sensor_validation_compare.csv"
ENSEMBLE_METRICS = WORKSPACE / "aermod_khou_kgls_ensemble_2021_sensor_validation_overall_metrics.csv"
MET_COMPARISON = WORKSPACE / "khou_kgls_ensemble_metric_comparison_2021.csv"


def require_file(path: Path) -> None:
    if not path.exists() or path.stat().st_size == 0:
        raise SystemExit(f"Required file missing or empty: {path}")


def spearman(x: np.ndarray, y: np.ndarray) -> float:
    if len(x) < 2 or np.std(x) == 0 or np.std(y) == 0:
        return float("nan")
    return float(pd.Series(x).rank().corr(pd.Series(y).rank()))


def metrics(df: pd.DataFrame, pred_col: str) -> dict[str, float]:
    obs = df["obs_ugm3"].astype(float).to_numpy()
    pred = df[pred_col].astype(float).to_numpy()
    n = len(df)
    mean_obs = float(np.mean(obs)) if n else float("nan")
    mean_pred = float(np.mean(pred)) if n else float("nan")
    eps = 1e-9
    ratio = pred / np.maximum(obs, eps)
    high = obs > 5.0
    return {
        "n": n,
        "mean_obs_ugm3": mean_obs,
        "mean_pred_ugm3": mean_pred,
        "FB_obs_minus_pred": float(2 * (mean_obs - mean_pred) / (mean_obs + mean_pred)) if mean_obs + mean_pred > 0 else float("nan"),
        "FAC2": float(np.mean((ratio >= 0.5) & (ratio <= 2.0))) if n else float("nan"),
        "Pearson_r": float(np.corrcoef(obs, pred)[0, 1]) if n > 1 and np.std(obs) > 0 and np.std(pred) > 0 else float("nan"),
        "Spearman_rho": spearman(obs, pred),
        "RMSE_ugm3": float(np.sqrt(np.mean((pred - obs) ** 2))) if n else float("nan"),
        "Peak_capture_obs_gt5_pred_gt2p5": float(np.mean(pred[high] > 2.5)) if high.any() else float("nan"),
        "high_obs_hours": int(high.sum()),
    }


def read_run2(path: Path, model_config: str) -> pd.DataFrame:
    require_file(path)
    df = pd.read_csv(path, parse_dates=["reading_datetime"], low_memory=False)
    df = df[df["model_config"].eq(model_config)].copy()
    if df.empty:
        raise SystemExit(f"No rows for {model_config} in {path}")
    return df


def main() -> None:
    khou = read_run2(KHOU_COMPARE, "run2_all")
    kgls = read_run2(KGLS_COMPARE, "run2_kgls")

    join_keys = ["site_id", "reading_datetime"]
    keep = join_keys + ["site_name", "obs_ugm3", "aermod_conc_ugm3", "calm_hour_flag"]
    merged = khou[keep].rename(
        columns={"aermod_conc_ugm3": "pred_khou_ugm3", "calm_hour_flag": "calm_hour_khou"}
    ).merge(
        kgls[keep].rename(
            columns={
                "site_name": "site_name_kgls",
                "obs_ugm3": "obs_ugm3_kgls",
                "aermod_conc_ugm3": "pred_kgls_ugm3",
                "calm_hour_flag": "calm_hour_kgls",
            }
        ),
        on=join_keys,
        how="inner",
    )
    if len(merged) != len(khou):
        raise SystemExit(f"Ensemble join row count mismatch: KHOU={len(khou)} merged={len(merged)}")
    if not np.allclose(merged["obs_ugm3"], merged["obs_ugm3_kgls"], equal_nan=False):
        raise SystemExit("Observed concentrations differ between KHOU and KGLS comparison tables")

    merged["pred_ensemble_ugm3"] = (merged["pred_khou_ugm3"] + merged["pred_kgls_ugm3"]) / 2.0
    merged["model_config"] = "run2_khou_kgls_ensemble"
    merged["calm_hour_either_station"] = merged["calm_hour_khou"] | merged["calm_hour_kgls"]
    merged.to_csv(ENSEMBLE_COMPARE, index=False)

    rows = []
    configs = [
        ("Run 2 KHOU", khou.rename(columns={"aermod_conc_ugm3": "pred"}), "pred", "calm_hour_flag"),
        ("Run 2 KGLS", kgls.rename(columns={"aermod_conc_ugm3": "pred"}), "pred", "calm_hour_flag"),
        ("Run 2 KHOU/KGLS ensemble", merged.rename(columns={"pred_ensemble_ugm3": "pred"}), "pred", "calm_hour_either_station"),
    ]
    for label, df, pred_col, calm_col in configs:
        for subset_name, subset in [
            ("all_hours", df),
            ("noncalm_hours", df[~df[calm_col].astype(bool)]),
            ("high_obs_gt5", df[df["obs_ugm3"].astype(float) > 5.0]),
        ]:
            row = {"configuration": label, "subset": subset_name}
            row.update(metrics(subset, pred_col))
            rows.append(row)

    out = pd.DataFrame(rows)
    out.to_csv(MET_COMPARISON, index=False)
    out[out["configuration"].eq("Run 2 KHOU/KGLS ensemble")].to_csv(ENSEMBLE_METRICS, index=False)

    compact = out[out["subset"].isin(["all_hours", "noncalm_hours"])][
        [
            "configuration",
            "subset",
            "FB_obs_minus_pred",
            "FAC2",
            "Pearson_r",
            "Spearman_rho",
            "RMSE_ugm3",
            "Peak_capture_obs_gt5_pred_gt2p5",
        ]
    ]
    print(compact.to_string(index=False, float_format=lambda v: f"{v:.6f}"))
    print(f"\nWrote {MET_COMPARISON}")
    print(f"Wrote {ENSEMBLE_COMPARE}")
    print(f"Wrote {ENSEMBLE_METRICS}")


if __name__ == "__main__":
    main()
