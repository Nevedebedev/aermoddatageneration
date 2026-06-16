from __future__ import annotations

import argparse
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

SOURCE_MAP = AERMOD_RUN / "run1_point_source_map_2021.csv"
SOURCE_BLOCK = "run1_point_sources_2021.so"
SENSOR_RECEPTORS = AERMOD_RUN / "receptors_edf_sensors_2021.rou"
RECEPTOR_MAP = AERMOD_RUN / "receptors_edf_sensors_2021_map.csv"
EDF_HOURLY = OUTPUTS / "edf_aermod_hourly_match_2021_with_coords.csv"
SFC_FILE = AERMET_RUN / "houston_2021.sfc"

SRCGROUP_INC = AERMOD_RUN / "run1_point_top20_facility_srcgroups_2021.inc"
CONTROL_FILE = AERMOD_RUN / "aermod_run1_point_edf_sensors_srcgroups_2021.inp"
OUTPUT_FILE = AERMOD_RUN / "aermod_run1_point_edf_sensors_srcgroups_2021.out"
SUMMARY_FILE = "run1_point_edf_sensors_srcgroups_2021.sum"

TOP_FACILITIES_OUT = OUTPUTS / "run1_top20_benzene_facilities_2021.csv"
SRCGROUP_MAP_OUT = OUTPUTS / "run1_top20_facility_srcgroup_members_2021.csv"
CONTRIB_COMPARE_OUT = OUTPUTS / "run1_point_srcgroup_hourly_contrib_2021.csv"
SENSOR_DOMINANCE_OUT = OUTPUTS / "run1_point_srcgroup_sensor_dominance_2021.csv"
METRICS_OUT = OUTPUTS / "run1_point_srcgroup_total_metrics_2021.csv"
PLOT_DIR = OUTPUTS / "plots" / "run1_srcgroups"

BENZENE_UGM3_PER_PPB = 78.11 / 24.45
TOP_N = 20
SRCIDS_PER_LINE = 8


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run 2021 Run 1 EDF-sensor AERMOD with top-20 facility SRCGROUP outputs."
    )
    parser.add_argument("--top-n", type=int, default=TOP_N, help="Number of facilities to group.")
    parser.add_argument("--rerun", action="store_true", help="Rerun AERMOD even if postfiles exist.")
    parser.add_argument("--skip-aermod", action="store_true", help="Only rebuild control files and parse existing postfiles.")
    parser.add_argument("--skip-plots", action="store_true", help="Skip sensor plot generation.")
    return parser.parse_args()


def parse_sfc_flags() -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    with SFC_FILE.open(errors="replace") as f:
        next(f)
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
                    "reading_datetime": pd.Timestamp(year=2000 + yy, month=mo, day=dy)
                    + pd.Timedelta(hours=hr - 1),
                    "sfc_ref_ws": ref_ws,
                    "sfc_ref_wd": ref_wd,
                    "sfc_status": met_status,
                    "calm_hour_flag": ref_ws <= 0.0,
                    "missing_met_hour_flag": met_status == "NAD",
                }
            )
    return pd.DataFrame(rows)


def build_facility_groups(top_n: int) -> pd.DataFrame:
    src = pd.read_csv(SOURCE_MAP, dtype={"facility_id": str, "run1_srcid": str})
    src["ann_value"] = pd.to_numeric(src["ann_value"], errors="coerce")
    src["emis_gps"] = pd.to_numeric(src["emis_gps"], errors="coerce")

    fac = (
        src.groupby(["facility_id", "facility_name"], dropna=False)
        .agg(
            annual_tpy=("ann_value", "sum"),
            emis_gps=("emis_gps", "sum"),
            source_count=("run1_srcid", "count"),
            latitude=("latitude", "mean"),
            longitude=("longitude", "mean"),
        )
        .sort_values("annual_tpy", ascending=False)
        .head(top_n)
        .reset_index()
    )
    fac.insert(0, "rank", np.arange(1, len(fac) + 1))
    fac.insert(1, "srcgroup", [f"FAC{i:03d}" for i in fac["rank"]])
    fac.to_csv(TOP_FACILITIES_OUT, index=False)

    members = src.merge(fac[["facility_id", "srcgroup", "rank"]], on="facility_id", how="inner")
    members = members.sort_values(["rank", "run1_srcid"])
    members.to_csv(SRCGROUP_MAP_OUT, index=False)
    return fac


def write_srcgroup_include(facilities: pd.DataFrame) -> None:
    members = pd.read_csv(SRCGROUP_MAP_OUT, dtype={"facility_id": str, "run1_srcid": str})
    lines = ["   SRCGROUP ALL"]
    for row in facilities.itertuples(index=False):
        ids = members.loc[members["srcgroup"] == row.srcgroup, "run1_srcid"].tolist()
        for start in range(0, len(ids), SRCIDS_PER_LINE):
            chunk = " ".join(ids[start : start + SRCIDS_PER_LINE])
            lines.append(f"   SRCGROUP {row.srcgroup:<8s} {chunk}")
    SRCGROUP_INC.write_text("\n".join(lines) + "\n")


def postfile_for_group(srcgroup: str) -> str:
    return f"run1_point_srcgroup_{srcgroup}_hourly_2021.post"


def write_control_file(facilities: pd.DataFrame) -> None:
    post_lines = [f"   POSTFILE 1 ALL PLOT {postfile_for_group('ALL')}"]
    post_lines.extend(
        f"   POSTFILE 1 {row.srcgroup} PLOT {postfile_for_group(row.srcgroup)}"
        for row in facilities.itertuples(index=False)
    )
    text = f"""CO STARTING
   TITLEONE HGB benzene 2021 EDF sensor validation
   TITLETWO Run 1 point sources with top-20 facility SRCGROUPs
   MODELOPT CONC
   AVERTIME 1
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN
CO FINISHED

SO STARTING
   INCLUDED {SOURCE_BLOCK}
   URBANSRC ALL
   INCLUDED {SRCGROUP_INC.name}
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
{chr(10).join(post_lines)}
   SUMMFILE {SUMMARY_FILE}
OU FINISHED
"""
    CONTROL_FILE.write_text(text)


def expected_postfiles(facilities: pd.DataFrame) -> list[Path]:
    groups = ["ALL", *facilities["srcgroup"].tolist()]
    return [AERMOD_RUN / postfile_for_group(group) for group in groups]


def run_aermod(facilities: pd.DataFrame, rerun: bool) -> dict[str, object]:
    posts = expected_postfiles(facilities)
    if not rerun and all(path.exists() and path.stat().st_size > 0 for path in posts):
        return {
            "returncode": 0,
            "elapsed_seconds": 0.0,
            "run_action": "skipped_existing_postfiles",
            "input_file": str(CONTROL_FILE.relative_to(WORKSPACE)),
            "output_file": str(OUTPUT_FILE.relative_to(WORKSPACE)),
            "postfiles": len(posts),
        }

    start = time.time()
    proc = subprocess.run([str(AERMOD_EXE), CONTROL_FILE.name, OUTPUT_FILE.name], cwd=AERMOD_RUN)
    elapsed = time.time() - start
    if proc.returncode != 0:
        raise SystemExit(f"AERMOD failed with exit code {proc.returncode}")
    return {
        "returncode": proc.returncode,
        "elapsed_seconds": elapsed,
        "run_action": "ran_aermod",
        "input_file": str(CONTROL_FILE.relative_to(WORKSPACE)),
        "output_file": str(OUTPUT_FILE.relative_to(WORKSPACE)),
        "postfiles": len(posts),
    }


def parse_postfile(srcgroup: str, post_path: Path) -> pd.DataFrame:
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
                group = parts[7]
                date_code = parts[8]
            except (ValueError, IndexError):
                continue
            rows.append(
                {
                    "post_row": len(rows) + 1,
                    "srcgroup": group,
                    "expected_srcgroup": srcgroup,
                    "aermod_conc_ugm3": conc,
                    "post_date_code": date_code,
                }
            )
    parsed = pd.DataFrame(rows)
    if parsed.empty:
        return parsed
    parsed["receptor_index"] = (parsed["post_row"] - 1) % len(receptor_map)
    parsed = parsed.merge(
        receptor_map.reset_index().rename(columns={"index": "receptor_index"}),
        on="receptor_index",
        how="left",
    )
    parsed["yy"] = parsed["post_date_code"].astype(str).str.slice(0, 2).astype(int)
    parsed["mo"] = parsed["post_date_code"].astype(str).str.slice(2, 4).astype(int)
    parsed["dy"] = parsed["post_date_code"].astype(str).str.slice(4, 6).astype(int)
    parsed["hr"] = parsed["post_date_code"].astype(str).str.slice(6, 8).astype(int)
    parsed["reading_datetime"] = pd.to_datetime(
        {
            "year": parsed["yy"] + 2000,
            "month": parsed["mo"],
            "day": parsed["dy"],
            "hour": parsed["hr"] - 1,
        }
    )
    keep = [
        "srcgroup",
        "site_id",
        "site_name",
        "cams_id",
        "reading_datetime",
        "aermod_conc_ugm3",
        "post_date_code",
        "utm_e_m",
        "utm_n_m",
        "coordinate_confidence",
    ]
    return parsed[[c for c in keep if c in parsed.columns]]


def load_observations() -> pd.DataFrame:
    edf = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, parse_dates=["reading_datetime"], low_memory=False)
    edf = edf[
        edf["has_provided_coordinates"].astype(bool)
        & edf["sensor_available"].astype(bool)
        & edf["met_available"].astype(bool)
    ].copy()
    edf["obs_ugm3"] = pd.to_numeric(edf["benzene_ppb_num"], errors="coerce") * BENZENE_UGM3_PER_PPB
    edf = edf.dropna(subset=["obs_ugm3"])
    return edf[["site_id", "reading_datetime", "benzene_ppb_num", "obs_ugm3", "longitude", "latitude"]]


def build_contribution_outputs(facilities: pd.DataFrame) -> pd.DataFrame:
    frames = []
    for srcgroup in ["ALL", *facilities["srcgroup"].tolist()]:
        frames.append(parse_postfile(srcgroup, AERMOD_RUN / postfile_for_group(srcgroup)))
    modeled = pd.concat(frames, ignore_index=True)

    obs = load_observations()
    sfc = parse_sfc_flags()
    fac_lookup = facilities[
        ["srcgroup", "rank", "facility_id", "facility_name", "annual_tpy", "emis_gps", "source_count"]
    ]
    modeled = modeled.merge(fac_lookup, on="srcgroup", how="left")
    modeled["facility_name"] = modeled["facility_name"].fillna("ALL point sources")

    compare = modeled.merge(obs, on=["site_id", "reading_datetime"], how="inner")
    compare = compare.merge(
        sfc[["reading_datetime", "sfc_ref_ws", "sfc_ref_wd", "sfc_status", "calm_hour_flag"]],
        on="reading_datetime",
        how="left",
    )
    compare.to_csv(CONTRIB_COMPARE_OUT, index=False)
    return compare


def pearson(obs: np.ndarray, pred: np.ndarray) -> float:
    if len(obs) <= 1 or np.std(obs) == 0 or np.std(pred) == 0:
        return float("nan")
    return float(np.corrcoef(obs, pred)[0, 1])


def spearman(obs: pd.Series, pred: pd.Series) -> float:
    ranked = pd.DataFrame({"obs": obs, "pred": pred}).rank(method="average")
    return pearson(ranked["obs"].to_numpy(), ranked["pred"].to_numpy())


def metric_row(grp: pd.DataFrame, label: str) -> dict[str, object]:
    obs = grp["obs_ugm3"].astype(float).to_numpy()
    pred = grp["aermod_conc_ugm3"].astype(float).to_numpy()
    eps = 1e-9
    ratio = pred / np.maximum(obs, eps)
    return {
        "run": label,
        "sources": "Run 1 point-ready stacks",
        "met": "KHOU",
        "n": len(grp),
        "mean_pred": float(np.mean(pred)),
        "mean_obs": float(np.mean(obs)),
        "FB_validation_convention": float(2.0 * (np.mean(obs) - np.mean(pred)) / (np.mean(obs) + np.mean(pred))),
        "FAC2": float(np.mean((ratio >= 0.5) & (ratio <= 2.0))),
        "Pearson_r": pearson(obs, pred),
        "Spearman_rho": spearman(grp["obs_ugm3"], grp["aermod_conc_ugm3"]),
        "RMSE": float(np.sqrt(np.mean((pred - obs) ** 2))),
        "NMB": float(np.sum(pred - obs) / np.sum(obs)),
    }


def build_metrics(compare: pd.DataFrame) -> None:
    total = compare[compare["srcgroup"] == "ALL"].copy()
    rows = [metric_row(total, "E2 Run 1 + top-20 SRCGROUPs")]
    rows.append(metric_row(total[~total["calm_hour_flag"]], "E2 Run 1 + top-20 SRCGROUPs non-calm"))
    pd.DataFrame(rows).to_csv(METRICS_OUT, index=False)


def build_sensor_dominance(compare: pd.DataFrame) -> pd.DataFrame:
    facilities = compare[compare["srcgroup"] != "ALL"].copy()
    total = compare[compare["srcgroup"] == "ALL"][
        ["site_id", "reading_datetime", "aermod_conc_ugm3"]
    ].rename(columns={"aermod_conc_ugm3": "total_point_pred_ugm3"})
    facilities = facilities.merge(total, on=["site_id", "reading_datetime"], how="left")
    summary = (
        facilities.groupby(["site_id", "site_name", "srcgroup", "facility_id", "facility_name"], dropna=False)
        .agg(
            mean_facility_pred_ugm3=("aermod_conc_ugm3", "mean"),
            max_facility_pred_ugm3=("aermod_conc_ugm3", "max"),
            mean_total_point_pred_ugm3=("total_point_pred_ugm3", "mean"),
            mean_obs_ugm3=("obs_ugm3", "mean"),
            hours=("aermod_conc_ugm3", "size"),
        )
        .reset_index()
    )
    summary["mean_share_of_total_point_pred"] = (
        summary["mean_facility_pred_ugm3"] / summary["mean_total_point_pred_ugm3"].replace(0, np.nan)
    )
    summary = summary.sort_values(["site_id", "mean_facility_pred_ugm3"], ascending=[True, False])
    summary["sensor_facility_rank"] = summary.groupby("site_id").cumcount() + 1
    summary.to_csv(SENSOR_DOMINANCE_OUT, index=False)
    return summary


def make_plots(compare: pd.DataFrame, dominance: pd.DataFrame) -> None:
    try:
        import os
        import tempfile

        os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "emissionsdata_matplotlib"))
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is not installed; skipping plots")
        return

    PLOT_DIR.mkdir(parents=True, exist_ok=True)
    total = compare[compare["srcgroup"] == "ALL"].copy()
    for site_id, site_total in total.groupby("site_id"):
        top = dominance[(dominance["site_id"] == site_id) & (dominance["sensor_facility_rank"] == 1)]
        if top.empty:
            continue
        top_group = top["srcgroup"].iloc[0]
        top_name = top["facility_name"].iloc[0]
        site_fac = compare[(compare["site_id"] == site_id) & (compare["srcgroup"] == top_group)].copy()
        site_name = site_total["site_name"].iloc[0]

        total_daily = site_total.set_index("reading_datetime")[["obs_ugm3", "aermod_conc_ugm3"]].resample("D").mean()
        fac_daily = site_fac.set_index("reading_datetime")[["aermod_conc_ugm3"]].resample("D").mean()

        fig, ax = plt.subplots(figsize=(12, 4.8))
        ax.plot(total_daily.index, total_daily["obs_ugm3"], label="Observed EDF", color="#222222", linewidth=1.1)
        ax.plot(
            total_daily.index,
            total_daily["aermod_conc_ugm3"],
            label="AERMOD Run 1 total",
            color="#1f77b4",
            linewidth=1.0,
        )
        ax.plot(
            fac_daily.index,
            fac_daily["aermod_conc_ugm3"],
            label=f"Top facility: {top_name}",
            color="#d62728",
            linewidth=0.9,
        )
        ax.set_title(f"{site_name}: observed vs Run 1 total vs dominant facility")
        ax.set_ylabel("Daily mean benzene (ug/m3)")
        ax.set_xlabel("2021")
        ax.legend(loc="upper right", fontsize=8)
        ax.grid(True, alpha=0.25)
        fig.tight_layout()
        safe_name = "".join(ch if ch.isalnum() else "_" for ch in site_name).strip("_")
        fig.savefig(PLOT_DIR / f"{site_id}_{safe_name}_daily.png", dpi=160)
        plt.close(fig)


def main() -> None:
    args = parse_args()
    OUTPUTS.mkdir(exist_ok=True)

    facilities = build_facility_groups(args.top_n)
    write_srcgroup_include(facilities)
    write_control_file(facilities)

    status = {
        "returncode": 0,
        "elapsed_seconds": 0.0,
        "run_action": "skip_aermod_requested",
        "input_file": str(CONTROL_FILE.relative_to(WORKSPACE)),
        "output_file": str(OUTPUT_FILE.relative_to(WORKSPACE)),
        "postfiles": len(expected_postfiles(facilities)),
    }
    if not args.skip_aermod:
        status = run_aermod(facilities, args.rerun)

    compare = build_contribution_outputs(facilities)
    build_metrics(compare)
    dominance = build_sensor_dominance(compare)
    if not args.skip_plots:
        make_plots(compare, dominance)

    print("Run 1 SRCGROUP diagnostic complete")
    print(pd.DataFrame([status]).to_string(index=False))
    print(f"top_facilities: {TOP_FACILITIES_OUT}")
    print(f"srcgroup_members: {SRCGROUP_MAP_OUT}")
    print(f"contributions: {CONTRIB_COMPARE_OUT}")
    print(f"sensor_dominance: {SENSOR_DOMINANCE_OUT}")
    print(f"metrics: {METRICS_OUT}")
    print(f"plots: {PLOT_DIR}")


if __name__ == "__main__":
    main()
