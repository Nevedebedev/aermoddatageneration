"""
Convert NOAA ISD CSV (global-hourly/access format) to AERMET ISD fixed-width format.
AERMET 24142 ISD reader specification.

Input:  NOAA ISD CSV from ncei.noaa.gov/data/global-hourly/access/
Output: Fixed-width met file for AERMET preprocessing

Run:    python convert_khou.py
"""

import pandas as pd
from pathlib import Path

# CONFIGURE THESE
INPUT_CSV = Path("/Users/neevpratap/Downloads/emmisionsdata/KHOU_12918_2022.csv")
OUTPUT_ISD = Path("/Users/neevpratap/Downloads/emmisionsdata/met/KHOU_2022_aermet.dat")
STATION_ID = "72244012918"
WBAN = "12918"
USAF = "722440"


def parse_wnd(wnd_str):
    """Parse WND field: ddd,q,T,sss,q -> direction, speed (tenths m/s)."""
    try:
        parts = str(wnd_str).split(",")
        direction = int(parts[0])
        speed_ms = int(parts[3])
        return direction, speed_ms
    except Exception:
        return 999, 9999


def parse_tmp(tmp_str):
    """Parse TMP field: +TTTT,q -> tenths of degrees C, 9999 = missing."""
    try:
        val = str(tmp_str).split(",")[0].replace("+", "")
        return int(val)
    except Exception:
        return 9999


def parse_dew(dew_str):
    """Parse DEW field: +TTTT,q -> tenths of degrees C."""
    try:
        val = str(dew_str).split(",")[0].replace("+", "")
        return int(val)
    except Exception:
        return 9999


def parse_slp(slp_str):
    """Parse SLP field: PPPPP,q -> tenths of hPa, 99999 = missing."""
    try:
        val = str(slp_str).split(",")[0]
        return int(val)
    except Exception:
        return 99999


def parse_cig(cig_str):
    """Parse CIG field: CCCCC,q,W,Q -> ceiling height in meters, 99999 = missing."""
    try:
        val = str(cig_str).split(",")[0]
        ht = int(val)
        if ht == 99999:
            return 999
        return min(999, int(ht * 3.28084 / 100))
    except Exception:
        return 999


def parse_vis(vis_str):
    """Parse VIS field: VVVVV,q,V,Q -> visibility in meters."""
    try:
        val = str(vis_str).split(",")[0]
        vis_m = int(val)
        if vis_m == 999999:
            return 9999
        return min(9999, int(vis_m / 100))
    except Exception:
        return 9999


def parse_sky(rem_str):
    """
    Estimate sky cover from REM field METAR text.
    Returns tenths: 0 = clear, 10 = overcast.
    """
    sky_map = {
        "CLR": 0,
        "SKC": 0,
        "NSC": 0,
        "FEW": 2,
        "SCT": 5,
        "BKN": 7,
        "OVC": 10,
        "VV": 10,
    }
    rem = str(rem_str).upper()
    worst = 0
    for code, val in sky_map.items():
        if code in rem:
            worst = max(worst, val)
    return worst


def ms_to_knots(spd_tenths_ms):
    if spd_tenths_ms == 9999:
        return 99
    return min(99, round(spd_tenths_ms * 0.1 * 1.94384))


def tenths_c_to_tenths_f(tenths_c):
    if tenths_c == 9999:
        return 9999
    c = tenths_c / 10.0
    f = c * 9 / 5 + 32
    return round(f * 10)


print(f"Reading {INPUT_CSV.name}...")
df = pd.read_csv(INPUT_CSV, dtype=str, low_memory=False)
df.columns = df.columns.str.strip().str.upper()
print(f"  Rows: {len(df)}, Columns: {list(df.columns[:12])}")

df["DT"] = pd.to_datetime(df["DATE"], errors="coerce", utc=True)
df = df.dropna(subset=["DT"])

valid_types = ["FM-15", "FM-16"]
if "REPORT_TYPE" in df.columns:
    df = df[df["REPORT_TYPE"].str.strip().isin(valid_types)]
    print(f"  After FM-15/FM-16 filter: {len(df)} rows")

df["HOUR"] = df["DT"].dt.floor("h")
df = df.sort_values("DT").groupby("HOUR").last().reset_index()
print(f"  After hourly dedup: {len(df)} rows (expect ~8,760)")

df["DIR"], df["SPD"] = zip(*df["WND"].map(parse_wnd))
df["TEMP"] = df["TMP"].map(parse_tmp)
df["DEWP"] = df["DEW"].map(parse_dew)
df["PRES"] = df["SLP"].map(parse_slp)
df["CEIL"] = df["CIG"].map(parse_cig)
df["VISIB"] = df["VIS"].map(parse_vis)
df["SKY"] = df["REM"].map(parse_sky) if "REM" in df.columns else 99

print("\nMissing field counts:")
print(f"  Wind direction missing (999): {(df['DIR'] == 999).sum()}")
print(f"  Wind speed missing (9999):    {(df['SPD'] == 9999).sum()}")
print(f"  Temperature missing (9999):   {(df['TEMP'] == 9999).sum()}")
print(f"  Dew point missing (9999):     {(df['DEWP'] == 9999).sum()}")
print(f"  Pressure missing (99999):     {(df['PRES'] == 99999).sum()}")

print(f"\nWriting AERMET CD144/HUSWO format to {OUTPUT_ISD.name}...")
lines_written = 0

with open(OUTPUT_ISD, "w") as out:
    for _, row in df.iterrows():
        dt = row["HOUR"]
        yr = str(dt.year)[-2:].zfill(2)
        mo = str(dt.month).zfill(2)
        dy = str(dt.day).zfill(2)
        hr = str(dt.hour).zfill(2)

        wdir = str(row["DIR"]).zfill(3)
        wspd = str(ms_to_knots(row["SPD"])).zfill(2)
        ceil = str(row["CEIL"]).zfill(3)
        skyl = str(row["SKY"]).zfill(2)
        tmpf = str(tenths_c_to_tenths_f(row["TEMP"])).zfill(4)
        dewf = str(tenths_c_to_tenths_f(row["DEWP"])).zfill(4)
        pres = str(row["PRES"]).zfill(5)

        line = f"{WBAN}{yr}{mo}{dy}{hr}{wdir}{wspd}{ceil}{skyl}{tmpf}{dewf}{pres}\n"
        out.write(line)
        lines_written += 1

print(f"  Lines written: {lines_written}")
print("  Expected:      ~8,760")
if lines_written < 8500:
    print(f"  WARNING: {8760 - lines_written} hours missing - check raw file for gaps")
else:
    print("  OK: Coverage is acceptable for AERMET")

print(f"\nOutput: {OUTPUT_ISD}")
print("Next step: use SURFACE_DATA HUSWO in AERMET Stage 1 control file")
