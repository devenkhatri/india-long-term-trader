"""Fundamentals from Yahoo Finance (yfinance): the one source for business quality, valuation and results.

load(symbol) returns the same source-agnostic dict the scoring code always used, in Rs crore:
years, sales, net_profit, operating_profit, roce_pct, cfo, borrowings, equity, eps, pe_history, pb_history,
quarters, industry, is_financial ... Yahoo gives only 4-5 annual years and 5 quarters, so history-based
checks run on a shorter window than the old 10 years (see quality.roce_years_* in rules.md).
"""
from datetime import date

import pandas as pd

from engine import cli, rules, store

CR = 1e7  # rupees per crore


def _ticker(symbol: str) -> str:
    from engine import prices
    return prices._ticker(symbol)


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def _row(df, *labels):
    """First matching row of a yfinance statement as {iso date: float}; {} when absent."""
    if df is None or df.empty:
        return {}
    for lab in labels:
        if lab in df.index:
            return {pd.Timestamp(c).date().isoformat(): _num(v) for c, v in df.loc[lab].items()}
    return {}


def _cr(v):
    return None if v is None else v / CR


def _classify(info: dict) -> tuple[str, bool, str]:
    sector, industry = info.get("sector") or "", info.get("industry") or ""
    fin = sector == "Financial Services" and any(w in industry.lower() for w in rules.get("financial.industry_keywords"))
    return industry, fin, sector


def financial_type(industry: str, company_name: str | None = None) -> str:
    """bank | insurer | nbfc (NBFCs, capital markets, asset managers). Only called for financials."""
    ind = (industry or "").lower()
    if any(k in ind for k in rules.get("financial.insurer_keywords")):
        return "insurer"
    if any(k in ind for k in rules.get("financial.bank_keywords")):
        return "bank"
    if not ind and company_name and any(k in company_name.lower() for k in rules.get("financial.bank_keywords")):
        return "bank"
    return "nbfc"


def _fetch(ticker: str) -> dict:
    """The single network entry point for fundamentals (replaced in tests)."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    return {"info": t.info or {}, "fin": t.financials, "bs": t.balance_sheet, "cf": t.cashflow,
            "qfin": t.quarterly_financials, "hist": t.history(period="10y", auto_adjust=False)}


def _price_on_or_before(closes: pd.Series, d: str):
    ts = pd.Timestamp(d)
    older = closes[closes.index <= ts]
    return None if older.empty else float(older.iloc[-1])


def _quarters(qfin) -> list[dict]:
    """Up to 8 quarters, oldest first, with None rows for gaps so position -5 is always the same quarter last year."""
    if qfin is None or qfin.empty:
        return []
    cols = {pd.Timestamp(c).date() for c in qfin.columns}
    rev = _row(qfin, "Total Revenue", "Operating Revenue")
    opi = _row(qfin, "Operating Income")
    dep = _row(qfin, "Reconciled Depreciation", "Depreciation And Amortization In Income Statement")
    exp = _row(qfin, "Total Expenses")
    oth = _row(qfin, "Other Non Operating Income Expenses")
    intr = _row(qfin, "Interest Expense")
    pbt = _row(qfin, "Pretax Income")
    tax = _row(qfin, "Tax Provision")
    npf = _row(qfin, "Net Income Common Stockholders", "Net Income")
    eps = _row(qfin, "Diluted EPS", "Basic EPS")
    out = []
    seen = {c.isoformat() for c in cols}
    for per in pd.period_range(min(cols), max(cols), freq="Q"):
        iso = per.end_time.date().isoformat()
        if iso in seen:
            o, dp = opi.get(iso), dep.get(iso)
            out.append({"period": iso, "sales": _cr(rev.get(iso)), "expenses": _cr(exp.get(iso)),
                        "operating_profit": _cr(None if o is None else o + (dp or 0.0)),
                        "other_income": _cr(oth.get(iso)), "depreciation": _cr(dp), "interest": _cr(intr.get(iso)),
                        "pbt": _cr(pbt.get(iso)), "tax": _cr(tax.get(iso)), "net_profit": _cr(npf.get(iso)),
                        "eps": eps.get(iso)})
        else:
            out.append({"period": iso, **{k: None for k in ("sales", "expenses", "operating_profit", "other_income",
                        "depreciation", "interest", "pbt", "tax", "net_profit", "eps")}})
    return out[-8:]


def parse(raw: dict, symbol: str) -> dict:
    w: list[str] = []
    info = raw.get("info") or {}
    fin, bs, cf, qfin = raw.get("fin"), raw.get("bs"), raw.get("cf"), raw.get("qfin")
    years = sorted(_row(fin, "Total Revenue", "Operating Revenue"))
    if not years:
        raise ValueError(f"Yahoo returned no annual financials for {symbol}")

    def series(df, *labels, scale=True):
        m = _row(df, *labels)
        return [(_cr(m.get(y)) if scale else m.get(y)) for y in years]

    sales = series(fin, "Total Revenue", "Operating Revenue")
    net_profit = series(fin, "Net Income Common Stockholders", "Net Income")
    ebit = series(fin, "EBIT", "Pretax Income")
    op_inc, dep = series(fin, "Operating Income"), series(fin, "Reconciled Depreciation")
    operating_profit = [None if o is None else o + (d or 0.0) for o, d in zip(op_inc, dep)]
    equity = series(bs, "Stockholders Equity", "Common Stock Equity")
    debt = series(bs, "Total Debt")
    assets = series(bs, "Total Assets")
    cur_liab = series(bs, "Current Liabilities")
    cfo = series(cf, "Operating Cash Flow", "Cash Flow From Continuing Operating Activities")

    name = info.get("longName") or info.get("shortName")
    industry, is_fin, sector = _classify(info)
    if not industry and not sector:
        is_fin = None
        w.append("Yahoo returned no sector or industry; could not classify the business "
                 "(banks, NBFCs and insurers need different rules)")
    ftype = financial_type(industry, name) if is_fin else None

    roce = []
    for i in range(len(years)):
        if ebit[i] is None or assets[i] is None or cur_liab[i] is None or assets[i] - cur_liab[i] <= 0:
            roce.append(None)
        else:
            roce.append(ebit[i] / (assets[i] - cur_liab[i]) * 100)

    hist = raw.get("hist")
    if hist is not None and not hist.empty:
        hist = hist.rename(columns=str.lower)
    closes = hist["close"].astype(float) if hist is not None and not hist.empty else pd.Series(dtype=float)
    if len(closes):
        closes.index = pd.to_datetime(closes.index).tz_localize(None)
    # One current share count for every year: Yahoo prices are split-adjusted but its reported share counts are not
    # reliably restated, so per-year counts can mismatch. Buybacks and issues make older EPS slightly approximate.
    now_shares = _num(info.get("sharesOutstanding"))
    now_shares = None if not now_shares else now_shares / CR
    eps, pe_hist, pb_hist, bvps_hist = [], [], [], []
    for i, y in enumerate(years):
        sh = now_shares
        e = None if net_profit[i] is None or not sh else net_profit[i] / sh
        b = None if equity[i] is None or not sh else equity[i] / sh
        p = _price_on_or_before(closes, y) if len(closes) else None
        eps.append(e)
        bvps_hist.append(b)
        pe_hist.append(p / e if p is not None and e and e > 0 else None)
        pb_hist.append(p / b if p is not None and b and b > 0 else None)
    if not len(closes):
        w.append("price history unavailable; PE history missing")

    price = float(closes.iloc[-1]) if len(closes) else _num(info.get("currentPrice"))
    pe_cur = _num(info.get("trailingPE"))
    if pe_cur is None:
        latest = next((e for e in reversed(eps) if e), None)
        pe_cur = price / latest if price and latest and latest > 0 else None
    mcap = _num(info.get("marketCap"))
    bvps = _num(info.get("bookValue")) or next((b for b in reversed(bvps_hist) if b), None)
    held = _num(info.get("heldPercentInsiders"))

    out = {
        "years": years, "sales": sales, "net_profit": net_profit, "operating_profit": operating_profit,
        "roce_pct": roce, "cfo": cfo, "borrowings": debt, "equity": equity, "eps": eps,
        "pe_current": pe_cur, "pe_history": pe_hist, "promoter_pct": None if held is None else held * 100,
        "pledge_pct": None, "industry": industry, "sector": sector, "name": name,
        "is_financial": None if is_fin is None else bool(is_fin), "financial_type": ftype,
        "book_value_per_share": bvps, "pb_history": pb_hist, "market_cap_cr": _cr(mcap),
        "as_of": years[-1], "price": price, "quarters": _quarters(qfin), "warnings": w,
        "source": "Yahoo Finance via yfinance",
    }
    if not out["quarters"]:
        w.append("Yahoo returned no quarterly results")
    if is_fin and ftype != "insurer":
        out["roa_pct"] = [None if net_profit[i] is None or not assets[i] else net_profit[i] / assets[i] * 100
                          for i in range(len(years))]
        out["gnpa_pct"] = None
    w.append(f"Yahoo gives {len(years)} years of annual data: history checks use the short window")
    return out


def load(symbol: str) -> dict:
    """Fundamentals for one NSE symbol, cached for a day in data/cache/."""
    symbol = symbol.upper()
    name = f"cache/yf_{symbol}.json"
    cached = store.read_json(name)
    if cached and cached.get("fetched") == date.today().isoformat():
        return cached["data"]
    from engine import symbols
    try:
        ticker = symbols.resolve(symbol).get("yf_ticker") or _ticker(symbol)
    except Exception:
        ticker = _ticker(symbol)
    out = parse(_fetch(ticker), symbol)
    out["fetched"] = date.today().isoformat()
    store.write_json(name, {"fetched": out["fetched"], "data": out})
    return out


@cli.command("fundamentals")
def _cmd(argv: list[str]) -> None:
    if not argv:
        cli.fail("usage: fundamentals <name or symbol>")
    from engine import symbols
    r = symbols.resolve(" ".join(argv))
    if r["status"] != "ok":
        cli.fail(f"could not resolve '{' '.join(argv)}' ({r['status']}): {r.get('candidates')}")
    try:
        d = load(r["symbol"])
    except Exception as e:
        cli.fail(f"fundamentals unavailable for {r['symbol']}: {e}")
        return
    warns = list(d.pop("warnings"))
    cli.emit(d, sources=[{"name": d["source"], "url": "https://finance.yahoo.com", "as_of": d["as_of"]}], warnings=warns)
