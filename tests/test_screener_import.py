import os
import shutil
import time
from pathlib import Path

import pytest

from engine import fundamentals, screener_import as si

FIX = Path(__file__).parent / "fixtures" / "screener"


def _fake_resolver(query):
    q = query.upper()
    table = {"HDFC BANK LTD": "HDFCBANK", "HDFC BANK": "HDFCBANK",
             "TATA CONSULTANCY SERVICES LTD": "TCS", "TCS": "TCS"}
    sym = table.get(q)
    if sym:
        return {"status": "ok", "symbol": sym, "yf_ticker": sym + ".NS"}
    return {"status": "not_found", "symbol": None, "yf_ticker": None}


def _lookup(symbol):
    return ("Banks - Private", True) if symbol == "HDFCBANK" else ("IT Services", False)


@pytest.fixture
def sdir(tmp_path):
    d = tmp_path / "screener"
    d.mkdir()
    shutil.copy(FIX / "TCS.xlsx", d / "TCS.xlsx")
    shutil.copy(FIX / "HDFC Bank.xlsx", d / "HDFC Bank.xlsx")
    return d


def _load(sym, sdir):
    return si.load(sym, directory=sdir, resolver=_fake_resolver, industry_lookup=_lookup)


def test_load_nonfin_contract_keys(sdir):
    d = _load("TCS", sdir)
    for k in ["years", "sales", "net_profit", "operating_profit", "roce_pct", "cfo",
              "borrowings", "equity", "eps", "pe_current", "pe_history", "promoter_pct",
              "pledge_pct", "industry", "is_financial", "market_cap_cr", "as_of",
              "quarters", "file_date", "price", "warnings"]:
        assert k in d, k
    assert len(d["years"]) == 10 and d["years"][-1] == "2026-03-31"
    for k in ["sales", "net_profit", "operating_profit", "roce_pct", "cfo", "borrowings", "equity", "eps"]:
        assert len(d[k]) == 10
    assert d["is_financial"] is False and d["industry"] == "IT Services"
    assert d["market_cap_cr"] == 921165.08
    assert d["promoter_pct"] is None and d["pledge_pct"] is None
    assert len(d["pe_history"]) == 10


def test_load_bank_is_financial(sdir):
    d = _load("HDFCBANK", sdir)
    assert d["is_financial"] is True
    assert len(d["roa_pct"]) == 10 and d["roa_pct"][-1] is not None
    assert d["gnpa_pct"] is None


def test_quarters_ten_rows(sdir):
    d = _load("TCS", sdir)
    q = d["quarters"]
    assert len(q) == 10
    assert q[0]["period"] == "2024-06-30" and q[-1]["period"] == "2026-09-30"
    assert q[-1]["sales"] == 73188.0 and q[-1]["operating_profit"] == 18815.0
    for k in ["expenses", "other_income", "depreciation", "interest", "pbt", "tax", "net_profit", "eps"]:
        assert k in q[-1]
    assert q[-1]["eps"] == pytest.approx(q[-1]["net_profit"] / 361.81)


def test_missing_file_status(tmp_path):
    s = si.status("NOPE", directory=tmp_path, resolver=_fake_resolver)
    assert s["exists"] is False and s["path"] is None and s["file_date"] is None
    with pytest.raises(FileNotFoundError):
        si.load("NOPE", directory=tmp_path, resolver=_fake_resolver, industry_lookup=_lookup)


def test_stale_after_30_days(sdir):
    p = sdir / "TCS.xlsx"
    assert si.status("TCS", directory=sdir, resolver=_fake_resolver)["stale"] is False
    old = time.time() - 31 * 86400
    os.utime(p, (old, old))
    s = si.status("TCS", directory=sdir, resolver=_fake_resolver)
    assert s["exists"] is True and s["stale"] is True


def test_find_file_by_company_name(sdir):
    p = si.find_file("HDFCBANK", directory=sdir, resolver=_fake_resolver)
    assert p is not None and p.name == "HDFC Bank.xlsx"
    assert si.find_file("INFY", directory=sdir, resolver=_fake_resolver) is None


def test_roce_matches_formula(sdir):
    # TCS FY2026 by hand: (PBT 65487 + Interest 1227) / (362 + 106878 + 11283) * 100
    d = _load("TCS", sdir)
    assert d["roce_pct"][-1] == pytest.approx((65487 + 1227) / (362 + 106878 + 11283) * 100)
    assert d["equity"][-1] == 362 + 106878
    # operating profit = sales - sum of expense rows present
    assert d["operating_profit"][-1] == pytest.approx(267021 - (43 + 4356 + 154994 + 24434 + 10796))
    assert d["eps"][-1] == pytest.approx(49210 / 361.81)
    assert d["pe_history"][-1] == pytest.approx(2358.9 / d["eps"][-1])
    assert d["pe_current"] == pytest.approx(2546.0 / d["eps"][-1])
    assert d["cfo"][-1] == 52094.0


def test_fundamentals_feed_business_quality(sdir):
    d = _load("TCS", sdir)
    q = fundamentals.business_quality(d)
    fundamentals.valuation(d)
    # promoter/pledge are filled elsewhere, so pledge is "insufficient data"; no check may fail
    assert all(c["pass"] is not False for c in q["checks"].values())
    assert q["checks"]["roce_consistency"]["pass"] is True
    assert q["checks"]["cash_conversion"]["pass"] is True
    b = _load("HDFCBANK", sdir)
    fundamentals.business_quality(b)


def test_missing_row_warns_not_raises(sdir, tmp_path):
    import openpyxl
    wb = openpyxl.load_workbook(sdir / "TCS.xlsx")
    ws = wb["Data Sheet"]
    for r in range(1, ws.max_row + 1):
        if ws.cell(r, 1).value == "Cash from Operating Activity":
            ws.cell(r, 1).value = "x"
    wb.save(sdir / "TCS.xlsx")
    d = _load("TCS", sdir)
    assert d["cfo"] == [None] * 10
    assert any("Cash from Operating Activity" in w for w in d["warnings"])
