import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from engine import store

GATE = Path(__file__).resolve().parent.parent / "engine" / "hooks" / "order_gate.py"


def run_gate(tool_name, tool_input, data_dir):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input}
    env = {**os.environ, "INVEST_DATA_DIR": str(data_dir)}
    return subprocess.run([sys.executable, "-I", str(GATE)], input=json.dumps(payload),
                          capture_output=True, text=True, env=env, cwd="/")


def line(**kw):
    base = {"side": "BUY", "symbol": "RELIANCE", "qty": 10, "order_type": "LIMIT",
            "product": "CNC", "limit_price": 100.5, "consumed": False}
    return {**base, **kw}


def approve(lines=None, minutes=10, mode="live"):
    store.write_json("settings.json", {"order_mode": mode})
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    store.write_json("approved.json", {"proposal_id": "p1", "approved_at": "x",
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
    r = run_gate("mcp__test__place_order",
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


@pytest.mark.parametrize("name", ["mcp__dhan__place_order", "mcp__x__PlaceOrder", "mcp__x__order_place",
                                  "mcp__x__modify_order", "mcp__x__place_gtt_order",
                                  "mcp__x__place_gtt", "mcp__x__create_basket", "mcp__x__sell_stock"])
def test_gate_recognises_order_tool_names(name, data_dir):
    approve(mode="paper")
    assert run_gate(name, GOOD, data_dir).returncode == 2


@pytest.mark.parametrize("name", ["mcp__kite__get_holdings", "mcp__kite__get_orders",
                                  "mcp__kite__cancel_order", "mcp__kite__get_quote"])
def test_gate_passes_read_tools_in_paper_mode(name, data_dir):
    approve(mode="paper")
    assert run_gate(name, {}, data_dir).returncode == 0
