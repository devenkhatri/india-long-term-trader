import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from engine import brokers

ROOT = Path(__file__).resolve().parents[1]


def reg(name="groww", **kw):
    args = dict(server_name=name, url="https://x/mcp", capabilities=["read", "place_equity_order"],
                order_tools=["place_order"], read_tools=["get_holdings"])
    args.update(kw)
    brokers.register(name, **args)


def test_register_and_load(data_dir):
    reg()
    cfg = brokers.load()
    b = cfg["brokers"]["groww"]
    assert b["server_name"] == "groww" and b["order_tools"] == ["place_order"]
    assert b["read_tools"] == ["get_holdings"] and b["verified_at"]
    assert brokers.can_place("groww")
    assert json.loads((data_dir / "brokers.json").read_text())["brokers"]["groww"]["url"] == "https://x/mcp"


def test_upstox_cannot_place():
    reg("upstox", capabilities=["read"], order_tools=[])
    assert not brokers.can_place("upstox")
    assert not brokers.can_place("nobody")


def test_default_data_broker_first_registered():
    assert brokers.default_data_broker() is None
    reg("upstox", capabilities=["read"], order_tools=[])
    reg("groww")
    assert brokers.default_data_broker() == "upstox"
    brokers.set_default("groww")
    assert brokers.default_data_broker() == "groww"
    with pytest.raises(ValueError):
        brokers.set_default("zzz")


def test_remove():
    reg("upstox", capabilities=["read"], order_tools=[])
    reg("groww")
    brokers.remove("upstox")
    assert "upstox" not in brokers.load()["brokers"]
    assert brokers.default_data_broker() == "groww"


@pytest.mark.parametrize("bad", ["place_order", "Create_Basket", "get_orders", "list_gtt", "sip_status", "ExitPosition", "squareoff"])
def test_register_rejects_order_like_read_tool(bad):
    with pytest.raises(ValueError):
        reg(read_tools=["get_holdings", bad])
    assert brokers.load()["brokers"] == {}


def test_register_rejects_unknown_capability():
    with pytest.raises(ValueError):
        reg(capabilities=["read", "teleport"])


def test_gate_ignores_order_like_read_tool(data_dir):
    sys.path.insert(0, str(ROOT / "engine" / "hooks"))
    import order_gate
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "brokers.json").write_text(json.dumps({"brokers": {"acme": {
        "server_name": "acme", "order_tools": ["do_thing"], "read_tools": ["get_holdings", "place_order_x"]}}}))
    assert order_gate.is_order_tool("mcp__acme__place_order_x")  # not rescued by read_tools
    assert order_gate.is_order_tool("mcp__acme__do_thing")
    assert not order_gate.is_order_tool("mcp__acme__get_holdings")
    assert order_gate.is_order_tool("mcp__acme__unknown_tool")  # deny by default on registered server
    assert not order_gate.is_order_tool("mcp__other__unknown_tool")


def test_gate_reads_registered_shape(data_dir):
    sys.path.insert(0, str(ROOT / "engine" / "hooks"))
    import order_gate
    reg("mybroker", server_name="my-srv", order_tools=["send_it"], read_tools=["show_stuff"])
    assert order_gate.is_order_tool("mcp__my-srv__send_it")
    assert order_gate.is_broker_tool("mcp__my-srv__anything")
    assert not order_gate.is_order_tool("mcp__my-srv__show_stuff")


def test_guard_blocks_shell_write_to_brokers_json(tmp_path):
    guard = ROOT / "engine" / "hooks" / "guard_writes.py"
    env = {**os.environ, "INVEST_DATA_DIR": str(tmp_path / "data")}

    def run(tool, ti):
        return subprocess.run([sys.executable, "-I", str(guard)], capture_output=True, text=True, env=env, cwd="/",
                              input=json.dumps({"tool_name": tool, "tool_input": ti})).returncode
    assert run("Bash", {"command": "echo '{}' > data/brokers.json"}) == 2
    assert run("Bash", {"command": "sed -i 's/a/b/' data/brokers.json"}) == 2
    assert run("Write", {"file_path": "/proj/data/brokers.json", "content": "{}"}) == 2
    assert run("Bash", {"command": "uv run python -m engine broker-list"}) == 0
    assert run("Bash", {"command": "cat data/brokers.json"}) == 0


def test_cli_roundtrip(capsys):
    from engine.cli import main
    main(["broker-register", "--name", "dhan", "--server-name", "dhan", "--url", "https://mcp.dhan.co/mcp",
          "--capabilities", "read,place_equity_order", "--order-tools", "place_order", "--read-tools", "get_holdings,get_positions"])
    main(["broker-default", "--name", "dhan"])
    capsys.readouterr()
    main(["broker-list"])
    out = json.loads(capsys.readouterr().out)
    assert out["data"]["brokers"]["dhan"]["read_tools"] == ["get_holdings", "get_positions"]
    assert out["data"]["default_data_broker"] == "dhan"
    main(["broker-remove", "--name", "dhan"])
    capsys.readouterr()
    main(["broker-list"])
    assert json.loads(capsys.readouterr().out)["data"]["brokers"] == {}
