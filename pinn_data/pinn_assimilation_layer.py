"""
Sensor assimilation layer for ParametricADEPINN.

Optimizes per-facility emission scaling factors to minimize
prediction-observation mismatch at sensor locations.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import torch


def load_coord_frame(path):
    with open(path) as f:
        return json.load(f)


def to_local(utm_easting, utm_northing, coord_frame):
    return (
        utm_easting - coord_frame["x_center_utm"],
        utm_northing - coord_frame["y_center_utm"],
    )


def _model_call(model, x, y, t, cx, cy, u, v, d, kappa, q):
    try:
        return model(x, y, t, cx, cy, u, v, d, kappa, q, normalize=True)
    except TypeError:
        return model(t, x, y, cx, cy, d, q, u, v, kappa, normalize=True)


def assimilate_sensors(
    model,
    sensor_obs,
    sensor_utm_coords,
    met_params,
    source_params,
    coord_frame,
    n_iter=100,
    lr=0.05,
    device="cuda",
):
    model.eval()
    n_sources = len(source_params)
    log_scalers = torch.zeros(n_sources, requires_grad=True, device=device)
    optimizer = torch.optim.Adam([log_scalers], lr=lr)
    valid_sensors = {
        k: v
        for k, v in sensor_obs.items()
        if v is not None and np.isfinite(v) and v > 0 and k in sensor_utm_coords
    }
    if len(valid_sensors) == 0:
        return np.ones(n_sources), []

    loss_history = []
    t_val = torch.tensor([[3600.0]], dtype=torch.float32, device=device)
    u_t = torch.tensor([[met_params["u_eff"]]], dtype=torch.float32, device=device)
    v_t = torch.tensor([[met_params["v_eff"]]], dtype=torch.float32, device=device)
    k_t = torch.tensor([[met_params["kappa"]]], dtype=torch.float32, device=device)

    for _ in range(n_iter):
        optimizer.zero_grad()
        scalers = torch.exp(log_scalers)
        total_loss = torch.tensor(0.0, device=device)
        for sensor_name, obs_conc in valid_sensors.items():
            sx_utm, sy_utm = sensor_utm_coords[sensor_name]
            sx_local, sy_local = to_local(sx_utm, sy_utm, coord_frame)
            sx_t = torch.tensor([[sx_local]], dtype=torch.float32, device=device)
            sy_t = torch.tensor([[sy_local]], dtype=torch.float32, device=device)
            predicted = torch.zeros(1, device=device)
            for i, src in enumerate(source_params):
                cx_local, cy_local = to_local(src["cx_utm"], src["cy_utm"], coord_frame)
                cx_t = torch.tensor([[cx_local]], dtype=torch.float32, device=device)
                cy_t = torch.tensor([[cy_local]], dtype=torch.float32, device=device)
                d_t = torch.tensor([[src["d_m"]]], dtype=torch.float32, device=device)
                q_t = torch.tensor([[src["Q_gs"]]], dtype=torch.float32, device=device) * scalers[i]
                pred_i = _model_call(model, sx_t, sy_t, t_val, cx_t, cy_t, u_t, v_t, d_t, k_t, q_t)
                predicted = predicted + pred_i.reshape(-1)[0]
            log_pred = torch.log10(predicted.clamp(min=1e-15))
            log_obs = torch.tensor(np.log10(max(obs_conc, 1e-15)), dtype=torch.float32, device=device)
            total_loss = total_loss + (log_pred - log_obs) ** 2
        total_loss = total_loss + 0.01 * torch.mean(log_scalers**2)
        total_loss.backward()
        optimizer.step()
        loss_history.append(float(total_loss.item()))

    return torch.exp(log_scalers).detach().cpu().numpy(), loss_history


def run_hourly_inference(
    model,
    receptor_utm_coords,
    met_params,
    source_params,
    scalers,
    coord_frame,
    device="cuda",
    batch_size=10000,
):
    model.eval()
    receptor_utm_coords = np.asarray(receptor_utm_coords, dtype=float)
    n_receptors = len(receptor_utm_coords)
    n_sources = len(source_params)
    total_conc = np.zeros(n_receptors)
    source_contributions = np.zeros((n_receptors, n_sources))

    t_val = torch.tensor([[3600.0]], dtype=torch.float32, device=device)
    u_t = torch.tensor([[met_params["u_eff"]]], dtype=torch.float32, device=device)
    v_t = torch.tensor([[met_params["v_eff"]]], dtype=torch.float32, device=device)
    k_t = torch.tensor([[met_params["kappa"]]], dtype=torch.float32, device=device)

    for src_idx, (src, scaler) in enumerate(zip(source_params, scalers)):
        cx_local, cy_local = to_local(src["cx_utm"], src["cy_utm"], coord_frame)
        cx_t = torch.tensor([[cx_local]], dtype=torch.float32, device=device)
        cy_t = torch.tensor([[cy_local]], dtype=torch.float32, device=device)
        d_t = torch.tensor([[src["d_m"]]], dtype=torch.float32, device=device)
        q_t = torch.tensor([[src["Q_gs"] * scaler]], dtype=torch.float32, device=device)
        src_conc = np.zeros(n_receptors)
        for start in range(0, n_receptors, batch_size):
            end = min(start + batch_size, n_receptors)
            batch = receptor_utm_coords[start:end]
            x_local = batch[:, 0] - coord_frame["x_center_utm"]
            y_local = batch[:, 1] - coord_frame["y_center_utm"]
            n = len(batch)
            x_t = torch.tensor(x_local, dtype=torch.float32, device=device).unsqueeze(1)
            y_t = torch.tensor(y_local, dtype=torch.float32, device=device).unsqueeze(1)
            with torch.no_grad():
                pred = _model_call(
                    model,
                    x_t,
                    y_t,
                    t_val.expand(n, 1),
                    cx_t.expand(n, 1),
                    cy_t.expand(n, 1),
                    u_t.expand(n, 1),
                    v_t.expand(n, 1),
                    d_t.expand(n, 1),
                    k_t.expand(n, 1),
                    q_t.expand(n, 1),
                )
            src_conc[start:end] = pred.detach().cpu().numpy().reshape(-1)
        source_contributions[:, src_idx] = src_conc
        total_conc += src_conc
    return total_conc, source_contributions

