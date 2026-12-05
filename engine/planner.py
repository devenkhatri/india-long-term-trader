"""Budget planner: split an amount into a core fund/ETF line and a few direct stocks."""
import json
import math
import time
from pathlib import Path
from datetime import date
from statistics import median
from typing import Callable

from engine import cli, fundamentals, profile, rules, store, universe

STOCK_OK = {"Buy now", "Buy in parts"}
FUND_OK = {"Good core fund", "Good satellite fund"}
BAND_ORDER = {"Cheap": 0, "Fair": 1, "Expensive": 2, "Very expensive": 3}
TRACTION_ORDER = {"Rising": 0, "Neutral": 1, "Fading": 2}  # smart-money tie-breaker only
DISCLAIMER = "Personal research tool, not SEBI-registered advice."


def _holdings_value(holdings: list[dict]) -> float:
    total = 0.0
    for h in holdings:
        if h.get("value") is not None:
            total += float(h["value"])
        elif h.get("qty") is not None and h.get("last_price") is not None:
            total += float(h["qty"]) * float(h["last_price"])
    return total


def _core_line(c: dict, amount: float, mode: str) -> tuple[dict, float]:
    """Returns (line, cash_not_invested)."""
    price = c.get("price")
    if c["kind"] == "etf":
        if not price or price <= 0:
            return {"type": "etf", "name": c.get("name"), "symbol": c.get("symbol"), "amount": 0.0,
                    "quantity": 0, "price": price, "verdict": c.get("verdict")}, amount
        qty = math.floor(amount / price)
        line = {"type": "etf", "name": c.get("name"), "symbol": c.get("symbol"),
                "amount": round(qty * price, 2), "quantity": qty, "price": price, "verdict": c.get("verdict")}
        return line, round(amount - qty * price, 2)
    qty = round(amount / price, 3) if price and price > 0 else None
    line = {"type": "fund", "name": c.get("name"), "code": c.get("code"), "amount": round(amount, 2),
            "quantity": qty, "price": price, "verdict": c.get("verdict")}
    return line, 0.0


def _pb(c: dict) -> str:
    return "a poor buy right now" if c.get("poor_buy") else "not checked for premium (no iNAV)"


def _pick_core(cores: list[dict], warnings: list[str]) -> dict | None:
    if not cores:
        return None
    first = cores[0]
    if first["kind"] == "etf" and first.get("poor_buy") is not False:
        funds = [c for c in cores if c["kind"] == "fund"]
        same = [c for c in funds if first.get("index") and c.get("index") == first["index"]]
        pick = (same or funds or [None])[0]
        if pick is not None:
            if same:
                warnings.append(f"ETF {first.get('symbol')} is {_pb(first)}; using the index fund "
                                f"{pick.get('name')} instead.")
            else:
                warnings.append(f"ETF {first.get('symbol')} is {_pb(first)}; using fund "
                                f"{pick.get('name')} (SIP-capable) instead.")
            return pick
        warnings.append(f"ETF {first.get('symbol')} is {_pb(first)} and no "
                        "index fund was supplied. Prefer an index fund of the same index; if you still buy "
                        "the ETF, use a limit order.")
    return first


def plan(amount: float, mode: str, band: str, candidates: list[dict], holdings: list[dict] | None = None,
         mood: str = "Calm", horizon_years: float | None = None) -> dict:
    holdings = holdings or []
    if mode not in ("lump", "sip"):
        raise ValueError("mode must be 'lump' or 'sip'")
    if amount <= 0:
        raise ValueError("amount must be positive")
    alloc = profile.limits(band)
    warnings: list[str] = []
    ok = []
    for c in candidates:
        v, label = c.get("verdict"), c.get("symbol") or c.get("name") or c.get("code")
        allowed = STOCK_OK if c.get("kind") == "stock" else FUND_OK
        if v not in allowed:
            if v not in ("Avoid", "Wait", "Better alternatives exist"):
                warnings.append(f"{label} left out: verdict is {v or 'missing'}, not one of "
                                f"{', '.join(sorted(allowed))}. Run stock-check or fund-check first.")
            continue
        if c.get("kind") == "etf" and c.get("poor_buy") is not False:
            why = ("a poor buy right now (premium or thin volume)" if c.get("poor_buy")
                   else "not checked for premium and volume (run etf-check)")
            warnings.append(f"ETF {label} left out: {why}. Prefer an index fund of the same index; "
                            "if you still buy the ETF, use a limit order.")
            continue
        ok.append(c)
    cores = [c for c in ok if c["kind"] in ("fund", "etf")]
    stocks = [c for c in ok if c["kind"] == "stock"]

    short_horizon = horizon_years is not None and horizon_years < rules.get("profile.conservative_below_years")
    if short_horizon:
        warnings.append("equity not suitable for money needed within 5 years; keeping only the core fund line. "
                        "Consider a debt fund or fixed deposit instead.")
        stocks = []

    core = _pick_core(cores, warnings)
    if core is None:
        warnings.append("no suitable core fund supplied; run fund-check")
        stocks_budget, core_amt = amount, 0.0
    elif short_horizon or not stocks:
        if not short_horizon:
            warnings.append("no stock candidates passed the filters; the whole amount goes to the core line.")
        stocks_budget, core_amt = 0.0, amount
    else:
        core_amt = amount * alloc["core"]
        stocks_budget = amount - core_amt

    stock_lines: list[dict] = []
    if stocks_budget > 0 and stocks:
        max_n = rules.get("planner.small_budget_max_stocks") if amount < rules.get("planner.small_budget") \
            else rules.get("planner.max_stocks")
        n = min(max_n, len(stocks))
        cap = alloc["single_stock_max"] * (amount + _holdings_value(holdings))
        per = min(stocks_budget / n, cap)
        for c in stocks:
            if len(stock_lines) >= n:
                break
            price = c.get("price")
            if not price or price <= 0:
                continue
            qty = math.floor(per / price)
            if qty < 1:
                warnings.append(f"{c.get('symbol')} skipped: one share costs more than its slot of {per:.0f}.")
                continue
            stock_lines.append({"type": "stock", "name": c.get("name"), "symbol": c.get("symbol"),
                                "amount": round(qty * price, 2), "quantity": qty, "price": price,
                                "verdict": c.get("verdict")})
    spent = sum(l["amount"] for l in stock_lines)
    stock_rest = round(stocks_budget - spent, 2)

    lines: list[dict] = []
    leftover = 0.0
    if core is not None:
        if core["kind"] == "fund":
            core_amt += stock_rest
            if stock_rest > 0.005:
                warnings.append(f"{stock_rest:.2f} left over from whole-share rounding and stock caps was "
                                "added to the core fund line.")
            line, cash = _core_line(core, core_amt, mode)
            leftover = cash
        else:
            line, cash = _core_line(core, core_amt, mode)
            leftover = round(cash + stock_rest, 2)
        lines.append(line)
    else:
        leftover = round(stocks_budget - spent, 2) if stock_lines else round(amount, 2)
    lines.extend(stock_lines)

    if mode == "sip":
        for l in lines:
            l["monthly"] = l["amount"]
    tranches = 1
    if mode == "lump" and mood != "Calm":
        tranches = rules.get("planner.tranches_when_not_calm")
        warnings.append(f"market mood is {mood}: buy in {tranches} tranches rather than all at once.")
    return {"mode": mode, "amount": amount, "band": band, "lines": lines, "leftover": round(leftover, 2),
            "tranches": tranches, "warnings": warnings}


def _roce_median(f: dict) -> float:
    vals = [v for v in (f.get("roce_pct") or []) if v is not None]
    return median(vals) if vals else float("-inf")


def candidates(universe: str, band: str, exclusions: list[str], *, constituents: list[str],
               fetch_fundamentals: Callable[[str], dict], top: int = 10,
               traction: dict[str, str] | None = None) -> dict:
    """Rank index constituents by (quality pass, valuation band, median ROCE).

    Constituents and the fundamentals fetcher are injected; no data source is wired here.
    Failed fetches are reported in `warnings`. Quality failures and excluded industries are dropped;
    the Conservative band also drops Expensive and Very expensive valuations.
    Returns {"candidates": [...], "warnings": [...]}.
    """
    warnings: list[str] = []
    excl = [e.lower() for e in exclusions]
    rows = []
    for sym in constituents:
        try:
            f = fetch_fundamentals(sym)
        except Exception as e:
            warnings.append(f"{sym}: fundamentals unavailable ({e})")
            continue
        hay = f"{sym} {f.get('industry') or ''}".lower()
        if any(e and e in hay for e in excl):
            continue
        q = fundamentals.business_quality(f)
        if q["pass"] is False:
            continue
        v = fundamentals.valuation(f)
        if band == "Conservative" and v["band"] in ("Expensive", "Very expensive"):
            continue
        rows.append(({"symbol": sym, "name": f.get("name", sym), "kind": "stock", "price": f.get("price"),
                      "verdict": "Unchecked", "universe": universe, "quality_pass": q["pass"],
                      "quality_confidence": q["confidence"], "valuation_band": v["band"],
                      "roce_median": None if _roce_median(f) == float("-inf") else _roce_median(f),
                      "as_of": f.get("as_of")},
                     (0 if q["pass"] else 1, BAND_ORDER.get(v["band"], 4), -_roce_median(f),
                      TRACTION_ORDER.get((traction or {}).get(sym), 1))))
    rows.sort(key=lambda r: r[1])
    return {"candidates": [r[0] for r in rows[:top]], "warnings": warnings}


SME_SUFFIXES = ("-SM", "-ST")
STAGE1_TOP = 10
MAX_EXPORT_HINTS = 4
_YF_FIELDS = ("returnOnEquity", "debtToEquity", "trailingPE", "marketCap", "sector", "currentPrice",
              "regularMarketPrice")
YF_MIN_INTERVAL = 0.5  # seconds between requests: at most about 2 per second


def yf_metrics_lookup(min_interval: float = YF_MIN_INTERVAL):
    """Returns a lookup(symbol) -> yfinance info subset, cached per day in data/cache/yf_info_<date>.json.

    The returned function has a `flush()` that writes the cache; screen_stage1 calls it when done.
    """
    path = store.data_dir() / "cache" / f"yf_info_{date.today().isoformat()}.json"
    cache: dict = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    state = {"last": 0.0, "dirty": False}

    def flush() -> None:
        if state["dirty"]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cache), encoding="utf-8")
            state["dirty"] = False

    def lookup(symbol: str) -> dict:
        if symbol in cache:
            return cache[symbol]
        import yfinance as yf
        wait = min_interval - (time.monotonic() - state["last"])
        if wait > 0:
            time.sleep(wait)
        state["last"] = time.monotonic()
        info = yf.Ticker(f"{symbol}.NS").info or {}
        cache[symbol] = {k: info.get(k) for k in _YF_FIELDS}
        state["dirty"] = True
        if len(cache) % 20 == 0:
            flush()
        return cache[symbol]

    lookup.flush = flush
    return lookup


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _excluded(excl: list[str], *texts: str) -> bool:
    hay = " ".join(t or "" for t in texts).lower()
    return any(e and e in hay for e in excl)


def screen_stage1(universe_name: str, band: str, exclusions: list[str], *, members: list[dict] | None = None,
                  metrics_lookup: Callable[[str], dict] | None = None, top: int = STAGE1_TOP) -> dict:
    """Quick screen of a universe on public yfinance metrics: ROE, debt/equity, PE.

    Keeps ROE >= quality.roce_min (percent), debt/equity < quality.debt_equity_max (financials skip this),
    and PE > 0. Drops exclusions and SME-platform symbols. Ranks by ROE desc, then PE asc.
    Results carry stage 1 and confidence "low": ROE is a one-year number, not 10-year ROCE.
    `universe_name` is nifty100, midcap150 or both; `members` overrides the universe file (tests).
    """
    if members is None:
        names = ["nifty100", "midcap150"] if universe_name == "both" else [universe_name]
        seen, members = set(), []
        for n in names:
            for r in universe.load(n):
                if r["symbol"] not in seen:
                    seen.add(r["symbol"])
                    members.append(r)
    lookup = metrics_lookup or yf_metrics_lookup()
    roe_min = rules.get("quality.roce_min")
    de_max = rules.get("quality.debt_equity_max")
    excl = [e.lower().strip() for e in exclusions]
    warnings: list[str] = []
    failed: list[str] = []
    rows = []
    for r in members:
        sym = r["symbol"]
        if sym.endswith(SME_SUFFIXES):
            continue
        try:
            info = lookup(sym) or {}
        except Exception as e:
            failed.append(f"{sym} ({e})")
            continue
        sector = info.get("sector") or r.get("sector") or ""
        if _excluded(excl, sym, r.get("name"), sector, r.get("sector")):
            continue
        roe, pe = _num(info.get("returnOnEquity")), _num(info.get("trailingPE"))
        if roe is None or pe is None:
            failed.append(f"{sym} (no ROE/PE data)")
            continue
        roe_pct = roe * 100
        if roe_pct < roe_min or pe <= 0:
            continue
        de_pct = _num(info.get("debtToEquity"))
        financial = "financial" in sector.lower()
        if not financial:
            if de_pct is None:
                failed.append(f"{sym} (no debt/equity data)")
                continue
            if de_pct / 100 >= de_max:
                continue
        price = _num(info.get("currentPrice")) or _num(info.get("regularMarketPrice"))
        rows.append(({"symbol": sym, "name": r.get("name", sym), "kind": "stock", "price": price,
                      "verdict": "Unchecked", "universe": universe_name, "stage": 1, "confidence": "low",
                      "roe_pct": round(roe_pct, 2), "pe": round(pe, 2),
                      "debt_equity": None if financial or de_pct is None else round(de_pct / 100, 2),
                      "sector": sector, "market_cap": _num(info.get("marketCap"))},
                     (-roe_pct, pe)))
    if failed:
        shown = "; ".join(failed[:5]) + (f"; and {len(failed) - 5} more" if len(failed) > 5 else "")
        warnings.append(f"{len(failed)} symbols skipped for missing yfinance data: {shown}")
    flush = getattr(lookup, "flush", None)
    if flush:
        flush()
    rows.sort(key=lambda x: x[1])
    return {"candidates": [x[0] for x in rows[:top]], "warnings": warnings}


def plan_candidates(universe_name: str, band: str, exclusions: list[str], *, members: list[dict] | None = None,
                    metrics_lookup: Callable[[str], dict] | None = None,
                    fetch_fundamentals: Callable[[str], dict] | None = None,
                    traction: dict[str, str] | None = None) -> dict:
    """Stage 1 (yfinance screen) then stage 2 (Screener exports through candidates()) on the finalists.

    Finalists with a Screener export get the full quality and valuation check (stage 2). The rest stay in
    the list with needs_export true and confidence low; exports_to_raise_confidence names up to four of
    them to export from Screener.
    """
    if fetch_fundamentals is None:
        from engine import screener_import
        fetch_fundamentals = screener_import.load
    s1 = screen_stage1(universe_name, band, exclusions, members=members, metrics_lookup=metrics_lookup)
    warnings = list(s1["warnings"])
    finalists = s1["candidates"]
    loaded: dict[str, dict] = {}
    missing: list[dict] = []
    for c in finalists:
        try:
            loaded[c["symbol"]] = fetch_fundamentals(c["symbol"])
        except FileNotFoundError:
            missing.append(c)
        except Exception as e:
            missing.append(c)
            warnings.append(f"{c['symbol']}: Screener export unreadable ({e})")
    stage2: list[dict] = []
    if loaded:
        res = candidates(universe_name, band, exclusions, constituents=list(loaded),
                         fetch_fundamentals=loaded.__getitem__, top=len(loaded), traction=traction)
        warnings.extend(res["warnings"])
        s1_by_sym = {c["symbol"]: c for c in finalists}
        for c in res["candidates"]:
            c["stage"] = 2
            c["confidence"] = c.get("quality_confidence") or "medium"
            c["needs_export"] = False
            for k in ("price", "roe_pct", "pe", "debt_equity", "sector", "market_cap"):
                if c.get(k) is None:
                    c[k] = s1_by_sym[c["symbol"]].get(k)
            stage2.append(c)
        kept = {c["symbol"] for c in stage2}
        for sym in loaded:
            if sym not in kept:
                warnings.append(f"{sym}: dropped after the Screener check (failed quality or the band's "
                                "valuation limit)")
    for c in missing:
        c["needs_export"] = True
        c["confidence"] = "low"
    return {"candidates": stage2 + missing, "warnings": warnings,
            "exports_to_raise_confidence": [c["symbol"] for c in missing][:MAX_EXPORT_HINTS],
            "universe_stale": universe.stale() if members is None else False}


def _opt(argv: list[str], flag: str):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 >= len(argv):
            cli.fail(f"{flag} needs a value")
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return None


@cli.command("plan")
def _plan(argv: list[str]) -> None:
    argv = list(argv)
    cfile = _opt(argv, "--candidates-file")
    hfile = _opt(argv, "--holdings-file")
    mode = _opt(argv, "--mode") or "lump"
    mood = _opt(argv, "--mood") or "Calm"
    band = _opt(argv, "--band")
    horizon = _opt(argv, "--horizon")
    if len(argv) != 1 or not cfile:
        cli.fail("usage: plan <amount> --candidates-file <json> [--mode lump|sip] [--mood M] "
                 "[--band B] [--horizon YEARS] [--holdings-file <json>]")
    try:
        amount = float(argv[0])
        with open(cfile, encoding="utf-8") as f:
            cands = json.load(f)
        holdings = []
        if hfile:
            with open(hfile, encoding="utf-8") as f:
                holdings = json.load(f)
        prof = profile.load()
        if band is None:
            if prof is None:
                cli.fail("no saved profile: run investor-profile or pass --band")
            band = prof["band"]
        h = float(horizon) if horizon is not None else (prof or {}).get("horizon_years")
        result = plan(amount, mode, band, cands, holdings, mood, h)
    except (OSError, ValueError, KeyError) as e:
        cli.fail(f"could not plan: {e}")
        return
    warns = result.pop("warnings")
    cli.emit({**result, "disclaimer": DISCLAIMER}, warnings=warns)


@cli.command("plan-candidates")
def _plan_candidates(argv: list[str]) -> None:
    argv = list(argv)
    uni = _opt(argv, "--universe") or "nifty100"
    band = _opt(argv, "--band")
    excl = _opt(argv, "--exclude")
    tfile = _opt(argv, "--traction-file")  # optional {SYMBOL: Rising|Neutral|Fading}; breaks exact stage-2 ties only
    if argv or uni not in ("nifty100", "midcap150", "both"):
        cli.fail("usage: plan-candidates --universe nifty100|midcap150|both [--band B] [--exclude X,Y] [--traction-file F]")
    try:
        prof = profile.load()
        if band is None:
            band = (prof or {}).get("band")
            if band is None:
                cli.fail("no saved profile: run investor-profile or pass --band")
        exclusions = [e for e in (excl.split(",") if excl is not None else (prof or {}).get("exclusions") or [])
                      if e.strip()]
        result = plan_candidates(uni, band, exclusions,
                                 traction=json.loads(Path(tfile).read_text(encoding="utf-8")) if tfile else None)
    except (OSError, ValueError, KeyError) as e:
        cli.fail(f"could not screen: {e}")
        return
    warns = result.pop("warnings")
    if result["universe_stale"]:
        warns.append(f"universe file is {universe.age_days()} days old (limit "
                     f"{rules.get('universe.stale_days')}): offer to refresh knowledge/universe.md")
    cli.emit({**result, "universe": uni, "band": band, "universe_as_of": universe.as_of().isoformat(),
              "disclaimer": DISCLAIMER},
             sources=[{"name": "yfinance (public Ticker.info)", "url": "https://finance.yahoo.com",
                       "as_of": date.today().isoformat()},
                      {"name": "knowledge/universe.md", "url": "", "as_of": universe.as_of().isoformat()}],
             warnings=warns)
