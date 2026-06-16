from __future__ import annotations

from pathlib import Path

import pandas as pd
from pyproj import Transformer


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"

HOURLY_IN = OUTPUTS / "edf_aermod_hourly_match_2021.csv"
INTERVALS_IN = OUTPUTS / "edf_sampling_intervals_2021.csv"
SUMMARY_IN = OUTPUTS / "edf_sampling_summary_2021.csv"

COORDS_OUT = OUTPUTS / "sensor_coordinates_provided_2021.csv"
CROSSWALK_OUT = OUTPUTS / "edf_sensor_site_crosswalk_2021.csv"
HOURLY_OUT = OUTPUTS / "edf_aermod_hourly_match_2021_with_coords.csv"
INTERVALS_OUT = OUTPUTS / "edf_sampling_intervals_2021_with_coords.csv"
SUMMARY_OUT = OUTPUTS / "edf_sampling_summary_2021_with_coords.csv"
UNMATCHED_EDF_OUT = OUTPUTS / "edf_sites_without_provided_coordinates_2021.csv"
UNMATCHED_COORDS_OUT = OUTPUTS / "provided_sensor_coordinates_not_in_edf_2021.csv"


PROVIDED_SITES = [
    {
        "site_name": "Houston East",
        "cams_id": "C1",
        "longitude": -95.22058,
        "latitude": 29.768,
        "status": "R",
        "edf_site_id": "482011034",
        "coordinate_confidence": "provided_not_in_edf",
        "mapping_note": "User-provided: Houston East C1 AQS 482011034, 1262 1/2 Mae Drive; VOC canister activated March 1, 2024, not present in EDF file.",
    },
    {
        "site_name": "Houston Aldine",
        "cams_id": "C8",
        "longitude": -95.326,
        "latitude": 29.901,
        "status": "R",
        "edf_site_id": "482010024",
        "coordinate_confidence": "provided_not_in_edf",
        "mapping_note": "User-provided: Houston Aldine C8/0008 AQS 482010024, 4510 1/2 Aldine Mail Road; not present in EDF file.",
    },
    {
        "site_name": "Houston Bayland Park",
        "cams_id": "C53",
        "longitude": -95.499,
        "latitude": 29.696,
        "status": "R",
        "edf_site_id": "482010055",
        "coordinate_confidence": "provided_not_in_edf",
        "mapping_note": "User-provided: Houston Bayland Park C53 AQS 482010055, 6400 Bissonnet Street; VOC canister deactivated February 2024; not present in EDF file.",
    },
    {
        "site_name": "Channelview",
        "cams_id": "C15",
        "longitude": -95.126,
        "latitude": 29.802,
        "status": "R",
        "edf_site_id": "482010026",
        "coordinate_confidence": "provided_matched",
        "mapping_note": "Matched by CAMS C15/AQS 482010026.",
    },
    {
        "site_name": "Clinton",
        "cams_id": "C403/C304",
        "longitude": -95.257,
        "latitude": 29.734,
        "status": "R",
        "edf_site_id": "482011035",
        "coordinate_confidence": "provided_matched",
        "mapping_note": "Matched by CAMS C403/C304/AQS 482011035.",
    },
    {
        "site_name": "Deer Park 2",
        "cams_id": "C35",
        "longitude": -95.128,
        "latitude": 29.670,
        "status": "R",
        "edf_site_id": "482011039",
        "coordinate_confidence": "provided_matched",
        "mapping_note": "Matched by CAMS C35/AQS 482011039.",
    },
    {
        "site_name": "Galena Park",
        "cams_id": "A167",
        "longitude": -95.238,
        "latitude": 29.734,
        "status": "NR",
        "edf_site_id": "482010057",
        "coordinate_confidence": "provided_matched",
        "mapping_note": "Matched by CAMS/AIRS A167/AQS 482010057.",
    },
    {
        "site_name": "Houston Milby Park",
        "cams_id": "A169",
        "longitude": -95.261,
        "latitude": 29.706,
        "status": "NR",
        "edf_site_id": "482010069",
        "coordinate_confidence": "provided_matched",
        "mapping_note": "Matched by CAMS/AIRS A169/AQS 482010069.",
    },
    {
        "site_name": "Cesar Chavez",
        "cams_id": "C1020/175",
        "longitude": -95.253,
        "latitude": 29.684,
        "status": "NR",
        "edf_site_id": "482016000",
        "coordinate_confidence": "provided_matched",
        "mapping_note": "Matched by CAMS C1020/175/AQS 482016000.",
    },
    {
        "site_name": "Manchester",
        "cams_id": "C1029",
        "longitude": -95.260,
        "latitude": 29.719,
        "status": "NR",
        "edf_site_id": "482010307",
        "coordinate_confidence": "provided_not_in_edf",
        "mapping_note": "User-provided: Manchester East Avenue N C1029 AQS 482010307, 9415 East Avenue N; not present in EDF file.",
    },
    {
        "site_name": "Park Place",
        "cams_id": "C416",
        "longitude": -95.295,
        "latitude": 29.686,
        "status": "R",
        "edf_site_id": "482010416",
        "coordinate_confidence": "provided_not_in_edf",
        "mapping_note": "User-provided: Park Place C416 AQS 482010416, likely near 8600 Park Place Blvd; not present in EDF file.",
    },
    {
        "site_name": "Houston Westhollow",
        "cams_id": "C410",
        "longitude": -95.636,
        "latitude": 29.723,
        "status": "R",
        "edf_site_id": "482010066",
        "coordinate_confidence": "provided_not_in_edf",
        "mapping_note": "User-provided: Houston Westhollow C410 AQS 482010066, 3333 1/2 Hwy 6 South; not present in EDF file.",
    },
]

SUPPLEMENTAL_EDF_SITES = [
    {
        "site_name": "Channelview Drive Water Tower",
        "cams_id": "C1036",
        "longitude": -95.105,
        "latitude": 29.776,
        "status": "",
        "edf_site_id": "482010036",
        "coordinate_confidence": "user_supplied_likely",
        "mapping_note": "User-supplied likely match: Channelview Drive Water Tower C1036, 15913 Channelview Drive.",
    },
    {
        "site_name": "Wallisville Road",
        "cams_id": "C617",
        "longitude": -94.990,
        "latitude": 29.821,
        "status": "",
        "edf_site_id": "482010617",
        "coordinate_confidence": "user_supplied_likely",
        "mapping_note": "User-supplied likely match: Wallisville Road C617, 4727 Wallisville Road, Baytown.",
    },
    {
        "site_name": "HRM-3 Haden Road",
        "cams_id": "C603/A114",
        "longitude": -95.181,
        "latitude": 29.765,
        "status": "",
        "edf_site_id": "482010803",
        "coordinate_confidence": "user_supplied_likely",
        "mapping_note": "User-supplied likely match: HRM-3 Haden Road C603/A114, 1504 1/2 Haden Road.",
    },
    {
        "site_name": "HRM-7 W Baytown",
        "cams_id": "C607",
        "longitude": -95.018,
        "latitude": 29.769,
        "status": "",
        "edf_site_id": "482010807",
        "coordinate_confidence": "user_supplied_likely",
        "mapping_note": "User-supplied likely match: HRM-7 W Baytown C607, 4621-4639 W Baker Rd.",
    },
    {
        "site_name": "Lynchburg Ferry",
        "cams_id": "C1015",
        "longitude": -95.078,
        "latitude": 29.764,
        "status": "",
        "edf_site_id": "482011015",
        "coordinate_confidence": "user_supplied_likely",
        "mapping_note": "User-supplied likely match: Lynchburg Ferry C1015, Baytown area.",
    },
    {
        "site_name": "Unknown EDF Site 482011614",
        "cams_id": "",
        "longitude": pd.NA,
        "latitude": pd.NA,
        "status": "",
        "edf_site_id": "482011614",
        "coordinate_confidence": "unresolved",
        "mapping_note": "User noted this is possibly a newer site not in 2022 SIP; coordinates not supplied.",
    },
]


def load_sites_present() -> set[str]:
    hourly = pd.read_csv(HOURLY_IN, usecols=["site_id"], dtype={"site_id": str})
    return set(hourly["site_id"].astype(str).unique())


def build_coordinate_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    edf_sites = load_sites_present()
    coords = pd.DataFrame(PROVIDED_SITES + SUPPLEMENTAL_EDF_SITES)
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:26915", always_xy=True)
    coords["longitude"] = pd.to_numeric(coords["longitude"], errors="coerce")
    coords["latitude"] = pd.to_numeric(coords["latitude"], errors="coerce")
    utm_e, utm_n = transformer.transform(coords["longitude"].to_numpy(), coords["latitude"].to_numpy())
    coords["utm_e_m"] = utm_e
    coords["utm_n_m"] = utm_n
    coords["edf_site_id"] = coords["edf_site_id"].astype(str)
    coords.loc[coords["edf_site_id"].isin({"", "nan", "None"}), "edf_site_id"] = pd.NA
    coords["in_edf_2021"] = coords["edf_site_id"].isin(edf_sites)

    crosswalk = coords.rename(columns={"edf_site_id": "site_id"}).copy()
    crosswalk["site_id"] = crosswalk["site_id"].astype("string")
    return coords, crosswalk


def attach_coords(path_in: Path, path_out: Path, crosswalk: pd.DataFrame) -> pd.DataFrame:
    df = pd.read_csv(path_in, dtype={"site_id": str}, low_memory=False)
    matched = crosswalk[crosswalk["in_edf_2021"]].copy()
    keep_cols = [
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
    out = df.merge(matched[keep_cols], on="site_id", how="left")
    out["has_provided_coordinates"] = out["longitude"].notna() & out["latitude"].notna()
    out.to_csv(path_out, index=False)
    return out


def write_unmatched_tables(crosswalk: pd.DataFrame, summary_with_coords: pd.DataFrame) -> None:
    edf_unmatched = summary_with_coords[~summary_with_coords["has_provided_coordinates"]].copy()
    edf_unmatched.to_csv(UNMATCHED_EDF_OUT, index=False)

    provided_unmatched = crosswalk[~crosswalk["in_edf_2021"]].copy()
    provided_unmatched.to_csv(UNMATCHED_COORDS_OUT, index=False)


def main() -> None:
    OUTPUTS.mkdir(exist_ok=True)
    coords, crosswalk = build_coordinate_tables()
    coords.to_csv(COORDS_OUT, index=False)
    crosswalk.to_csv(CROSSWALK_OUT, index=False)

    hourly = attach_coords(HOURLY_IN, HOURLY_OUT, crosswalk)
    intervals = attach_coords(INTERVALS_IN, INTERVALS_OUT, crosswalk)
    summary = attach_coords(SUMMARY_IN, SUMMARY_OUT, crosswalk)
    write_unmatched_tables(crosswalk, summary)

    print(f"Coordinate/crosswalk rows: {len(coords)}")
    print(f"Coordinate/crosswalk rows matched to EDF site_id: {int(coords['in_edf_2021'].sum())}")
    print(f"EDF sites with provided coordinates: {summary['has_provided_coordinates'].sum()} of {len(summary)}")
    print(f"Hourly rows with coordinates: {hourly['has_provided_coordinates'].sum()} of {len(hourly)}")
    print(f"Interval rows with coordinates: {intervals['has_provided_coordinates'].sum()} of {len(intervals)}")
    print(f"Wrote: {COORDS_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {CROSSWALK_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {HOURLY_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {INTERVALS_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {SUMMARY_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {UNMATCHED_EDF_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {UNMATCHED_COORDS_OUT.relative_to(WORKSPACE)}")

    print("\nMatched coordinate summary:")
    cols = ["site_id", "site_name", "cams_id", "longitude", "latitude", "utm_e_m", "utm_n_m", "status", "coordinate_confidence", "all_data_available_hours"]
    print(summary.loc[summary["has_provided_coordinates"], cols].to_string(index=False))

    print("\nEDF sites without provided coordinates:")
    print(summary.loc[~summary["has_provided_coordinates"], ["site_id", "all_data_available_hours"]].to_string(index=False))

    print("\nProvided sites not present in EDF:")
    print(crosswalk.loc[~crosswalk["in_edf_2021"], ["site_name", "cams_id", "site_id", "longitude", "latitude", "utm_e_m", "utm_n_m"]].to_string(index=False))


if __name__ == "__main__":
    main()
