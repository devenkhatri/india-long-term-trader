"""Daily alert evaluation for watchlist triggers. Run by launchd at alerts.time IST, Mon-Fri."""
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

import yaml

from engine import cli, rules, store, watchlist

ALERTS = "alerts.jsonl"
HOLIDAYS_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "market-holidays.md"
SESSION_TYPES = ("results_filed", "insider_buying")


# --- data access (monkeypatched in tests) ---
def _history(symbol: str):
    from engine import prices
    return prices.history(symbol, years=2)


def _last_close(symbol: str) -> float:
    return float(_history(symbol)["close"].iloc[-1])


def _dma200(symbol: str) -> tuple[float, float | None]:
    close = _history(symbol)["close"].astype(float)
    dma = float(close.tail(200).mean()) if len(close) >= 200 else None
    return float(close.iloc[-1]), dma


def _latest_eps(symbol: str) -> float | None:
    """TTM EPS from the last four quarters if present, else latest annual EPS. Raises FileNotFoundError without export."""
    from engine import screener_import
    d = screener_import.load(symbol)
    q = [x.get("eps") for x in (d.get("quarters") or [])][-4:]
    if len(q) == 4 and all(v is not None for v in q):
        return float(sum(q))
    annual = [v for v in (d.get("eps") or []) if v is not None]
    return float(annual[-1]) if annual else None


def _notify(message: str) -> None:
    safe = message.replace("\\", "\\\\").replace('"', '\\"')
    script = f'display notification "{safe}" with title "Invest alerts"'
    subprocess.run(["osascript", "-e", script], check=False, timeout=15)


# --- calendar ---
def _holidays() -> set[str]:
    try:
        text = HOLIDAYS_PATH.read_text(encoding="utf-8")
        m = re.search(r"```yaml\n(.*?)\n```", text, re.S)
        data = yaml.safe_load(m.group(1)) if m else {}
    except OSError:
        return set()
    out = set()
    for days in (data.get("holidays") or {}).values():
        out.update(str(d) for d in (days or []))
    return out


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d.isoformat() not in _holidays()


# --- evaluation ---
def _evaluate(item: dict) -> tuple[str, dict]:
    """Return (status, detail): fired | not_fired | session | cannot_evaluate."""
    t, sym, level = item["trigger"]["type"], item["symbol"], item["trigger"]["level"]
    if t in SESSION_TYPES:
        return "session", {}
    try:
        if t == "price_below":
            p = _last_close(sym)
            return ("fired" if p < level else "not_fired"), {"price": p}
        if t == "above_dma200":
            p, dma = _dma200(sym)
            if dma is None:
                return "cannot_evaluate", {"reason": "less than 200 days of price history"}
            return ("fired" if p > dma else "not_fired"), {"price": p, "dma200": round(dma, 2)}
        if t == "pe_below":
            try:
                eps = _latest_eps(sym)
            except FileNotFoundError:
                return "cannot_evaluate", {"reason": "no Screener export for EPS"}
            if not eps or eps <= 0:
                return "cannot_evaluate", {"reason": "EPS missing or not positive"}
            p = _last_close(sym)
            pe = p / eps
            return ("fired" if pe < level else "not_fired"), {"price": p, "eps": eps, "pe": round(pe, 2)}
    except Exception as e:  # network or data trouble must not kill the whole run
        return "cannot_evaluate", {"reason": f"{type(e).__name__}: {e}"}
    return "cannot_evaluate", {"reason": f"unknown trigger {t}"}


def _alert_id(day: str, item: dict, kind: str) -> str:
    return f"{day}:{item['symbol']}:{item['trigger']['type']}:{kind}"


def run(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    day = now.date()
    if not is_trading_day(day):
        return []
    today = day.isoformat()
    existing = store.read_jsonl(ALERTS)
    done = {a.get("id") for a in existing}
    cannot_before = {(a["symbol"], a["trigger"]["type"]) for a in existing if a.get("kind") == "cannot_evaluate"}
    new: list[dict] = []
    for item in watchlist.list(include_paused=False):
        status, detail = _evaluate(item)
        key = (item["symbol"], item["trigger"]["type"])
        if status == "not_fired":
            continue
        if status == "cannot_evaluate":
            if key in cannot_before:
                continue  # reported once only
            kind = "cannot_evaluate"
            aid = _alert_id("any", item, kind)
        elif status == "session":
            kind = "check_in_session"
            aid = _alert_id(today, item, kind)
        else:
            kind = "fired"
            aid = _alert_id(today, item, kind)
        if aid in done:
            continue
        rec = {"id": aid, "date": today, "ts": now.isoformat(), "kind": kind, "symbol": item["symbol"],
               "trigger": item["trigger"], "source": item.get("source"), "detail": detail, "seen": False}
        store.append_jsonl(ALERTS, rec)
        done.add(aid)
        new.append(rec)
    if new:
        fired = [r["symbol"] for r in new if r["kind"] == "fired"]
        other = len(new) - len(fired)
        parts = []
        if fired:
            parts.append("Triggers hit: " + ", ".join(fired))
        if other:
            parts.append(f"{other} item(s) to check in session")
        _notify(". ".join(parts) + ". Open Claude and ask: what fired?")
    return new


def unseen(mark_seen: bool = False) -> list[dict]:
    recs = store.read_jsonl(ALERTS)
    seen = {r["id"] for r in recs if r.get("kind") == "seen"}
    out = [r for r in recs if r.get("kind") != "seen" and not r.get("seen") and r["id"] not in seen]
    if mark_seen:
        for r in out:
            store.append_jsonl(ALERTS, {"kind": "seen", "id": r["id"], "ts": datetime.now().isoformat()})
    return out


@cli.command("alerts-run")
def _run(argv):
    now = None
    if "--now" in argv:
        now = datetime.fromisoformat(argv[argv.index("--now") + 1])
    cli.emit({"alerts": run(now), "alerts_time": rules.get("alerts.time")})


@cli.command("alerts-unseen")
def _unseen(argv):
    cli.emit({"alerts": unseen(mark_seen="--mark-seen" in argv)})


@cli.command("brief-time")
def _brief_time(argv):
    cli.emit({"brief_time": store.settings().get("brief_time", "08:30")})
