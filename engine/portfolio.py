"""portfolio-review: per-holding Hold/Watch/Trim/Exit calls, tax lines and portfolio-level checks.

Reuses stock_check (via the injectable `check` dependency), technicals, tax and the rules file. Price weakness
alone never produces Trim or Exit. Missing business data is listed per holding and never counted as healthy.
Sell suggestions are returned as order-desk lines; this module never places orders.
"""
import json
import math
from datetime import date

from engine import cli, holdings as hld, profile, rules, store, tax, verdicts

UNKNOWN_TAX = "unknown, check your broker tradebook"
DISCLAIMER = "Personal research tool, not SEBI-registered advice."


def _default_check(symbol: str) -> dict:
    """stock_check facts for one holding, using any news/results/smart files the skill left in data/tmp."""
    from engine import screener_import, stock_check
    tmp = store.data_dir() / "tmp"
    kw = {}
    for key, name in (("news_file", f"news-{symbol}.json"), ("latest_quarter_file", f"latest-q-{symbol}.json"),
                      ("smart_file", f"smart-{symbol}.json")):
        if (tmp / name).exists():
            kw[key] = str(tmp / name)
    out = stock_check.run(symbol, deps={"log": lambda *a, **k: None}, **kw)
    if out.get("status") != "ok" and out.get("status") != "needs_export":
        raise ValueError(f"could not check {symbol}: {out.get('status')}")
    chk = {"price": out.get("price"), "trend": out.get("trend"), "quality": out.get("quality") or {"pass": None},
           "news": out.get("news") or {"items": [], "red_flags": []}, "results": out.get("results"),
           "smart_money": out.get("smart_money"), "missing": list(out.get("missing", []))}
    try:
        f = screener_import.load(symbol)
        chk["industry"], chk["market_cap_cr"] = f.get("industry"), f.get("market_cap_cr")
    except Exception:
        pass
    return chk


def _default_profile() -> dict | None:
    p = profile.load()
    return {"band": p["band"], "limits": profile.limits(p["band"])} if p else None


def _default_deps() -> dict:
    return {"check": _default_check, "profile": _default_profile, "today": date.today, "log": verdicts.log}


def _pct(x: float, total: float) -> float:
    return round(100 * x / total, 2) if total else 0.0


def _realised_from_orders(today: date, avg_by_symbol: dict) -> tuple[float, list[str]]:
    """Gains booked this FY by live (not paper) SELL fills in orders.jsonl.

    Cost basis is the current average price (sells do not change it). A symbol no longer held has no basis, so it
    is listed as a warning. Gains are counted as long-term, which is the cautious side for harvesting.
    """
    fy, total, warns = tax.fy_of(today), 0.0, []
    for e in store.read_jsonl("orders.jsonl"):
        line = e.get("line") or {}
        if e.get("event") != "broker_response" or e.get("paper") is not False or line.get("side") != "SELL":
            continue
        try:
            if tax.fy_of(date.fromisoformat(str(e["ts"])[:10])) != fy:
                continue
            sym, qty, px = line["symbol"], float(line["qty"]), float(line["limit_price"])
        except (KeyError, ValueError, TypeError):
            continue
        avg = avg_by_symbol.get(sym)
        if avg is None:
            warns.append(f"sold {sym} this year but its cost is unknown: add its gain with --realised-ltcg")
            continue
        total += (px - avg) * qty
    return max(0.0, total), warns


def _lots(rows: list[dict]) -> list[dict]:
    """FIFO order. Lots without a known buy date go first (likely the oldest, older than the tradebook)."""
    return sorted(rows, key=lambda r: (r.get("buy_date") is not None, r.get("buy_date") or ""))


def _tax_for(rows: list[dict], price: float, qty: float, today: date, used: float, basis: str) -> dict:
    lots, left, running, unknown = [], qty, used, False
    for r in _lots(rows):
        if left <= 1e-9:
            break
        q = min(left, r["qty"])
        left -= q
        gain = (price - r["avg_price"]) * q
        if not r.get("buy_date"):
            unknown = True
            lots.append({"qty": q, "buy_date": None, "avg_price": r["avg_price"], "gain": round(gain, 2),
                         "type": "unknown", "held_days": None, "tax": None, "days_to_ltcg": None})
            continue
        t = tax.gain_tax(date.fromisoformat(r["buy_date"]), today, gain, running)
        if t["type"] == "LTCG":
            running += max(0.0, gain)
        lots.append({"qty": q, "buy_date": r["buy_date"], "avg_price": r["avg_price"], "gain": round(gain, 2),
                     "type": t["type"], "held_days": t["held_days"], "tax": round(t["tax"], 2),
                     "days_to_ltcg": t["days_to_ltcg"]})
    notes = [UNKNOWN_TAX] if unknown else []
    wait = rules.get("portfolio.ltcg_wait_weeks") * 7
    near = [l["days_to_ltcg"] for l in lots if l["type"] == "STCG" and l["gain"] > 0 and l["days_to_ltcg"] <= wait]
    if near:
        notes.append(f"wait {max(near)} days and these shares turn long-term (lower tax rate)")
    return {"basis": basis, "lots": lots, "gain_total": round(sum(l["gain"] for l in lots), 2),
            "total_tax": None if unknown else round(sum(l["tax"] for l in lots), 2),
            "note": "; ".join(notes)}


def _health(chk: dict, thesis: str) -> tuple[str, str, list[str], list[str], list[str]]:
    """-> price_health, business_health, missing, bad (failed reasons), weak (weakening reasons)."""
    trend = (chk.get("trend") or {}).get("trend")
    price_health = trend if trend in ("healthy", "weak", "mixed") else "unknown"
    missing = list(chk.get("missing") or [])
    q, res, smart = chk.get("quality") or {}, chk.get("results"), chk.get("smart_money")
    flags = (chk.get("news") or {}).get("red_flags") or []

    def add(m):
        if m not in missing:
            missing.append(m)
    if price_health == "unknown":
        add("price trend not available")
    if q.get("pass") is None:
        add("business quality not judged (insufficient data)")
    if res is None:
        add("results not analysed")
    if smart is None:
        add("smart money not checked")
    bad, weak = [], []
    for f in flags:
        if f.get("severity") == "serious":
            bad.append(f"serious red flag: {f.get('title') or f.get('text') or f.get('message') or 'see news'}")
        else:
            weak.append(f"news red flag: {f.get('title') or f.get('text') or 'see news'}")
    if q.get("pass") is False:
        bad.append("business quality checks fail")
    if (res or {}).get("audit_modified"):
        bad.append("auditor qualified the accounts")
    if (smart or {}).get("promoter_selling_with_pledge_rise"):
        bad.append("promoters selling while pledging more")
    if (res or {}).get("verdict") == "Weak":
        weak.append("latest results are weak")
    if thesis == "weakening":
        weak.append("your thesis is weakening")
    news_unchecked = "news not checked" in missing
    if bad:
        biz = "failed"
    elif weak:
        biz = "weakening"
    elif q.get("pass") is None or news_unchecked:
        biz = "unknown"
    else:
        biz = "healthy"
    return price_health, biz, missing, bad, weak


def review(holdings: list[dict], *, deps: dict | None = None, tradebook: list[dict] | None = None,
           thesis_status: dict | None = None, realised_ltcg: float = 0.0) -> dict:
    d = {**_default_deps(), **(deps or {})}
    today = d["today"]()
    thesis_status = {k.upper(): v for k, v in (thesis_status or {}).items()}
    rows = hld.apply_tradebook(holdings, tradebook)
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["kind"], r["symbol"]), []).append(r)
    warnings: list[str] = []

    # facts and valuation per position
    pos = []
    for (kind, sym), rs in groups.items():
        qty = sum(r["qty"] for r in rs)
        cost = sum(r["qty"] * r["avg_price"] for r in rs)
        chk = {}
        if kind == "equity":
            try:
                chk = d["check"](sym) or {}
            except Exception as e:
                chk = {"missing": [f"check failed: {e}"]}
        price = chk.get("price")
        if not price:
            lasts = [r["last_price"] for r in rs if r.get("last_price")]
            price = lasts[0] if lasts else None
            if kind == "equity":
                chk.setdefault("missing", []).append("live price not available" if price is None else
                                                      "price taken from the broker holdings file")
        if price is None:
            price = cost / qty
            warnings.append(f"{sym}: no price, valued at cost")
        pos.append({"kind": kind, "symbol": sym, "rows": rs, "qty": qty, "avg_price": cost / qty,
                    "price": float(price), "value": qty * float(price), "chk": chk,
                    "brokers": sorted({r["broker"] for r in rs})})
    total = sum(p["value"] for p in pos)

    avg_by_symbol = {p["symbol"]: p["avg_price"] for p in pos}
    from_orders, w = _realised_from_orders(today, avg_by_symbol)
    warnings += w
    used = float(realised_ltcg or 0) + from_orders
    exemption = rules.get("tax.ltcg_exemption")
    unused = max(0.0, exemption - used)
    trim_pct = rules.get("portfolio.trim_position_pct")
    frac = rules.get("portfolio.trim_fraction_weakening")

    out_h, sell_lines = [], []
    for p in sorted(pos, key=lambda p: -p["value"]):
        sym, pct = p["symbol"], _pct(p["value"], total)
        base = {"symbol": sym, "kind": p["kind"], "brokers": p["brokers"], "qty": p["qty"],
                "avg_price": round(p["avg_price"], 2), "last_price": p["price"], "value": round(p["value"], 2),
                "position_pct": pct, "gain_pct": round(100 * (p["price"] / p["avg_price"] - 1), 2)}
        if p["kind"] == "mf":
            out_h.append({**base, "call": "Hold", "price_health": "n/a", "business_health": "n/a", "results": None,
                          "smart": None, "thesis_status": "none", "tax": None, "missing": [],
                          "reasons": ["mutual fund: not assessed here, run fund-check for the fund itself"]})
            continue
        chk = p["chk"]
        thesis = thesis_status.get(sym, "none")
        price_health, biz, missing, bad, weak = _health(chk, thesis)
        reasons, sell_qty = [], 0
        if thesis == "broken":
            bad.append("your thesis is broken")
        pweak = price_health == "weak"
        if bad:
            call, sell_qty = "Exit", int(round(p["qty"]))
            reasons = bad
        else:
            over = pct > trim_pct
            if over or (pweak and biz == "weakening"):
                call = "Trim"
                if over:
                    excess = p["value"] - trim_pct / 100 * total
                    sell_qty = max(sell_qty, math.ceil(excess / p["price"] - 1e-9))
                    reasons.append(f"position is {pct:.1f}% of the portfolio, above the {trim_pct}% limit")
                if pweak and biz == "weakening":
                    sell_qty = max(sell_qty, math.ceil(p["qty"] * frac))
                    reasons += ["price trend is weak"] + weak
                sell_qty = min(sell_qty, int(round(p["qty"])))
            elif pweak or biz in ("unknown", "weakening"):
                call = "Watch"
                if pweak:
                    dma = (chk.get("trend") or {}).get("dma200")
                    reasons.append("price trend is weak but the business looks fine; "
                                   + (f"turns to Hold when the price is back above its 200-day average ({dma:,.0f})"
                                      if dma else "turns to Hold when the trend turns healthy"))
                if biz == "weakening":
                    reasons += weak + ["turns to Hold if the next results and news ease these concerns"]
                if biz == "unknown":
                    reasons.append("cannot confirm business health; complete the missing checks to settle this call")
            else:
                call = "Hold"
                reasons.append("price trend and business both look healthy")
        selling = call in ("Trim", "Exit") and sell_qty > 0
        tx = _tax_for(p["rows"], p["price"], sell_qty if selling else p["qty"], today, used,
                      "sell quantity" if selling else "if sold in full")
        res = chk.get("results")
        out_h.append({**base, "call": call, "price_health": price_health, "business_health": biz,
                      "results": {"verdict": res.get("verdict"), "period": res.get("period")} if res else None,
                      "smart": chk.get("smart_money"), "thesis_status": thesis, "tax": tx, "reasons": reasons,
                      "missing": missing, "sell_qty": sell_qty if selling else 0,
                      "confidence": "high" if not missing else "low" if biz == "unknown" else "medium"})
        if selling:
            sell_lines.append({"side": "SELL", "symbol": sym, "qty": sell_qty, "last_price": p["price"]})

    log = d.get("log", verdicts.log)
    for h in out_h:
        if h["kind"] == "equity":
            try:
                log("portfolio", h["symbol"], h["call"], h["last_price"], {"confidence": h["confidence"]})
            except Exception as e:  # logging must never block the review
                warnings.append(f"{h['symbol']}: call not logged: {e}")

    # portfolio level
    concentration = [{"symbol": h["symbol"], "pct": h["position_pct"], "value": h["value"],
                      "over_limit": h["kind"] == "equity" and h["position_pct"] > trim_pct} for h in out_h]
    sectors: dict[str, float] = {}
    for p in pos:
        s = "Mutual funds" if p["kind"] == "mf" else (p["chk"].get("industry") or "Unknown")
        sectors[s] = sectors.get(s, 0.0) + p["value"]
    sector_mix = sorted(({"sector": s, "pct": _pct(v, total)} for s, v in sectors.items()), key=lambda x: -x["pct"])
    cap_limit = rules.get("portfolio.smallcap_below_cr")
    small = [p for p in pos if p["kind"] == "equity" and (p["chk"].get("market_cap_cr") or cap_limit) < cap_limit]
    unknown_cap = [p["symbol"] for p in pos if p["kind"] == "equity" and not p["chk"].get("market_cap_cr")]
    prof = d["profile"]()
    lim = ((prof or {}).get("limits") or {}).get("smallcap_max")
    share = _pct(sum(p["value"] for p in small), total)
    smallcap = {"share_pct": share, "symbols": [p["symbol"] for p in small], "unknown_cap": unknown_cap,
                "limit_pct": lim * 100 if lim is not None else None, "band": (prof or {}).get("band"),
                "over_limit": share > lim * 100 if lim is not None else None}
    if prof is None:
        warnings.append("no investor profile: small-cap limit not checked, run investor-profile")

    # harvest: long-term gains only, within the remaining exemption
    exits = {h["symbol"] for h in out_h if h["call"] == "Exit"}
    remaining, cand = unused, []
    for p in pos:
        if p["kind"] != "equity" or p["symbol"] in exits:
            continue
        for r in _lots(p["rows"]):
            if not r.get("buy_date"):
                break
            held = (today - date.fromisoformat(r["buy_date"])).days
            gps = p["price"] - r["avg_price"]
            if held <= rules.get("tax.ltcg_holding_days"):
                break
            if gps > 0:
                cand.append({"symbol": p["symbol"], "qty": int(r["qty"]), "gps": gps, "price": p["price"],
                             "buy_date": r["buy_date"]})
            break  # the first FIFO lot decides what a sale would realise
    lines = []
    for c in sorted(cand, key=lambda c: -c["gps"] * c["qty"]):
        q = min(c["qty"], int(remaining // c["gps"]))
        if q >= 1:
            lines.append({"symbol": c["symbol"], "qty": q, "gain": round(q * c["gps"], 2),
                          "last_price": c["price"], "buy_date": c["buy_date"]})
            remaining -= q * c["gps"]
    harvest = {"remaining_exemption": round(unused, 2), "lines": lines,
               "order_lines": [{"side": "SELL", "symbol": l["symbol"], "qty": l["qty"], "last_price": l["last_price"]}
                               for l in lines],
               "note": "Selling and buying back resets the cost to the new price and costs brokerage and "
                       "charges; only long-term holdings are listed, never short-term ones."}
    counts = {c: sum(1 for h in out_h if h["call"] == c) for c in ("Hold", "Watch", "Trim", "Exit")}
    return {"holdings": out_h, "total_value": round(total, 2), "summary": counts, "concentration": concentration,
            "sector_mix": sector_mix, "smallcap_share": smallcap,
            "ltcg_unused_this_fy": round(unused, 2), "ltcg_used_this_fy": round(used, 2),
            "harvest_suggestion": harvest, "sell_lines": sell_lines, "as_of": today.isoformat(),
            "warnings": warnings, "disclaimer": DISCLAIMER}


# ---- CLI ----

@cli.command("portfolio-review")
def _cmd(argv: list[str]) -> None:
    usage = "usage: portfolio-review --holdings F [--tradebook F] [--thesis-status F] [--realised-ltcg X]"
    opts, i = {}, 0
    names = {"--holdings", "--tradebook", "--thesis-status", "--realised-ltcg"}
    while i < len(argv):
        if argv[i] not in names or i + 1 >= len(argv):
            cli.fail(usage)
        opts[argv[i][2:].replace("-", "_")] = argv[i + 1]
        i += 2
    if "holdings" not in opts:
        cli.fail(usage)
    try:
        with open(opts["holdings"], encoding="utf-8") as f:
            raw = json.load(f)
        hs = raw["holdings"] if isinstance(raw, dict) and "holdings" in raw else raw
        if not isinstance(hs, list) or not all(isinstance(h, dict) and {"symbol", "qty", "avg_price", "kind", "broker"} <= set(h)
                                               for h in hs):
            raise ValueError("holdings file must be the list written by holdings-import")
        tb = None
        if "tradebook" in opts:
            if opts["tradebook"].lower().endswith(".csv"):
                tb = hld.tradebook_from_csv(opts["tradebook"])
            else:
                with open(opts["tradebook"], encoding="utf-8") as f:
                    tb = json.load(f)
        ts = None
        if "thesis_status" in opts:
            with open(opts["thesis_status"], encoding="utf-8") as f:
                ts = json.load(f)
            bad = {k: v for k, v in ts.items() if v not in ("intact", "weakening", "broken", "none")}
            if bad:
                raise ValueError(f"thesis status must be intact/weakening/broken/none, got {bad}")
        realised = float(opts.get("realised_ltcg", 0))
        out = review(hs, tradebook=tb, thesis_status=ts, realised_ltcg=realised)
    except (OSError, ValueError, KeyError) as e:
        cli.fail(f"portfolio review failed: {e}")
        return
    cli.emit(out, warnings=out["warnings"])
