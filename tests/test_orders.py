import json
from datetime import datetime, timedelta, timezone

import pytest

from engine import orders, store

LINES = [
    {"side": "BUY", "symbol": "RELIANCE", "qty": 10, "price": 100.0},
    {"side": "SELL", "symbol": "INFY", "qty": 5, "price": 200.0},
]


def test_limit_price_band_buy_and_sell():
    p = orders.propose(LINES, "kite")
    buy, sell = p["lines"]
    assert buy["limit_price"] == 100.5
    assert sell["limit_price"] == 199.0
    assert buy["order_type"] == "LIMIT" and buy["product"] == "CNC"
    assert p["total"] == pytest.approx(10 * 100.5 + 5 * 199.0)
    assert p["mode"] == "paper"
    assert p["needs_second_confirm"] is False


def test_limit_price_stays_inside_band_after_tick_rounding():
    p = orders.propose([{"side": "BUY", "symbol": "X", "qty": 1, "price": 123.47}], None)
    assert p["lines"][0]["limit_price"] <= 123.47 * 1.005 + 1e-9
    p = orders.propose([{"side": "SELL", "symbol": "X", "qty": 1, "price": 123.47}], None)
    assert p["lines"][0]["limit_price"] >= 123.47 * 0.995 - 1e-9


def test_proposal_id_changes_when_qty_changes():
    a = orders.propose(LINES, "kite")["proposal_id"]
    same = orders.propose([dict(x) for x in LINES], "kite")["proposal_id"]
    changed = [dict(LINES[0], qty=11), LINES[1]]
    assert a == same
    assert orders.propose(changed, "kite")["proposal_id"] != a


def test_market_requires_allow_market():
    with pytest.raises(ValueError):
        orders.propose([dict(LINES[0], order_type="MARKET")], None)
    p = orders.propose([dict(LINES[0], order_type="MARKET")], None, allow_market=True)
    assert p["lines"][0]["order_type"] == "MARKET"


def test_bad_lines_rejected():
    for bad in ({"side": "HOLD", "symbol": "X", "qty": 1, "price": 1},
                {"side": "BUY", "symbol": "X", "qty": 0, "price": 1},
                {"side": "BUY", "symbol": "X", "qty": 1.5, "price": 1},
                {"side": "BUY", "symbol": "X", "qty": 1, "price": 0},
                {"side": "BUY", "symbol": "", "qty": 1, "price": 1},
                {"side": "BUY", "symbol": "X", "qty": 1, "price": 1, "product": "MIS"}):
        with pytest.raises(ValueError):
            orders.propose([bad], None)
    with pytest.raises(ValueError):
        orders.propose([], None)


def test_approval_requires_exact_phrase():
    pid = orders.propose(LINES, "kite")["proposal_id"]
    for bad in ("ok", "sure", "yes", "", "no, don't place these", "please yes, place these"):
        with pytest.raises(ValueError):
            orders.approve(pid, bad)
        assert store.read_json("approved.json") is None
    r = orders.approve(pid, "Yes, place these")
    assert r["proposal_id"] == pid
    a = store.read_json("approved.json")
    assert a["proposal_id"] == pid
    assert all(l["consumed"] is False for l in a["lines"])
    exp = datetime.fromisoformat(a["expires_at"])
    assert timedelta(minutes=14) < exp - datetime.now(timezone.utc) <= timedelta(minutes=15)


def test_approve_unknown_proposal():
    with pytest.raises(ValueError):
        orders.approve("deadbeef", "yes, place these")


def test_second_confirm_above_2_lakh():
    big = [{"side": "BUY", "symbol": "X", "qty": 1000, "price": 250.0}]
    p = orders.propose(big, None)
    assert p["total"] > 200000 and p["needs_second_confirm"] is True
    with pytest.raises(ValueError):
        orders.approve(p["proposal_id"], "yes, place these")
    with pytest.raises(ValueError):
        orders.approve(p["proposal_id"], "yes, place these", "ok")
    assert store.read_json("approved.json") is None
    orders.approve(p["proposal_id"], "yes, place these", "yes, confirm")
    assert store.read_json("approved.json")["proposal_id"] == p["proposal_id"]


def test_stale_on_1pct_move():
    p = orders.propose(LINES, "kite")
    orders.approve(p["proposal_id"], "yes, place these")
    ok = orders.check_fresh(p["proposal_id"], {"RELIANCE": 100.9, "INFY": 199.0})
    assert ok["stale"] is False
    bad = orders.check_fresh(p["proposal_id"], {"RELIANCE": 102.0, "INFY": 200.0})
    assert bad["stale"] is True
    a = store.read_json("approved.json")  # approval revoked: expired and all lines consumed
    assert a["revoked"] is True and all(l["consumed"] for l in a["lines"])
    assert datetime.fromisoformat(a["expires_at"]) <= datetime.now(timezone.utc)


def test_stale_when_price_missing():
    p = orders.propose(LINES, "kite")
    orders.approve(p["proposal_id"], "yes, place these")
    assert orders.check_fresh(p["proposal_id"], {"RELIANCE": 100.0})["stale"] is True


def test_paper_fill_logged_with_paper_tag():
    p = orders.propose(LINES, "kite")
    with pytest.raises(ValueError):  # not approved yet
        orders.paper_fill(p["proposal_id"])
    orders.approve(p["proposal_id"], "yes, place these")
    fills = orders.paper_fill(p["proposal_id"])
    assert [f["price"] for f in fills] == [100.5, 199.0]
    assert all(f["paper"] is True for f in fills)
    logged = [e for e in store.read_jsonl("orders.jsonl") if e["event"] == "paper_fill"]
    assert len(logged) == 2 and all(e["paper"] is True for e in logged)
    with pytest.raises(ValueError):  # cannot fill twice
        orders.paper_fill(p["proposal_id"])


def test_paper_fill_refused_in_live_mode():
    orders.set_mode("live", "yes, switch to live")
    p = orders.propose(LINES, None)
    orders.approve(p["proposal_id"], "yes, place these")
    with pytest.raises(ValueError):
        orders.paper_fill(p["proposal_id"])


def test_record_marks_line_consumed_and_logs():
    p = orders.propose(LINES, "kite")
    orders.approve(p["proposal_id"], "yes, place these")
    orders.record(p["proposal_id"], 0, {"order_id": "123"})
    a = store.read_json("approved.json")
    assert [l["consumed"] for l in a["lines"]] == [True, False]
    ev = [e for e in store.read_jsonl("orders.jsonl") if e["event"] == "broker_response"]
    assert ev[0]["broker_response"] == {"order_id": "123"} and ev[0]["paper"] is False
    orders.record(p["proposal_id"], 0, {"order_id": "again"})  # tolerates already consumed
    with pytest.raises(ValueError):
        orders.record(p["proposal_id"], 9, {})
    with pytest.raises(ValueError):
        orders.record("other", 1, {})


def test_set_live_requires_explicit_text():
    assert store.settings()["order_mode"] == "paper"
    for bad in ("yes", "ok", "live", "", "yes, place these"):
        with pytest.raises(ValueError):
            orders.set_mode("live", bad)
        assert store.settings()["order_mode"] == "paper"
    orders.set_mode("live", "Yes, switch to live")
    assert store.settings()["order_mode"] == "live"
    orders.set_mode("paper", "")
    assert store.settings()["order_mode"] == "paper"
    with pytest.raises(ValueError):
        orders.set_mode("turbo", "x")


def test_set_mode_preserves_other_settings():
    store.write_json("settings.json", {"brief_time": "09:00"})
    orders.set_mode("live", "yes, switch to live")
    s = store.read_json("settings.json")
    assert s["brief_time"] == "09:00" and s["order_mode"] == "live"
