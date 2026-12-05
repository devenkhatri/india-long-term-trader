import pytest

from engine import fundamentals as fd

YEARS = [str(2015 + i) for i in range(10)]


def make(**over):
    """TCS-like: high ROCE for 10 years, no debt, strong cash conversion, no pledge."""
    f = {
        "years": YEARS,
        "sales": [100.0 + 10 * i for i in range(10)],
        "net_profit": [20.0 + 2 * i for i in range(10)],
        "operating_profit": [26.0 + 2.6 * i for i in range(10)],
        "roce_pct": [58, 55, 52, 50, 48, 47, 51, 56, 59, 60],
        "cfo": [22.0 + 2 * i for i in range(10)],
        "borrowings": [0.0] * 10,
        "equity": [80.0 + 10 * i for i in range(10)],
        "eps": [50.0 + 5 * i for i in range(10)],
        "pe_current": 24.0,
        "pe_history": [24.0] * 10,
        "promoter_pct": 72.0,
        "pledge_pct": 0.0,
        "industry": "IT Services",
        "is_financial": False,
        "market_cap_cr": 1_300_000,
        "as_of": "2026-12-01",
    }
    f.update(over)
    return f


def test_quality_pass_tcs_fixture():
    r = fd.business_quality(make())
    assert r["pass"] is True
    assert r["confidence"] == "high"
    assert set(r["checks"]) == {"roce_consistency", "debt_equity", "cash_conversion", "pledge"}
    assert all(c["pass"] is True for c in r["checks"].values())


def test_roce_7_of_10_rule():
    six = [16] * 6 + [10] * 4
    seven = [16] * 7 + [10] * 3
    assert fd.business_quality(make(roce_pct=six))["checks"]["roce_consistency"]["pass"] is False
    assert fd.business_quality(make(roce_pct=seven))["checks"]["roce_consistency"]["pass"] is True
    assert fd.business_quality(make(roce_pct=six))["pass"] is False


def test_roce_short_history_is_insufficient_not_pass():
    c = fd.business_quality(make(roce_pct=[20, 20, 20]))["checks"]["roce_consistency"]
    assert c["pass"] is None


def test_debt_equity_threshold():
    ok = fd.business_quality(make(borrowings=[0] * 9 + [100.0], equity=[80] * 9 + [100.0]))
    bad = fd.business_quality(make(borrowings=[0] * 9 + [101.0], equity=[80] * 9 + [100.0]))
    assert ok["checks"]["debt_equity"]["pass"] is True
    assert bad["checks"]["debt_equity"]["pass"] is False


def test_cash_conversion_threshold():
    np_ = [100.0] * 10
    low = fd.business_quality(make(net_profit=np_, cfo=[69.0] * 10))["checks"]["cash_conversion"]
    ok = fd.business_quality(make(net_profit=np_, cfo=[70.0] * 10))["checks"]["cash_conversion"]
    assert low["pass"] is False
    assert ok["pass"] is True
    assert ok["value"] == pytest.approx(0.70)


def test_cash_conversion_uses_last_5_years_only():
    np_ = [100.0] * 10
    cfo = [0.0] * 5 + [100.0] * 5
    c = fd.business_quality(make(net_profit=np_, cfo=cfo))["checks"]["cash_conversion"]
    assert c["value"] == pytest.approx(1.0)


def test_pledge_threshold():
    assert fd.business_quality(make(pledge_pct=9.9))["checks"]["pledge"]["pass"] is True
    assert fd.business_quality(make(pledge_pct=10))["checks"]["pledge"]["pass"] is False


def test_missing_data_is_none_not_pass():
    empty = make(roce_pct=[None] * 10, cfo=[None] * 10, borrowings=[None] * 10,
                 equity=[None] * 10, net_profit=[None] * 10, pledge_pct=None)
    r = fd.business_quality(empty)
    assert r["pass"] is None
    assert r["confidence"] == "low"
    assert all(c["pass"] is None for c in r["checks"].values())


def test_missing_core_check_gives_none_and_low():
    r = fd.business_quality(make(cfo=[None] * 10))
    assert r["pass"] is None
    assert r["confidence"] == "low"


def test_missing_pledge_does_not_block_pass():
    r = fd.business_quality(make(pledge_pct=None))
    assert r["pass"] is True
    assert r["confidence"] == "medium"
    assert r["checks"]["pledge"]["pass"] is None
    assert "pledge not verified" in r["checks"]["pledge"]["note"]


def test_failed_pledge_still_blocks():
    assert fd.business_quality(make(pledge_pct=10))["pass"] is False


def test_failure_beats_missing():
    r = fd.business_quality(make(pledge_pct=None, roce_pct=[5] * 10))
    assert r["pass"] is False


def test_bank_skips_roce():
    bank = make(is_financial=True, industry="Private Sector Bank",
                roa_pct=[1.1, 1.2, 1.3, 1.2, 1.4], gnpa_pct=[3.0, 2.8, 2.5, 2.0, 1.8, 1.5])
    r = fd.business_quality(bank)
    assert "not applicable" in r["checks"]["roce_consistency"]["note"]
    assert r["checks"]["roce_consistency"]["pass"] is None
    assert "not applicable" in r["checks"]["debt_equity"]["note"]
    assert r["checks"]["roa"]["pass"] is True
    assert r["checks"]["gnpa_trend"]["pass"] is True
    assert r["pass"] is True
    assert r["confidence"] == "high"


def test_bank_roa_and_gnpa_failures():
    bank = make(is_financial=True, roa_pct=[0.5, 0.6, 0.7, 0.8, 0.9],
                gnpa_pct=[1.0, 1.5, 2.0, 2.5, 3.0])
    r = fd.business_quality(bank)
    assert r["checks"]["roa"]["pass"] is False
    assert r["checks"]["gnpa_trend"]["pass"] is False
    assert r["pass"] is False


def test_bank_without_roa_fields_is_none():
    r = fd.business_quality(make(is_financial=True))
    assert r["checks"]["roa"]["pass"] is None
    assert r["checks"]["gnpa_trend"]["pass"] is None
    assert r["pass"] is None
    assert r["confidence"] == "low"


def test_bank_missing_gnpa_passes_on_roa_medium_confidence():
    r = fd.business_quality(make(is_financial=True, roa_pct=[1.1, 1.2, 1.3, 1.2, 1.4]))
    assert r["pass"] is True
    assert r["confidence"] == "medium"
    assert "bad-loan trend not verified" in r["checks"]["gnpa_trend"]["note"]


def test_bank_failed_gnpa_blocks():
    r = fd.business_quality(make(is_financial=True, roa_pct=[1.1] * 5,
                                 gnpa_pct=[1.0, 1.5, 2.0, 2.5, 3.0]))
    assert r["pass"] is False


@pytest.mark.parametrize("ratio,band", [(0.7, "Cheap"), (1.0, "Fair"),
                                         (1.3, "Expensive"), (1.6, "Very expensive")])
def test_valuation_bands(ratio, band):
    r = fd.valuation(make(pe_current=24.0 * ratio))
    assert r["band"] == band
    assert r["ratio"] == pytest.approx(ratio)
    assert r["pe_median_10y"] == 24.0


def test_valuation_fair_price_and_peg():
    r = fd.valuation(make(pe_current=24.0))
    assert r["fair_pe_level"] == pytest.approx(24.0 * 1.2)
    assert r["fair_price"] == pytest.approx(24.0 * 1.2 * 95.0)
    assert r["peg"] is not None and r["peg"] > 0


def test_pe_median_ignores_none_and_nonpositive_and_uses_last_10():
    hist = [500.0, None, -5.0, 0.0] + [20.0] * 10
    r = fd.valuation(make(pe_history=hist, pe_current=20.0))
    assert r["pe_median_10y"] == 20.0


@pytest.mark.parametrize("pe", [-5.0, 0.0, None])
def test_negative_pe_insufficient(pe):
    r = fd.valuation(make(pe_current=pe))
    assert r["band"] == "Insufficient data"


def test_short_pe_history_insufficient():
    assert fd.valuation(make(pe_history=[20.0]))["band"] == "Insufficient data"


def test_is_cyclical():
    assert fd.is_cyclical("Cement") is True
    assert fd.is_cyclical("IT Services") is False
    assert fd.is_cyclical(None) is False


def cyc(**over):
    base = dict(
        industry="Metals & Mining",
        sales=[100.0] * 10,
        operating_profit=[20.0] * 10,
        pe_current=5.0,
        pe_history=[12.0] * 10,
        price=100.0,
        book_value_per_share=50.0,
        pb_history=[1.0, 1.5, 2.0, 2.5, 3.0, 1.0, 1.5, 2.0, 2.5, 3.0],
    )
    base.update(over)
    return make(**base)


def test_cyclical_uses_cycle_band():
    r = fd.valuation(cyc())
    assert r["band"] == "Cycle-based"
    assert r["margin_vs_10y_avg_pct"] == pytest.approx(100.0)
    assert r["late_cycle"] is False
    assert r["pb_vs_10y_range_pct"] == pytest.approx(50.0)


def test_cyclical_low_pe_peak_margin_flags_late_cycle():
    op = [20.0] * 9 + [32.0]  # latest 32% vs avg 21.2%
    r = fd.valuation(cyc(operating_profit=op))
    assert r["band"] == "Cycle-based"
    assert r["late_cycle"] is True
    assert r["margin_vs_10y_avg_pct"] > 120


def test_cyclical_missing_data_gives_none_fields():
    r = fd.valuation(cyc(operating_profit=[None] * 10, pb_history=[], book_value_per_share=None))
    assert r["band"] == "Cycle-based"
    assert r["late_cycle"] is None
    assert r["pb_vs_10y_range_pct"] is None


def test_bank_skips_cash_conversion():
    bank = make(is_financial=True, cfo=[-50.0, 200.0, -300.0, 10.0, -80.0] * 2,
                roa_pct=[1.1, 1.2, 1.3, 1.2, 1.4], gnpa_pct=[3.0, 2.8, 2.5, 2.0, 1.8, 1.5])
    r = fd.business_quality(bank)
    assert "not applicable" in r["checks"]["cash_conversion"]["note"]
    assert r["checks"]["cash_conversion"]["pass"] is None
    assert r["pass"] is True
    assert r["confidence"] == "high"


def test_tcs_screener_export_passes_medium():
    from pathlib import Path
    from engine import screener_import
    path = Path(__file__).parent / "fixtures" / "screener" / "TCS.xlsx"
    f = screener_import.parse(path, "TCS", industry_lookup=lambda sym: ("IT Services", False))
    r = fd.business_quality(f)
    assert r["pass"] is True
    assert r["confidence"] == "medium"
