"""
Convert IGRA2 upper-air sounding file to FSL format for AERMET 24142.
Format derived directly from READ_FSL subroutine in mod_upperair.f90.

Run: python convert_raob_v2.py
"""

from pathlib import Path
from collections import defaultdict

INPUT_IGRA = Path("/Users/neevpratap/Downloads/emmisionsdata/LCH_03937_2022_RAOB.txt")
OUTPUT_FSL = Path("/Users/neevpratap/Downloads/emmisionsdata/met/2021/LCH_2021_aermet_v2.dat")

STATION_ID = 72240
STATION_LAT = 30.13
STATION_LON = -93.22
STATION_ELEV = 9
TIMEZONE = 6

MONTHS = {
    1: "JAN",
    2: "FEB",
    3: "MAR",
    4: "APR",
    5: "MAY",
    6: "JUN",
    7: "JUL",
    8: "AUG",
    9: "SEP",
    10: "OCT",
    11: "NOV",
    12: "DEC",
}

MISSING_PRES = 99999
MISSING_HGT = 99999
MISSING_TEMP = 99999
MISSING_WD = 999
MISSING_WS = 999


def parse_igra2_header(line):
    """
    #USM00072240 2022 01 01 00 2311  226 ...
    Returns (year, month, day, hour, numlev) or None.
    """
    parts = line.strip().split()
    if len(parts) < 6:
        return None
    try:
        return int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5])
    except ValueError:
        return None


def parse_igra2_level(line):
    """
    Parse IGRA2 data record using fixed-width column positions.
    Handles flag characters fused to adjacent fields (e.g. '101300B-9999').

    IGRA2 fixed-width layout:
      Cols  1- 2: LVLTYP (two digits: lvltyp1 and lvltyp2)
      Cols  3- 8: ETIME
      Cols  9-15: PRESS (Pa), col 16 = PFLAG
      Cols 17-21: GPH (m),    col 22 = ZFLAG
      Cols 23-27: TEMP (tenths C), col 28 = TFLAG
      Cols 29-33: RH
      Cols 34-38: DPDP (tenths C)
      Cols 39-43: WDIR (degrees)
      Cols 44-49: WSPD (tenths m/s)
    All columns are 0-indexed below.
    """
    if len(line) < 9:
        return None

    def read_int(s):
        """Strip flag characters and parse integer. Return None if missing."""
        s = s.strip()
        if not s:
            return None
        if s and s[-1].isalpha():
            s = s[:-1]
        s = s.strip()
        try:
            v = int(s)
            if v in (-9999, -8888, -999, 32766, 32767):
                return None
            return v
        except ValueError:
            return None

    line = line.rstrip("\n").rstrip("\r")
    line = line.ljust(50)

    try:
        lvltyp1 = int(line[0]) if line[0].isdigit() else 0
        lvltyp2 = int(line[1]) if line[1].isdigit() else 0
    except (ValueError, IndexError):
        return None

    press_pa = read_int(line[8:15])
    gph_m = read_int(line[16:21])
    temp_tc = read_int(line[22:27])
    dpdp_tc = read_int(line[33:38])
    wdir_deg = read_int(line[38:43])
    wspd_tms = read_int(line[43:49])

    if press_pa is not None and press_pa > 0:
        press_mb10 = round(press_pa / 10.0)
        press_mb = round(press_pa / 100.0)
    else:
        press_mb10 = None
        press_mb = -9999

    height = gph_m if gph_m is not None else None

    temp_fsl = temp_tc

    dewp_fsl = dpdp_tc

    wdir_fsl = wdir_deg

    if wspd_tms is not None:
        wspd_kts = round(wspd_tms * 0.1 * 1.94384)
    else:
        wspd_kts = None

    is_surface = lvltyp2 == 1
    if is_surface:
        fsl_type = 9
    elif lvltyp1 == 1:
        fsl_type = 4
    elif lvltyp1 == 4:
        fsl_type = 8
    elif lvltyp1 == 2:
        fsl_type = 5
    elif lvltyp1 == 3:
        fsl_type = 6
    else:
        fsl_type = 7

    miss_p = 99999
    miss_w = 999

    return {
        "fsl_type": fsl_type,
        "press_mb10": press_mb10 if press_mb10 is not None else miss_p,
        "press_mb": press_mb,
        "height": height if height is not None else miss_p,
        "temp": temp_fsl if temp_fsl is not None else miss_p,
        "dewp": dewp_fsl if dewp_fsl is not None else miss_p,
        "wdir": wdir_fsl if wdir_fsl is not None else miss_w,
        "wspd": wspd_kts if wspd_kts is not None else miss_w,
        "is_surface": is_surface,
    }


def format_data_line(fsl_type, press, height, temp, dewp, wdir, wspd):
    """Write one FSL data line in free-format integer columns."""
    return f"{fsl_type:4d}{press:7d}{height:7d}{temp:7d}{dewp:7d}{wdir:7d}{wspd:7d}"


print(f"Reading {INPUT_IGRA.name}...")
soundings = []
current_header = None
current_levels = []

with open(INPUT_IGRA, "r") as f:
    for line in f:
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("#"):
            if current_header and current_levels:
                soundings.append((current_header, current_levels))
            current_header = None
            current_levels = []
            parsed = parse_igra2_header(line)
            if parsed and parsed[0] == 2021:
                current_header = parsed
        elif current_header is not None:
            parsed = parse_igra2_level(line)
            if parsed:
                current_levels.append(parsed)

if current_header and current_levels:
    soundings.append((current_header, current_levels))

print(f"  2021 soundings parsed: {len(soundings)}")

written = 0
skipped_no_surface = 0
skipped_no_levels = 0
monthly_counts = defaultdict(int)

with open(OUTPUT_FSL, "w") as out:
    for (yr, mo, dy, hr, numlev), levels in soundings:
        if not levels:
            skipped_no_levels += 1
            continue

        surface_levels = [level for level in levels if level["is_surface"]]
        other_levels = [level for level in levels if not level["is_surface"]]

        if not surface_levels:
            skipped_no_surface += 1
            continue

        other_levels.sort(key=lambda x: -x["press_mb10"])
        ordered_levels = surface_levels + other_levels

        total_data_lines = len(ordered_levels)
        nlevs = total_data_lines + 4
        mon_str = MONTHS[mo]

        out.write(f"  254  {hr:02d}  {dy:02d}  {mon_str}  {yr}\n")
        out.write(
            f"    1  {STATION_ID}  {STATION_LAT:.2f}  {STATION_LON:.2f}"
            f"  {STATION_ELEV}  {TIMEZONE}\n"
        )
        out.write(f"    2     0     0     0  {nlevs:5d}\n")

        line3 = f"    3     0     0     0     0     0     0"
        line3 = line3.ljust(47) + "kt"
        out.write(line3 + "\n")

        for lev in ordered_levels:
            out.write(
                format_data_line(
                    lev["fsl_type"],
                    lev["press_mb10"],
                    lev["height"],
                    lev["temp"],
                    lev["dewp"],
                    lev["wdir"],
                    lev["wspd"],
                )
                + "\n"
            )

        written += 1
        monthly_counts[mo] += 1

print(f"\n  Soundings written:          {written}")
print(f"  Skipped (no surface level): {skipped_no_surface}")
print(f"  Skipped (no levels at all): {skipped_no_levels}")
print("\n  Monthly breakdown:")
for m in range(1, 13):
    print(f"    {MONTHS[m]}: {monthly_counts.get(m, 0)}")

print("\n  First 15 lines of output file:")
with open(OUTPUT_FSL) as f:
    for i, line in enumerate(f):
        if i >= 15:
            break
        print(f"    {line}", end="")

print(f"\nOutput: {OUTPUT_FSL}")
