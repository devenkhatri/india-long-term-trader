"""PreToolUse hook for Write|Edit|MultiEdit|NotebookEdit|Bash.

Blocks (exit 2):
  1. file edits to the order-safety state: data/approved.json, data/brokers.json, data/settings.json,
     data/proposals.json, data/owner_prompt_used.json and anything under data/owner_prompts/
  2. Bash commands that write those paths (redirects, tee, sed -i, mv, cp, rm, python, ...)
  3. Bash commands that contain inline python importing the engine (`from engine import orders`)
  4. Bash commands that hit a broker order endpoint (Kite, Groww, Dhan, Upstox)
Allowed: the engine CLI, exactly `uv run python -m engine <command> ...` with no shell operators.
This is a speed bump, not a sandbox: see "Residual risk" in the order-desk SKILL.
Stdlib only (runs under `python -I`).
"""
import json
import os
import re
import sys
from pathlib import Path

PROTECTED = r"(brokers\.json|approved\.json|approved\.lock|settings\.json|proposals\.json|owner_prompt_used\.json|owner_prompts)"
PROTECTED_PATH_RE = re.compile(r"(^|/)data/" + PROTECTED + r"(/|$)")
PROTECTED_WORD_RE = re.compile(r"brokers\.json|approved\.(json|lock)|owner_prompt|proposals\.json|data/settings\.json"
                               r"|(^|[\s/'\"=])settings\.json", re.I)
WRITE_OP_RE = re.compile(
    r"(>|\btee\b|\bsed\b|\bperl\b|\bmv\b|\bcp\b|\brm\b|\binstall\b|\bln\b|\btruncate\b|\bdd\b|\btouch\b"
    r"|\bchmod\b|\bpython[0-9.]*\b|\bnode\b|\bruby\b|\bawk\b|\bjq\b.*(-i|>)|\bopen\(|write_text|write_json"
    r"|\bsqlite3?\b|\bbase64\b|\bxargs\b|\beval\b|\bsh\s+-c\b|\bbash\s+-c\b)", re.I)
INLINE_ENGINE_RE = re.compile(r"(from\s+engine|import\s+engine|engine\.(orders|store))", re.I)
BROKER_HOST_RE = re.compile(r"(kite\.trade|kite\.zerodha\.com|groww\.in|dhan\.co|upstox\.com)", re.I)
ORDER_PATH_RE = re.compile(r"/(v\d+/)?(orders?|gtt|basket|baskets|forever|super|trades?)([/?\s'\"]|$)", re.I)
ENGINE_CLI_RE = re.compile(r"^\s*(cd\s+[^;&|<>`$()\n]+&&\s*)?uv\s+run(\s+--project\s+\S+)?\s+python(\s+-I)?\s+-m\s+engine(\s+[^;&|<>`$()\n]*)?\s*$")


class Block(Exception):
    pass


def data_dir() -> Path:
    env = os.environ.get("INVEST_DATA_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "data"


def check_path(raw) -> None:
    if not isinstance(raw, str) or not raw:
        return
    p = os.path.normpath(raw)
    if PROTECTED_PATH_RE.search(p.replace(os.sep, "/")):
        raise Block(f"{raw} is order-safety state: only the engine CLI may change it")
    try:
        real = Path(raw).resolve()
        d = data_dir().resolve()
        rel = real.relative_to(d)
        if PROTECTED_PATH_RE.search("data/" + rel.as_posix()):
            raise Block(f"{raw} is order-safety state: only the engine CLI may change it")
    except ValueError:
        pass
    except OSError:
        pass


def check_bash(cmd) -> None:
    if not isinstance(cmd, str):
        raise Block("unreadable Bash command")
    if ENGINE_CLI_RE.match(cmd):
        return
    if BROKER_HOST_RE.search(cmd) and ORDER_PATH_RE.search(cmd):
        raise Block("Bash calls to broker order endpoints are not allowed: orders go through order-desk and the broker MCP tool")
    scan = re.sub(r"\d*>&\d+|\d*>\s*/dev/null", " ", cmd)  # harmless redirects
    if PROTECTED_WORD_RE.search(cmd) and WRITE_OP_RE.search(scan):
        raise Block("this command could change order-safety state (approved.json, settings.json, owner_prompts); use the engine CLI")
    if re.search(r"\bpython[0-9.]*\b", cmd) and INLINE_ENGINE_RE.search(cmd):
        raise Block("inline python must not import engine order code; use `uv run python -m engine <command>`")


def decide(event: dict) -> None:
    name = event.get("tool_name")
    ti = event.get("tool_input")
    if not isinstance(ti, dict):
        raise Block("unreadable tool input")
    if name == "Bash":
        check_bash(ti.get("command"))
    elif name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        for k in ("file_path", "notebook_path", "path"):
            check_path(ti.get(k))
    else:
        raise Block(f"unexpected tool {name!r}")


def main() -> int:
    try:
        event = json.loads(sys.stdin.read())
        if not isinstance(event, dict):
            raise ValueError
    except Exception:
        print("write guard: could not read the tool call; blocking to be safe", file=sys.stderr)
        return 2
    try:
        decide(event)
    except Block as b:
        print(f"Blocked by write guard: {b}", file=sys.stderr)
        return 2
    except BaseException as e:
        print(f"Blocked by write guard: internal error ({type(e).__name__}); failing closed", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
