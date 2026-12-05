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


def test_falls_back_to_cached_list_with_warning(data_dir, monkeypatch):
    from engine.nse_client import NSEUnavailable
    cache = data_dir / "cache"
    today = cache / f"equity_list_{date.today().isoformat()}.csv"
    old = cache / "equity_list_2026-01-02.csv"
    today.rename(old)

    def down(*a, **k):
        raise NSEUnavailable("blocked")
    monkeypatch.setattr(symbols, "_download_lists", down)
    r = symbols.resolve("TCS")
    assert r["status"] == "ok" and r["symbol"] == "TCS"
    assert any("2026-01-02" in w for w in r["warnings"])
    assert old.exists()


def test_no_cache_and_download_fails_raises(data_dir, monkeypatch):
    for f in (data_dir / "cache").glob("equity_list_*.csv"):
        f.unlink()

    def down(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(symbols, "_download_lists", down)
    with pytest.raises(RuntimeError):
        symbols.resolve("TCS")


def test_fetch_text_uses_nse_client(monkeypatch):
    seen = {}

    class Fake:
        def download(self, url, dest):
            seen["url"] = url
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text("SYMBOL\nX\n")
            return dest
    monkeypatch.setattr(symbols, "NSEClient", Fake)
    assert symbols._fetch_text("https://nsearchives.nseindia.com/a.csv") == "SYMBOL\nX\n"
    assert seen["url"].endswith("a.csv")
