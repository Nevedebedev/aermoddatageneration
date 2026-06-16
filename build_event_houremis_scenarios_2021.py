#!/usr/bin/env python3
"""Build event-augmented Run 1 AERMOD HOUREMIS scenarios for 2021.

H1 uses explicit benzene EER events at Ship Channel-relevant facilities:
FAC006 Baytown Refinery, FAC013 Channelview Complex, FAC019 Houston
Refining, and FAC016 Galena Park Terminal.

H2 adds FAC003 Dow Freeport as a sensitivity branch.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from pandas.errors import PerformanceWarning


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run_2021"
HOUREMIS_DIR = AERMOD_RUN / "houremis"

SOURCE_MEMBERS = OUTPUTS / "run1_top20_facility_srcgroup_members_2021.csv"
EVENT_INVENTORY = OUTPUTS / "eer_2021_benzene_event_inventory.csv"

H1_HOUREMIS = HOUREMIS_DIR / "h1_shipchannel_explicit_benzene_2021.hre"
H2_HOUREMIS = HOUREMIS_DIR / "h2_shipchannel_plus_dow_explicit_benzene_2021.hre"

H1_CONTROL = AERMOD_RUN / "aermod_h1_shipchannel_events_edf_sensors_2021.inp"
H2_CONTROL = AERMOD_RUN / "aermod_h2_shipchannel_plus_dow_events_edf_sensors_2021.inp"
H1_SMOKE_CONTROL = AERMOD_RUN / "aermod_h1_shipchannel_events_smoke_20210215_20210221.inp"
H2_SMOKE_CONTROL = AERMOD_RUN / "aermod_h2_shipchannel_plus_dow_events_smoke_20210215_20210221.inp"

SUMMARY_OUT = OUTPUTS / "event_augmented_houremis_summary_2021.csv"
EVENT_ALLOCATION_OUT = OUTPUTS / "event_augmented_houremis_event_allocation_2021.csv"

LBS_TO_G = 453.59237
YEAR_START = pd.Timestamp("2021-01-01 00:00:00")
YEAR_END = pd.Timestamp("2022-01-01 00:00:00")
HOURS = pd.date_range(YEAR_START, periods=8760, freq="h")
warnings.filterwarnings("ignore", category=PerformanceWarning)


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    srcgroups: tuple[str, ...]
    houremis_path: Path
    control_path: Path
    smoke_control_path: Path
    postfile: str
    annual_postfile: str
    summary_file: str


SCENARIOS = [
    Scenario(
        scenario_id="H1",
        title="Ship Channel explicit benzene events only",
        srcgroups=("FAC006", "FAC013", "FAC019", "FAC016"),
        houremis_path=H1_HOUREMIS,
        control_path=H1_CONTROL,
        smoke_control_path=H1_SMOKE_CONTROL,
        postfile="h1_shipchannel_events_edf_sensors_hourly_2021.post",
        annual_postfile="h1_shipchannel_events_edf_sensors_annual_2021.post",
        summary_file="h1_shipchannel_events_edf_sensors_2021.sum",
    ),
    Scenario(
        scenario_id="H2",
        title="Ship Channel explicit benzene events plus Dow Freeport sensitivity",
        srcgroups=("FAC006", "FAC013", "FAC019", "FAC016", "FAC003"),
        houremis_path=H2_HOUREMIS,
        control_path=H2_CONTROL,
        smoke_control_path=H2_SMOKE_CONTROL,
        postfile="h2_shipchannel_plus_dow_events_edf_sensors_hourly_2021.post",
        annual_postfile="h2_shipchannel_plus_dow_events_edf_sensors_annual_2021.post",
        summary_file="h2_shipchannel_plus_dow_events_edf_sensors_2021.sum",
    ),
]


def compress_source_ranges(source_ids: list[str], max_fields: int = 6) -> list[str]:
    """Return HOUREMIS source fields split into reasonable-length chunks."""
    values = sorted(source_ids, key=lambda s: int(s[1:]))
    ranges: list[str] = []
    start = prev = values[0]
    for value in values[1:]:
        if int(value[1:]) == int(prev[1:]) + 1:
            prev = value
            continue
        ranges.append(start if start == prev else f"{start}-{prev}")
        start = prev = value
    ranges.append(start if start == prev else f"{start}-{prev}")
    return [" ".join(ranges[i : i + max_fields]) for i in range(0, len(ranges), max_fields)]


def hourly_event_rates(events: pd.DataFrame) -> tuple[pd.DataFrame, list[dict[str, object]]]:
    """Return event hour-average facility rates in g/s and audit rows."""
    hourly = pd.DataFrame(0.0, index=HOURS, columns=sorted(events["srcgroup"].unique()))
    audit_rows: list[dict[str, object]] = []

    for event in events.itertuples(index=False):
        start = pd.Timestamp(event.start_time)
        end = pd.Timestamp(event.end_time)
        if pd.isna(start) or pd.isna(end):
            continue
        effective_end = max(end, start + pd.Timedelta(hours=1))
        duration_s = max((effective_end - start).total_seconds(), 3600.0)
        event_gps = float(event.benzene_lb) * LBS_TO_G / duration_s

        clipped_start = max(start, YEAR_START)
        clipped_end = min(effective_end, YEAR_END)
        if clipped_start >= clipped_end:
            continue

        first_hour = clipped_start.floor("h")
        last_hour = (clipped_end - pd.Timedelta(nanoseconds=1)).floor("h")
        total_hour_fraction = 0.0
        for hour_start in pd.date_range(first_hour, last_hour, freq="h"):
            hour_end = hour_start + pd.Timedelta(hours=1)
            overlap_s = max(
                0.0,
                (min(hour_end, clipped_end) - max(hour_start, clipped_start)).total_seconds(),
            )
            if overlap_s <= 0:
                continue
            hourly.loc[hour_start, event.srcgroup] += event_gps * overlap_s / 3600.0
            total_hour_fraction += overlap_s / 3600.0

        audit_rows.append(
            {
                "event_id": event.event_id,
                "srcgroup": event.srcgroup,
                "facility": event.facility,
                "start_time": start,
                "end_time": end,
                "effective_end_time": effective_end,
                "benzene_lb": float(event.benzene_lb),
                "duration_s_for_rate": duration_s,
                "event_gps": event_gps,
                "modeled_hour_fraction_sum": total_hour_fraction,
                "modeled_mass_lb_in_2021": event_gps * total_hour_fraction * 3600.0 / LBS_TO_G,
            }
        )
    return hourly, audit_rows


def build_scenario(scenario: Scenario, members: pd.DataFrame, events: pd.DataFrame) -> dict[str, object]:
    scenario_members = members[members["srcgroup"].isin(scenario.srcgroups)].copy()
    scenario_members = scenario_members.sort_values("run1_srcid")
    scenario_events = events[
        events["srcgroup"].isin(scenario.srcgroups) & (pd.to_numeric(events["benzene_lb"], errors="coerce") > 0)
    ].copy()

    hourly_facility_rates, audit_rows = hourly_event_rates(scenario_events)
    source_rates = pd.DataFrame(index=HOURS)
    source_event_mass_lb = {}

    for srcgroup, group in scenario_members.groupby("srcgroup"):
        total_baseline = group["emis_gps"].sum()
        if total_baseline <= 0:
            shares = np.repeat(1.0 / len(group), len(group))
        else:
            shares = group["emis_gps"].to_numpy() / total_baseline
        facility_event = hourly_facility_rates.get(srcgroup, pd.Series(0.0, index=HOURS))
        for row, share in zip(group.itertuples(index=False), shares):
            values = float(row.emis_gps) + facility_event.to_numpy() * share
            source_rates[row.run1_srcid] = values
            source_event_mass_lb[row.run1_srcid] = float(
                ((values - float(row.emis_gps)).sum() * 3600.0 / LBS_TO_G)
            )

    HOUREMIS_DIR.mkdir(parents=True, exist_ok=True)
    with scenario.houremis_path.open("w") as f:
        for hour_start in HOURS:
            yy, mo, dy = hour_start.year, hour_start.month, hour_start.day
            aermod_hour = hour_start.hour + 1
            for row in scenario_members.itertuples(index=False):
                q = source_rates.at[hour_start, row.run1_srcid]
                f.write(
                    f"SO HOUREMIS {yy:04d} {mo:02d} {dy:02d} {aermod_hour:02d} "
                    f"{row.run1_srcid:<8s} {q:.8E} {float(row.stktemp_k):.3f} {float(row.stkvel_mps):.5f}\n"
                )

    for audit in audit_rows:
        audit["scenario_id"] = scenario.scenario_id

    source_chunks = compress_source_ranges(scenario_members["run1_srcid"].tolist())
    write_control(scenario, source_chunks, smoke=False)
    write_control(scenario, source_chunks, smoke=True)

    baseline_tpy = float(scenario_members["ann_value"].sum())
    event_mass_lb = float(sum(row["modeled_mass_lb_in_2021"] for row in audit_rows))
    hourly_event_mass_lb = float(
        sum(source_event_mass_lb.values())
    )
    expected_lines = 8760 * len(scenario_members)
    data_lines = sum(1 for line in scenario.houremis_path.open(errors="replace") if not line.startswith("**"))

    return {
        "scenario_id": scenario.scenario_id,
        "title": scenario.title,
        "srcgroups": ";".join(scenario.srcgroups),
        "facility_count": scenario_members["srcgroup"].nunique(),
        "source_count": len(scenario_members),
        "event_count_with_benzene": len(scenario_events),
        "baseline_tpy_for_hourly_sources": baseline_tpy,
        "event_mass_lb_in_2021_from_events": event_mass_lb,
        "event_mass_lb_in_2021_from_source_rates": hourly_event_mass_lb,
        "houremis_file": str(scenario.houremis_path.relative_to(WORKSPACE)),
        "houremis_data_lines": data_lines,
        "expected_houremis_data_lines": expected_lines,
        "control_file": str(scenario.control_path.relative_to(WORKSPACE)),
        "smoke_control_file": str(scenario.smoke_control_path.relative_to(WORKSPACE)),
    }, audit_rows


def write_control(scenario: Scenario, source_chunks: list[str], smoke: bool) -> None:
    path = scenario.smoke_control_path if smoke else scenario.control_path
    post = scenario.postfile.replace(".post", "_smoke_20210215_20210221.post") if smoke else scenario.postfile
    summary = scenario.summary_file.replace(".sum", "_smoke_20210215_20210221.sum") if smoke else scenario.summary_file
    startend = "   STARTEND 2021 02 15 01 2021 02 21 24\n" if smoke else ""
    title = f"{scenario.scenario_id} {scenario.title}" + (" smoke" if smoke else "")

    houremis_rel = scenario.houremis_path.relative_to(AERMOD_RUN)
    houremis_cards = "\n".join(f"   HOUREMIS {houremis_rel} {chunk}" for chunk in source_chunks)

    text = f"""CO STARTING
   TITLEONE HGB benzene 2021 EDF sensor validation
   TITLETWO {title}
   MODELOPT CONC
   AVERTIME 1
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN
CO FINISHED

SO STARTING
   INCLUDED run1_point_sources_2021.so
{houremis_cards}
   URBANSRC ALL
   SRCGROUP ALL
SO FINISHED

RE STARTING
   INCLUDED receptors_edf_sensors_2021.rou
RE FINISHED

ME STARTING
   SURFFILE ../aermet_run_2021/houston_2021.sfc
   PROFFILE ../aermet_run_2021/houston_2021.pfl
   SURFDATA 722440 2021 KHOU
   UAIRDATA 72240 2021 LCH
   PROFBASE 0.0 METERS
{startend}ME FINISHED

OU STARTING
   POSTFILE 1 ALL PLOT {post}
   SUMMFILE {summary}
OU FINISHED
"""
    path.write_text(text)


def main() -> int:
    members = pd.read_csv(SOURCE_MEMBERS)
    events = pd.read_csv(EVENT_INVENTORY, parse_dates=["start_time", "end_time"])
    for col in ["emis_gps", "ann_value", "stktemp_k", "stkvel_mps"]:
        members[col] = pd.to_numeric(members[col], errors="coerce")
    events["benzene_lb"] = pd.to_numeric(events["benzene_lb"], errors="coerce").fillna(0.0)

    summary_rows = []
    all_audit_rows: list[dict[str, object]] = []
    for scenario in SCENARIOS:
        summary, audit_rows = build_scenario(scenario, members, events)
        summary_rows.append(summary)
        all_audit_rows.extend(audit_rows)

    summary_df = pd.DataFrame(summary_rows)
    audit_df = pd.DataFrame(all_audit_rows)
    summary_df.to_csv(SUMMARY_OUT, index=False)
    audit_df.to_csv(EVENT_ALLOCATION_OUT, index=False)

    print("Built event-augmented HOUREMIS scenarios:")
    print(summary_df.to_string(index=False))
    print(f"\nWrote {SUMMARY_OUT}")
    print(f"Wrote {EVENT_ALLOCATION_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
