from datetime import date

from engine import tax


def test_ltcg_example_from_research():
    r = tax.gain_tax(date(2025, 1, 1), date(2026, 6, 1), 175000)
    assert r["type"] == "LTCG"
    assert r["taxable"] == 50000
    assert round(r["tax"]) == 6500


def test_ltcg_exemption_reduced_by_used():
    r = tax.gain_tax(date(2025, 1, 1), date(2026, 6, 1), 175000, ltcg_used_this_fy=125000)
    assert r["taxable"] == 175000
    assert round(r["tax"], 2) == round(175000 * 0.125 * 1.04, 2)


def test_stcg_20pct_no_exemption():
    r = tax.gain_tax(date(2026, 3, 1), date(2026, 6, 1), 100000)
    assert r["type"] == "STCG"
    assert r["taxable"] == 100000
    assert round(r["tax"], 2) == 20800.0


def test_loss_is_zero_tax():
    assert tax.gain_tax(date(2026, 3, 1), date(2026, 6, 1), -500)["tax"] == 0


def test_days_to_ltcg():
    assert tax.gain_tax(date(2026, 1, 1), date(2026, 1, 1), 1)["days_to_ltcg"] == 366
    # held exactly 365 days: still short term, LTCG tomorrow
    r = tax.gain_tax(date(2025, 6, 1), date(2026, 6, 1), 1)
    assert r["type"] == "STCG" and r["days_to_ltcg"] == 1
    r = tax.gain_tax(date(2025, 6, 1), date(2026, 6, 2), 1)
    assert r["type"] == "LTCG" and r["days_to_ltcg"] == 0


def test_fy_boundary():
    assert tax.fy_of(date(2027, 3, 31)) == "2026-27"
    assert tax.fy_of(date(2027, 4, 1)) == "2027-28"
    assert tax.fy_of(date(2099, 12, 31)) == "2099-00"
