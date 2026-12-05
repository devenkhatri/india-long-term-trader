"""Track record: how past verdicts and orders performed against the Nifty 50.

Reads data/verdicts.jsonl and data/orders.jsonl. Reports only; never edits rules.
Nifty benchmark is the ^NSEI price return plus an annual dividend-yield approximation
(rules track.nifty_div_yield_pct), because yfinance has no total-return index.
"""
from datetime import date, datetime, timedelta

import pandas as pd

from engine import cli, rules, store

HORIZONS = (30, 91, 182, 365)
NIFTY = "^NSEI"
TRI_NOTE = ("Nifty benchmark is an approximate TRI: ^NSEI price return plus an assumed "
            "dividend yield (rules track.nifty_div_yield_pct) pro-rated by days held.")

BUY_VERDICTS = {"Buy now", "Buy in parts"}
# rule per (kind, verdict): "beat" = hit when excess > 0, "lag" = hit when excess < 0,
# "lower" = hit when price fell, None = reported without a hit rate.
HIT_RULES = {
    ("stock", "Buy now"): "beat", ("stock", "Buy in parts"): "beat",
    ("stock", "Wait"): "lower", ("stock", "Avoid"): "lag",
    ("fund", "Good core fund"): "beat", ("fund", "Good satellite fund"): "beat",
    ("fund", "Better alternatives exist"): "lag", ("fund", "Avoid"): "lag",
    ("fund", "Insufficient data"): None,
    ("portfolio", "Hold"): "beat", ("portfolio", "Trim"): "lag", ("portfolio", "Exit"): "lag",
    ("portfolio", "Watch"): None,
}
KNOWN_KINDS = {"stock", "fund", "portfolio"}


def _today() -> str:
    return date.today().isoformat()


def _default_history(symbol: str) -> pd.Series:
    from engine import prices
    return prices.history(symbol, years=3)["close"]


def _asof(s: pd.Series, when: pd.Timestamp):
    s = s[s.index <= when]
    return float(s.iloc[-1]) if len(s) else None


def _ret(p0, p1):
    return (p1 / p0 - 1) * 100 if p0 and p1 is not None else None


def _tri_return(nifty: pd.Series, start: pd.Timestamp, end: pd.Timestamp) -> float | None:
    r = _ret(_asof(nifty, start), _asof(nifty, end))
    if r is None:
        return None
    return r + rules.get("track.nifty_div_yield_pct") * (end - start).days / 365


def _stats(rows: list[dict], rule, min_calls: int) -> dict:
    n = len(rows)
    out = {"n": n, "avg_return_pct": None, "avg_excess_vs_nifty_tri_pct": None, "hit_rate": None,
           "insufficient": n < min_calls}
    if not n:
        return out
    out["avg_return_pct"] = round(sum(r["ret"] for r in rows) / n, 2)
    out["avg_excess_vs_nifty_tri_pct"] = round(sum(r["excess"] for r in rows) / n, 2)
    if rule:
        hits = [(r["excess"] > 0 if rule == "beat" else r["excess"] < 0 if rule == "lag" else r["ret"] < 0)
                for r in rows]
        out["hit_rate"] = round(sum(hits) / n, 3)
    return out


def _dedupe(verdicts: list[dict]) -> list[dict]:
    latest: dict[tuple, dict] = {}
    for v in verdicts:  # later log lines win
        latest[(v.get("kind"), v.get("symbol"), v.get("date"))] = v
    return list(latest.values())


def performance(verdicts: list[dict], horizons=HORIZONS, *, history=None, nav=None,
                today: str | None = None, since: str | None = None) -> dict:
    history = history or _default_history
    nav = nav or _default_nav
    now = pd.Timestamp(today or _today())
    min_calls = rules.get("track.min_calls")
    if since:
        verdicts = [v for v in verdicts if v.get("date", "") >= since]
    unknown: dict[str, int] = {}
    not_scored, buckets = [], {}
    cache: dict = {}

    def series(key, fetch):
        if key not in cache:
            try:
                cache[key] = fetch(key[1])
            except Exception as e:  # unscorable, reported not dropped
                cache[key] = e
        return cache[key]

    try:
        nifty = history(NIFTY)
    except Exception as e:
        raise ValueError(f"Nifty history unavailable: {e}") from e

    for v in _dedupe(verdicts):
        kind, sym, verdict = v.get("kind"), v.get("symbol"), v.get("verdict")
        if kind not in KNOWN_KINDS:
            unknown[kind] = unknown.get(kind, 0) + 1
            continue
        if kind == "fund":
            code = (v.get("extra") or {}).get("scheme_code")
            if not code:
                not_scored.append({"kind": kind, "symbol": sym, "reason": "no scheme code logged"})
                continue
            s = series(("nav", str(code)), nav)
        else:
            s = series(("px", sym), history)
        if isinstance(s, Exception):
            not_scored.append({"kind": kind, "symbol": sym, "reason": f"price data unavailable: {s}"})
            continue
        start = pd.Timestamp(v["date"])
        p0 = v.get("price") or _asof(s, start)
        key = f"{kind}:{verdict}"
        b = buckets.setdefault(key, {"kind": kind, "verdict": verdict, "rows": {str(h): [] for h in horizons}})
        for h in horizons:
            end = start + timedelta(days=h)
            if end > now or end > s.index[-1] + timedelta(days=5):
                continue  # horizon not reached: excluded, not zero
            r = _ret(p0, _asof(s, end))
            tri = _tri_return(nifty, start, end)
            if r is None or tri is None:
                continue
            b["rows"][str(h)].append({"ret": r, "excess": r - tri})

    groups = {}
    for key, b in sorted(buckets.items()):
        rule = HIT_RULES.get((b["kind"], b["verdict"]))
        groups[key] = {"kind": b["kind"], "verdict": b["verdict"], "hit_rule": rule,
                       "horizons": {h: _stats(rows, rule, min_calls) for h, rows in b["rows"].items()}}
    return {"groups": groups,
            "unknown_kinds": [{"kind": k, "count": c} for k, c in unknown.items()],
            "not_scored": not_scored, "min_calls": min_calls, "tri_note": TRI_NOTE}


def _default_nav(code: str) -> pd.Series:
    from engine import funds
    return funds.nav_history(code)


def orders_performance(orders: list[dict], *, history=None, today: str | None = None) -> dict:
    """Return since fill for BUY fills, paper and live separately (to the latest price)."""
    history = history or _default_history
    now = pd.Timestamp(today or _today())
    min_calls = rules.get("track.min_calls")
    nifty = history(NIFTY)
    out = {}
    cache: dict = {}
    rows = {"paper": [], "live": []}
    other = {"paper": 0, "live": 0}
    for o in orders:
        ev = o.get("event")
        if ev == "paper_fill":
            side, sym, price, mode = o.get("side"), o.get("symbol"), o.get("price"), "paper"
        elif ev == "broker_response" and not o.get("paper"):
            ln = o.get("line") or {}
            side, sym, price, mode = ln.get("side"), ln.get("symbol"), ln.get("limit_price"), "live"
        else:
            continue
        if side != "BUY" or not sym or not price:
            other[mode] += 1
            continue
        if sym not in cache:
            try:
                cache[sym] = history(sym)
            except Exception:
                cache[sym] = None
        s = cache[sym]
        if s is None or not len(s):
            other[mode] += 1
            continue
        start = pd.Timestamp(datetime.fromisoformat(o["ts"]).date())
        end = min(now, s.index[-1])
        r = _ret(price, _asof(s, end))
        tri = _tri_return(nifty, start, end)
        if r is None or tri is None:
            other[mode] += 1
            continue
        rows[mode].append({"ret": r, "excess": r - tri})
    for mode in ("paper", "live"):
        st = _stats(rows[mode], "beat", min_calls)
        st["not_scored"] = other[mode]
        out[mode] = st
    return out


def miscalibration(perf: dict) -> list[str]:
    """Plain-English flags for the owner to review. Reports only; never edits rules."""
    notes = []
    for key, g in perf.get("groups", {}).items():
        rule = g.get("hit_rule")
        for h, st in g["horizons"].items():
            if st["insufficient"] or st["n"] == 0:
                continue
            ex, ret = st["avg_excess_vs_nifty_tri_pct"], st["avg_return_pct"]
            label = f"{g['verdict']} ({g['kind']})"
            if rule == "lag" and ex > 0:
                notes.append(f"{label} calls outperformed the Nifty by {ex:.1f} points on average over {h} days "
                             f"({st['n']} calls). Worth reviewing the thresholds behind them.")
            elif rule == "beat" and ex < 0:
                notes.append(f"{label} calls underperformed the Nifty by {abs(ex):.1f} points on average over "
                             f"{h} days ({st['n']} calls). Worth reviewing the thresholds behind them.")
            elif rule == "lower" and ret > 0:
                notes.append(f"{label} calls: the stocks rose {ret:.1f}% on average over {h} days "
                             f"({st['n']} calls), so waiting cost money. Worth reviewing the triggers.")
    return notes


@cli.command("track-record")
def _track_cmd(argv: list[str]) -> None:
    since = None
    if "--since" in argv:
        i = argv.index("--since")
        since = argv[i + 1] if i + 1 < len(argv) else None
        if not since or len(since) != 10:
            cli.fail("usage: track-record [--since YYYY-MM-DD]")
            return
        try:
            date.fromisoformat(since)
        except ValueError:
            cli.fail("usage: track-record [--since YYYY-MM-DD]")
            return
    try:
        verdicts = store.read_jsonl("verdicts.jsonl")
        perf = performance(verdicts, history=_default_history, today=_today(), since=since)
        orders = orders_performance(store.read_jsonl("orders.jsonl"), history=_default_history, today=_today())
    except Exception as e:
        cli.fail(f"track record unavailable: {e}")
        return
    warns = [TRI_NOTE]
    if perf["unknown_kinds"]:
        warns.append(f"unknown verdict kinds not scored: {perf['unknown_kinds']}")
    if perf["not_scored"]:
        warns.append(f"{len(perf['not_scored'])} verdicts not scored (see data.verdicts.not_scored)")
    cli.emit({"verdicts": perf, "orders": orders, "miscalibration": miscalibration(perf)},
             sources=[{"name": "yfinance ^NSEI and stock closes; AMFI NAV for funds", "url": "",
                       "as_of": _today()}], warnings=warns)
