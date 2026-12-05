"""stock-check: combines quality, valuation, trend, results, news, peers and market mood into one verdict."""
import json
import math
from pathlib import Path

from engine import cli, fundamentals, news, peers, scoring, store, verdicts

BUYS = ("Buy now", "Buy in parts")
SME_TEXT = ("SME-platform stock: thin trading, wide spreads, weak disclosure and high manipulation risk. "
            "This tool never recommends SME stocks; the analysis below is shown only because you asked by name.")
CONF_ORDER = ["low", "medium", "high"]


def _default_deps() -> dict:
    from engine import market, prices, results, screener_import, symbols
    from engine import smart_money
    return {
        "resolve": symbols.resolve, "status": screener_import.status, "load": screener_import.load,
        "history": prices.history, "market": market.snapshot, "results": results.analyse,
        "peers_find": peers.find, "peers_table": peers.table, "smart": smart_money.stock_signals, "log": verdicts.log,
    }


def _quantity(amount, price):
    if amount is None or not price:
        return None, None, None
    q = math.floor(amount / price + 1e-9)
    if q < 1:
        return 0, amount, f"Rs {amount:,.0f} is less than the price of one share (Rs {price:,.2f}), so nothing to buy"
    return q, round(amount - q * price, 2), None


def _news(news_file):
    if not news_file:
        return {"items": [], "red_flags": []}
    items = json.loads(Path(news_file).read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = items.get("items", [])
    out = news.classify(items)
    return {"items": out, "red_flags": [i for i in out if i.get("label") == "Red flag"]}


def run(query, amount=None, broker_file=None, news_file=None, latest_quarter_file=None,
        audit_modified=None, pledge_pct=None, market_overrides=None, smart_file=None, market_cap_cr=None,
        *, deps=None) -> dict:
    d = {**_default_deps(), **(deps or {})}
    r = d["resolve"](query)
    if r.get("status") != "ok":
        return {"status": r.get("status", "not_found"), "query": query, "symbol": None,
                "candidates": r.get("candidates", []), "verdict": None}
    sym, name = r["symbol"], r.get("name") or r["symbol"]
    missing: list[str] = []

    # price and trend
    from engine import technicals
    df = d["history"](sym, broker_file=broker_file) if broker_file else d["history"](sym)
    price = float(df["close"].iloc[-1])
    try:
        nifty = d["history"]("NIFTY")
    except Exception:
        nifty = df
        missing.append("Nifty history unavailable for relative strength")
    trend = technicals.price_health(df, nifty)
    data_date = df.index[-1].date().isoformat()

    try:
        mkt = d["market"](market_overrides or {})
        mood = mkt.get("mood") or "Unknown"
        mwarn = list(mkt.get("warnings") or [])
    except Exception as e:
        mood, mwarn = "Unknown", [f"market data unavailable: {e}"]
    if mood == "Unknown":
        missing.append("market data unavailable: mood is Unknown and is treated as not calm")
        missing.extend(f"market: {w}" for w in mwarn)
    smart = None
    if smart_file:
        try:
            smart = d["smart"](sym, json.loads(Path(smart_file).read_text(encoding="utf-8")), market_cap_cr)
        except Exception as e:
            missing.append(f"smart money unreadable: {e}")
    if smart is None:
        missing.append("smart money not checked")
    nws = _news(news_file)
    if not news_file:
        missing.append("news not checked")
    flags = nws["red_flags"]

    st = d["status"](sym)
    sme_warning = SME_TEXT if r.get("sme") else None
    out = {"status": "ok", "symbol": sym, "name": name, "trend": trend, "news": nws, "market_mood": mood,
           "price": price, "data_date": data_date, "sme_warning": sme_warning, "peers": [], "smart_money": smart,
           "fundamentals_as_of": None, "peers_note": None, "quality": None, "valuation": None, "results": None, "instruction": None}

    if not st.get("exists"):
        out["status"] = "needs_export"
        out["instruction"] = f"Export {name} from Screener.in ('Export to Excel') and save it in data/screener/"
        missing.insert(0, "Screener export missing")
        v = scoring.stock_verdict({"pass": None}, None, trend, mood, flags, None, smart)
        if v["verdict"] != "Avoid":
            v = {**v, "verdict": "Wait", "reasons": ["fundamentals not available"], "wait_trigger": None}
        confidence = "low"
    else:
        if st.get("stale"):
            missing.append(f"Screener export is stale (dated {st.get('file_date')})")
        out["fundamentals_as_of"] = st.get("file_date")
        f = d["load"](sym)
        if pledge_pct is not None:
            f["pledge_pct"] = pledge_pct
        else:
            missing.append("pledge not verified")
        out["quality"] = fundamentals.business_quality(f)
        out["valuation"] = fundamentals.valuation(f)
        missing.extend(f"valuation: {w}" for w in out["valuation"].get("warnings", []))
        missing.extend(f"fundamentals: {w}" for w in f.get("warnings", []) if "classify" in w)
        lq = json.loads(Path(latest_quarter_file).read_text(encoding="utf-8")) if latest_quarter_file else None
        try:
            if deps and "results" in deps:
                res = deps["results"](sym, lq, audit_modified)
            else:  # reuse the already-loaded export instead of parsing it twice
                res = d["results"](sym, lq, audit_modified, loader=lambda s: f)
            out["results"] = res
        except Exception as e:
            res = None
            missing.append(f"results not analysed: {e}")
        if audit_modified is None:
            missing.append("audit opinion not checked")
        v = scoring.stock_verdict(out["quality"], out["valuation"], trend, mood, flags, res, smart)
        confidence = out["quality"].get("confidence", "low")
        if missing and confidence == "high":
            confidence = "medium"
        pf = d["peers_find"](sym, k=4)
        out["peers"] = d["peers_table"]([sym] + list(pf))
        out["peers_note"] = peers.note(pf, sym)

    if not news_file and v["verdict"] in BUYS:
        v = {**v, "verdict": "Wait", "wait_trigger": None,
             "overrides": v["overrides"] + ["news_not_checked"],
             "reasons": v["reasons"] + ["news not checked — run news-check first"]}
    if sme_warning and v["verdict"] in BUYS:
        v = {**v, "verdict": "Wait", "wait_trigger": None, "overrides": v["overrides"] + ["sme_not_recommended"],
             "reasons": v["reasons"] + ["SME-platform stocks are never recommended"]}
    out["verdict"] = v
    out["order_handoff_allowed"] = bool(news_file) and v["verdict"] in BUYS
    out["confidence"] = confidence
    out["missing"] = missing
    q, left, qnote = _quantity(amount, price)
    out.update(quantity=q, leftover=left, quantity_note=qnote)
    log = d.get("log", verdicts.log)
    log("stock", sym, v["verdict"], price, {"confidence": confidence, "missing": missing})
    return out


@cli.command("stock-check")
def _cmd(argv: list[str]) -> None:
    usage = ("usage: stock-check <query> [--amount N] [--broker-file F] [--news-file F] "
             "[--latest-quarter-file F] [--audit-modified yes|no] [--pledge-pct X] [--smart-file F] [--market-cap-cr X]")
    opts, words, i = {}, [], 0
    names = {"--amount": "amount", "--broker-file": "broker_file", "--news-file": "news_file",
             "--latest-quarter-file": "latest_quarter_file", "--audit-modified": "audit_modified",
             "--pledge-pct": "pledge_pct", "--smart-file": "smart_file", "--market-cap-cr": "market_cap_cr"}
    while i < len(argv):
        a = argv[i]
        if a in names:
            if i + 1 >= len(argv):
                cli.fail(usage)
            opts[names[a]] = argv[i + 1]
            i += 2
        else:
            words.append(a)
            i += 1
    if not words:
        cli.fail(usage)
    try:
        for k in ("amount", "pledge_pct", "market_cap_cr"):
            if k in opts:
                opts[k] = float(opts[k])
    except ValueError:
        cli.fail(usage)
    if "audit_modified" in opts:
        if opts["audit_modified"].lower() not in ("yes", "no"):
            cli.fail(usage)
        opts["audit_modified"] = opts["audit_modified"].lower() == "yes"
    try:
        out = run(" ".join(words), **opts)
    except (OSError, ValueError) as e:
        cli.fail(str(e))
        return
    warns = [f"missing: {m}" for m in out.get("missing", [])]
    cli.emit(out, sources=[{"name": "Screener.in export (owner file)", "url": "", "as_of": out.get("fundamentals_as_of")},
                           {"name": "yfinance prices", "url": "https://finance.yahoo.com",
                            "as_of": out.get("data_date")}], warnings=warns)
