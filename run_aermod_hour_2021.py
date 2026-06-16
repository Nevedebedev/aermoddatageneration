from __future__ import annotations

import argparse
import subprocess
from datetime import datetime
from pathlib import Path


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
AERMOD_EXE = Path("/Users/neevpratap/aermod_build/executables/aermod")
AERMOD_RUN = WORKSPACE / "aermod_run_2021"

SOURCE_FILES = {
    "full": "run1_point_sources_2021.so",
    "point_ready_full": "run1_point_sources_2021.so",
    "smoke": "run1_point_sources_2021_smoke.so",
    "run2_all": "run2_all_sources_2021.so",
    "run2_smoke": "run2_all_sources_2021_smoke.so",
}

SOURCE_PREFIXES = {
    "full": "run1_point",
    "point_ready_full": "run1_point",
    "smoke": "run1_point_smoke",
    "run2_all": "run2_all",
    "run2_smoke": "run2_all_smoke20",
}

RECEPTOR_FILES = {
    "full": "../aermap_run/aermap_receptors_flat.rou",
    "smoke": "receptors_smoke.rou",
    "edf_sensors": "receptors_edf_sensors_2021.rou",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build and optionally run a one-hour 2021 AERMOD case. "
            "`full`/`point_ready_full` are Run 1 point-ready stacks; "
            "`run2_all` is POINT + fugitive VOLUME + county AREA proxies. "
            "Hour uses AERMOD/AERMET convention 1-24."
        )
    )
    parser.add_argument("date", help="Date as YYYY-MM-DD, within 2021.")
    parser.add_argument("hour", type=int, help="AERMOD hour 1-24.")
    parser.add_argument("--sources", choices=sorted(SOURCE_FILES), default="full")
    parser.add_argument("--receptors", choices=sorted(RECEPTOR_FILES), default="full")
    parser.add_argument("--run", action="store_true", help="Execute AERMOD after writing the input file.")
    return parser.parse_args()


def validate_date_hour(date_text: str, hour: int) -> datetime:
    try:
        dt = datetime.strptime(date_text, "%Y-%m-%d")
    except ValueError as exc:
        raise SystemExit(f"Invalid date {date_text!r}; expected YYYY-MM-DD") from exc

    if dt.year != 2021:
        raise SystemExit("This met dataset is for calendar year 2021 only.")
    if not 1 <= hour <= 24:
        raise SystemExit("AERMOD hour must be 1 through 24.")
    return dt


def safe_stamp(dt: datetime, hour: int) -> str:
    return f"{dt.year:04d}{dt.month:02d}{dt.day:02d}_hr{hour:02d}"


def write_input(dt: datetime, hour: int, sources: str, receptors: str) -> Path:
    stamp = safe_stamp(dt, hour)
    source_file = SOURCE_FILES[sources]
    receptor_file = RECEPTOR_FILES[receptors]
    file_suffix = "_edf_sensors" if receptors == "edf_sensors" else ""
    run_prefix = SOURCE_PREFIXES[sources]
    title_run = "Run 2 all-sector screening" if sources.startswith("run2") else "Run 1 point-ready"

    inp = AERMOD_RUN / f"aermod_{run_prefix}_{stamp}{file_suffix}.inp"
    post = f"{run_prefix}_{stamp}{file_suffix}.post"
    summary = f"{run_prefix}_{stamp}{file_suffix}.sum"

    text = f"""CO STARTING
   TITLEONE HGB benzene {title_run} - 2021 one hour
   TITLETWO {dt.year:04d}-{dt.month:02d}-{dt.day:02d} hour {hour:02d} sources={sources}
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
   SURFFILE ../aermet_run_2021/houston_2021.sfc
   PROFFILE ../aermet_run_2021/houston_2021.pfl
   SURFDATA 722440 2021 KHOU
   UAIRDATA 72240 2021 LCH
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

    patterns = [
        "A Total of",
        "Hours Were Processed",
        "Calm Hours",
        "Missing Hours",
        "AERMOD Finishes",
    ]
    for line in out.read_text(errors="replace").splitlines():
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
