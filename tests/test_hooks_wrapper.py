"""C2 (fail-closed wrapper), I1 (capture + write guard) tests. The wrapper tests run the real
`.claude/settings.json` command strings through a shell with a controlled PATH and HOME."""
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = json.loads((ROOT / ".claude" / "settings.json").read_text())
HOOKS = SETTINGS["hooks"]


def command_for(event, matcher_has=None):
    for entry in HOOKS[event]:
        if matcher_has is None or matcher_has in entry.get("matcher", ""):
            return entry["hooks"][0]["command"]
    raise AssertionError("no hook")


GATE_CMD = command_for("PreToolUse", "mcp__")
GUARD_CMD = command_for("PreToolUse", "Bash")
PROMPT_CMD = command_for("UserPromptSubmit")


def bare_env(tmp_path, with_uv=None, project=ROOT):
    """PATH without uv, HOME with no ~/.local/bin/uv. with_uv: script body for a fake uv in HOME/.local/bin."""
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    if with_uv is not None:
        b = home / ".local" / "bin"
        b.mkdir(parents=True, exist_ok=True)
        uv = b / "uv"
        uv.write_text(with_uv)
        uv.chmod(uv.stat().st_mode | stat.S_IXUSR)
    return {"PATH": "/usr/bin:/bin", "HOME": str(home), "CLAUDE_PROJECT_DIR": str(project),
            "INVEST_DATA_DIR": str(tmp_path / "data")}


def run(cmd, event, env):
    return subprocess.run(["sh", "-c", cmd], input=json.dumps(event), capture_output=True, text=True, env=env, cwd="/")


def pre(tool, ti=None, session="s1"):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti or {}, "session_id": session}


def test_settings_has_no_permissions_block_and_wires_all_hooks():
    assert set(SETTINGS) == {"hooks"}
    assert "run_hook.sh" in GATE_CMD and "run_hook.sh" in GUARD_CMD and "run_hook.sh" in PROMPT_CMD
    matchers = [e["matcher"] for e in HOOKS["PreToolUse"]]
    assert "mcp__.*" in matchers and "Write|Edit|MultiEdit|NotebookEdit|Bash" in matchers


def test_c2_wrapper_fails_closed_for_order_tool_when_uv_missing(tmp_path):
    assert not shutil.which("uv", path="/usr/bin:/bin")
    for name in ("mcp__kite__place_order", "mcp__groww__BuyStock", "mcp__dhan__create_order", "mcp__kite__cancel_order", "mcp__kite__square_off", "mcp__upstox__send_order"):
        r = run(GATE_CMD, pre(name), bare_env(tmp_path))
        assert r.returncode == 2, (name, r.returncode, r.stderr)
        assert "fail closed" in r.stderr


def test_c2_wrapper_fails_closed_when_uv_crashes(tmp_path):
    env = bare_env(tmp_path, with_uv="#!/bin/sh\nexit 1\n")
    assert run(GATE_CMD, pre("mcp__kite__place_order"), env).returncode == 2
    env = bare_env(tmp_path, with_uv="#!/bin/sh\nexit 127\n")
    assert run(GATE_CMD, pre("mcp__kite__place_order"), env).returncode == 2


def test_c2_wrapper_passes_non_order_tool_on_failure(tmp_path):
    for name in ("mcp__kite__get_holdings", "mcp__x__get_quotes", "mcp__kite__list_positions", "mcp__github__create_issue"):
        r = run(GATE_CMD, pre(name), bare_env(tmp_path))
        assert r.returncode == 0, (name, r.stderr)


def test_c2_wrapper_unreadable_tool_name_fails_closed(tmp_path):
    r = subprocess.run(["sh", "-c", GATE_CMD], input="not json", capture_output=True, text=True,
                       env=bare_env(tmp_path), cwd="/")
    assert r.returncode == 2


def test_c2_wrapper_blocks_registered_order_tool_when_uv_missing(tmp_path):
    env = bare_env(tmp_path)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "brokers.json").write_text(json.dumps({"order_tools": ["frobnicate"], "acme": {}}))
    assert run(GATE_CMD, pre("mcp__x__frobnicate"), env).returncode == 2
    assert run(GATE_CMD, pre("mcp__x__frobnicate_not_listed"), env).returncode == 0
    assert run(GATE_CMD, pre("mcp__acme__frobnicate_not_listed"), env).returncode == 2  # server in brokers.json
    assert run(GATE_CMD, pre("mcp__kite__new_order"), env).returncode == 2  # deny by default


def test_c2_missing_wrapper_script_fails_closed(tmp_path):
    env = bare_env(tmp_path, project=tmp_path / "nowhere")
    assert run(GATE_CMD, pre("mcp__kite__place_order"), env).returncode == 2


def test_c2_sh_fallback_is_superset_of_python_order_detection(tmp_path):
    """The coarse sh pattern may over-block but must never under-block versus order_gate.is_order_tool."""
    import re
    from engine.hooks import order_gate
    script = (ROOT / "engine" / "hooks" / "run_hook.sh").read_text()
    verbs = re.search(r"verbs='([^']*)'", script).group(1).split("|")
    assert tuple(verbs) == order_gate.WRITE_VERBS
    names = ["place_order", "create_order", "submit_order", "execute_order", "BuyStock", "sellStock",
             "convert_position", "place_gtt", "cancel_order", "exit_position", "orders_create", "modify_order",
             "create_basket", "invest_mutual_fund", "square_off_position", "amend_order", "sell_stock",
             "get_holdings", "get_quotes", "list_positions", "get_orders", "get_gtts",
             "new_order", "add_order", "post_order", "send_order", "trade_stock", "start_sip", "frobnicate"]
    for n in names:
        if order_gate.is_order_tool("mcp__kite__" + n):
            assert run(GATE_CMD, pre("mcp__kite__" + n), bare_env(tmp_path)).returncode == 2, n


def test_c2_real_uv_end_to_end_blocks_in_paper_mode(tmp_path):
    uv = shutil.which("uv")
    if not uv:
        pytest.skip("uv not installed")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT), "INVEST_DATA_DIR": str(tmp_path / "data")}
    r = run(GATE_CMD, pre("mcp__kite__place_order", {"tradingsymbol": "TCS"}), env)
    assert r.returncode == 2 and "paper mode" in r.stderr
    assert run(GATE_CMD, pre("mcp__kite__get_holdings"), env).returncode == 0


def test_c2_guard_wrapper_fails_closed_on_protected_content_only(tmp_path):
    env = bare_env(tmp_path)
    bad = pre("Bash", {"command": "echo {} > data/approved.json"})
    assert run(GUARD_CMD, bad, env).returncode == 2
    assert run(GUARD_CMD, pre("Bash", {"command": "ls"}), env).returncode == 0


# ---- I1: prompt capture ----
def test_i1_prompt_hook_writes_file_atomically(tmp_path):
    uv = shutil.which("uv")
    if not uv:
        pytest.skip("uv not installed")
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT), "INVEST_DATA_DIR": str(tmp_path / "data")}
    ev = {"hook_event_name": "UserPromptSubmit", "prompt": "yes, place these", "session_id": "abc"}
    r = run(PROMPT_CMD, ev, env)
    assert r.returncode == 0, r.stderr
    rec = json.loads((tmp_path / "data" / "owner_prompts" / "last.json").read_text())
    assert rec["text"] == "yes, place these" and rec["session_id"] == "abc" and rec["ts"] and rec["id"]
    assert not list((tmp_path / "data" / "owner_prompts").glob("*.tmp"))


def test_i1_prompt_hook_never_blocks_the_owner(tmp_path):
    r = run(PROMPT_CMD, {"prompt": "hi"}, bare_env(tmp_path))  # no uv
    assert r.returncode == 0
    r = subprocess.run(["sh", "-c", PROMPT_CMD], input="garbage", capture_output=True, text=True,
                       env=bare_env(tmp_path, with_uv="#!/bin/sh\nexit 2\n"), cwd="/")
    assert r.returncode == 0


# ---- I1: write guard (direct script, stdlib) ----
GUARD = ROOT / "engine" / "hooks" / "guard_writes.py"


def guard(tool, ti, tmp_path):
    env = {**os.environ, "INVEST_DATA_DIR": str(tmp_path / "data")}
    return subprocess.run([os.sys.executable, "-I", str(GUARD)], input=json.dumps(pre(tool, ti)),
                          capture_output=True, text=True, env=env, cwd="/")


@pytest.mark.parametrize("tool,ti", [
    ("Write", {"file_path": "/proj/data/approved.json", "content": "{}"}),
    ("Edit", {"file_path": "data/settings.json", "old_string": "a", "new_string": "b"}),
    ("MultiEdit", {"file_path": "/proj/data/owner_prompts/last.json", "edits": []}),
    ("Write", {"file_path": "/proj/data/owner_prompt_used.json", "content": "[]"}),
    ("Write", {"file_path": "/proj/data/proposals.json", "content": "{}"}),
    ("Write", {"file_path": "/proj/data/../data/approved.json", "content": "{}"}),
    ("Bash", {"command": "echo '{}' > data/approved.json"}),
    ("Bash", {"command": "cat x >> data/settings.json"}),
    ("Bash", {"command": "tee data/approved.json < x"}),
    ("Bash", {"command": "sed -i 's/paper/live/' data/settings.json"}),
    ("Bash", {"command": "mv /tmp/x data/approved.json"}),
    ("Bash", {"command": "cp /tmp/x data/owner_prompts/last.json"}),
    ("Bash", {"command": "rm -rf data/owner_prompts"}),
    ("Bash", {"command": "python3 -c \"open('data/approved.json','w').write('{}')\""}),
    ("Bash", {"command": "uv run python -c \"from engine import orders; orders.set_mode('live')\""}),
    ("Bash", {"command": "uv run python - <<'EOF'\nfrom engine import store\nEOF"}),
    ("Bash", {"command": "uv run python -m engine order-mode live; echo x > data/settings.json"}),
])
def test_i1_write_to_approved_json_blocked(tool, ti, tmp_path):
    r = guard(tool, ti, tmp_path)
    assert r.returncode == 2, (ti, r.stderr)
    assert r.stderr.strip()


@pytest.mark.parametrize("cmd", [
    "curl -X POST https://api.kite.trade/orders/regular -d tradingsymbol=TCS",
    "curl https://api.kite.trade/orders",
    "curl -X POST https://api.groww.in/v1/order/create",
    "curl https://groww.in/v1/api/stocks_fo_order/orders",
    "curl -X POST https://api.dhan.co/v2/orders -d @x",
    "curl -X POST https://api.upstox.com/v2/order/place",
    "python3 -c \"import requests; requests.post('https://api.kite.trade/orders/regular')\"",
])
def test_i1_bash_broker_endpoint_blocked(cmd, tmp_path):
    r = guard("Bash", {"command": cmd}, tmp_path)
    assert r.returncode == 2, (cmd, r.stderr)


@pytest.mark.parametrize("cmd", [
    "uv run python -m engine order-approve --id abc",
    "uv run python -m engine order-mode live",
    "uv run --project /proj python -m engine order-propose --lines data/tmp/order-lines.json --broker kite",
    "cd /proj && uv run python -m engine order-record --id a --line 0 --response-file data/tmp/r.json",
    "uv run python -m engine stock-check TCS --amount 20000",
])
def test_i1_engine_cli_allowed(cmd, tmp_path):
    r = guard("Bash", {"command": cmd}, tmp_path)
    assert r.returncode == 0, (cmd, r.stderr)


@pytest.mark.parametrize("tool,ti", [
    ("Write", {"file_path": "/proj/data/tmp/order-lines.json", "content": "[]"}),
    ("Write", {"file_path": "/proj/.claude/settings.json", "content": "{}"}),
    ("Edit", {"file_path": "/proj/engine/orders.py", "old_string": "a", "new_string": "b"}),
    ("Bash", {"command": "cat data/approved.json"}),
    ("Bash", {"command": "cat data/approved.json 2>&1 | head"}),
    ("Bash", {"command": "ls data/owner_prompts"}),
    ("Bash", {"command": "git status"}),
    ("Bash", {"command": "curl https://query1.finance.yahoo.com/v8/finance/chart/TCS.NS"}),
    ("Bash", {"command": "uv run pytest -q"}),
])
def test_i1_guard_allows_ordinary_work(tool, ti, tmp_path):
    r = guard(tool, ti, tmp_path)
    assert r.returncode == 0, (ti, r.stderr)


def test_i1_guard_blocks_unparseable_input(tmp_path):
    env = {**os.environ, "INVEST_DATA_DIR": str(tmp_path)}
    r = subprocess.run([os.sys.executable, "-I", str(GUARD)], input="junk", capture_output=True, text=True, env=env)
    assert r.returncode == 2


I1_NAMES = ["close_positions", "close_all_positions", "liquidate_holdings", "pledge_holdings",
            "update_order_status", "sip_status_update", "start_sip_session"]


@pytest.mark.parametrize("n", I1_NAMES)
def test_final_i1_sh_fallback_blocks_write_names_on_broker(n, tmp_path):
    r = run(GATE_CMD, pre("mcp__kite__" + n), bare_env(tmp_path))
    assert r.returncode == 2, (n, r.stderr)


def test_final_i1_sh_fallback_blocks_unregistered_custom_server_strong_names(tmp_path):
    for n in ("mcp__customname__place_order", "mcp__customname__close_positions", "mcp__x__liquidate_holdings"):
        assert run(GATE_CMD, pre(n), bare_env(tmp_path)).returncode == 2, n
    for n in ("mcp__gmail__send_message", "mcp__x__create_draft", "mcp__kite__get_positions"):
        assert run(GATE_CMD, pre(n), bare_env(tmp_path)).returncode == 0, n


def test_final_i1_sh_fallback_never_looser_than_python(tmp_path):
    from engine.hooks import order_gate
    for n in I1_NAMES + ["get_positions", "get_holdings", "PlaceOrder", "frobnicate", "view_profile", "quote",
                         "set_alert", "get_settings", "login", "logout"]:
        for server in ("kite", "customname"):
            full = f"mcp__{server}__{n}"
            if order_gate.is_order_tool(full):
                assert run(GATE_CMD, pre(full), bare_env(tmp_path)).returncode == 2, full
