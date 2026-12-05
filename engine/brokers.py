"""Broker registry: data/brokers.json, read by the PreToolUse order gate.

Shape: {"brokers": {name: {server_name, url, capabilities, order_tools, read_tools, verified_at}},
        "default_data_broker": name}
SECURITY: read_tools may never contain order-like names (the gate ignores them too).
"""
import argparse
import re
from datetime import datetime, timezone

from engine import store
from engine.cli import command, emit, fail

FILE = "brokers.json"
CAPABILITIES = {"read", "place_equity_order", "place_mf_order"}
ORDER_LIKE_RE = re.compile(r"place|create|submit|modify|cancel|convert|buy|sell|exit|square|order|trade|gtt|sip|basket", re.I)

# Known brokers (spec section 5). Informational: used by the broker-onboard skill.
KNOWN = {
    "kite": {"url": "https://mcp.kite.trade/mcp", "capabilities": ["read"],
             "note": "hosted, read only; orders need self-hosting zerodha/kite-mcp-server (docs/zerodha-self-host.md)"},
    "groww": {"url": "https://mcp.groww.in/mcp", "capabilities": ["read", "place_equity_order"],
              "note": "sells need DDPI"},
    "dhan": {"url": "https://mcp.dhan.co/mcp", "capabilities": ["read", "place_equity_order"],
             "note": "uses numeric security ids"},
    "upstox": {"url": "https://mcp.upstox.com/mcp", "capabilities": ["read"], "note": "read only"},
}


def load() -> dict:
    cfg = store.read_json(FILE, None)
    if not isinstance(cfg, dict):
        cfg = {}
    if not isinstance(cfg.get("brokers"), dict):
        cfg["brokers"] = {}
    cfg.setdefault("default_data_broker", None)
    return cfg


def _csv(s) -> list[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def register(name: str, server_name: str, url: str, capabilities: list[str],
             order_tools: list[str], read_tools: list[str]) -> None:
    bad_caps = [c for c in capabilities if c not in CAPABILITIES]
    if bad_caps:
        raise ValueError(f"unknown capabilities {bad_caps}; allowed: {sorted(CAPABILITIES)}")
    bad = [t for t in read_tools if ORDER_LIKE_RE.search(t)]
    if bad:
        raise ValueError(f"read_tools must not contain order-like names; put these in order_tools: {bad}")
    cfg = load()
    cfg["brokers"][name] = {
        "server_name": server_name, "url": url, "capabilities": list(capabilities),
        "order_tools": list(order_tools), "read_tools": list(read_tools),
        "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if not cfg.get("default_data_broker"):
        cfg["default_data_broker"] = name
    store.write_json(FILE, cfg)


def remove(name: str) -> None:
    cfg = load()
    cfg["brokers"].pop(name, None)
    if cfg.get("default_data_broker") == name:
        cfg["default_data_broker"] = next(iter(cfg["brokers"]), None)
    store.write_json(FILE, cfg)


def set_default(name: str) -> None:
    cfg = load()
    if name not in cfg["brokers"]:
        raise ValueError(f"{name} is not registered")
    cfg["default_data_broker"] = name
    store.write_json(FILE, cfg)


def default_data_broker() -> str | None:
    return load().get("default_data_broker")


def can_place(name: str) -> bool:
    b = load()["brokers"].get(name)
    return bool(b) and any(c.startswith("place_") for c in b.get("capabilities", []))


def _parser(prog: str, **flags) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=prog)
    for f, required in flags.items():
        p.add_argument("--" + f.replace("_", "-"), required=required, default="")
    return p


@command("broker-list")
def _list(argv: list[str]) -> None:
    emit(load())


@command("broker-register")
def _register(argv: list[str]) -> None:
    a = _parser("broker-register", name=True, server_name=True, url=True, capabilities=True,
                order_tools=False, read_tools=False).parse_args(argv)
    try:
        register(a.name, a.server_name, a.url, _csv(a.capabilities), _csv(a.order_tools), _csv(a.read_tools))
    except ValueError as e:
        fail(str(e))
    emit(load()["brokers"][a.name])


@command("broker-remove")
def _remove(argv: list[str]) -> None:
    a = _parser("broker-remove", name=True).parse_args(argv)
    remove(a.name)
    emit(load())


@command("broker-default")
def _default(argv: list[str]) -> None:
    a = _parser("broker-default", name=True).parse_args(argv)
    try:
        set_default(a.name)
    except ValueError as e:
        fail(str(e))
    emit(load())
