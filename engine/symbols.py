"""Resolve a user-typed stock name or symbol to an NSE symbol.

Never silently picks a company on a fuzzy match: only an exact symbol, or a
name query that matches exactly one company, returns status "ok".
"""
import csv
import io
import re
from datetime import date
from difflib import SequenceMatcher

import httpx

from engine import cli, store

KITE_URL = "https://api.kite.trade/instruments/NSE"
SME_SUFFIXES = ("-SM", "-ST")
_FUZZY_CUTOFF = 0.6
_MAX_CANDIDATES = 5
_STOP = {"limited", "ltd", "the", "of", "and", "co", "company"}
_NAME_STOP = _STOP | {"lt"}  # Kite truncates "LTD" to "LT" in some names
_ETF_RE = re.compile(r"etf|bees|inav")


def _download() -> str:
    """Single network entry point: plain GET of Zerodha's public instrument list."""
    r = httpx.get(KITE_URL, timeout=60, follow_redirects=True)
    r.raise_for_status()
    return r.text


def _parse(text: str) -> list[dict]:
    """Keep only NSE cash-equity rows (instrument_type EQ, segment NSE); INDICES etc. are dropped."""
    rows = []
    for rec in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        rec = {(k or "").strip(): (v or "").strip() for k, v in rec.items()}
        sym = rec.get("tradingsymbol", "")
        if not sym or rec.get("instrument_type") != "EQ" or rec.get("segment") != "NSE":
            continue
        suffix = next((x[1:] for x in SME_SUFFIXES if sym.endswith(x)), "")
        rows.append({"symbol": sym, "name": rec.get("name", ""), "series": suffix or "EQ"})
    return rows


def _load_ex() -> tuple[list[dict], list[str]]:
    """Return (rows, warnings). Falls back to the newest cached list if the download fails."""
    cache = store.data_dir() / "cache"
    path = cache / f"kite_instruments_{date.today().isoformat()}.csv"
    if path.exists():
        return _parse(path.read_text(encoding="utf-8")), []
    try:
        text = _download()
        rows = _parse(text)
        if not rows:
            raise RuntimeError("Kite instrument list is empty")
    except Exception as e:
        older = sorted(cache.glob("kite_instruments_*.csv"))
        if not older:
            raise
        latest = older[-1]
        as_of = latest.stem.removeprefix("kite_instruments_")
        return (_parse(latest.read_text(encoding="utf-8")),
                [f"symbol list from {as_of} (today's download failed: {e})"])
    cache.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    for old in cache.glob("kite_instruments_*.csv"):
        if old != path:
            old.unlink()
    return rows, []


def _load() -> list[dict]:
    return _load_ex()[0]


def _tokens(s: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z0-9]+", " ", s.lower()).split() if t not in _STOP]


def _is_etf(row: dict) -> bool:
    sym = row["symbol"].upper()
    return bool(_ETF_RE.search(row["name"].lower())) or sym.endswith(("ETF", "IETF", "BEES"))


def _name_tokens(s: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).split() if t not in _NAME_STOP]


def names_match(a: str, b: str) -> bool:
    """True when two company names are the same after dropping LTD/LIMITED/punctuation. A token may be a
    Kite abbreviation of the other ("SERV" vs "SERVICES") when the shorter one has 3+ letters."""
    ta, tb = _name_tokens(a), _name_tokens(b)
    if not ta or len(ta) != len(tb):
        return False
    for x, y in zip(ta, tb):
        if x == y:
            continue
        short, long_ = sorted((x, y), key=len)
        if len(short) < 3 or not long_.startswith(short):
            return False
    return True


def _yf_ticker(symbol: str) -> str:
    for x in SME_SUFFIXES:
        if symbol.endswith(x):
            symbol = symbol[:-len(x)]
    return f"{symbol}.NS"


def _result(status, row=None, candidates=None) -> dict:
    return {
        "status": status,
        "symbol": row["symbol"] if row else None,
        "name": row["name"] if row else None,
        "series": row["series"] if row else None,
        "sme": bool(row and row["symbol"].endswith(SME_SUFFIXES)),
        "yf_ticker": _yf_ticker(row["symbol"]) if row else None,
        "candidates": [{"symbol": c["symbol"], "name": c["name"]} for c in (candidates or [])],
    }


def resolve(query: str) -> dict:
    q = (query or "").strip()
    if not q:
        return _result("not_found")
    rows, warns = _load_ex()
    res = _resolve_rows(q, rows)
    if warns:
        res["warnings"] = warns
    return res


def _resolve_rows(q: str, rows: list[dict]) -> dict:
    for r in rows:
        if r["symbol"].upper() == q.upper():
            return _result("ok", r)
    qt = _tokens(q)
    if not qt:
        return _result("not_found")
    # An exact company-name match (ignoring LTD/LIMITED/punctuation/Kite abbreviations) wins outright;
    # when ETFs share the name, the ordinary company wins.
    named = [r for r in rows if names_match(q, r["name"])]
    if len(named) > 1:
        named = [r for r in named if not _is_etf(r)] or named
    if len(named) == 1:
        return _result("ok", named[0])
    # Name match: every query token is a prefix of some name token (or the symbol).
    hits = []
    for r in rows:
        nt = _tokens(r["name"])
        if all(any(t.startswith(x) for t in nt) for x in qt) or \
                (len(qt) == 1 and r["symbol"].lower().startswith(qt[0])):
            hits.append(r)
    if len(hits) == 1:
        return _result("ok", hits[0])
    if hits:
        hits.sort(key=_is_etf)  # companies before ETFs (stable)
        return _result("ambiguous", candidates=hits[:_MAX_CANDIDATES * 2])
    # Fuzzy fallback (typos): always ambiguous, never auto-picked.
    qn = " ".join(qt)
    scored = []
    for r in rows:
        nt = _tokens(r["name"])
        best = max([SequenceMatcher(None, qn, " ".join(nt)).ratio(),
                    SequenceMatcher(None, qn, r["symbol"].lower()).ratio()]
                   + [SequenceMatcher(None, qn, t).ratio() for t in nt])
        if best >= _FUZZY_CUTOFF:
            scored.append((best, r))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return _result("not_found")
    return _result("ambiguous", candidates=[r for _, r in scored[:_MAX_CANDIDATES]])


@cli.command("resolve")
def _resolve_cmd(argv: list[str]) -> None:
    if not argv:
        cli.fail("usage: resolve <query>")
    try:
        res = resolve(" ".join(argv))
    except Exception as e:
        cli.fail(f"could not load symbol list: {e}")
        return
    warnings = list(res.pop("warnings", []))
    if res["sme"]:
        warnings.append("SME-platform stock: illiquid and high risk; never recommended, analyse only on explicit request.")
    cli.emit(res, sources=[{"name": "Zerodha Kite instruments (NSE)", "url": KITE_URL,
                            "as_of": date.today().isoformat()}], warnings=warnings)
