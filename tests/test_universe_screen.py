import shutil
from datetime import date, timedelta
from pathlib import Path

from engine import planner, screener_import as si, universe

FIX = Path(__file__).parent / "fixtures" / "screener"


def test_universe_load_and_age(monkeypatch):
    n100 = universe.load("nifty100")
    mid = universe.load("midcap150")
    assert len(n100) == 100 and len(mid) >= 140
    assert {"symbol", "name", "sector"} <= set(n100[0])
    assert any(r["symbol"] == "TCS" for r in n100)
    assert universe.age_days(today=universe.as_of() + timedelta(days=10)) == 10
    assert universe.stale(today=universe.as_of() + timedelta(days=201)) is True
    assert universe.stale(today=universe.as_of() + timedelta(days=199)) is False


def m(roe=0.25, de=50.0, pe=20.0, sector="Technology", price=100.0, cap=1e12):
    return {"returnOnEquity": roe, "debtToEquity": de, "trailingPE": pe, "sector": sector,
            "marketCap": cap, "currentPrice": price}


def members(*syms):
    return [{"symbol": s, "name": s + " Ltd", "sector": "x"} for s in syms]


def run(table, excl=(), syms=None):
    syms = syms or list(table)
    return planner.screen_stage1("nifty100", "Balanced", list(excl), members=members(*syms),
                                 metrics_lookup=lambda s: table[s])


def test_stage1_filters_roe_de_pe():
    table = {"GOOD": m(), "LOWROE": m(roe=0.10), "HIDEBT": m(de=150.0), "NEGPE": m(pe=-5.0),
             "NOPE": m(pe=None), "BEST": m(roe=0.40, pe=30.0)}
    out = run(table)
    syms = [c["symbol"] for c in out["candidates"]]
    assert syms == ["BEST", "GOOD"]
    c = out["candidates"][0]
    assert c["stage"] == 1 and c["confidence"] == "low" and c["kind"] == "stock"
    assert c["price"] == 100.0 and abs(c["roe_pct"] - 40.0) < 1e-9


def test_stage1_ranks_roe_then_lower_pe():
    table = {"A": m(roe=0.2, pe=30), "B": m(roe=0.2, pe=10), "C": m(roe=0.3, pe=50)}
    assert [c["symbol"] for c in run(table)["candidates"]] == ["C", "B", "A"]


def test_stage1_financials_skip_de():
    table = {"BANKX": m(de=900.0, sector="Financial Services"), "TECH": m(de=900.0)}
    assert [c["symbol"] for c in run(table)["candidates"]] == ["BANKX"]


def test_stage1_drops_sme_and_exclusions():
    table = {"TINY-SM": m(), "TOBACCOCO": m(sector="Tobacco"), "OK": m(), "ALCO": m()}
    out = run(table, excl=["tobacco", "alco"])
    assert [c["symbol"] for c in out["candidates"]] == ["OK"]


def test_stage1_caps_top_10_and_warns_on_missing():
    table = {f"S{i}": m(roe=0.2 + i / 1000) for i in range(15)}

    def lookup(s):
        if s == "BAD":
            raise RuntimeError("boom")
        return table[s]
    out = planner.screen_stage1("nifty100", "Balanced", [], members=members(*table, "BAD"),
                                metrics_lookup=lookup)
    assert len(out["candidates"]) == 10
    assert any("BAD" in w for w in out["warnings"])


def _tcs_load(tmp_path):
    d = tmp_path / "sc"
    d.mkdir()
    shutil.copy(FIX / "TCS.xlsx", d / "TCS.xlsx")
    resolver = lambda q: {"status": "ok", "symbol": "TCS", "name": "Tata Consultancy Services Ltd",
                          "sme": False, "yf_ticker": "TCS.NS", "candidates": []}
    return lambda s: si.load(s, directory=d, resolver=resolver,
                             industry_lookup=lambda sym, yf=None: ("IT - Software", False))


def test_stage2_marks_missing_exports(tmp_path):
    table = {"AAA": m(), "BBB": m(roe=0.3)}

    def fetch(s):
        raise FileNotFoundError(f"No Screener export for {s}")
    out = planner.plan_candidates("nifty100", "Balanced", [], members=members("AAA", "BBB"),
                                  metrics_lookup=lambda s: table[s], fetch_fundamentals=fetch)
    cs = out["candidates"]
    assert [c["symbol"] for c in cs] == ["BBB", "AAA"]
    assert all(c["needs_export"] is True and c["confidence"] == "low" and c["stage"] == 1 for c in cs)
    assert out["exports_to_raise_confidence"] == ["BBB", "AAA"]


def test_stage2_uses_screener_fixture(tmp_path):
    table = {"TCS": m(roe=0.5), "AAA": m()}
    load = _tcs_load(tmp_path)

    def fetch(s):
        if s == "TCS":
            return load(s)
        raise FileNotFoundError(s)
    out = planner.plan_candidates("nifty100", "Balanced", [], members=members("TCS", "AAA"),
                                  metrics_lookup=lambda s: table[s], fetch_fundamentals=fetch)
    tcs = next(c for c in out["candidates"] if c["symbol"] == "TCS")
    assert tcs["stage"] == 2 and tcs.get("needs_export") is not True
    assert tcs["valuation_band"] and tcs["quality_pass"] in (True, False)
    aaa = next(c for c in out["candidates"] if c["symbol"] == "AAA")
    assert aaa["needs_export"] is True
    assert out["exports_to_raise_confidence"] == ["AAA"]


def test_traction_breaks_stage2_ties_only():
    from engine import planner
    f = {"name": "x", "price": 10, "roce_pct": [20] * 10}
    loaded = lambda s: {**f, "name": s}  # noqa: E731
    base = planner.candidates("n", "Balanced", [], constituents=["AAA", "BBB"], fetch_fundamentals=loaded)
    tied = planner.candidates("n", "Balanced", [], constituents=["AAA", "BBB"], fetch_fundamentals=loaded,
                              traction={"AAA": "Fading", "BBB": "Rising"})
    assert [c["symbol"] for c in base["candidates"]] == ["AAA", "BBB"]
    assert [c["symbol"] for c in tied["candidates"]] == ["BBB", "AAA"]
