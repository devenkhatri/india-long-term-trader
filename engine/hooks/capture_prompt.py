"""UserPromptSubmit hook: records the owner's latest typed message.

Writes data/owner_prompts/last.json = {id, text, ts, session_id} atomically. This hook is the
ONLY writer of that file. engine.orders.approve() and set_mode("live") read it, so an approval
can only come from something the owner actually typed. Stdlib only (runs under `python -I`).
Always exits 0: exit 2 from a UserPromptSubmit hook would block and erase the owner's message.
"""
import json
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


def data_dir() -> Path:
    env = os.environ.get("INVEST_DATA_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "data"


def write_last_prompt(d: Path, text: str, session_id, ts: str | None = None) -> dict:
    out = d / "owner_prompts"
    out.mkdir(parents=True, exist_ok=True)
    rec = {"id": uuid.uuid4().hex, "text": text,
           "ts": ts or datetime.now(timezone.utc).isoformat(), "session_id": session_id}
    fd, tmp = tempfile.mkstemp(dir=out, prefix="last.json.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False)
        os.replace(tmp, out / "last.json")
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return rec


def main() -> int:
    try:
        event = json.loads(sys.stdin.read())
        text = event.get("prompt")
        if isinstance(text, str):
            write_last_prompt(data_dir(), text, event.get("session_id"))
    except Exception as e:
        print(f"capture_prompt: could not record the prompt ({type(e).__name__}); approvals will fail safe",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
