from engine import planner

FUND = {"symbol": None, "code": "120716", "name": "UTI Nifty 50 Index", "price": 150.0,
        "verdict": "Good core fund", "kind": "fund", "index": "nifty50"}
ETF = {"symbol": "NIFTYBEES", "name": "Nippon Nifty BeES", "price": 260.0, "verdict": "Good core fund",
       "kind": "etf", "index": "nifty50", "poor_buy": False}


def stock(sym, price, verdict="Buy now"):
    return {"symbol": sym, "name": sym, "price": price, "verdict": verdict, "kind": "stock"}


STOCKS = [stock("AAA", 500), stock("BBB", 300), stock("CCC", 100), stock("DDD", 90)]


def by_type(p, t):
    return [l for l in p["lines"] if l["type"] == t]


def test_10k_balanced_core_plus_max_two_stocks():
    p = planner.plan(10000, "lump", "Balanced", [FUND] + STOCKS)
    assert len(by_type(p, "fund")) == 1
    assert len(by_type(p, "stock")) == 2
    total = sum(l["amount"] for l in p["lines"]) + p["leftover"]
    assert abs(total - 10000) < 0.01


def test_quantities_floor_and_leftover():
    # 100k balanced: stocks 40k over up to 4 stocks; cap 15% = 15k
    p = planner.plan(100000, "lump", "Balanced", [FUND, stock("AAA", 777), stock("BBB", 333)])
    for l in by_type(p, "stock"):
        assert isinstance(l["quantity"], int)
        assert l["amount"] == l["quantity"] * l["price"]
    fund = by_type(p, "fund")[0]
    spent_stocks = sum(l["amount"] for l in by_type(p, "stock"))
    assert abs(fund["amount"] + spent_stocks - 100000) < 0.01
    assert any("added to the core" in w for w in p["warnings"])
    assert p["leftover"] == 0


def test_etf_core_leftover_reported_as_cash():
    p = planner.plan(10000, "lump", "Balanced", [ETF, stock("AAA", 777)])
    etf = by_type(p, "etf")[0]
    assert etf["quantity"] == int(etf["quantity"])
    assert p["leftover"] > 0
    total = sum(l["amount"] for l in p["lines"]) + p["leftover"]
    assert abs(total - 10000) < 0.01


def test_single_stock_cap():
    p = planner.plan(100000, "lump", "Conservative", [FUND, stock("AAA", 10)],
                     holdings=[{"symbol": "X", "value": 100000}])
    # cap = 10% * 200000 = 20000, but stock sleeve is only 20000 -> equal; use Growth for binding
    p = planner.plan(100000, "lump", "Growth", [FUND, stock("AAA", 10)])
    s = by_type(p, "stock")[0]
    assert s["amount"] <= 0.20 * 100000 + 1e-6
    p = planner.plan(100000, "lump", "Balanced", [FUND, stock("AAA", 10)], holdings=[{"symbol": "X", "value": 100000}])
    assert by_type(p, "stock")[0]["amount"] <= 0.15 * 200000 + 1e-6


def test_wait_and_avoid_excluded():
    p = planner.plan(50000, "lump", "Balanced",
                     [FUND, stock("AAA", 100, "Wait"), stock("BBB", 100, "Avoid"), stock("CCC", 100)])
    assert [l["symbol"] for l in by_type(p, "stock")] == ["CCC"]


def test_poor_etf_swapped_for_index_fund():
    bad = {**ETF, "poor_buy": True}
    p = planner.plan(10000, "lump", "Balanced", [bad, FUND, stock("AAA", 100)])
    assert not by_type(p, "etf")
    assert by_type(p, "fund")[0]["code"] == "120716"


def test_poor_etf_only_warns():
    bad = {**ETF, "poor_buy": True}
    p = planner.plan(10000, "lump", "Balanced", [bad])
    assert any("poor" in w.lower() for w in p["warnings"])


def test_stressed_lump_three_tranches():
    assert planner.plan(10000, "lump", "Balanced", [FUND], mood="Stressed")["tranches"] == 3
    assert planner.plan(10000, "lump", "Balanced", [FUND], mood="Opportunity")["tranches"] == 3
    assert planner.plan(10000, "lump", "Balanced", [FUND], mood="Calm")["tranches"] == 1
    assert planner.plan(10000, "sip", "Balanced", [FUND], mood="Stressed")["tranches"] == 1


def test_sip_mode_monthly_lines():
    p = planner.plan(5000, "sip", "Balanced", [FUND, stock("AAA", 100)])
    assert p["mode"] == "sip"
    assert all("monthly" in l for l in p["lines"])
    assert abs(sum(l["monthly"] for l in p["lines"]) + p["leftover"] - 5000) < 0.01


def test_horizon_under_5_warns():
    p = planner.plan(10000, "lump", "Balanced", [FUND, stock("AAA", 100)], horizon_years=3)
    assert any("equity not suitable" in w for w in p["warnings"])
    assert [l["type"] for l in p["lines"]] == ["fund"]


def test_no_core_candidate_warns():
    p = planner.plan(10000, "lump", "Balanced", [stock("AAA", 100)])
    assert any("core" in w for w in p["warnings"])


def _f(roce, pe_now, quality_ok=True):
    return {"years": [str(2015 + i) for i in range(10)], "roce_pct": [roce] * 10,
            "sales": [100] * 10, "net_profit": [20] * 10, "operating_profit": [30] * 10,
            "cfo": [20] * 10, "borrowings": [10] * 10, "equity": [100] * 10, "eps": [10] * 10,
            "pe_current": pe_now, "pe_history": [20.0] * 10, "promoter_pct": 50,
            "pledge_pct": 0 if quality_ok else 50, "industry": "Software", "is_financial": False,
            "market_cap_cr": 1000, "as_of": "2026-12-01", "price": 100.0}


def test_candidates_ranks_and_excludes():
    data = {"GOOD": _f(30, 20), "CHEAP": _f(20, 12), "BAD": _f(30, 20, False), "TOBACCO": _f(40, 10)}
    data["TOBACCO"]["industry"] = "Tobacco"

    def fetch(sym):
        if sym == "BROKEN":
            raise RuntimeError("no data")
        return data[sym]

    out = planner.candidates("nifty100", "Balanced", ["tobacco"],
                             constituents=["GOOD", "CHEAP", "BAD", "TOBACCO", "BROKEN"], fetch_fundamentals=fetch)["candidates"]
    assert [c["symbol"] for c in out] == ["CHEAP", "GOOD"]
    assert out[0]["kind"] == "stock" and out[0]["valuation_band"] == "Cheap"


def test_plan_cli_with_candidates_file(tmp_path, capsys):
    import json
    from engine import cli
    f = tmp_path / "c.json"
    f.write_text(json.dumps([FUND, STOCKS[0]]))
    cli.main(["plan", "10000", "--candidates-file", str(f), "--band", "Balanced", "--mode", "sip"])
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["data"]["mode"] == "sip"
    assert out["data"]["disclaimer"].startswith("Personal research tool")


def test_better_alternatives_fund_excluded():
    weak = {**FUND, "verdict": "Better alternatives exist"}
    p = planner.plan(10000, "lump", "Balanced", [weak, stock("AAA", 100)])
    assert not by_type(p, "fund")


def test_no_core_left_warns():
    weak = {**FUND, "verdict": "Avoid"}
    p = planner.plan(10000, "lump", "Balanced", [weak, stock("AAA", 100)])
    assert not by_type(p, "fund")
    assert "no suitable core fund supplied; run fund-check" in p["warnings"]


def test_candidates_reports_failed_fetches():
    def fetch(sym):
        if sym == "TCS":
            raise RuntimeError("timeout")
        return _f(30, 20)

    out = planner.candidates("nifty100", "Balanced", [], constituents=["TCS", "GOOD"], fetch_fundamentals=fetch)
    assert [c["symbol"] for c in out["candidates"]] == ["GOOD"]
    assert out["warnings"] == ["TCS: fundamentals unavailable (timeout)"]


def test_conservative_drops_expensive():
    data = {"CHEAP": _f(30, 12), "PRICEY": _f(30, 40)}
    args = dict(constituents=["CHEAP", "PRICEY"], fetch_fundamentals=data.__getitem__)
    cons = planner.candidates("nifty100", "Conservative", [], **args)["candidates"]
    assert [c["symbol"] for c in cons] == ["CHEAP"]
    bal = planner.candidates("nifty100", "Balanced", [], **args)["candidates"]
    assert [c["symbol"] for c in bal] == ["CHEAP", "PRICEY"]


def test_m13_unchecked_etf_swapped_for_index_fund_or_warns():
    unknown = {**ETF, "poor_buy": None}
    p = planner.plan(10000, "lump", "Balanced", [unknown, FUND, stock("AAA", 100)])
    assert not by_type(p, "etf")
    assert by_type(p, "fund")[0]["code"] == "120716"
    p = planner.plan(10000, "lump", "Balanced", [unknown])
    assert not by_type(p, "etf") and p["warnings"]
