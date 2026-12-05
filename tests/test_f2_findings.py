"""Regression tests for the Phase 1 review findings C3, C4, I4-I8 and related minors."""
import shutil
from datetime import date
from pathlib import Path

import pytest

from engine import fundamentals as fd
from engine import funds, market, news, planner, scoring, stock_check, symbols
from engine import screener_import as si
from tests.test_fundamentals import make
from tests.test_stock_check import make_deps, run

FIXD = Path(__file__).parent / "fixtures"
SCR = FIXD / "screener"


# ---------------- C3 ----------------
@pytest.mark.parametrize("industry", ["Steel", "Building Materials", "Oil & Gas Refining & Marketing",
                                      "Other Industrial Metals & Mining", "Aluminum", "Thermal Coal",
                                      "Metals & Mining"])
def test_c3_yfinance_industries_are_cyclical(industry):
    assert fd.is_cyclical(industry) is True


def test_c3_steel_is_cyclical():
    v = fd.valuation(make(industry="Steel"))
    assert v["band"] == "Cycle-based"


def test_c3_cyclical_from_company_name_and_sector():
    assert fd.is_cyclical("Confectioners", None, "Balrampur Chini Mills Ltd") is True
    assert fd.is_cyclical("", "Basic Materials Steel", None) is True
    assert fd.is_cyclical("IT Services", "Technology", "Tata Consultancy Services Ltd") is False
    assert fd.is_cyclical("Environmental Services") is False  # 'iron' inside a word must not match


def test_c3_negative_pe_warns_for_cyclical():
    v = fd.valuation(make(industry="Steel", pe_current=-8.0))
    assert any("negative" in w.lower() for w in v["warnings"])


def test_c3_cyclical_pb_vs_range_and_late_cycle():
    f = make(industry="Steel", price=200.0, book_value_per_share=100.0, pb_history=[1.0, 1.5, 2.0, 1.2, 1.0],
             operating_profit=[10.0] * 10, sales=[100.0] * 10)
    v = fd.valuation(f)
    assert v["pb_vs_10y_range_pct"] == pytest.approx(100.0)  # P/B 2.0 is the top of its range
    assert v["late_cycle"] is True


def test_c3_import_derives_bvps_and_pb_history():
    d = si.load("TCS", directory=SCR, resolver=lambda q: {"status": "ok", "symbol": "TCS", "yf_ticker": "TCS.NS"},
                industry_lookup=lambda s: ("IT Services", False))
    assert d["book_value_per_share"] and d["book_value_per_share"] > 0
    assert len(d["pb_history"]) == len(d["years"])
    assert any(p is not None for p in d["pb_history"])


# ---------------- C4 ----------------
def _one(title, summary=""):
    return news.classify([{"date": "2026-11-20", "source": "ET", "title": title, "summary": summary,
                           "url": "https://x.example/" + str(abs(hash(title))), "kind": "headline"}])[0]


@pytest.mark.parametrize("title", [
    "SEBI bars promoter from markets for fund diversion; company says no fraud at listed entity",
    "Promoter pledge reduced at group firm; SEBI orders forensic audit of XYZ",
    "ED raids promoter premises in money laundering case",
    "SFIO probe ordered into accounting irregularities at XYZ",
    "CBI registers case against XYZ chairman",
    "Promoter barred by SEBI from securities market",
    "Alleged fund diversion at XYZ subsidiary",
    "Diversion of funds suspected at XYZ",
])
def test_c4_failing_examples_are_serious(title):
    r = _one(title)
    assert r["severity"] == "serious" and r["matched_rule"], title


def test_c4_sebi_bars_promoter_fund_diversion_serious():
    r = _one("SEBI bars promoter from markets for fund diversion; company says no fraud at listed entity")
    assert r["label"] == "Red flag" and r["severity"] == "serious"


def test_c4_negation_still_cancels_adjacent_match():
    assert _one("Acme says there is no fraud at the company")["severity"] != "serious"
    # R21: "in favour of" / "quash" are no longer negations (they hid upheld actions); bias is to false positives
    assert _one("SEBI order in favour of Acme quashes penalty")["severity"] == "serious"


def test_c4_claude_may_raise_but_never_lower():
    it = {"date": "2026-11-20", "source": "ET", "title": "Acme chairman held for questioning",
          "summary": "", "url": "https://x/1", "kind": "headline",
          "severity": "serious", "raised_by": "claude", "raise_reason": "arrest of chairman by agency"}
    r = news.classify([it])[0]
    assert r["severity"] == "serious" and r["label"] == "Red flag" and r["raised_by"] == "claude"
    lowered = {**it, "title": "SEBI bars promoter of Acme", "severity": "normal", "raised_by": "claude",
               "raise_reason": "x"}
    assert news.classify([lowered])[0]["severity"] == "serious"
    no_reason = {**it, "raise_reason": ""}
    assert news.classify([no_reason])[0]["severity"] != "serious"


# ---------------- I4 ----------------
def _stock(sym, verdict=None, price=100):
    c = {"symbol": sym, "name": sym, "price": price, "kind": "stock"}
    if verdict is not None:
        c["verdict"] = verdict
    return c


FUNDC = {"symbol": None, "code": "1", "name": "Idx", "price": 150.0, "verdict": "Good core fund", "kind": "fund"}


def test_i4_unchecked_stock_excluded():
    p = planner.plan(10000, "lump", "Balanced", [FUNDC, _stock("AAA", "Unchecked"), _stock("BBB", "Buy now")])
    assert [l["symbol"] for l in p["lines"] if l["type"] == "stock"] == ["BBB"]
    assert any("AAA" in w for w in p["warnings"])


def test_i4_missing_verdict_excluded():
    p = planner.plan(10000, "lump", "Balanced", [FUNDC, _stock("AAA")])
    assert not [l for l in p["lines"] if l["type"] == "stock"]
    assert any("AAA" in w for w in p["warnings"])


def test_i4_fund_without_verdict_not_core():
    bare = {k: v for k, v in FUNDC.items() if k != "verdict"}
    p = planner.plan(10000, "lump", "Balanced", [bare])
    assert not p["lines"] or all(l["type"] != "fund" for l in p["lines"])
    assert any("no suitable core" in w for w in p["warnings"])


def test_i4_buy_in_parts_stock_allowed():
    p = planner.plan(10000, "lump", "Balanced", [FUNDC, _stock("AAA", "Buy in parts")])
    assert [l["symbol"] for l in p["lines"] if l["type"] == "stock"] == ["AAA"]


def test_i4_etf_needs_poor_buy_false():
    etf = {"symbol": "E", "name": "E", "price": 100.0, "verdict": "Good core fund", "kind": "etf"}
    p = planner.plan(10000, "lump", "Balanced", [etf])
    assert not [l for l in p["lines"] if l["type"] == "etf"]


# ---------------- I5 ----------------
def test_i5_market_failure_mood_unknown(monkeypatch):
    def boom(t):
        raise ValueError("down")
    monkeypatch.setattr(market, "_fetch", boom)
    s = market.snapshot(use_cache=False)
    assert s["mood"] == "Unknown" and s["warnings"]
    assert market.advice("Unknown")


def test_i5_stock_check_unknown_mood_never_buy_now(tmp_path):
    deps = make_deps(tmp_path, market=lambda ov=None: {"mood": "Unknown", "as_of": "2026-12-04",
                                                       "warnings": ["Nifty history unavailable"]})
    out = run(tmp_path, deps=deps, news_file=_empty_news(tmp_path))
    assert out["market_mood"] == "Unknown"
    assert out["verdict"]["verdict"] != "Buy now"
    assert any("market" in m.lower() for m in out["missing"])
    assert any("market data" in r.lower() for r in out["verdict"]["reasons"])


def test_i5_market_exception_becomes_unknown(tmp_path):
    def bad(ov=None):
        raise RuntimeError("yf down")
    out = run(tmp_path, deps=make_deps(tmp_path, market=bad), news_file=_empty_news(tmp_path))
    assert out["market_mood"] == "Unknown"


def test_i5_scoring_unknown_is_not_calm():
    q, t = {"pass": True}, {"trend": "healthy"}
    v = {"band": "Fair"}
    assert scoring.stock_verdict(q, v, t, "Calm", [])["verdict"] == "Buy now"
    assert scoring.stock_verdict(q, v, t, "Unknown", [])["verdict"] == "Buy in parts"


# ---------------- I6 ----------------
KITE_HEAD = ("instrument_token,exchange_token,tradingsymbol,name,last_price,expiry,strike,tick_size,lot_size,"
             "instrument_type,segment,exchange\n")
KITE_ROWS = [
    ("HDFCBANK", "HDFC BANK"), ("HDFCNIFBAN", "HDFC NIFTY BANK ETF"),
    ("HDFCPVTBAN", "HDFC NIFTY PRIVATE BANK ETF"), ("HDFCPSUBK", "HDFC NIFTY PSU BANK ETF"),
    ("TCS", "TATA CONSULTANCY SERV LT"), ("BANKBEES", "NIPPON INDIA ETF NIFTY BANK BEES"),
]


@pytest.fixture
def real_kite(data_dir, monkeypatch):
    cache = data_dir / "cache"
    cache.mkdir(parents=True)
    body = "".join(f"{i},{i},{s},{n},0,,0,0.05,1,EQ,NSE,NSE\n" for i, (s, n) in enumerate(KITE_ROWS, 1))
    (cache / f"kite_instruments_{date.today().isoformat()}.csv").write_text(KITE_HEAD + body)
    monkeypatch.setattr(symbols, "_download", lambda: (_ for _ in ()).throw(AssertionError("net")))


def test_i6_hdfc_bank_resolves_to_hdfcbank(real_kite):
    for q in ("HDFC Bank", "HDFC BANK LTD", "hdfc bank limited"):
        r = symbols.resolve(q)
        assert r["status"] == "ok" and r["symbol"] == "HDFCBANK", q


def test_i6_abbreviated_kite_name_matches_full_name(real_kite):
    r = symbols.resolve("TATA CONSULTANCY SERVICES LTD")
    assert r["status"] == "ok" and r["symbol"] == "TCS"


def test_i6_etfs_ranked_below_companies(real_kite):
    r = symbols.resolve("HDFC")
    assert r["status"] == "ambiguous"
    assert r["candidates"][0]["symbol"] == "HDFCBANK"


def test_i6_hdfc_bank_file_found(real_kite, tmp_path):
    d = tmp_path / "screener"
    d.mkdir()
    shutil.copy(SCR / "HDFC Bank.xlsx", d / "HDFC Bank.xlsx")
    p = si.find_file("HDFCBANK", directory=d)  # real resolver, real file name
    assert p is not None and p.name == "HDFC Bank.xlsx"
    assert si.find_file("TCS", directory=d) is None


def test_i6_ambiguous_resolver_with_symbol_among_candidates_matches(tmp_path):
    d = tmp_path / "screener"
    d.mkdir()
    shutil.copy(SCR / "HDFC Bank.xlsx", d / "HDFC Bank.xlsx")

    def amb(q):
        return {"status": "ambiguous", "symbol": None,
                "candidates": [{"symbol": "HDFCBANK", "name": "HDFC BANK"},
                               {"symbol": "HDFCNIFBAN", "name": "HDFC NIFTY BANK ETF"}]}
    assert si.find_file("HDFCBANK", directory=d, resolver=amb).name == "HDFC Bank.xlsx"
    assert si.find_file("HDFCNIFBAN", directory=d, resolver=amb) is None


# ---------------- I7 ----------------
def _bank(**o):
    f = make(is_financial=True, financial_type="bank", roa_pct=[1.5] * 5, gnpa_pct=[2.0, 1.9, 1.8, 1.7, 1.6],
             pledge_pct=0.0)
    f.update(o)
    return f


def test_i7_insurer_not_bank_rule():
    q = fd.business_quality(_bank(financial_type="insurer", roa_pct=[0.5] * 5))
    assert q["pass"] is None and q["confidence"] == "low"
    assert not any(c["pass"] is False for c in q["checks"].values())
    assert any("insurers need sector-specific metrics" in c["note"] for c in q["checks"].values())
    assert "roa" not in q["checks"] or q["checks"]["roa"]["pass"] is None


def test_i7_nbfc_uses_its_own_roa_threshold():
    assert fd.business_quality(_bank(financial_type="nbfc", roa_pct=[1.2] * 5))["pass"] is False
    assert fd.business_quality(_bank(financial_type="nbfc", roa_pct=[1.7] * 5))["pass"] is True
    assert fd.business_quality(_bank(financial_type="bank", roa_pct=[1.2] * 5))["pass"] is True


def test_i7_industry_lookup_failure_is_unclassified(tmp_path):
    def boom(sym):
        raise RuntimeError("no net")
    d = si.load("HDFCBANK", directory=_hdfc_dir(tmp_path),
                resolver=lambda q: {"status": "ok", "symbol": "HDFCBANK", "yf_ticker": "H.NS"},
                industry_lookup=boom)
    assert d["is_financial"] is None
    q = fd.business_quality(d)
    assert q["pass"] is None and q["confidence"] == "low"
    assert any("could not classify" in c["note"] for c in q["checks"].values())


def test_i7_parse_classifies_financial_types(tmp_path):
    kw = dict(resolver=lambda q: {"status": "ok", "symbol": "HDFCBANK", "yf_ticker": "H.NS"})
    dd = _hdfc_dir(tmp_path)
    assert si.load("HDFCBANK", directory=dd, industry_lookup=lambda s: ("Banks - Regional", True), **kw)["financial_type"] == "bank"
    assert si.load("HDFCBANK", directory=dd, industry_lookup=lambda s: ("Insurance - Life", True), **kw)["financial_type"] == "insurer"
    assert si.load("HDFCBANK", directory=dd, industry_lookup=lambda s: ("Credit Services", True), **kw)["financial_type"] == "nbfc"


def _hdfc_dir(tmp_path):
    d = tmp_path / "scr"
    d.mkdir(exist_ok=True)
    shutil.copy(SCR / "HDFC Bank.xlsx", d / "HDFCBANK.xlsx")
    return d


# ---------------- I8 ----------------
def _empty_news(tmp_path):
    p = tmp_path / "news.json"
    p.write_text("[]")
    return str(p)


def test_i8_no_news_caps_buy_now(tmp_path):
    out = run(tmp_path, deps=make_deps(tmp_path))  # no news file; rising prices, Calm market, Cheap TCS
    assert out["verdict"]["verdict"] != "Buy now"
    assert "news not checked" in out["missing"]
    assert "news_not_checked" in out["verdict"]["overrides"] or out["verdict"]["verdict"] != "Buy in parts"


def test_i8_buy_now_allowed_with_news_file(tmp_path):
    out = run(tmp_path, deps=make_deps(tmp_path), news_file=_empty_news(tmp_path))
    assert "news not checked" not in out["missing"]


def test_i8_fundamentals_as_of_in_output(tmp_path, capsys):
    out = run(tmp_path, deps=make_deps(tmp_path), news_file=_empty_news(tmp_path))
    assert out["fundamentals_as_of"] and len(out["fundamentals_as_of"]) == 10


# ---------------- T13 / Minor 12, Minor 7 ----------------
def test_t13_index_fund_without_benchmark_is_insufficient_data():
    m = {"plan": "direct", "is_index": True, "tracking_error": None, "category_quartile": 1}
    assert funds.verdict(m) == "Insufficient data"


def test_t13_unknown_plan_is_not_good():
    m = {"plan": None, "is_index": True, "tracking_error": 0.2, "category_quartile": 1}
    assert funds.verdict(m) == "Insufficient data"


def test_a5a_cheap_band_wording():
    v = scoring.stock_verdict({"pass": True}, {"band": "Cheap"}, {"trend": "healthy"}, "Calm", [])
    assert "Cheap" in v["reasons"][0] and "Fairly priced" not in v["reasons"][0]
    v = scoring.stock_verdict({"pass": True}, {"band": "Fair"}, {"trend": "healthy"}, "Calm", [])
    assert "Fairly priced" in v["reasons"][0]
