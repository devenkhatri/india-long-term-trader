"""Corporate events calendar. Pure logic: the events-calendar skill gathers items from the web
(data/tmp/events.json); this module validates, dedupes, filters to the window and adds notes."""
import json
import re
from datetime import date, datetime, timedelta

from engine import alerts, cli, store, watchlist

TYPES = ("results", "board_meeting", "dividend", "bonus", "split", "rights", "buyback", "agm")
# Order matters: first match wins (specific corporate actions before generic board meeting).
_KEYWORDS = (
    ("buyback", r"buy-?\s?back"),
    ("bonus", r"\bbonus\b"),
    ("split", r"\bsplit\b|sub-?division"),
    ("rights", r"rights issue|\brights\b"),
    ("dividend", r"dividend"),
    ("agm", r"\bagm\b|annual general meeting"),
    ("results", r"results|earnings"),
    ("board_meeting", r"board meeting|board of directors|\bboard\b"),
)
NOTES = {
    "buyback": "taxed as capital gains from 1 April 2026",
    "dividend": "price drop on ex-date is not a loss",
    "bonus": "price drop on ex-date is not a loss",
    "split": "price drop on ex-date is not a loss",
    "rights": "price drop on ex-date is not a loss",
    "results": "results-analyst will run after this",
}
CLOSED = "market closed that day — check the date"


def _infer(text: str) -> str | None:
    t = (text or "").lower()
    for typ, pat in _KEYWORDS:
        if re.search(pat, t):
            return typ
    return None


def normalise(items: list[dict]) -> list[dict]:
    """Validate items, fill a missing type from the detail text, dedupe symbol+type+date."""
    out, seen = [], set()
    for i in items:
        sym = str(i.get("symbol", "")).strip().upper()
        try:
            d = date.fromisoformat(str(i.get("date", "")).strip()).isoformat()
        except ValueError:
            raise ValueError(f"event for {sym or '?'} has a bad date {i.get('date')!r}; use YYYY-MM-DD") from None
        if not sym:
            raise ValueError("event is missing a symbol")
        detail = str(i.get("detail") or "")
        typ = i.get("type") or _infer(detail)
        if typ not in TYPES:
            raise ValueError(f"event for {sym} on {d} has unknown type {typ!r}; use one of {', '.join(TYPES)}")
        key = (sym, typ, d)
        if key in seen:
            continue
        seen.add(key)
        out.append({"symbol": sym, "date": d, "type": typ, "detail": detail,
                    "source": i.get("source"), "url": i.get("url")})
    return out


def upcoming(items: list[dict], symbols: list[str], days: int = 30, today: date | None = None) -> list[dict]:
    today = today or date.today()
    end = today + timedelta(days=days)
    wanted = {s.strip().upper() for s in symbols}
    out = []
    for e in items:
        d = date.fromisoformat(e["date"])
        if e["symbol"].upper() not in wanted or not (today <= d <= end):
            continue
        notes = [NOTES[e["type"]]] if e["type"] in NOTES else []
        if not alerts.is_trading_day(d):
            notes.append(CLOSED)
        out.append({**e, "note": "; ".join(notes)})
    return sorted(out, key=lambda e: (e["date"], e["symbol"], e["type"]))


def default_symbols() -> list[str]:
    """Equity symbols from the latest data/cache/holdings_*.json (if any) plus watchlist symbols."""
    syms = {i["symbol"].upper() for i in watchlist.list()}
    files = sorted((store.data_dir() / "cache").glob("holdings_*.json"))
    if files:
        raw = json.loads(files[-1].read_text(encoding="utf-8"))
        rows = raw["holdings"] if isinstance(raw, dict) and "holdings" in raw else raw
        syms |= {r["symbol"].upper() for r in rows if r.get("symbol") and r.get("kind", "equity") == "equity"}
    return sorted(syms)


def _opt(argv, name):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


@cli.command("events")
def _events(argv):
    path = _opt(argv, "--file")
    if not path:
        cli.fail("usage: events --file F [--days N] [--symbols A,B]")
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        items = normalise(raw["events"] if isinstance(raw, dict) else raw)
        days = int(_opt(argv, "--days") or 30)
        today = datetime.strptime(_opt(argv, "--today"), "%Y-%m-%d").date() if _opt(argv, "--today") else None
    except (OSError, ValueError, KeyError, TypeError) as e:
        cli.fail(f"events: {e}")
        return
    sym_opt = _opt(argv, "--symbols")
    symbols = [s for s in sym_opt.split(",") if s.strip()] if sym_opt else default_symbols()
    warnings = [] if symbols else ["no symbols: no holdings cache and an empty watchlist"]
    cli.emit({"events": upcoming(items, symbols, days, today), "symbols": symbols, "days": days,
              "coverage": "partial: built from web searches, not an official exchange feed"}, warnings=warnings)
