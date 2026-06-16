from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
TOP20 = BASE / "outputs/run1_top20_benzene_facilities_2021.csv"
RAW_OUT = BASE / "outputs/frs_eis_top20_raw.json"
CANDIDATES_OUT = BASE / "outputs/frs_top20_rn_candidates.csv"
CROSSWALK_OUT = BASE / "facility_crosswalk.csv"

API = "https://ofmpub.epa.gov/frs_public2/frs_rest_services.get_facilities"


def fetch_eis_facility(eis_id: str) -> dict:
    params = {
        "pgm_sys_acrnm": "EIS",
        "pgm_sys_id": eis_id,
        "program_output": "YES",
        "output": "JSON",
    }
    url = f"{API}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": "emissionsdata-frs-crosswalk/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        status = resp.status
        body = resp.read().decode("utf-8", errors="replace")
    if status != 200:
        raise RuntimeError(f"FRS API returned HTTP {status} for EIS {eis_id}: {url}")
    data = json.loads(body)
    data["_query_url"] = url
    data["_http_status"] = status
    return data


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def parse_facilities(data: dict) -> list[dict]:
    results = data.get("Results") or {}
    return as_list(results.get("FRSFacility"))


def parse_programs(facility: dict) -> list[dict]:
    programs = facility.get("ProgramFacilities") or {}
    if isinstance(programs, list):
        return programs
    return as_list(programs.get("ProgramFacility"))


def main() -> None:
    top = pd.read_csv(TOP20, dtype={"facility_id": str})
    raw: dict[str, object] = {}
    candidate_rows: list[dict[str, object]] = []
    crosswalk_rows: list[dict[str, object]] = []

    for row in top.itertuples(index=False):
        eis_id = str(row.facility_id)
        data = fetch_eis_facility(eis_id)
        raw[eis_id] = data
        facilities = parse_facilities(data)

        rn_records = []
        registry_ids = []
        frs_names = []
        frs_addresses = []
        counties = []
        for facility in facilities:
            registry_ids.append(facility.get("RegistryId", ""))
            frs_names.append(facility.get("FacilityName", ""))
            frs_addresses.append(
                " ".join(
                    str(part)
                    for part in [
                        facility.get("LocationAddress", ""),
                        facility.get("SupplementalLocation", ""),
                        facility.get("CityName", ""),
                        facility.get("StateAbbr", ""),
                        facility.get("ZipCode", ""),
                    ]
                    if part
                )
            )
            counties.append(facility.get("CountyName", ""))
            for program in parse_programs(facility):
                if program.get("ProgramSystemAcronym") == "TX-TCEQ ACR":
                    rn_records.append(
                        {
                            "rn": program.get("ProgramSystemId", ""),
                            "rn_name": program.get("ProgramFacilityName", ""),
                            "registry_id": facility.get("RegistryId", ""),
                            "frs_name": facility.get("FacilityName", ""),
                            "frs_address": facility.get("LocationAddress", ""),
                            "frs_supplemental_location": facility.get("SupplementalLocation", ""),
                            "frs_city": facility.get("CityName", ""),
                            "frs_county": facility.get("CountyName", ""),
                            "frs_state": facility.get("StateAbbr", ""),
                            "frs_zip": facility.get("ZipCode", ""),
                            "frs_latitude": facility.get("Latitude83", ""),
                            "frs_longitude": facility.get("Longitude83", ""),
                        }
                    )

        unique_rns = sorted({r["rn"] for r in rn_records if r["rn"]})
        match_status = (
            "no_frs_facility"
            if not facilities
            else "no_tceq_rn"
            if not unique_rns
            else "single_rn"
            if len(unique_rns) == 1
            else "multiple_rn_candidates"
        )
        selected_rn = unique_rns[0] if len(unique_rns) == 1 else ""
        selected_name = ""
        if selected_rn:
            selected_name = next((r["rn_name"] for r in rn_records if r["rn"] == selected_rn), "")

        for rn in rn_records:
            candidate_rows.append(
                {
                    "srcgroup": row.srcgroup,
                    "rank": row.rank,
                    "nei_facility_id": eis_id,
                    "nei_facility_name": row.facility_name,
                    **rn,
                }
            )

        crosswalk_rows.append(
            {
                "srcgroup": row.srcgroup,
                "rank": row.rank,
                "nei_facility_id": eis_id,
                "nei_facility_name": row.facility_name,
                "annual_tpy": row.annual_tpy,
                "match_status": match_status,
                "selected_rn": selected_rn,
                "selected_tceq_name": selected_name,
                "candidate_rns": "; ".join(unique_rns),
                "candidate_count": len(unique_rns),
                "frs_registry_ids": "; ".join(sorted(set(filter(None, registry_ids)))),
                "frs_facility_names": " | ".join(dict.fromkeys(filter(None, frs_names))),
                "frs_addresses": " | ".join(dict.fromkeys(filter(None, frs_addresses))),
                "frs_counties": "; ".join(sorted(set(filter(None, counties)))),
                "match_basis": "EPA FRS API get_facilities by EIS ProgramSystemId",
                "notes": "",
            }
        )
        time.sleep(0.15)

    RAW_OUT.write_text(json.dumps(raw, indent=2))
    pd.DataFrame(candidate_rows).to_csv(CANDIDATES_OUT, index=False)
    crosswalk = pd.DataFrame(crosswalk_rows)
    crosswalk.to_csv(CROSSWALK_OUT, index=False)

    print("FRS API EIS -> TCEQ RN crosswalk")
    print(f"raw_json: {RAW_OUT}")
    print(f"rn_candidates: {CANDIDATES_OUT}")
    print(f"crosswalk: {CROSSWALK_OUT}")
    print()
    cols = [
        "srcgroup",
        "nei_facility_id",
        "nei_facility_name",
        "match_status",
        "candidate_count",
        "selected_rn",
        "candidate_rns",
        "frs_facility_names",
        "frs_addresses",
    ]
    print(crosswalk[cols].to_string(index=False))


if __name__ == "__main__":
    main()
