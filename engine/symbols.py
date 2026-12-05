"""Resolve a user-typed stock name or symbol to an NSE symbol.

Never silently picks a company on a fuzzy match: only an exact symbol, or a
name query that matches exactly one company, returns status "ok".
"""
import csv
import io
import re
from datetime import date
from difflib import SequenceMatcher

from engine import cli, store
from engine.nse_client import NSEClient

EQUITY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
SME_URL = "https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"
SME_SERIES = {"SM", "ST"}
_FUZZY_CUTOFF = 0.6
_MAX_CANDIDATES = 5
_STOP = {"limited", "ltd", "the", "of", "and", "co", "company"}


def _fetch_text(url: str) -> str:
    """Single network entry point; goes through the shared NSE client."""
    dest = store.data_dir() / "cache" / "_download" / url.rsplit("/", 1)[-1]
    NSEClient().download(url, dest)
    try:
        return dest.read_text(encoding="utf-8-sig")
    finally:
        dest.unlink(missing_ok=True)


def _parse(text: str) -> list[dict]:
    rows = []
    for rec in csv.DictReader(io.StringIO(text)):
        rec = {(k or "").strip().upper(): (v or "").strip() for k, v in rec.items()}
        if rec.get("SYMBOL"):
            rows.append({"symbol": rec["SYMBOL"],
                         "name": rec.get("NAME OF COMPANY", ""),
                         "series": rec.get("SERIES", "")})
    return rows


def _download_lists() -> list[dict]:
    rows = _parse(_fetch_text(EQUITY_URL))
    try:
        rows += _parse(_fetch_text(SME_URL))
    except Exception:  # SME list is best effort; main list is required
        pass
    return rows


def _load_ex() -> tuple[list[dict], list[str]]:
    """Return (rows, warnings). Falls back to the newest cached list if the download fails."""
    cache = store.data_dir() / "cache"
    path = cache / f"equity_list_{date.today().isoformat()}.csv"
    if path.exists():
        return _parse(path.read_text(encoding="utf-8")), []
    try:
        rows = _download_lists()
        if not rows:
            raise RuntimeError("NSE equity list is empty")
    except Exception as e:
        older = sorted(cache.glob("equity_list_*.csv"))
        if not older:
            raise
        latest = older[-1]
        as_of = latest.stem.removeprefix("equity_list_")
        return (_parse(latest.read_text(encoding="utf-8")),
                [f"NSE equity list is from {as_of} (today's download failed: {e})"])
    cache.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["SYMBOL", "NAME OF COMPANY", "SERIES"])
    w.writeheader()
    for r in rows:
        w.writerow({"SYMBOL": r["symbol"], "NAME OF COMPANY": r["name"], "SERIES": r["series"]})
    tmp = path.with_suffix(".tmp")
    tmp.write_text(buf.getvalue(), encoding="utf-8")
    tmp.replace(path)
    for old in cache.glob("equity_list_*.csv"):
        if old != path:
            old.unlink()
    return rows, []


def _load() -> list[dict]:
    return _load_ex()[0]


def _tokens(s: str) -> list[str]:
    return [t for t in re.sub(r"[^a-z0-9]+", " ", s.lower()).split() if t not in _STOP]


def _result(status, row=None, candidates=None) -> dict:
    return {
        "status": status,
        "symbol": row["symbol"] if row else None,
        "name": row["name"] if row else None,
        "series": row["series"] if row else None,
        "sme": bool(row and row["series"] in SME_SERIES),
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
        cli.fail(f"could not load NSE equity list: {e}")
        return
    warnings = list(res.pop("warnings", []))
    if res["sme"]:
        warnings.append("SME-platform stock: illiquid and high risk; never recommended, analyse only on explicit request.")
    cli.emit(res, sources=[{"name": "NSE EQUITY_L.csv", "url": EQUITY_URL,
                            "as_of": date.today().isoformat()}], warnings=warnings)
