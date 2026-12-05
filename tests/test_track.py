import json

import pandas as pd
import pytest

from engine import cli, store, track

TODAY = "2026-12-01"


def _series(start, days, p0, p1):
    idx = pd.date_range(start, periods=days, freq="D")
    return pd.Series([p0 + (p1 - p0) * i / (days - 1) for i in range(days)], index=idx)


def _hist(table):
    def h(symbol):
        return table[symbol]
    return h


def _v(kind, sym, verdict, price, d="2026-01-01", **extra):
    return {"date": d, "kind": kind, "symbol": sym, "verdict": verdict, "price": price, "extra": extra}


def _flat_nifty(p0=100.0, p1=100.0):
    return _series("2025-12-01", 400, p0, p1)


def test_excess_return_math():
    s = _series("2025-12-01", 400, 100, 100)
    s.loc[pd.Timestamp("2026-04-02"):] = 110.0
    table = {"AAA": s, "^NSEI": _flat_nifty()}
    perf = track.performance([_v("stock", "AAA", "Buy now", 100.0)], history=_hist(table), today=TODAY)
    h = perf["groups"]["stock:Buy now"]["horizons"]["91"]
    assert h["n"] == 1 and h["avg_return_pct"] == pytest.approx(10.0)
    tri = 1.3 * 91 / 365
    assert h["avg_excess_vs_nifty_tri_pct"] == pytest.approx(10.0 - tri, abs=0.01)
    assert h["hit_rate"] == 1.0
    assert "approximate TRI" in perf["tri_note"]


def test_wait_hit_when_price_lower():
    table = {"AAA": _series("2025-12-01", 400, 100, 80), "BBB": _series("2025-12-01", 400, 100, 130),
             "^NSEI": _flat_nifty()}
    vs = [_v("stock", "AAA", "Wait", 100.0), _v("stock", "BBB", "Wait", 100.0)]
    h = track.performance(vs, history=_hist(table), today=TODAY)["groups"]["stock:Wait"]["horizons"]["182"]
    assert h["n"] == 2 and h["hit_rate"] == 0.5


def test_insufficient_under_10():
    table = {"AAA": _series("2025-12-01", 400, 100, 120), "^NSEI": _flat_nifty()}
    h = track.performance([_v("stock", "AAA", "Buy now", 100.0)], history=_hist(table),
                          today=TODAY)["groups"]["stock:Buy now"]["horizons"]["30"]
    assert h["insufficient"] is True
    vs = [_v("stock", f"S{i}", "Buy now", 100.0) for i in range(10)]
    table.update({f"S{i}": table["AAA"] for i in range(10)})
    h = track.performance(vs, history=_hist(table), today=TODAY)["groups"]["stock:Buy now"]["horizons"]["30"]
    assert h["n"] == 10 and h["insufficient"] is False


def test_unreached_horizon_excluded():
    table = {"AAA": _series("2025-12-01", 400, 100, 120), "^NSEI": _flat_nifty()}
    v = _v("stock", "AAA", "Buy now", 100.0, d="2026-11-01")  # only 30 days old
    g = track.performance([v], history=_hist(table), today=TODAY)["groups"]["stock:Buy now"]["horizons"]
    assert g["30"]["n"] == 1
    for k in ("91", "182", "365"):
        assert g[k]["n"] == 0 and g[k]["avg_return_pct"] is None and g[k]["hit_rate"] is None


def test_same_day_duplicates_count_once():
    table = {"AAA": _series("2025-12-01", 400, 100, 120), "^NSEI": _flat_nifty()}
    vs = [_v("stock", "AAA", "Wait", 100.0), _v("stock", "AAA", "Buy now", 100.0)]
    g = track.performance(vs, history=_hist(table), today=TODAY)["groups"]
    assert "stock:Wait" not in g and g["stock:Buy now"]["horizons"]["30"]["n"] == 1


def test_unknown_kind_reported():
    table = {"AAA": _series("2025-12-01", 400, 100, 120), "^NSEI": _flat_nifty()}
    perf = track.performance([_v("mystery", "AAA", "Zap", 100.0)], history=_hist(table), today=TODAY)
    assert perf["unknown_kinds"] == [{"kind": "mystery", "count": 1}]
    assert perf["groups"] == {}


def test_portfolio_calls_and_watch_no_hit_rate():
    table = {"AAA": _series("2025-12-01", 400, 100, 130), "^NSEI": _flat_nifty()}
    vs = [_v("portfolio", "AAA", "Hold", 100.0), _v("portfolio", "AAA", "Trim", 100.0, d="2026-01-02"),
          _v("portfolio", "AAA", "Watch", 100.0, d="2026-01-03")]
    g = track.performance(vs, history=_hist(table), today=TODAY)["groups"]
    assert g["portfolio:Hold"]["horizons"]["182"]["hit_rate"] == 1.0
    assert g["portfolio:Trim"]["horizons"]["182"]["hit_rate"] == 0.0  # stock kept beating Nifty
    assert g["portfolio:Watch"]["horizons"]["182"]["hit_rate"] is None


def test_fund_without_scheme_code_not_scored():
    table = {"^NSEI": _flat_nifty()}
    navs = {"123": _series("2025-12-01", 400, 10, 12)}
    vs = [_v("fund", "Some Fund", "Good core fund", 10.0),
          _v("fund", "Other", "Good core fund", 10.0, scheme_code="123")]
    perf = track.performance(vs, history=_hist(table), nav=lambda c: navs[c], today=TODAY)
    assert perf["not_scored"] == [{"kind": "fund", "symbol": "Some Fund", "reason": "no scheme code logged"}]
    assert perf["groups"]["fund:Good core fund"]["horizons"]["30"]["n"] == 1


def test_since_filter():
    table = {"AAA": _series("2025-12-01", 400, 100, 120), "^NSEI": _flat_nifty()}
    vs = [_v("stock", "AAA", "Buy now", 100.0, d="2026-01-01"), _v("stock", "AAA", "Wait", 100.0, d="2026-03-01")]
    g = track.performance(vs, history=_hist(table), today=TODAY, since="2026-02-01")["groups"]
    assert list(g) == ["stock:Wait"]


def test_paper_and_live_separate():
    table = {"AAA": _series("2025-12-01", 400, 100, 110), "^NSEI": _flat_nifty()}
    orders = [
        {"ts": "2026-06-01T05:00:00+00:00", "event": "paper_fill", "side": "BUY", "symbol": "AAA", "qty": 1,
         "price": 100.0, "paper": True},
        {"ts": "2026-06-01T05:00:00+00:00", "event": "broker_response", "paper": False,
         "line": {"side": "BUY", "symbol": "AAA", "qty": 1, "limit_price": 105.0}, "broker_response": {}},
        {"ts": "2026-06-01T05:00:00+00:00", "event": "proposed", "paper": True},
    ]
    r = track.orders_performance(orders, history=_hist(table), today=TODAY)
    assert r["paper"]["n"] == 1 and r["live"]["n"] == 1
    assert r["paper"]["avg_return_pct"] > r["live"]["avg_return_pct"]
    assert r["paper"]["insufficient"] is True


def test_miscalibration_avoid_outperformed():
    table = {"AAA": _series("2025-12-01", 400, 100, 150), "^NSEI": _flat_nifty()}
    vs = [_v("stock", f"S{i}", "Avoid", 100.0) for i in range(12)]
    table.update({f"S{i}": table["AAA"] for i in range(12)})
    perf = track.performance(vs, history=_hist(table), today=TODAY)
    notes = track.miscalibration(perf)
    assert any("Avoid" in n and "outperformed" in n for n in notes)
    small = track.performance(vs[:2], history=_hist(table), today=TODAY)
    assert track.miscalibration(small) == []


def test_cli_track_record(monkeypatch, capsys):
    store.append_jsonl("verdicts.jsonl", _v("stock", "AAA", "Buy now", 100.0))
    table = {"AAA": _series("2025-12-01", 400, 100, 120), "^NSEI": _flat_nifty()}
    monkeypatch.setattr(track, "_default_history", _hist(table))
    monkeypatch.setattr(track, "_today", lambda: TODAY)
    cli.main(["track-record", "--since", "2026-01-01"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and "stock:Buy now" in out["data"]["verdicts"]["groups"]
    assert "orders" in out["data"] and "miscalibration" in out["data"]


def test_track_scores_logged_fund_and_portfolio():
    from engine import verdicts
    verdicts.log("fund", "Some Fund", "Good core fund", 100.0, {"scheme_code": "999"})
    verdicts.log("portfolio", "ABC", "Hold", 100.0, {})
    rows = [dict(r, date="2026-01-01") for r in store.read_jsonl("verdicts.jsonl")]
    hist = _hist({"^NSEI": _flat_nifty(), "ABC": _series("2025-12-01", 400, 100.0, 120.0)})
    nav = lambda code: _series("2025-12-01", 400, 100.0, 130.0)
    perf = track.performance(rows, history=hist, nav=nav, today=TODAY)
    assert not perf["not_scored"]
    assert perf["groups"]["fund:Good core fund"]["horizons"]["91"]["n"] == 1
    assert perf["groups"]["portfolio:Hold"]["horizons"]["91"]["n"] == 1
