"""Holdings import: normalise broker holdings (MCP JSON or CSV) into one shape, merge, and derive lot buy dates.

Normalised row: broker, symbol, isin, qty, avg_price, buy_date (ISO str or None), kind ("equity"|"mf"),
plus optional last_price, name, security_id, folio. Broker shapes are matched through alias maps; a shape that
cannot be read raises ValueError naming the missing fields (never a silent zero).
"""
import csv
import json
from datetime import date

from engine import cli

SYMBOL = ("tradingsymbol", "trading_symbol", "symbol", "tradingSymbol")
QTY = ("quantity", "qty", "totalQty", "available_quantity")
T1 = ("t1_quantity", "t1Qty")
AVG = ("average_price", "avgCostPrice", "avg_price", "averagePrice")
ISIN = ("isin",)
LAST = ("last_price", "ltp", "lastPrice")
BUY_DATE = ("buy_date", "purchase_date")
NAME = ("company_name", "fund", "name")
LIST_KEYS = ("holdings", "data", "results", "mf_holdings")


def _pick(row: dict, names: tuple):
    low = {str(k).strip().lower(): v for k, v in row.items()}
    for n in names:
        v = low.get(n.lower())
        if v not in (None, ""):
            return n.lower(), v
    return None, None


def _num(v, field):
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        raise ValueError(f"{field}: not a number: {v!r}") from None


def _date(v) -> str | None:
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v).strip()[:10]).isoformat()
    except ValueError:
        raise ValueError(f"buy_date: not an ISO date (YYYY-MM-DD): {v!r}") from None


def _rows(raw) -> list:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for k in LIST_KEYS:
            if isinstance(raw.get(k), list):
                return raw[k]
        for v in raw.values():  # one level deeper, e.g. {"data": {"holdings": [...]}}
            if isinstance(v, dict):
                for k in LIST_KEYS:
                    if isinstance(v.get(k), list):
                        return v[k]
    raise ValueError("unrecognised holdings shape: expected a list, or an object with a "
                     f"list under one of {list(LIST_KEYS)}")


def _row(r: dict, broker: str, kind: str | None) -> dict:
    if not isinstance(r, dict):
        raise ValueError(f"unrecognised holdings row (not an object): {r!r}")
    sk, sym = _pick(r, SYMBOL)
    qk, qty = _pick(r, QTY)
    _, avg = _pick(r, AVG)
    missing = [f"{f} (one of {list(a)})" for f, a, v in
               (("symbol", SYMBOL, sym), ("qty", QTY, qty), ("avg_price", AVG, avg)) if v is None]
    if missing:
        raise ValueError(f"unrecognised holdings shape for {broker}: missing {', '.join(missing)}; "
                         f"row keys: {sorted(r)}")
    q = _num(qty, "qty")
    if qk in ("quantity", "qty", "available_quantity"):  # settled qty excludes T+1 shares
        _, t1 = _pick(r, T1)
        q += _num(t1, "t1_quantity") if t1 is not None else 0
    is_mf = kind == "mf" or (kind is None and any(k in {str(x).lower() for x in r} for k in ("folio", "fund")))
    _, isin = _pick(r, ISIN)
    _, last = _pick(r, LAST)
    _, nm = _pick(r, NAME)
    _, bd = _pick(r, BUY_DATE)
    out = {"broker": broker, "symbol": str(sym).strip().upper() if not is_mf else str(sym).strip(),
           "isin": isin, "qty": q, "avg_price": _num(avg, "avg_price"), "buy_date": _date(bd),
           "kind": "mf" if is_mf else "equity",
           "last_price": _num(last, "last_price") if last is not None else None}
    if nm:
        out["name"] = nm
    for k in ("securityId", "security_id"):
        if r.get(k) not in (None, ""):
            out["security_id"] = str(r[k])
    if r.get("folio"):
        out["folio"] = r["folio"]
    return out


def normalise(raw, broker: str, kind: str | None = None) -> list[dict]:
    return [_row(r, broker, kind) for r in _rows(raw)]


def from_csv(path) -> list[dict]:
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            r = {str(k).strip().lower().replace(" ", "_"): v for k, v in r.items() if k}
            r.setdefault("avg_price", r.get("average_price") or r.get("avg_cost"))
            broker = (r.get("broker") or "csv").strip().lower()
            kind = (r.get("type") or r.get("kind") or "").strip().lower() or None
            if kind not in (None, "equity", "mf"):
                raise ValueError(f"type must be equity or mf, got {kind!r}")
            out.append(_row(r, broker, kind))
    return out


def merge(lists: list[list[dict]]) -> list[dict]:
    """Concatenate; the same ISIN/symbol at different brokers stays as separate lots (see totals())."""
    rows = [dict(h) for lst in lists for h in lst]
    return sorted(rows, key=lambda h: (h["symbol"], h["broker"], h.get("buy_date") or ""))


def totals(rows: list[dict]) -> list[dict]:
    agg: dict = {}
    for h in rows:
        key = h.get("isin") or h["symbol"]
        a = agg.setdefault(key, {"symbol": h["symbol"], "isin": h.get("isin"), "kind": h["kind"],
                                 "qty": 0.0, "invested": 0.0, "brokers": []})
        a["qty"] += h["qty"]
        a["invested"] += h["qty"] * h["avg_price"]
        if h["broker"] not in a["brokers"]:
            a["brokers"].append(h["broker"])
    for a in agg.values():
        a["avg_price"] = a["invested"] / a["qty"] if a["qty"] else 0.0
    return list(agg.values())


# ---- tradebook -> per-lot FIFO buy dates ----

def tradebook_from_csv(path) -> list[dict]:
    out = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            r = {str(k).strip().lower().replace(" ", "_"): v for k, v in r.items() if k}
            _, sym = _pick(r, SYMBOL)
            _, side = _pick(r, ("side", "trade_type", "buy_sell", "type"))
            _, qty = _pick(r, QTY)
            _, d = _pick(r, ("date", "trade_date", "order_execution_time"))
            _, px = _pick(r, ("price", "trade_price", "average_price"))
            if None in (sym, side, qty, d):
                raise ValueError(f"unrecognised tradebook shape: missing symbol/side/qty/date; keys {sorted(r)}")
            out.append({"symbol": str(sym).upper(), "side": str(side).strip().upper()[:1] == "B" and "BUY" or "SELL",
                        "qty": _num(qty, "qty"), "date": _date(d), "price": _num(px, "price") if px else None})
    return out


def apply_tradebook(rows: list[dict], tradebook: list[dict] | None) -> list[dict]:
    """Give equity rows FIFO buy dates from a tradebook; rows split into one row per lot.

    Sells consume the oldest buys. If the book has more remaining shares than held (missing sells), the oldest
    are dropped; if fewer (older purchases, bonus, transfers), the rest keep buy_date None.
    """
    if not tradebook:
        return [dict(r) for r in rows]
    lots: dict[str, list[list]] = {}
    for t in sorted(tradebook, key=lambda t: t["date"]):
        sym = t["symbol"].upper()
        q = lots.setdefault(sym, [])
        if str(t["side"]).upper().startswith("B"):
            q.append([t["date"], float(t["qty"])])
        else:
            left = float(t["qty"])
            while left > 1e-9 and q:
                take = min(left, q[0][1])
                q[0][1] -= take
                left -= take
                if q[0][1] <= 1e-9:
                    q.pop(0)
    held = {}
    for r in rows:
        if r["kind"] == "equity":
            held[r["symbol"]] = held.get(r["symbol"], 0.0) + r["qty"]
    for sym, q in lots.items():  # drop oldest if book exceeds what is held
        excess = sum(l[1] for l in q) - held.get(sym, 0.0)
        while excess > 1e-9 and q:
            take = min(excess, q[0][1])
            q[0][1] -= take
            excess -= take
            if q[0][1] <= 1e-9:
                q.pop(0)
    out = []
    for r in rows:
        q = lots.get(r["symbol"]) if r["kind"] == "equity" and not r.get("buy_date") else None
        if not q:
            out.append(dict(r))
            continue
        need = r["qty"]
        while need > 1e-9 and q:
            take = min(need, q[0][1])
            out.append({**r, "qty": take, "buy_date": q[0][0]})
            q[0][1] -= take
            need -= take
            if q[0][1] <= 1e-9:
                q.pop(0)
        if need > 1e-9:
            out.append({**r, "qty": need, "buy_date": None})
    return out


# ---- CLI ----

@cli.command("holdings-import")
def _cmd(argv: list[str]) -> None:
    usage = "usage: holdings-import (--broker NAME --file F | --csv F)... [--out F]"
    lists, out_path, i, broker = [], None, 0, None
    try:
        while i < len(argv):
            a = argv[i]
            if a not in ("--broker", "--file", "--csv", "--out") or i + 1 >= len(argv):
                cli.fail(usage)
            v = argv[i + 1]
            i += 2
            if a == "--broker":
                broker = v
            elif a == "--file":
                if not broker:
                    cli.fail(usage + " (--broker must come before --file)")
                with open(v, encoding="utf-8") as f:
                    lists.append(normalise(json.load(f), broker))
                broker = None
            elif a == "--csv":
                lists.append(from_csv(v))
            else:
                out_path = v
        if not lists:
            cli.fail(usage)
        rows = merge(lists)
    except (OSError, ValueError) as e:
        cli.fail(f"could not import holdings: {e}")
        return
    if out_path:
        import os
        p = os.path.abspath(out_path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        import tempfile
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2)
        os.replace(tmp, p)
    unknown = sum(1 for r in rows if r["kind"] == "equity" and not r["buy_date"])
    cli.emit({"holdings": rows, "totals": totals(rows), "count": len(rows), "saved_to": out_path},
             warnings=([f"{unknown} equity lots have no buy date; tax will show 'unknown' unless you pass a tradebook"]
                       if unknown else []))
