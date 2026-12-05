"""Budget planner: split an amount into a core fund/ETF line and a few direct stocks."""
import json
import math
from statistics import median
from typing import Callable

from engine import cli, fundamentals, profile, rules

EXCLUDED_VERDICTS = {"Avoid", "Wait", "Better alternatives exist"}
BAND_ORDER = {"Cheap": 0, "Fair": 1, "Expensive": 2, "Very expensive": 3}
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


def _pick_core(cores: list[dict], warnings: list[str]) -> dict | None:
    if not cores:
        return None
    first = cores[0]
    if first["kind"] == "etf" and first.get("poor_buy"):
        funds = [c for c in cores if c["kind"] == "fund"]
        same = [c for c in funds if first.get("index") and c.get("index") == first["index"]]
        pick = (same or funds or [None])[0]
        if pick is not None:
            if same:
                warnings.append(f"ETF {first.get('symbol')} is a poor buy right now; using the index fund "
                                f"{pick.get('name')} instead.")
            else:
                warnings.append(f"ETF {first.get('symbol')} is a poor buy right now; using fund "
                                f"{pick.get('name')} (SIP-capable) instead.")
            return pick
        warnings.append(f"ETF {first.get('symbol')} is a poor buy right now (premium or thin volume) and no "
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
    ok = [c for c in candidates if c.get("verdict") not in EXCLUDED_VERDICTS]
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
               fetch_fundamentals: Callable[[str], dict], top: int = 10) -> dict:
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
                     (0 if q["pass"] else 1, BAND_ORDER.get(v["band"], 4), -_roce_median(f))))
    rows.sort(key=lambda r: r[1])
    return {"candidates": [r[0] for r in rows[:top]], "warnings": warnings}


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
