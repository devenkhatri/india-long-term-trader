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


def _classify_one(it: dict) -> dict:
    text = f"{it.get('title') or ''}. {it.get('summary') or ''}"
    label, severity, route, rule = "Neutral", None, None, None

    serious = None
    if not _search(rules.get("news.not_serious_patterns"), text):
        serious = _search(rules.get("news.serious_patterns"), text) or _pledge_jump(text)
    if serious:
        label, severity, rule = "Red flag", "serious", serious
    else:
        if (m := _search(rules.get("news.red_flag_patterns"), text)):
            label, severity, rule = "Red flag", "normal", m
        elif (m := _search(rules.get("news.results_patterns"), text)):
            route, rule = "results-analyst", m
        elif (m := _search(rules.get("news.positive_patterns"), text)):
            label, rule = "Positive", m
    return {**it, "label": label, "severity": severity, "route": route, "matched_rule": rule}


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
