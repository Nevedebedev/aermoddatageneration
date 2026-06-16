from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import pandas as pd


WORKSPACE = Path("/Users/neevpratap/Downloads/emmisionsdata")
MANIFEST = WORKSPACE / "outputs/edf_aermod_hourly_scenarios_2021.csv"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run EDF-aligned 2021 hourly AERMOD scenarios from the manifest."
    )
    parser.add_argument("--start", type=int, default=1, help="1-based scenario row to start at.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of scenarios to attempt.")
    parser.add_argument("--dry-run", action="store_true", help="Print commands without running AERMOD.")
    parser.add_argument("--rerun", action="store_true", help="Rerun even if the expected postfile already exists.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    manifest = pd.read_csv(MANIFEST)
    if args.start < 1 or args.start > len(manifest):
        raise SystemExit(f"--start must be between 1 and {len(manifest)}")

    todo = manifest.iloc[args.start - 1 :]
    if args.limit is not None:
        todo = todo.head(args.limit)

    attempted = 0
    skipped = 0
    failed = 0

    for _, row in todo.iterrows():
        post = WORKSPACE / row["aermod_postfile"]
        if post.exists() and post.stat().st_size > 0 and not args.rerun:
            skipped += 1
            print(f"SKIP existing {row['scenario_id']} {post}")
            continue

        cmd = str(row["run_command"]).split()
        print(f"RUN {row['scenario_id']} {' '.join(cmd)}")
        attempted += 1
        if args.dry_run:
            continue

        proc = subprocess.run(cmd, cwd=WORKSPACE)
        if proc.returncode != 0:
            failed += 1
            print(f"FAILED {row['scenario_id']} exit={proc.returncode}")
            break

    print(f"attempted={attempted} skipped={skipped} failed={failed}")


if __name__ == "__main__":
    main()
