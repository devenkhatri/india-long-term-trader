import shutil
from datetime import date
from pathlib import Path

import pytest

from engine import symbols

FIX = Path(__file__).parent / "fixtures" / "nse_equity_list.csv"


@pytest.fixture(autouse=True)
def equity_list(data_dir, monkeypatch):
    cache = data_dir / "cache"
    cache.mkdir(parents=True)
    shutil.copy(FIX, cache / f"equity_list_{date.today().isoformat()}.csv")

    def no_net(*a, **k):
        raise AssertionError("network used in unit test")
    monkeypatch.setattr(symbols, "_download_lists", no_net)


def test_resolve_exact_symbol():
    r = symbols.resolve("TCS")
    assert r["status"] == "ok" and r["symbol"] == "TCS"


def test_resolve_lowercase_symbol():
    assert symbols.resolve("infy")["symbol"] == "INFY"


def test_resolve_company_name():
    r = symbols.resolve("Tata Consultancy")
    assert r["status"] == "ok" and r["symbol"] == "TCS"


def test_resolve_ambiguous():
    r = symbols.resolve("HDFC")
    assert r["status"] == "ambiguous" and r["symbol"] is None
    assert len(r["candidates"]) >= 2


def test_resolve_tata_is_ambiguous():
    r = symbols.resolve("Tata")
    assert r["status"] == "ambiguous" and len(r["candidates"]) >= 2


def test_resolve_typo_returns_candidates():
    r = symbols.resolve("Infosis")
    assert r["status"] in ("ambiguous", "ok")
    if r["status"] == "ok":
        assert r["symbol"] == "INFY"
    else:
        assert any(c["symbol"] == "INFY" for c in r["candidates"])


def test_resolve_unknown():
    r = symbols.resolve("XYZQQ")
    assert r["status"] == "not_found" and r["symbol"] is None
    assert r["candidates"] == []


def test_sme_flagged():
    r = symbols.resolve("SMEDEMO")
    assert r["status"] == "ok" and r["sme"] is True and r["series"] == "SM"
    assert symbols.resolve("TCS")["sme"] is False


def test_empty_query_not_found():
    assert symbols.resolve("  ")["status"] == "not_found"
