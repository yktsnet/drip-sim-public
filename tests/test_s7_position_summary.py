import math

import pandas as pd
import pytest

import core.s7_position_summary as s7


# Guarantee: S7 _r2 rounds a value to 2 decimal places.
def test_r2_rounds_to_two_decimals():
    assert s7._r2(1.23456) == 1.23


# Guarantee: S7 _r2 returns None as is.
def test_r2_none_passthrough():
    assert s7._r2(None) is None


# Guarantee: S7 _r2 converts NaN and inf to None.
def test_r2_nan_and_inf_become_none():
    assert s7._r2(float("nan")) is None
    assert s7._r2(float("inf")) is None


# Guarantee: S7 _quarter converts a month (1 to 12) to a quarter (1 to 4).
def test_quarter_mapping():
    assert s7._quarter(1) == 1
    assert s7._quarter(3) == 1
    assert s7._quarter(4) == 2
    assert s7._quarter(12) == 4


# Guarantee: S7 _bars_in_window counts the bars before UTC 17:00.
def test_bars_in_window_counts_hours_before_eod(tmp_path):
    times = pd.to_datetime([
        "2026-01-05T05:00:00Z", "2026-01-05T16:59:00Z", "2026-01-05T18:00:00Z",
    ])
    path = tmp_path / "01.parquet"
    pd.DataFrame({"time_utc": times}).to_parquet(path, index=False)
    assert s7._bars_in_window(path) == 2


# Guarantee: S7 run prints a message containing pos_events/ not found if pos_events/ does not exist.
def test_run_no_pos_events_prints_message(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s7.run()
    assert "pos_events/ not found" in capsys.readouterr().out


def _write_events(root, tid, slug, year, month, records):
    d = root / tid / slug / f"year={year}"
    d.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_parquet(d / f"{month:02d}.parquet", index=False)


# Guarantee: S7 run writes monthly, quarterly and yearly CSVs to summary/all/<year>/.
# Guarantee: The monthly entries_total of S7 run is the number of rows other than open.
# Guarantee: The monthly pips_sum_total of S7 run is the sum of pips_net, rounded to 2 decimal places.
# Guarantee: The monthly pips_avg_per_entry of S7 run is the average pips_net per entry, rounded to 2 decimal places.
# Guarantee: The monthly bars5m_total of S7 run is the number of bars before UTC 17:00.
# Guarantee: The monthly entry_rate of S7 run is entries_total / bars5m_total, rounded to 2 decimal places.
# Guarantee: pips_sq_sum_total of S7 run is the sum of the squares of pips_net of closes, and is not rounded.
def test_run_produces_monthly_quarterly_yearly_csv_with_correct_aggregates(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=100, freq="5min", tz="UTC")  # all before 17:00 boundary mostly
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    events_root = tmp_path / "pos_events"
    _write_events(events_root, "rsi_zone", "a20", 2026, 1, [
        {"type": "open", "pips_net": None},
        {"type": "close", "pips_net": 10.0},
        {"type": "close", "pips_net": -4.0},
    ])

    s7.run()

    out_dir = tmp_path / "summary" / "all" / "2026"
    monthly = pd.read_csv(out_dir / "monthly_all.csv")
    assert len(monthly) == 1
    row = monthly.iloc[0]
    assert row["entries_total"] == 2
    assert row["pips_sum_total"] == 6.0
    assert row["pips_avg_per_entry"] == 3.0
    assert row["pips_sq_sum_total"] == 116.0  # 10^2 + (-4)^2
    bars = s7._bars_in_window(parquet_root / "01.parquet")
    assert row["bars5m_total"] == bars
    assert row["entry_rate"] == round(2 / bars, 2)

    quarterly = pd.read_csv(out_dir / "quarterly_all.csv")
    assert len(quarterly) == 1
    assert quarterly.iloc[0]["entries_total"] == 2
    assert quarterly.iloc[0]["pips_sq_sum_total"] == 116.0

    yearly = pd.read_csv(out_dir / "yearly_all.csv")
    assert len(yearly) == 1
    assert yearly.iloc[0]["pips_sum_total"] == 6.0
    assert yearly.iloc[0]["pips_sq_sum_total"] == 116.0


# Guarantee: S7 run skips files without a type column and files without close rows, and prints a message containing no records found.
def test_run_skips_files_without_type_column_or_empty_close(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=10, freq="5min", tz="UTC")
    pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / "01.parquet", index=False)

    events_root = tmp_path / "pos_events"
    _write_events(events_root, "rsi_zone", "noclose", 2026, 1, [{"open": [1]}])
    _write_events(events_root, "rsi_zone", "onlyopen", 2026, 1, [{"type": "open", "pips_net": None}])

    s7.run()
    assert "no records found" in capsys.readouterr().out


# Guarantee: pips_sq_sum_total of S7 run is the sum of the squares of pips_net of closes, and is not rounded.
# Guarantee: The quarterly and yearly pips_sq_sum_total of S7 run is the sum of the monthly values.
def test_run_pips_sq_sum_total_is_not_rounded_and_sums_across_months(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    times = pd.date_range("2026-01-05", periods=10, freq="5min", tz="UTC")
    for m in (1, 4):
        pd.DataFrame({"time_utc": times}).to_parquet(parquet_root / f"{m:02d}.parquet", index=False)

    events_root = tmp_path / "pos_events"
    _write_events(events_root, "rsi_zone", "a20", 2026, 1, [
        {"type": "close", "pips_net": 0.123},
        {"type": "close", "pips_net": 0.456},
    ])
    _write_events(events_root, "rsi_zone", "a20", 2026, 4, [{"type": "close", "pips_net": 0.1}])

    s7.run()

    out_dir = tmp_path / "summary" / "all" / "2026"
    expected_jan = 0.123**2 + 0.456**2
    monthly = pd.read_csv(out_dir / "monthly_all.csv").set_index("month")
    assert monthly.loc[1, "pips_sq_sum_total"] == pytest.approx(expected_jan, abs=1e-12)
    assert monthly.loc[1, "pips_sq_sum_total"] != round(expected_jan, 2)

    yearly = pd.read_csv(out_dir / "yearly_all.csv")
    assert yearly.iloc[0]["pips_sq_sum_total"] == pytest.approx(expected_jan + 0.1**2, abs=1e-12)
    quarterly = pd.read_csv(out_dir / "quarterly_all.csv").set_index("quarter")
    assert quarterly.loc[1, "pips_sq_sum_total"] == pytest.approx(expected_jan, abs=1e-12)
    assert quarterly.loc[2, "pips_sq_sum_total"] == pytest.approx(0.01, abs=1e-12)


# Guarantee: The quarterly and yearly entries_total, pips_sum_total and bars5m_total of S7 run are the sums of the monthly values.
# Guarantee: The quarterly and yearly pips_avg_per_entry of S7 run is pips_sum_total / entries_total, and entry_rate is entries_total / bars5m_total, both rounded to 2 decimal places.
def test_run_quarterly_and_yearly_aggregate_all_columns(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    parquet_root = tmp_path / "parquet_data" / "year=2026"
    parquet_root.mkdir(parents=True)
    pd.DataFrame({"time_utc": pd.date_range("2026-01-05", periods=100, freq="5min", tz="UTC")}).to_parquet(
        parquet_root / "01.parquet", index=False)
    pd.DataFrame({"time_utc": pd.date_range("2026-02-02", periods=40, freq="5min", tz="UTC")}).to_parquet(
        parquet_root / "02.parquet", index=False)

    events_root = tmp_path / "pos_events"
    _write_events(events_root, "rsi_zone", "a20", 2026, 1, [
        {"type": "close", "pips_net": 10.0},
        {"type": "close", "pips_net": -4.0},
    ])
    _write_events(events_root, "rsi_zone", "a20", 2026, 2, [{"type": "close", "pips_net": 5.0}])

    s7.run()

    bars = s7._bars_in_window(parquet_root / "01.parquet") + s7._bars_in_window(parquet_root / "02.parquet")
    out_dir = tmp_path / "summary" / "all" / "2026"
    for name in ("quarterly_all.csv", "yearly_all.csv"):
        df = pd.read_csv(out_dir / name)
        assert len(df) == 1, name
        row = df.iloc[0]
        assert row["entries_total"] == 3, name
        assert row["pips_sum_total"] == 11.0, name
        assert row["bars5m_total"] == bars, name
        assert row["entry_rate"] == round(3 / bars, 2), name
        assert row["pips_avg_per_entry"] == round(11.0 / 3, 2), name
