#!/bin/sh
# Run the read-only morning brief headlessly and notify. Usage: scheduler/brief.sh [--dry-run]
# --dry-run prints the exact command instead of running it.
# Allowed tools: engine CLI, web search/fetch, Read. No order tools, no Write/Edit, no broker tools.
set -eu

PROJECT=$(cd "$(dirname "$0")/.." && pwd)
CLAUDE=$(command -v claude || true)
[ -n "$CLAUDE" ] || CLAUDE="$HOME/.local/bin/claude"
UV=$(command -v uv || true)
[ -n "$UV" ] || UV="$HOME/.local/bin/uv"
ALLOWED="Bash(uv run python -m engine *),WebSearch,WebFetch,Read"

if [ "${1:-}" = "--dry-run" ]; then
  echo "cd $PROJECT"
  echo "PATH=$(dirname "$UV"):\$PATH  # uv: $UV"
  echo "$CLAUDE -p \"/morning-brief\" --allowedTools \"$ALLOWED\" > $PROJECT/data/briefs/$(date +%Y-%m-%d).md"
  exit 0
fi

cd "$PROJECT"
PATH="$(dirname "$UV"):$PATH"
export PATH
mkdir -p data/briefs data/logs
OUT="data/briefs/$(date +%Y-%m-%d).md"
if "$CLAUDE" -p "/morning-brief" --allowedTools "$ALLOWED" > "$OUT"; then
  TITLE="Morning brief ready"
  BODY=$(head -c 160 "$OUT" | tr '\n' ' ')
else
  TITLE="Morning brief failed"
  BODY="See data/logs/brief.log"
fi
# Text goes in as separate arguments; never interpolated into the AppleScript source.
osascript -e 'on run argv
display notification (item 2 of argv) with title (item 1 of argv)
end run' "$TITLE" "$BODY" || true
