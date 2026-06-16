from __future__ import annotations

import argparse
import re
import subprocess
from datetime import datetime
from pathlib import Path


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
AERMOD_EXE = Path("/Users/neevpratap/aermod_build/executables/aermod")
AERMOD_RUN = WORKSPACE / "aermod_run"

SOURCE_FILES = {
    "full": "run1_point_sources.so",
    "smoke": "run1_point_sources_smoke.so",
}

RECEPTOR_FILES = {
    "full": "../aermap_run/aermap_receptors_flat.rou",
    "smoke": "receptors_smoke.rou",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build and optionally run a one-hour AERMOD Run 1 point-source case. "
            "Hour uses AERMOD/AERMET convention 1-24, where hour 1 is the first "
            "hour of the day and hour 24 is the final hour of the day."
        )
    )
    parser.add_argument("date", help="Date as YYYY-MM-DD, within 2022.")
    parser.add_argument("hour", type=int, help="AERMOD hour 1-24.")
    parser.add_argument(
        "--sources",
        choices=sorted(SOURCE_FILES),
        default="full",
        help="Source set to include. Default: full.",
    )
    parser.add_argument(
        "--receptors",
        choices=sorted(RECEPTOR_FILES),
        default="full",
        help="Receptor set to include. Default: full.",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="Execute AERMOD after writing the input file.",
    )
    return parser.parse_args()


def validate_date_hour(date_text: str, hour: int) -> datetime:
    try:
        dt = datetime.strptime(date_text, "%Y-%m-%d")
    except ValueError as exc:
        raise SystemExit(f"Invalid date {date_text!r}; expected YYYY-MM-DD") from exc

    if dt.year != 2022:
        raise SystemExit("This met dataset is for calendar year 2022 only.")
    if not 1 <= hour <= 24:
        raise SystemExit("AERMOD hour must be 1 through 24.")
    return dt


def safe_stamp(dt: datetime, hour: int) -> str:
    return f"{dt.year:04d}{dt.month:02d}{dt.day:02d}_hr{hour:02d}"


def write_input(dt: datetime, hour: int, sources: str, receptors: str) -> Path:
    stamp = safe_stamp(dt, hour)
    source_file = SOURCE_FILES[sources]
    receptor_file = RECEPTOR_FILES[receptors]

    inp = AERMOD_RUN / f"aermod_run1_point_{stamp}.inp"
    post = f"run1_point_{stamp}.post"
    summary = f"run1_point_{stamp}.sum"

    text = f"""CO STARTING
   TITLEONE HGB benzene Run 1 - one hour
   TITLETWO {dt.year:04d}-{dt.month:02d}-{dt.day:02d} hour {hour:02d} point sources
   MODELOPT CONC
   AVERTIME 1
   POLLUTID BENZENE
   URBANOPT 5853575 HOUSTON
   RUNORNOT RUN
CO FINISHED

SO STARTING
   INCLUDED {source_file}
   URBANSRC ALL
   SRCGROUP ALL
SO FINISHED

RE STARTING
   INCLUDED {receptor_file}
RE FINISHED

ME STARTING
   SURFFILE ../aermet_run/houston_2022.sfc
   PROFFILE ../aermet_run/houston_2022.pfl
   SURFDATA 722440 2022 KHOU
   UAIRDATA 72240 2022 LCH
   PROFBASE 0.0 METERS
   STARTEND {dt.year:04d} {dt.month:02d} {dt.day:02d} {hour:02d} {dt.year:04d} {dt.month:02d} {dt.day:02d} {hour:02d}
ME FINISHED

OU STARTING
   RECTABLE 1 FIRST
   POSTFILE 1 ALL PLOT {post}
   SUMMFILE {summary}
OU FINISHED
"""
    inp.write_text(text)
    return inp


def summarize_output(out: Path) -> None:
    if not out.exists():
        print(f"output_file_missing: {out}")
        return

    lines = out.read_text(errors="replace").splitlines()
    patterns = [
        "A Total of",
        "Hours Were Processed",
        "Calm Hours",
        "Missing Hours",
        "AERMOD Finishes",
    ]
    for line in lines:
        if any(pattern in line for pattern in patterns):
            print(line.rstrip())


def run_aermod(inp: Path) -> Path:
    out = inp.with_suffix(".out")
    cmd = [str(AERMOD_EXE), inp.name, out.name]
    proc = subprocess.run(cmd, cwd=AERMOD_RUN, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"AERMOD exited with code {proc.returncode}")
    summarize_output(out)
    return out


def main() -> None:
    args = parse_args()
    dt = validate_date_hour(args.date, args.hour)
    inp = write_input(dt, args.hour, args.sources, args.receptors)

    print(f"input: {inp}")
    print(f"sources: {args.sources} -> {SOURCE_FILES[args.sources]}")
    print(f"receptors: {args.receptors} -> {RECEPTOR_FILES[args.receptors]}")

    if args.run:
        out = run_aermod(inp)
        print(f"output: {out}")
    else:
        print("AERMOD not run. Add --run to execute this one-hour case.")


if __name__ == "__main__":
    main()
