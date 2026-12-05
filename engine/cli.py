"""CLI registry and JSON output helpers.

Every command prints one JSON object: {ok, data, sources, warnings}.
Handlers take argv (list[str]) and call emit() or fail().
"""
import json
import sys
from typing import Any, Callable

COMMANDS: dict[str, Callable[[list[str]], None]] = {}

# Modules that register commands on import. Later tasks append here.
COMMAND_MODULES: list[str] = ["engine.symbols", "engine.prices", "engine.profile", "engine.funds", "engine.planner", "engine.market", "engine.news", "engine.screener_import", "engine.results", "engine.stock_check", "engine.smart_money","engine.orders", "engine.brokers", "engine.theses", "engine.holdings", "engine.portfolio", "engine.watchlist", "engine.alerts", "engine.track", "engine.concall", "engine.events"]


def command(name: str):
    def deco(fn):
        COMMANDS[name] = fn
        return fn
    return deco


def emit(data: Any, sources: list | None = None, warnings: list | None = None) -> None:
    out = {"ok": True, "data": data, "sources": sources or [], "warnings": warnings or []}
    print(json.dumps(out, ensure_ascii=False, default=str))


def fail(msg: str) -> None:
    print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
    sys.exit(1)


@command("version")
def _version(argv: list[str]) -> None:
    from engine import __version__
    emit({"version": __version__})


def main(argv: list[str]) -> int:
    import importlib
    for mod in COMMAND_MODULES:
        importlib.import_module(mod)
    if not argv or argv[0] not in COMMANDS:
        fail(f"unknown command: {argv[0] if argv else '(none)'}; available: {sorted(COMMANDS)}")
    COMMANDS[argv[0]](argv[1:])
    return 0
