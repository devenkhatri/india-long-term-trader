import json

import numpy as np
import pandas as pd
import pytest

from engine import market


def _frame(closes):
    idx = pd.bdate_range(end="2026-12-04", periods=len(closes))
    c = np.array(closes, float)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1000.0}, index=idx)


def _nifty(above50=True, above200=True, dd=0.0):
    return {"price": 100.0, "above_dma50": above50, "above_dma200": above200, "pct_from_52w_high": -dd}


def inp(nifty=None, vix=15.0, pe=20.0, avg=22.0):
    return {"nifty": nifty or _nifty(), "vix": vix, "nifty_pe": pe, "nifty_pe_5y_avg": avg}


def test_calm():
    assert market.mood(inp()) == "Calm"


def test_cautious_below_dma50():
    assert market.mood(inp(_nifty(above50=False))) == "Cautious"


def test_cautious_pe_premium():
    assert market.mood(inp(pe=25, avg=22)) == "Cautious"


def test_stressed_vix_below_dma200():
    assert market.mood(inp(_nifty(False, False, 5), vix=24)) == "Stressed"


def test_stressed_drawdown_below_dma200():
    assert market.mood(inp(_nifty(False, False, 12), vix=15, pe=None, avg=None)) == "Stressed"


def test_vix_high_but_above_dma200_not_stressed():
    assert market.mood(inp(vix=30)) == "Calm"


def test_opportunity():
    assert market.mood(inp(_nifty(False, True, 12), vix=15, pe=18, avg=22)) == "Opportunity"


def test_opportunity_blocked_by_vix_stress():
    assert market.mood(inp(_nifty(False, False, 12), vix=25, pe=18, avg=22)) == "Stressed"


def test_opportunity_needs_pe():
    assert market.mood(inp(_nifty(False, True, 12), pe=None, avg=None)) == "Cautious"


def test_missing_pe_cautious_via_dma50():
    assert market.mood(inp(_nifty(above50=False), pe=None, avg=None)) == "Cautious"


def test_advice_strings():
    assert market.advice("Calm") == "deploy normally"
    assert market.advice("Cautious") == "deploy in 3-4 parts over 4-6 weeks"
    assert market.advice("Opportunity") == "deploy in 3-4 parts over 4-6 weeks"
    assert market.advice("Stressed") == "deploy in parts, favour index funds"


@pytest.fixture
def fake(monkeypatch):
    calls = []
    up = _frame(np.linspace(80, 120, 300))

    def f(ticker):
        calls.append(ticker)
        if ticker == "^INDIAVIX":
            raise ValueError("no vix")
        return up
    monkeypatch.setattr(market, "_fetch", f)
    return calls


def test_missing_vix_still_returns_mood_with_warning(fake):
    s = market.snapshot(use_cache=False)
    assert s["vix"] is None
    assert s["mood"] in ("Calm", "Cautious", "Stressed", "Opportunity")
    assert any("VIX" in w for w in s["warnings"])
    assert any("PE" in w for w in s["warnings"])
    assert s["fii_net_cr_5d"] is None
    assert s["nifty"]["price"] == 120.0
    assert s["usdinr"] == 120.0 and s["brent"] == 120.0


def test_overrides_used(fake):
    s = market.snapshot({"nifty_pe": 30, "nifty_pe_5y_avg": 22, "fii_net_cr": -5000, "dii_net_cr": 6000}, use_cache=False)
    assert s["nifty_pe"] == 30 and s["fii_net_cr_5d"] == -5000 and s["dii_net_cr_5d"] == 6000
    assert s["mood"] == "Cautious"


def test_cache_one_hour(fake):
    market.snapshot()
    n = len(fake)
    market.snapshot()
    assert len(fake) == n


def test_cli_flags(fake, capsys):
    market._cmd(["--nifty-pe", "20", "--nifty-pe-5y-avg", "22", "--fii-net-cr", "-100"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["data"]["fii_net_cr_5d"] == -100


@pytest.mark.live
def test_live_tickers():
    s = market.snapshot(use_cache=False)
    assert s["nifty"]["price"] > 0
    assert s["usdinr"] and s["brent"]
