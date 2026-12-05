"""Thresholds are read from the fenced yaml block in knowledge/rules.md."""
import re
from pathlib import Path
from typing import Any

import yaml

RULES_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "rules.md"
_cache: dict | None = None


def _load() -> dict:
    global _cache
    if _cache is None:
        text = RULES_PATH.read_text(encoding="utf-8")
        m = re.search(r"```yaml\n(.*?)\n```", text, re.S)
        if not m:
            raise ValueError(f"no yaml block in {RULES_PATH}")
        _cache = yaml.safe_load(m.group(1))
    return _cache


def get(key: str) -> Any:
    node: Any = _load()
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(key)
        node = node[part]
    return node
