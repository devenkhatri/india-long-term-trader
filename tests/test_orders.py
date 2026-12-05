import json
from datetime import datetime, timedelta, timezone

import pytest

from engine import orders, store
from engine.hooks.capture_prompt import write_last_prompt


def say(text, session="s1", ts=None):
    """Simulate the UserPromptSubmit hook recording what the owner just typed."""
    return write_last_prompt(store.data_dir(), text, session, ts)


def approve_as_owner(pid, text="yes, place these", session="s1"):
    say(text, session)
    return orders.approve(pid)


def go_live():
    say("yes, switch to live")
    orders.set_mode("live")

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
    assert a != same  # C1: the same lines proposed again get a NEW id (nonce)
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
        say(bad)
        with pytest.raises(ValueError):
            orders.approve(pid)
        assert store.read_json("approved.json") is None
    r = approve_as_owner(pid, "Yes, place these")
    assert r["proposal_id"] == pid and r["mode"] == "paper" and r["session_id"] == "s1"
    a = store.read_json("approved.json")
    assert a["proposal_id"] == pid
    assert all(l["consumed"] is False for l in a["lines"])
    exp = datetime.fromisoformat(a["expires_at"])
    assert timedelta(minutes=14) < exp - datetime.now(timezone.utc) <= timedelta(minutes=15)


def test_approve_unknown_proposal():
    say("yes, place these")
    with pytest.raises(ValueError):
        orders.approve("deadbeef")


def test_i2_trailing_conditions_rejected():
    for bad in ("Yes place these but change TCS to 3", "yes, place these. Actually no, cancel",
                "yes place it, and also buy 10 INFY", "yes, place these\nand sell INFY", "yes, place these!!"):
        pid = orders.propose(LINES, "kite")["proposal_id"]
        say(bad)
        with pytest.raises(ValueError):
            orders.approve(pid)
    for good in ("yes, place these", "Yes place it.", "  YES, PLACE THIS!  ", "yes, place these\n"):
        pid = orders.propose(LINES, "kite")["proposal_id"]
        say(good)
        orders.approve(pid)
    assert not orders.SECOND_CONFIRM_RE.match("yes, confirm and also buy more")
    assert not orders.LIVE_RE.match("yes, switch to live and buy everything")
    assert orders.SECOND_CONFIRM_RE.match("Yes, confirm.") and orders.LIVE_RE.match("yes switch to live")


def test_second_confirm_above_2_lakh():
    big = [{"side": "BUY", "symbol": "X", "qty": 1000, "price": 250.0}]
    p = orders.propose(big, None)
    assert p["total"] > 200000 and p["needs_second_confirm"] is True
    say("yes, place these")
    with pytest.raises(ValueError, match="second confirmation"):
        orders.approve(p["proposal_id"])
    assert store.read_json("approved.json") is None
    say("ok")
    with pytest.raises(ValueError):
        orders.approve(p["proposal_id"])
    say("yes, place these")  # a phrase only restarts step one, it never satisfies step two
    with pytest.raises(ValueError, match="second confirmation"):
        orders.approve(p["proposal_id"])
    assert store.read_json("approved.json") is None
    say("yes, confirm")
    orders.approve(p["proposal_id"])
    assert store.read_json("approved.json")["proposal_id"] == p["proposal_id"]


def test_i1_approve_requires_owner_prompt_file():
    pid = orders.propose(LINES, "kite")["proposal_id"]
    with pytest.raises(ValueError, match="no owner message"):
        orders.approve(pid)  # nothing typed by the owner on record
    assert store.read_json("approved.json") is None
    with pytest.raises(TypeError):  # Claude cannot pass its own text any more
        orders.approve(pid, "yes, " + "place these")
    with pytest.raises(TypeError):
        orders.set_mode("live", "yes, switch to live", "x")
    assert store.settings()["order_mode"] == "paper"


def test_i1_stale_owner_prompt_rejected():
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    say("yes, place these", ts=old)  # typed before the proposal existed
    pid = orders.propose(LINES, "kite")["proposal_id"]
    with pytest.raises(ValueError, match="too old"):
        orders.approve(pid)
    say("yes, switch to live", ts=old)
    with pytest.raises(ValueError, match="too old"):
        orders.set_mode("live")
    assert store.settings()["order_mode"] == "paper"


def test_i1_owner_prompt_cannot_be_reused():
    pid = orders.propose(LINES, "kite")["proposal_id"]
    pid2 = orders.propose(LINES, "kite")["proposal_id"]
    say("yes, place these")
    orders.approve(pid)
    with pytest.raises(ValueError, match="already used"):
        orders.approve(pid2)  # same owner message cannot approve a second proposal
    say("yes, switch to live")
    orders.set_mode("live")
    with pytest.raises(ValueError, match="already used"):
        orders.set_mode("live")


def test_i1_injectable_reader():
    pid = orders.propose(LINES, "kite")["proposal_id"]
    later = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
    r = lambda: {"id": "t1", "text": "yes, place these", "ts": later, "session_id": "sx"}
    assert orders.approve(pid, reader=r)["session_id"] == "sx"


def test_stale_on_1pct_move():
    p = orders.propose(LINES, "kite")
    approve_as_owner(p["proposal_id"])
    ok = orders.check_fresh(p["proposal_id"], {"RELIANCE": 100.9, "INFY": 199.0})
    assert ok["stale"] is False
    bad = orders.check_fresh(p["proposal_id"], {"RELIANCE": 102.0, "INFY": 200.0})
    assert bad["stale"] is True
    a = store.read_json("approved.json")  # approval revoked: expired and all lines consumed
    assert a["revoked"] is True and all(l["consumed"] for l in a["lines"])
    assert datetime.fromisoformat(a["expires_at"]) <= datetime.now(timezone.utc)


def test_stale_when_price_missing():
    p = orders.propose(LINES, "kite")
    approve_as_owner(p["proposal_id"])
    assert orders.check_fresh(p["proposal_id"], {"RELIANCE": 100.0})["stale"] is True


def test_paper_fill_logged_with_paper_tag():
    p = orders.propose(LINES, "kite")
    with pytest.raises(ValueError):  # not approved yet
        orders.paper_fill(p["proposal_id"])
    approve_as_owner(p["proposal_id"])
    fills = orders.paper_fill(p["proposal_id"])
    assert [f["price"] for f in fills] == [100.5, 199.0]
    assert all(f["paper"] is True for f in fills)
    logged = [e for e in store.read_jsonl("orders.jsonl") if e["event"] == "paper_fill"]
    assert len(logged) == 2 and all(e["paper"] is True for e in logged)
    with pytest.raises(ValueError):  # cannot fill twice
        orders.paper_fill(p["proposal_id"])


def test_paper_fill_refused_in_live_mode():
    go_live()
    p = orders.propose(LINES, None)
    approve_as_owner(p["proposal_id"])
    with pytest.raises(ValueError):
        orders.paper_fill(p["proposal_id"])


def test_record_marks_line_consumed_and_logs():
    p = orders.propose(LINES, "kite")
    approve_as_owner(p["proposal_id"])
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
        say(bad)
        with pytest.raises(ValueError):
            orders.set_mode("live")
        assert store.settings()["order_mode"] == "paper"
    say("Yes, switch to live")
    orders.set_mode("live")
    assert store.settings()["order_mode"] == "live"
    orders.set_mode("paper")
    assert store.settings()["order_mode"] == "paper"
    with pytest.raises(ValueError):
        orders.set_mode("turbo")


def test_set_mode_preserves_other_settings():
    store.write_json("settings.json", {"brief_time": "09:00"})
    go_live()
    s = store.read_json("settings.json")
    assert s["brief_time"] == "09:00" and s["order_mode"] == "live" and s["mode_changed_at"]


def test_c1_paper_approval_invalid_after_live_switch():
    p = orders.propose(LINES, "kite")
    approve_as_owner(p["proposal_id"])
    assert store.read_json("approved.json")["mode"] == "paper"
    go_live()
    a = store.read_json("approved.json")  # switching mode revokes every approval
    assert a["revoked"] is True and a["lines"] == []
    with pytest.raises(ValueError):
        orders.paper_fill(p["proposal_id"])


def test_c1_every_mode_change_revokes_approval():
    go_live()
    p = orders.propose(LINES, "kite")
    approve_as_owner(p["proposal_id"])
    assert store.read_json("approved.json")["mode"] == "live"
    orders.set_mode("paper")
    assert store.read_json("approved.json")["revoked"] is True


def test_c1_reapprove_cannot_reset_consumed():
    go_live()
    p = orders.propose(LINES, "kite")
    approve_as_owner(p["proposal_id"])
    orders.record(p["proposal_id"], 0, {"order_id": "1"})  # line 0 used
    say("yes, place these")
    with pytest.raises(ValueError, match="new proposal"):
        orders.approve(p["proposal_id"])
    assert [l["consumed"] for l in store.read_json("approved.json")["lines"]] == [True, False]
    # even after approved.json was overwritten by another approval, the proposal stays spent
    p2 = orders.propose(LINES, "kite")
    approve_as_owner(p2["proposal_id"])
    say("yes, place these")
    with pytest.raises(ValueError, match="new proposal"):
        orders.approve(p["proposal_id"])
    # a fresh proposal of the same lines gets a fresh id and can be approved
    p3 = orders.propose(LINES, "kite")
    assert p3["proposal_id"] not in (p["proposal_id"], p2["proposal_id"])
    approve_as_owner(p3["proposal_id"])


def test_cli_order_commands(tmp_path, capsys):
    from engine import cli
    f = tmp_path / "lines.json"
    f.write_text(json.dumps(LINES))
    cli.main(["order-propose", "--lines", str(f), "--broker", "kite"])
    pid = json.loads(capsys.readouterr().out)["data"]["proposal_id"]
    say("yes, place these")
    cli.main(["order-approve", "--id", pid])
    capsys.readouterr()
    cli.main(["order-paper-fill", "--id", pid])
    assert json.loads(capsys.readouterr().out)["data"][0]["paper"] is True


def test_n1_paper_proposal_rejected_after_live_switch():
    p = orders.propose(LINES, "kite")
    assert p["mode"] == "paper"
    go_live()
    say("yes, place these")
    with pytest.raises(ValueError, match="mode changed"):
        orders.approve(p["proposal_id"])
    assert not (store.read_json("approved.json") or {}).get("lines")
    p2 = orders.propose(LINES, "kite")  # a new proposal made in live mode approves fine
    assert p2["mode"] == "live"
    assert approve_as_owner(p2["proposal_id"])["mode"] == "live"
