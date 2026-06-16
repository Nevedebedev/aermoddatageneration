from __future__ import annotations

from pathlib import Path

import pandas as pd

import run_aermod_hour_2021 as hourly


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run_2021"

EDF_HOURLY = OUTPUTS / "edf_aermod_hourly_match_2021_with_coords.csv"
CROSSWALK = OUTPUTS / "edf_sensor_site_crosswalk_2021.csv"

SENSOR_RECEPTORS = AERMOD_RUN / "receptors_edf_sensors_2021.rou"
SENSOR_RECEPTOR_MAP = AERMOD_RUN / "receptors_edf_sensors_2021_map.csv"
SCENARIO_MANIFEST = OUTPUTS / "edf_aermod_hourly_scenarios_2021.csv"
EDF_MODEL_JOIN_TEMPLATE = OUTPUTS / "edf_aermod_compare_template_2021.csv"


def load_sensor_receptors() -> pd.DataFrame:
    df = pd.read_csv(CROSSWALK, dtype={"site_id": str}, low_memory=False)
    df = df[
        df["in_edf_2021"].astype(bool)
        & df["longitude"].notna()
        & df["latitude"].notna()
        & df["utm_e_m"].notna()
        & df["utm_n_m"].notna()
    ].copy()
    df = df.sort_values("site_id").reset_index(drop=True)
    df["receptor_id"] = [f"S{i:03d}" for i in range(1, len(df) + 1)]
    return df


def write_sensor_receptors(receptors: pd.DataFrame) -> None:
    AERMOD_RUN.mkdir(exist_ok=True)
    with SENSOR_RECEPTORS.open("w") as f:
        f.write("** EDF benzene sensor receptors - flat terrain\n")
        f.write("** Generated from outputs/edf_sensor_site_crosswalk_2021.csv\n")
        f.write("RE ELEVUNIT METERS\n")
        for row in receptors.itertuples(index=False):
            f.write(f"   DISCCART {row.utm_e_m:12.2f} {row.utm_n_m:12.2f}       0.00       0.00\n")

    cols = [
        "receptor_id",
        "site_id",
        "site_name",
        "cams_id",
        "longitude",
        "latitude",
        "utm_e_m",
        "utm_n_m",
        "status",
        "coordinate_confidence",
        "mapping_note",
    ]
    receptors[[c for c in cols if c in receptors.columns]].to_csv(SENSOR_RECEPTOR_MAP, index=False)


def build_scenario_manifest() -> pd.DataFrame:
    df = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, low_memory=False)
    df["reading_datetime"] = pd.to_datetime(df["reading_datetime"], errors="coerce")
    mask = df["all_data_available"].astype(bool) & df["has_provided_coordinates"].astype(bool)

    scenarios = (
        df.loc[mask, ["reading_datetime", "aermod_date", "aermod_hour"]]
        .drop_duplicates()
        .sort_values("reading_datetime")
        .reset_index(drop=True)
    )
    scenarios["scenario_id"] = [f"EDF2021_{i:05d}" for i in range(1, len(scenarios) + 1)]
    scenarios["stamp"] = scenarios["reading_datetime"].dt.strftime("%Y%m%d") + "_hr" + scenarios["aermod_hour"].astype(int).astype(str).str.zfill(2)
    scenarios["aermod_input"] = "aermod_run_2021/aermod_run1_point_" + scenarios["stamp"] + "_edf_sensors.inp"
    scenarios["aermod_output"] = "aermod_run_2021/aermod_run1_point_" + scenarios["stamp"] + "_edf_sensors.out"
    scenarios["aermod_postfile"] = "aermod_run_2021/run1_point_" + scenarios["stamp"] + "_edf_sensors.post"
    scenarios["aermod_sumfile"] = "aermod_run_2021/run1_point_" + scenarios["stamp"] + "_edf_sensors.sum"
    scenarios["run_command"] = (
        "python run_aermod_hour_2021.py "
        + scenarios["aermod_date"].astype(str)
        + " "
        + scenarios["aermod_hour"].astype(int).astype(str)
        + " --sources full --receptors edf_sensors --run"
    )
    return scenarios


def write_scenario_inputs(scenarios: pd.DataFrame) -> None:
    for row in scenarios.itertuples(index=False):
        dt = pd.Timestamp(row.reading_datetime).to_pydatetime()
        hourly.write_input(dt, int(row.aermod_hour), "full", "edf_sensors")


def build_compare_template(scenarios: pd.DataFrame) -> pd.DataFrame:
    df = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, low_memory=False)
    df["reading_datetime"] = pd.to_datetime(df["reading_datetime"], errors="coerce")
    df = df[df["all_data_available"].astype(bool) & df["has_provided_coordinates"].astype(bool)].copy()
    keep = [
        "site_id",
        "site_name",
        "cams_id",
        "reading_datetime",
        "aermod_date",
        "aermod_hour",
        "benzene_ppb",
        "benzene_ppb_num",
        "longitude",
        "latitude",
        "utm_e_m",
        "utm_n_m",
        "coordinate_confidence",
    ]
    df = df[[c for c in keep if c in df.columns]]
    df["stamp"] = df["reading_datetime"].dt.strftime("%Y%m%d") + "_hr" + df["aermod_hour"].astype(int).astype(str).str.zfill(2)
    df = df.merge(scenarios[["stamp", "scenario_id", "aermod_postfile"]], on="stamp", how="left")
    df["aermod_conc_ugm3"] = pd.NA
    df["aermod_result_available"] = False
    return df


def main() -> None:
    receptors = load_sensor_receptors()
    write_sensor_receptors(receptors)

    scenarios = build_scenario_manifest()
    write_scenario_inputs(scenarios)
    scenarios.to_csv(SCENARIO_MANIFEST, index=False)

    template = build_compare_template(scenarios)
    template.to_csv(EDF_MODEL_JOIN_TEMPLATE, index=False)

    print(f"EDF sensor receptors: {len(receptors):,}")
    print(f"Unique EDF/AERMOD hourly scenarios: {len(scenarios):,}")
    print(f"EDF sensor site-hour comparison rows: {len(template):,}")
    print(f"Wrote: {SENSOR_RECEPTORS.relative_to(WORKSPACE)}")
    print(f"Wrote: {SENSOR_RECEPTOR_MAP.relative_to(WORKSPACE)}")
    print(f"Wrote: {SCENARIO_MANIFEST.relative_to(WORKSPACE)}")
    print(f"Wrote: {EDF_MODEL_JOIN_TEMPLATE.relative_to(WORKSPACE)}")
    print("\nFirst scenarios:")
    print(scenarios.head(10).to_string(index=False))


if __name__ == "__main__":
    main()
