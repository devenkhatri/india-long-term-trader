"""Stock universe (Nifty 100, Nifty Midcap 150) read from knowledge/universe.md."""
import re
from datetime import date
from pathlib import Path

import yaml

from engine import rules

UNIVERSE_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "universe.md"
NAMES = ("nifty100", "midcap150")


def _block() -> dict:
    text = UNIVERSE_PATH.read_text(encoding="utf-8")
    m = re.search(r"```yaml\n(.*?)\n```", text, re.S)
    if not m:
        raise ValueError(f"no yaml block in {UNIVERSE_PATH}")
    return yaml.safe_load(m.group(1))["universe"]


def load(name: str) -> list[dict]:
    if name not in NAMES:
        raise ValueError(f"universe must be one of {NAMES}, got {name!r}")
    return [dict(r) for r in _block()[name]]


def as_of() -> date:
    v = _block()["as_of"]
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def age_days(today: date | None = None) -> int:
    return ((today or date.today()) - as_of()).days


def stale(today: date | None = None) -> bool:
    return age_days(today) > rules.get("universe.stale_days")
