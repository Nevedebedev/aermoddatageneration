from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.interpolate import griddata


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
PINN = BASE / "pinn_data"
OUT = PINN / "plots" / "plume_checks"


def localize(df, x_col, y_col, coord):
    return df[x_col].astype(float) - coord["x_center_utm"], df[y_col].astype(float) - coord["y_center_utm"]


def facility_centroids(sources):
    rows = []
    top = sources[sources["srcgroup"].notna()].copy()
    for srcgroup, g in top.groupby("srcgroup"):
        w = g["ann_value_gs"].clip(lower=0).to_numpy()
        if w.sum() <= 0:
            w = np.ones(len(g))
        rows.append(
            {
                "srcgroup": srcgroup,
                "facility_name": str(g["facility_name"].iloc[0]),
                "x_local": float(np.average(g["x_local"], weights=w)),
                "y_local": float(np.average(g["y_local"], weights=w)),
                "Q_gs": float(g["ann_value_gs"].sum()),
            }
        )
    return pd.DataFrame(rows).sort_values("srcgroup")


def plot_sensor_map(df, value_col, title, filename, coord, facilities=None, source_row=None, wind=None):
    OUT.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(10, 8), constrained_layout=True)

    x = df["x_local"].to_numpy(dtype=float)
    y = df["y_local"].to_numpy(dtype=float)
    z = df[value_col].to_numpy(dtype=float)

    if len(df) >= 4 and np.nanmax(z) > np.nanmin(z):
        pad = 5000
        gx = np.linspace(min(x) - pad, max(x) + pad, 160)
        gy = np.linspace(min(y) - pad, max(y) + pad, 160)
        xx, yy = np.meshgrid(gx, gy)
        zz = griddata((x, y), z, (xx, yy), method="linear")
        if np.isfinite(zz).any():
            levels = np.linspace(np.nanmin(zz), np.nanmax(zz), 12)
            ax.contourf(xx / 1000, yy / 1000, zz, levels=levels, cmap="magma", alpha=0.55)
            ax.contour(xx / 1000, yy / 1000, zz, levels=levels, colors="white", linewidths=0.35, alpha=0.5)

    sc = ax.scatter(x / 1000, y / 1000, c=z, s=130, cmap="magma", edgecolor="black", linewidth=0.8, zorder=3)
    cbar = fig.colorbar(sc, ax=ax)
    cbar.set_label("benzene concentration (ug/m3)")

    for row in df.itertuples():
        ax.text(row.x_local / 1000 + 0.25, row.y_local / 1000 + 0.25, str(row.sensor_name), fontsize=8)

    if facilities is not None:
        ax.scatter(
            facilities["x_local"] / 1000,
            facilities["y_local"] / 1000,
            marker="x",
            s=55,
            c="#276419",
            linewidths=1.2,
            alpha=0.65,
            label="Top-20 facility centroid",
            zorder=2,
        )

    if source_row is not None:
        ax.scatter(
            [source_row["x_local"] / 1000],
            [source_row["y_local"] / 1000],
            marker="*",
            s=360,
            c="#00bcd4",
            edgecolor="black",
            linewidth=0.8,
            label=f"{source_row['srcgroup']} source",
            zorder=4,
        )
        ax.text(
            source_row["x_local"] / 1000 + 0.5,
            source_row["y_local"] / 1000 + 0.5,
            source_row["srcgroup"],
            fontsize=10,
            weight="bold",
        )

    if wind is not None:
        u, v = wind
        mag = max((u * u + v * v) ** 0.5, 1e-6)
        ax.arrow(
            0.05,
            0.92,
            0.10 * u / mag,
            0.10 * v / mag,
            transform=ax.transAxes,
            width=0.006,
            head_width=0.025,
            color="black",
            length_includes_head=True,
        )
        ax.text(0.05, 0.88, "wind toward", transform=ax.transAxes, fontsize=9)

    ax.set_title(title)
    ax.set_xlabel("local x (km)")
    ax.set_ylabel("local y (km)")
    ax.grid(True, alpha=0.25)
    ax.set_aspect("equal", adjustable="box")
    if facilities is not None or source_row is not None:
        ax.legend(loc="lower right", fontsize=8)
    fig.savefig(OUT / filename, dpi=180)
    plt.close(fig)


def find_peak_sourcegroup_row(path):
    usecols = [
        "srcgroup",
        "site_id",
        "site_name",
        "reading_datetime",
        "aermod_conc_ugm3",
        "facility_id",
        "facility_name",
        "sfc_ref_ws",
        "sfc_ref_wd",
        "calm_hour_flag",
        "utm_e_m",
        "utm_n_m",
    ]
    best = None
    for chunk in pd.read_csv(path, usecols=usecols, chunksize=500_000):
        chunk = chunk[chunk["srcgroup"] != "ALL"]
        if chunk.empty:
            continue
        idx = chunk["aermod_conc_ugm3"].idxmax()
        row = chunk.loc[idx]
        if best is None or row["aermod_conc_ugm3"] > best["aermod_conc_ugm3"]:
            best = row
    return best, usecols


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with open(PINN / "coordinate_frame.json") as f:
        coord = json.load(f)

    compare = pd.read_csv(BASE / "aermod_2021_sensor_validation_compare.csv")
    compare["datetime"] = pd.to_datetime(compare["datetime"])
    compare["x_local"], compare["y_local"] = localize(
        compare, "sensor_utm_easting", "sensor_utm_northing", coord
    )
    met = pd.read_parquet(PINN / "aermet_2021_hourly.parquet", engine="pyarrow")
    met["datetime"] = pd.to_datetime(met["datetime"])
    met_by_time = met.set_index("datetime")
    sources = pd.read_parquet(PINN / "sources_utm_2021.parquet", engine="pyarrow")
    facilities = facility_centroids(sources)

    obs_hour = compare.groupby("datetime")["c_obs_ugm3"].sum().idxmax()
    model_hour = compare.groupby("datetime")["c_model_run1_ugm3"].sum().idxmax()

    for hour, value_col, label, filename in [
        (obs_hour, "c_obs_ugm3", "Peak observed sensor sum", "peak_observed_hour_sensor_map.png"),
        (model_hour, "c_model_run1_ugm3", "Peak AERMOD Run 1 sensor sum", "peak_aermod_run1_hour_sensor_map.png"),
    ]:
        hour_df = compare[compare["datetime"] == hour].copy()
        wind = None
        if hour in met_by_time.index:
            wind = (float(met_by_time.loc[hour, "u_eff"]), float(met_by_time.loc[hour, "v_eff"]))
        plot_sensor_map(
            hour_df,
            value_col,
            f"{label}: {hour}",
            filename,
            coord,
            facilities=facilities,
            wind=wind,
        )

    contrib_path = BASE / "outputs" / "run1_point_srcgroup_hourly_contrib_2021.csv"
    best, usecols = find_peak_sourcegroup_row(contrib_path)
    best_time = pd.to_datetime(best["reading_datetime"])
    best_group = best["srcgroup"]
    group_rows = []
    for chunk in pd.read_csv(contrib_path, usecols=usecols, chunksize=500_000):
        rows = chunk[
            (chunk["srcgroup"] == best_group)
            & (pd.to_datetime(chunk["reading_datetime"]) == best_time)
        ].copy()
        if not rows.empty:
            group_rows.append(rows)
    group = pd.concat(group_rows, ignore_index=True)
    group = group.rename(
        columns={
            "site_id": "sensor_id",
            "site_name": "sensor_name",
            "utm_e_m": "utm_easting",
            "utm_n_m": "utm_northing",
        }
    )
    group["x_local"], group["y_local"] = localize(group, "utm_easting", "utm_northing", coord)
    src_row = facilities[facilities["srcgroup"] == best_group].iloc[0].to_dict()
    wind = None
    if best_time in met_by_time.index:
        wind = (float(met_by_time.loc[best_time, "u_eff"]), float(met_by_time.loc[best_time, "v_eff"]))
    plot_sensor_map(
        group,
        "aermod_conc_ugm3",
        f"Peak source-group contribution: {best_group} at {best_time}",
        "peak_sourcegroup_contribution_sensor_map.png",
        coord,
        facilities=facilities,
        source_row=src_row,
        wind=wind,
    )

    summary = {
        "peak_observed_hour": str(obs_hour),
        "peak_aermod_run1_hour": str(model_hour),
        "peak_sourcegroup": str(best_group),
        "peak_sourcegroup_hour": str(best_time),
        "peak_sourcegroup_sensor": str(best["site_name"]),
        "peak_sourcegroup_concentration_ugm3": float(best["aermod_conc_ugm3"]),
        "outputs": [
            str(OUT / "peak_observed_hour_sensor_map.png"),
            str(OUT / "peak_aermod_run1_hour_sensor_map.png"),
            str(OUT / "peak_sourcegroup_contribution_sensor_map.png"),
        ],
        "note": "Contours are interpolated from only 11 EDF sensor receptor points; use full-domain receptors or trained PINN grid inference for a resolved plume.",
    }
    with open(OUT / "plume_check_summary.json", "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
