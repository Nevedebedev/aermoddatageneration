#!/usr/bin/env python3
"""Resolve top-20 NEI facilities to TCEQ RN IDs using FRS RN coordinates.

Inputs are the prior EIS-to-FRS candidate list and the Run 1 source-member
table. The script queries EPA FRS by each candidate TCEQ RN, extracts RN-level
program coordinates when available, and selects the candidate nearest to the
NEI emission-weighted centroid.
"""

from __future__ import annotations

import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
TOP20_PATH = OUT / "run1_top20_benzene_facilities_2021.csv"
MEMBERS_PATH = OUT / "run1_top20_facility_srcgroup_members_2021.csv"
CANDIDATES_PATH = OUT / "frs_top20_rn_candidates.csv"
RAW_OUT = OUT / "frs_rn_coordinate_raw.json"
CANDIDATE_COORDS_OUT = OUT / "frs_rn_coordinate_candidates.csv"
FINAL_OUT = OUT / "steers_rn_crosswalk_final.csv"
FACILITY_CROSSWALK_OUT = ROOT / "facility_crosswalk.csv"

FRS_ENDPOINT = "https://ofmpub.epa.gov/frs_public2/frs_rest_services.get_facilities"

CONFIRMED_RNS = {
    "FAC002": ("RN100633650", "confirmed_user_manual_lyondellbasell"),
    "FAC016": ("RN100237452", "confirmed_user_frs_coordinate_match"),
    "FAC019": ("RN100218130", "confirmed_single_match"),
}


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def walk_dicts(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_dicts(child)


def first_text(record: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = record.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def fetch_rn(rn: str) -> dict[str, Any]:
    params = {
        "pgm_sys_acrnm": "TX-TCEQ ACR",
        "pgm_sys_id": rn,
        "program_output": "YES",
        "coordinates_output": "YES",
        "output": "JSON",
    }
    url = FRS_ENDPOINT + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "emissionsdata-steers-crosswalk/1.0"})
    with urllib.request.urlopen(req, timeout=60) as response:
        body = response.read()
        status = getattr(response, "status", None)
    if status and status != 200:
        raise RuntimeError(f"FRS API returned HTTP {status} for {rn}: {url}")
    data = json.loads(body.decode("utf-8"))
    data["_request_url"] = url
    data["_http_status"] = status
    return data


def extract_facility_names(raw: dict[str, Any]) -> tuple[str, str, str, str, str, str]:
    registry_ids = []
    names = []
    addresses = []
    cities = []
    counties = []
    states = []
    for record in walk_dicts(raw):
        registry_id = first_text(record, "RegistryId", "RegistryID", "registryId")
        facility_name = first_text(record, "FacilityName", "FacilitySiteName", "Name")
        address = first_text(record, "LocationAddress", "Address", "StreetAddress")
        city = first_text(record, "CityName", "City")
        county = first_text(record, "CountyName", "County")
        state = first_text(record, "StateCode", "State")
        if registry_id and registry_id not in registry_ids:
            registry_ids.append(registry_id)
        if facility_name and facility_name not in names:
            names.append(facility_name)
        if address and address not in addresses:
            addresses.append(address)
        if city and city not in cities:
            cities.append(city)
        if county and county not in counties:
            counties.append(county)
        if state and state not in states:
            states.append(state)
    return (
        "; ".join(registry_ids[:5]),
        "; ".join(names[:5]),
        "; ".join(addresses[:5]),
        "; ".join(cities[:5]),
        "; ".join(counties[:5]),
        "; ".join(states[:5]),
    )


def extract_rn_coordinate(raw: dict[str, Any], rn: str) -> tuple[float | None, float | None, str]:
    """Return best coordinate for an RN and the field/source basis."""
    rn_upper = rn.upper()
    rn_program_matches: list[tuple[float, float, str]] = []
    tceq_program_matches: list[tuple[float, float, str]] = []
    any_program_matches: list[tuple[float, float, str]] = []
    facility_matches: list[tuple[float, float, str]] = []

    for record in walk_dicts(raw):
        lat = None
        lon = None
        lat_key = ""
        lon_key = ""
        for key in ("Latitude83", "Latitude", "Lat", "FacilityLatitude", "BestPickLatitude"):
            lat = to_float(record.get(key))
            if lat is not None:
                lat_key = key
                break
        for key in ("Longitude83", "Longitude", "Lon", "FacilityLongitude", "BestPickLongitude"):
            lon = to_float(record.get(key))
            if lon is not None:
                lon_key = key
                break
        if lat is None or lon is None:
            continue
        if not (25 <= lat <= 34 and -107 <= lon <= -93):
            continue

        pgm_id = first_text(record, "ProgramSystemId", "ProgramSystemID", "PgmSysId", "ProgramId").upper()
        pgm_acr = first_text(record, "ProgramSystemAcronym", "ProgramSystemAcrnm", "PgmSysAcrnm").upper()
        basis = f"{lat_key}/{lon_key}"

        if pgm_id == rn_upper and "TCEQ" in pgm_acr:
            rn_program_matches.append((lat, lon, f"tx_tceq_acr_program_coordinate:{basis}"))
        elif pgm_id == rn_upper:
            any_program_matches.append((lat, lon, f"rn_program_coordinate:{basis}"))
        elif "TCEQ" in pgm_acr:
            tceq_program_matches.append((lat, lon, f"other_tceq_program_coordinate:{pgm_id}:{basis}"))
        else:
            facility_matches.append((lat, lon, f"frs_facility_coordinate:{basis}"))

    for matches in (rn_program_matches, any_program_matches, tceq_program_matches, facility_matches):
        if matches:
            lat, lon, basis = matches[0]
            return lat, lon, basis
    return None, None, "no_coordinate_found"


def weighted_centroids(members: pd.DataFrame, top20: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for srcgroup, group in members.groupby("srcgroup"):
        lat = pd.to_numeric(group["latitude"], errors="coerce")
        lon = pd.to_numeric(group["longitude"], errors="coerce")
        weight = pd.to_numeric(group["ann_value"], errors="coerce").fillna(0)
        valid = lat.notna() & lon.notna()
        if valid.sum() == 0:
            continue
        if weight[valid].sum() > 0:
            centroid_lat = float((lat[valid] * weight[valid]).sum() / weight[valid].sum())
            centroid_lon = float((lon[valid] * weight[valid]).sum() / weight[valid].sum())
        else:
            centroid_lat = float(lat[valid].mean())
            centroid_lon = float(lon[valid].mean())
        rows.append(
            {
                "srcgroup": srcgroup,
                "nei_weighted_latitude": centroid_lat,
                "nei_weighted_longitude": centroid_lon,
                "source_count_with_coordinates": int(valid.sum()),
            }
        )
    centroids = pd.DataFrame(rows)
    return top20.merge(centroids, on="srcgroup", how="left")


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Equirectangular distance, accurate enough for same-region RN screening."""
    r = 6371008.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    x = dlambda * math.cos((phi1 + phi2) / 2)
    return math.sqrt(x * x + dphi * dphi) * r


def main() -> int:
    OUT.mkdir(exist_ok=True)
    top20 = pd.read_csv(TOP20_PATH, dtype={"srcgroup": str, "facility_id": str})
    members = pd.read_csv(MEMBERS_PATH, dtype={"srcgroup": str, "facility_id": str})
    candidates = pd.read_csv(CANDIDATES_PATH, dtype=str)
    centroids = weighted_centroids(members, top20)

    unique_rns = sorted(candidates["rn"].dropna().unique())
    raw_by_rn: dict[str, Any] = {}
    coord_rows = []

    print(f"Querying EPA FRS for {len(unique_rns)} candidate TCEQ RN numbers...")
    for i, rn in enumerate(unique_rns, start=1):
        raw = fetch_rn(rn)
        raw_by_rn[rn] = raw
        lat, lon, basis = extract_rn_coordinate(raw, rn)
        registry_ids, frs_names, addresses, cities, counties, states = extract_facility_names(raw)
        cand_meta = candidates[candidates["rn"] == rn].iloc[0]
        coord_rows.append(
            {
                "rn": rn,
                "rn_name": cand_meta.get("rn_name", ""),
                "rn_latitude": lat,
                "rn_longitude": lon,
                "coordinate_basis": basis,
                "registry_ids": registry_ids,
                "frs_facility_names": frs_names,
                "frs_addresses": addresses,
                "frs_cities": cities,
                "frs_counties": counties,
                "frs_states": states,
                "http_status": raw.get("_http_status"),
                "request_url": raw.get("_request_url"),
            }
        )
        print(f"  {i:02d}/{len(unique_rns)} {rn}: {basis}")
        time.sleep(0.1)

    RAW_OUT.write_text(json.dumps(raw_by_rn, indent=2, sort_keys=True), encoding="utf-8")
    coords = pd.DataFrame(coord_rows)
    coords.to_csv(CANDIDATE_COORDS_OUT, index=False)

    expanded = candidates.merge(coords, on=["rn", "rn_name"], how="left")
    final_rows = []
    for _, facility in centroids.sort_values("rank").iterrows():
        srcgroup = facility["srcgroup"]
        facility_candidates = expanded[expanded["srcgroup"] == srcgroup].copy()
        nei_lat = to_float(facility.get("nei_weighted_latitude"))
        nei_lon = to_float(facility.get("nei_weighted_longitude"))

        if not facility_candidates.empty and nei_lat is not None and nei_lon is not None:
            facility_candidates["distance_m"] = facility_candidates.apply(
                lambda row: distance_m(nei_lat, nei_lon, row["rn_latitude"], row["rn_longitude"])
                if to_float(row.get("rn_latitude")) is not None and to_float(row.get("rn_longitude")) is not None
                else math.nan,
                axis=1,
            )
        else:
            facility_candidates["distance_m"] = math.nan

        selected = None
        status = ""
        basis = ""
        notes = ""
        if srcgroup in CONFIRMED_RNS:
            selected_rn, status = CONFIRMED_RNS[srcgroup]
            selected_rows = facility_candidates[facility_candidates["rn"] == selected_rn]
            if selected_rows.empty:
                notes = "confirmed RN was not present in FRS EIS candidate list"
            else:
                selected = selected_rows.iloc[0]
                basis = selected.get("coordinate_basis", "")
        elif facility_candidates.empty:
            status = "excluded_no_tceq_rn"
            notes = "no TCEQ RN returned by FRS EIS query"
        else:
            ranked = facility_candidates.dropna(subset=["distance_m"]).sort_values("distance_m")
            if ranked.empty:
                status = "unresolved_no_rn_coordinate"
                notes = "candidate RNs exist, but no usable FRS coordinates were returned"
            else:
                selected = ranked.iloc[0]
                status = "resolved_by_nearest_rn_coordinate"
                basis = selected.get("coordinate_basis", "")

        if selected is None and not facility_candidates.empty:
            selected = facility_candidates.iloc[0]

        final_rows.append(
            {
                "srcgroup": srcgroup,
                "rank": int(facility["rank"]),
                "nei_facility_id": facility["facility_id"],
                "nei_facility_name": facility["facility_name"],
                "annual_tpy": facility["annual_tpy"],
                "nei_weighted_latitude": nei_lat,
                "nei_weighted_longitude": nei_lon,
                "candidate_count": int(len(facility_candidates)),
                "candidate_rns": "; ".join(facility_candidates["rn"].dropna().unique()),
                "match_status": status,
                "selected_rn": "" if selected is None or pd.isna(selected.get("rn", "")) else selected.get("rn", ""),
                "selected_tceq_name": ""
                if selected is None or pd.isna(selected.get("rn_name", ""))
                else selected.get("rn_name", ""),
                "selected_rn_latitude": "" if selected is None else selected.get("rn_latitude", ""),
                "selected_rn_longitude": "" if selected is None else selected.get("rn_longitude", ""),
                "selected_distance_m": "" if selected is None else selected.get("distance_m", ""),
                "coordinate_basis": basis,
                "match_basis": "EPA FRS API by EIS ID, then RN-level FRS coordinate distance to NEI emission-weighted centroid",
                "notes": notes,
            }
        )

    final = pd.DataFrame(final_rows)
    final.to_csv(FINAL_OUT, index=False)
    final.to_csv(FACILITY_CROSSWALK_OUT, index=False)

    printable = final[
        [
            "srcgroup",
            "nei_facility_name",
            "match_status",
            "selected_rn",
            "selected_tceq_name",
            "selected_distance_m",
            "candidate_count",
        ]
    ].copy()
    printable["selected_distance_m"] = pd.to_numeric(printable["selected_distance_m"], errors="coerce").round(0)
    print("\nFinal resolved STEERS RN crosswalk:")
    print(printable.to_string(index=False))
    print(f"\nWrote {FINAL_OUT}")
    print(f"Wrote {CANDIDATE_COORDS_OUT}")
    print(f"Updated {FACILITY_CROSSWALK_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
