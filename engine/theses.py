"""Thesis journal: why each holding was bought, what would make it wrong. Stored in data/theses.json.

Storage only. Judging whether a thesis is intact is done by portfolio-review.
"""
import argparse
from datetime import date

from engine import store
from engine.cli import command, emit, fail

FILE = "theses.json"
EDITABLE = ("why", "wrong_if", "horizon_years", "price")


def _load() -> list[dict]:
    return store.read_json(FILE, []) or []


def _sym(symbol: str) -> str:
    return symbol.strip().upper()


def _find_open(items: list[dict], symbol: str) -> dict | None:
    for t in items:
        if t["symbol"] == symbol and t["status"] == "open":
            return t
    return None


def add(symbol: str, why: str, wrong_if: str, horizon_years: int, price: float) -> dict:
    """Add a thesis. If one is already open for the symbol, update it instead."""
    symbol = _sym(symbol)
    items = _load()
    t = _find_open(items, symbol)
    if t:
        t.update(why=why, wrong_if=wrong_if, horizon_years=horizon_years, price=price)
    else:
        t = {"symbol": symbol, "why": why, "wrong_if": wrong_if, "horizon_years": horizon_years,
             "price": price, "opened_at": date.today().isoformat(), "status": "open", "notes": []}
        items.append(t)
    store.write_json(FILE, items)
    return t


def get(symbol: str) -> dict | None:
    return _find_open(_load(), _sym(symbol))


def update(symbol: str, note: str | None = None, **fields) -> dict:
    symbol = _sym(symbol)
    items = _load()
    t = _find_open(items, symbol)
    if not t:
        raise ValueError(f"no open thesis for {symbol}")
    bad = set(fields) - set(EDITABLE)
    if bad:
        raise ValueError(f"cannot edit: {sorted(bad)}")
    t.update({k: v for k, v in fields.items() if v is not None})
    if note:
        t["notes"].append({"date": date.today().isoformat(), "text": note})
    store.write_json(FILE, items)
    return t


def close(symbol: str, outcome: str, sell_price: float) -> dict:
    symbol = _sym(symbol)
    items = _load()
    t = _find_open(items, symbol)
    if not t:
        raise ValueError(f"no open thesis for {symbol}")
    t.update(status="closed", outcome=outcome, sell_price=sell_price, closed_at=date.today().isoformat(),
             return_pct=round((sell_price / t["price"] - 1) * 100, 2) if t["price"] else None)
    store.write_json(FILE, items)
    return t


def list(open_only: bool = True) -> "list[dict]":  # noqa: A001
    return [t for t in _load() if not open_only or t["status"] == "open"]


def _args(prog: str, argv, **flags):
    p = argparse.ArgumentParser(prog=prog)
    for f, (required, typ) in flags.items():
        p.add_argument("--" + f.replace("_", "-"), required=required, type=typ, default=None)
    return p.parse_args(argv)


@command("thesis-add")
def _add(argv):
    a = _args("thesis-add", argv, symbol=(True, str), why=(True, str), wrong_if=(True, str),
              horizon_years=(True, int), price=(True, float))
    emit(add(a.symbol, a.why, a.wrong_if, a.horizon_years, a.price))


@command("thesis-show")
def _show(argv):
    a = _args("thesis-show", argv, symbol=(False, str))
    if a.symbol:
        t = get(a.symbol)
        if not t:
            fail(f"no open thesis for {_sym(a.symbol)}")
        emit(t)
    else:
        emit(list())


@command("thesis-update")
def _update(argv):
    a = _args("thesis-update", argv, symbol=(True, str), note=(False, str), why=(False, str),
              wrong_if=(False, str), horizon_years=(False, int), price=(False, float))
    try:
        emit(update(a.symbol, note=a.note, why=a.why, wrong_if=a.wrong_if,
                    horizon_years=a.horizon_years, price=a.price))
    except ValueError as e:
        fail(str(e))


@command("thesis-close")
def _close(argv):
    a = _args("thesis-close", argv, symbol=(True, str), outcome=(True, str), sell_price=(True, float))
    try:
        emit(close(a.symbol, a.outcome, a.sell_price))
    except ValueError as e:
        fail(str(e))


@command("thesis-list")
def _list(argv):
    p = argparse.ArgumentParser(prog="thesis-list")
    p.add_argument("--all", action="store_true")
    a = p.parse_args(argv)
    emit(list(open_only=not a.all))
