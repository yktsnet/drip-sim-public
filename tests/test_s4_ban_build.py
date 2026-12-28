from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

import core.s4_ban_build as s4


# Guarantee: S4 _jaccard returns 1.0 if both are empty sets.
def test_jaccard_both_empty_is_1():
    assert s4._jaccard(set(), set()) == 1.0


# Guarantee: S4 _jaccard returns 0.0 if only one is an empty set.
def test_jaccard_one_empty_is_0():
    assert s4._jaccard({1, 2}, set()) == 0.0


# Guarantee: S4 _jaccard otherwise returns the size of the intersection divided by the size of the union.
def test_jaccard_partial_overlap():
    assert s4._jaccard({1, 2, 3}, {2, 3, 4}) == 2 / 4


# Guarantee: S4 _jaccard_dedup removes, as a duplicate, the later key of a pair whose similarity exceeds the threshold.
def test_jaccard_dedup_removes_near_duplicate_later_key():
    ts = {
        "a": {1, 2, 3, 4},
        "b": {1, 2, 3, 5},  # jaccard=3/5=0.6 with a
        "c": {10, 11},       # unrelated
    }
    survivors, removed = s4._jaccard_dedup(ts, thr=0.5)
    assert survivors == ["a", "c"]
    assert removed == ["b"]


# Guarantee: S4 _jaccard_dedup keeps all pairs whose similarity is below the threshold.
def test_jaccard_dedup_below_threshold_keeps_all():
    ts = {"a": {1, 2}, "b": {3, 4}}
    survivors, removed = s4._jaccard_dedup(ts, thr=0.5)
    assert survivors == ["a", "b"]
    assert removed == []


# Guarantee: S4 _parse_year_month extracts an integer tuple (year, month) from a year=YYYY/MM.parquet path.
def test_parse_year_month():
    assert s4._parse_year_month(Path("root/year=2026/03.parquet")) == (2026, 3)


# Guarantee: S4 _bars_in_window counts the bars from UTC 0:00 inclusive to before 17:00.
def test_bars_in_window_counts_hours_in_range(tmp_path):
    times = pd.to_datetime([
        "2026-01-05T05:00:00Z", "2026-01-05T16:00:00Z", "2026-01-05T18:00:00Z",
    ])
    path = tmp_path / "01.parquet"
    pd.DataFrame({"time_utc": times}).to_parquet(path, index=False)
    assert s4._bars_in_window(path) == 2  # 05:00 and 16:00 fall within [0,17)


# Guarantee: S4 _bars_in_window returns 0 if the file does not exist.
def test_bars_in_window_missing_file_returns_zero(tmp_path):
    assert s4._bars_in_window(tmp_path / "nope.parquet") == 0


def _write_positions(root, tid, slug, year, month, entry_times):
    d = root / tid / slug / f"year={year}"
    d.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame({
        "time_utc": pd.to_datetime(entry_times),
        "entry_flag": [1] * len(entry_times),
    })
    df.to_parquet(d / f"{month:02d}.parquet", index=False)


# Guarantee: S4 run writes a strategy whose entry rate is below min_rate to the Ban yaml with reason: low_rate.
# Guarantee: S4 run does not Ban a strategy whose entry rate is within min_rate to max_rate.
def test_run_bans_low_rate_strategy_and_keeps_normal_one(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    # 100 bars within the 00:00-17:00 window
    times = pd.date_range("2026-01-05", periods=100, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    # low_rate: only 1 entry out of many bars -> rate below min_rate
    _write_positions(positions_root, "rsi_zone", "low", 2026, 1, ["2026-01-05T01:00:00Z"])
    # ok: 30 entries -> healthy rate
    ok_times = pd.date_range("2026-01-05", periods=30, freq="10min", tz="UTC")
    _write_positions(positions_root, "rsi_zone", "ok", 2026, 1, ok_times)

    s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.99, dry_run=False)

    out = capsys.readouterr().out
    assert "rate_ban=1" in out

    ban_dir = tmp_path / "ban"
    ban_files = list(ban_dir.glob("entry_ban_all_*.yaml"))
    assert len(ban_files) == 1
    doc = yaml.safe_load(ban_files[0].read_text())
    reasons = {e["slug"]: e["reason"] for e in doc["entries"]}
    assert reasons.get("low") == "low_rate"
    assert "ok" not in reasons


# Guarantee: S4 run does not write the Ban yaml if dry_run=True.
def test_run_dry_run_does_not_write_ban_file(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=50, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    ok_times = pd.date_range("2026-01-05", periods=20, freq="10min", tz="UTC")
    _write_positions(positions_root, "rsi_zone", "ok", 2026, 1, ok_times)

    s4.run(months=1, min_rate=0.01, max_rate=0.9, jaccard_thr=0.99, dry_run=True)

    assert not (tmp_path / "ban").exists()


# Guarantee: S4 run prints a message containing no parquet files found if there is not a single parquet file.
def test_run_no_parquet_files_prints_message(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s4.run(months=1, min_rate=0.01, max_rate=0.9, jaccard_thr=0.99, dry_run=False)
    assert "no parquet files found" in capsys.readouterr().out


# Guarantee: S4 run prints a message containing positions/ not found if positions/ does not exist.
def test_run_no_positions_dir_prints_message(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=10, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    s4.run(months=1, min_rate=0.01, max_rate=0.9, jaccard_thr=0.99, dry_run=False)
    assert "positions/ not found" in capsys.readouterr().out


# Guarantee: S4 run writes a strategy whose entry rate exceeds max_rate to the Ban yaml with reason: high_rate.
def test_run_bans_high_rate_strategy(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    # 100 bars within the 00:00-17:00 window
    times = pd.date_range("2026-01-05", periods=100, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    # busy: 95 entries out of 100 bars -> rate=0.95 exceeds max_rate=0.9
    busy_times = pd.date_range("2026-01-05", periods=95, freq="5min", tz="UTC")
    _write_positions(positions_root, "rsi_zone", "busy", 2026, 1, busy_times)

    s4.run(months=1, min_rate=0.01, max_rate=0.9, jaccard_thr=0.99, dry_run=False)

    ban_dir = tmp_path / "ban"
    doc = yaml.safe_load(next(ban_dir.glob("entry_ban_all_*.yaml")).read_text())
    reasons = {e["slug"]: e["reason"] for e in doc["entries"]}
    assert reasons.get("busy") == "high_rate"


# Guarantee: S4 run writes a strategy with 0 bars in the target months to the Ban yaml with reason: no_data.
def test_run_bans_no_data_strategy_when_bars_in_window_is_zero(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    # all bars fall outside the 00:00-17:00 window -> bars_in_window == 0
    times = pd.date_range("2026-01-05T18:00", periods=10, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    _write_positions(positions_root, "rsi_zone", "silent", 2026, 1, ["2026-01-05T18:05:00Z"])

    s4.run(months=1, min_rate=0.01, max_rate=0.9, jaccard_thr=0.99, dry_run=False)

    ban_dir = tmp_path / "ban"
    doc = yaml.safe_load(next(ban_dir.glob("entry_ban_all_*.yaml")).read_text())
    reasons = {e["slug"]: e["reason"] for e in doc["entries"]}
    assert reasons.get("silent") == "no_data"


# Guarantee: Of two strategies with overlapping entry times, S4 run writes the later one to the Ban yaml with reason: jaccard_dedup, and does not Ban the earlier one.
def test_run_jaccard_dedup_bans_near_duplicate_strategy(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=100, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    # dup_a and dup_b fire on the exact same timestamps -> jaccard == 1.0
    shared_times = pd.date_range("2026-01-05", periods=30, freq="10min", tz="UTC")
    _write_positions(positions_root, "rsi_zone", "dup_a", 2026, 1, shared_times)
    _write_positions(positions_root, "rsi_zone", "dup_b", 2026, 1, shared_times)

    s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.5, dry_run=False)

    ban_dir = tmp_path / "ban"
    doc = yaml.safe_load(next(ban_dir.glob("entry_ban_all_*.yaml")).read_text())
    reasons = {e["slug"]: e["reason"] for e in doc["entries"]}
    assert reasons.get("dup_b") == "jaccard_dedup"
    assert "dup_a" not in reasons


# Guarantee: S4 run does not corrupt the existing Ban output and leaves no new file even if an exception occurs while writing the Ban yaml.
def test_run_write_failure_leaves_existing_ban_output_untouched(monkeypatch, tmp_path):
    """The ban yaml is written to a temporary file and moved with os.replace, so the existing ban output
    (at the real output path) is not left broken even if an exception occurs while writing (atomic write contract, CLAUDE.md)."""
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=50, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    _write_positions(positions_root, "rsi_zone", "low", 2026, 1, ["2026-01-05T01:00:00Z"])

    ban_dir = tmp_path / "ban"
    ban_dir.mkdir(parents=True)
    existing = ban_dir / "entry_ban_all_20250101_0000.yaml"
    existing.write_text("previous: content\n")

    monkeypatch.setattr(s4.yaml, "dump", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))

    with pytest.raises(OSError):
        s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.99, dry_run=False)

    assert existing.read_text() == "previous: content\n"
    assert [f.name for f in ban_dir.glob("entry_ban_all_*.yaml") if f != existing] == []


def _setup_two_months(tmp_path, jan_entries, feb_entries):
    """Make parquet with 100 bars each for January and February, and the positions of slug 'x'."""
    for month, start in ((1, "2026-01-05"), (2, "2026-02-02")):
        d = tmp_path / "parquet_data" / "year=2026"
        d.mkdir(parents=True, exist_ok=True)
        times = pd.date_range(start, periods=100, freq="5min", tz="UTC")
        pd.DataFrame({"time_utc": times}).to_parquet(d / f"{month:02d}.parquet", index=False)
    positions_root = tmp_path / "positions"
    if jan_entries is not None:
        _write_positions(positions_root, "rsi_zone", "x", 2026, 1, jan_entries)
    if feb_entries is not None:
        _write_positions(positions_root, "rsi_zone", "x", 2026, 2, feb_entries)


# Guarantee: S4 _list_recent_parquet narrows to the months up to and including as_of (YYYY-MM) and then returns the most recent n items.
def test_list_recent_parquet_as_of_drops_later_months(tmp_path):
    for y, m in ((2025, 12), (2026, 1), (2026, 2)):
        d = tmp_path / f"year={y}"
        d.mkdir(exist_ok=True)
        (d / f"{m:02d}.parquet").write_bytes(b"")
    got = s4._list_recent_parquet(tmp_path, 3, "2026-01")
    assert [s4._parse_year_month(f) for f in got] == [(2025, 12), (2026, 1)]
    got = s4._list_recent_parquet(tmp_path, 1, "2026-01")
    assert [s4._parse_year_month(f) for f in got] == [(2026, 1)]


# Guarantee: S4 run, without as_of, writes to ban/entry_ban_all_<timestamp>.yaml and does not record as_of.
# Guarantee: S4 run, when passed as_of, writes the result to ban/asof/<YYYY-MM>/entry_ban_all.yaml and records as_of in the yaml.
# Guarantee: S4 run, when passed as_of, does not use positions of months after that month for the judgment.
def test_run_as_of_ignores_positions_after_as_of(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    # January has a healthy entry rate and February has only one entry (without as-of it becomes low_rate)
    jan = pd.date_range("2026-01-05", periods=30, freq="10min", tz="UTC")
    _setup_two_months(tmp_path, jan, None)
    _write_positions(tmp_path / "positions", "rsi_zone", "x", 2026, 2, ["2026-02-02T23:00:00Z"])

    # With January alone it passes at rate 0.3; with February mixed in, (30+1)/200=0.155 falls below min_rate=0.2
    s4.run(months=2, min_rate=0.2, max_rate=0.9, jaccard_thr=0.99, dry_run=False, as_of="2026-01")

    out = tmp_path / "ban" / "asof" / "2026-01" / "entry_ban_all.yaml"
    doc = yaml.safe_load(out.read_text())
    assert doc["as_of"] == "2026-01"
    assert doc["entries"] == []
    assert list((tmp_path / "ban").glob("entry_ban_all_*.yaml")) == []

    # Without as-of, February is included in the judgment, the rate drops and it becomes low_rate
    s4.run(months=2, min_rate=0.2, max_rate=0.9, jaccard_thr=0.99, dry_run=False)
    doc = yaml.safe_load(next((tmp_path / "ban").glob("entry_ban_all_*.yaml")).read_text())
    assert {e["slug"]: e["reason"] for e in doc["entries"]} == {"x": "low_rate"}
    assert "as_of" not in doc


# Guarantee: S4 run overwrites the same path with the new content when rerun with the same as_of.
def test_run_as_of_rerun_overwrites_same_file(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    jan = pd.date_range("2026-01-05", periods=30, freq="10min", tz="UTC")
    _setup_two_months(tmp_path, jan, None)

    s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.99, dry_run=False, as_of="2026-01")
    out = tmp_path / "ban" / "asof" / "2026-01" / "entry_ban_all.yaml"
    assert yaml.safe_load(out.read_text())["entries"] == []

    # Running again with a different threshold and the same as-of replaces the same path with the new content
    s4.run(months=1, min_rate=0.9, max_rate=0.95, jaccard_thr=0.99, dry_run=False, as_of="2026-01")
    assert [p for p in out.parent.iterdir()] == [out]
    assert [e["reason"] for e in yaml.safe_load(out.read_text())["entries"]] == ["low_rate"]


# Guarantee: S4 run does not corrupt the existing output even if an exception occurs while writing the as_of Ban.
def test_run_as_of_write_failure_leaves_existing_output_untouched(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    jan = pd.date_range("2026-01-05", periods=30, freq="10min", tz="UTC")
    _setup_two_months(tmp_path, jan, None)
    out = tmp_path / "ban" / "asof" / "2026-01" / "entry_ban_all.yaml"
    out.parent.mkdir(parents=True)
    out.write_text("previous: content\n")

    monkeypatch.setattr(s4.yaml, "dump", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.99, dry_run=False, as_of="2026-01")

    assert out.read_text() == "previous: content\n"


# Guarantee: S4 run rejects an as_of that is not in the form YYYY-MM with ValueError.
def test_run_as_of_rejects_malformed_value(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    with pytest.raises(ValueError):
        s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.99, dry_run=False, as_of="2026-1")


# Guarantee: S4 _jaccard_dedup also treats a pair whose similarity is exactly the threshold as a duplicate.
def test_jaccard_dedup_treats_exact_threshold_as_duplicate():
    ts = {"a": {1, 2, 3, 4}, "b": {1, 2, 3, 5}}  # jaccard = 3/5 = 0.6
    survivors, removed = s4._jaccard_dedup(ts, thr=0.6)
    assert survivors == ["a"]
    assert removed == ["b"]


# Guarantee: S4 run applies jaccard_dedup only among strategies within min_rate to max_rate.
def test_run_jaccard_dedup_only_among_rate_ok_strategies(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=100, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    positions_root = tmp_path / "positions"
    # a_busy is dropped as high_rate. b_ok's times are a subset of a_busy's, and jaccard = 30/95 > 0.3
    busy_times = pd.date_range("2026-01-05", periods=95, freq="5min", tz="UTC")
    ok_times = busy_times[:30]
    _write_positions(positions_root, "rsi_zone", "a_busy", 2026, 1, busy_times)
    _write_positions(positions_root, "rsi_zone", "b_ok", 2026, 1, ok_times)

    s4.run(months=1, min_rate=0.05, max_rate=0.9, jaccard_thr=0.3, dry_run=False)

    doc = yaml.safe_load(next((tmp_path / "ban").glob("entry_ban_all_*.yaml")).read_text())
    reasons = {e["slug"]: e["reason"] for e in doc["entries"]}
    assert reasons.get("a_busy") == "high_rate"
    assert "b_ok" not in reasons
