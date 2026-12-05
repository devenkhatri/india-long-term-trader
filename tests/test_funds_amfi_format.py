"""AMFI changed NAVAll.txt: Plan and Option became separate columns, moving NAV and date two places right.

Fixture amfi_navall_new.txt is copied from the real file (4 Dec 2026). The old layout is covered by
test_funds.py using amfi_navall.txt.
"""
from pathlib import Path

import pytest

from engine import funds

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def new_text():
    return (FIX / "amfi_navall_new.txt").read_text()


def test_new_format_row_fields(new_text):
    rows = {r["code"]: r for r in funds._parse_navall(new_text)}
    r = rows["120716"]
    assert r["name"] == "UTI Nifty 50 Index Fund - Direct Plan - Growth"
    assert r["plan"] == "direct"
    assert r["option"] == "growth"
    assert r["nav"] == pytest.approx(181.0474)
    assert r["date"] == "2026-12-04"
    assert r["category"].startswith("Open Ended Schemes(Equity Scheme")


def test_new_format_idcw_and_regular(new_text):
    rows = {r["code"]: r for r in funds._parse_navall(new_text)}
    assert rows["120717"]["option"] == "idcw"
    assert rows["100822"]["plan"] == "regular"


def test_search_finds_direct_growth_first(new_text, monkeypatch):
    monkeypatch.setattr(funds, "_fetch_navall", lambda: new_text)
    hits = funds.search("UTI Nifty 50 Index Fund Direct")
    assert hits[0]["code"] == "120716"
    assert all(h["plan"] == "direct" for h in hits)


def test_search_liquid_fund_direct(new_text, monkeypatch):
    monkeypatch.setattr(funds, "_fetch_navall", lambda: new_text)
    assert funds.search("HDFC Liquid Fund direct")[0]["code"] == "119091"


def test_closed_scheme_with_old_nav_date_not_returned(new_text, monkeypatch):
    # The ICICI Prudential Short Term Fund rows are closed schemes last priced in 2019/2020.
    monkeypatch.setattr(funds, "_fetch_navall", lambda: new_text)
    assert funds.search("ICICI Prudential Short Term Fund") == []


def test_income_distribution_wording_is_idcw():
    assert funds._option("Groww Nifty 50 Index Fund - Direct Plan - Income Distribution cum capital withdrawal") == "idcw"
    assert funds._option("X Fund - Direct Plan - Growth") == "growth"


def test_query_words_match_word_starts_not_inside_words(monkeypatch):
    text = (
        "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
        "Open Ended Schemes(Index Funds)\n\nA Mutual Fund\n\n"
        "1;I1;-;Groww Nifty 50 Index Fund;Direct Plan;Income Distribution cum capital withdrawal;10.0;04-Dec-2026\n"
        "2;I2;-;UTI Nifty 50 Index Fund;Direct Plan;Growth;181.0;04-Dec-2026\n"
    )
    monkeypatch.setattr(funds, "_fetch_navall", lambda: text)
    assert [h["code"] for h in funds.search("uti nifty 50 index direct")] == ["2"]
