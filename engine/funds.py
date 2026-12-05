"""Mutual fund and ETF checks. Data: AMFI NAVAll.txt, mfapi.in, yfinance (ETF volume). No NSE endpoints."""
import math
import re
from datetime import date

import httpx
import numpy as np
import pandas as pd

from engine import cli, rules, verdicts as verdict_log

NAVALL_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
MFAPI_URL = "https://api.mfapi.in/mf/{code}"
VERDICTS = ("Good core fund", "Good satellite fund", "Better alternatives exist", "Avoid")
CRORE = 1e7


def _fetch_navall() -> str:
    r = httpx.get(NAVALL_URL, timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.text


def _fetch_mfapi(code: str) -> dict:
    r = httpx.get(MFAPI_URL.format(code=code), timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.json()


def _plan(name: str) -> str:
    return "direct" if "direct" in name.lower() else "regular"


def _option(name: str) -> str:
    n = name.lower()
    idcw_words = ("idcw", "dividend", "payout", "reinvest", "income distribution", "capital withdrawal")
    return "idcw" if any(w in n for w in idcw_words) else "growth"


def _parse_navall(text: str) -> list[dict]:
    """Parse AMFI NAVAll.txt in either layout.

    Old layout: code;isin;isin;name;nav;date (plan and option are part of the name).
    Current layout (since 2026): code;isin;isin;name;plan;option;nav;date. The header line decides which;
    for the current layout the full name is rebuilt as "<name> - <plan> - <option>" so searches for
    "direct" and "growth" keep working.
    """
    rows, category = [], ""
    split_cols = False
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("Scheme Code"):
            heads = [h.strip().lower() for h in line.split(";")]
            split_cols = "plan" in heads and "option" in heads
            continue
        if ";" not in line:
            if line.startswith(("Open Ended", "Close Ended", "Interval")):
                category = line
            continue
        parts = [p.strip() for p in line.split(";")]
        if not parts[0].isdigit():
            continue
        nav_i, date_i = (6, 7) if split_cols else (4, 5)
        if len(parts) <= date_i:
            continue
        try:
            nav = float(parts[nav_i])
        except ValueError:
            nav = None
        try:
            d = pd.to_datetime(parts[date_i], format="%d-%b-%Y").date().isoformat()
        except ValueError:
            d = None
        if split_cols:
            name = " - ".join(p for p in (parts[3], parts[4], parts[5]) if p)
        else:
            name = parts[3]
        rows.append({"code": parts[0], "name": name, "plan": _plan(name), "option": _option(name),
                     "nav": nav, "date": d, "category": category})
    return rows


def search(query: str) -> list[dict]:
    """Live schemes whose name contains every query word; direct growth first.

    Closed schemes stay in AMFI's file with an old NAV date. Rows priced more than
    `funds.nav_stale_days` before the newest date in the file are left out.
    """
    words = query.lower().split()
    if not words:
        return []
    rows = _parse_navall(_fetch_navall())
    dates = [r["date"] for r in rows if r["date"]]
    if dates:
        cutoff = (pd.Timestamp(max(dates)) - pd.Timedelta(days=rules.get("funds.nav_stale_days"))).date().isoformat()
        rows = [r for r in rows if r["date"] and r["date"] >= cutoff]
    # A query word matches at the start of a word in the name, so "uti" does not match "distribution".
    patterns = [re.compile(r"\b" + re.escape(w)) for w in words]
    hits = [r for r in rows if all(p.search(r["name"].lower()) for p in patterns)]
    return sorted(hits, key=lambda r: (r["plan"] != "direct", r["option"] != "growth", r["name"]))


def nav_history(code: str) -> pd.Series:
    obj = _fetch_mfapi(code)
    data = obj.get("data") or []
    if not data:
        raise ValueError(f"no NAV history for scheme {code}")
    s = pd.Series([float(d["nav"]) for d in data],
                  index=pd.to_datetime([d["date"] for d in data], format="%d-%m-%Y"), dtype=float)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s[s > 0]


def index_fund_benchmark(code: str) -> tuple[pd.Series, list[str]]:
    """Proxy benchmark: a named index fund's own NAV (includes its expenses and tracking error)."""
    s = nav_history(code)
    return s, [f"benchmark is a proxy: NAV of index fund {code} (net of its expenses), not the index itself"]


def _value_at(s: pd.Series, when: pd.Timestamp):
    sub = s[s.index <= when]
    return None if sub.empty else float(sub.iloc[-1])


def cagr(s: pd.Series, years: int) -> float | None:
    start = s.index[-1] - pd.DateOffset(years=years)
    if s.index[0] > start + pd.Timedelta(days=7):
        return None
    v0 = _value_at(s, start)
    return None if not v0 else (float(s.iloc[-1]) / v0) ** (1 / years) - 1


def _align(fund: pd.Series, bench: pd.Series) -> pd.DataFrame:
    b = bench.reindex(bench.index.union(fund.index)).ffill().reindex(fund.index)
    return pd.DataFrame({"f": fund, "b": b}).dropna()


def rolling_beat_pct(fund: pd.Series, bench: pd.Series, years: int = 3) -> float | None:
    """Share (percent) of rolling `years`-year windows where the fund return beat the benchmark."""
    df = _align(fund, bench)
    if df.empty:
        return None
    ends = df.index
    starts = ends - pd.DateOffset(years=years)
    valid = starts >= df.index[0] - pd.Timedelta(days=7)
    if not valid.any():
        return None
    pos = df.index.searchsorted(starts[valid], side="right") - 1
    pos = np.clip(pos, 0, None)
    f, b = df["f"].to_numpy(), df["b"].to_numpy()
    idx_end = np.nonzero(valid)[0]
    beat = f[idx_end] / f[pos] > b[idx_end] / b[pos]
    return round(float(beat.mean()) * 100, 1)


def tracking_error(fund: pd.Series, bench: pd.Series, years: int = 3) -> float | None:
    """Annualised stdev of daily return differences, in percent, over the last `years` years."""
    df = _align(fund, bench)
    if len(df) < 60:
        return None
    df = df[df.index > df.index[-1] - pd.DateOffset(years=years)]
    diff = df["f"].pct_change().dropna() - df["b"].pct_change().dropna()
    if len(diff) < 60:
        return None
    return float(diff.std() * math.sqrt(252) * 100)


def metrics(code: str, benchmark: pd.Series | None, *, nav: pd.Series | None = None, name: str | None = None,
            expense_ratio: float | None = None, aum_cr: float | None = None,
            category_quartile: int | None = None, is_index: bool = False, is_sector: bool = False) -> dict:
    s = nav if nav is not None else nav_history(code)
    warns: list[str] = []
    m: dict = {"code": code, "name": name, "plan": _plan(name) if name else None,
               "is_index": is_index, "is_sector": is_sector,
               "history_years": round((s.index[-1] - s.index[0]).days / 365.25, 1),
               "nav_date": s.index[-1].date().isoformat(), "nav": float(s.iloc[-1]),
               "cagr_3y": cagr(s, 3), "cagr_5y": cagr(s, 5), "cagr_10y": cagr(s, 10),
               "expense_ratio": expense_ratio, "aum": aum_cr, "category_quartile": category_quartile,
               "rolling_3y_beat_pct": None, "tracking_error": None}
    if m["plan"] is None:
        warns.append("plan (direct/regular) unknown: pass the scheme name")
    if benchmark is None or benchmark.empty:
        warns.append("no benchmark series: rolling returns and tracking error not computed")
    else:
        m["benchmark_cagr_3y"] = cagr(benchmark, 3)
        m["benchmark_cagr_5y"] = cagr(benchmark, 5)
        m["rolling_3y_beat_pct"] = rolling_beat_pct(s, benchmark, 3)
        if is_index:
            m["tracking_error"] = tracking_error(s, benchmark, 3)
        if m["rolling_3y_beat_pct"] is None:
            warns.append("less than 3 years of history overlap: rolling 3-year comparison not available")
    if is_index and m["tracking_error"] is None:
        warns.append("tracking error unavailable")
    if is_index and category_quartile is None:
        warns.append("expense quartile not supplied: core-fund rule uses tracking error only")
    if expense_ratio is None:
        warns.append("expense ratio not supplied")
    m["warnings"] = warns
    return m


def verdict(m: dict) -> str:
    hist = m.get("history_years")
    if m.get("is_sector") and (hist is None or hist < 3):
        return "Avoid"
    if m.get("plan") == "regular":
        return "Better alternatives exist"
    if m.get("plan") is None:
        return "Insufficient data"  # direct/regular unknown: cannot call it good
    if m.get("is_index"):
        te, q = m.get("tracking_error"), m.get("category_quartile")
        if te is None:
            return "Insufficient data"  # no benchmark series: not a verdict against the fund
        if te < rules.get("funds.index_te_max") and q in (None, 1):
            return "Good core fund"
        return "Better alternatives exist"
    r = m.get("rolling_3y_beat_pct")
    if r is None:
        return "Insufficient data"
    if r >= rules.get("funds.rolling_good_pct"):
        return "Good satellite fund"
    return "Better alternatives exist"


def etf_check(symbol: str, inav: float | None) -> dict:
    from engine import prices
    df = prices.history(symbol, years=1)
    tail = df.tail(20)
    warns: list[str] = []
    if len(tail) < 20:
        warns.append(f"only {len(tail)} trading days of history for traded value")
    avg_cr = float((tail["close"] * tail["volume"]).mean() / CRORE)
    price = float(df["close"].iloc[-1])
    premium = None
    if inav:
        premium = (price - inav) / inav * 100
    else:
        warns.append("iNAV not available: premium unchecked, so this ETF is not cleared as a buy")
    # etf_premium_max is a fraction (0.005 = 0.5%); premium_pct is in percent.
    too_pricey = premium is not None and premium / 100 > rules.get("funds.etf_premium_max")
    thin = avg_cr < rules.get("funds.etf_min_traded_value_cr")
    clean = not (too_pricey or thin)
    reasons = []
    if too_pricey:
        reasons.append("trades above the premium limit to iNAV")
    if thin:
        reasons.append("thin traded value")
    return {"symbol": symbol.upper(), "price": price, "price_date": df.index[-1].date().isoformat(),
            "inav": inav, "premium_pct": premium, "avg_traded_value_cr_20d": avg_cr,
            "poor_buy": (None if premium is None and clean else bool(too_pricey or thin)), "reasons": reasons, "warnings": warns}


def _opt(argv: list[str], flag: str, cast=float):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 >= len(argv):
            cli.fail(f"{flag} needs a value")
        try:
            v = cast(argv[i + 1])
        except ValueError:
            cli.fail(f"{flag} needs a number, got {argv[i + 1]}")
        del argv[i:i + 2]
        return v
    return None


def _flag(argv: list[str], flag: str) -> bool:
    if flag in argv:
        argv.remove(flag)
        return True
    return False


@cli.command("fund-check")
def _fund_check(argv: list[str]) -> None:
    argv = list(argv)
    er = _opt(argv, "--expense-ratio")
    q = _opt(argv, "--category-quartile", int)
    aum = _opt(argv, "--aum-cr")
    bench_code = _opt(argv, "--benchmark-code", str)
    is_index_flag, is_sector = _flag(argv, "--index"), _flag(argv, "--sector")
    if not argv:
        cli.fail("usage: fund-check <query or scheme code> [--expense-ratio X --category-quartile N --aum-cr N "
                 "--benchmark-code CODE --index --sector]")
    query = " ".join(argv)
    src = [{"name": "AMFI NAVAll", "url": NAVALL_URL, "as_of": date.today().isoformat()},
           {"name": "mfapi.in", "url": "https://api.mfapi.in", "as_of": date.today().isoformat()}]
    try:
        if query.isdigit():
            cands = [r for r in _parse_navall(_fetch_navall()) if r["code"] == query]
        else:
            cands = search(query)
    except Exception as e:
        cli.fail(f"AMFI NAV file unavailable: {e}")
        return
    if not cands:
        cli.fail(f"no fund found for '{query}'")
    warns: list[str] = []
    if len(cands) > 1 and not query.isdigit():
        cli.emit({"needs_choice": True, "candidates": cands[:10]}, sources=src,
                 warnings=["several schemes match: ask the owner which one, then rerun with its scheme code"])
        return
    c = cands[0]
    is_index = is_index_flag or any(k in c["name"].lower() for k in ("index", "etf", "nifty 50", "sensex"))
    bench = None
    try:
        if bench_code:
            bench, w = index_fund_benchmark(bench_code)
            warns += w
        m = metrics(c["code"], bench, name=c["name"], expense_ratio=er, aum_cr=aum, category_quartile=q,
                    is_index=is_index, is_sector=is_sector)
    except Exception as e:
        cli.fail(f"NAV history unavailable for {c['code']}: {e}")
        return
    warns += m.pop("warnings")
    if c["plan"] == "regular":
        warns.append("regular plan: a direct plan of the same scheme has lower cost")
    v = verdict(m)
    try:
        verdict_log.log("fund", c["name"], v, m["nav"], {"scheme_code": c["code"], "plan": m.get("plan")})
    except Exception as e:  # logging must never block the verdict
        warns.append(f"verdict not logged: {e}")
    cli.emit({"fund": c, "metrics": m, "verdict": v}, sources=src, warnings=warns)


@cli.command("etf-check")
def _etf_check(argv: list[str]) -> None:
    argv = list(argv)
    inav = _opt(argv, "--inav")
    if not argv:
        cli.fail("usage: etf-check <symbol> [--inav X]")
    try:
        r = etf_check(argv[0], inav)
    except Exception as e:
        cli.fail(f"ETF data unavailable for {argv[0]}: {e}")
        return
    warns = r.pop("warnings")
    cli.emit(r, sources=[{"name": "yfinance", "url": "", "as_of": r["price_date"]}], warnings=warns)
