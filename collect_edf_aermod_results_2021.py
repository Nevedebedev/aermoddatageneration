from __future__ import annotations

from pathlib import Path

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
OUTPUTS = WORKSPACE / "outputs"
AERMOD_RUN = WORKSPACE / "aermod_run_2021"

MANIFEST = OUTPUTS / "edf_aermod_hourly_scenarios_2021.csv"
TEMPLATE = OUTPUTS / "edf_aermod_compare_template_2021.csv"
RECEPTOR_MAP = AERMOD_RUN / "receptors_edf_sensors_2021_map.csv"

RESULTS_LONG = OUTPUTS / "edf_aermod_modeled_sensor_results_2021.csv"
COMPARE_OUT = OUTPUTS / "edf_aermod_compare_2021.csv"
RUN_STATUS_OUT = OUTPUTS / "edf_aermod_hourly_run_status_2021.csv"


def parse_postfile(path: Path, receptor_map: pd.DataFrame, scenario: pd.Series) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    data_started = False

    with path.open(errors="replace") as f:
        for line in f:
            stripped = line.strip()
            if not stripped:
                continue
            if "____________" in stripped:
                data_started = True
                continue
            if not data_started or stripped.startswith("*"):
                continue

            parts = stripped.split()
            if len(parts) < 9:
                continue
            try:
                x = float(parts[0])
                y = float(parts[1])
                conc = float(parts[2])
                date_code = parts[7]
            except ValueError:
                continue

            rows.append(
                {
                    "post_row": len(rows) + 1,
                    "utm_e_m_post": x,
                    "utm_n_m_post": y,
                    "aermod_conc_ugm3": conc,
                    "post_date_code": date_code,
                }
            )

    parsed = pd.DataFrame(rows)
    if parsed.empty:
        return parsed
    if len(parsed) != len(receptor_map):
        raise ValueError(f"{path} has {len(parsed)} receptor rows; expected {len(receptor_map)}")

    receptor_map = receptor_map.copy().reset_index(drop=True)
    parsed = pd.concat([receptor_map, parsed], axis=1)
    parsed["scenario_id"] = scenario["scenario_id"]
    parsed["reading_datetime"] = scenario["reading_datetime"]
    parsed["aermod_date"] = scenario["aermod_date"]
    parsed["aermod_hour"] = int(scenario["aermod_hour"])
    parsed["stamp"] = scenario["stamp"]
    parsed["aermod_postfile"] = scenario["aermod_postfile"]
    return parsed


def collect_results() -> tuple[pd.DataFrame, pd.DataFrame]:
    manifest = pd.read_csv(MANIFEST, parse_dates=["reading_datetime"])
    receptor_map = pd.read_csv(RECEPTOR_MAP, dtype={"site_id": str})

    all_results: list[pd.DataFrame] = []
    statuses: list[dict[str, object]] = []

    for _, scenario in manifest.iterrows():
        post_path = WORKSPACE / scenario["aermod_postfile"]
        exists = post_path.exists() and post_path.stat().st_size > 0
        status = {
            "scenario_id": scenario["scenario_id"],
            "reading_datetime": scenario["reading_datetime"],
            "aermod_date": scenario["aermod_date"],
            "aermod_hour": int(scenario["aermod_hour"]),
            "stamp": scenario["stamp"],
            "aermod_postfile": scenario["aermod_postfile"],
            "postfile_exists": exists,
            "parsed_receptor_rows": 0,
            "parse_error": "",
        }
        if exists:
            try:
                parsed = parse_postfile(post_path, receptor_map, scenario)
                status["parsed_receptor_rows"] = len(parsed)
                if not parsed.empty:
                    all_results.append(parsed)
            except Exception as exc:
                status["parse_error"] = str(exc)
        statuses.append(status)

    results = pd.concat(all_results, ignore_index=True) if all_results else pd.DataFrame()
    return results, pd.DataFrame(statuses)


def write_compare(results: pd.DataFrame) -> pd.DataFrame:
    template = pd.read_csv(TEMPLATE, dtype={"site_id": str}, parse_dates=["reading_datetime"], low_memory=False)
    if results.empty:
        template.to_csv(COMPARE_OUT, index=False)
        return template

    keys = ["site_id", "reading_datetime", "scenario_id", "aermod_postfile"]
    result_cols = keys + ["aermod_conc_ugm3", "post_date_code"]
    merged = template.drop(columns=["aermod_conc_ugm3", "aermod_result_available"], errors="ignore").merge(
        results[result_cols],
        on=keys,
        how="left",
    )
    merged["aermod_result_available"] = merged["aermod_conc_ugm3"].notna()
    merged.to_csv(COMPARE_OUT, index=False)
    return merged


def main() -> None:
    results, statuses = collect_results()
    results.to_csv(RESULTS_LONG, index=False)
    statuses.to_csv(RUN_STATUS_OUT, index=False)
    compare = write_compare(results)

    print(f"Scenarios with parsed postfiles: {statuses['postfile_exists'].sum():,}")
    print(f"Modeled receptor-result rows parsed: {len(results):,}")
    print(f"Comparison rows with AERMOD result: {compare['aermod_result_available'].sum():,} of {len(compare):,}")
    print(f"Wrote: {RESULTS_LONG.relative_to(WORKSPACE)}")
    print(f"Wrote: {RUN_STATUS_OUT.relative_to(WORKSPACE)}")
    print(f"Wrote: {COMPARE_OUT.relative_to(WORKSPACE)}")

    if len(results):
        print("\nParsed result preview:")
        preview_cols = ["site_id", "site_name", "reading_datetime", "aermod_hour", "aermod_conc_ugm3"]
        print(results[preview_cols].head(20).to_string(index=False))


if __name__ == "__main__":
    main()
