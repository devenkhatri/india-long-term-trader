"""Import the owner's Screener.in "Export to Excel" workbooks into the fundamentals dict.

The workbook is untrusted data: it is only parsed (openpyxl, values only), never executed.
Rows are found by label inside their section, never by fixed cell position. Values are
Rs crore as Screener gives them; blank cells become None; a missing row adds a warning.
"""
import time
from datetime import date, datetime
from pathlib import Path

import openpyxl

from engine import cli, rules, store, symbols

SHEET = "Data Sheet"
_HEADERS = {"META": "meta", "PROFIT & LOSS": "pl", "QUARTERS": "q", "BALANCE SHEET": "bs",
            "CASH FLOW:": "cf", "PRICE:": "price", "DERIVED:": "derived"}
_EXPENSE_ROWS = ["Raw Material Cost", "Change in Inventory", "Power and Fuel", "Other Mfr. Exp",
                 "Employee Cost", "Selling and admin", "Other Expenses"]


def screener_dir() -> Path:
    d = store.data_dir() / "screener"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _default_resolver(query):
    return symbols.resolve(query)


def default_industry_lookup(symbol: str, yf_ticker: str | None = None) -> tuple[str, bool, str]:
    """Returns (industry, is_financial, sector). Raises when yfinance cannot be reached."""
    import yfinance as yf
    info = yf.Ticker(yf_ticker or f"{symbol}.NS").info or {}
    sector, industry = info.get("sector") or "", info.get("industry") or ""
    if not sector and not industry:
        raise ValueError("yfinance returned no sector or industry")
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


def _company_name(path: Path) -> str | None:
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        ws = wb[SHEET]
        for row in ws.iter_rows(min_row=1, max_row=3, max_col=2, values_only=True):
            if row[0] and str(row[0]).strip().upper() == "COMPANY NAME" and row[1]:
                wb.close()
                return str(row[1]).strip()
        wb.close()
    except Exception:
        return None
    return None


def _resolves_to(resolver, text, symbol) -> bool:
    try:
        r = resolver(text)
    except Exception:
        return False
    if not r:
        return False
    if r.get("status") == "ok":
        return (r.get("symbol") or "").upper() == symbol.upper()
    if r.get("status") == "ambiguous":
        # Several candidates: accept only when the symbol is among them and its own name equals the text.
        return any((c.get("symbol") or "").upper() == symbol.upper() and symbols.names_match(text, c.get("name"))
                   for c in r.get("candidates") or [])
    return False


def find_file(symbol: str, directory=None, resolver=None) -> Path | None:
    d = Path(directory) if directory else screener_dir()
    exact = d / f"{symbol.upper()}.xlsx"
    if exact.exists():
        return exact
    if not d.exists():
        return None
    resolver = resolver or _default_resolver
    for p in sorted(d.glob("*.xlsx")):
        if p.name.startswith("~$"):
            continue
        name = _company_name(p)
        if (name and _resolves_to(resolver, name, symbol)) or _resolves_to(resolver, p.stem, symbol):
            return p
    return None


def status(symbol: str, directory=None, resolver=None) -> dict:
    p = find_file(symbol, directory, resolver)
    if p is None:
        return {"exists": False, "path": None, "file_date": None, "stale": None}
    mtime = p.stat().st_mtime
    age_days = (time.time() - mtime) / 86400
    return {"exists": True, "path": str(p), "file_date": date.fromtimestamp(mtime).isoformat(),
            "stale": age_days > rules.get("screener.stale_days")}


# ---------- parsing ----------

def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _iso(v):
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    return str(v)[:10] if v else None


def _read_sections(path: Path) -> dict:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[SHEET]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    sections: dict[str, list] = {}
    cur = None
    for r in rows:
        label = str(r[0]).strip() if r and r[0] is not None else ""
        key = _HEADERS.get(label.upper()) if label.upper() in _HEADERS else None
        if key:
            cur = key
            sections[cur] = [(label, r[1:])]  # header row kept: PRICE values sit on it
            continue
        if cur and label:
            sections[cur].append((label, r[1:]))
    return sections


def _row(section, label, warnings, name, required=True):
    for lab, vals in section or []:
        if lab.lower() == label.lower():
            return list(vals)
    if required:
        warnings.append(f"{name}: row '{label}' not found in export")
    return None


def _aligned(vals, n):
    out = list(vals or [])[:n]
    out += [None] * (n - len(out))
    return [_num(v) for v in out]


def _sub(a, b):
    return None if a is None or b is None else a - b


def parse(path: Path, symbol: str, industry_lookup=None, yf_ticker=None) -> dict:
    w: list[str] = []
    s = _read_sections(path)

    def need(sec, label, name, required=True):
        return _row(s.get(sec), label, w, name, required)

    pl_dates = need("pl", "Report Date", "Profit & Loss") or []
    n = 0
    for i, v in enumerate(pl_dates):
        if v is not None:
            n = i + 1
    years = [_iso(v) for v in pl_dates[:n]]

    def pl(label, required=True):
        return _aligned(need("pl", label, "Profit & Loss", required), n)

    sales = pl("Sales")
    exp_rows = [r for r in (need("pl", lbl, "Profit & Loss", False) for lbl in _EXPENSE_ROWS) if r is not None]
    if not exp_rows:
        w.append("Profit & Loss: no expense rows found; operating_profit unavailable")
    op = []
    for i in range(n):
        if sales[i] is None or not exp_rows:
            op.append(None)
            continue
        op.append(sales[i] - sum(_num(r[i]) or 0.0 for r in exp_rows if i < len(r)))
    pbt, interest, np_ = pl("Profit before tax"), pl("Interest"), pl("Net profit")

    # Balance sheet and cash flow aligned to P&L years by report date (fallback: position).
    def by_year(sec, label, name):
        dates = [_iso(v) for v in (need(sec, "Report Date", name) or [])]
        vals = need(sec, label, name)
        if vals is None:
            return [None] * n
        m = {d: _num(v) for d, v in zip(dates, vals) if d}
        if m and all(y in m for y in years if y):
            return [m.get(y) for y in years]
        return _aligned(vals, n)

    cap = by_year("bs", "Equity Share Capital", "Balance Sheet")
    res = by_year("bs", "Reserves", "Balance Sheet")
    debt = by_year("bs", "Borrowings", "Balance Sheet")
    total_assets = by_year("bs", "Total", "Balance Sheet")  # first "Total" = total liabilities
    cfo = by_year("cf", "Cash from Operating Activity", "Cash Flow")
    equity = [None if c is None or r is None else c + r for c, r in zip(cap, res)]

    roce = []
    for i in range(n):
        cap_emp = None if equity[i] is None or debt[i] is None else equity[i] + debt[i]
        if pbt[i] is None or interest[i] is None or not cap_emp or cap_emp <= 0:
            roce.append(None)
        else:
            roce.append((pbt[i] + interest[i]) / cap_emp * 100)

    price_sec = s.get("price") or []
    price_hist = _aligned(price_sec[0][1] if price_sec else None, n)
    if not price_sec:
        w.append("Price: section not found; PE history unavailable")
    shares_row = need("derived", "Adjusted Equity Shares in Cr", "Derived")
    shares = _aligned(shares_row, n)
    eps = [None if np_[i] is None or not shares[i] else np_[i] / shares[i] for i in range(n)]
    pe_hist = [price_hist[i] / eps[i] if price_hist[i] is not None and eps[i] and eps[i] > 0 else None
               for i in range(n)]
    # Book value per share = (share capital + reserves) / adjusted shares; P/B history = price / BVPS.
    bvps_hist = [None if equity[i] is None or not shares[i] else equity[i] / shares[i] for i in range(n)]
    pb_hist = [price_hist[i] / bvps_hist[i] if price_hist[i] is not None and bvps_hist[i] and bvps_hist[i] > 0
               else None for i in range(n)]
    bvps = next((b for b in reversed(bvps_hist) if b is not None), None)

    meta = {lab.lower(): vals for lab, vals in (s.get("meta") or [])}

    def meta_val(label):
        v = meta.get(label.lower())
        if v is None:
            w.append(f"Meta: '{label}' not found in export")
            return None
        return _num(v[0]) if v else None

    cur_price = meta_val("Current Price")
    mcap = meta_val("Market Capitalization")
    latest_eps = next((e for e in reversed(eps) if e is not None), None)
    pe_cur = cur_price / latest_eps if cur_price is not None and latest_eps and latest_eps > 0 else None

    name = _company_name(path)
    sector = ""
    try:
        lookup = industry_lookup or (lambda sym: default_industry_lookup(sym, yf_ticker))
        got = lookup(symbol)
        industry, is_fin = got[0], got[1]
        sector = got[2] if len(got) > 2 else ""
    except Exception as e:  # network/yfinance trouble must not break the import
        industry, is_fin = "", None  # never guess from the name: the quality check reports "could not classify"
        w.append(f"industry lookup failed ({type(e).__name__}); could not classify the business "
                 "(banks, NBFCs and insurers need different rules)")

    # quarters
    q = s.get("q")
    quarters = []
    if q is None:
        w.append("Quarters: section not found")
    else:
        qd = need("q", "Report Date", "Quarters") or []
        qn = max([i + 1 for i, v in enumerate(qd) if v is not None], default=0)
        latest_shares = next((x for x in reversed(shares) if x), None)

        def qrow(label):
            return _aligned(need("q", label, "Quarters", label != "Depreciation"), qn)
        qs, qe, qoi = qrow("Sales"), qrow("Expenses"), qrow("Other Income")
        qdep, qint, qpbt = qrow("Depreciation"), qrow("Interest"), qrow("Profit before tax")
        qtax, qnp, qop = qrow("Tax"), qrow("Net profit"), qrow("Operating Profit")
        for i in range(qn):
            quarters.append({
                "period": _iso(qd[i]), "sales": qs[i], "expenses": qe[i],
                "operating_profit": qop[i] if qop[i] is not None else _sub(qs[i], qe[i]),
                "other_income": qoi[i], "depreciation": qdep[i], "interest": qint[i],
                "pbt": qpbt[i], "tax": qtax[i], "net_profit": qnp[i],
                "eps": qnp[i] / latest_shares if qnp[i] is not None and latest_shares else None,
            })
        quarters = quarters[-10:]

    out = {
        "years": years, "sales": sales, "net_profit": np_, "operating_profit": op,
        "roce_pct": roce, "cfo": cfo, "borrowings": debt, "equity": equity, "eps": eps,
        "pe_current": pe_cur, "pe_history": pe_hist, "promoter_pct": None, "pledge_pct": None,
        "industry": industry, "sector": sector, "name": name,
        "is_financial": None if is_fin is None else bool(is_fin),
        "financial_type": financial_type(industry, name) if is_fin else None,
        "book_value_per_share": bvps, "pb_history": pb_hist, "market_cap_cr": mcap,
        "as_of": years[-1] if years else None, "price": cur_price,
        "quarters": quarters, "warnings": w,
    }
    if is_fin and out["financial_type"] != "insurer":
        out["roa_pct"] = [None if np_[i] is None or not total_assets[i] else np_[i] / total_assets[i] * 100
                          for i in range(n)]
        out["gnpa_pct"] = None
    return out


def load(symbol: str, directory=None, resolver=None, industry_lookup=None) -> dict:
    symbol = symbol.upper()
    p = find_file(symbol, directory, resolver)
    if p is None:
        raise FileNotFoundError(f"No Screener export for {symbol}: save it as data/screener/{symbol}.xlsx")
    yf_ticker = None
    if industry_lookup is None:
        try:
            yf_ticker = (resolver or _default_resolver)(symbol).get("yf_ticker")
        except Exception:
            yf_ticker = None
    out = parse(p, symbol, industry_lookup, yf_ticker)
    mtime = p.stat().st_mtime
    out["file_date"] = date.fromtimestamp(mtime).isoformat()
    out["file"] = str(p)
    return out


@cli.command("fundamentals")
def _cmd(argv: list[str]) -> None:
    if not argv:
        cli.fail("usage: fundamentals <name or symbol>")
    from engine import symbols
    r = symbols.resolve(" ".join(argv))
    if r["status"] != "ok":
        cli.fail(f"could not resolve '{' '.join(argv)}' ({r['status']}): {r.get('candidates')}")
    sym = r["symbol"]
    st = status(sym)
    if not st["exists"]:
        cli.fail(f"No Screener export for {sym}. Export it from your Screener account "
                 f"(Export to Excel) and save as data/screener/{sym}.xlsx")
    d = load(sym)
    warns = list(d.pop("warnings"))
    if st["stale"]:
        warns.append(f"Screener file is older than {rules.get('screener.stale_days')} days "
                     f"({st['file_date']}); re-export it for current numbers")
    cli.emit(d, sources=[{"name": "Screener.in export (owner file)", "url": d["file"],
                          "as_of": d["file_date"]}], warnings=warns)
