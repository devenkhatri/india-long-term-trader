import numpy as np
import pandas as pd
import pytest

from engine import technicals

SERIES30 = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
            45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64,
            46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18, 44.22, 44.57]


REF_RSI = 45.50  # independent hand-rolled Wilder loop (seeded with 14-period SMA)


def make_df(closes, volume=1000.0):
    idx = pd.bdate_range("2020-01-01", periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99,
                         "close": c, "volume": volume}, index=idx)


def test_sma_known_values():
    out = technicals.sma(pd.Series([1.0, 2, 3, 4, 5]), 3)
    assert out.isna().tolist() == [True, True, False, False, False]
    assert out.iloc[2:].tolist() == [2.0, 3.0, 4.0]


def test_rsi_all_gains_is_100():
    out = technicals.rsi(pd.Series(np.arange(1.0, 40.0)), 14)
    assert out.iloc[-1] == 100.0


def test_rsi_matches_reference():
    out = technicals.rsi(pd.Series(SERIES30), 14)
    assert out.iloc[-1] == pytest.approx(REF_RSI, abs=0.005)


def test_trend_healthy_on_uptrend():
    df = make_df(np.linspace(100, 300, 400))
    h = technicals.price_health(df, make_df(np.linspace(100, 150, 400)))
    assert h["above_dma50"] and h["above_dma200"]
    assert h["dma200_slope_pct_20d"] > 0
    assert h["trend"] == "healthy"
    assert h["pct_from_52w_high"] == pytest.approx(-0.99, abs=0.01)  # high = close*1.01
    assert h["rel_strength_6m_pct"] > 0


def test_trend_weak_on_downtrend():
    df = make_df(np.linspace(300, 100, 400))
    h = technicals.price_health(df, make_df(np.linspace(100, 150, 400)))
    assert not h["above_dma200"]
    assert h["dma200_slope_pct_20d"] < 0
    assert h["trend"] == "weak"
    assert h["rel_strength_6m_pct"] < 0


def test_short_history_sets_dma200_none():
    df = make_df(np.linspace(100, 150, 100))
    h = technicals.price_health(df, make_df(np.linspace(100, 150, 100)))
    assert h["dma200"] is None
    assert h["above_dma200"] is None
    assert h["dma200_slope_pct_20d"] is None
    assert h["trend"] == "mixed"
    assert h["dma50"] is not None
