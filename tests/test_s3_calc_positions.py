import concurrent.futures
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

import core.s2_gen_strategies as s2
import core.s3_calc_positions as s3


def _bars(n=40, start="2026-01-05"):
    times = pd.date_range(start, periods=n, freq="5min", tz="UTC")
    close = 100 + np.cumsum(np.random.RandomState(0).randn(n) * 0.01)
    return pd.DataFrame({
        "time_utc": times,
        "open": close,
        "high": close + 0.02,
        "low": close - 0.02,
        "close": close,
        "rsi14": np.tile([10, 90], n // 2),  # alternates buy/sell zone
    })


STRATEGY_SRC = '''
import pandas as pd

KIND = "rsi_zone"

def apply_entry_flag(df, params):
    df = df.copy()
    df["entry_flag"] = (df["rsi14"] <= 20).astype(int)
    df["buy_sell"] = df["entry_flag"].map({1: "BUY", 0: ""})
    return df

PARAMS = {"rsi_period": 14}
'''


# Guarantee: S3 _filter_recent_months returns the most recent n items from the end of the list of monthly files.
# Guarantee: S3 _filter_recent_months returns all items if n is greater than or equal to the total number.
def test_filter_recent_months_keeps_last_n():
    files = [Path(f"{i}.parquet") for i in range(5)]
    assert s3._filter_recent_months(files, 2) == files[-2:]
    assert s3._filter_recent_months(files, 10) == files


# Guarantee: S3 _load_ban_set returns an empty set if the file does not exist, and prints a message containing not found.
def test_load_ban_set_missing_file_returns_empty(tmp_path, capsys):
    result = s3._load_ban_set(str(tmp_path / "nope.yaml"))
    assert result == set()
    assert "not found" in capsys.readouterr().out


# Guarantee: S3 _load_ban_set returns an empty set for None and for an empty string.
def test_load_ban_set_no_path_returns_empty():
    assert s3._load_ban_set(None) == set()
    assert s3._load_ban_set("") == set()


# Guarantee: S3 _load_ban_set reads each row of entries in the Ban yaml as a pair of id (or tid) and slug.
# Guarantee: S3 _load_ban_set ignores rows without slug.
def test_load_ban_set_parses_entries(tmp_path):
    ban_path = tmp_path / "ban.yaml"
    ban_path.write_text(yaml.dump({
        "entries": [
            {"id": "rsi_zone", "slug": "a"},
            {"tid": "rsi_zone", "slug": "b"},
            {"id": "rsi_zone"},  # missing slug -> ignored
        ]
    }))
    result = s3._load_ban_set(str(ban_path))
    assert result == {("rsi_zone", "a"), ("rsi_zone", "b")}


# Guarantee: S3 _add_session_column fills the session column with empty strings if there is no time_utc column.
def test_add_session_column_without_time_utc_is_empty_string():
    df = pd.DataFrame({"close": [1.0, 2.0]})
    out = s3._add_session_column(df)
    assert (out["session"] == "").all()


# Guarantee: S3 _add_session_column puts TYO or LON in the session column according to the time of time_utc.
def test_add_session_column_assigns_expected_sessions():
    times = pd.to_datetime(["2026-01-05T03:00:00Z", "2026-01-05T10:00:00Z"])
    df = pd.DataFrame({"time_utc": times})
    out = s3._add_session_column(df)
    assert list(out["session"]) == ["TYO", "LON"]


# Guarantee: S3 _out_path builds the path <root>/<kind>/<slug>/year=<year>/<MM>.parquet.
# Guarantee: S3 _parse_year_month extracts an integer tuple (year, month) from a year=<year>/<MM>.parquet path.
def test_out_path_and_parse_year_month_roundtrip(tmp_path):
    out = s3._out_path(tmp_path, "rsi_zone", "a20", 2026, 3)
    assert out == tmp_path / "rsi_zone" / "a20" / "year=2026" / "03.parquet"
    assert s3._parse_year_month(Path("root/year=2026/03.parquet")) == (2026, 3)


# Guarantee: S3 _jobs uses a numeric string as that number of jobs.
# Guarantee: S3 _jobs returns a number of jobs of 1 or more for "auto".
# Guarantee: S3 _jobs returns a number of jobs of 1 or more without raising an exception even for a non-numeric string.
def test_jobs_auto_and_explicit_and_invalid(monkeypatch):
    monkeypatch.delenv("ENTRY_JOBS", raising=False)
    assert s3._jobs("auto") >= 1
    assert s3._jobs("4") == 4
    assert s3._jobs("not-a-number") >= 1  # falls back to cpu_count


# Guarantee: S3 _process_strategy_month writes to the output file only the rows of the strategy result where entry_flag is set.
def test_process_strategy_month_writes_only_entry_flag_rows(tmp_path):
    strategy_path = tmp_path / "a20.py"
    strategy_path.write_text(STRATEGY_SRC)
    parquet_path = tmp_path / "01.parquet"
    _bars().to_parquet(parquet_path, index=False)
    out_path = tmp_path / "out.parquet"

    wrote = s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=0)
    assert wrote is True

    result = pd.read_parquet(out_path)
    assert (result["entry_flag"] == 1).all()
    assert set(result["side"]) <= {"BUY"}


# Guarantee: S3 _process_strategy_month, when entry_interval_min is specified, keeps only bars whose minute is a multiple of it.
def test_process_strategy_month_entry_interval_filters_minutes(tmp_path):
    strategy_path = tmp_path / "a20.py"
    strategy_path.write_text(STRATEGY_SRC)
    parquet_path = tmp_path / "01.parquet"
    _bars().to_parquet(parquet_path, index=False)
    out_path = tmp_path / "out.parquet"

    # entry_interval_min=30 keeps only bars whose minute is a multiple of 30
    wrote = s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=30)
    if wrote:
        result = pd.read_parquet(out_path)
        assert (result["time_utc"].dt.minute % 30 == 0).all()


# Guarantee: S3 _process_strategy_month skips the computation and returns False if the output is newer than the inputs and the entry_interval_min used to create the output is the same as the current one.
def test_process_strategy_month_skips_when_output_is_fresh(tmp_path):
    strategy_path = tmp_path / "a20.py"
    strategy_path.write_text(STRATEGY_SRC)
    parquet_path = tmp_path / "01.parquet"
    _bars().to_parquet(parquet_path, index=False)
    out_path = tmp_path / "out.parquet"

    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=0) is True
    # second call: out_path mtime >= inputs -> should be skipped (returns False)
    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=0) is False


def _fresh_inputs(tmp_path):
    strategy_path = tmp_path / "a20.py"
    strategy_path.write_text(STRATEGY_SRC)
    parquet_path = tmp_path / "01.parquet"
    # Use a strategy whose entry_flag is set on every 5-minute bar, so that the interval makes a difference in the output
    df = _bars()
    df["rsi14"] = 10
    df.to_parquet(parquet_path, index=False)
    return strategy_path, parquet_path, tmp_path / "out.parquet"


# Guarantee: S3 _process_strategy_month, when entry_interval_min is specified, keeps only bars whose minute is a multiple of it.
# Guarantee: S3 _process_strategy_month skips the computation and returns False if the output is newer than the inputs and the entry_interval_min used to create the output is the same as the current one.
# Guarantee: S3 _process_strategy_month recomputes if the entry_interval_min used to create the output differs from the current one, even if the output is newer than the inputs.
def test_process_strategy_month_recomputes_when_entry_interval_changes(tmp_path):
    strategy_path, parquet_path, out_path = _fresh_inputs(tmp_path)

    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=5) is True
    n_5 = len(pd.read_parquet(out_path))

    # The output is newer than the input, but it was made with a different interval, so it is recalculated
    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=30) is True
    result = pd.read_parquet(out_path)
    assert len(result) < n_5
    assert (result["time_utc"].dt.minute % 30 == 0).all()

    # With the same interval it is skipped
    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=30) is False


# Guarantee: S3 _process_strategy_month recomputes an output that does not record the entry_interval_min used to create it.
def test_process_strategy_month_recomputes_output_without_recorded_interval(tmp_path):
    strategy_path, parquet_path, out_path = _fresh_inputs(tmp_path)
    # Output that did not keep the interval it was made with
    pd.DataFrame({"time_utc": [pd.Timestamp("2026-01-05", tz="UTC")], "entry_flag": [1]}).to_parquet(
        out_path, index=False
    )

    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=30) is True
    assert len(pd.read_parquet(out_path)) > 1


# Guarantee: S3 _process_strategy_month deletes the previously created output if not a single entry remains after recomputing.
def test_process_strategy_month_removes_stale_output_when_no_entry_remains(tmp_path):
    strategy_path, parquet_path, out_path = _fresh_inputs(tmp_path)
    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=5) is True

    # When the strategy is changed so that no entry occurs, the output made with the previous arguments disappears
    # Change the length of the replacement. With the same length, mtime and size are the same and the old .pyc is read
    strategy_path.write_text(STRATEGY_SRC.replace("<= 20", "<= -1000"))
    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=30) is False
    assert not out_path.exists()


# Guarantee: S3 _process_strategy_month does not corrupt the existing output even if an exception occurs during writing.
def test_process_strategy_month_write_failure_leaves_existing_output_untouched(monkeypatch, tmp_path):
    strategy_path, parquet_path, out_path = _fresh_inputs(tmp_path)
    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=5) is True
    original = out_path.read_bytes()

    import pyarrow.parquet as pq
    monkeypatch.setattr(pq, "write_table", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))

    assert s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=30) is False
    assert out_path.read_bytes() == original


# Guarantee: S3 _process_strategy_month writes an output with the 3 columns entry_flag, buy_sell and trend_dir also for a strategy generated from the bundled strategies_md/oscillator/rsi_zone/template.py.
def test_process_strategy_month_honors_real_rsi_zone_template_contract(monkeypatch, tmp_path):
    """When the real strategies_md/oscillator/rsi_zone/template.py is generated by S2 and passed through S3,
    it meets the 3-column contract of apply_entry_flag (entry_flag/buy_sell/trend_dir, CLAUDE.md)."""
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s2.main()

    strategy_path = tmp_path / "strategies" / "rsi_zone" / "distance_from_mid20_rsi_period14.py"
    assert strategy_path.exists()

    # rsi14: distance_from_mid=20 -> upper=70(SELL zone), lower=30(BUY zone)
    times = pd.date_range("2026-01-05", periods=6, freq="5min", tz="UTC")
    df = pd.DataFrame({
        "time_utc": times,
        "open": [100.0] * 6, "high": [100.05] * 6, "low": [99.95] * 6, "close": [100.0] * 6,
        "rsi14": [90, 90, 50, 50, 10, 10],
    })
    parquet_path = tmp_path / "bars.parquet"
    df.to_parquet(parquet_path, index=False)
    out_path = tmp_path / "out.parquet"

    wrote = s3._process_strategy_month(strategy_path, parquet_path, out_path, entry_interval_min=0)
    assert wrote is True

    result = pd.read_parquet(out_path)
    assert set(result.columns) >= {"entry_flag", "buy_sell", "trend_dir"}
    assert (result["entry_flag"] == 1).all()
    assert set(result["buy_sell"]) == {"SELL", "BUY"}
    assert (result.loc[result["buy_sell"] == "SELL", "trend_dir"] == "UP").all()
    assert (result.loc[result["buy_sell"] == "BUY", "trend_dir"] == "DOWN").all()


# Guarantee: S3 run writes positions/<kind>/<slug>/year=<year>/<MM>.parquet for each target month and strategy.
def test_run_end_to_end_writes_positions(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    monkeypatch.setenv("ENTRY_INTERVAL_MIN", "0")
    # Avoid real subprocess/spawn overhead & pickling friction in the sandbox.
    monkeypatch.setattr(s3.concurrent.futures, "ProcessPoolExecutor", concurrent.futures.ThreadPoolExecutor)

    parquet_root = tmp_path / "parquet_data"
    (parquet_root / "year=2026").mkdir(parents=True)
    _bars().to_parquet(parquet_root / "year=2026" / "01.parquet", index=False)

    strategies_root = tmp_path / "strategies" / "rsi_zone"
    strategies_root.mkdir(parents=True)
    (strategies_root / "a20.py").write_text(STRATEGY_SRC)

    args = s3.argparse.Namespace(months_limit=None, ban_file=None, jobs="1", entry_interval=0)
    s3.run(args)

    out_path = tmp_path / "positions" / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    assert out_path.exists()
    result = pd.read_parquet(out_path)
    assert (result["entry_flag"] == 1).all()


def _setup_s3_run(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    monkeypatch.setenv("ENTRY_INTERVAL_MIN", "0")
    monkeypatch.delenv("S3_BAN_FILE", raising=False)
    monkeypatch.setattr(s3.concurrent.futures, "ProcessPoolExecutor", concurrent.futures.ThreadPoolExecutor)

    parquet_root = tmp_path / "parquet_data"
    (parquet_root / "year=2026").mkdir(parents=True)
    _bars().to_parquet(parquet_root / "year=2026" / "01.parquet", index=False)

    strategies_root = tmp_path / "strategies" / "rsi_zone"
    strategies_root.mkdir(parents=True)
    (strategies_root / "a20.py").write_text(STRATEGY_SRC)


# Guarantee: S3 run does not apply a Ban file automatically even if there is one in ban/.
def test_run_does_not_auto_apply_latest_ban_file(monkeypatch, tmp_path):
    _setup_s3_run(monkeypatch, tmp_path)
    ban_dir = tmp_path / "ban"
    ban_dir.mkdir()
    (ban_dir / "entry_ban_all_20260101_0000.yaml").write_text(
        yaml.dump({"entries": [{"id": "rsi_zone", "slug": "a20"}]})
    )

    s3.run(s3.argparse.Namespace(months_limit=None, ban_file=None, jobs="1", entry_interval=0))

    assert (tmp_path / "positions" / "rsi_zone" / "a20" / "year=2026" / "01.parquet").exists()


# Guarantee: S3 run does not compute the strategies of a Ban file specified explicitly with --ban-file.
def test_run_applies_explicit_ban_file(monkeypatch, tmp_path):
    _setup_s3_run(monkeypatch, tmp_path)
    ban_path = tmp_path / "my_ban.yaml"
    ban_path.write_text(yaml.dump({"entries": [{"id": "rsi_zone", "slug": "a20"}]}))

    s3.run(s3.argparse.Namespace(months_limit=None, ban_file=str(ban_path), jobs="1", entry_interval=0))

    assert not (tmp_path / "positions" / "rsi_zone" / "a20").exists()


# Guarantee: S3 _add_session_column puts NYC for the NYC time range.
def test_add_session_column_assigns_nyc():
    df = pd.DataFrame({"time_utc": pd.to_datetime(["2026-01-05T14:00:00Z"])})
    out = s3._add_session_column(df)
    assert list(out["session"]) == ["NYC"]


# Guarantee: S3 _jobs returns the CPU count when unspecified and when the value is not numeric.
def test_jobs_unset_and_invalid_return_cpu_count(monkeypatch):
    monkeypatch.delenv("ENTRY_JOBS", raising=False)
    monkeypatch.setattr(s3.os, "cpu_count", lambda: 7)
    assert s3._jobs() == 7
    assert s3._jobs("not-a-number") == 7


# Guarantee: S3 run reflects the entry_interval setting.
def test_run_applies_entry_interval(monkeypatch, tmp_path):
    _setup_s3_run(monkeypatch, tmp_path)
    s3.run(s3.argparse.Namespace(months_limit=None, ban_file=None, jobs="1", entry_interval=30))
    out_path = tmp_path / "positions" / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    result = pd.read_parquet(out_path)
    assert len(result) > 0
    assert (pd.to_datetime(result["time_utc"]).dt.minute % 30 == 0).all()


# Guarantee: S3 run applies the Ban file specified by the environment variable S3_BAN_FILE.
def test_run_applies_ban_file_from_env(monkeypatch, tmp_path):
    _setup_s3_run(monkeypatch, tmp_path)
    ban_path = tmp_path / "env_ban.yaml"
    ban_path.write_text(yaml.dump({"entries": [{"id": "rsi_zone", "slug": "a20"}]}))
    monkeypatch.setenv("S3_BAN_FILE", str(ban_path))

    s3.run(s3.argparse.Namespace(months_limit=None, ban_file=None, jobs="1", entry_interval=0))

    assert not (tmp_path / "positions" / "rsi_zone" / "a20").exists()
