import shutil
from datetime import date
from pathlib import Path

import pytest

from engine import symbols

_REAL_DOWNLOAD = symbols._download
FIX = Path(__file__).parent / "fixtures" / "kite_instruments.csv"


@pytest.fixture(autouse=True)
def equity_list(data_dir, monkeypatch):
    cache = data_dir / "cache"
    cache.mkdir(parents=True)
    shutil.copy(FIX, cache / f"kite_instruments_{date.today().isoformat()}.csv")

    def no_net(*a, **k):
        raise AssertionError("network used in unit test")
    monkeypatch.setattr(symbols, "_download", no_net)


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
    r = symbols.resolve("AGNI-SM")
    assert r["status"] == "ok" and r["sme"] is True and r["series"] == "SM"
    assert symbols.resolve("TCS")["sme"] is False


def test_empty_query_not_found():
    assert symbols.resolve("  ")["status"] == "not_found"


def test_no_cache_and_download_fails_raises(data_dir, monkeypatch):
    for f in (data_dir / "cache").glob("kite_instruments_*.csv"):
        f.unlink()

    def down(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(symbols, "_download", down)
    with pytest.raises(RuntimeError):
        symbols.resolve("TCS")


def test_kite_sme_suffix_flagged():
    for sym, series in (("AGNI-SM", "SM"), ("AIRPRO-ST", "ST")):
        r = symbols.resolve(sym)
        assert r["status"] == "ok" and r["sme"] is True and r["series"] == series
        assert r["yf_ticker"] == sym.rsplit("-", 1)[0] + ".NS"
    r = symbols.resolve("TCS")
    assert r["sme"] is False and r["yf_ticker"] == "TCS.NS"


def test_indices_not_matched_as_stocks():
    index_names = {"NIFTY 50", "NIFTY MIDCAP 100"}
    for q in ("NIFTY 50", "NIFTY MIDCAP 100", "Nifty"):
        r = symbols.resolve(q)
        assert r["symbol"] not in index_names
        assert all(c["symbol"] not in index_names for c in r["candidates"])
    assert symbols.resolve("NIFTY MIDCAP 100")["status"] == "not_found"


def test_fallback_to_cached_list_with_warning(data_dir, monkeypatch):
    cache = data_dir / "cache"
    (cache / f"kite_instruments_{date.today().isoformat()}.csv").rename(
        cache / "kite_instruments_2026-02-03.csv")

    def down(*a, **k):
        raise RuntimeError("blocked")
    monkeypatch.setattr(symbols, "_download", down)
    r = symbols.resolve("TCS")
    assert r["status"] == "ok"
    assert any("symbol list from 2026-02-03" in w for w in r["warnings"])


def test_download_uses_plain_httpx_get(monkeypatch):
    seen = {}

    class Resp:
        text = "x"
        def raise_for_status(self): pass

    def fake_get(url, **k):
        seen["url"] = url
        return Resp()
    monkeypatch.setattr(symbols.httpx, "get", fake_get)
    assert _REAL_DOWNLOAD() == "x"
    assert seen["url"] == "https://api.kite.trade/instruments/NSE"
