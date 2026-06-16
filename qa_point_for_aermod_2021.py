from __future__ import annotations

from pathlib import Path

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
SEC_PER_YEAR = 365 * 24 * 60 * 60


def load(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path, engine="fastparquet").copy()


def to_num(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df.columns:
        return pd.Series([pd.NA] * len(df), index=df.index, dtype="Float64")
    return pd.to_numeric(df[col], errors="coerce")


def clean_id_part(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.replace(r"[^A-Za-z0-9]+", "", regex=True)


def source_id(df: pd.DataFrame) -> pd.Series:
    source = clean_id_part(df.get("source_file", pd.Series(["src"] * len(df), index=df.index))).str[-10:]
    return (
        source + "_"
        + clean_id_part(df["facility_id"]) + "_"
        + clean_id_part(df["unit_id"]) + "_"
        + clean_id_part(df["rel_point_id"]) + "_"
        + clean_id_part(df["process_id"])
    )


def summarize(label: str, df: pd.DataFrame) -> None:
    print(f"\n{label}")
    print(f"  rows: {len(df):,}")
    print(f"  annual tons: {to_num(df, 'ann_value').fillna(0).sum():.6f}")


def classify_for_point(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = df.copy()
    df["ann_tpy"] = to_num(df, "ann_value")
    df["emis_gps"] = df["ann_tpy"] * 907184.74 / SEC_PER_YEAR

    numeric_cols = [
        "stkhgt",
        "stkdiam",
        "stktemp",
        "stkvel",
        "longitude",
        "latitude",
        "fug_height",
        "fug_width_xdim",
        "fug_length_ydim",
        "fug_angle",
    ]
    for col in numeric_cols:
        df[f"{col}_num"] = to_num(df, col)

    df["aermod_srcid"] = source_id(df)

    stack_ready = (
        df["stkhgt_num"].gt(0)
        & df["stkdiam_num"].gt(0)
        & df["stktemp_num"].gt(0)
        & df["stkvel_num"].gt(0)
        & df["longitude_num"].notna()
        & df["latitude_num"].notna()
        & df["ann_tpy"].notna()
    )

    ready = df.loc[stack_ready].copy()
    pending = df.loc[~stack_ready].copy()
    return ready, pending


def available_cols(df: pd.DataFrame, cols: list[str]) -> list[str]:
    return [col for col in cols if col in df.columns]


def write_outputs(stem: str, ready: pd.DataFrame, pending: pd.DataFrame) -> None:
    ready_cols = [
        "aermod_srcid",
        "source_file",
        "source_member",
        "facility_id",
        "facility_name",
        "region_cd",
        "erptype",
        "unit_id",
        "rel_point_id",
        "process_id",
        "scc",
        "poll",
        "longitude",
        "latitude",
        "stkhgt",
        "stkdiam",
        "stktemp",
        "stkvel",
        "ann_value",
        "emis_gps",
    ]
    pending_cols = ready_cols + ["fug_height", "fug_width_xdim", "fug_length_ydim", "fug_angle"]

    ready_path = OUTPUTS / f"{stem}_AERMOD_point_ready.csv"
    pending_path = OUTPUTS / f"{stem}_AERMOD_fugitive_pending.csv"

    ready[available_cols(ready, ready_cols)].to_csv(ready_path, index=False)
    pending[available_cols(pending, pending_cols)].to_csv(pending_path, index=False)

    print(f"  wrote {ready_path.relative_to(WORKSPACE)}")
    print(f"  wrote {pending_path.relative_to(WORKSPACE)}")


def qa_file(path: Path, stem: str) -> None:
    df = load(path)
    print(f"\n=== QA for {path.name} ===")
    summarize("Input", df)

    ready, pending = classify_for_point(df)
    summarize("POINT-ready", ready)
    summarize("Pending fugitive/non-stack handling", pending)

    print(f"  point-ready erptype counts: {ready['erptype'].astype(str).value_counts().to_dict()}")
    print(f"  pending erptype counts: {pending['erptype'].astype(str).value_counts().to_dict()}")

    if len(ready) != ready["aermod_srcid"].nunique():
        dupes = ready.loc[ready["aermod_srcid"].duplicated(keep=False), ["aermod_srcid", "source_file"]]
        raise ValueError(f"{path.name}: duplicate source IDs in point-ready set:\n{dupes.head(20)}")

    bad = ready[ready["emis_gps"].isna() | (ready["emis_gps"] < 0)]
    if len(bad):
        raise ValueError(f"{path.name}: invalid g/s conversion rows found")

    write_outputs(stem, ready, pending)


def main() -> None:
    qa_file(OUTPUTS / "point_nonegu_benzene_HGB_2021.parquet", "point_nonegu_benzene_HGB_2021")
    qa_file(OUTPUTS / "point_oilgas_benzene_HGB_2021.parquet", "point_oilgas_benzene_HGB_2021")


if __name__ == "__main__":
    main()
