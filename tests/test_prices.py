from pathlib import Path

import pandas as pd
import pytest

from engine import prices

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def fake_yf(monkeypatch):
    calls = []

    def fake(ticker, years):
        calls.append(ticker)
        name = "nifty_history.csv" if ticker == "^NSEI" else "tcs_history.csv"
        return pd.read_csv(FIX / name, index_col="date", parse_dates=True)
    monkeypatch.setattr(prices, "_fetch_yf", fake)
    return calls


def test_history_from_broker_file():
    df = prices.history("TCS", broker_file=str(FIX / "broker_history.json"))
    assert len(df) == 3
    assert df["close"].iloc[-1] == 3195.25


def test_history_columns(fake_yf):
    df = prices.history("TCS")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert isinstance(df.index, pd.DatetimeIndex)
    assert fake_yf == ["TCS.NS"]


def test_nifty_mapped(fake_yf):
    prices.history("NIFTY50")
    assert fake_yf == ["^NSEI"]


def test_empty_raises(monkeypatch):
    monkeypatch.setattr(prices, "_fetch_yf", lambda t, y: pd.DataFrame())
    with pytest.raises(ValueError):
        prices.history("NOSUCH")


def test_last_price_broker_file():
    r = prices.last_price("TCS", broker_file=str(FIX / "broker_history.json"))
    assert r == {"price": 3195.25, "as_of": "2026-11-28", "source": "broker_file"}


def test_last_price_yfinance(fake_yf):
    r = prices.last_price("TCS")
    assert r["source"] == "yfinance" and r["price"] > 0 and len(r["as_of"]) == 10


@pytest.mark.live
def test_live_yfinance_tcs():
    df = prices.history("TCS", years=1)
    assert len(df) > 200
