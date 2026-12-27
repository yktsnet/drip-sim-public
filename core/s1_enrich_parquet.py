"""
core/s1_enrich_parquet.py (S1c): bake features into Parquet in advance

- Appends only the missing columns among those listed under precompute in import/feature_registry.yaml, and replaces the file atomically
- Fails, naming the column, if the registry lists one that compute_all does not calculate
- Skips months that already have all columns (idempotent)
- Output: files=N added_total=N
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.env_paths import get_import_root, get_parquet_root
from lib.feature_registry import _row_name, precompute_specs
from lib.features import compute_all


class RegistryMismatch(ValueError):
    """The registry's precompute list has columns that compute_all does not calculate."""


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="S1c: bake feature columns into parquet in advance")
    p.add_argument("--year", default=None, help="process only this year (env: YEAR_ONLY, default: all years)")
    return p.parse_args()


def _load_parquet(path: Path) -> pd.DataFrame | None:
    try:
        df = pd.read_parquet(path)
        if "close" not in df.columns:
            print(f"skip {path}: missing close column", flush=True)
            return None
        return df
    except Exception as e:
        print(f"skip {path}: {e}", flush=True)
        return None


def registry_columns() -> list[str]:
    """Names of the columns to bake in. The precompute list in import/feature_registry.yaml is the single source of truth."""
    specs = precompute_specs(get_import_root() / "feature_registry.yaml")
    return [n for n in (_row_name(r) for r in specs) if n]


def _enrich_file(path: Path, columns: list[str] | None = None) -> int:
    """Append the missing registry columns and replace the file atomically. Returns the number of columns added."""
    if columns is None:
        columns = registry_columns()
    df = _load_parquet(path)
    if df is None:
        return 0

    # Normalize time_utc to datetime (int64 ms is also accepted)
    if "time_utc" in df.columns:
        if pd.api.types.is_integer_dtype(df["time_utc"]):
            df["time_utc"] = pd.to_datetime(df["time_utc"], unit="ms", utc=True)

    all_cols = compute_all(df)

    unknown = [c for c in columns if c not in all_cols]
    if unknown:
        raise RegistryMismatch(
            "feature_registry.yaml precompute has columns that compute_all does not "
            "produce: " + ", ".join(unknown)
        )

    missing = {c: all_cols[c] for c in columns if c not in df.columns}
    if not missing:
        return 0

    new_df = pd.concat([df, pd.DataFrame(missing, index=df.index)], axis=1)
    df = new_df

    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)
    return len(missing)


def main(args: argparse.Namespace | None = None) -> None:
    if args is None:
        args = parse_args()

    parquet_root = get_parquet_root()
    paths = sorted(parquet_root.rglob("*.parquet"))
    # Skip files with the cal_ prefix (a bt/ convention)
    paths = [p for p in paths if not p.name.startswith("cal_")]

    year_only = args.year or os.environ.get("YEAR_ONLY", "").strip()
    if year_only:
        paths = [p for p in paths if f"year={year_only}" in str(p)]

    columns = registry_columns()
    total_added = 0
    for path in paths:
        try:
            added = _enrich_file(path, columns)
        except RegistryMismatch as e:
            print(f"s1c: {e}", file=sys.stderr, flush=True)
            sys.exit(1)
        if added:
            print(f"enriched {path}: added {added} cols", flush=True)
        total_added += added

    print(f"files={len(paths)} added_total={total_added}", flush=True)


if __name__ == "__main__":
    main()
