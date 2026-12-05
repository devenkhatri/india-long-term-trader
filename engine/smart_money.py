"""smart-money: who is buying and selling, from web-sourced insider/deal items. Pure functions, no network.

NSE blocks automated requests, so Claude gathers items by WebSearch/WebFetch in the skill and writes
data/tmp/smart-<SYMBOL>.json:
  {"items": [{date, person_or_entity, category, action, qty, value_cr, pct_of_company, source, url}],
   "shareholding": [{quarter, promoter_pct, fii_pct, dii_pct, public_pct, pledge_pct}]}   (oldest first)
A bare list is read as items only. Coverage is partial and always labelled so.
"""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from engine import cli, rules

COVERAGE_NOTE = "Partial: from media and data sites, not NSE filings"
INVESTORS_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "big-investors.md"
EXCLUDED_ACTIONS = {"esop", "gift", "inter_se"}
INSIDER = {"promoter", "promoter_group", "director", "kmp"}
PROMOTER = {"promoter", "promoter_group"}
WINDOWS = (30, 90, 365)
LABEL_WINDOW = "90"
SME_SUFFIXES = ("-SM", "-ST")
NOTES = {
    "no_deals": "No large deals found. No large deals is not the same as no interest: bulk and block deals only show big single-day trades.",
    "sells": "Big investors also sell without a bulk deal, so a past purchase shown here may already have been sold.",
    "support": "Smart-money activity is supporting evidence, never the reason to buy. It cannot turn Avoid into Buy.",
    "illiquid": "Small or SME-platform stock: big-investor buying here can be a pump-and-dump cover. Treat with caution.",
    "no_cap": "Market cap not given, so the traction score could not be sized; label is Neutral.",
}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).split())


def _watchlist() -> list[dict]:
    text = INVESTORS_PATH.read_text(encoding="utf-8")
    m = re.search(r"```yaml\n(.*?)\n```", text, re.S)
    return (yaml.safe_load(m.group(1)) or {}).get("investors", []) if m else []


def match_investor(name: str) -> str | None:
    """Canonical watchlist name if `name` contains a watchlist name or alias (case-insensitive, whole words)."""
    hay = f" {_norm(name)} "
    for inv in _watchlist():
        for n in [inv["name"], *(inv.get("aliases") or [])]:
            if n and f" {_norm(n)} " in hay:
                return inv["name"]
    return None


def _d(s) -> date | None:
    if isinstance(s, date):
        return s
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(s).strip()[:11], fmt).date()
        except ValueError:
            continue
    return None


def _weight(t: dict) -> float:
    """Promoter and other insiders (directors, KMP) weigh most, institutions next, watchlist individuals least.
    Individuals not on the watchlist carry no weight."""
    w = rules.get("smart_money.weights")
    cat = t.get("category")
    if cat in INSIDER:
        return w["promoter"]
    if cat == "institution":
        return w["institution"]
    if cat == "individual" and match_investor(t.get("person_or_entity", "")):
        return w["individual"]
    return 0


def _clean(items: list[dict]) -> list[dict]:
    out = []
    for t in items or []:
        d = _d(t.get("date"))
        if d is None or t.get("action") in EXCLUDED_ACTIONS:
            continue
        out.append({**t, "_d": d, "value_cr": float(t.get("value_cr") or 0)})
    return out


def _cluster(trades: list[dict], today: date) -> bool:
    """>= cluster_insiders distinct insiders buying within cluster_days, the window ending in the last cluster_days."""
    need, days = rules.get("smart_money.cluster_insiders"), rules.get("smart_money.cluster_days")
    buys = sorted((t for t in trades if t["category"] in INSIDER and t["action"] == "buy" and t["_d"] <= today),
                  key=lambda t: t["_d"])
    for i, b in enumerate(buys):
        who = {_norm(x["person_or_entity"]) for x in buys[i:] if x["_d"] <= b["_d"] + timedelta(days=days)}
        if len(who) >= need and b["_d"] + timedelta(days=days) >= today - timedelta(days=days):
            return True
    return False


def _holding_changes(sh: list[dict]) -> dict | None:
    if len(sh) < 2:
        return None
    a, b = sh[-2], sh[-1]
    out = {"from": a.get("quarter"), "to": b.get("quarter")}
    for k in ("promoter_pct", "fii_pct", "dii_pct", "public_pct", "pledge_pct"):
        if a.get(k) is not None and b.get(k) is not None:
            out[k] = round(b[k] - a[k], 4)
    return out


def _signed(t: dict) -> float:
    return t["value_cr"] * (1 if t["action"] == "buy" else -1)


def stock_signals(symbol: str, data: dict | list, market_cap_cr: float | None, as_of: date | None = None) -> dict:
    items = data if isinstance(data, list) else (data or {}).get("items", [])
    sh = [] if isinstance(data, list) else (data or {}).get("shareholding", [])
    today = as_of or date.today()
    trades = _clean(items)
    thr = rules.get("smart_money.traction_threshold_pct")  # percent units: 0.05 means 0.05% of market cap
    windows = {}
    for n in WINDOWS:
        sel = [t for t in trades if today - timedelta(days=n) <= t["_d"] <= today and t["action"] in ("buy", "sell")]
        weighted = sum(_signed(t) * _weight(t) for t in sel)
        windows[str(n)] = {"net_value_cr": round(sum(_signed(t) for t in sel), 4),
                           "weighted_net_cr": round(weighted, 4),
                           "score_pct": round(weighted / market_cap_cr * 100, 6) if market_cap_cr else None,
                           "trades": len(sel)}
    score = windows[LABEL_WINDOW]["score_pct"]
    label = "Neutral" if score is None else "Rising" if score > thr else "Fading" if score < -thr else "Neutral"

    r90 = [t for t in trades if today - timedelta(days=90) <= t["_d"] <= today]
    prom_net = sum(_signed(t) for t in r90 if t["category"] in PROMOTER and t["action"] in ("buy", "sell"))
    pledge_up = (len(sh) >= 2 and sh[-1].get("pledge_pct") is not None and sh[-2].get("pledge_pct") is not None
                 and sh[-1]["pledge_pct"] > sh[-2]["pledge_pct"])
    pledge_item = any(t["action"] == "pledge" and t["category"] in PROMOTER for t in r90)

    illiquid = symbol.upper().endswith(SME_SUFFIXES) or (
        market_cap_cr is not None and market_cap_cr < rules.get("smart_money.illiquid_cap_cr"))
    top = sorted((t for t in trades if t["action"] in ("buy", "sell")), key=lambda t: -t["value_cr"])[:5]
    notes = []
    if not any(t["category"] in ("institution", "individual") for t in trades):
        notes.append(NOTES["no_deals"])
    notes += [NOTES["sells"], NOTES["support"]]
    if illiquid:
        notes.append(NOTES["illiquid"])
    if market_cap_cr is None:
        notes.append(NOTES["no_cap"])
    dates = sorted(t["_d"].isoformat() for t in trades)
    return {"symbol": symbol, "traction": label, "windows": windows, "cluster_buying": _cluster(trades, today),
            "promoter_selling_with_pledge_rise": prom_net < 0 and (pledge_up or pledge_item),
            "top_trades": [{k: v for k, v in t.items() if k != "_d"} for t in top],
            "illiquid_warning": illiquid, "holding_changes": _holding_changes(sh), "notes": notes,
            "latest_trade_date": dates[-1] if dates else None,
            "coverage_note": COVERAGE_NOTE, "partial": True}


def market_scan(items_by_symbol: dict, caps: dict, as_of: date | None = None) -> dict:
    rows = []
    for sym, data in items_by_symbol.items():
        s = stock_signals(sym, data, caps.get(sym), as_of=as_of)
        score = s["windows"][LABEL_WINDOW]["score_pct"]
        if score is None:
            continue
        rows.append({"symbol": sym, "traction": s["traction"], "score_pct": score,
                     "cluster_buying": s["cluster_buying"], "illiquid_warning": s["illiquid_warning"],
                     "promoter_selling_with_pledge_rise": s["promoter_selling_with_pledge_rise"],
                     "top_trades": s["top_trades"][:3]})
    return {"rising": sorted((r for r in rows if r["traction"] == "Rising"), key=lambda r: -r["score_pct"]),
            "fading": sorted((r for r in rows if r["traction"] == "Fading"), key=lambda r: r["score_pct"]),
            "coverage_note": COVERAGE_NOTE, "partial": True}


def _opt(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 >= len(argv):
            cli.fail(f"{flag} needs a value")
        v = argv[i + 1]
        del argv[i:i + 2]
        return v
    return None


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@cli.command("smart-money")
def _cmd(argv: list[str]) -> None:
    argv = list(argv)
    f, cap = _opt(argv, "--file"), _opt(argv, "--market-cap-cr")
    if not argv or not f:
        cli.fail("usage: smart-money <query> --file F [--market-cap-cr X]")
    try:
        from engine import symbols
        r = symbols.resolve(" ".join(argv))
        sym = r.get("symbol") or " ".join(argv).upper()
        out = stock_signals(sym, _read(f), float(cap) if cap else None)
    except (OSError, ValueError) as e:
        cli.fail(str(e))
        return
    cli.emit(out, sources=[{"name": "Media and data sites via WebSearch (partial)", "url": "",
                            "as_of": out["latest_trade_date"]}], warnings=[COVERAGE_NOTE])


@cli.command("smart-scan")
def _scan(argv: list[str]) -> None:
    argv = list(argv)
    d = _opt(argv, "--dir")
    if argv or not d:
        cli.fail("usage: smart-scan --dir data/tmp")
    try:
        items, caps = {}, {}
        for p in sorted(Path(d).glob("smart-*.json")):
            sym = p.stem[len("smart-"):]
            data = _read(p)
            items[sym] = data
            caps[sym] = data.get("market_cap_cr") if isinstance(data, dict) else None
    except (OSError, ValueError) as e:
        cli.fail(str(e))
        return
    cli.emit(market_scan(items, caps), sources=[{"name": "Media and data sites via WebSearch (partial)",
                                                 "url": "", "as_of": None}], warnings=[COVERAGE_NOTE])
