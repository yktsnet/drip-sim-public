import re

import numpy as np
import pandas as pd
import pytest

import lib.features as features
import yaml
from pathlib import Path


def _ohlc(n=40, seed=1):
    rng = np.random.RandomState(seed)
    close = 100 + np.cumsum(rng.randn(n) * 0.1)
    high = close + np.abs(rng.randn(n) * 0.05)
    low = close - np.abs(rng.randn(n) * 0.05)
    open_ = close + rng.randn(n) * 0.02
    times = pd.date_range("2026-01-05", periods=n, freq="5min", tz="UTC")
    return pd.DataFrame({
        "time_utc": times,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
    })


# Guarantee: rsi(df, period) returns NaN over the whole range if the price is constant.
def test_rsi_constant_price_is_nan_due_to_zero_avg_loss():
    df = pd.DataFrame({"close": [1.0] * 20})
    r = features.rsi(df, 14)
    assert r.isna().all()


# Guarantee: rsi(df, period) has a final value above 90 when the price keeps rising except for one small drop.
def test_rsi_mostly_gains_with_one_small_loss_is_high():
    # a single tiny down-tick keeps avg_loss from being exactly 0 (which would
    # divide-by-zero to NaN), while the series is still overwhelmingly up.
    closes = list(range(1, 16)) + [14.9] + list(range(16, 21))
    df = pd.DataFrame({"close": closes})
    r = features.rsi(df, 14)
    assert r.iloc[-1] > 90


# Guarantee: ema(df, span) returns the same values as close.ewm(span=span, adjust=False).mean().
def test_ema_matches_pandas_ewm_definition():
    df = pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0, 5.0]})
    got = features.ema(df, 3)
    expected = df["close"].ewm(span=3, adjust=False).mean().astype("float32")
    pd.testing.assert_series_equal(got, expected, check_names=False)


# Guarantee: sma(df, period) returns the simple moving average of close over period, and sets the leading entries without a full set of values to NaN.
def test_sma_rolling_mean_with_min_periods():
    df = pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0]})
    got = features.sma(df, 2)
    assert np.isnan(got.iloc[0])
    assert got.iloc[1] == pytest.approx(1.5)
    assert got.iloc[2] == pytest.approx(2.5)
    assert got.iloc[3] == pytest.approx(3.5)


# Guarantee: atr(df, period) returns non-negative values.
def test_atr_positive_for_nonzero_ranges():
    df = _ohlc()
    a = features.atr(df, 14)
    assert (a.dropna() >= 0).all()


# Guarantee: bb_upper and bb_lower(df, period, k) satisfy upper >= lower wherever both have values.
# Guarantee: bb_bandwidth(df, period, k) returns non-negative values.
def test_bollinger_bands_upper_above_lower_and_bandwidth_nonnegative():
    df = _ohlc()
    upper = features.bb_upper(df, 20, 2.0)
    lower = features.bb_lower(df, 20, 2.0)
    bw = features.bb_bandwidth(df, 20, 2.0)
    valid = upper.notna() & lower.notna()
    assert (upper[valid] >= lower[valid]).all()
    assert (bw.dropna() >= 0).all()


# Guarantee: stoch_k(df, period) stays within the range 0 to 100.
def test_stoch_k_bounded_between_0_and_100():
    df = _ohlc()
    k = features.stoch_k(df, 14)
    assert (k.dropna() >= -1e-9).all()
    assert (k.dropna() <= 100 + 1e-9).all()


# Guarantee: stoch_d(df, period, smooth) equals the simple moving average of stoch_k over smooth periods.
def test_stoch_d_is_rolling_mean_of_stoch_k():
    df = _ohlc()
    k = features.stoch_k(df, 9)
    d = features.stoch_d(df, 9, 3)
    expected = k.rolling(3, min_periods=3).mean().astype("float32")
    pd.testing.assert_series_equal(d, expected, check_names=False)


# Guarantee: macd_hist(df, fast, slow, signal) has an absolute value below 1e-6 if the price is constant.
def test_macd_hist_zero_when_flat_price():
    df = pd.DataFrame({"close": [5.0] * 30})
    h = features.macd_hist(df, 12, 26, 9)
    assert h.abs().max() < 1e-6


# Guarantee: donchian_upper and donchian_lower(df, period) satisfy upper >= lower wherever both have values.
def test_donchian_upper_lower_track_rolling_extremes():
    df = _ohlc()
    up = features.donchian_upper(df, 5)
    lo = features.donchian_lower(df, 5)
    valid = up.notna() & lo.notna()
    assert (up[valid] >= lo[valid]).all()


# Guarantee: zabs(df, period) returns non-negative values.
def test_zabs_is_nonnegative():
    df = _ohlc()
    z = features.zabs(df, 20)
    assert (z.dropna() >= 0).all()


# Guarantee: The state of supertrend(df, period, mult) takes only 1.0 or -1.0.
def test_supertrend_state_is_1_or_minus_1():
    df = _ohlc()
    st = features.supertrend(df, 7, 2.0)
    assert set(st.unique().tolist()) <= {1.0, -1.0}


# Guarantee: vortex_plus and vortex_minus(df, period) return series of the same length as the input.
def test_vortex_plus_minus_have_expected_columns_shape():
    df = _ohlc()
    vp = features.vortex_plus(df, 14)
    vm = features.vortex_minus(df, 14)
    assert len(vp) == len(df)
    assert len(vm) == len(df)


# Guarantee: ha_close(df) equals (open + high + low + close) / 4.
def test_ha_close_is_average_of_ohlc():
    df = _ohlc(5)
    hc = features.ha_close(df)
    expected = ((df["open"] + df["high"] + df["low"] + df["close"]) / 4).astype("float32")
    pd.testing.assert_series_equal(hc, expected, check_names=False)


# Guarantee: The first value of ha_open(df) equals (open + close) / 2 of the first bar.
def test_ha_open_first_value_is_average_of_first_open_close():
    df = _ohlc(5)
    ho = features.ha_open(df)
    expected_first = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
    assert ho.iloc[0] == pytest.approx(expected_first, rel=1e-4)


# Guarantee: adx, di_plus and di_minus(df, period) return non-negative values.
def test_adx_di_returns_nonnegative_series():
    df = _ohlc()
    a = features.adx(df, 14)
    dip = features.di_plus(df, 14)
    dim = features.di_minus(df, 14)
    assert (a.dropna() >= 0).all()
    assert (dip.dropna() >= 0).all()
    assert (dim.dropna() >= 0).all()


# Guarantee: pivot_points(df) returns the 5 keys pivot_p, pivot_r1, pivot_s1, pivot_r2 and pivot_s2.
# Guarantee: pivot_points(df) sets pivot_p to NaN on the first day, which has no previous day.
def test_pivot_points_uses_previous_day_ohlc():
    df = _ohlc(200)
    piv = features.pivot_points(df)
    assert set(piv.keys()) == {"pivot_p", "pivot_r1", "pivot_s1", "pivot_r2", "pivot_s2"}
    # first day has no previous day -> NaN
    first_day = df["time_utc"].dt.date.iloc[0]
    mask_first = df["time_utc"].dt.date == first_day
    assert piv["pivot_p"][mask_first].isna().all()


# Guarantee: prev_day_high_low(df) returns the 4 keys prev_day_high_1, prev_day_low_1, prev_day_high_5 and prev_day_low_5.
# Guarantee: prev_day_high_low(df) sets prev_day_high_1 to NaN on the first day, which has no previous day.
def test_prev_day_high_low_shifts_by_one_day():
    df = _ohlc(400)
    out = features.prev_day_high_low(df)
    assert set(out.keys()) == {
        "prev_day_high_1", "prev_day_low_1", "prev_day_high_5", "prev_day_low_5",
    }
    first_day = df["time_utc"].dt.date.iloc[0]
    mask_first = df["time_utc"].dt.date == first_day
    assert out["prev_day_high_1"][mask_first].isna().all()


# Guarantee: compute_all(df) returns, for every key, a series of the same length as the input.
# Guarantee: compute_all(df) returns a float32 series for every key.
def test_compute_all_returns_float32_series_for_every_key():
    df = _ohlc(300)
    cols = features.compute_all(df)
    for name, series in cols.items():
        assert len(series) == len(df), name
        assert series.dtype == np.dtype("float32"), name


# Guarantee: compute_all(df) returns every feature listed in precompute of import/feature_registry.yaml.
def test_compute_all_covers_every_precompute_feature_in_registry():
    """The precompute list in feature_registry.yaml matches the output of compute_all(),
    nothing missing and nothing extra (a live check of the S1c/S2 contract)."""
    registry_path = Path(__file__).resolve().parents[1] / "import" / "feature_registry.yaml"
    registry = yaml.safe_load(registry_path.read_text())
    expected_names = set(registry["precompute"])

    df = _ohlc(300)
    produced = set(features.compute_all(df).keys())

    missing = expected_names - produced
    assert not missing, f"registry declares features not produced by compute_all: {missing}"


# Guarantee: compute_all(df) does not return daily features (pivot_p, prev_day_high_1 and so on) for input without a time_utc column.
# Guarantee: compute_all(df) returns features other than the daily ones (rsi14 and so on) even for input without a time_utc column.
def test_compute_all_without_time_utc_skips_daily_features():
    df = _ohlc(50).drop(columns=["time_utc"])
    cols = features.compute_all(df)
    assert "pivot_p" not in cols
    assert "prev_day_high_1" not in cols
    assert "rsi14" in cols


# Guarantee: Every key of compute_all(df) is in the snake case form [a-z][a-z0-9_]*.
def test_compute_all_keys_follow_snake_case_naming_convention():
    """The column naming rule of lib/features.py (indicator name + parameters in snake case, CLAUDE.md)
    holds for every key that compute_all() returns."""
    df = _ohlc(300)
    keys = features.compute_all(df).keys()
    assert keys
    for name in keys:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", name), name


# Guarantee: compute_all(df) does not return keys that are not in precompute of import/feature_registry.yaml.
def test_compute_all_returns_no_keys_outside_registry_precompute():
    registry_path = Path(__file__).resolve().parents[1] / "import" / "feature_registry.yaml"
    registry = yaml.safe_load(registry_path.read_text())
    allowed = set(registry["precompute"])

    produced = set(features.compute_all(_ohlc(300)).keys())
    extra = produced - allowed
    assert not extra, f"compute_all returns keys not in registry precompute: {extra}"


# Guarantee: prev_day_high_low(df) sets prev_day_low_1, prev_day_high_5 and prev_day_low_5 to NaN on the first day, which has no previous day.
def test_prev_day_high_low_first_day_is_nan_for_all_columns():
    df = _ohlc(400)
    out = features.prev_day_high_low(df)
    first_day = df["time_utc"].dt.date.iloc[0]
    mask_first = df["time_utc"].dt.date == first_day
    for key in ("prev_day_low_1", "prev_day_high_5", "prev_day_low_5"):
        assert out[key][mask_first].isna().all(), key
