#!/usr/bin/env python3
"""Fetch 2021 TCEQ EER records for resolved top-20 STEERS RN targets.

This is a feasibility pass only. It counts public 2021 EER incidents by RN and
sums contaminant quantities that are explicitly reported in pounds on incident
detail pages. It does not infer benzene from VOC or from any non-EER source.
"""

from __future__ import annotations

import csv
import html
import re
import time
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
DOWNLOAD_DIR = ROOT / "downloads_steers_2021" / "eer_2021_resolved_rns"
CROSSWALK = OUT / "steers_rn_crosswalk_final.csv"
SUMMARY_OUT = OUT / "eer_2021_event_summary.csv"
EVENTS_OUT = OUT / "eer_2021_events_resolved_rns.csv"
CONTAMINANTS_OUT = OUT / "eer_2021_contaminants_resolved_rns.csv"

BASE = "https://www2.tceq.texas.gov/oce/eer/index.cfm"
DATE_BEGIN = "01/01/2021"
DATE_END = "12/31/2021"


def clean_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_lbs(value: str) -> float | None:
    text = clean_text(value).replace(",", "")
    if not text:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group(0)) if match else None


def is_benzene(description: str) -> bool:
    text = clean_text(description).upper()
    return bool(re.search(r"\bBENZENE\b", text))


def is_reported_voc(description: str) -> bool:
    text = clean_text(description).upper()
    return (
        bool(re.search(r"\bVOCS?\b", text))
        or "VOLATILE ORGANIC COMPOUND" in text
        or "VOLATILE ORGANIC MATERIAL" in text
    )


def fetch(opener: urllib.request.OpenerDirector, url: str) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "emissionsdata-eer-feasibility/1.0"})
    with opener.open(req, timeout=90) as response:
        status = getattr(response, "status", 200)
        body = response.read()
    return status, body.decode("ISO-8859-1", errors="replace")


def search_url(rn: str) -> str:
    params = {
        "fuseaction": "main.searchresults",
        "newsearch": "yes",
        "rn_txt": rn,
        "event_start_beg_dt": DATE_BEGIN,
        "event_start_end_dt": DATE_END,
    }
    return BASE + "?" + urllib.parse.urlencode(params)


def absolute_eer_url(href: str) -> str:
    return urllib.parse.urljoin(BASE, href)


def parse_record_count(soup: BeautifulSoup) -> int:
    text = soup.get_text(" ", strip=True)
    match = re.search(r"Your search returned\s+(\d+)\s+records", text, flags=re.I)
    if match:
        return int(match.group(1))
    if re.search(r"no records", text, flags=re.I):
        return 0
    return 0


def parse_search_results(soup: BeautifulSoup) -> list[dict[str, str]]:
    table = soup.find("table", class_="datadisplay")
    if table is None:
        return []

    records: list[dict[str, str]] = []
    for row in table.find_all("tr"):
        cells = row.find_all("td")
        if len(cells) < 9:
            continue
        link = cells[0].find("a", href=True)
        incident = clean_text(cells[0].get_text(" "))
        records.append(
            {
                "incident": incident,
                "detail_url": absolute_eer_url(link["href"]) if link else "",
                "rn": clean_text(cells[1].get_text(" ")),
                "re_name": clean_text(cells[2].get_text(" ")),
                "began": clean_text(cells[3].get_text(" ")),
                "ended": clean_text(cells[4].get_text(" ")),
                "event_type": clean_text(cells[5].get_text(" ")),
                "report_type": clean_text(cells[6].get_text(" ")),
                "report_date": clean_text(cells[7].get_text(" ")),
                "associated_customer": clean_text(cells[8].get_text(" ")),
            }
        )
    return records


def parse_pagination_links(soup: BeautifulSoup) -> list[str]:
    links = []
    for link in soup.find_all("a", href=True):
        href = html.unescape(link["href"])
        text = clean_text(link.get_text(" "))
        if "fuseaction=main.searchresults" not in href:
            continue
        if "sortorder=" in href:
            continue
        if not text or text.lower().startswith("sort"):
            continue
        links.append(absolute_eer_url(href))
    return links


def detail_pairs(soup: BeautifulSoup) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for row in soup.find_all("tr"):
        ths = row.find_all("th")
        tds = row.find_all("td")
        if len(ths) == len(tds) and tds:
            for th, td in zip(ths, tds):
                key = clean_text(th.get_text(" ")).rstrip(":")
                value = clean_text(td.get_text(" "))
                if key:
                    pairs[key] = value
        elif len(ths) == 1 and len(tds) == 1:
            key = clean_text(ths[0].get_text(" ")).rstrip(":")
            value = clean_text(tds[0].get_text(" "))
            if key:
                pairs[key] = value
    return pairs


def parse_contaminants(soup: BeautifulSoup, incident: str, rn: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for table in soup.find_all("table", class_="aeme"):
        header_text = clean_text(table.get_text(" "))
        if "List of Air Contaminant Compounds" not in header_text:
            continue

        emission_point_common_name = ""
        emission_point_number = ""
        table_rows = table.find_all("tr")
        if len(table_rows) >= 2:
            first_data = table_rows[1].find_all("td")
            if len(first_data) >= 2:
                emission_point_common_name = clean_text(first_data[0].get_text(" "))
                emission_point_number = clean_text(first_data[1].get_text(" "))

        for row in table_rows:
            cells = row.find_all("td")
            if len(cells) < 6:
                continue
            description = clean_text(cells[0].get_text(" "))
            quantity_text = clean_text(cells[1].get_text(" "))
            units = clean_text(cells[2].get_text(" ")).upper()
            if not description or description.upper() in {"DESCRIPTION", "N/A"}:
                continue
            quantity = parse_lbs(quantity_text)
            rows.append(
                {
                    "incident": incident,
                    "rn": rn,
                    "emission_point_common_name": emission_point_common_name,
                    "emission_point_number": emission_point_number,
                    "contaminant": description,
                    "quantity": quantity,
                    "units": units,
                    "is_pounds": units == "POUNDS",
                    "is_reported_voc": is_reported_voc(description),
                    "is_benzene": is_benzene(description),
                }
            )
    return rows


def safe_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_")


def main() -> int:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    crosswalk = pd.read_csv(CROSSWALK, dtype=str)
    targets = crosswalk[crosswalk["selected_rn"].notna()].copy()
    targets["_rank_num"] = pd.to_numeric(targets["rank"], errors="coerce")
    targets = targets.sort_values(["_rank_num", "srcgroup"])

    cookie_jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))

    all_events: list[dict[str, Any]] = []
    all_contaminants: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []

    print(f"Querying TCEQ EER for {len(targets)} resolved RNs, event start {DATE_BEGIN}-{DATE_END}")

    for _, target in targets.iterrows():
        srcgroup = target["srcgroup"]
        rn = target["selected_rn"]
        facility = target["nei_facility_name"]
        selected_name = target.get("selected_tceq_name", "")

        first_url = search_url(rn)
        pending = [first_url]
        visited = set()
        records_by_incident: dict[str, dict[str, str]] = {}
        declared_count = 0

        while pending:
            url = pending.pop(0)
            if url in visited:
                continue
            visited.add(url)
            status, body = fetch(opener, url)
            if status != 200:
                raise RuntimeError(f"EER search returned HTTP {status} for {rn}: {url}")
            if url == first_url:
                (DOWNLOAD_DIR / f"{srcgroup}_{rn}_search.html").write_text(body, encoding="utf-8")
            soup = BeautifulSoup(body, "lxml")
            declared_count = max(declared_count, parse_record_count(soup))
            for record in parse_search_results(soup):
                records_by_incident[record["incident"]] = record
            for link in parse_pagination_links(soup):
                if link not in visited and link not in pending:
                    pending.append(link)

        rn_events = []
        rn_contaminants = []
        for incident, record in sorted(records_by_incident.items()):
            detail_url = record["detail_url"]
            status, detail_body = fetch(opener, detail_url)
            if status != 200:
                raise RuntimeError(f"EER detail returned HTTP {status} for incident {incident}: {detail_url}")
            (DOWNLOAD_DIR / f"{srcgroup}_{rn}_{safe_filename(incident)}_detail.html").write_text(
                detail_body, encoding="utf-8"
            )
            detail_soup = BeautifulSoup(detail_body, "lxml")
            pairs = detail_pairs(detail_soup)
            contaminants = parse_contaminants(detail_soup, incident, rn)
            rn_contaminants.extend(contaminants)

            event = {
                "srcgroup": srcgroup,
                "rn": rn,
                "nei_facility_name": facility,
                "selected_tceq_name": selected_name,
                **record,
                "detail_url": detail_url,
                "detail_rn": pairs.get("RN", ""),
                "detail_re_name": pairs.get("Regulated Entity Name", ""),
                "physical_location": pairs.get("Physical Location", ""),
                "county": pairs.get("County", ""),
                "event_duration": pairs.get("Event Duration", ""),
                "cause": pairs.get(
                    "Cause of Emission Event or Excess Opacity Event, or Reason for Scheduled Activity", ""
                ),
                "contaminant_count": len(contaminants),
            }
            rn_events.append(event)
            time.sleep(0.05)

        all_events.extend(rn_events)
        all_contaminants.extend(
            {
                "srcgroup": srcgroup,
                "nei_facility_name": facility,
                "selected_tceq_name": selected_name,
                **row,
            }
            for row in rn_contaminants
        )

        cont_df = pd.DataFrame(rn_contaminants)
        if cont_df.empty:
            voc_lbs = 0.0
            benzene_lbs = 0.0
            total_lbs = 0.0
        else:
            pounds = cont_df[cont_df["is_pounds"]].copy()
            pounds["quantity"] = pd.to_numeric(pounds["quantity"], errors="coerce").fillna(0)
            voc_lbs = float(pounds.loc[pounds["is_reported_voc"], "quantity"].sum())
            benzene_lbs = float(pounds.loc[pounds["is_benzene"], "quantity"].sum())
            total_lbs = float(pounds["quantity"].sum())

        began_dates = pd.to_datetime(
            [event["began"] for event in rn_events if event.get("began")],
            format="%m/%d/%Y %I:%M %p",
            errors="coerce",
        )
        ended_dates = pd.to_datetime(
            [event["ended"] for event in rn_events if event.get("ended")],
            format="%m/%d/%Y %I:%M %p",
            errors="coerce",
        )
        first_event = began_dates.min().strftime("%m/%d/%Y %I:%M %p") if len(began_dates) and began_dates.notna().any() else ""
        last_event = ended_dates.max().strftime("%m/%d/%Y %I:%M %p") if len(ended_dates) and ended_dates.notna().any() else ""
        summary_rows.append(
            {
                "RN": rn,
                "Facility": facility,
                "Selected TCEQ name": selected_name,
                "Event count": len(rn_events),
                "EER declared count": declared_count,
                "VOC released": voc_lbs,
                "Benzene released": benzene_lbs,
                "Total reported contaminant pounds": total_lbs,
                "First event": first_event,
                "Last event": last_event,
                "Source group": srcgroup,
            }
        )
        print(
            f"{srcgroup} {rn}: {len(rn_events)} events, "
            f"VOC={voc_lbs:.3f} lb, benzene={benzene_lbs:.3f} lb, all={total_lbs:.3f} lb"
        )
        time.sleep(0.1)

    pd.DataFrame(all_events).to_csv(EVENTS_OUT, index=False, quoting=csv.QUOTE_MINIMAL)
    pd.DataFrame(all_contaminants).to_csv(CONTAMINANTS_OUT, index=False, quoting=csv.QUOTE_MINIMAL)

    summary = pd.DataFrame(summary_rows)
    summary.to_csv(SUMMARY_OUT, index=False, quoting=csv.QUOTE_MINIMAL)

    print("\nEER 2021 event summary:")
    print(
        summary[
            [
                "RN",
                "Facility",
                "Event count",
                "VOC released",
                "Benzene released",
                "First event",
                "Last event",
            ]
        ].to_string(index=False)
    )
    print(f"\nWrote {SUMMARY_OUT}")
    print(f"Wrote {EVENTS_OUT}")
    print(f"Wrote {CONTAMINANTS_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
