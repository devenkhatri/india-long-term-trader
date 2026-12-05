"""File storage under INVEST_DATA_DIR (default <project>/data)."""
import json
import os
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS = {
    "order_mode": "paper",
    "brief_time": "08:30",
}


def data_dir() -> Path:
    env = os.environ.get("INVEST_DATA_DIR")
    d = Path(env) if env else Path(__file__).resolve().parent.parent / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(name: str) -> Path:
    p = data_dir() / name
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def read_json(name: str, default: Any = None) -> Any:
    p = _path(name)
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(name: str, obj: Any) -> None:
    p = _path(name)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, default=str)
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def append_jsonl(name: str, obj: Any) -> None:
    with open(_path(name), "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")


def read_jsonl(name: str) -> list[dict]:
    p = _path(name)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def settings() -> dict:
    return {**DEFAULT_SETTINGS, **(read_json("settings.json", {}) or {})}
