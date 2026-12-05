"""stock-check: one command that gathers prices, Yahoo fundamentals, results, news and market mood, and returns one verdict."""
import math

from engine import cli, fundamentals, news, scoring, verdicts

BUYS = ("Buy now", "Buy in parts")
SME_TEXT = ("SME-platform stock: thin trading, wide spreads, weak disclosure and high manipulation risk. "
            "This tool never recommends SME stocks; the analysis below is shown only because you asked by name.")


def _default_deps() -> dict:
    from engine import market, prices, results, symbols, yahoo
    return {"resolve": symbols.resolve, "load": yahoo.load, "history": prices.history, "market": market.snapshot,
            "results": results.analyse, "news": news.check, "log": verdicts.log}


def _quantity(amount, price):
    if amount is None or not price:
        return None, None, None
    q = math.floor(amount / price + 1e-9)
    if q < 1:
        return 0, amount, f"Rs {amount:,.0f} is less than the price of one share (Rs {price:,.2f}), so nothing to buy"
    return q, round(amount - q * price, 2), None


def run(query, amount=None, *, deps=None) -> dict:
    d = {**_default_deps(), **(deps or {})}
    r = d["resolve"](query)
    if r.get("status") != "ok":
        return {"status": r.get("status", "not_found"), "query": query, "symbol": None,
                "candidates": r.get("candidates", []), "verdict": None}
    sym, name = r["symbol"], r.get("name") or r["symbol"]
    missing: list[str] = []

    from engine import technicals
    df = d["history"](sym)
    price = float(df["close"].iloc[-1])
    try:
        nifty = d["history"]("NIFTY")
    except Exception:
        nifty = df
        missing.append("Nifty history unavailable for relative strength")
    trend = technicals.price_health(df, nifty)
    data_date = df.index[-1].date().isoformat()

    try:
        mkt = d["market"]({})
        mood = mkt.get("mood") or "Unknown"
        mwarn = list(mkt.get("warnings") or [])
    except Exception as e:
        mood, mwarn = "Unknown", [f"market data unavailable: {e}"]
    if mood == "Unknown":
        missing.append("market data unavailable: mood is Unknown and is treated as not calm")
        missing.extend(f"market: {w}" for w in mwarn)

    nws = d["news"](f"{sym} share news")
    nws = {**nws, "items": [i for i in nws["items"] if i["label"] != "Neutral"][:6] + [i for i in nws["items"] if i["label"] == "Neutral"][:4]}
    if not nws.get("checked", True):
        missing.append(f"news not checked ({nws.get('error', 'fetch failed')})")
    flags = nws["red_flags"]

    sme_warning = SME_TEXT if r.get("sme") else None
    out = {"status": "ok", "symbol": sym, "name": name, "trend": trend, "news": nws, "market_mood": mood,
           "price": price, "data_date": data_date, "sme_warning": sme_warning, "fundamentals_as_of": None,
           "quality": None, "valuation": None, "results": None}

    try:
        f = d["load"](sym)
    except Exception as e:
        f = None
        missing.append(f"fundamentals unavailable ({e})")
    if f is None:
        v = scoring.stock_verdict({"pass": None}, None, trend, mood, flags, None, None)
        if v["verdict"] != "Avoid":
            v = {**v, "verdict": "Wait", "reasons": ["fundamentals not available"], "wait_trigger": None}
        confidence = "low"
    else:
        out["fundamentals_as_of"] = f.get("as_of")
        missing.append("pledge not verified")
        out["quality"] = fundamentals.business_quality(f)
        out["valuation"] = fundamentals.valuation(f)
        missing.extend(f"valuation: {w}" for w in out["valuation"].get("warnings", []))
        missing.extend(f"fundamentals: {w}" for w in f.get("warnings", []) if "classify" in w)
        try:
            res = d["results"](sym, loader=lambda s: f)
            out["results"] = res
        except Exception as e:
            res = None
            missing.append(f"results not analysed: {e}")
        v = scoring.stock_verdict(out["quality"], out["valuation"], trend, mood, flags, res, None)
        confidence = out["quality"].get("confidence", "low")
        if missing and confidence == "high":
            confidence = "medium"

    news_ok = nws.get("checked", True)
    if not news_ok and v["verdict"] in BUYS:
        v = {**v, "verdict": "Wait", "wait_trigger": None,
             "overrides": v["overrides"] + ["news_not_checked"],
             "reasons": v["reasons"] + ["news could not be fetched, so no buy call"]}
    if sme_warning and v["verdict"] in BUYS:
        v = {**v, "verdict": "Wait", "wait_trigger": None, "overrides": v["overrides"] + ["sme_not_recommended"],
             "reasons": v["reasons"] + ["SME-platform stocks are never recommended"]}
    out["verdict"] = v
    out["order_handoff_allowed"] = news_ok and v["verdict"] in BUYS
    out["confidence"] = confidence
    out["missing"] = missing
    q, left, qnote = _quantity(amount, price)
    out.update(quantity=q, leftover=left, quantity_note=qnote)
    d.get("log", verdicts.log)("stock", sym, v["verdict"], price, {"confidence": confidence, "missing": missing})
    return out


@cli.command("stock-check")
def _cmd(argv: list[str]) -> None:
    usage = "usage: stock-check <name or symbol> [--amount N]"
    amount, words, i = None, [], 0
    while i < len(argv):
        if argv[i] == "--amount":
            if i + 1 >= len(argv):
                cli.fail(usage)
            try:
                amount = float(argv[i + 1])
            except ValueError:
                cli.fail(usage)
            i += 2
        else:
            words.append(argv[i])
            i += 1
    if not words:
        cli.fail(usage)
    try:
        out = run(" ".join(words), amount)
    except (OSError, ValueError) as e:
        cli.fail(str(e))
        return
    cli.emit(out, sources=[{"name": "Yahoo Finance fundamentals and prices", "url": "https://finance.yahoo.com",
                            "as_of": out.get("data_date")},
                           {"name": "Google News RSS", "url": "https://news.google.com", "as_of": out.get("data_date")}],
             warnings=[f"missing: {m}" for m in out.get("missing", [])])
