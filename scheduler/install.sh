#!/bin/sh
# Install or remove the daily alerts job (launchd, Mon-Fri at rules alerts.time, IST machine clock).
# Usage: scheduler/install.sh [--dry-run] [--uninstall] [--time HH:MM]
# --dry-run prints the rendered plist and the launchctl commands without running anything.
set -eu

PROJECT=$(cd "$(dirname "$0")/.." && pwd)
LABEL=com.invest.alerts
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UV=$(command -v uv || true)
[ -n "$UV" ] || UV="$HOME/.local/bin/uv"
DRY=0; UNINSTALL=0; TIME=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --time) shift; TIME="$1" ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

if [ -z "$TIME" ]; then
  TIME=$(grep -E '^  time: ' "$PROJECT/knowledge/rules.md" | head -1 | sed -E 's/.*"([0-9]{1,2}:[0-9]{2})".*/\1/')
fi
case "$TIME" in
  [0-9]:[0-9][0-9]|[0-9][0-9]:[0-9][0-9]) ;;
  *) echo "bad alerts time: $TIME" >&2; exit 2 ;;
esac
HOUR=$((10#${TIME%%:*})); MIN=$((10#${TIME##*:}))

INTERVALS=""
for D in 1 2 3 4 5; do
  INTERVALS="$INTERVALS    <dict><key>Weekday</key><integer>$D</integer><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MIN</integer></dict>
"
done

render() {
  sed -e "s|__UV__|$UV|g" -e "s|__PROJECT__|$PROJECT|g" "$PROJECT/scheduler/$LABEL.plist.template" |
  INTS="$INTERVALS" awk '/^__INTERVALS__$/ { printf "%s", ENVIRON["INTS"]; next } { print }'
}

UID_N=$(id -u)
if [ "$UNINSTALL" = 1 ]; then
  CMDS="launchctl bootout gui/$UID_N/$LABEL
rm -f $PLIST"
  if [ "$DRY" = 1 ]; then echo "$CMDS"; exit 0; fi
  launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Removed $LABEL"
  exit 0
fi

CMDS="launchctl bootstrap gui/$UID_N $PLIST"
if [ "$DRY" = 1 ]; then
  echo "# plist -> $PLIST"
  render
  echo "# commands"
  echo "mkdir -p $PROJECT/data/logs $HOME/Library/LaunchAgents"
  echo "$CMDS"
  exit 0
fi
mkdir -p "$PROJECT/data/logs" "$HOME/Library/LaunchAgents"
render > "$PLIST"
launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID_N" "$PLIST"
echo "Installed $LABEL: Mon-Fri at $TIME. Log: $PROJECT/data/logs/alerts.log"
