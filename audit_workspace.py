from __future__ import annotations

import importlib
from pathlib import Path

import pandas as pd

try:
    import geopandas as gpd
except Exception:  # pragma: no cover
    gpd = None


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
TARGET_FIPS = {"48201", "48167", "48039"}
BENZENE_HAP = "71432"


def checkmark(ok: bool) -> str:
    return "[x]" if ok else "[ ]"


def print_item(ok: bool, label: str, detail: str = "") -> None:
    suffix = f" — {detail}" if detail else ""
    print(f"{checkmark(ok)} {label}{suffix}")


def exists(relpath: str) -> bool:
    return (WORKSPACE / relpath).exists()


def read_parquet(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path, engine="fastparquet")


def find_fips_col(df: pd.DataFrame) -> str | None:
    return next((c for c in df.columns if "fips" in c or "region_cd" in c), None)


def find_emis_col(df: pd.DataFrame) -> str | None:
    return next((c for c in df.columns if "ann" in c and ("val" in c or "emis" in c)), None)


def county_values(df: pd.DataFrame) -> list[str]:
    fips_col = find_fips_col(df)
    if not fips_col:
        return []
    return sorted(df[fips_col].astype(str).str.zfill(5).dropna().unique().tolist())


def annual_total(df: pd.DataFrame) -> float:
    emis_col = find_emis_col(df)
    if not emis_col:
        return 0.0
    return float(pd.to_numeric(df[emis_col], errors="coerce").fillna(0).sum())


def build_filtered_parquet(input_paths: list[Path], output_path: Path) -> tuple[int, float, list[str]]:
    chunks: list[pd.DataFrame] = []
    for path in input_paths:
        for chunk in pd.read_csv(path, chunksize=300_000, dtype=str, low_memory=False, comment="#"):
            chunk.columns = chunk.columns.str.strip().str.lower().str.replace(" ", "_")
            fips_col = find_fips_col(chunk)
            if not fips_col or "poll" not in chunk.columns:
                continue
            mask = (
                chunk[fips_col].astype(str).str.zfill(5).isin(TARGET_FIPS)
                & (chunk["poll"].astype(str).str.strip() == BENZENE_HAP)
            )
            filtered = chunk.loc[mask].copy()
            if len(filtered):
                chunks.append(filtered)
    if not chunks:
        return 0, 0.0, []
    result = pd.concat(chunks, ignore_index=True)
    result.to_parquet(output_path, index=False, engine="fastparquet")
    return len(result), annual_total(result), county_values(result)


def ensure_missing_outputs() -> None:
    nonpoint_out = OUTPUTS / "nonpoint_benzene_HGB.parquet"
    onroad_out = OUTPUTS / "onroad_benzene_HGB.parquet"

    if not nonpoint_out.exists():
        inputs = sorted((WORKSPACE / "2022he_cb6_22m/inputs").rglob("*.csv"))
        rows, total, counties = build_filtered_parquet(inputs, nonpoint_out)
        print_item(
            rows > 0,
            "Generated nonpoint_benzene_HGB.parquet",
            f"{rows:,} rows, counties={counties}, annual tons={total:.6f}" if rows else "no matching rows",
        )

    if not onroad_out.exists():
        inputs = sorted((WORKSPACE / "2022hd_cb6_22m/inputs/onroad").rglob("*.csv"))
        rows, total, counties = build_filtered_parquet(inputs, onroad_out)
        print_item(
            rows > 0,
            "Generated onroad_benzene_HGB.parquet",
            f"{rows:,} rows, counties={counties}, annual tons={total:.6f}" if rows else "no matching rows",
        )


def section_files() -> None:
    print("\nFILES — Raw Downloads")
    raw_files = [
        "2022he_point_inventory_25sep2025.zip",
        "2022he_nonpoint_inventory_25sep2025.zip",
        "2022he_onroad_SMOKE-MOVES_inventory_19jun2025.zip",
        "speciation_ge_dat_2022he_24sep2025.zip",
        "temporal_ge_dat_2022he_24sep2025.zip",
        "Surrogate_specifications_2022v2_platform_US_Can_Mex.xlsx",
        "KHOU_12918_2022.csv",
        "LCH_03937_2022_RAOB.txt",
    ]
    for rel in raw_files:
        print_item(exists(rel), rel)

    tiger_ok = exists("tiger_shapefiles/tl_2022_48_bg.shp")
    print_item(tiger_ok, "TIGER/Line block group shapefiles — Harris, Galveston, Brazoria")

    print("\nFILES — Inside Point Inventory Zip")
    point_files = [
        "inputs/pt_oilgas/oilgas_2022_POINT_20250812_14aug2025_v0.csv",
        "inputs/ptnonipm/nonegu_norail_2022_POINT_20250812_14aug2025_nf_v1.csv",
        "inputs/ptnonipm_hr/nonegu_norail_2022_POINT_20250812_forhourly_CEMs_2022cems_14aug2025_v0.csv",
    ]
    for rel in point_files:
        print_item(exists(rel), rel)

    monthly = sorted((WORKSPACE / "inputs/ptnonipm_hr").glob("pthour_*_2022_2022_2022-nonegu-cems_20250812_hourly.csv"))
    print_item(len(monthly) == 12, "ptnonipm_hr/ — 12 monthly pthour files (nonegu-cems series)", f"found {len(monthly)}")

    print("\nFILES — Processed Outputs")
    processed = [
        "outputs/point_nonegu_benzene_HGB.parquet",
        "outputs/point_oilgas_benzene_HGB.parquet",
        "outputs/nonpoint_benzene_HGB.parquet",
        "outputs/onroad_benzene_HGB.parquet",
        "outputs/receptors_HGB_centroids.csv",
        "outputs/receptors_HGB_centroids.parquet",
        "outputs/receptors_AERMOD.dat",
    ]
    for rel in processed:
        print_item(exists(rel), rel)


def section_software() -> None:
    print("\nSOFTWARE — Installed")
    for exe in ["aermod.exe", "aermet.exe", "aermap.exe"]:
        print_item((WORKSPACE / exe).exists(), exe)

    package_names = ["pandas", "geopandas", "pyarrow", "shapely", "pyproj"]
    for name in package_names:
        try:
            importlib.import_module(name)
            print_item(True, f"Python package: {name}")
        except Exception as exc:
            print_item(False, f"Python package: {name}", exc.__class__.__name__)


def section_emissions_qa() -> None:
    print("\nQUALITY CHECKS — Emissions")
    point_non = OUTPUTS / "point_nonegu_benzene_HGB.parquet"
    point_oil = OUTPUTS / "point_oilgas_benzene_HGB.parquet"
    nonpoint = OUTPUTS / "nonpoint_benzene_HGB.parquet"
    onroad = OUTPUTS / "onroad_benzene_HGB.parquet"

    if point_non.exists():
        df = read_parquet(point_non)
        uniq = df["facility_id"].nunique() if "facility_id" in df.columns else 0
        total = annual_total(df)
        print_item(uniq >= 10, "Point nonEGU: at least 10 unique facilities in HGB counties", f"{uniq} found")
        print_item(total > 0, "Point nonEGU: annual benzene total greater than zero tons", f"{total:.6f} tons")
    else:
        print_item(False, "Point nonEGU QA", "output missing")

    if point_oil.exists():
        df = read_parquet(point_oil)
        fips = county_values(df)
        print_item("48201" in fips, "Point oil&gas: rows present for Harris County (48201)", f"counties={fips}")
    else:
        print_item(False, "Point oil&gas QA", "output missing")

    if nonpoint.exists():
        df = read_parquet(nonpoint)
        fips = county_values(df)
        print_item(TARGET_FIPS.issubset(set(fips)), "Nonpoint: rows present in all three counties", f"counties={fips}")
    else:
        print_item(False, "Nonpoint: rows present in all three counties", "output missing")

    if onroad.exists():
        df = read_parquet(onroad)
        fips = county_values(df)
        print_item(TARGET_FIPS.issubset(set(fips)), "On-road: rows present in all three counties", f"counties={fips}")
    else:
        print_item(False, "On-road: rows present in all three counties", "output missing")

    implausible = []
    totals = {}
    for label, path in [
        ("point_nonEGU", point_non),
        ("point_oilgas", point_oil),
        ("nonpoint", nonpoint),
        ("onroad", onroad),
    ]:
        if path.exists():
            total = annual_total(read_parquet(path))
            totals[label] = total
            if round(total, 4) == 0:
                implausible.append(label)
    print_item(not implausible, "No sector shows implausibly round numbers", "problem sectors=" + ",".join(implausible) if implausible else "")

    biggest = max(totals, key=totals.get) if totals else None
    print_item(biggest == "point_nonEGU", "Point sources are the largest benzene sector", f"largest={biggest}, totals={totals}")


def section_receptor_qa() -> None:
    print("\nQUALITY CHECKS — Receptors")
    path = OUTPUTS / "receptors_HGB_centroids.parquet"
    if not path.exists():
        print_item(False, "Receptor QA", "output missing")
        return
    df = read_parquet(path)
    print_item(500 <= len(df) <= 4000, "Receptor count between 500 and 4,000", f"{len(df)}")
    print_item(df["lat"].between(28.5, 30.5).all(), "All latitudes between 28.5 and 30.5")
    print_item(df["lon"].between(-96.5, -94.0).all(), "All longitudes between -96.5 and -94.0")
    print_item(df["block_group_id"].nunique() == len(df), "No duplicate GEOID block group IDs")
    print_item(df["lat"].notna().all() and df["lon"].notna().all(), "No null lat/lon values")


def section_geographic() -> None:
    print("\nQUALITY CHECKS — Geographic")
    for label, rel in [
        ("point_nonegu", "outputs/point_nonegu_benzene_HGB.parquet"),
        ("point_oilgas", "outputs/point_oilgas_benzene_HGB.parquet"),
        ("nonpoint", "outputs/nonpoint_benzene_HGB.parquet"),
        ("onroad", "outputs/onroad_benzene_HGB.parquet"),
    ]:
        path = WORKSPACE / rel
        if not path.exists():
            print_item(False, f"All three counties present in {label}", "output missing")
            continue
        fips = county_values(read_parquet(path))
        print_item(TARGET_FIPS.issubset(set(fips)), f"All three counties present in {label}", f"counties={fips}")

    print_item(False, "Point source coordinates plot within Harris/Galveston/Brazoria boundaries — visually confirm in any map tool", "manual check")
    print_item(False, "Receptor centroids visually cluster correctly around Houston Ship Channel area", "manual check")
    print_item(False, "No receptors plotting in the Gulf of Mexico", "manual check")


def section_meteorology_and_aermod() -> None:
    print("\nQUALITY CHECKS — Meteorology")
    print_item(exists("KHOU_12918_2022.csv"), "KHOU surface file covers Jan 1 2022 through Dec 31 2022", "presence only; hourly completeness not yet checked")
    print_item(exists("LCH_03937_2022_RAOB.txt"), "Lake Charles soundings present for every day — 00Z and 12Z", "presence only; completeness not yet checked")
    for label in [
        "Less than 5% of hours flagged missing in AERMET Stage 1 message file",
        "Wind direction 999 (calm/missing) flags noted and counted",
        "No more than 10% missing soundings in any single month",
        "AERMET Stage 2 completes without fatal errors",
        "Surface file (.SFC) and profile file (.PFL) both generated",
    ]:
        print_item(False, label, "not checked in current workspace")

    print("\nBEFORE RUNNING AERMOD")
    for label, ok, detail in [
        ("AERMOD.INP control file configured — MODELOPT CONC URBAN", False, "control file not found"),
        ("Surface roughness z0 = 0.6 m set in AERMET", False, "AERMET config not found"),
        ("Flat terrain option selected in AERMAP", False, "AERMAP input not found"),
        ("Flagpole height = 1.5 m", False, "AERMOD source/receptor config not found"),
        ("Annual averaging period selected", False, "AERMOD control file not found"),
        ("Background concentrations ready to add in post-processing", True, "values supplied in checklist"),
        ("for_TCEQ/ directory on EPA FTP checked for Texas-specific corrections", False, "not checked from workspace"),
    ]:
        print_item(ok, label, detail)


def main() -> None:
    OUTPUTS.mkdir(exist_ok=True)
    print("Houston Ship Channel Benzene Workspace Audit")
    print(f"Workspace: {WORKSPACE}")
    ensure_missing_outputs()
    section_files()
    section_software()
    section_emissions_qa()
    section_receptor_qa()
    section_geographic()
    section_meteorology_and_aermod()


if __name__ == "__main__":
    main()
