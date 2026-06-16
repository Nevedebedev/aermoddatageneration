from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.tri as mtri
import numpy as np
import pandas as pd


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
POST = BASE / "aermod_run_2021" / "run1_point_20210702_hr23.post"
RECEPTORS = BASE / "outputs" / "receptors_HGB_centroids_utm15.csv"
SOURCES = BASE / "pinn_data" / "sources_utm_2021.parquet"
SENSORS = BASE / "pinn_data" / "sensors_utm_2021.csv"
MET = BASE / "pinn_data" / "aermet_2021_hourly.parquet"
OUT_CSV = BASE / "outputs" / "full_domain_aermod_run1_20210702_hr23.csv"
OUT_PARQUET = BASE / "outputs" / "full_domain_aermod_run1_20210702_hr23.parquet"
PLOT_DIR = BASE / "pinn_data" / "plots" / "plume_checks"
OUT_PNG = PLOT_DIR / "full_domain_aermod_run1_20210702_hr23.png"
OUT_JSON = PLOT_DIR / "full_domain_aermod_run1_20210702_hr23_summary.json"


def parse_postfile(path: Path) -> pd.DataFrame:
    rows = []
    data_started = False
    with path.open(errors="replace") as f:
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
            rows.append(
                {
                    "utm_e_m": float(parts[0]),
                    "utm_n_m": float(parts[1]),
                    "aermod_conc_ugm3": float(parts[2]),
                    "zelev_m": float(parts[3]),
                    "zhill_m": float(parts[4]),
                    "date_code": parts[8],
                }
            )
    df = pd.DataFrame(rows)
    df["receptor_index"] = np.arange(len(df))
    return df


def top20_facility_centroids(sources: pd.DataFrame) -> pd.DataFrame:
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
                "utm_e_m": float(np.average(g["utm_easting"], weights=w)),
                "utm_n_m": float(np.average(g["utm_northing"], weights=w)),
                "Q_gs": float(g["ann_value_gs"].sum()),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    PLOT_DIR.mkdir(parents=True, exist_ok=True)
    post = parse_postfile(POST)
    receptors = pd.read_csv(RECEPTORS)
    if len(post) != len(receptors):
        raise SystemExit(f"Postfile receptor count {len(post)} != receptor map count {len(receptors)}")

    out = pd.concat(
        [
            receptors.reset_index(drop=True),
            post[["aermod_conc_ugm3", "zelev_m", "zhill_m", "date_code"]].reset_index(drop=True),
        ],
        axis=1,
    )
    out["datetime"] = pd.Timestamp("2021-07-02 22:00:00")
    out["aermod_hour"] = 23
    out.to_csv(OUT_CSV, index=False)
    out.to_parquet(OUT_PARQUET, index=False, engine="pyarrow")

    sources = pd.read_parquet(SOURCES, engine="pyarrow")
    facilities = top20_facility_centroids(sources)
    sensors = pd.read_csv(SENSORS)
    met = pd.read_parquet(MET, engine="pyarrow")
    met["datetime"] = pd.to_datetime(met["datetime"])
    met_row = met.loc[met["datetime"] == pd.Timestamp("2021-07-02 22:00:00")].iloc[0]
    u = float(met_row["u_eff"])
    v = float(met_row["v_eff"])

    max_row = out.loc[out["aermod_conc_ugm3"].idxmax()]
    p95 = float(out["aermod_conc_ugm3"].quantile(0.95))
    p99 = float(out["aermod_conc_ugm3"].quantile(0.99))

    fig, ax = plt.subplots(figsize=(11, 9), constrained_layout=True)
    x = out["utm_e_m"].to_numpy() / 1000
    y = out["utm_n_m"].to_numpy() / 1000
    z = out["aermod_conc_ugm3"].to_numpy()
    triang = mtri.Triangulation(x, y)
    levels = np.linspace(0, max(float(z.max()), 1e-6), 18)
    contour = ax.tricontourf(triang, z, levels=levels, cmap="magma")
    ax.tricontour(triang, z, levels=levels, colors="white", linewidths=0.35, alpha=0.45)
    ax.scatter(x, y, c=z, cmap="magma", s=8, edgecolor="none", alpha=0.6)
    cbar = fig.colorbar(contour, ax=ax)
    cbar.set_label("AERMOD benzene concentration (ug/m3)")

    ax.scatter(
        facilities["utm_e_m"] / 1000,
        facilities["utm_n_m"] / 1000,
        marker="x",
        s=55,
        c="#3d7d3d",
        linewidths=1.3,
        label="Top-20 facility centroid",
    )
    ax.scatter(
        sensors["utm_easting"] / 1000,
        sensors["utm_northing"] / 1000,
        marker="o",
        s=45,
        c="#00bcd4",
        edgecolor="black",
        linewidth=0.6,
        label="EDF sensor",
    )
    ax.scatter(
        [max_row["utm_e_m"] / 1000],
        [max_row["utm_n_m"] / 1000],
        marker="*",
        s=260,
        c="yellow",
        edgecolor="black",
        linewidth=0.8,
        label="Max receptor",
    )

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
    ax.text(0.05, 0.88, f"wind toward\nu={u:.1f}, v={v:.1f} m/s", transform=ax.transAxes, fontsize=9)

    ax.set_title("Full-domain AERMOD Run 1 plume check: 2021-07-02 hour 23")
    ax.set_xlabel("UTM easting (km, Zone 15N)")
    ax.set_ylabel("UTM northing (km, Zone 15N)")
    ax.grid(True, alpha=0.2)
    ax.set_aspect("equal", adjustable="box")
    ax.legend(loc="lower right", fontsize=8)
    fig.savefig(OUT_PNG, dpi=180)
    plt.close(fig)

    summary = {
        "case": "Run 1 point-ready stacks, full-domain receptors",
        "reading_datetime": "2021-07-02 22:00:00",
        "aermod_hour": 23,
        "postfile": str(POST),
        "rows": int(len(out)),
        "min_ugm3": float(out["aermod_conc_ugm3"].min()),
        "mean_ugm3": float(out["aermod_conc_ugm3"].mean()),
        "p95_ugm3": p95,
        "p99_ugm3": p99,
        "max_ugm3": float(max_row["aermod_conc_ugm3"]),
        "max_block_group_id": str(max_row["block_group_id"]),
        "max_utm_e_m": float(max_row["utm_e_m"]),
        "max_utm_n_m": float(max_row["utm_n_m"]),
        "wind_u_eff_mps": u,
        "wind_v_eff_mps": v,
        "csv": str(OUT_CSV),
        "parquet": str(OUT_PARQUET),
        "png": str(OUT_PNG),
    }
    with OUT_JSON.open("w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
