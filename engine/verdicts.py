"""Append-only verdict log."""
from datetime import date

from engine import store


def log(kind: str, symbol: str, verdict: str, price: float, extra: dict) -> None:
    store.append_jsonl("verdicts.jsonl", {
        "date": date.today().isoformat(),
        "kind": kind,
        "symbol": symbol,
        "verdict": verdict,
        "price": price,
        "extra": extra or {},
    })
