from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
EDF_FILE = WORKSPACE / "benzene_edf_2019_2021 copy.csv"
SFC_FILE = WORKSPACE / "aermet_run_2021/houston_2021.sfc"
OUTPUT_DIR = WORKSPACE / "outputs"

HOURLY_OUT = OUTPUT_DIR / "edf_aermod_hourly_match_2021.csv"
INTERVALS_OUT = OUTPUT_DIR / "edf_sampling_intervals_2021.csv"
SUMMARY_OUT = OUTPUT_DIR / "edf_sampling_summary_2021.csv"


@dataclass(frozen=True)
class Interval:
    site_id: str
    interval_id: int
    start_datetime: pd.Timestamp
    end_datetime: pd.Timestamp
    start_aermod_date: str
    start_aermod_hour: int
    end_aermod_date: str
    end_aermod_hour: int
    n_hours: int
    mean_benzene_ppb: float
    min_benzene_ppb: float
    max_benzene_ppb: float
    missing_sensor_hours: int
    missing_met_hours: int


def read_sfc_availability(path: Path) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    with path.open() as f:
        header = next(f, None)
        if header is None:
            raise ValueError(f"Empty SFC file: {path}")

        for line in f:
            parts = line.split()
            if len(parts) < 27:
                continue
            yy, month, day, _jday, hour = map(int, parts[:5])
            year = 2000 + yy if yy < 100 else yy
            aermod_hour = hour
            timestamp = pd.Timestamp(year=year, month=month, day=day, hour=hour - 1)
            status = parts[-2]
            rows.append(
                {
                    "reading_datetime": timestamp,
                    "aermod_date": f"{year:04d}-{month:02d}-{day:02d}",
                    "aermod_hour": aermod_hour,
                    "met_status": status,
                    "met_available": status.upper() != "NAD",
                }
            )

    out = pd.DataFrame(rows)
    if out["reading_datetime"].duplicated().any():
        raise ValueError("Duplicate timestamps found in SFC availability table")
    return out


def read_edf_2021(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"site_id": str}, low_memory=False)
    required = {"site_id", "reading_datetime", "benzene_ppb"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"EDF file missing required columns: {sorted(missing)}")

    df["reading_datetime"] = pd.to_datetime(df["reading_datetime"], errors="coerce")
    df["benzene_ppb_num"] = pd.to_numeric(df["benzene_ppb"], errors="coerce")
    df = df[df["reading_datetime"].dt.year == 2021].copy()
    df = df.sort_values(["site_id", "reading_datetime"]).reset_index(drop=True)
    return df


def add_hourly_match(edf: pd.DataFrame, met: pd.DataFrame) -> pd.DataFrame:
    hourly = edf.merge(met, on="reading_datetime", how="left")
    hourly["sensor_available"] = hourly["benzene_ppb_num"].notna()
    hourly["met_available"] = hourly["met_available"].fillna(False)
    hourly["all_data_available"] = hourly["sensor_available"] & hourly["met_available"]
    hourly["aermod_date"] = hourly["aermod_date"].fillna(hourly["reading_datetime"].dt.strftime("%Y-%m-%d"))
    hourly["aermod_hour"] = hourly["aermod_hour"].fillna(hourly["reading_datetime"].dt.hour + 1).astype(int)
    return hourly


def build_intervals(hourly: pd.DataFrame) -> pd.DataFrame:
    intervals: list[Interval] = []
    interval_counter = 0

    keep_cols = [
        "site_id",
        "reading_datetime",
        "aermod_date",
        "aermod_hour",
        "benzene_ppb_num",
        "sensor_available",
        "met_available",
        "all_data_available",
    ]
    hourly = hourly[keep_cols].sort_values(["site_id", "reading_datetime"]).copy()

    for site_id, site_df in hourly.groupby("site_id", sort=True):
        site_df = site_df.reset_index(drop=True)
        good = site_df["all_data_available"]
        starts = good & (~good.shift(fill_value=False))
        groups = starts.cumsum()

        site_interval_id = 0
        for _, group in site_df[good].groupby(groups[good]):
            if group.empty:
                continue
            site_interval_id += 1
            interval_counter += 1
            start = group.iloc[0]
            end = group.iloc[-1]
            values = group["benzene_ppb_num"]
            intervals.append(
                Interval(
                    site_id=str(site_id),
                    interval_id=site_interval_id,
                    start_datetime=start["reading_datetime"],
                    end_datetime=end["reading_datetime"],
                    start_aermod_date=str(start["aermod_date"]),
                    start_aermod_hour=int(start["aermod_hour"]),
                    end_aermod_date=str(end["aermod_date"]),
                    end_aermod_hour=int(end["aermod_hour"]),
                    n_hours=len(group),
                    mean_benzene_ppb=float(values.mean()),
                    min_benzene_ppb=float(values.min()),
                    max_benzene_ppb=float(values.max()),
                    missing_sensor_hours=0,
                    missing_met_hours=0,
                )
            )

    out = pd.DataFrame([i.__dict__ for i in intervals])
    if not out.empty:
        out.insert(0, "global_interval_id", range(1, len(out) + 1))
    return out


def build_summary(hourly: pd.DataFrame, intervals: pd.DataFrame) -> pd.DataFrame:
    summary = hourly.groupby("site_id").agg(
        first_timestamp=("reading_datetime", "min"),
        last_timestamp=("reading_datetime", "max"),
        total_rows=("reading_datetime", "size"),
        sensor_available_hours=("sensor_available", "sum"),
        met_available_hours=("met_available", "sum"),
        all_data_available_hours=("all_data_available", "sum"),
        mean_benzene_ppb=("benzene_ppb_num", "mean"),
    )
    interval_stats = intervals.groupby("site_id").agg(
        interval_count=("interval_id", "count"),
        longest_interval_hours=("n_hours", "max"),
    ) if not intervals.empty else pd.DataFrame()

    summary = summary.join(interval_stats, how="left")
    summary["interval_count"] = summary["interval_count"].fillna(0).astype(int)
    summary["longest_interval_hours"] = summary["longest_interval_hours"].fillna(0).astype(int)
    summary = summary.reset_index()
    return summary


def main() -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    edf = read_edf_2021(EDF_FILE)
    met = read_sfc_availability(SFC_FILE)
    hourly = add_hourly_match(edf, met)
    intervals = build_intervals(hourly)
    summary = build_summary(hourly, intervals)

    hourly.to_csv(HOURLY_OUT, index=False)
    intervals.to_csv(INTERVALS_OUT, index=False)
    summary.to_csv(SUMMARY_OUT, index=False)

    print(f"EDF 2021 rows: {len(edf):,}")
    print(f"EDF 2021 sites: {edf['site_id'].nunique():,}")
    print(f"SFC hours: {len(met):,}")
    print(f"Met available hours: {int(met['met_available'].sum()):,}")
    print(f"All-data site-hours: {int(hourly['all_data_available'].sum()):,}")
    print(f"Intervals: {len(intervals):,}")
    print(f"Wrote: {HOURLY_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {INTERVALS_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {SUMMARY_OUT.relative_to(WORKSPACE)}")
    print("\nSummary by site:")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
