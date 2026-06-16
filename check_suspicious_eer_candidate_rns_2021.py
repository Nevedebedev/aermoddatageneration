#!/usr/bin/env python3
"""Check alternate EER RN candidates for suspicious coordinate-only matches."""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

from build_eer_2021_event_summary import (
    DOWNLOAD_DIR,
    fetch,
    parse_contaminants,
    parse_record_count,
    parse_search_results,
    search_url,
)
from bs4 import BeautifulSoup
import urllib.request
from http.cookiejar import CookieJar


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "outputs"
CANDIDATES = OUT / "frs_top20_rn_candidates.csv"
ALT_OUT = OUT / "eer_2021_suspicious_candidate_rn_check.csv"
SUSPICIOUS = {"FAC003", "FAC006"}


def main() -> int:
    candidates = pd.read_csv(CANDIDATES, dtype=str)
    targets = candidates[candidates["srcgroup"].isin(SUSPICIOUS)].copy()
    cookie_jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    rows = []

    print("Checking alternate candidate RNs for FAC003 and FAC006...")
    for _, target in targets.iterrows():
        srcgroup = target["srcgroup"]
        rn = target["rn"]
        facility = target["nei_facility_name"]
        status, body = fetch(opener, search_url(rn))
        if status != 200:
            raise RuntimeError(f"EER search returned HTTP {status} for {rn}")
        (DOWNLOAD_DIR / f"{srcgroup}_{rn}_alternate_search.html").write_text(body, encoding="utf-8")
        soup = BeautifulSoup(body, "lxml")
        records = parse_search_results(soup)
        declared = parse_record_count(soup)

        benzene_lbs = 0.0
        voc_lbs = 0.0
        total_lbs = 0.0
        for record in records:
            _, detail_body = fetch(opener, record["detail_url"])
            detail_soup = BeautifulSoup(detail_body, "lxml")
            contaminants = parse_contaminants(detail_soup, record["incident"], rn)
            for contaminant in contaminants:
                if not contaminant["is_pounds"] or contaminant["quantity"] is None:
                    continue
                qty = float(contaminant["quantity"])
                total_lbs += qty
                if contaminant["is_benzene"]:
                    benzene_lbs += qty
                if contaminant["is_reported_voc"]:
                    voc_lbs += qty

        rows.append(
            {
                "srcgroup": srcgroup,
                "nei_facility_name": facility,
                "candidate_rn": rn,
                "candidate_rn_name": target["rn_name"],
                "event_count": len(records),
                "eer_declared_count": declared,
                "reported_voc_lbs": voc_lbs,
                "benzene_lbs": benzene_lbs,
                "total_reported_contaminant_lbs": total_lbs,
            }
        )
        print(f"{srcgroup} {rn}: {len(records)} events, benzene={benzene_lbs:.3f} lb, all={total_lbs:.3f} lb")

    df = pd.DataFrame(rows)
    df.to_csv(ALT_OUT, index=False, quoting=csv.QUOTE_MINIMAL)
    print(f"\nWrote {ALT_OUT}")
    print(df.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
