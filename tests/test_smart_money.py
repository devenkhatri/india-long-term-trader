import json
from datetime import date

import pytest

from engine import smart_money as sm

TODAY = date(2026, 12, 5)


def t(d, who, cat, action, val, **kw):
    return {"date": d, "person_or_entity": who, "category": cat, "action": action, "qty": 1000,
            "value_cr": val, "pct_of_company": 0.1, "source": "media", "url": "http://x", **kw}


def sig(items, cap=10000.0, sh=None, symbol="ABC"):
    return sm.stock_signals(symbol, {"items": items, "shareholding": sh or []}, cap, as_of=TODAY)


def test_esop_and_interse_excluded():
    items = [t("2026-11-20", "A", "promoter", "esop", 50), t("2026-11-20", "B", "promoter", "gift", 50),
             t("2026-11-20", "C", "promoter_group", "inter_se", 50)]
    out = sig(items)
    assert out["windows"]["30"]["net_value_cr"] == 0 and out["traction"] == "Neutral"
    assert out["top_trades"] == []


def test_cluster_three_insiders_30_days():
    items = [t("2026-11-10", "A", "director", "buy", 1), t("2026-11-15", "B", "kmp", "buy", 1),
             t("2026-11-25", "C", "promoter", "buy", 1)]
    assert sig(items)["cluster_buying"] is True


def test_two_insiders_not_cluster():
    items = [t("2026-11-10", "A", "director", "buy", 1), t("2026-11-15", "B", "kmp", "buy", 1),
             t("2026-11-16", "B", "kmp", "buy", 1)]
    assert sig(items)["cluster_buying"] is False


def test_cluster_requires_30_day_span():
    items = [t("2026-09-01", "A", "director", "buy", 1), t("2026-10-15", "B", "kmp", "buy", 1),
             t("2026-11-25", "C", "promoter", "buy", 1)]
    assert sig(items)["cluster_buying"] is False


def test_promoter_sell_with_pledge_rise():
    items = [t("2026-11-10", "P", "promoter", "sell", 30)]
    sh = [{"quarter": "Jun 2026", "pledge_pct": 5.0}, {"quarter": "Sep 2026", "pledge_pct": 9.0}]
    assert sig(items, sh=sh)["promoter_selling_with_pledge_rise"] is True
    flat = [{"quarter": "Jun 2026", "pledge_pct": 5.0}, {"quarter": "Sep 2026", "pledge_pct": 5.0}]
    assert sig(items, sh=flat)["promoter_selling_with_pledge_rise"] is False


def test_promoter_sell_with_pledge_action_item():
    items = [t("2026-11-10", "P", "promoter", "sell", 30), t("2026-11-12", "P", "promoter", "pledge", 40)]
    assert sig(items)["promoter_selling_with_pledge_rise"] is True


def test_weights_promoter_over_individual():
    p = sig([t("2026-11-10", "P", "promoter", "buy", 10)])
    i = sig([t("2026-11-10", "Vijay Kedia", "individual", "buy", 10)])
    assert p["windows"]["90"]["score_pct"] > i["windows"]["90"]["score_pct"] > 0
    assert p["windows"]["90"]["score_pct"] == pytest.approx(3 * 10 / 10000 * 100)
    assert i["windows"]["90"]["score_pct"] == pytest.approx(1 * 10 / 10000 * 100)


def test_traction_labels():
    assert sig([t("2026-11-10", "P", "promoter", "buy", 10)])["traction"] == "Rising"  # 0.3%
    assert sig([t("2026-11-10", "P", "promoter", "sell", 10)])["traction"] == "Fading"
    assert sig([t("2026-11-10", "P", "promoter", "buy", 0.1)])["traction"] == "Neutral"


def test_alias_match_case_insensitive():
    assert sm.match_investor("VIJAY KEDIA") == "Vijay Kedia"
    assert sm.match_investor("Mr. ashish kacholia") == "Ashish Kacholia"
    assert sm.match_investor("Random Person") is None


def test_sme_stock_illiquid_warning():
    items = [t("2026-11-10", "Vijay Kedia", "individual", "buy", 2)]
    assert sig(items, cap=150.0)["illiquid_warning"] is True
    assert sig(items, cap=150.0, symbol="XYZ-SM")["illiquid_warning"] is True
    assert sig(items, cap=20000.0)["illiquid_warning"] is False


def test_no_deals_note_present():
    out = sig([])
    assert any("no large deals is not the same as no interest" in n.lower() for n in out["notes"])


def test_partial_coverage_flag():
    out = sig([])
    assert out["partial"] is True
    assert out["coverage_note"] == "Partial: from media and data sites, not NSE filings"


def test_market_scan_ranks():
    data = {"UP": {"items": [t("2026-11-10", "P", "promoter", "buy", 20)]},
            "DOWN": {"items": [t("2026-11-10", "P", "promoter", "sell", 20)]},
            "FLAT": {"items": []}}
    caps = {"UP": 10000, "DOWN": 10000, "FLAT": 10000}
    out = sm.market_scan(data, caps, as_of=TODAY)
    assert [r["symbol"] for r in out["rising"]] == ["UP"]
    assert [r["symbol"] for r in out["fading"]] == ["DOWN"]


def test_holding_changes():
    sh = [{"quarter": "Jun 2026", "promoter_pct": 50, "fii_pct": 10, "dii_pct": 5, "public_pct": 35, "pledge_pct": 0},
          {"quarter": "Sep 2026", "promoter_pct": 48.5, "fii_pct": 12, "dii_pct": 5, "public_pct": 34.5, "pledge_pct": 0}]
    ch = sig([], sh=sh)["holding_changes"]
    assert ch["promoter_pct"] == pytest.approx(-1.5) and ch["fii_pct"] == pytest.approx(2)
