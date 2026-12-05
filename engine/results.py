"""Results analyst built on Screener quarterly data (no NSE/XBRL).

Source: screener_import.load(symbol)["quarters"], oldest to newest, Rs crore. An optional newer quarter
(read by the skill from the company's press release) can be appended or can replace the same period.
Ratio metrics (ebitda_margin_pct, tax_rate_pct) report yoy_pct/qoq_pct as percentage-point differences
(change_unit "pp"); all others as percent change (change_unit "pct").
"""
import json
from pathlib import Path

from engine import cli, rules, screener_import

BASIS = "Screener export, consolidated where available"
NONFIN = ["sales", "operating_profit", "ebitda_margin_pct", "other_income", "depreciation",
          "interest", "pbt", "tax_rate_pct", "net_profit", "eps"]
FIN = ["interest_earned", "interest_expended", "nii", "operating_profit", "pbt", "net_profit", "eps"]
RATIOS = {"ebitda_margin_pct", "tax_rate_pct"}


def _div(a, b):
    return None if a is None or not b else a / b


def _value(qt: dict, name: str, fin: bool):
    g = qt.get
    if name == "interest_earned":
        return g("sales")
    if name == "interest_expended":
        return g("interest")
    if name == "nii":
        return None if g("sales") is None or g("interest") is None else g("sales") - g("interest")
    if name == "ebitda_margin_pct":
        r = _div(g("operating_profit"), g("sales"))
        return None if r is None else r * 100
    if name == "tax_rate_pct":
        r = _div(g("tax"), g("pbt")) if (g("pbt") or 0) > 0 else None
        return None if r is None else r * 100
    return g(name)


def _change(cur, prev, ratio: bool):
    if cur is None or prev is None:
        return None
    if ratio:
        return round(cur - prev, 2)
    if prev <= 0:
        return None
    return round((cur / prev - 1) * 100, 2)


def _growth(qs: list[dict], i: int, key: str, lag: int = 4):
    """Percent change of qs[i][key] vs qs[i-lag]; None when unavailable."""
    if i - lag < 0:
        return None
    return _change(qs[i].get(key), qs[i - lag].get(key), False)


def _flags(qs: list[dict], fin: bool) -> list[str]:
    last = qs[-1]
    flags = []
    pbt = last.get("pbt")
    if pbt and pbt > 0:
        oi_max = rules.get("results.other_income_pbt_max")
        if not fin and last.get("other_income") is not None and last["other_income"] / pbt > oi_max:
            flags.append(f"Other income is {last['other_income'] / pbt * 100:.0f}% of profit before tax "
                         f"(limit {oi_max * 100:.0f}%)")
        if last.get("tax") is not None:
            tr = last["tax"] / pbt
            lo, hi = rules.get("results.tax_rate_min"), rules.get("results.tax_rate_max")
            if tr < lo or tr > hi:
                flags.append(f"Tax rate {tr * 100:.0f}% is outside the {lo * 100:.0f}-{hi * 100:.0f}% band")
    gap = rules.get("results.margin_gap_pp")
    n = len(qs)
    if n >= 6:
        gaps = []
        for i in (n - 2, n - 1):
            p, s = _growth(qs, i, "net_profit"), _growth(qs, i, "sales")
            gaps.append(None if p is None or s is None else p - s)
        if all(g is not None and g > gap for g in gaps):
            flags.append(f"Profit growth ran more than {gap} points ahead of revenue growth for 2 quarters "
                         f"(margin story to verify)")
    if not fin and n >= 5:
        i, s = _growth(qs, n - 1, "interest"), _growth(qs, n - 1, "sales")
        if i is not None and s is not None and i > s + gap:
            flags.append(f"Finance cost grew {i:.0f}% year on year vs revenue {s:.0f}% (debt pressure)")
    return flags


def _verdict(qs: list[dict], flags: list[str]) -> str:
    n = len(qs)
    rev, pat = _growth(qs, n - 1, "sales"), _growth(qs, n - 1, "net_profit")
    strong, weak = rules.get("results.strong_growth_pct"), rules.get("results.weak_pat_drop_pct")
    if (rev is not None and rev < 0) or (pat is not None and pat < weak) or len(flags) >= 2:
        return "Weak"
    if rev is not None and pat is not None and rev >= strong and pat >= strong and not flags:
        return "Strong"
    if rev is not None and pat is not None and (rev > 0) != (pat > 0) and rev != 0 and pat != 0:
        return "Mixed"
    return "Steady"


def analyse(symbol: str, latest_quarter: dict | None = None, audit_modified: bool | None = None,
            *, loader=screener_import.load) -> dict:
    d = loader(symbol)
    fin = bool(d.get("is_financial"))
    qs = [dict(x) for x in d["quarters"]]
    notes = [f"from Screener export dated {d.get('file_date')}"]
    if latest_quarter:
        per = latest_quarter.get("period")
        if not per:
            raise ValueError("latest quarter needs a 'period' (YYYY-MM-DD)")
        if qs and qs[-1]["period"] == per:
            qs[-1] = dict(latest_quarter)
            notes.append(f"latest quarter {per} replaced the export's figures")
        elif not qs or per > qs[-1]["period"]:
            qs.append(dict(latest_quarter))
            notes.append(f"latest quarter {per} appended to the export (newer than {qs[-2]['period'] if len(qs) > 1 else 'none'})")
        else:
            notes.append(f"latest quarter {per} ignored: older than the export's last quarter")
    if not qs:
        raise ValueError(f"No quarterly data for {symbol}")
    names = FIN if fin else NONFIN
    n = len(qs)
    series = {m: [_value(x, m, fin) for x in qs] for m in names}
    metrics = {}
    for m, vals in series.items():
        ratio = m in RATIOS
        metrics[m] = {"value": vals[-1],
                      "yoy_pct": _change(vals[-1], vals[-5], ratio) if n >= 5 else None,
                      "qoq_pct": _change(vals[-1], vals[-2], ratio) if n >= 2 else None,
                      "change_unit": "pp" if ratio else "pct"}
    flags = _flags(qs, fin)
    if fin:
        notes.append("GNPA and provisions are not in the export; check them in the results release")
    notes.append("exceptional items are not in the export, so that check was skipped")
    if n < 5:
        notes.append("fewer than 5 quarters: year-on-year figures unavailable")
    if audit_modified is None:
        notes.append("audit opinion not checked")
    return {"verdict": _verdict(qs, flags), "period": qs[-1]["period"], "basis": BASIS,
            "metrics": metrics, "trend_8q": {m: v[-8:] for m, v in series.items()},
            "flags": flags, "audit_modified": audit_modified,
            "data_note": "; ".join(notes), "links": {}}


@cli.command("results")
def _cmd(argv: list[str]) -> None:
    usage = "usage: results <name or symbol> [--latest-quarter-file F] [--audit-modified yes|no]"
    words, lq_file, audit, i = [], None, None, 0
    while i < len(argv):
        a = argv[i]
        if a in ("--latest-quarter-file", "--audit-modified"):
            if i + 1 >= len(argv):
                cli.fail(usage)
            if a == "--latest-quarter-file":
                lq_file = argv[i + 1]
            else:
                v = argv[i + 1].lower()
                if v not in ("yes", "no"):
                    cli.fail(usage)
                audit = v == "yes"
            i += 2
        else:
            words.append(a)
            i += 1
    if not words:
        cli.fail(usage)
    lq = None
    if lq_file:
        try:
            lq = json.loads(Path(lq_file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            cli.fail(f"cannot read latest quarter file {lq_file}: {e}")
        if not isinstance(lq, dict):
            cli.fail("latest quarter file must hold one JSON object")
    from engine import symbols
    r = symbols.resolve(" ".join(words))
    if r["status"] != "ok":
        cli.fail(f"could not resolve '{' '.join(words)}' ({r['status']}): {r.get('candidates')}")
    sym = r["symbol"]
    try:
        out = analyse(sym, lq, audit)
    except (FileNotFoundError, ValueError) as e:
        cli.fail(str(e))
    st = screener_import.status(sym)
    warns = []
    if st.get("stale"):
        warns.append(f"Screener file is older than {rules.get('screener.stale_days')} days "
                     f"({st['file_date']}); newer results may exist")
    cli.emit(out, sources=[{"name": "Screener.in export (owner file)", "url": "", "as_of": st.get("file_date")}],
             warnings=warns)
