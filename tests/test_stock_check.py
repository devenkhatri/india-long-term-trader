import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from engine import screener_import as si
from engine import stock_check, store

FIX = Path(__file__).parent / "fixtures" / "screener"


def _resolver(q):
    return {"status": "ok", "symbol": q.upper(), "yf_ticker": q.upper() + ".NS"}


def prices(last=100.0, n=300, rising=True):
    idx = pd.bdate_range(end="2026-12-04", periods=n)
    if rising:
        c = pd.Series([last * (0.7 + 0.3 * i / (n - 1)) for i in range(n)], index=idx)
    else:
        c = pd.Series([last] * n, index=idx)
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * 0.995, "close": c, "volume": 1000.0})


def make_deps(tmp_path, last=3412.5, **over):
    d = tmp_path / "screener"
    d.mkdir(exist_ok=True)
    shutil.copy(FIX / "TCS.xlsx", d / "TCS.xlsx")
    deps = {
        "resolve": lambda q: {"status": "ok", "symbol": "TCS", "name": "Tata Consultancy Services Ltd",
                              "sme": False, "yf_ticker": "TCS.NS", "candidates": []},
        "status": lambda s: si.status(s, directory=d, resolver=_resolver),
        "load": lambda s: si.load(s, directory=d, resolver=_resolver,
                                  industry_lookup=lambda x: ("IT Services", False)),
        "history": lambda s, broker_file=None: prices(last),
        "market": lambda ov=None: {"mood": "Calm", "as_of": "2026-12-04", "warnings": []},
        "peers_find": lambda *a, **k: [],
        "peers_table": lambda syms: [],
    }
    deps.update(over)
    return deps


def run(tmp_path, query="TCS", deps=None, **kw):
    return stock_check.run(query, deps=deps or make_deps(tmp_path), **kw)


def test_quantity_floor_and_leftover(tmp_path):
    out = run(tmp_path, amount=20000)
    assert out["quantity"] == 5 and out["leftover"] == pytest.approx(2937.5)


def test_amount_below_one_share(tmp_path):
    out = run(tmp_path, amount=2000)
    assert out["quantity"] == 0 and out["leftover"] == 2000
    assert "one share" in out["quantity_note"]


def test_verdict_logged(tmp_path):
    out = run(tmp_path)
    rows = store.read_jsonl("verdicts.jsonl")
    assert rows[-1]["kind"] == "stock" and rows[-1]["symbol"] == "TCS"
    assert rows[-1]["verdict"] == out["verdict"]["verdict"]
    assert "confidence" in rows[-1]["extra"] and "missing" in rows[-1]["extra"]


def test_sme_stock_has_warning(tmp_path):
    deps = make_deps(tmp_path, resolve=lambda q: {"status": "ok", "symbol": "XYZ-SM", "name": "Xyz Ltd",
                                                  "sme": True, "yf_ticker": "XYZ.NS", "candidates": []})
    base = make_deps(tmp_path)
    deps["status"] = lambda s: base["status"]("TCS")
    deps["load"] = lambda s: base["load"]("TCS")
    out = run(tmp_path, "xyz", deps=deps)
    assert out["sme_warning"] and "SME" in out["sme_warning"]
    assert out["verdict"]["verdict"] not in ("Buy now", "Buy in parts")


def test_ambiguous_symbol_returns_candidates_not_verdict(tmp_path):
    cands = [{"symbol": "HDFCBANK", "name": "HDFC Bank"}, {"symbol": "HDFCLIFE", "name": "HDFC Life"}]
    deps = make_deps(tmp_path, resolve=lambda q: {"status": "ambiguous", "symbol": None, "candidates": cands})
    out = run(tmp_path, "HDFC", deps=deps)
    assert out["status"] == "ambiguous" and out["candidates"] == cands
    assert "verdict" not in out or out["verdict"] is None
    assert store.read_jsonl("verdicts.jsonl") == []


def test_not_found(tmp_path):
    deps = make_deps(tmp_path, resolve=lambda q: {"status": "not_found", "symbol": None, "candidates": []})
    assert run(tmp_path, "qqq", deps=deps)["status"] == "not_found"


def test_missing_export_caps_at_wait(tmp_path):
    deps = make_deps(tmp_path, status=lambda s: {"exists": False, "path": None, "file_date": None, "stale": None})
    out = run(tmp_path, deps=deps)
    assert out["status"] == "needs_export"
    assert out["instruction"] == ("Export Tata Consultancy Services Ltd from Screener.in "
                                  "('Export to Excel') and save it in data/screener/")
    assert out["verdict"]["verdict"] == "Wait"
    assert "fundamentals not available" in out["verdict"]["reasons"]
    assert out["trend"]["trend"] in ("healthy", "weak", "mixed")
    assert "Screener export missing" in out["missing"]
    assert out["quality"] is None


def test_stale_export_continues(tmp_path):
    base = make_deps(tmp_path)
    deps = make_deps(tmp_path, status=lambda s: {**base["status"](s), "stale": True})
    out = run(tmp_path, deps=deps)
    assert out["status"] == "ok" and any("stale" in m for m in out["missing"])


def test_pledge_injected_into_quality(tmp_path):
    out = run(tmp_path, pledge_pct=80)
    assert out["quality"]["checks"]["pledge"]["pass"] is False
    assert "pledge not verified" not in out["missing"]
    assert run(tmp_path)["quality"]["checks"]["pledge"]["pass"] is None
    assert "pledge not verified" in run(tmp_path)["missing"]


def test_serious_news_flag_avoids(tmp_path):
    nf = tmp_path / "news.json"
    nf.write_text(json.dumps([{"date": "2026-11-20", "source": "x", "kind": "announcement",
                               "title": "SEBI orders forensic audit of company",
                               "summary": "SEBI has ordered a forensic audit and barred promoters", "url": "u"}]))
    out = run(tmp_path, news_file=str(nf))
    assert out["news"]["red_flags"]
    assert out["verdict"]["verdict"] == "Avoid"


def test_tcs_end_to_end_with_fixtures(tmp_path):
    nf = tmp_path / "news.json"
    nf.write_text("[]")
    out = run(tmp_path, amount=20000, news_file=str(nf))
    assert out["status"] == "ok" and out["symbol"] == "TCS"
    assert out["verdict"]["verdict"] in ("Buy now", "Buy in parts")
    assert out["confidence"] == "medium"
    assert out["market_mood"] == "Calm"
    assert out["trend"]["trend"] == "healthy"
    assert out["results"]["verdict"] in {"Strong", "Steady", "Mixed", "Weak"}
    for k in ("quality", "valuation", "peers", "news", "missing", "sme_warning", "name"):
        assert k in out


def test_i8_no_news_caps_at_wait_no_handoff(tmp_path):
    out = run(tmp_path, amount=20000)  # no news file
    v = out["verdict"]
    assert v["verdict"] == "Wait"
    assert "news not checked \u2014 run news-check first" in v["reasons"]
    assert out["order_handoff_allowed"] is False
    assert "news not checked" in out["missing"]


def test_i8_news_checked_allows_handoff_only_for_buy_verdicts(tmp_path):
    nf = tmp_path / "news.json"
    nf.write_text("[]")
    out = run(tmp_path, amount=20000, news_file=str(nf))
    assert out["order_handoff_allowed"] is (out["verdict"]["verdict"] in ("Buy now", "Buy in parts"))


def test_stock_check_passes_smart_to_scoring(tmp_path, monkeypatch):
    seen = {}
    from engine import scoring
    real = scoring.stock_verdict

    def spy(*a, **k):
        seen["smart"] = a[6] if len(a) > 6 else k.get("smart")
        return real(*a, **k)

    monkeypatch.setattr(scoring, "stock_verdict", spy)
    f = tmp_path / "smart-TCS.json"
    f.write_text(json.dumps({"items": [{"date": "2026-12-01", "person_or_entity": "P", "category": "promoter",
                                        "action": "sell", "value_cr": 5, "qty": 1}]}))
    out = run(tmp_path, smart_file=str(f), market_cap_cr=1200000.0)
    assert seen["smart"]["partial"] is True
    assert out["smart_money"]["traction"] in ("Rising", "Neutral", "Fading")
    assert "smart money not checked" not in out["missing"]


def test_stock_check_no_smart_file_marks_missing(tmp_path):
    out = run(tmp_path)
    assert "smart money not checked" in out["missing"] and out["smart_money"] is None
