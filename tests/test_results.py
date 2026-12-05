import json
import shutil
from pathlib import Path

import pytest

from engine import results, scoring

FIX = Path(__file__).parent / "fixtures" / "screener"


def _resolver(q):
    return {"status": "ok", "symbol": q.upper(), "yf_ticker": q.upper() + ".NS"}


@pytest.fixture
def loader(tmp_path):
    from engine import screener_import as si
    d = tmp_path / "screener"
    d.mkdir()
    shutil.copy(FIX / "TCS.xlsx", d / "TCS.xlsx")
    shutil.copy(FIX / "HDFC Bank.xlsx", d / "HDFCBANK.xlsx")

    def _load(sym):
        fin = sym == "HDFCBANK"
        return si.load(sym, directory=d, resolver=_resolver,
                       industry_lookup=lambda s: ("Banks - Private", True) if fin else ("IT Services", False))
    return _load


def q(period, sales=100.0, op=20.0, oi=2.0, dep=3.0, intr=1.0, pbt=18.0, tax=4.5, pat=13.5, eps=1.0):
    return dict(period=period, sales=sales, expenses=sales - op, operating_profit=op, other_income=oi,
                depreciation=dep, interest=intr, pbt=pbt, tax=tax, net_profit=pat, eps=eps)


PERIODS = ["2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31", "2025-06-30",
           "2025-09-30", "2025-12-31", "2026-03-31"]


def synth(**last):
    """8 flat quarters, the last one overridden."""
    qs = [q(p) for p in PERIODS[:-1]] + [q(PERIODS[-1], **last)]
    return lambda sym: {"quarters": qs, "is_financial": False, "file_date": "2026-01-01"}


def test_nonfin_core_metrics(loader):
    r = results.analyse("TCS", loader=loader)
    assert r["period"] == "2026-09-30"
    assert r["basis"] == "Screener export, consolidated where available"
    for k in ["sales", "operating_profit", "ebitda_margin_pct", "other_income", "depreciation",
              "interest", "pbt", "tax_rate_pct", "net_profit", "eps"]:
        assert k in r["metrics"] and r["metrics"][k]["value"] is not None
    assert r["metrics"]["ebitda_margin_pct"]["value"] == pytest.approx(18815 / 73188 * 100)
    assert r["metrics"]["tax_rate_pct"]["value"] == pytest.approx(4704 / 18638 * 100)
    assert len(r["trend_8q"]["sales"]) == 8
    assert r["audit_modified"] is None
    assert "2026-" in r["data_note"] or "from Screener export dated" in r["data_note"]
    assert r["verdict"] in {"Strong", "Steady", "Mixed", "Weak"}


def test_bank_metrics_nii(loader):
    r = results.analyse("HDFCBANK", loader=loader)
    m = r["metrics"]
    assert set(m) == {"interest_earned", "interest_expended", "nii", "operating_profit", "pbt", "net_profit", "eps"}
    assert m["nii"]["value"] == pytest.approx(95131.63 - 50667.43)
    assert m["interest_earned"]["value"] == pytest.approx(95131.63)
    assert "other_income" not in m
    assert "GNPA" in r["data_note"] or "provisions" in r["data_note"]


def test_yoy_qoq_math(loader):
    r = results.analyse("TCS", loader=loader)
    s = r["metrics"]["sales"]
    # latest 73188, same quarter last year 65799, previous quarter 72275 (from the TCS fixture)
    assert s["yoy_pct"] == pytest.approx((73188 / 65799 - 1) * 100, abs=0.01)
    assert s["yoy_pct"] == pytest.approx(11.23, abs=0.01)
    assert s["qoq_pct"] == pytest.approx(1.26, abs=0.01)


def test_short_history_gives_none():
    ld = lambda s: {"quarters": [q("2026-03-31"), q("2026-06-30")], "is_financial": False, "file_date": "x"}
    r = results.analyse("X", loader=ld)
    assert r["metrics"]["sales"]["yoy_pct"] is None
    assert r["metrics"]["sales"]["qoq_pct"] == 0.0


def test_flag_other_income_over_25pct_pbt():
    r = results.analyse("X", loader=synth(oi=6.0, pbt=20.0))
    assert any("other income" in f.lower() for f in r["flags"])
    r = results.analyse("X", loader=synth(oi=4.0, pbt=20.0))
    assert not any("other income" in f.lower() for f in r["flags"])


def test_flag_tax_rate_outside_band():
    assert any("tax rate" in f.lower() for f in results.analyse("X", loader=synth(pbt=20.0, tax=2.0))["flags"])
    assert any("tax rate" in f.lower() for f in results.analyse("X", loader=synth(pbt=20.0, tax=9.0))["flags"])
    assert not any("tax rate" in f.lower() for f in results.analyse("X", loader=synth(pbt=20.0, tax=5.0))["flags"])


def test_flag_margin_gap_and_finance_cost():
    qs = [q(p) for p in PERIODS[:4]] + [q(p, pat=13.5 * 1.5, pbt=27.0, tax=6.75) for p in PERIODS[4:]]
    r = results.analyse("X", loader=lambda s: {"quarters": qs, "is_financial": False, "file_date": "x"})
    assert any("profit growth" in f.lower() for f in r["flags"])
    qs = [q(p) for p in PERIODS[:7]] + [q(PERIODS[7], intr=2.0)]
    r = results.analyse("X", loader=lambda s: {"quarters": qs, "is_financial": False, "file_date": "x"})
    assert any("finance cost" in f.lower() for f in r["flags"])


def test_latest_quarter_appended(loader):
    new = q("2026-12-31", sales=75000.0, op=19000.0, oi=900.0, dep=1300.0, intr=250.0,
            pbt=19000.0, tax=4800.0, pat=14200.0, eps=39.0)
    r = results.analyse("TCS", latest_quarter=new, loader=loader)
    assert r["period"] == "2026-12-31"
    assert r["metrics"]["sales"]["value"] == 75000.0
    assert r["metrics"]["sales"]["qoq_pct"] == pytest.approx((75000 / 73188 - 1) * 100, abs=0.01)
    assert "appended" in r["data_note"].lower()
    assert len(r["trend_8q"]["sales"]) == 8


def test_latest_quarter_replaces_same_period(loader):
    new = q("2026-09-30", sales=74000.0)
    r = results.analyse("TCS", latest_quarter=new, loader=loader)
    assert r["period"] == "2026-09-30"
    assert r["metrics"]["sales"]["value"] == 74000.0
    assert r["trend_8q"]["sales"][-2] == 72275.0
    assert "replaced" in r["data_note"].lower()


def test_verdict_weak_on_pat_drop():
    r = results.analyse("X", loader=synth(pat=10.0, pbt=14.0, tax=3.5))
    assert r["verdict"] == "Weak"


def test_verdict_strong_and_mixed():
    qs = [q(p) for p in PERIODS[:4]] + [q(p, sales=115.0, op=23.0, pbt=20.7, tax=5.2, pat=15.5) for p in PERIODS[4:]]
    r = results.analyse("X", loader=lambda s: {"quarters": qs, "is_financial": False, "file_date": "x"})
    assert r["verdict"] == "Strong" and r["flags"] == []
    r = results.analyse("X", loader=synth(sales=110.0, pat=13.0, pbt=17.3, tax=4.3))
    assert r["verdict"] == "Mixed"
    assert results.analyse("X", loader=synth())["verdict"] == "Steady"


def test_audit_modified_passthrough():
    assert results.analyse("X", audit_modified=True, loader=synth())["audit_modified"] is True
    assert results.analyse("X", audit_modified=False, loader=synth())["audit_modified"] is False
    r = results.analyse("X", loader=synth())
    assert r["audit_modified"] is None and "not checked" in r["data_note"]


def test_output_feeds_scoring(loader):
    r = results.analyse("TCS", loader=loader)
    good = {"pass": True, "checks": {}, "confidence": "high"}
    out = scoring.stock_verdict(good, {"band": "Fair", "pe": 30, "fair_pe_level": 20.0, "late_cycle": None},
                                {"trend": "healthy"}, "Calm", [], r, None)
    assert out["verdict"]
    json.dumps(r)
