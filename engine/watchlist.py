"""Watchlist of wait-triggers, stored in data/watchlist.json."""
import builtins
from datetime import date

from engine import cli, store

FILE = "watchlist.json"
TYPES = ("price_below", "pe_below", "above_dma200", "results_filed", "insider_buying")
NEEDS_LEVEL = ("price_below", "pe_below")
ALIASES = {"pe": "pe_below", "price": "price_below"}


def _load() -> dict:
    return store.read_json(FILE, {"items": []}) or {"items": []}


def add(symbol: str, trigger: dict, source: str = "manual") -> dict:
    ttype = ALIASES.get(trigger.get("type"), trigger.get("type"))
    if ttype not in TYPES:
        raise ValueError(f"unknown trigger type {ttype!r}; use one of {', '.join(TYPES)}")
    level = trigger.get("level")
    if ttype in NEEDS_LEVEL:
        if level is None or float(level) <= 0:
            raise ValueError(f"{ttype} needs a positive level")
        level = float(level)
    else:
        level = None
    sym = symbol.strip().upper()
    d = _load()
    d["items"] = [i for i in d["items"] if not (i["symbol"] == sym and i["trigger"]["type"] == ttype)]
    item = {"symbol": sym, "trigger": {"type": ttype, "level": level}, "source": source,
            "added": date.today().isoformat(), "paused": False}
    d["items"].append(item)
    store.write_json(FILE, d)
    return item


def remove(symbol: str, ttype: str | None = None) -> int:
    sym = symbol.strip().upper()
    d = _load()
    keep = [i for i in d["items"] if not (i["symbol"] == sym and (ttype is None or i["trigger"]["type"] == ttype))]
    n = len(d["items"]) - len(keep)
    d["items"] = keep
    store.write_json(FILE, d)
    return n


def list(include_paused: bool = True) -> builtins.list:  # noqa: A001
    return [i for i in _load()["items"] if include_paused or not i["paused"]]


def _set_paused(symbol: str | None, value: bool) -> int:
    d = _load()
    n = 0
    for i in d["items"]:
        if symbol is None or i["symbol"] == symbol.strip().upper():
            i["paused"] = value
            n += 1
    store.write_json(FILE, d)
    return n


def pause(symbol: str | None = None) -> int:
    """Pause one symbol, or everything when symbol is None."""
    return _set_paused(symbol, True)


def resume(symbol: str | None = None) -> int:
    return _set_paused(symbol, False)


def _opt(argv, name):
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


@cli.command("watch-add")
def _add(argv):
    sym, typ, lvl = _opt(argv, "--symbol"), _opt(argv, "--type"), _opt(argv, "--level")
    if not sym or not typ:
        cli.fail("usage: watch-add --symbol S --type T [--level N] [--source X]")
    try:
        item = add(sym, {"type": typ, "level": float(lvl) if lvl else None}, _opt(argv, "--source") or "manual")
    except ValueError as e:
        cli.fail(str(e))
        return
    cli.emit({"item": item})


@cli.command("watch-remove")
def _remove(argv):
    sym = _opt(argv, "--symbol")
    if not sym:
        cli.fail("usage: watch-remove --symbol S [--type T]")
    cli.emit({"removed": remove(sym, _opt(argv, "--type"))})


@cli.command("watch-list")
def _list(argv):
    cli.emit({"items": list()})


@cli.command("watch-pause")
def _pause(argv):
    sym = _opt(argv, "--symbol")
    if not sym and "--all" not in argv:
        cli.fail("usage: watch-pause --symbol S | --all")
    cli.emit({"paused": pause(sym)})


@cli.command("watch-resume")
def _resume(argv):
    sym = _opt(argv, "--symbol")
    if not sym and "--all" not in argv:
        cli.fail("usage: watch-resume --symbol S | --all")
    cli.emit({"resumed": resume(sym)})
