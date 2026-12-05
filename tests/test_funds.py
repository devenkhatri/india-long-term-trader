import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from engine import cli, funds

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def fake_amfi(monkeypatch):
    monkeypatch.setattr(funds, "_fetch_navall", lambda: (FIX / "amfi_navall.txt").read_text())


def _series(daily_growth, days=1600, noise=None, seed=0):
    idx = pd.bdate_range(end="2026-12-04", periods=days)
    g = np.full(days, daily_growth)
    if noise:
        g = g + np.random.default_rng(seed).normal(0, noise, days)
    return pd.Series(100 * np.cumprod(1 + g), index=idx)


def test_search_prefers_direct(fake_amfi):
    res = funds.search("axis bluechip")
    assert [r["plan"] for r in res[:2]] == ["direct", "regular"] or res[0]["plan"] == "direct"
    assert res[0]["code"] == "120466" and res[0]["option"] == "growth"
    assert all("bluechip" in r["name"].lower() for r in res)
    assert funds.search("zzz nothing") == []


def test_search_parses_fields(fake_amfi):
    r = funds.search("nifty next 50")[0]
    assert r["code"] == "120718" and r["nav"] == 17.22 and r["date"] == "2026-12-04"


def test_nav_history_parses_mfapi(monkeypatch):
    monkeypatch.setattr(funds, "_fetch_mfapi", lambda code: json.loads((FIX / "nav_history_niftyindex.json").read_text()))
    s = funds.nav_history("120717")
    assert s.index.is_monotonic_increasing and len(s) == 300
    assert s.index[-1] == pd.Timestamp("2026-12-04") and s.iloc[-1] == pytest.approx(155.88)


def test_rolling_beat_pct():
    bench = _series(0.0004)
    better = _series(0.0006)
    worse = _series(0.0002)
    assert funds.rolling_beat_pct(better, bench, years=3) == 100.0
    assert funds.rolling_beat_pct(worse, bench, years=3) == 0.0
    assert funds.rolling_beat_pct(better.iloc[-400:], bench, years=3) is None


def test_tracking_error():
    bench = _series(0.0004, noise=0.01)
    exact = bench * 1.0
    assert funds.tracking_error(exact, bench) == pytest.approx(0.0, abs=1e-9)
    noisy = bench * (1 + np.random.default_rng(1).normal(0, 0.0003, len(bench)))
    te = funds.tracking_error(noisy, bench)
    assert 0.3 < te < 1.2  # ~0.0003*sqrt(252)*100*sqrt(2) ~ 0.67 percent


def test_metrics_cagr_and_flags():
    bench = _series(0.0004)
    fund = _series(0.0005)
    m = funds.metrics("1", bench, nav=fund, name="X Fund - Direct Plan - Growth", expense_ratio=0.2,
                      category_quartile=1, is_index=False, aum_cr=5000)
    assert m["plan"] == "direct" and m["expense_ratio"] == 0.2 and m["aum"] == 5000
    assert m["cagr_3y"] > 0.13 and m["cagr_10y"] is None
    assert m["rolling_3y_beat_pct"] == 100.0


def test_etf_premium_flag(monkeypatch):
    _fake_etf(monkeypatch, close=100.0, volume=5_000_000)  # 50 cr/day
    r = funds.etf_check("NIFTYBEES", inav=99.4)  # ~0.60% premium
    assert r["premium_pct"] == pytest.approx(0.604, abs=0.01)
    assert r["poor_buy"] is True
    assert funds.etf_check("NIFTYBEES", inav=99.9)["poor_buy"] is False


def test_etf_thin_volume_flag(monkeypatch):
    _fake_etf(monkeypatch, close=100.0, volume=5_000)  # 0.05 cr/day
    r = funds.etf_check("THINETF", inav=100.0)
    assert r["avg_traded_value_cr_20d"] == pytest.approx(0.05)
    assert r["poor_buy"] is True


def test_etf_no_inav(monkeypatch):
    _fake_etf(monkeypatch, close=100.0, volume=5_000_000)
    r = funds.etf_check("NIFTYBEES", inav=None)
    assert r["premium_pct"] is None and r["poor_buy"] is not False
    assert any(w.startswith("iNAV not available") for w in r["warnings"])


def _fake_etf(monkeypatch, close, volume):
    from engine import prices
    idx = pd.bdate_range(end="2026-12-04", periods=60)
    df = pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": volume}, index=idx)
    monkeypatch.setattr(prices, "history", lambda symbol, years=10, broker_file=None: df)


def test_regular_plan_better_alternatives():
    assert funds.verdict({"plan": "regular", "is_index": False, "rolling_3y_beat_pct": 80}) == "Better alternatives exist"


def test_verdicts():
    core = {"plan": "direct", "is_index": True, "tracking_error": 0.2, "category_quartile": 1}
    assert funds.verdict(core) == "Good core fund"
    assert funds.verdict({**core, "tracking_error": 0.7}) == "Better alternatives exist"
    assert funds.verdict({**core, "category_quartile": 3}) == "Better alternatives exist"
    assert funds.verdict({**core, "category_quartile": None}) == "Good core fund"
    act = {"plan": "direct", "is_index": False, "rolling_3y_beat_pct": 65}
    assert funds.verdict(act) == "Good satellite fund"
    assert funds.verdict({**act, "rolling_3y_beat_pct": 35}) == "Better alternatives exist"
    assert funds.verdict({**act, "rolling_3y_beat_pct": 50}) == "Better alternatives exist"
    sect = {"plan": "direct", "is_index": False, "is_sector": True, "history_years": 2, "rolling_3y_beat_pct": None}
    assert funds.verdict(sect) == "Avoid"


def test_index_fund_benchmark_warns(monkeypatch):
    monkeypatch.setattr(funds, "_fetch_mfapi", lambda code: json.loads((FIX / "nav_history_niftyindex.json").read_text()))
    s, warns = funds.index_fund_benchmark("120717")
    assert len(s) == 300 and any("proxy" in w for w in warns)


def test_cli_fund_check_ambiguous(fake_amfi, capsys):
    from engine import cli
    cli.COMMANDS["fund-check"](["axis bluechip"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["data"]["needs_choice"] is True
    assert out["data"]["candidates"][0]["plan"] == "direct"


@pytest.mark.live
def test_live_mfapi_nifty50_index_fund():
    s = funds.nav_history("120716")  # UTI Nifty 50 Index Fund (regular growth) - well known
    assert len(s) > 1000 and s.iloc[-1] > 0


def test_cli_fund_check_by_code(fake_amfi, monkeypatch, capsys):
    bench = _series(0.0004)
    monkeypatch.setattr(funds, "nav_history", lambda code: _series(0.00041))
    monkeypatch.setattr(funds, "_fetch_mfapi", lambda code: {"data": []})
    cli.COMMANDS["fund-check"](["120717", "--index", "--expense-ratio", "0.2", "--category-quartile", "1"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["data"]["fund"]["plan"] == "direct"
    assert out["data"]["verdict"] == "Insufficient data"  # no benchmark -> no tracking error (T13)
    assert any("no benchmark" in w for w in out["warnings"])


def test_m13_etf_without_inav_not_clean(monkeypatch):
    _fake_etf(monkeypatch, close=100.0, volume=5_000_000)
    r = funds.etf_check("NIFTYBEES", inav=None)
    assert r["poor_buy"] is None
    assert any("iNAV" in w for w in r["warnings"])
    assert funds.etf_check("NIFTYBEES", inav=99.9)["poor_buy"] is False


def test_fund_check_logs_verdict_with_scheme_code(fake_amfi, monkeypatch, capsys):
    from engine import store
    monkeypatch.setattr(funds, "nav_history", lambda code: _series(0.00041))
    monkeypatch.setattr(funds, "_fetch_mfapi", lambda code: {"data": []})
    cli.COMMANDS["fund-check"](["120717", "--index"])
    out = json.loads(capsys.readouterr().out)
    rows = store.read_jsonl("verdicts.jsonl")
    assert len(rows) == 1
    r = rows[0]
    assert r["kind"] == "fund" and r["verdict"] == out["data"]["verdict"]
    assert r["extra"]["scheme_code"] == "120717"
    assert r["price"] == pytest.approx(float(_series(0.00041).iloc[-1]))
    assert r["symbol"] == out["data"]["fund"]["name"]
