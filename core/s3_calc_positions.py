"""
S3: entry and position calculation
strategies/<tid>/<slug>.py → parquet_data/positions/<tid>/<slug>/<year>/<mm>.parquet

Environment variables:
  S3_MONTHS_LIMIT=N   : process only the latest N months (not set = whole period)
  S3_BAN_FILE=path    : path of the Ban list YAML (not set = no Ban)
  ENTRY_JOBS          : parallelism (a number or auto)
  ENTRY_INTERVAL_MIN  : entry interval (minutes). Keeps entry_flag only when the minute of the bar is a multiple of it
                        (not set = 30, a default that assumes a judgment interval close to live operation.
                        With 5, every 5-minute bar can be an entry)
"""

import argparse
import concurrent.futures
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Optional

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

current_dir = Path(__file__).resolve().parent
sys.path.append(str(current_dir.parent))

from lib.env_paths import (
    ensure_dirs,
    get_parquet_root,
    get_strategies_root,
)
from lib.session_util import decide_session


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="S3: apply strategies to parquet and calculate entries")
    p.add_argument("--months-limit", type=int, default=None, help="process only the latest N months (env: S3_MONTHS_LIMIT, default: whole period)")
    p.add_argument("--ban-file", default=None, help="path of the Ban list YAML (env: S3_BAN_FILE, default: no Ban)")
    p.add_argument("--jobs", default=None, help="parallelism, a number or auto (env: ENTRY_JOBS, default: auto)")
    p.add_argument(
        "--entry-interval",
        type=int,
        default=None,
        help="entry interval (minutes). Entries are allowed only when the minute of the bar is a multiple of it (env: ENTRY_INTERVAL_MIN, default: 30)",
    )
    return p.parse_args()


_SESSION_PARAMS = {
    "SESS_TYO": "00:00-07:00",
    "SESS_LON": "07:00-13:00",
    "SESS_NYC": "13:00-17:00",
}


def _load_ban_set(ban_file: Optional[str]) -> set:
    """Load the Ban list YAML and return a set of (tid, slug)."""
    if not ban_file:
        return set()
    path = Path(ban_file)
    if not path.exists():
        print(f"s3: ban file not found: {path}", flush=True)
        return set()
    try:
        import yaml

        with open(path) as f:
            data = yaml.safe_load(f)
        pairs = set()
        for item in (data.get("entries") if isinstance(data, dict) else data) or []:
            tid = item.get("id") or item.get("tid")
            slug = item.get("slug")
            if tid and slug:
                pairs.add((tid, slug))
        print(f"s3: loaded {len(pairs)} ban pairs from {path}", flush=True)
        return pairs
    except Exception as e:
        print(f"s3: failed to load ban file: {e}", flush=True)
        return set()


def _filter_recent_months(parquet_files: list, n: int) -> list:
    """Return only the Parquet files of the latest N months."""
    return parquet_files[-n:] if n < len(parquet_files) else parquet_files


def _load_strategy(path: Path):
    spec = importlib.util.spec_from_file_location("_strat", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _list_parquet_files(parquet_root: Path) -> list[Path]:
    files = sorted(parquet_root.glob("year=*/*.parquet"))
    return files


def _parse_year_month(parquet_path: Path) -> tuple[int, int]:
    year = int(parquet_path.parent.name.split("=")[1])
    month = int(parquet_path.stem)
    return year, month


def _add_session_column(df: pd.DataFrame) -> pd.DataFrame:
    if "time_utc" not in df.columns:
        df["session"] = ""
        return df

    def _sess(ts) -> str:
        try:
            t = pd.Timestamp(ts)
            return decide_session(t, _SESSION_PARAMS)
        except Exception:
            return ""

    df["session"] = df["time_utc"].map(_sess)
    return df


# Key that keeps "the arguments it was made with" in the output parquet. S5 and S6 keep their own arguments the same way.
META_PREFIX = "drip_sim."
META_KEY_S3 = META_PREFIX + "s3"


def read_meta(path: Path) -> dict:
    """Take only the drip_sim.* keys out of the parquet schema metadata. Empty if it cannot be read."""
    try:
        md = pq.read_schema(path).metadata or {}
    except Exception:
        return {}
    out = {}
    for k, v in md.items():
        key = k.decode()
        if key.startswith(META_PREFIX):
            try:
                out[key] = json.loads(v)
            except Exception:
                continue
    return out


def write_parquet_atomic(df: pd.DataFrame, path: Path, meta: dict) -> None:
    """Write to `.tmp`, then replace. meta is {key: JSON-serializable value}, embedded in the schema."""
    table = pa.Table.from_pandas(df, preserve_index=False)
    md = dict(table.schema.metadata or {})
    for k, v in meta.items():
        md[k.encode()] = json.dumps(v, sort_keys=True).encode()
    table = table.replace_schema_metadata(md)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp)
    os.replace(tmp, path)


def _out_path(positions_root: Path, tid: str, slug: str, year: int, month: int) -> Path:
    return positions_root / tid / slug / f"year={year}" / f"{month:02d}.parquet"


def compute_entries(mod, df: pd.DataFrame, entry_interval_min: int) -> Optional[pd.DataFrame]:
    """Apply the strategy to all bars of the month and return only the bars with an entry, with side and session.
    Split out so that S3 itself and the monthly sim go through the same steps. None if there is no entry."""
    if df.empty:
        return None

    result = mod.apply_entry_flag(df.copy(), getattr(mod, "PARAMS", {}))
    if result is None or result.empty:
        return None

    if "entry_flag" not in result.columns:
        result["entry_flag"] = 0
    result["entry_flag"] = (
        pd.to_numeric(result["entry_flag"], errors="coerce").fillna(0).astype(int)
    )

    if "buy_sell" in result.columns:
        s = result["buy_sell"].astype("string")
        result["side"] = s.where(s.isin(["BUY", "SELL"]), "")
    elif "side" in result.columns:
        s = result["side"].astype("string")
        result["side"] = s.where(s.isin(["BUY", "SELL"]), "")
    else:
        result["side"] = ""

    result = _add_session_column(result)
    result = result[result["entry_flag"] == 1].copy()
    if result.empty:
        return None

    if entry_interval_min > 0:
        minute = pd.to_datetime(result["time_utc"], utc=True, errors="coerce").dt.minute
        result = result[(minute % entry_interval_min) == 0].copy()
        if result.empty:
            return None

    return result


def _process_strategy_month(
    strategy_path: Path,
    parquet_path: Path,
    out_path: Path,
    entry_interval_min: int,
) -> bool:
    params = {"entry_interval_min": entry_interval_min}
    if out_path.exists():
        in_mtime = max(strategy_path.stat().st_mtime, parquet_path.stat().st_mtime)
        fresh = out_path.stat().st_mtime >= in_mtime
        # Old output that did not keep the arguments has empty meta, so it counts as different arguments and is rebuilt
        if fresh and read_meta(out_path).get(META_KEY_S3) == params:
            return False

    try:
        mod = _load_strategy(strategy_path)
        result = compute_entries(mod, pd.read_parquet(parquet_path), entry_interval_min)
        if result is None:
            # If output made with old arguments remained, later stages would read it as the result of this run
            out_path.unlink(missing_ok=True)
            return False

        write_parquet_atomic(result, out_path, {META_KEY_S3: params})
        return True

    except Exception as e:
        print(f"  ERROR {strategy_path.name} {parquet_path.name}: {e}", flush=True)
        return False


def _process_strategy(
    strategy_path: Path,
    parquet_files: list[Path],
    positions_root: Path,
    entry_interval_min: int,
) -> tuple[int, int]:
    try:
        mod = _load_strategy(strategy_path)
    except Exception as e:
        print(f"  LOAD ERROR {strategy_path}: {e}", flush=True)
        return 0, len(parquet_files)

    tid = strategy_path.parent.name
    slug = strategy_path.stem
    wrote = 0
    skipped = 0

    for pq in parquet_files:
        year, month = _parse_year_month(pq)
        out = _out_path(positions_root, tid, slug, year, month)
        if _process_strategy_month(strategy_path, pq, out, entry_interval_min):
            wrote += 1
        else:
            skipped += 1

    return wrote, skipped


def _jobs(raw: str | None = None) -> int:
    v = (raw if raw is not None else os.environ.get("ENTRY_JOBS", "auto")).strip().lower()
    if v in ("", "auto"):
        return os.cpu_count() or 1
    try:
        return max(1, int(v))
    except Exception:
        return os.cpu_count() or 1


def run(args: argparse.Namespace | None = None) -> None:
    if args is None:
        args = parse_args()

    ensure_dirs()

    parquet_root = get_parquet_root()
    strategies_root = get_strategies_root()
    positions_root = parquet_root.parent / "positions"

    parquet_files = _list_parquet_files(parquet_root)
    if not parquet_files:
        print("s3: no parquet files found", flush=True)
        return

    # Limit to the latest N months
    months_limit = str(args.months_limit) if args.months_limit is not None else os.environ.get("S3_MONTHS_LIMIT", "").strip()
    if months_limit:
        try:
            n = int(months_limit)
            parquet_files = _filter_recent_months(parquet_files, n)
            print(
                f"s3: limited to {len(parquet_files)} months (S3_MONTHS_LIMIT={n})",
                flush=True,
            )
        except ValueError:
            pass

    # Ban list
    ban_file = args.ban_file or os.environ.get("S3_BAN_FILE", "").strip()
    ban_set = _load_ban_set(ban_file if ban_file else None)

    strategy_files = sorted(strategies_root.glob("*/*.py"))
    if not strategy_files:
        print("s3: no strategy files found", flush=True)
        return

    # Exclude banned strategies
    if ban_set:
        before = len(strategy_files)
        strategy_files = [
            sp for sp in strategy_files if (sp.parent.name, sp.stem) not in ban_set
        ]
        print(
            f"s3: {before - len(strategy_files)} strategies banned, {len(strategy_files)} remain",
            flush=True,
        )

    jobs = _jobs(args.jobs)
    entry_interval_min = (
        args.entry_interval
        if args.entry_interval is not None
        else int(os.environ.get("ENTRY_INTERVAL_MIN", "30"))
    )
    print(
        f"s3: strategies={len(strategy_files)} months={len(parquet_files)} jobs={jobs} "
        f"entry_interval_min={entry_interval_min}",
        flush=True,
    )

    total_wrote = 0
    total_skipped = 0
    total_errors = 0

    with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as ex:
        futures = {
            ex.submit(
                _process_strategy, sp, parquet_files, positions_root, entry_interval_min
            ): sp
            for sp in strategy_files
        }
        for fut in concurrent.futures.as_completed(futures):
            sp = futures[fut]
            try:
                wrote, skipped = fut.result()
                total_wrote += wrote
                total_skipped += skipped
            except Exception as e:
                print(f"  FATAL {sp}: {e}", flush=True)
                total_errors += 1

    print(
        f"s3 done: wrote={total_wrote} skipped={total_skipped} errors={total_errors}",
        flush=True,
    )


if __name__ == "__main__":
    run()
