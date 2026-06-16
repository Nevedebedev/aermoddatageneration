from __future__ import annotations

from pathlib import Path

import pandas as pd
from pyproj import Geod


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"

SENSOR_METRICS = OUTPUTS / "aermod_2021_sensor_validation_sensor_metrics.csv"
EDF_HOURLY = OUTPUTS / "edf_aermod_hourly_match_2021_with_coords.csv"
TOP_FACILITIES = OUTPUTS / "run1_top20_benzene_facilities_2021.csv"
DOMINANCE = OUTPUTS / "run1_point_srcgroup_sensor_dominance_2021.csv"
OUT = OUTPUTS / "steers_collection_targets_2021.csv"

GEOD = Geod(ellps="WGS84")


def distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    _, _, meters = GEOD.inv(lon1, lat1, lon2, lat2)
    return meters / 1000.0


def main() -> None:
    metrics = pd.read_csv(SENSOR_METRICS, dtype={"site_id": str})
    run2 = metrics[metrics["model_config"] == "run2_all"].copy()
    run2["sensor_nmb"] = (run2["mean_pred_ugm3"] - run2["mean_obs_ugm3"]) / run2["mean_obs_ugm3"]
    run2 = run2.sort_values(["pearson_r", "fac2"], ascending=[True, True]).head(5)

    edf = pd.read_csv(EDF_HOURLY, dtype={"site_id": str}, low_memory=False)
    sensors = (
        edf[edf["has_provided_coordinates"].astype(bool)]
        .groupby(["site_id", "site_name"], dropna=False)
        .agg(sensor_latitude=("latitude", "first"), sensor_longitude=("longitude", "first"))
        .reset_index()
    )
    worst = run2.merge(sensors, on=["site_id", "site_name"], how="left")

    top = pd.read_csv(TOP_FACILITIES, dtype={"facility_id": str})
    dom = pd.read_csv(DOMINANCE, dtype={"site_id": str, "facility_id": str})
    dom = dom[dom["sensor_facility_rank"] == 1][["site_id", "facility_id", "srcgroup"]].rename(
        columns={"srcgroup": "dominant_srcgroup"}
    )

    rows: list[dict[str, object]] = []
    for sensor in worst.itertuples(index=False):
        candidates = top.copy()
        candidates["distance_km"] = candidates.apply(
            lambda row: distance_km(
                sensor.sensor_longitude,
                sensor.sensor_latitude,
                row["longitude"],
                row["latitude"],
            ),
            axis=1,
        )
        candidates = candidates.sort_values(["distance_km", "annual_tpy"]).head(5)
        dominant = dom.loc[dom["site_id"] == sensor.site_id]
        dominant_facility = dominant["facility_id"].iloc[0] if not dominant.empty else None
        for facility in candidates.itertuples(index=False):
            rows.append(
                {
                    "site_id": sensor.site_id,
                    "site_name": sensor.site_name,
                    "baseline_run2_pearson_r": sensor.pearson_r,
                    "baseline_run2_fac2": sensor.fac2,
                    "baseline_run2_sensor_nmb": sensor.sensor_nmb,
                    "sensor_latitude": sensor.sensor_latitude,
                    "sensor_longitude": sensor.sensor_longitude,
                    "srcgroup": facility.srcgroup,
                    "facility_id": facility.facility_id,
                    "facility_name": facility.facility_name,
                    "annual_tpy": facility.annual_tpy,
                    "distance_km": facility.distance_km,
                    "is_dominant_e2_group": facility.facility_id == dominant_facility,
                    "collection_priority": "worst_sensor_nearby_top20_facility",
                    "steers_next_step": "search 2021 TCEQ STEERS emission events for benzene/VOC MSS/upset reports",
                }
            )

    out = pd.DataFrame(rows).sort_values(
        ["baseline_run2_pearson_r", "site_id", "is_dominant_e2_group", "distance_km"],
        ascending=[True, True, False, True],
    )
    out.insert(0, "priority_rank", range(1, len(out) + 1))
    out.to_csv(OUT, index=False)
    print(f"wrote {len(out)} rows to {OUT}")
    print(out.head(15).to_string(index=False))


if __name__ == "__main__":
    main()
