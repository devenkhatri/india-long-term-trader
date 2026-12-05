import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from engine import store

GATE = Path(__file__).resolve().parent.parent / "engine" / "hooks" / "order_gate.py"


def run_gate(tool_name, tool_input, data_dir, session_id="s1"):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input,
               "session_id": session_id}
    env = {**os.environ, "INVEST_DATA_DIR": str(data_dir)}
    return subprocess.run([sys.executable, "-I", str(GATE)], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, cwd="/")


def line(**kw):
    base = {"side": "BUY", "symbol": "RELIANCE", "qty": 10, "order_type": "LIMIT",
            "product": "CNC", "limit_price": 100.5, "consumed": False}
    return {**base, **kw}


def approve(lines=None, minutes=10, mode="live", approval_mode=None, session="s1", changed_at=None):
    settings = {"order_mode": mode}
    if changed_at:
        settings["mode_changed_at"] = changed_at.isoformat()
    store.write_json("settings.json", settings)
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    store.write_json("approved.json", {"proposal_id": "p1", "mode": approval_mode or mode,
                                       "session_id": session,
                                       "approved_at": datetime.now(timezone.utc).isoformat(),
                                       "expires_at": exp.isoformat(),
                                       "lines": lines if lines is not None else [line()]})


GOOD = {"tradingsymbol": "RELIANCE", "transaction_type": "BUY", "quantity": 10,
        "product": "CNC", "order_type": "LIMIT", "price": 100.5, "exchange": "NSE"}
TOOL = "mcp__kite__place_order"


def blocked(r, text=None):
    assert r.returncode == 2, (r.returncode, r.stderr)
    assert r.stderr.strip()
    if text:
        assert text in r.stderr.lower()


def test_gate_blocks_in_paper_mode(data_dir):
    approve(mode="paper")
    blocked(run_gate(TOOL, GOOD, data_dir), "paper mode")


def test_gate_script_end_to_end(data_dir):
    # no settings at all: defaults to paper
    r = run_gate("mcp__kite__place_order",
                 {"tradingsymbol": "TCS", "transaction_type": "BUY", "quantity": 1, "product": "CNC"},
                 data_dir)
    blocked(r, "paper mode")


def test_gate_blocks_without_approval(data_dir):
    store.write_json("settings.json", {"order_mode": "live"})
    blocked(run_gate(TOOL, GOOD, data_dir), "approv")


def test_gate_blocks_expired_approval(data_dir):
    approve(minutes=-1)
    blocked(run_gate(TOOL, GOOD, data_dir), "expired")


def test_gate_blocks_bad_expiry(data_dir):
    approve()
    a = store.read_json("approved.json")
    a["expires_at"] = "not a date"
    store.write_json("approved.json", a)
    assert run_gate(TOOL, GOOD, data_dir).returncode == 2
    a["expires_at"] = (datetime.now() + timedelta(hours=1)).isoformat()  # naive
    store.write_json("approved.json", a)
    assert run_gate(TOOL, GOOD, data_dir).returncode == 2


def test_gate_blocks_qty_mismatch(data_dir):
    approve()
    blocked(run_gate(TOOL, {**GOOD, "quantity": 11}, data_dir), "match")


def test_gate_blocks_symbol_and_side_mismatch(data_dir):
    approve()
    blocked(run_gate(TOOL, {**GOOD, "tradingsymbol": "TCS"}, data_dir))
    blocked(run_gate(TOOL, {**GOOD, "transaction_type": "SELL"}, data_dir))


def test_gate_blocks_consumed_line(data_dir):
    approve([line(consumed=True)])
    blocked(run_gate(TOOL, GOOD, data_dir))


def test_gate_blocks_intraday_products(data_dir):
    approve()
    for prod in ("MIS", "INTRADAY", "NRML", "MTF", "I", "MARGIN", "cnc2", ""):
        blocked(run_gate(TOOL, {**GOOD, "product": prod}, data_dir))


def test_gate_blocks_fno(data_dir):
    approve()
    blocked(run_gate(TOOL, {**GOOD, "exchange": "NFO"}, data_dir))
    for sym in ("NIFTY24DECFUT", "NIFTY24DEC24000CE", "NIFTY24DEC24000PE"):
        approve([line(symbol=sym)])
        blocked(run_gate(TOOL, {**GOOD, "tradingsymbol": sym}, data_dir))


def test_gate_blocks_market_and_price_mismatch(data_dir):
    approve()
    blocked(run_gate(TOOL, {**GOOD, "order_type": "MARKET"}, data_dir))
    blocked(run_gate(TOOL, {**GOOD, "price": 150}, data_dir))
    blocked(run_gate(TOOL, {**GOOD, "trigger_price": 99}, data_dir))
    no_price = {k: v for k, v in GOOD.items() if k != "price"}
    blocked(run_gate(TOOL, no_price, data_dir))


def test_gate_allows_approved_market_line(data_dir):
    approve([line(order_type="MARKET")])
    r = run_gate(TOOL, {**GOOD, "order_type": "MARKET", "price": 0}, data_dir)
    assert r.returncode == 0, r.stderr


def test_gate_blocks_unrecognised_fields(data_dir):
    approve()
    for missing in ("tradingsymbol", "transaction_type", "quantity", "product"):
        bad = {k: v for k, v in GOOD.items() if k != missing}
        blocked(run_gate(TOOL, bad, data_dir), "unrecognised order fields")
    blocked(run_gate(TOOL, {**GOOD, "quantity": "ten"}, data_dir))
    blocked(run_gate(TOOL, {**GOOD, "quantity": 10.5}, data_dir))
    blocked(run_gate(TOOL, {"orders": [GOOD, GOOD]}, data_dir))
    blocked(run_gate(TOOL, "garbage", data_dir))


def test_gate_allows_matching_live_order(data_dir):
    approve()
    r = run_gate(TOOL, GOOD, data_dir)
    assert r.returncode == 0, r.stderr


def test_gate_consumes_line_on_allow(data_dir):
    approve([line(), line(symbol="INFY")])
    assert run_gate(TOOL, GOOD, data_dir).returncode == 0
    lines = store.read_json("approved.json")["lines"]
    assert lines[0]["consumed"] is True and lines[1]["consumed"] is False
    assert lines[0]["consumed_at"] and lines[0]["consumed_by_tool"] == TOOL


def test_gate_blocks_replay_of_same_line(data_dir):
    approve()
    assert run_gate(TOOL, GOOD, data_dir).returncode == 0
    r = run_gate(TOOL, GOOD, data_dir)
    blocked(r, "already used")


def test_gate_blocks_if_consume_write_fails(data_dir):
    approve()
    (data_dir / "approved.lock").touch()
    data_dir.chmod(0o555)
    try:
        r = run_gate(TOOL, GOOD, data_dir)
    finally:
        data_dir.chmod(0o755)
    blocked(r, "consume write failed")
    assert store.read_json("approved.json")["lines"][0]["consumed"] is False


def test_gate_allows_with_alias_fields(data_dir):
    approve([line(side="SELL", symbol="INFY", qty=3, product="CNC")])
    alias = {"symbol": "infy", "side": "sell", "qty": "3", "product_type": "DELIVERY",
             "price_type": "LIMIT", "limit_price": 100.5}
    r = run_gate("mcp__groww__modify_order", alias, data_dir)
    assert r.returncode == 0, r.stderr


def test_gate_passes_non_order_tool(data_dir):
    r = run_gate("mcp__kite__get_holdings", {}, data_dir)
    assert r.returncode == 0


def test_gate_non_order_tool_passes_even_with_corrupt_state(data_dir):
    (data_dir).mkdir(exist_ok=True)
    (data_dir / "settings.json").write_text("{broken")
    assert run_gate("mcp__kite__get_holdings", {}, data_dir).returncode == 0


def test_gate_fails_closed_on_corrupt_state(data_dir):
    (data_dir).mkdir(exist_ok=True)
    (data_dir / "settings.json").write_text("{broken")
    blocked(run_gate(TOOL, GOOD, data_dir))
    store.write_json("settings.json", {"order_mode": "live"})
    (data_dir / "approved.json").write_text("{broken")
    blocked(run_gate(TOOL, GOOD, data_dir))


def test_gate_blocks_unparseable_stdin(data_dir):
    env = {**os.environ, "INVEST_DATA_DIR": str(data_dir)}
    r = subprocess.run([sys.executable, "-I", str(GATE)], input="not json",
                       capture_output=True, text=True, env=env)
    assert r.returncode == 2


@pytest.mark.parametrize("name", ["mcp__dhan__place_order", "mcp__kite__PlaceOrder", "mcp__kite__order_place",
                                  "mcp__kite__modify_order", "mcp__kite__place_gtt_order",
                                  "mcp__kite__place_gtt", "mcp__kite__create_basket", "mcp__kite__sell_stock"])
def test_gate_recognises_order_tool_names(name, data_dir):
    approve(mode="paper")
    assert run_gate(name, GOOD, data_dir).returncode == 2


@pytest.mark.parametrize("name", ["mcp__kite__get_holdings", "mcp__kite__get_orders",
                                  "mcp__kite__get_quote", "mcp__kite__get_quotes", "mcp__kite__list_positions",
                                  "mcp__kite__fetch_trades", "mcp__kite__search_stocks", "mcp__kite__holdings",
                                  "mcp__kite__get_gtts"])
def test_gate_passes_read_tools_in_paper_mode(name, data_dir):
    approve(mode="paper")
    assert run_gate(name, {}, data_dir).returncode == 0


# ---- I3: broader order-tool recognition ----
@pytest.mark.parametrize("name", ["mcp__kite__create_order", "mcp__kite__submit_order", "mcp__kite__execute_order",
                                  "mcp__kite__BuyStock", "mcp__kite__sellStock", "mcp__kite__convert_position",
                                  "mcp__kite__place_gtt", "mcp__kite__cancel_order", "mcp__kite__exit_position",
                                  "mcp__kite__orders_create", "mcp__kite__create_smart_order",
                                  "mcp__kite__invest_mutual_fund", "mcp__kite__modify_gtt"])
def test_i3_order_tools_blocked_in_paper_mode(name, data_dir):
    approve(mode="paper")
    blocked(run_gate(name, GOOD, data_dir), "paper mode")


@pytest.mark.parametrize("name", ["mcp__kite__get_holdings", "mcp__kite__get_quotes"])
def test_i3_read_tools_pass(name, data_dir):
    approve(mode="paper")
    assert run_gate(name, {}, data_dir).returncode == 0


def test_i3_brokers_json_order_tools_exact_match(data_dir):
    approve(mode="paper")
    assert run_gate("mcp__x__frobnicate", {}, data_dir).returncode == 0
    (data_dir / "brokers.json").write_text(json.dumps({"order_tools": ["frobnicate"]}))
    blocked(run_gate("mcp__x__frobnicate", {}, data_dir), "paper mode")
    (data_dir / "brokers.json").write_text(json.dumps({"groww": {"order_tools": ["mcp__x__frobnicate"]}}))
    blocked(run_gate("mcp__x__frobnicate", {}, data_dir), "paper mode")
    assert run_gate("mcp__x__frobnicate2", {}, data_dir).returncode == 0
    (data_dir / "brokers.json").write_text("{broken")
    assert run_gate("mcp__x__frobnicate", {}, data_dir).returncode == 2  # fail closed


# ---- C1: mode binding ----
def test_c1_gate_blocks_approval_given_in_paper_mode(data_dir):
    approve(mode="live", approval_mode="paper")
    blocked(run_gate(TOOL, GOOD, data_dir), "not given in live mode")


def test_c1_gate_blocks_approval_without_mode(data_dir):
    approve()
    a = store.read_json("approved.json")
    del a["mode"]
    store.write_json("approved.json", a)
    blocked(run_gate(TOOL, GOOD, data_dir), "live mode")


def test_c1_gate_blocks_mode_changed_after_approval(data_dir):
    approve(changed_at=datetime.now(timezone.utc) + timedelta(seconds=5))
    blocked(run_gate(TOOL, GOOD, data_dir), "mode changed")
    approve(changed_at=datetime.now(timezone.utc) - timedelta(minutes=5))
    assert run_gate(TOOL, GOOD, data_dir).returncode == 0


def test_c1_end_to_end_paper_approval_then_live_switch_blocked(data_dir):
    from engine import orders
    from engine.hooks.capture_prompt import write_last_prompt
    p = orders.propose([{"side": "BUY", "symbol": "RELIANCE", "qty": 10, "price": 100.0}], "kite")
    write_last_prompt(data_dir, "yes, place these", "s1")
    orders.approve(p["proposal_id"])
    write_last_prompt(data_dir, "yes, switch to live", "s1")
    orders.set_mode("live")
    blocked(run_gate(TOOL, {**GOOD, "price": 100.5}, data_dir), "approv")


# ---- I1: session binding ----
def test_i1_session_mismatch_blocked(data_dir):
    approve(session="s1")
    blocked(run_gate(TOOL, GOOD, data_dir, session_id="other"), "session")
    blocked(run_gate(TOOL, GOOD, data_dir, session_id=None), "session")
    approve(session=None)
    blocked(run_gate(TOOL, GOOD, data_dir), "session")
    approve(session="s1")
    assert run_gate(TOOL, GOOD, data_dir, session_id="s1").returncode == 0


# ---- NI1 (R21): deny-by-default for broker MCP servers ----
def test_ni1_square_off_blocked_in_paper(data_dir):
    approve(mode="paper")
    for name in ("mcp__kite__square_off", "mcp__kite__square_off_position", "mcp__zerodha__exit_all"):
        blocked(run_gate(name, GOOD, data_dir), "paper mode")


@pytest.mark.parametrize("name", ["new_order", "add_order", "post_order", "send_order", "trade_stock",
                                  "start_sip", "NewOrder", "frobnicate"])
def test_ni1_new_order_add_order_post_order_send_order_trade_stock_start_sip_blocked(name, data_dir):
    approve(mode="paper")
    blocked(run_gate("mcp__kite__" + name, GOOD, data_dir), "paper mode")
    approve(mode="live", lines=[])
    assert run_gate("mcp__kite__" + name, GOOD, data_dir).returncode == 2  # live: needs a matching approved line


@pytest.mark.parametrize("name", ["get_holdings", "get_quotes", "get_ltp", "list_orders", "fetch_ohlc",
                                  "search_instruments", "get_margins", "get_profile", "login", "session_status",
                                  "historical_data", "positions"])
def test_ni1_get_holdings_and_quotes_pass(name, data_dir):
    approve(mode="paper")
    assert run_gate("mcp__kite__" + name, {}, data_dir).returncode == 0


def test_ni1_convert_exit_square_positions_not_read(data_dir):
    approve(mode="paper")
    for name in ("convert_positions", "exit_positions", "square_positions"):
        blocked(run_gate("mcp__kite__" + name, GOOD, data_dir), "paper mode")


def test_ni1_non_broker_mcp_passes(data_dir):
    approve(mode="paper")
    for name in ("mcp__github__create_issue", "mcp__claude_ai_Gmail__send_message"):
        assert run_gate(name, {}, data_dir).returncode == 0, name


def test_ni1_brokers_json_servers_and_read_tools(data_dir):
    approve(mode="paper")
    assert run_gate("mcp__acme__do_thing", {}, data_dir).returncode == 0
    (data_dir / "brokers.json").write_text(json.dumps({"acme": {"read_tools": ["peek_book"]}}))
    blocked(run_gate("mcp__acme__do_thing", {}, data_dir), "paper mode")
    assert run_gate("mcp__acme__peek_book", {}, data_dir).returncode == 0
    assert run_gate("mcp__acme__get_holdings", {}, data_dir).returncode == 0


def test_ni1_read_patterns_match_rules_md():
    from engine import rules
    from engine.hooks import order_gate
    assert tuple(rules.get("orders.read_tool_patterns")) == order_gate.READ_TOOL_PATTERNS


def test_live_flow_end_to_end_with_fake_broker(data_dir):
    """Owner prompts via the real capture hook -> live switch -> propose -> approve -> gate script."""
    from engine import brokers, orders

    capture = GATE.parent / "capture_prompt.py"
    env = {**os.environ, "INVEST_DATA_DIR": str(data_dir)}

    def owner_types(text, session="sess-1"):
        payload = {"hook_event_name": "UserPromptSubmit", "prompt": text, "session_id": session}
        r = subprocess.run([sys.executable, "-I", str(capture)], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd="/")
        assert r.returncode == 0, r.stderr

    brokers.register("fakebroker", "fakebroker", "https://fake.example/mcp",
                     ["read", "place_equity_order"], ["mcp__fakebroker__place_order"], [])
    tool = "mcp__fakebroker__place_order"

    owner_types("yes, switch to live")
    orders.set_mode("live")
    assert store.settings()["order_mode"] == "live"

    prop = orders.propose([{"side": "BUY", "symbol": "RELIANCE", "qty": 1, "price": 1000.0}], "fakebroker")
    assert prop["mode"] == "live"
    limit = prop["lines"][0]["limit_price"]
    owner_types("yes, place these")
    orders.approve(prop["proposal_id"])

    def call(qty=1, session="sess-1"):
        return run_gate(tool, {"tradingsymbol": "RELIANCE", "transaction_type": "BUY", "quantity": qty,
                               "product": "CNC", "order_type": "LIMIT", "price": limit, "exchange": "NSE"},
                        data_dir, session_id=session)

    blocked(call(qty=2))                      # mismatched quantity
    blocked(call(session="other-session"))    # different session
    ok = call()
    assert ok.returncode == 0, ok.stderr      # matching call allowed
    blocked(call(), "used")                   # replay blocked


# ---- Final review I1 / I2 (R27) ----
@pytest.mark.parametrize("name", ["close_positions", "close_all_positions", "sip_status_update", "start_sip_session"])
def test_final_i1_close_positions_blocked(name, data_dir):
    approve(mode="paper")
    blocked(run_gate("mcp__kite__" + name, GOOD, data_dir), "paper mode")
    approve(mode="live", lines=[])
    assert run_gate("mcp__kite__" + name, GOOD, data_dir).returncode == 2


def test_final_i1_liquidate_holdings_blocked(data_dir):
    approve(mode="paper")
    blocked(run_gate("mcp__kite__liquidate_holdings", GOOD, data_dir), "paper mode")


def test_final_i1_pledge_holdings_blocked(data_dir):
    approve(mode="paper")
    for n in ("pledge_holdings", "unpledge_holdings", "transfer_holdings"):
        blocked(run_gate("mcp__groww__" + n, GOOD, data_dir), "paper mode")


def test_final_i1_update_order_status_blocked(data_dir):
    approve(mode="paper")
    blocked(run_gate("mcp__dhan__update_order_status", GOOD, data_dir), "paper mode")


@pytest.mark.parametrize("name", ["get_positions", "get_holdings", "view_portfolio", "list_holdings", "positions"])
def test_final_i1_get_positions_passes(name, data_dir):
    approve(mode="paper")
    assert run_gate("mcp__kite__" + name, {}, data_dir).returncode == 0


def test_final_i1_read_name_must_start_with_read_prefix_or_be_exact(data_dir):
    approve(mode="paper")
    for n in ("my_positions", "holdings_dump", "profile_edit", "quote_now"):
        blocked(run_gate("mcp__kite__" + n, GOOD, data_dir), "paper mode")


def test_final_i1_registry_read_tool_with_write_verb_not_trusted(data_dir):
    approve(mode="paper")
    (data_dir / "brokers.json").write_text(json.dumps({"acme": {"read_tools": ["reset_view"]}}))
    blocked(run_gate("mcp__acme__reset_view", {}, data_dir), "paper mode")


def test_final_i2_unregistered_custom_place_order_blocked(data_dir):
    approve(mode="paper")
    for n in ("mcp__customname__place_order", "mcp__customname__close_positions", "mcp__trading__liquidate_holdings",
              "mcp__stocks__PlaceOrder", "mcp__x__update_order_status"):
        blocked(run_gate(n, GOOD, data_dir), "paper mode")


def test_final_i2_non_broker_tools_without_order_nouns_pass(data_dir):
    approve(mode="paper")
    for n in ("mcp__gmail__send_message", "mcp__x__create_draft", "mcp__github__create_issue",
              "mcp__claude_ai_Gmail__send_message"):
        assert run_gate(n, {}, data_dir).returncode == 0, n


def test_final_rules_and_brokers_verbs_match_gate():
    from engine import brokers
    from engine.hooks import order_gate
    assert brokers.WRITE_VERBS == order_gate.WRITE_VERBS
