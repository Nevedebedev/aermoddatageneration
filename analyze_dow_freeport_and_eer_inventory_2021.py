#!/usr/bin/env python3
"""Build pre-HOUREMIS diagnostics for EER event value.

Outputs:
- Dow Freeport FAC003 source-attribution fraction at each EDF sensor.
- Event-level EER benzene/VOC inventory with mass classes and cumulative rank.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"

ATTRIBUTION = OUT / "run1_point_srcgroup_sensor_dominance_2021.csv"
TOP20_ISOLATION = OUT / "run1_top20_isolation_by_sensor_2021.csv"
EER_EVENTS = OUT / "eer_2021_events_resolved_rns.csv"
EER_CONTAMINANTS = OUT / "eer_2021_contaminants_resolved_rns.csv"

DOW_OUT = OUT / "dow_freeport_sensor_attribution_2021.csv"
EVENT_INV_OUT = OUT / "eer_2021_benzene_event_inventory.csv"
EVENT_RANK_OUT = OUT / "eer_2021_benzene_event_mass_ranking.csv"


def classify_benzene(mass_lb: float) -> str:
    if mass_lb >= 100:
        return "benzene >= 100 lb"
    if mass_lb >= 10:
        return "benzene 10-100 lb"
    return "benzene < 10 lb"


def build_dow_attribution() -> pd.DataFrame:
    dominance = pd.read_csv(ATTRIBUTION)
    isolation = pd.read_csv(TOP20_ISOLATION)

    dominant = dominance[dominance["sensor_facility_rank"] == 1][
        ["site_id", "site_name", "facility_name", "mean_facility_pred_ugm3"]
    ].rename(
        columns={
            "facility_name": "dominant_facility",
            "mean_facility_pred_ugm3": "dominant_facility_mean_pred_ugm3",
        }
    )
    dow = dominance[dominance["srcgroup"] == "FAC003"][
        [
            "site_id",
            "site_name",
            "mean_facility_pred_ugm3",
            "max_facility_pred_ugm3",
            "mean_total_point_pred_ugm3",
            "mean_share_of_total_point_pred",
            "sensor_facility_rank",
        ]
    ].rename(
        columns={
            "mean_facility_pred_ugm3": "dow_freeport_mean_pred_ugm3",
            "max_facility_pred_ugm3": "dow_freeport_max_pred_ugm3",
            "mean_share_of_total_point_pred": "dow_freeport_fraction_of_total_point",
            "sensor_facility_rank": "dow_freeport_sensor_facility_rank",
        }
    )
    top20 = isolation[
        ["site_id", "site_name", "top20_fraction_of_total_modeled", "top20_modeled_mean", "total_modeled_mean"]
    ]

    result = (
        top20.merge(dominant, on=["site_id", "site_name"], how="left")
        .merge(dow, on=["site_id", "site_name"], how="left")
        .sort_values("dow_freeport_fraction_of_total_point", ascending=False)
    )
    result["top20_modeled_mean_from_fraction"] = (
        result["total_modeled_mean"] * result["top20_fraction_of_total_modeled"]
    )
    result["dow_freeport_fraction_of_top20"] = (
        result["dow_freeport_mean_pred_ugm3"] / result["top20_modeled_mean_from_fraction"]
    )
    result.to_csv(DOW_OUT, index=False)
    return result


def build_event_inventory() -> tuple[pd.DataFrame, pd.DataFrame]:
    events = pd.read_csv(EER_EVENTS, dtype={"incident": str})
    contaminants = pd.read_csv(EER_CONTAMINANTS, dtype={"incident": str})

    pounds = contaminants[contaminants["is_pounds"] == True].copy()  # noqa: E712
    pounds["quantity"] = pd.to_numeric(pounds["quantity"], errors="coerce").fillna(0.0)

    benzene = (
        pounds[pounds["is_benzene"] == True]  # noqa: E712
        .groupby("incident", as_index=False)["quantity"]
        .sum()
        .rename(columns={"quantity": "benzene_lb"})
    )
    voc = (
        pounds[pounds["is_reported_voc"] == True]  # noqa: E712
        .groupby("incident", as_index=False)["quantity"]
        .sum()
        .rename(columns={"quantity": "VOC_lb"})
    )
    total = (
        pounds.groupby("incident", as_index=False)["quantity"]
        .sum()
        .rename(columns={"quantity": "total_reported_contaminant_lb"})
    )

    inv = (
        events.merge(benzene, on="incident", how="left")
        .merge(voc, on="incident", how="left")
        .merge(total, on="incident", how="left")
    )
    for col in ["benzene_lb", "VOC_lb", "total_reported_contaminant_lb"]:
        inv[col] = pd.to_numeric(inv[col], errors="coerce").fillna(0.0)

    inv["start_time"] = pd.to_datetime(inv["began"], format="%m/%d/%Y %I:%M %p", errors="coerce")
    inv["end_time"] = pd.to_datetime(inv["ended"], format="%m/%d/%Y %I:%M %p", errors="coerce")
    inv["duration_hr"] = (inv["end_time"] - inv["start_time"]).dt.total_seconds() / 3600.0
    inv["benzene_mass_class"] = inv["benzene_lb"].map(classify_benzene)
    inv["event_time_basis"] = "TCEQ EER reported local time, treated as Central time"

    inv = inv.rename(
        columns={
            "incident": "event_id",
            "rn": "RN",
            "nei_facility_name": "facility",
        }
    )

    event_cols = [
        "event_id",
        "RN",
        "srcgroup",
        "facility",
        "selected_tceq_name",
        "start_time",
        "end_time",
        "duration_hr",
        "benzene_lb",
        "VOC_lb",
        "total_reported_contaminant_lb",
        "benzene_mass_class",
        "event_type",
        "report_type",
        "cause",
        "event_time_basis",
    ]
    inventory = inv[event_cols].sort_values(["start_time", "event_id"])
    inventory.to_csv(EVENT_INV_OUT, index=False)

    ranking = inventory.sort_values("benzene_lb", ascending=False).copy()
    total_benzene = ranking["benzene_lb"].sum()
    ranking["benzene_rank"] = range(1, len(ranking) + 1)
    ranking["cumulative_benzene_lb"] = ranking["benzene_lb"].cumsum()
    ranking["cumulative_benzene_fraction"] = (
        ranking["cumulative_benzene_lb"] / total_benzene if total_benzene else 0.0
    )
    ranking.to_csv(EVENT_RANK_OUT, index=False)
    return inventory, ranking


def main() -> int:
    dow = build_dow_attribution()
    inventory, ranking = build_event_inventory()

    print("Dow Freeport FAC003 contribution by EDF sensor:")
    printable_dow = dow[
        [
            "site_name",
            "dominant_facility",
            "top20_fraction_of_total_modeled",
            "dow_freeport_fraction_of_total_point",
            "dow_freeport_fraction_of_top20",
            "dow_freeport_sensor_facility_rank",
        ]
    ].copy()
    for col in [
        "top20_fraction_of_total_modeled",
        "dow_freeport_fraction_of_total_point",
        "dow_freeport_fraction_of_top20",
    ]:
        printable_dow[col] = printable_dow[col].round(4)
    print(printable_dow.to_string(index=False))

    class_summary = (
        inventory.groupby("benzene_mass_class", as_index=False)
        .agg(event_count=("event_id", "count"), benzene_lb=("benzene_lb", "sum"))
        .sort_values("benzene_lb", ascending=False)
    )
    total_benzene = inventory["benzene_lb"].sum()
    n80 = int((ranking["cumulative_benzene_fraction"] <= 0.8).sum())
    if not ranking.empty and (ranking["cumulative_benzene_fraction"] > 0.8).any():
        n80 += 1

    print("\nEvent benzene class summary:")
    print(class_summary.to_string(index=False))
    print(f"\nTotal explicit benzene: {total_benzene:.5f} lb")
    print(f"Events needed to reach >=80% benzene mass: {n80}")
    print("\nTop 12 benzene events:")
    print(
        ranking[
            ["benzene_rank", "event_id", "RN", "facility", "start_time", "duration_hr", "benzene_lb", "cumulative_benzene_fraction"]
        ]
        .head(12)
        .to_string(index=False)
    )
    print(f"\nWrote {DOW_OUT}")
    print(f"Wrote {EVENT_INV_OUT}")
    print(f"Wrote {EVENT_RANK_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
