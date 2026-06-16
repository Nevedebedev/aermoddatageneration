from __future__ import annotations

from pathlib import Path

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"

CONTRIB = OUTPUTS / "run1_point_srcgroup_hourly_contrib_2021.csv"
DOMINANCE = OUTPUTS / "run1_point_srcgroup_sensor_dominance_2021.csv"
OUT = OUTPUTS / "run1_top20_isolation_by_sensor_2021.csv"


def main() -> None:
    cols = [
        "srcgroup",
        "site_id",
        "site_name",
        "reading_datetime",
        "aermod_conc_ugm3",
    ]
    df = pd.read_csv(CONTRIB, usecols=cols, dtype={"site_id": str}, parse_dates=["reading_datetime"])

    total = (
        df[df["srcgroup"] == "ALL"]
        .groupby(["site_id", "site_name"], as_index=False)
        .agg(total_modeled_sum=("aermod_conc_ugm3", "sum"), total_modeled_mean=("aermod_conc_ugm3", "mean"))
    )
    top20 = (
        df[df["srcgroup"] != "ALL"]
        .groupby(["site_id", "site_name"], as_index=False)
        .agg(top20_modeled_sum=("aermod_conc_ugm3", "sum"), top20_modeled_mean=("aermod_conc_ugm3", "mean"))
    )

    out = total.merge(top20, on=["site_id", "site_name"], how="inner")
    out["top20_fraction_of_total_modeled"] = out["top20_modeled_sum"] / out["total_modeled_sum"]

    dominance = pd.read_csv(DOMINANCE, dtype={"site_id": str})
    dominance = dominance[dominance["sensor_facility_rank"] == 1][
        ["site_id", "srcgroup", "facility_id", "facility_name", "mean_facility_pred_ugm3"]
    ].rename(
        columns={
            "srcgroup": "dominant_srcgroup",
            "facility_id": "dominant_facility_id",
            "facility_name": "dominant_facility",
            "mean_facility_pred_ugm3": "dominant_facility_mean_pred_ugm3",
        }
    )
    out = out.merge(dominance, on="site_id", how="left")
    out = out.sort_values("top20_fraction_of_total_modeled", ascending=False)
    out.to_csv(OUT, index=False)

    print(
        out[
            [
                "site_name",
                "top20_fraction_of_total_modeled",
                "dominant_facility",
            ]
        ].to_string(
            index=False,
            formatters={"top20_fraction_of_total_modeled": lambda value: f"{value:.3f}"},
        )
    )
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
