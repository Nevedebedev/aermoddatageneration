from __future__ import annotations

import re
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUT_DIR = WORKSPACE / "cems_2021"

POINT_READY_FILES = [
    WORKSPACE / "outputs" / "point_nonegu_benzene_HGB_2021_AERMOD_point_ready.csv",
    WORKSPACE / "outputs" / "point_oilgas_benzene_HGB_2021_AERMOD_point_ready.csv",
]

CAMPD_MATS_TX = OUTPUT_DIR / "mats-hourly-2021-tx.csv"
TOP10_OUT = WORKSPACE / "top10_2021_benzene_emitters_for_cems.csv"
MATCH_OUT = OUTPUT_DIR / "cems_facility_match_report_2021.csv"
PROFILE_DIR = OUTPUT_DIR / "hourly_profiles"


def require_file(path: Path) -> None:
    if not path.exists() or path.stat().st_size == 0:
        raise SystemExit(f"Required file missing or empty: {path}")


def find_column(columns: list[str], tokens: list[str]) -> str:
    lowered = {c: re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_") for c in columns}
    for col, norm in lowered.items():
        if all(token in norm for token in tokens):
            return col
    raise SystemExit(f"Could not find column containing tokens {tokens}; columns={columns}")


def load_point_ready() -> pd.DataFrame:
    frames = []
    for path in POINT_READY_FILES:
        require_file(path)
        df = pd.read_csv(path, dtype=str, low_memory=False)
        cols = df.columns.tolist()
        facility_id = find_column(cols, ["facility", "id"])
        facility_name = find_column(cols, ["facility", "name"])
        annual = find_column(cols, ["ann"])
        srcid = find_column(cols, ["srcid"])
        df = df.rename(
            columns={
                facility_id: "facility_id",
                facility_name: "facility_name",
                annual: "ann_value",
                srcid: "aermod_srcid",
            }
        )
        df["ann_value_num"] = pd.to_numeric(df["ann_value"], errors="coerce")
        if df["ann_value_num"].isna().any():
            bad = int(df["ann_value_num"].isna().sum())
            raise SystemExit(f"{path} has {bad} nonnumeric annual emission values")
        df["source_table"] = path.name
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def write_top10(point_df: pd.DataFrame) -> pd.DataFrame:
    top10 = (
        point_df.groupby(["facility_id", "facility_name"], dropna=False)
        .agg(
            annual_benzene_tons=("ann_value_num", "sum"),
            source_count=("aermod_srcid", "nunique"),
            source_tables=("source_table", lambda s: ";".join(sorted(set(s)))),
        )
        .reset_index()
        .sort_values("annual_benzene_tons", ascending=False)
        .head(10)
    )
    top10.to_csv(TOP10_OUT, index=False)
    return top10


def best_name_matches(top10: pd.DataFrame, cems_facilities: pd.DataFrame) -> pd.DataFrame:
    rows = []
    cems_names = cems_facilities["cems_facility_name"].tolist()
    for _, top in top10.iterrows():
        scored = []
        for name in cems_names:
            score = SequenceMatcher(None, str(top["facility_name"]).upper(), str(name).upper()).ratio()
            scored.append((score, name))
        for rank, (score, name) in enumerate(sorted(scored, reverse=True)[:5], start=1):
            match = cems_facilities[cems_facilities["cems_facility_name"].eq(name)].iloc[0]
            rows.append(
                {
                    "facility_id": top["facility_id"],
                    "facility_name": top["facility_name"],
                    "annual_benzene_tons": top["annual_benzene_tons"],
                    "candidate_rank": rank,
                    "cems_facility_id": match["cems_facility_id"],
                    "cems_facility_name": match["cems_facility_name"],
                    "name_similarity": score,
                    "accepted_match": bool(score >= 0.85),
                }
            )
    report = pd.DataFrame(rows)
    report.to_csv(MATCH_OUT, index=False)
    return report


def load_campd_facilities() -> pd.DataFrame:
    require_file(CAMPD_MATS_TX)
    sample = pd.read_csv(CAMPD_MATS_TX, nrows=5, dtype=str)
    cols = sample.columns.tolist()
    facility_id = find_column(cols, ["facility", "id"])
    facility_name = find_column(cols, ["facility", "name"])
    all_fac = pd.read_csv(CAMPD_MATS_TX, usecols=[facility_id, facility_name], dtype=str)
    return (
        all_fac.rename(columns={facility_id: "cems_facility_id", facility_name: "cems_facility_name"})
        .drop_duplicates()
        .sort_values("cems_facility_name")
        .reset_index(drop=True)
    )


def main() -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    PROFILE_DIR.mkdir(exist_ok=True)

    point_df = load_point_ready()
    top10 = write_top10(point_df)
    cems_facilities = load_campd_facilities()
    match_report = best_name_matches(top10, cems_facilities)

    accepted = match_report[match_report["accepted_match"]].copy()
    if accepted.empty:
        print("No defensible CEMS facility matches found for the top 10 benzene emitters.")
        print(f"Wrote top-10 inventory ranking: {TOP10_OUT}")
        print(f"Wrote CEMS candidate match report: {MATCH_OUT}")
        print("No HOUREMIS files were written.")
        return

    raise SystemExit(
        "Accepted facility matches were found, but source-level HOUREMIS integration needs an explicit "
        "NEI-to-CEMS unit crosswalk before writing AERMOD hourly emission files."
    )


if __name__ == "__main__":
    main()
