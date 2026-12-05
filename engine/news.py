"""News classifier. Items come from WebSearch/WebFetch done by the skill; this module only labels them.

Item in:  {date, source, title, summary, url, kind}
Item out: same plus label ("Red flag"|"Positive"|"Neutral"), severity ("serious"|"normal"|None),
          route ("results-analyst"|None), matched_rule (the pattern that decided the label).
"""
import difflib
import json
import re
from pathlib import Path

from engine import cli, rules

PARTIAL_NOTE = "Coverage is partial: from media and company sources, not NSE's filing feed."
_NEAR_TITLE = 0.9


def _search(patterns: list[str], text: str) -> str | None:
    for p in patterns:
        if re.search(p, text, re.I | re.S):
            return p
    return None


def _pledge_jump(text: str) -> str | None:
    if not re.search(rules.get("news.pledge_increase_words"), text, re.I):
        return None
    limit = rules.get("red_flags.pledge_jump_pp")
    for p in rules.get("news.pledge_patterns"):
        for m in re.finditer(p, text, re.I | re.S):
            if float(m.group(1)) > limit:
                return f"pledge increase > {limit} pp"
    return None


def _clauses(text: str) -> list[str]:
    return [c for c in re.split(rules.get("news.clause_split"), text, flags=re.I) if c.strip()]


_BREAK = re.compile(r"[,;:]|\bbut\b|\bwhile\b|\bhowever\b|\balthough\b", re.I)


def _cancels(clause: str, neg: tuple[int, int], match: tuple[int, int], window: int) -> bool:
    """A negation cancels a serious match only when it directly precedes it: it starts at or before the match,
    at most `window` words sit between them, and no comma/semicolon/colon/"but" sits between."""
    if neg[0] > match[0]:
        return False
    if neg[1] > match[0]:  # overlaps the match itself ("no fraud"): only the lead-in text is checked
        return not _BREAK.search(clause[neg[0]:match[0]])
    between = clause[neg[1]:match[0]]
    return len(between.split()) <= window and not _BREAK.search(between)


def _serious_in_clause(clause: str) -> str | None:
    """First serious pattern with a match not directly preceded by a negation (same clause)."""
    window = rules.get("news.negation_window_words")
    negs = [m.span() for p in rules.get("news.not_serious_patterns")
            for m in re.finditer(p, clause, re.I | re.S)]
    for p in rules.get("news.serious_patterns"):
        for m in re.finditer(p, clause, re.I | re.S):
            if not any(_cancels(clause, n, m.span(), window) for n in negs):
                return p
    return None


def _serious(text: str) -> str | None:
    for clause in _clauses(text):
        hit = _serious_in_clause(clause)
        if hit:
            return hit
        if not _search(rules.get("news.not_serious_patterns"), clause) and (pj := _pledge_jump(clause)):
            return pj
    return None


def _classify_one(it: dict) -> dict:
    text = f"{it.get('title') or ''}. {it.get('summary') or ''}"
    label, severity, route, rule = "Neutral", None, None, None

    serious = _serious(text)
    if serious:
        label, severity, rule = "Red flag", "serious", serious
    else:
        if (m := _search(rules.get("news.red_flag_patterns"), text)):
            label, severity, rule = "Red flag", "normal", m
        elif (m := _search(rules.get("news.results_patterns"), text)):
            route, rule = "results-analyst", m
        elif (m := _search(rules.get("news.positive_patterns"), text)):
            label, rule = "Positive", m
    out = {**it, "label": label, "severity": severity, "route": route, "matched_rule": rule}
    # Claude may raise (never lower) severity when it read a clear regulatory/fraud action the patterns missed.
    if (it.get("raised_by") == "claude" and it.get("severity") == "serious"
            and str(it.get("raise_reason") or "").strip() and severity != "serious"):
        out.update(label="Red flag", severity="serious", route=None,
                   matched_rule=f"raised by Claude: {str(it['raise_reason']).strip()}")
    elif it.get("raised_by") == "claude" and severity != "serious":
        out.pop("raised_by", None)
    if severity == "serious" and it.get("raised_by") == "claude":
        out["raised_by"] = "claude"
    return out


def _norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _dedupe(items: list[dict]) -> list[dict]:
    kept: list[dict] = []
    urls: set[str] = set()
    for it in items:
        url = (it.get("url") or "").strip().rstrip("/").lower()
        if url and url in urls:
            continue
        nt = _norm_title(it.get("title"))
        if any(k.get("date") == it.get("date")
               and difflib.SequenceMatcher(None, nt, _norm_title(k.get("title"))).ratio() >= _NEAR_TITLE
               for k in kept):
            continue
        if url:
            urls.add(url)
        kept.append(it)
    return kept


def classify(items: list[dict]) -> list[dict]:
    """Dedupe, label, and sort: red flags first, then positives, then neutral; newest first within each."""
    out = [_classify_one(i) for i in _dedupe(items)]
    out.sort(key=lambda i: i.get("date") or "", reverse=True)
    order = {"Red flag": 0, "Positive": 1, "Neutral": 2}
    out.sort(key=lambda i: (order[i["label"]], 0 if i["severity"] == "serious" else 1))
    return out


@cli.command("news-classify")
def _cmd(argv: list[str]) -> None:
    if len(argv) != 2 or argv[0] != "--items":
        cli.fail("usage: news-classify --items <json file>")
    try:
        items = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        cli.fail(f"cannot read items file {argv[1]}: {e}")
    if isinstance(items, dict):
        items = items.get("items", [])
    if not isinstance(items, list):
        cli.fail("items file must hold a JSON list of items")
    out = classify(items)
    counts = {
        "serious": sum(i["severity"] == "serious" for i in out),
        "red_flags": sum(i["label"] == "Red flag" for i in out),
        "positive": sum(i["label"] == "Positive" for i in out),
        "neutral": sum(i["label"] == "Neutral" for i in out),
        "input": len(items),
    }
    cli.emit({"items": out, "counts": counts}, warnings=[PARTIAL_NOTE])


def fetch(query: str, days: int = 30, limit: int = 15) -> list[dict]:
    """Recent headlines from Google News RSS (India edition). Raises on network trouble."""
    import httpx
    from datetime import datetime, timedelta, timezone
    from email.utils import parsedate_to_datetime
    from xml.etree import ElementTree
    r = httpx.get("https://news.google.com/rss/search",
                  params={"q": f"{query} when:{days}d", "hl": "en-IN", "gl": "IN", "ceid": "IN:en"},
                  timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    items = []
    for el in ElementTree.fromstring(r.content).iter("item"):
        try:
            when = parsedate_to_datetime(el.findtext("pubDate")).astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        if when < datetime.now(timezone.utc) - timedelta(days=days):
            continue
        src = el.find("source")
        items.append({"date": when.date().isoformat(), "source": src.text if src is not None else "Google News",
                      "title": (el.findtext("title") or "").strip(), "summary": "", "url": el.findtext("link") or "",
                      "kind": "news"})
        if len(items) >= limit:
            break
    return items


def check(query: str, days: int = 30) -> dict:
    """Fetch and classify. Returns {items, red_flags, checked}; checked is False when the fetch failed."""
    try:
        out = classify(fetch(query, days))
    except Exception as e:
        return {"items": [], "red_flags": [], "checked": False, "error": str(e)}
    return {"items": out, "red_flags": [i for i in out if i.get("label") == "Red flag"], "checked": True}


@cli.command("news")
def _news_cmd(argv: list[str]) -> None:
    if not argv:
        cli.fail("usage: news <company name or symbol>")
    out = check(" ".join(argv))
    cli.emit(out, sources=[{"name": "Google News RSS", "url": "https://news.google.com", "as_of": None}],
             warnings=[PARTIAL_NOTE] + ([f"news fetch failed: {out['error']}"] if not out["checked"] else []))
