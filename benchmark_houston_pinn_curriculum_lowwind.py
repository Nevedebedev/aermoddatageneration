from __future__ import annotations

import json
import math
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from scipy.stats import pearsonr, spearmanr


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
DATA_BASE = BASE / "pinn_houston_2021_aermod_only"
SCENARIO_PATH = DATA_BASE / "scenarios_houston_2021"
CHECKPOINT = BASE / "houston_pinn_curriculum_lowwind_physics_best.pth"
OUT = BASE / "benchmark_outputs_curriculum_lowwind"

REGIME_SIGNAL = 1
REGIME_PHYSICAL_ZERO = 2
REGIME_STRUCTURAL_ZERO = 3
PHI_ZERO_THRESHOLD = 1e-12
LOW_WIND_THRESHOLD = 1.0

COLS = ["t", "x", "y", "cx", "cy", "d", "Q", "u", "v", "kappa", "phi"]


class ResidualBlock(nn.Module):
    def __init__(self, in_dim, out_dim):
        super().__init__()
        self.norm1 = nn.LayerNorm(in_dim)
        self.linear1 = nn.Linear(in_dim, out_dim)
        self.norm2 = nn.LayerNorm(out_dim)
        self.linear2 = nn.Linear(out_dim, out_dim)
        self.skip = nn.Identity() if in_dim == out_dim else nn.Linear(in_dim, out_dim)

    def forward(self, x):
        h = torch.nn.functional.gelu(self.norm1(x))
        h = self.linear1(h)
        h = torch.nn.functional.gelu(self.norm2(h))
        h = self.linear2(h)
        return self.skip(x) + h


class ParametricADEPINN(nn.Module):
    def __init__(self, num_fourier_features=0, hidden_dim=256, num_layers=8, fourier_scale=0.0):
        super().__init__()
        self.use_fourier = num_fourier_features > 0
        if self.use_fourier:
            self.register_buffer("B", torch.randn(10, num_fourier_features) * fourier_scale)
            input_dim = 10 + 2 * num_fourier_features
        else:
            self.register_buffer("B", torch.zeros(1))
            input_dim = 10

        self.input_layer = nn.Linear(input_dim, hidden_dim)
        self.residual_blocks = nn.ModuleList([ResidualBlock(hidden_dim, hidden_dim) for _ in range(num_layers)])
        self.output_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Linear(hidden_dim // 2, 1),
            nn.Softplus(),
        )

        # Initial values are overwritten by checkpoint buffers.
        for name, value in [
            ("x_min", -43000.0), ("x_max", 43000.0),
            ("y_min", -49000.0), ("y_max", 49000.0),
            ("t_min", 3600.0), ("t_max", 3600.0),
            ("cx_min", -43000.0), ("cx_max", 43000.0),
            ("cy_min", -49000.0), ("cy_max", 49000.0),
            ("u_min", -15.0), ("u_max", 15.0),
            ("v_min", -15.0), ("v_max", 15.0),
            ("d_min", 2000.0), ("d_max", 2000.0),
            ("kappa_min", 0.1), ("kappa_max", 500.0),
            ("Q_min", 1e-6), ("Q_max", 1.0),
        ]:
            self.register_buffer(name, torch.tensor(value, dtype=torch.float32))

    def normalize_input(self, x, y, t, cx, cy, u, v, d, kappa, Q):
        eps = 1e-8

        def n(val, lo, hi):
            return 2.0 * (val - lo) / (hi - lo + eps) - 1.0

        return (
            n(x, self.x_min, self.x_max),
            n(y, self.y_min, self.y_max),
            n(t, self.t_min, self.t_max),
            n(cx, self.cx_min, self.cx_max),
            n(cy, self.cy_min, self.cy_max),
            n(u, self.u_min, self.u_max),
            n(v, self.v_min, self.v_max),
            n(d, self.d_min, self.d_max),
            n(kappa, self.kappa_min, self.kappa_max),
            n(Q, self.Q_min, self.Q_max),
        )

    def forward(self, x, y, t, cx, cy, u, v, d, kappa, Q, normalize=True):
        if normalize:
            parts = self.normalize_input(x, y, t, cx, cy, u, v, d, kappa, Q)
        else:
            parts = (x, y, t, cx, cy, u, v, d, kappa, Q)
        inputs = torch.cat(parts, dim=1)
        if self.use_fourier:
            proj = 2.0 * np.pi * torch.matmul(inputs, self.B)
            inputs = torch.cat([inputs, torch.sin(proj), torch.cos(proj)], dim=-1)
        h = torch.nn.functional.gelu(self.input_layer(inputs))
        for block in self.residual_blocks:
            h = block(h)
        return self.output_head(h)


def load_collocation_data() -> tuple[np.ndarray, list[dict]]:
    arrays = []
    scenario_rows = []
    for folder in sorted(SCENARIO_PATH.iterdir()):
        if not (folder.is_dir() and folder.name.startswith("scenario_")):
            continue
        arr = np.load(folder / "collocation_points.npz")["data"].astype(np.float32, copy=False)
        arrays.append(arr)
        scenario_rows.append({"scenario": folder.name, "rows": int(arr.shape[0]), "columns": int(arr.shape[1])})
    if not arrays:
        raise FileNotFoundError(f"No collocation_points.npz files found under {SCENARIO_PATH}")
    data = np.vstack(arrays).astype(np.float32, copy=False)
    if data.shape[1] != 11:
        raise ValueError(f"Expected 11 columns, found {data.shape[1]}")
    if np.isnan(data).any():
        raise ValueError("NaN found in benchmark data")
    if not np.isfinite(data).all():
        raise ValueError("Inf found in benchmark data")

    # Force d=2000 exactly, matching the training script and requested check.
    data[:, 5] = 2000.0
    return data, scenario_rows


def assign_regimes(data: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    phi = data[:, 10]
    wind_speed = np.sqrt(data[:, 7] ** 2 + data[:, 8] ** 2)
    regime = np.full(len(data), REGIME_SIGNAL, dtype=np.int64)
    zero = phi <= PHI_ZERO_THRESHOLD
    low = wind_speed < LOW_WIND_THRESHOLD
    regime[zero & ~low] = REGIME_PHYSICAL_ZERO
    regime[zero & low] = REGIME_STRUCTURAL_ZERO
    return regime, wind_speed.astype(np.float32)


def load_model() -> tuple[ParametricADEPINN, dict, Path]:
    candidates = sorted(BASE.glob("*curriculum*lowwind*.pth")) + sorted(BASE.glob("*aermod*best*.pth"))
    print("Checkpoint candidates:")
    for p in candidates:
        print(f"  {p.name}: size={p.stat().st_size:,} bytes mtime={p.stat().st_mtime:.0f}")
    ckpt_path = CHECKPOINT
    if not ckpt_path.exists():
        bests = sorted(candidates, key=lambda p: (p.stat().st_mtime, p.stat().st_size), reverse=True)
        ckpt_path = bests[0]

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    model = ParametricADEPINN(num_fourier_features=0, hidden_dim=256, num_layers=8, fourier_scale=0.0)
    model.load_state_dict(ckpt["model_state_dict"], strict=True)
    model.eval()
    return model, ckpt, ckpt_path


def predict_batches(model: nn.Module, data: np.ndarray, indices: np.ndarray, batch_size: int = 8192) -> np.ndarray:
    preds = np.empty(len(indices), dtype=np.float32)
    with torch.no_grad():
        for start in range(0, len(indices), batch_size):
            end = min(start + batch_size, len(indices))
            batch = data[indices[start:end]]
            tensors = [torch.from_numpy(batch[:, i:i + 1]).float() for i in [1, 2, 0, 3, 4, 7, 8, 5, 9, 6]]
            out = model(*tensors, normalize=True)
            preds[start:end] = out.cpu().numpy().reshape(-1).astype(np.float32)
    return preds


def safe_corr(func, x, y):
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        return np.nan
    try:
        if func == "pearson":
            return float(pearsonr(x, y).statistic)
        return float(spearmanr(x, y).correlation)
    except Exception:
        return np.nan


def agreement_metrics(pred, true, label, subset, regime_name, direct_score=True):
    pred = np.asarray(pred, dtype=np.float64)
    true = np.asarray(true, dtype=np.float64)
    pred_s = np.maximum(pred, 1e-15)
    true_s = np.maximum(true, 1e-15)
    ratio = pred_s / true_s
    mean_true = float(true.mean()) if len(true) else np.nan
    mean_pred = float(pred.mean()) if len(pred) else np.nan

    if direct_score:
        fb = 2.0 * (mean_true - mean_pred) / (mean_true + mean_pred + 1e-10)
        nmse = float(np.mean((pred_s - true_s) ** 2) / (np.mean(true_s) * np.mean(pred_s) + 1e-10))
        fac2 = float(np.mean((ratio >= 0.5) & (ratio <= 2.0)) * 100.0)
        mg = float(np.exp(np.mean(np.log(ratio + 1e-15))))
        vg = float(np.exp(np.var(np.log(ratio + 1e-15))))
        rmse = float(np.sqrt(np.mean((pred_s - true_s) ** 2)))
        nmb = float((pred_s.sum() - true_s.sum()) / (true_s.sum() + 1e-10))
        nme = float(np.abs(pred_s - true_s).sum() / (true_s.sum() + 1e-10))
        pearson = safe_corr("pearson", pred_s, true_s)
        spearman = safe_corr("spearman", pred_s, true_s)
        log_p = np.log10(pred_s)
        log_t = np.log10(true_s)
        log_rmse = float(np.sqrt(np.mean((log_p - log_t) ** 2)))
        ss_res = float(np.sum((log_p - log_t) ** 2))
        ss_tot = float(np.sum((log_t - log_t.mean()) ** 2))
        log_r2 = float(1.0 - ss_res / (ss_tot + 1e-10))
        within_2x = float(np.mean((ratio >= 0.5) & (ratio <= 2.0)) * 100.0)
        within_5x = float(np.mean((ratio >= 0.2) & (ratio <= 5.0)) * 100.0)
        within_10x = float(np.mean((ratio >= 0.1) & (ratio <= 10.0)) * 100.0)
    else:
        fb = nmse = fac2 = mg = vg = rmse = nmb = nme = pearson = spearman = log_rmse = log_r2 = np.nan
        within_2x = within_5x = within_10x = np.nan

    return {
        "subset": subset,
        "label": label,
        "regime": regime_name,
        "direct_aermod_score": direct_score,
        "n": int(len(pred)),
        "mean_AERMOD": mean_true,
        "mean_PINN": mean_pred,
        "FB": fb,
        "NMSE": nmse,
        "FAC2": fac2,
        "MG": mg,
        "VG": vg,
        "RMSE": rmse,
        "NMB": nmb,
        "NME": nme,
        "Pearson_r": pearson,
        "Spearman_rho": spearman,
        "log_RMSE": log_rmse,
        "log_R2": log_r2,
        "within_2x_pct": within_2x,
        "within_5x_pct": within_5x,
        "within_10x_pct": within_10x,
        "zero_mean_pred": float(pred.mean()) if len(pred) else np.nan,
        "zero_median_pred": float(np.median(pred)) if len(pred) else np.nan,
        "zero_pct_pred_gt_0p01": float(np.mean(pred > 0.01) * 100.0) if len(pred) else np.nan,
        "zero_pct_pred_gt_0p05": float(np.mean(pred > 0.05) * 100.0) if len(pred) else np.nan,
        "zero_pct_pred_gt_0p1": float(np.mean(pred > 0.1) * 100.0) if len(pred) else np.nan,
        "zero_pct_pred_gt_0p5": float(np.mean(pred > 0.5) * 100.0) if len(pred) else np.nan,
    }


def sample_for_plot(rng, *arrays, max_n=80000):
    n = len(arrays[0])
    if n <= max_n:
        return arrays
    idx = rng.choice(n, size=max_n, replace=False)
    return tuple(a[idx] for a in arrays)


def make_plots(test_true, test_pred, test_regime, test_data, out_dir: Path):
    rng = np.random.default_rng(42)
    signal = test_regime == REGIME_SIGNAL
    phys0 = test_regime == REGIME_PHYSICAL_ZERO
    struct0 = test_regime == REGIME_STRUCTURAL_ZERO

    if signal.any():
        true_s, pred_s = sample_for_plot(rng, test_true[signal], test_pred[signal], max_n=80000)
        fig, ax = plt.subplots(figsize=(7, 7), constrained_layout=True)
        ax.scatter(true_s, pred_s, s=4, alpha=0.25)
        lo = max(min(true_s.min(), pred_s.min()), 1e-8)
        hi = max(true_s.max(), pred_s.max())
        ax.plot([lo, hi], [lo, hi], color="black", lw=1)
        ax.plot([lo, hi], [lo * 2, hi * 2], "--", color="gray", lw=0.8)
        ax.plot([lo, hi], [lo / 2, hi / 2], "--", color="gray", lw=0.8)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlabel("AERMOD phi (ug/m3)")
        ax.set_ylabel("PINN prediction (ug/m3)")
        ax.set_title("Regime 1 parity: held-out positive AERMOD rows")
        fig.savefig(out_dir / "regime1_parity_plot.png", dpi=180)
        plt.close(fig)

        residual = np.log10(np.maximum(pred_s, 1e-15)) - np.log10(np.maximum(true_s, 1e-15))
        fig, ax = plt.subplots(figsize=(8, 5), constrained_layout=True)
        ax.hist(residual, bins=100, color="#3366aa", alpha=0.85)
        ax.axvline(0, color="black", lw=1)
        ax.set_xlabel("log10(PINN) - log10(AERMOD)")
        ax.set_ylabel("count")
        ax.set_title("Regime 1 residual histogram")
        fig.savefig(out_dir / "regime1_residual_histogram.png", dpi=180)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 5), constrained_layout=True)
    if phys0.any():
        ax.hist(test_pred[phys0], bins=80, alpha=0.65, label="Regime 2 physical zero")
    if struct0.any():
        ax.hist(test_pred[struct0], bins=80, alpha=0.65, label="Regime 3 structural zero")
    ax.set_xlabel("PINN prediction (ug/m3)")
    ax.set_ylabel("count")
    ax.set_title("Zero-row prediction distributions")
    ax.legend()
    fig.savefig(out_dir / "zero_prediction_histograms.png", dpi=180)
    plt.close(fig)

    if struct0.any():
        pred_z = test_pred[struct0]
        rows_z = test_data[struct0]
        dist = np.sqrt((rows_z[:, 1] - rows_z[:, 3]) ** 2 + (rows_z[:, 2] - rows_z[:, 4]) ** 2)
        Q = rows_z[:, 6]
        kappa = rows_z[:, 9]
        ws = np.sqrt(rows_z[:, 7] ** 2 + rows_z[:, 8] ** 2)
        for x, xlabel, filename in [
            (dist / 1000.0, "source distance (km)", "structural_zero_prediction_vs_distance.png"),
            (Q, "Q (g/s)", "structural_zero_prediction_vs_Q.png"),
            (kappa, "kappa (m2/s)", "structural_zero_prediction_vs_kappa.png"),
            (ws, "wind speed (m/s)", "structural_zero_prediction_vs_wind_speed.png"),
        ]:
            x_s, p_s = sample_for_plot(rng, x, pred_z, max_n=60000)
            fig, ax = plt.subplots(figsize=(7, 5), constrained_layout=True)
            ax.scatter(x_s, p_s, s=5, alpha=0.22)
            ax.set_xlabel(xlabel)
            ax.set_ylabel("PINN prediction (ug/m3)")
            ax.set_title(f"Regime 3 prediction vs {xlabel}")
            fig.savefig(out_dir / filename, dpi=180)
            plt.close(fig)


def structural_diagnostics(pred, rows, wind_speed):
    dist = np.sqrt((rows[:, 1] - rows[:, 3]) ** 2 + (rows[:, 2] - rows[:, 4]) ** 2)
    q = rows[:, 6]
    kappa = rows[:, 9]
    ws = wind_speed
    diagnostics = []
    for name, arr, expected in [
        ("source_distance_m", dist, "decrease"),
        ("Q_gs", q, "increase"),
        ("kappa", kappa, "mixed"),
        ("wind_speed", ws, "mixed"),
    ]:
        diagnostics.append(
            {
                "variable": name,
                "n": int(len(pred)),
                "pred_mean": float(np.mean(pred)),
                "pred_median": float(np.median(pred)),
                "variable_min": float(np.min(arr)),
                "variable_p50": float(np.percentile(arr, 50)),
                "variable_max": float(np.max(arr)),
                "pearson_r_with_prediction": safe_corr("pearson", arr, pred),
                "spearman_rho_with_prediction": safe_corr("spearman", arr, pred),
                "expected_direction": expected,
                "direction_check": (
                    "decays_with_distance" if name == "source_distance_m" and safe_corr("spearman", arr, pred) < 0
                    else "increases_with_emissions" if name == "Q_gs" and safe_corr("spearman", arr, pred) > 0
                    else "not_directional_or_mixed"
                ),
            }
        )
    return diagnostics


def main():
    start = time.time()
    OUT.mkdir(parents=True, exist_ok=True)

    model, ckpt, ckpt_path = load_model()
    data, scenario_rows = load_collocation_data()
    regime, wind_speed = assign_regimes(data)

    counts = []
    total = len(regime)
    for rid, name in [
        (REGIME_SIGNAL, "signal"),
        (REGIME_PHYSICAL_ZERO, "physical_zero"),
        (REGIME_STRUCTURAL_ZERO, "structural_zero"),
    ]:
        n = int((regime == rid).sum())
        counts.append({"regime_id": rid, "regime": name, "count": n, "percent": 100.0 * n / total})
    wind_pct = {f"wind_p{q}": float(np.percentile(wind_speed, q)) for q in [0, 1, 5, 10, 25, 50]}
    regime_counts = pd.DataFrame(counts)
    for k, v in wind_pct.items():
        regime_counts[k] = v
    regime_counts.to_csv(OUT / "regime_counts.csv", index=False)

    np.random.seed(42)
    all_idx = np.random.permutation(total)
    n_test = int(total * 0.20)
    test_idx = np.sort(all_idx[:n_test])
    train_idx = np.sort(all_idx[n_test:])

    print(f"Selected checkpoint: {ckpt_path}")
    print(f"checkpoint epoch: {ckpt.get('epoch')}")
    print(f"training_mode: {ckpt.get('training_mode')}")
    print(f"data_loss: {ckpt.get('data_loss')} physics_loss: {ckpt.get('physics_loss')}")
    print(f"data rows retained: {total:,}")
    print(f"train rows: {len(train_idx):,} test rows: {len(test_idx):,}")
    print("regime counts:")
    print(regime_counts.to_string(index=False))

    pred_test = predict_batches(model, data, test_idx, batch_size=8192)
    true_test = data[test_idx, 10].copy()
    regime_test = regime[test_idx]
    wind_test = wind_speed[test_idx]
    rows_test = data[test_idx]

    metric_rows = []
    masks = [
        ("all_AERMOD_rows", "All held-out AERMOD rows", np.ones(len(test_idx), dtype=bool), "all", True),
        ("regime1_signal", "Regime 1 signal rows", regime_test == REGIME_SIGNAL, "signal", True),
        ("nonzero_AERMOD_rows", "Nonzero AERMOD rows", true_test > PHI_ZERO_THRESHOLD, "signal", True),
        ("regime2_physical_zero", "Regime 2 physical-zero rows", regime_test == REGIME_PHYSICAL_ZERO, "physical_zero", True),
        ("regime3_structural_zero", "Regime 3 structural-zero rows", regime_test == REGIME_STRUCTURAL_ZERO, "structural_zero", False),
        ("high_label_rows_phi_gt_5", "High-label rows phi>5", true_test > 5.0, "high_label", True),
    ]
    for label, pretty, mask, regime_name, direct in masks:
        if not mask.any():
            metric_rows.append(
                {
                    "subset": "heldout_test",
                    "label": pretty,
                    "regime": regime_name,
                    "direct_aermod_score": direct,
                    "n": 0,
                    "note": "no rows in this subset",
                }
            )
            continue
        metric_rows.append(
            agreement_metrics(pred_test[mask], true_test[mask], pretty, "heldout_test", regime_name, direct_score=direct)
        )
    metrics = pd.DataFrame(metric_rows)
    metrics.to_csv(OUT / "benchmark_metrics.csv", index=False)

    struct_mask = regime_test == REGIME_STRUCTURAL_ZERO
    if struct_mask.any():
        zd = pd.DataFrame(structural_diagnostics(pred_test[struct_mask], rows_test[struct_mask], wind_test[struct_mask]))
    else:
        zd = pd.DataFrame(columns=["variable", "n"])
    zd.to_csv(OUT / "zero_regime_diagnostics.csv", index=False)

    make_plots(true_test, pred_test, regime_test, rows_test, OUT)

    summary = {
        "checkpoint": str(ckpt_path),
        "checkpoint_size_bytes": ckpt_path.stat().st_size,
        "checkpoint_epoch": ckpt.get("epoch"),
        "training_mode": ckpt.get("training_mode"),
        "data_loss": ckpt.get("data_loss"),
        "physics_loss": ckpt.get("physics_loss"),
        "physics_term": ckpt.get("physics_term"),
        "signal_physics_weight": ckpt.get("signal_physics_weight"),
        "structural_physics_weight": ckpt.get("structural_physics_weight"),
        "dataset": str(SCENARIO_PATH),
        "total_rows_retained": int(total),
        "train_rows_seed42": int(len(train_idx)),
        "test_rows_seed42": int(len(test_idx)),
        "d_forced_m": 2000.0,
        "phi_clipping": "none",
        "ic_points_used": False,
        "sensor_rows_used_as_labels": False,
        "runtime_seconds": time.time() - start,
    }

    best_desc = "regime-aware AERMOD-derived physics-corrected model"
    test_all = metrics.loc[metrics["label"] == "All held-out AERMOD rows"].iloc[0].to_dict()
    test_signal = metrics.loc[metrics["label"] == "Regime 1 signal rows"].iloc[0].to_dict()
    struct = metrics.loc[metrics["label"] == "Regime 3 structural-zero rows"].iloc[0].to_dict()

    with (OUT / "benchmark_summary.md").open("w") as f:
        f.write("# Curriculum Low-Wind PINN Benchmark\n\n")
        f.write("This benchmark evaluates PINN-vs-AERMOD fidelity and low-wind structural-zero diagnostics only; it does not validate against real observations.\n\n")
        f.write("## Configuration\n\n")
        for k, v in summary.items():
            f.write(f"- `{k}`: {v}\n")
        f.write("\n## Regime Counts\n\n")
        f.write("```text\n")
        f.write(regime_counts.to_string(index=False))
        f.write("\n```")
        f.write("\n\n## Held-Out Test Metrics\n\n")
        f.write("```text\n")
        f.write(metrics.to_string(index=False))
        f.write("\n```")
        f.write("\n\n## Structural-Zero Diagnostics\n\n")
        if not zd.empty:
            f.write("```text\n")
            f.write(zd.to_string(index=False))
            f.write("\n```")
        else:
            f.write("No structural-zero rows in held-out test split.")
        f.write("\n\n## Claims\n\n")
        f.write("- Regime 1: PINN fidelity to positive AERMOD labels is measured directly on held-out positive AERMOD rows.\n")
        f.write("- Regime 2: Near-zero behavior is measured where AERMOD zero is physically plausible under non-low-wind conditions.\n")
        f.write("- Regime 3: Low-wind structural-zero behavior is reported as a physics-corrected diagnostic, not as direct AERMOD-label accuracy.\n")
        f.write(f"- Best description: **{best_desc}**.\n")

    with (OUT / "benchmark_run_metadata.json").open("w") as f:
        json.dump(summary, f, indent=2)
    pd.DataFrame(scenario_rows).to_csv(OUT / "scenario_rows.csv", index=False)

    print("\nBenchmark complete")
    print(f"Runtime seconds: {summary['runtime_seconds']:.1f}")
    print(f"Best description: {best_desc}")
    print("\nKey held-out rows:")
    print(pd.DataFrame([test_all, test_signal, struct]).to_string(index=False))
    print(f"\nOutputs: {OUT}")


if __name__ == "__main__":
    main()
