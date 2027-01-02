import concurrent.futures
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import core.s5_position_engine as s5


# Guarantee: S5 _hm converts "HH:MM" to minutes from 0:00.
def test_hm_parses_hhmm():
    assert s5._hm("07:30") == 7 * 60 + 30


# Guarantee: S5 _hm converts the time of an ISO datetime (T-separated or space-separated) to minutes from 0:00.
def test_hm_parses_iso_timestamp_with_t_separator():
    assert s5._hm("2026-01-05T13:05:00Z") == 13 * 60 + 5


# Guarantee: S5 _hm converts the time of an ISO datetime (T-separated or space-separated) to minutes from 0:00.
def test_hm_parses_iso_timestamp_with_space_separator():
    assert s5._hm("2026-01-05 09:00:00") == 9 * 60


# Guarantee: S5 _hm returns None for None and for an empty string.
def test_hm_none_or_empty_returns_none():
    assert s5._hm(None) is None
    assert s5._hm("") is None


# Guarantee: S5 _fv returns the default value if there is no setting value.
# Guarantee: S5 _fv returns the default value without raising an exception if the setting value cannot be read as a number.
# Guarantee: S5 _iv returns the default value if there is no setting value.
def test_fv_iv_defaults_and_fallback():
    assert s5._fv({}, "X", 1.5) == 1.5
    assert s5._fv({"X": "3.5"}, "X", 1.0) == 3.5
    assert s5._fv({"X": "bad"}, "X", 2.0) == 2.0
    assert s5._iv({"X": "5"}, "X", 1) == 5
    assert s5._iv({}, "X", 7) == 7


def _row(t, o, h, l, c, entry_flag=0, side="", own=1):
    return {
        "time_utc": t, "open": o, "high": h, "low": l, "close": c,
        "entry_flag": entry_flag, "side": side, "is_own_session": own, "session": "TYO",
    }


# Guarantee: S5 _build_positions closes with abnormal="TP" when the high of a BUY reaches entry + RR_TP_PIPS × PIP_SIZE.
def test_build_positions_opens_then_hits_tp():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "10", "RR_SL_PIPS": "5", "LOT_PER_ENTRY": "0.1", "MAX_ENTRIES_PER_STRAT": "3"}
    rows = [
        _row("2026-01-05T01:00", 100.0, 100.05, 99.95, 100.0, entry_flag=1, side="BUY"),
        _row("2026-01-05T01:05", 100.0, 100.05, 99.96, 100.02),  # executes the pending open here
        _row("2026-01-05T01:10", 100.10, 100.15, 100.05, 100.12),  # high >= tp(100.10) -> TP
    ]
    out = s5._build_positions(rows, "rsi_zone", env)
    types = [o["type"] for o in out]
    assert types == ["open", "close"]
    close = out[1]
    assert close["abnormal"] == "TP"
    assert close["side"] == "BUY"


# Guarantee: S5 _build_positions closes with abnormal="SL" when the high of a SELL reaches entry + RR_SL_PIPS × PIP_SIZE.
def test_build_positions_hits_sl():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "10", "RR_SL_PIPS": "5"}
    rows = [
        _row("2026-01-05T01:00", 100.0, 100.05, 99.95, 100.0, entry_flag=1, side="SELL"),
        _row("2026-01-05T01:05", 100.0, 100.05, 99.95, 100.0),
        _row("2026-01-05T01:10", 100.10, 100.20, 100.05, 100.15),  # SELL sl = entry+0.05=100.05, high>=sl
    ]
    out = s5._build_positions(rows, "rsi_zone", env)
    close = [o for o in out if o["type"] == "close"][0]
    assert close["abnormal"] == "SL"
    assert close["side"] == "SELL"


# Guarantee: S5 _build_positions checks SL on the bar where the position opens.
def test_sl_touched_in_entry_bar_closes_there():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "30", "RR_SL_PIPS": "10"}
    rows = [
        _row("2026-01-05T01:00", 150.00, 150.02, 149.98, 150.00, entry_flag=1, side="BUY"),
        _row("2026-01-05T01:05", 150.00, 150.05, 149.85, 149.90),
        _row("2026-01-05T01:10", 149.90, 150.40, 149.90, 150.35),
    ]
    closes = [o for o in s5._build_positions(rows, "x", env) if o["type"] == "close"]
    assert [(c["abnormal"], c["time_utc"]) for c in closes] == [("SL", "2026-01-05T01:05")]
    assert closes[0]["close_price"] == pytest.approx(149.90)
    assert closes[0]["position"] == 0


# Guarantee: S5 _build_positions closes with abnormal="SL" when one bar reaches both TP and SL.
def test_tp_and_sl_both_in_entry_bar_prefers_sl():
    # A bar wide enough to reach both would count as SPARK, so turn SPARK off
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "30", "RR_SL_PIPS": "10", "ABN_BURST_HL_PIPS": "0"}
    rows = [
        _row("2026-01-05T01:00", 150.00, 150.00, 150.00, 150.00, entry_flag=1, side="SELL"),
        _row("2026-01-05T01:05", 150.00, 150.20, 149.60, 150.00),
    ]
    closes = [o for o in s5._build_positions(rows, "x", env) if o["type"] == "close"]
    assert [c["abnormal"] for c in closes] == ["SL"]
    assert closes[0]["close_price"] == pytest.approx(150.10)


def test_random_trades_on_a_random_walk_gain_nothing():
    """A walk with no drift has no edge, so any mean gain here comes from the engine itself."""
    # Bars move about 10 pips, as wide as SL. With small bars the entry bar rarely decides a trade and hides a bias
    rng = np.random.default_rng(0)
    days, bars, ticks = 300, 204, 400
    rows = []
    for d in range(days):
        steps = rng.choice((-1, 1), size=bars * ticks)
        walk = np.concatenate(([0], np.cumsum(steps))) * 0.5
        path = np.stack([walk[b * ticks:(b + 1) * ticks + 1] for b in range(bars)])
        sides = rng.choice(("BUY", "SELL"), size=bars)
        for b in range(bars):
            time_utc = f"2026-01-05T{b // 12:02d}:{b % 12 * 5:02d}"
            o, h, l, c = path[b, 0], path[b].max(), path[b].min(), path[b, -1]
            rows.append(_row(time_utc, o, h, l, c, entry_flag=int(b % 6 == 0), side=sides[b]))
        # Close everything at the end of the day
        rows.append(_row("2026-01-05T17:00", c, c, c, c))

    env = {"PIP_SIZE": "1", "RR_TP_PIPS": "30", "RR_SL_PIPS": "10", "ABN_BURST_HL_PIPS": "0"}
    closes = [o for o in s5._build_positions(rows, "x", env) if o["type"] == "close"]
    pips = [(c["close_price"] - c["entry"]) * (1 if c["side"] == "BUY" else -1) for c in closes]
    assert len(pips) > 5000
    assert abs(np.mean(pips)) < 0.5


# Guarantee: S5 _build_positions closes open positions with abnormal="EOD" when EOD_UTC is reached.
def test_build_positions_eod_forces_close():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "50", "RR_SL_PIPS": "50", "EOD_UTC": "17:00"}
    rows = [
        _row("2026-01-05T16:50", 100.0, 100.05, 99.95, 100.0, entry_flag=1, side="BUY"),
        _row("2026-01-05T16:55", 100.0, 100.05, 99.95, 100.0),  # pending order executes -> opens
        _row("2026-01-05T17:00", 100.0, 100.05, 99.95, 100.0),  # EOD reached -> force close
    ]
    out = s5._build_positions(rows, "rsi_zone", env)
    aborts = [o["abnormal"] for o in out if o["type"] == "close"]
    assert "EOD" in aborts


# Guarantee: S5 _build_positions does not open entries for ABN_FORWARD_BLOCK_BARS bars after a bar whose high - low is ABN_BURST_HL_PIPS × PIP_SIZE or more.
def test_build_positions_spark_blocks_forward_entries():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "50", "RR_SL_PIPS": "50", "ABN_BURST_HL_PIPS": "5", "ABN_FORWARD_BLOCK_BARS": "2"}
    rows = [
        _row("2026-01-05T01:00", 100.0, 100.10, 99.90, 100.0),  # burst: h-l=0.20 >= 5*0.01=0.05 -> SPARK
        _row("2026-01-05T01:05", 100.0, 100.01, 99.99, 100.0, entry_flag=1, side="BUY"),  # blocked
        _row("2026-01-05T01:10", 100.0, 100.01, 99.99, 100.0),
    ]
    out = s5._build_positions(rows, "rsi_zone", env)
    assert all(o["type"] != "open" for o in out)  # blocked, never opened


# Guarantee: S5 _build_positions does not open positions beyond MAX_ENTRIES_PER_STRAT.
def test_build_positions_max_entries_per_strat_caps_opens():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "50", "RR_SL_PIPS": "50", "MAX_ENTRIES_PER_STRAT": "1"}
    rows = [
        _row("2026-01-05T01:00", 100.0, 100.01, 99.99, 100.0, entry_flag=1, side="BUY"),
        _row("2026-01-05T01:05", 100.0, 100.01, 99.99, 100.0, entry_flag=1, side="BUY"),
        _row("2026-01-05T01:10", 100.0, 100.01, 99.99, 100.0, entry_flag=1, side="BUY"),
        _row("2026-01-05T01:15", 100.0, 100.01, 99.99, 100.0),
    ]
    out = s5._build_positions(rows, "rsi_zone", env)
    opens = [o for o in out if o["type"] == "open"]
    assert len(opens) == 1


# Guarantee: S5 _process_one writes pos_events/<kind>/<slug>/year=<year>/<MM>.parquet and returns "wrote" if the month's parquet and the signal file are both present.
def test_process_one_writes_events_parquet(tmp_path):
    parquet_root = tmp_path / "parquet_data"
    positions_root = tmp_path / "positions"
    events_root = tmp_path / "pos_events"

    times = pd.date_range("2026-01-05", periods=10, freq="5min", tz="UTC")
    bars = pd.DataFrame({
        "time_utc": times,
        "open": [100.0] * 10, "high": [100.05] * 10, "low": [99.95] * 10, "close": [100.0] * 10,
    })
    (parquet_root / "year=2026").mkdir(parents=True)
    bars.to_parquet(parquet_root / "year=2026" / "01.parquet", index=False)

    sig = pd.DataFrame({
        "time_utc": [times[0]],
        "entry_flag": [1], "side": ["BUY"], "session": ["TYO"],
    })
    sig_dir = positions_root / "rsi_zone" / "a20" / "year=2026"
    sig_dir.mkdir(parents=True)
    sig.to_parquet(sig_dir / "01.parquet", index=False)

    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}
    result = s5._process_one("rsi_zone", "a20", 2026, 1, parquet_root, positions_root, events_root, env)
    assert result == "wrote"

    out_path = events_root / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    assert out_path.exists()
    df = pd.read_parquet(out_path)
    assert (df["type"] == "open").any()


# Guarantee: S5 _process_one returns "skipped" if an input file is missing.
def test_process_one_skips_when_inputs_missing(tmp_path):
    result = s5._process_one(
        "rsi_zone", "a20", 2026, 1,
        tmp_path / "parquet_data", tmp_path / "positions", tmp_path / "pos_events", {},
    )
    assert result == "skipped"


# Guarantee: S5 run processes all strategies and all months and writes event files to pos_events/.
def test_run_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    monkeypatch.setattr(s5.concurrent.futures, "ProcessPoolExecutor", concurrent.futures.ThreadPoolExecutor)

    parquet_root = tmp_path / "parquet_data"
    times = pd.date_range("2026-01-05", periods=10, freq="5min", tz="UTC")
    bars = pd.DataFrame({
        "time_utc": times,
        "open": [100.0] * 10, "high": [100.05] * 10, "low": [99.95] * 10, "close": [100.0] * 10,
    })
    (parquet_root / "year=2026").mkdir(parents=True)
    bars.to_parquet(parquet_root / "year=2026" / "01.parquet", index=False)

    sig = pd.DataFrame({"time_utc": [times[0]], "entry_flag": [1], "side": ["BUY"], "session": ["TYO"]})
    sig_dir = tmp_path / "positions" / "rsi_zone" / "a20" / "year=2026"
    sig_dir.mkdir(parents=True)
    sig.to_parquet(sig_dir / "01.parquet", index=False)

    args = s5.argparse.Namespace(
        pip_size=None, tp_pips=None, sl_pips=None, max_entries=None,
        abn_burst_pips=None, abn_forward_block_bars=None, lot=None, eod_utc=None, jobs=1,
    )
    s5.run(args)

    out_path = tmp_path / "pos_events" / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    assert out_path.exists()


def _setup_month(tmp_path):
    parquet_root = tmp_path / "parquet_data"
    positions_root = tmp_path / "positions"
    events_root = tmp_path / "pos_events"
    times = pd.date_range("2026-01-05", periods=10, freq="5min", tz="UTC")
    bars = pd.DataFrame({
        "time_utc": times,
        "open": [100.0] * 10, "high": [100.05] * 10, "low": [99.95] * 10, "close": [100.0] * 10,
    })
    (parquet_root / "year=2026").mkdir(parents=True)
    bars.to_parquet(parquet_root / "year=2026" / "01.parquet", index=False)
    sig_dir = positions_root / "rsi_zone" / "a20" / "year=2026"
    sig_dir.mkdir(parents=True)
    pd.DataFrame({
        "time_utc": [times[0]], "entry_flag": [1], "side": ["BUY"], "session": ["TYO"],
    }).to_parquet(sig_dir / "01.parquet", index=False)
    return parquet_root, positions_root, events_root


def _process(tmp_path, env):
    roots = (tmp_path / "parquet_data", tmp_path / "positions", tmp_path / "pos_events")
    if not roots[0].exists():
        _setup_month(tmp_path)
    return s5._process_one("rsi_zone", "a20", 2026, 1, *roots, env)


# Guarantee: S5 _process_one returns "skipped" if the output is newer than the inputs and the trade arguments used to create the output (PIP_SIZE, RR_TP_PIPS, RR_SL_PIPS, LOT_PER_ENTRY, MAX_ENTRIES_PER_STRAT, ABN_BURST_HL_PIPS, ABN_FORWARD_BLOCK_BARS, EOD_UTC) are all the same as the current ones.
def test_process_one_skips_when_fresh_and_trade_args_unchanged(tmp_path):
    env = {"RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}
    assert _process(tmp_path, env) == "wrote"
    assert _process(tmp_path, env) == "skipped"


# Guarantee: S5 _process_one recomputes if any of the trade arguments differs from the current one, even if the output is newer than the inputs.
@pytest.mark.parametrize("changed", [
    {"PIP_SIZE": "0.1"},
    {"RR_TP_PIPS": "40"},
    {"RR_SL_PIPS": "15"},
    {"LOT_PER_ENTRY": "0.5"},
    {"MAX_ENTRIES_PER_STRAT": "1"},
    {"ABN_BURST_HL_PIPS": "25"},
    {"ABN_FORWARD_BLOCK_BARS": "1"},
    {"EOD_UTC": "00:20"},
])
def test_process_one_recomputes_when_any_trade_arg_changes(tmp_path, changed):
    base = {"RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}
    assert _process(tmp_path, base) == "wrote"
    assert _process(tmp_path, {**base, **changed}) == "wrote"


# Guarantee: S5 _process_one recomputes an output that does not record the trade arguments used to create it.
def test_process_one_recomputes_output_without_recorded_args(tmp_path):
    parquet_root, positions_root, events_root = _setup_month(tmp_path)
    out_path = events_root / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    out_path.parent.mkdir(parents=True)
    # Output with no record of the trading arguments it was made with
    pd.DataFrame({"type": ["open"]}).to_parquet(out_path, index=False)

    assert _process(tmp_path, {}) == "wrote"
    assert "close_price" in pd.read_parquet(out_path).columns


def test_process_one_rebuilds_output_of_the_engine_that_ignored_the_entry_bar(tmp_path):
    env = {"RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}
    assert _process(tmp_path, env) == "wrote"
    out_path = tmp_path / "pos_events" / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    old = {k: v for k, v in s5._trade_params(env).items() if k != "entry_bar_tpsl"}
    s5.write_parquet_atomic(pd.read_parquet(out_path), out_path, {s5.META_KEY_S5: old})

    assert _process(tmp_path, env) == "wrote"


# Guarantee: S5 _process_one deletes the previously created output if there is not a single event after recomputing.
def test_process_one_removes_stale_output_when_no_event_remains(tmp_path):
    assert _process(tmp_path, {"RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}) == "wrote"
    out_path = tmp_path / "pos_events" / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    assert out_path.exists()

    # If the sudden-move width is smaller than the range of every bar (10 pips), no bar can open a position
    assert _process(tmp_path, {"RR_TP_PIPS": "50", "RR_SL_PIPS": "50", "ABN_BURST_HL_PIPS": "5"}) == "skipped"
    assert not out_path.exists()


# Guarantee: S5 _process_one returns "error" and does not corrupt the existing output if an exception occurs during writing.
def test_process_one_write_failure_leaves_existing_output_untouched(monkeypatch, tmp_path):
    env = {"RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}
    assert _process(tmp_path, env) == "wrote"
    out_path = tmp_path / "pos_events" / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    original = out_path.read_bytes()

    import pyarrow.parquet as pq
    monkeypatch.setattr(pq, "write_table", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))

    assert _process(tmp_path, {**env, "RR_TP_PIPS": "40"}) == "error"
    assert out_path.read_bytes() == original


# Guarantee: When S6 _process_one is applied without arguments to an event file that S5 produced with RR_TP_PIPS=40, pips_net of the row closed by TP is 40 − 0.3 (the default spread).
def test_s5_tp_40_then_s6_without_args_gives_40_minus_spread(tmp_path):
    import core.s6_position_pips as s6

    parquet_root, positions_root, events_root = _setup_month(tmp_path)
    # Opens on the next bar, then reaches TP on a bar 40 pips higher
    bars_path = parquet_root / "year=2026" / "01.parquet"
    bars = pd.read_parquet(bars_path)
    bars.loc[3, "high"] = 100.0 + 0.45
    bars.to_parquet(bars_path, index=False)

    env = {"RR_TP_PIPS": "40", "RR_SL_PIPS": "50", "ABN_BURST_HL_PIPS": "100"}
    assert _process(tmp_path, env) == "wrote"
    out_path = events_root / "rsi_zone" / "a20" / "year=2026" / "01.parquet"
    assert s6._process_one(out_path, {}) == "wrote"

    out = pd.read_parquet(out_path)
    tp = out[(out["type"] == "close") & (out["abnormal"] == "TP")]
    assert len(tp) == 1
    assert tp["pips_net"].iloc[0] == pytest.approx(40 - 0.3)


# Guarantee: S5 _build_positions opens on the bar after the bar where entry_flag is set.
def test_build_positions_opens_on_bar_after_entry_flag():
    env = {"PIP_SIZE": "0.01", "RR_TP_PIPS": "50", "RR_SL_PIPS": "50"}
    rows = [
        _row("2026-01-05T01:00", 100.00, 100.01, 99.99, 100.00, entry_flag=1, side="BUY"),
        _row("2026-01-05T01:05", 100.03, 100.04, 100.02, 100.03),
        _row("2026-01-05T01:10", 100.07, 100.08, 100.06, 100.07),
    ]
    opens = [o for o in s5._build_positions(rows, "rsi_zone", env) if o["type"] == "open"]
    assert len(opens) == 1
    assert opens[0]["time_utc"] == "2026-01-05T01:05"
    assert opens[0]["entry"] == 100.03


# Guarantee: S5 _iv returns the default value if the setting value cannot be read as a number.
def test_iv_returns_default_for_non_numeric():
    assert s5._iv({"X": "bad"}, "X", 4) == 4
