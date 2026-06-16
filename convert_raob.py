"""
Convert IGRA2 upper-air sounding file to FSL format for AERMET 24142.
AERMET upper-air reader expects FSL (NCDC) format.

Run:    python convert_raob.py
"""

from pathlib import Path

INPUT_IGRA = Path("/Users/neevpratap/Downloads/emmisionsdata/LCH_03937_2022_RAOB.txt")
OUTPUT_FSL = Path("/Users/neevpratap/Downloads/emmisionsdata/met/LCH_2022_aermet_fsl.dat")

STATION_WMO = "72240"
STATION_NAME = "LAKE CHARLES"
STATION_LAT = 30.13
STATION_LON = -93.22
STATION_ELEV = 9


def parse_igra2_header(line):
    """
    IGRA2 header format:
    #USM00072240 2022 01 01 00 2311  226 ncdc-nws ncdc-nws  301253  -932161
    """
    parts = line.strip().split()
    year = int(parts[1])
    month = int(parts[2])
    day = int(parts[3])
    hour = int(parts[4])
    numlev = int(parts[5])
    return year, month, day, hour, numlev


def parse_igra2_data(line):
    """
    IGRA2 data line format in this file:
    LVLTYP ETIME PRESS GPH TEMP RH DPDP WDIR WSPD
    Some numeric fields carry trailing source flags, for example 100932B.
    Missing values are -9999 or -8888.
    """
    parts = line.strip().split()
    if len(parts) < 9:
        return None

    def clean_int(value):
        value = value.strip()
        cleaned = "".join(ch for ch in value if ch.isdigit() or ch == "-")
        if cleaned in {"", "-"}:
            raise ValueError(value)
        return int(cleaned)

    try:
        press_pa = clean_int(parts[2])
        gph = clean_int(parts[3])
        temp = clean_int(parts[4])
        dpdp = clean_int(parts[6])
        wdir = clean_int(parts[7])
        wspd_ts = clean_int(parts[8])
    except (ValueError, IndexError):
        return None

    press_mb = press_pa / 100.0 if press_pa != -9999 else -9999
    temp_c = temp / 10.0 if temp != -9999 else -9999
    dpdp_c = dpdp / 10.0 if dpdp != -9999 else -9999
    dewp_c = (temp_c - dpdp_c) if (temp != -9999 and dpdp != -9999) else -9999
    wspd_kts = round(wspd_ts * 0.1 * 1.94384) if wspd_ts != -9999 else -9999

    return press_mb, gph, temp_c, dewp_c, wdir, wspd_kts


print(f"Reading {INPUT_IGRA.name}...")
soundings = []
current_header = None
current_levels = []
skipped_non2022 = 0

with open(INPUT_IGRA, "r") as f:
    for line in f:
        line = line.rstrip()
        if not line:
            continue
        if line.startswith("#"):
            if current_header and current_levels:
                soundings.append((current_header, current_levels))
            try:
                yr, mo, dy, hr, numlev = parse_igra2_header(line)
                if yr == 2022:
                    current_header = (yr, mo, dy, hr, numlev)
                    current_levels = []
                else:
                    skipped_non2022 += 1
                    current_header = None
                    current_levels = []
            except Exception:
                current_header = None
                current_levels = []
        elif current_header is not None:
            parsed = parse_igra2_data(line)
            if parsed:
                current_levels.append(parsed)

if current_header and current_levels:
    soundings.append((current_header, current_levels))

print(f"  Non-2022 sounding headers skipped: {skipped_non2022}")
print(f"  2022 soundings found: {len(soundings)}")
print("  Expected: ~730 (365 days x 2 soundings per day)")
if len(soundings) < 600:
    print(f"  WARNING: Only {len(soundings)} soundings - significant gaps present")

print(f"\nWriting FSL format to {OUTPUT_FSL.name}...")
written = 0

with open(OUTPUT_FSL, "w") as out:
    for (yr, mo, dy, hr, numlev), levels in soundings:
        if not levels:
            continue

        out.write(f"   254  {hr:02d}  {dy:02d}  {mo:02d}  {yr}\n")
        out.write(f"      1  {STATION_WMO}  {STATION_LAT:.2f}  {STATION_LON:.2f}  {STATION_ELEV}\n")

        for level in levels:
            press_mb, gph, temp_c, dewp_c, wdir, wspd_kts = level
            if press_mb == -9999 or press_mb <= 0:
                continue

            dd = round(temp_c - dewp_c, 1) if (dewp_c != -9999 and temp_c != -9999) else 999.0
            t_out = f"{temp_c:6.1f}" if temp_c != -9999 else "  -9999"
            dd_out = f"{dd:6.1f}" if dd != 999.0 else "   999."
            wd_out = f"{wdir:6d}" if wdir != -9999 else "   999"
            ws_out = f"{wspd_kts:6d}" if wspd_kts != -9999 else "   999"
            gph_out = f"{gph:6d}" if gph != -9999 else "   999"

            out.write(f"{press_mb:7.1f}{gph_out}{t_out}{dd_out}{wd_out}{ws_out}\n")

        out.write("   999\n")
        written += 1

print(f"  Soundings written: {written}")
print(f"\nOutput: {OUTPUT_FSL}")
print("Next step: use UPPER_AIR_DATA FSL in AERMET Stage 1 control file")
