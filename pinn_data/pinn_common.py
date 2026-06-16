from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd


BASE = Path("/Users/neevpratap/Downloads/emmisionsdata")
PINN = BASE / "pinn_data"


def require_file(path: str | Path) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = BASE / p
    if not p.exists():
        print(f"REQUIRED FILE MISSING: {p}")
        sys.exit(1)
    if p.stat().st_size == 0:
        print(f"REQUIRED FILE EMPTY: {p}")
        sys.exit(1)
    return p


def normalize_name(name: str) -> str:
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def detect_column(columns, aliases, required=True, label="column"):
    normalized = {normalize_name(c): c for c in columns}
    for alias in aliases:
        key = normalize_name(alias)
        if key in normalized:
            return normalized[key]
    for alias in aliases:
        key = normalize_name(alias)
        matches = [c for c in columns if key in normalize_name(c)]
        if matches:
            return matches[0]
    if required:
        print(f"Could not detect {label}. Tried aliases: {aliases}")
        print("Available columns:")
        for c in columns:
            print(f"  {c}")
        sys.exit(1)
    return None


def read_csv_required(path: str | Path, **kwargs) -> pd.DataFrame:
    p = require_file(path)
    try:
        return pd.read_csv(p, **kwargs)
    except Exception as exc:
        print(f"FAILED TO READ CSV: {p}")
        print(repr(exc))
        sys.exit(1)


def write_parquet(df: pd.DataFrame, path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        df.to_parquet(p, index=False, engine="pyarrow")
    except Exception as exc:
        print(f"FAILED TO WRITE PARQUET WITH PYARROW: {p}")
        print(repr(exc))
        sys.exit(1)


def to_numeric(series):
    return pd.to_numeric(series, errors="coerce")


def nonnegative(values, fill=0.0):
    arr = np.asarray(values, dtype=float)
    arr = np.where(np.isfinite(arr), arr, fill)
    return np.maximum(arr, 0.0)

