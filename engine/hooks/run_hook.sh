#!/bin/sh
# Fail-closed launcher for the Claude Code hooks. Usage: run_hook.sh gate|guard|prompt
#
# Claude Code only blocks a tool call on exit code 2; any other failure (uv not on PATH = 127,
# a Python crash = 1) lets the call through. This wrapper maps every outcome to 0 or 2:
#   python exit 0            -> exit 0 (allow)
#   python exit 2            -> exit 2 (the hook deliberately blocked; stderr says why)
#   anything else / no uv    -> fallback decision (below), never a bare non-zero code
#
# Fallback when the Python hook could not run (decided by a coarse, pure-sh name check on the
# stdin JSON; the authoritative decision is is_order_tool() in order_gate.py, and the sh pattern
# is a deliberate SUPERSET of it, pinned by a test):
#   gate   : exit 2 if tool_name is order-like (verb/noun words, or listed in data/brokers.json),
#            or the name cannot be read; exit 0 for other tools (a wrapper failure must not break
#            read-only MCP tools).
#   guard  : exit 2 if the raw stdin mentions protected state or a broker host or inline engine
#            python; else exit 0.
#   prompt : always exit 0 (exit 2 would erase the owner's message; with no recorded message
#            nothing can be approved, which is the safe side).
kind="$1"
root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
case "$kind" in
  gate) script=order_gate.py ;;
  guard) script=guard_writes.py ;;
  prompt) script=capture_prompt.py ;;
  *) echo "run_hook.sh: unknown hook kind" >&2; exit 2 ;;
esac
input=$(cat)

uvbin=$(command -v uv 2>/dev/null)
if [ -z "$uvbin" ] || [ ! -x "$uvbin" ]; then
  uvbin="$HOME/.local/bin/uv"
  [ -x "$uvbin" ] || uvbin=""
fi

rc=127
if [ -n "$uvbin" ] && [ -f "$root/engine/hooks/$script" ]; then
  printf '%s' "$input" | "$uvbin" run --project "$root" python -I "$root/engine/hooks/$script"
  rc=$?
fi
[ "$rc" -eq 0 ] && exit 0
[ "$rc" -eq 2 ] && [ "$kind" != prompt ] && exit 2

echo "hook wrapper: $script could not run (exit $rc, uv='${uvbin:-not found}')" >&2
case "$kind" in
  prompt) exit 0 ;;
  guard)
    if printf '%s' "$input" | grep -Eiq 'approved\.(json|lock)|settings\.json|proposals\.json|owner_prompt|kite\.trade|kite\.zerodha|groww\.in|dhan\.co|upstox\.com|from engine|import engine'; then
      echo "blocked (fail closed): the write guard could not run and this call touches protected state" >&2
      exit 2
    fi
    exit 0 ;;
  gate)
    name=$(printf '%s' "$input" | tr -d '\n' | sed -n 's/.*"tool_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
    if [ -z "$name" ]; then
      echo "blocked (fail closed): cannot read the tool name" >&2
      exit 2
    fi
    bare=${name#mcp__*__}
    lower=$(printf '%s' "$bare" | tr 'A-Z' 'a-z')
    dd="${INVEST_DATA_DIR:-$root/data}"
    if printf '%s' "$lower" | grep -Eq 'place|create|submit|modify|cancel|convert|buy|sell|exit|square|gtt|basket|execute|amend|invest|redeem|order'; then
      echo "blocked (fail closed): order-like tool '$name' and the order gate could not run" >&2
      exit 2
    fi
    if [ -f "$dd/brokers.json" ] && grep -Fqi "\"$bare\"" "$dd/brokers.json"; then
      echo "blocked (fail closed): '$name' is a registered order tool and the order gate could not run" >&2
      exit 2
    fi
    exit 0 ;;
esac
exit 2
