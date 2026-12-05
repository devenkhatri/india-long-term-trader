"""Peers among the owner's Screener exports: same industry, nearest market cap."""
from engine import fundamentals, screener_import

SME_SUFFIXES = ("-SM", "-ST")
MIN_PEERS = 3


def _default_available() -> list[str]:
    """Symbols of every Screener export in data/screener/ (resolved from the file's company name)."""
    from engine import symbols
    out = []
    for p in sorted(screener_import.screener_dir().glob("*.xlsx")):
        if p.name.startswith("~$"):
            continue
        try:
            r = symbols.resolve(screener_import._company_name(p) or p.stem)
            if r.get("status") != "ok":
                r = symbols.resolve(p.stem)
            if r.get("status") == "ok" and r["symbol"] not in out:
                out.append(r["symbol"])
        except Exception:
            continue
    return out


def find(symbol: str, k: int = 4, override: list[str] | None = None, *, available=None,
         loader=screener_import.load) -> list[str]:
    if override:
        return [s.upper() for s in override][:k]
    symbol = symbol.upper()
    avail = _default_available() if available is None else list(available)
    try:
        me = loader(symbol)
    except Exception:
        return []
    ind, mcap = me.get("industry"), me.get("market_cap_cr")
    if not ind:
        return []
    cands = []
    for s in avail:
        s = s.upper()
        if s == symbol or s.endswith(SME_SUFFIXES):
            continue
        try:
            d = loader(s)
        except Exception:
            continue
        if d.get("industry") != ind or d.get("market_cap_cr") is None:
            continue
        gap = abs(d["market_cap_cr"] - mcap) if mcap is not None else d["market_cap_cr"]
        cands.append((gap, s))
    cands.sort()
    return [s for _, s in cands[:k]]


def note(found: list[str], symbol: str) -> str | None:
    if len(found) >= MIN_PEERS:
        return None
    return (f"Only {len(found)} peer(s) have Screener exports. WebSearch a peer list for {symbol} "
            "(same business, similar size) and suggest which of those the owner should export "
            "from Screener.in ('Export to Excel') into data/screener/ for a fuller comparison.")


def _last(vals):
    v = [x for x in (vals or []) if x is not None]
    return v[-1] if v else None


def _cagr(vals, years=3):
    v = [x for x in (vals or []) if x is not None]
    if len(v) < years + 1 or v[-years - 1] <= 0 or v[-1] <= 0:
        return None
    return ((v[-1] / v[-years - 1]) ** (1 / years) - 1) * 100


def _return_1y(df):
    """Return since the last close on or before one year ago (None if history is shorter)."""
    import pandas as pd
    close = df["close"].astype(float)
    cutoff = close.index[-1] - pd.Timedelta(days=365)
    older = close[close.index <= cutoff]
    return None if older.empty or not older.iloc[-1] else (float(close.iloc[-1]) / float(older.iloc[-1]) - 1) * 100


def table(symbols: list[str], *, loader=screener_import.load, history=None) -> list[dict]:
    if history is None:
        from engine import prices
        history = prices.history
    rows = []
    for s in symbols:
        row = {"symbol": s, "roce_pct": None, "sales_cagr_3y_pct": None, "profit_cagr_3y_pct": None,
               "debt_equity": None, "pe": None, "pb": None, "return_1y_pct": None}
        try:
            d = loader(s)
            eq, debt = _last(d.get("equity")), _last(d.get("borrowings"))
            row.update(roce_pct=_last(d.get("roce_pct")), sales_cagr_3y_pct=_cagr(d.get("sales")),
                       profit_cagr_3y_pct=_cagr(d.get("net_profit")),
                       debt_equity=None if debt is None or not eq else debt / eq,
                       pe=d.get("pe_current"))
            if d.get("is_financial") or fundamentals.is_cyclical(d.get("industry")):
                bv, price = d.get("book_value_per_share"), d.get("price")
                row["pb"] = price / bv if bv and price else None
                row["pe"] = None if d.get("is_financial") else row["pe"]
        except Exception:
            pass
        try:
            row["return_1y_pct"] = _return_1y(history(s))
        except Exception:
            pass
        rows.append(row)
    return rows
