"""Business-quality and valuation scoring from the source-agnostic fundamentals dict."""
import re
from statistics import median

from engine import rules


def _tail(values, n):
    return list((values or [])[-n:])


def _valid(values):
    return [v for v in (values or []) if v is not None]


def _check(value, passed, note):
    return {"value": value, "pass": passed, "note": note}


def _na():
    return _check(None, None, "not applicable")


def _roce_consistency(f):
    window = rules.get("quality.roce_years_window")
    need = rules.get("quality.roce_years_required")
    floor = rules.get("quality.roce_min")
    vals = _tail(f.get("roce_pct"), window)
    valid = _valid(vals)
    good = sum(1 for v in valid if v >= floor)
    missing = window - len(valid)
    if good >= need:
        return _check(good, True, f"ROCE >= {floor}% in {good} of {len(valid)} years")
    if good + missing >= need:
        return _check(good, None, f"insufficient data: {len(valid)} of {window} years available")
    return _check(good, False, f"ROCE >= {floor}% in only {good} of {len(valid)} years")


def _debt_equity(f):
    b, e = _valid(_tail(f.get("borrowings"), 1)), _valid(_tail(f.get("equity"), 1))
    if not b or not e or e[0] <= 0:
        return _check(None, None, "insufficient data")
    de = b[0] / e[0]
    mx = rules.get("quality.debt_equity_max")
    return _check(de, de <= mx, f"debt/equity {de:.2f} vs max {mx}")


def _cash_conversion(f):
    n = rules.get("quality.cash_conversion_years")
    pairs = [(c, p) for c, p in zip(_tail(f.get("cfo"), n), _tail(f.get("net_profit"), n))
             if c is not None and p is not None]
    total_np = sum(p for _, p in pairs)
    if len(pairs) < rules.get("quality.cash_conversion_min_years") or total_np <= 0:
        return _check(None, None, "insufficient data")
    cc = sum(c for c, _ in pairs) / total_np
    mn = rules.get("quality.cash_conversion_min")
    return _check(cc, cc >= mn, f"cash conversion {cc:.2f} vs min {mn}")


def _pledge(f):
    p = f.get("pledge_pct")
    if p is None:
        return _check(None, None, "insufficient data")
    mx = rules.get("quality.pledge_max_pct")
    return _check(p, p < mx, f"pledge {p}% vs limit {mx}%")


def _roa(f):
    vals = _valid(_tail(f.get("roa_pct"), rules.get("quality.bank_roa_years")))
    if not vals:
        return _check(None, None, "insufficient data")
    avg = sum(vals) / len(vals)
    mn = rules.get("quality.nbfc_roa_min" if f.get("financial_type") == "nbfc" else "quality.bank_roa_min")
    return _check(avg, avg >= mn, f"average ROA {avg:.2f}% vs min {mn}%")


def _gnpa_trend(f):
    series = f.get("gnpa_pct") or []
    k = rules.get("quality.gnpa_lookback_years")
    if len(series) <= k or series[-1] is None or series[-1 - k] is None:
        return _check(None, None, "insufficient data")
    latest, earlier = series[-1], series[-1 - k]
    return _check(latest, latest <= earlier,
                  f"GNPA {latest}% now vs {earlier}% {k} years earlier")


INSURER_NOTE = "insurers need sector-specific metrics (not supported)"
UNCLASSIFIED_NOTE = "could not classify the business (industry lookup failed): quality not judged"


def _unjudged(f, name, note):
    pledge = _pledge(f)
    if pledge["pass"] is None:
        pledge["note"] = "pledge not verified"
    checks = {name: _check(None, None, note), "pledge": pledge}
    overall = False if pledge["pass"] is False else None
    return {"pass": overall, "checks": checks, "confidence": "low"}


def business_quality(f: dict) -> dict:
    if f.get("is_financial", False) is None:
        return _unjudged(f, "classification", UNCLASSIFIED_NOTE)
    if f.get("is_financial") and f.get("financial_type") == "insurer":
        return _unjudged(f, "insurer", INSURER_NOTE)
    if f.get("is_financial"):
        checks = {
            "roce_consistency": _na(),
            "debt_equity": _na(),
            "roa": _roa(f),
            "gnpa_trend": _gnpa_trend(f),
            "cash_conversion": _na(),
            "pledge": _pledge(f),
        }
    else:
        checks = {
            "roce_consistency": _roce_consistency(f),
            "debt_equity": _debt_equity(f),
            "cash_conversion": _cash_conversion(f),
            "pledge": _pledge(f),
        }
    core = ["roa"] if f.get("is_financial") else ["roce_consistency", "debt_equity", "cash_conversion"]
    supp = ["pledge", "gnpa_trend"] if f.get("is_financial") else ["pledge"]
    notes = {"pledge": "pledge not verified", "gnpa_trend": "bad-loan trend not verified"}
    for name in supp:
        if checks[name]["pass"] is None:
            checks[name]["note"] = notes[name]
    scored = core + supp
    if any(checks[n]["pass"] is False for n in scored):
        overall = False
    elif any(checks[n]["pass"] is None for n in core):
        overall = None
    else:
        overall = True
    if any(checks[n]["pass"] is None for n in core):
        confidence = "low"
    elif any(checks[n]["pass"] is None for n in supp):
        confidence = "medium"
    else:
        confidence = "high"
    return {"pass": overall, "checks": checks, "confidence": confidence}


def is_cyclical(industry, sector=None, name=None) -> bool:
    """True when the yfinance industry/sector or the Screener company name marks a cyclical business."""
    exact = {x.lower() for x in rules.get("cyclical.sectors") + rules.get("cyclical.industry_exact")}
    kws = [re.compile(r"\b" + re.escape(k.lower())) for k in rules.get("cyclical.industry_keywords")]
    for text in (industry, sector, name):
        t = (text or "").strip().lower()
        if not t:
            continue
        if t in exact or any(k.search(t) for k in kws):
            return True
    return False


def _eps_growth_pct(f):
    eps = _tail(f.get("eps"), rules.get("valuation.peg_years") + 1)
    if len(eps) < 2 or eps[0] is None or eps[-1] is None or eps[0] <= 0 or eps[-1] <= 0:
        return None
    return ((eps[-1] / eps[0]) ** (1 / (len(eps) - 1)) - 1) * 100


def _latest(values):
    v = _valid(values)
    return v[-1] if v else None


def _cyclical_valuation(f):
    out = {"band": "Cycle-based", "pe": f.get("pe_current"), "pb_vs_10y_range_pct": None,
           "margin_vs_10y_avg_pct": None, "late_cycle": None, "warnings": []}
    pe = f.get("pe_current")
    if pe is not None and pe <= 0:
        out["warnings"].append("PE is negative (loss-making year): PE cannot be used; judged on P/B and margins")
    n = rules.get("cyclical.margin_years")
    margins = [op / s for op, s in zip(_tail(f.get("operating_profit"), n), _tail(f.get("sales"), n))
               if op is not None and s]
    signals = []
    if margins:
        avg = sum(margins) / len(margins)
        if avg > 0:
            ratio = margins[-1] / avg
            out["margin_vs_10y_avg_pct"] = ratio * 100
            signals.append(ratio > rules.get("cyclical.late_cycle_margin_ratio"))
    pbh, price, bv = _valid(f.get("pb_history")), f.get("price"), f.get("book_value_per_share")
    if pbh and price is not None and bv and bv > 0 and max(pbh) > min(pbh):
        out["pb_vs_10y_range_pct"] = (price / bv - min(pbh)) / (max(pbh) - min(pbh)) * 100
        signals.append(out["pb_vs_10y_range_pct"] >= rules.get("cyclical.pb_late_cycle_pct"))
    else:
        out["warnings"].append("book value or P/B history not available: P/B range not used")
    if signals:
        out["late_cycle"] = any(signals)
    return out


def valuation(f: dict) -> dict:
    if is_cyclical(f.get("industry"), f.get("sector"), f.get("name")):
        return _cyclical_valuation(f)
    out = {"band": "Insufficient data", "pe": f.get("pe_current"), "pe_median_10y": None,
           "ratio": None, "peg": None, "fair_pe_level": None, "fair_price": None}
    hist = [p for p in _tail(f.get("pe_history"), rules.get("valuation.pe_history_years"))
            if p is not None and p > 0]
    pe = f.get("pe_current")
    if len(hist) < rules.get("valuation.pe_history_min"):
        return out
    med = median(hist)
    out["pe_median_10y"] = med
    fair_level = med * rules.get("valuation.fair_below")
    out["fair_pe_level"] = fair_level
    eps = _latest(f.get("eps"))
    if eps is not None and eps > 0:
        out["fair_price"] = fair_level * eps
    if pe is None or pe <= 0:
        return out
    ratio = pe / med
    out["ratio"] = ratio
    if ratio < rules.get("valuation.cheap_below"):
        out["band"] = "Cheap"
    elif ratio < rules.get("valuation.fair_below"):
        out["band"] = "Fair"
    elif ratio < rules.get("valuation.expensive_below"):
        out["band"] = "Expensive"
    else:
        out["band"] = "Very expensive"
    g = _eps_growth_pct(f)
    if g is not None and g > 0:
        out["peg"] = pe / g
    return out
