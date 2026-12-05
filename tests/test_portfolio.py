from datetime import date

from engine import portfolio, store

TODAY = date(2026, 12, 5)


def H(symbol, qty, avg, buy_date="2024-01-01", broker="kite", kind="equity", last=None):
    return {"broker": broker, "symbol": symbol, "isin": None, "qty": qty, "avg_price": avg,
            "buy_date": buy_date, "kind": kind, "last_price": last}


def good(price=100.0, trend="healthy", **kw):
    d = {"price": price, "trend": {"trend": trend, "dma200": 90.0}, "quality": {"pass": True},
         "news": {"red_flags": []}, "results": {"verdict": "Steady", "audit_modified": False},
         "smart_money": {"promoter_selling_with_pledge_rise": False}, "industry": "IT",
         "market_cap_cr": 100000, "missing": []}
    d.update(kw)
    return d


def deps(checks, band="Balanced"):
    prof = {"band": band, "limits": {"smallcap_max": 0.15, "single_stock_max": 0.15}}
    return {"check": lambda s: checks[s], "profile": lambda: prof, "today": lambda: TODAY}


def run(hs, checks, **kw):
    # spread so no position breaches the trim limit unless a test wants it
    return portfolio.review(hs, deps=deps(checks), **kw)


def call_of(out, sym):
    return next(h for h in out["holdings"] if h["symbol"] == sym)


def spread(n=8):
    hs = [H(f"S{i}", 10, 100.0) for i in range(n)]
    return hs, {f"S{i}": good() for i in range(n)}


def test_price_weak_business_fine_is_watch():
    hs, ch = spread()
    ch["S0"] = good(trend="weak")
    c = call_of(run(hs, ch), "S0")
    assert c["call"] == "Watch" and c["price_health"] == "weak" and c["business_health"] == "healthy"
    assert any("200" in r or "trend" in r for r in c["reasons"])  # states what would change it


def test_healthy_is_hold():
    hs, ch = spread()
    c = call_of(run(hs, ch), "S0")
    assert c["call"] == "Hold" and c["thesis_status"] == "none"


def test_concentration_over_15_trims():
    hs = [H("BIG", 100, 100.0), H("A", 10, 100.0), H("B", 10, 100.0)]
    ch = {"BIG": good(), "A": good(), "B": good()}
    out = run(hs, ch)
    c = call_of(out, "BIG")
    assert c["call"] == "Trim" and c["position_pct"] > 15
    assert out["concentration"][0]["symbol"] == "BIG"
    assert any(l["symbol"] == "BIG" and l["side"] == "SELL" for l in out["sell_lines"])


def test_price_weakness_alone_never_trims_or_exits():
    hs, ch = spread()
    ch["S0"] = good(trend="weak", price=10.0)
    assert call_of(run(hs, ch), "S0")["call"] == "Watch"


def test_weak_price_and_weakening_business_trims():
    hs, ch = spread()
    ch["S0"] = good(trend="weak", results={"verdict": "Weak", "audit_modified": False})
    c = call_of(run(hs, ch), "S0")
    assert c["call"] == "Trim" and c["business_health"] == "weakening"


def test_serious_flag_exits():
    hs, ch = spread()
    ch["S0"] = good(news={"red_flags": [{"label": "Red flag", "severity": "serious", "title": "SEBI order"}]})
    c = call_of(run(hs, ch), "S0")
    assert c["call"] == "Exit" and c["business_health"] == "failed"
    assert any(l["symbol"] == "S0" and l["qty"] == 10 for l in run(hs, ch)["sell_lines"])


def test_quality_fail_exits():
    hs, ch = spread()
    ch["S0"] = good(quality={"pass": False})
    assert call_of(run(hs, ch), "S0")["call"] == "Exit"


def test_promoter_selling_with_pledge_exits():
    hs, ch = spread()
    ch["S0"] = good(smart_money={"promoter_selling_with_pledge_rise": True})
    assert call_of(run(hs, ch), "S0")["call"] == "Exit"


def test_broken_thesis_exits_and_intact_thesis_with_weak_price_watches():
    hs, ch = spread()
    out = run(hs, ch, thesis_status={"S0": "broken"})
    assert call_of(out, "S0")["call"] == "Exit" and call_of(out, "S0")["thesis_status"] == "broken"
    ch["S1"] = good(trend="weak")
    out = run(hs, ch, thesis_status={"S1": "intact"})
    assert call_of(out, "S1")["call"] == "Watch"


def test_weakening_thesis_with_weak_price_trims():
    hs, ch = spread()
    ch["S0"] = good(trend="weak")
    assert call_of(run(hs, ch, thesis_status={"S0": "weakening"}), "S0")["call"] == "Trim"


def test_missing_business_data_listed_not_healthy():
    hs, ch = spread()
    ch["S0"] = good(quality={"pass": None}, missing=["news not checked", "smart money not checked"],
                    results=None, smart_money=None)
    c = call_of(run(hs, ch), "S0")
    assert c["business_health"] == "unknown" and c["call"] in ("Watch",)
    assert "news not checked" in c["missing"] and any("quality" in m for m in c["missing"])
    assert any("results" in m for m in c["missing"])


def test_stcg_near_ltcg_note():
    hs, ch = spread()
    hs[0] = H("S0", 10, 80.0, buy_date="2026-01-09")  # 330 days held
    ch["S0"] = good(trend="weak", results={"verdict": "Weak", "audit_modified": False})
    c = call_of(run(hs, ch), "S0")
    assert c["call"] == "Trim"
    assert c["tax"]["lots"][0]["type"] == "STCG" and c["tax"]["lots"][0]["held_days"] == 330
    assert "wait 36 days" in c["tax"]["note"] and "long-term" in c["tax"]["note"]


def test_unknown_buy_date_tax_note():
    hs, ch = spread()
    hs[0] = H("S0", 10, 80.0, buy_date=None)
    ch["S0"] = good(quality={"pass": False})
    c = call_of(run(hs, ch), "S0")
    assert "unknown, check your broker tradebook" in c["tax"]["note"]
    assert c["tax"]["total_tax"] is None


def test_tradebook_gives_buy_dates():
    hs, ch = spread()
    hs[0] = H("S0", 10, 80.0, buy_date=None)
    ch["S0"] = good(quality={"pass": False})
    tb = [{"symbol": "S0", "side": "BUY", "qty": 10, "date": "2020-01-01"}]
    c = call_of(run(hs, ch, tradebook=tb), "S0")
    assert c["tax"]["lots"][0]["type"] == "LTCG"


def test_harvest_suggestion_uses_remaining_exemption():
    hs, ch = spread(4)
    hs[0] = H("S0", 100, 50.0, buy_date="2020-01-01")  # gain 50/share -> 5000 LT
    out = run(hs, ch, realised_ltcg=120000)  # 5000 of exemption left
    assert out["ltcg_unused_this_fy"] == 5000
    h = out["harvest_suggestion"]
    assert h["remaining_exemption"] == 5000
    assert sum(x["gain"] for x in h["lines"]) <= 5000 and h["lines"]
    out = run(hs, ch, realised_ltcg=100000)  # 25000 left, but total LT gain per share limits
    assert out["harvest_suggestion"]["lines"][0]["symbol"] in {f"S{i}" for i in range(4)}


def test_harvest_never_suggests_stcg():
    hs = [H("S0", 100, 50.0, buy_date="2026-10-01"), H("S1", 100, 50.0, buy_date=None)]
    ch = {"S0": good(), "S1": good()}
    out = run(hs, ch)
    assert out["harvest_suggestion"]["lines"] == []
    assert out["ltcg_unused_this_fy"] == 125000


def test_realised_from_live_orders_counts_and_paper_ignored():
    hs, ch = spread(4)
    store.append_jsonl("orders.jsonl", {"ts": "2026-08-01T10:00:00+00:00", "event": "broker_response",
                                        "paper": False, "line": {"side": "SELL", "symbol": "S0", "qty": 10,
                                                                 "limit_price": 150.0}})
    store.append_jsonl("orders.jsonl", {"ts": "2026-08-01T10:00:00+00:00", "event": "paper_fill",
                                        "paper": True, "side": "SELL", "symbol": "S1", "qty": 10, "price": 900.0})
    store.append_jsonl("orders.jsonl", {"ts": "2026-02-01T10:00:00+00:00", "event": "broker_response",
                                        "paper": False, "line": {"side": "SELL", "symbol": "S2", "qty": 10,
                                                                 "limit_price": 999.0}})  # previous FY
    out = run(hs, ch, realised_ltcg=1000)
    assert out["ltcg_unused_this_fy"] == 125000 - 1000 - 500  # (150-100)*10 from S0 only


def test_sell_lines_shape_for_order_desk():
    hs = [H("BIG", 100, 100.0), H("A", 10, 100.0), H("B", 10, 100.0)]
    ch = {"BIG": good(price=101.5), "A": good(), "B": good(quality={"pass": False})}
    out = run(hs, ch)
    assert out["sell_lines"]
    for l in out["sell_lines"]:
        assert set(l) == {"side", "symbol", "qty", "last_price"}
        assert l["side"] == "SELL" and isinstance(l["qty"], int) and l["qty"] > 0 and l["last_price"] > 0
    big = next(l for l in out["sell_lines"] if l["symbol"] == "BIG")
    assert big["last_price"] == 101.5 and big["qty"] < 100
    assert next(l for l in out["sell_lines"] if l["symbol"] == "B")["qty"] == 10


def test_smallcap_share_vs_band_limit():
    hs = [H("SM", 50, 100.0), H("L", 50, 100.0)]
    ch = {"SM": good(market_cap_cr=5000), "L": good(market_cap_cr=90000)}
    out = run(hs, ch)
    assert out["smallcap_share"]["share_pct"] == 50 and out["smallcap_share"]["limit_pct"] == 15
    assert out["smallcap_share"]["over_limit"] is True and out["smallcap_share"]["symbols"] == ["SM"]


def test_sector_mix_and_multi_broker_lots_summed():
    hs = [H("S0", 5, 100.0, broker="kite"), H("S0", 5, 100.0, broker="groww"), H("B", 10, 100.0)]
    ch = {"S0": good(industry="IT"), "B": good(industry="Banks")}
    out = run(hs, ch)
    s0 = call_of(out, "S0")
    assert s0["qty"] == 10 and sorted(s0["brokers"]) == ["groww", "kite"]
    assert {s["sector"]: s["pct"] for s in out["sector_mix"]} == {"IT": 50.0, "Banks": 50.0}


def test_mutual_funds_counted_but_not_stock_checked():
    hs = [H("AXIS FUND", 100, 50.0, kind="mf", last=60.0), H("S0", 10, 100.0)]
    out = run(hs, {"S0": good()})
    mf = call_of(out, "AXIS FUND")
    assert mf["call"] == "Hold" and any("fund-check" in r for r in mf["reasons"])
    assert out["total_value"] == 6000 + 1000


def test_portfolio_review_logs_each_call():
    hs, ch = spread()
    ch["S0"] = good(trend="weak")
    hs.append(H("FUND1", 10, 50.0, kind="mf", last=60.0))
    out = run(hs, ch)
    rows = store.read_jsonl("verdicts.jsonl")
    assert {r["kind"] for r in rows} == {"portfolio"}
    got = {r["symbol"]: r for r in rows}
    assert set(got) == {f"S{i}" for i in range(8)}  # equities only; mf not assessed here
    for h in out["holdings"]:
        if h["kind"] == "equity":
            assert got[h["symbol"]]["verdict"] == h["call"] and got[h["symbol"]]["price"] == h["last_price"]
    assert got["S0"]["verdict"] == "Watch"
