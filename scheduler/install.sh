#!/bin/sh
# Install or remove the launchd jobs (Mon-Fri, IST machine clock).
#   alerts: rules alerts.time          brief (with --brief): settings.json brief_time, default 08:30
# Usage: scheduler/install.sh [--dry-run] [--uninstall] [--time HH:MM] [--brief]
# --dry-run prints the rendered plists and the launchctl commands without running anything.
# --uninstall removes both jobs.
set -eu

PROJECT=$(cd "$(dirname "$0")/.." && pwd)
UV=$(command -v uv || true)
[ -n "$UV" ] || UV="$HOME/.local/bin/uv"
DRY=0; UNINSTALL=0; TIME=""; BRIEF=0
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --brief) BRIEF=1 ;;
    --time) shift; TIME="$1" ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

AGENTS="$HOME/Library/LaunchAgents"
UID_N=$(id -u)

if [ "$UNINSTALL" = 1 ]; then
  for L in com.invest.alerts com.invest.brief; do
    if [ "$DRY" = 1 ]; then
      echo "launchctl bootout gui/$UID_N/$L"
      echo "rm -f $AGENTS/$L.plist"
    else
      launchctl bootout "gui/$UID_N/$L" 2>/dev/null || true
      rm -f "$AGENTS/$L.plist"
      echo "Removed $L"
    fi
  done
  exit 0
fi

check_time() {
  case "$1" in
    [0-9]:[0-9][0-9]|[0-9][0-9]:[0-9][0-9]) ;;
    *) echo "bad $2 time: $1" >&2; exit 2 ;;
  esac
}

# render LABEL HH:MM
render() {
  H=$((10#${2%%:*})); M=$((10#${2##*:}))
  INTS=""
  for D in 1 2 3 4 5; do
    INTS="$INTS    <dict><key>Weekday</key><integer>$D</integer><key>Hour</key><integer>$H</integer><key>Minute</key><integer>$M</integer></dict>
"
  done
  sed -e "s|__UV__|$UV|g" -e "s|__PROJECT__|$PROJECT|g" "$PROJECT/scheduler/$1.plist.template" |
  INTS="$INTS" awk '/^__INTERVALS__$/ { printf "%s", ENVIRON["INTS"]; next } { print }'
}

# install LABEL HH:MM LOGNAME
install_job() {
  L=$1; T=$2
  if [ "$DRY" = 1 ]; then
    echo "# plist -> $AGENTS/$L.plist"
    render "$L" "$T"
    echo "# commands"
    echo "mkdir -p $PROJECT/data/logs $AGENTS"
    echo "launchctl bootstrap gui/$UID_N $AGENTS/$L.plist"
    return
  fi
  mkdir -p "$PROJECT/data/logs" "$AGENTS"
  render "$L" "$T" > "$AGENTS/$L.plist"
  launchctl bootout "gui/$UID_N/$L" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_N" "$AGENTS/$L.plist"
  echo "Installed $L: Mon-Fri at $T. Log: $PROJECT/data/logs/${L#com.invest.}.log"
}

if [ -z "$TIME" ]; then
  TIME=$(grep -E '^  time: ' "$PROJECT/knowledge/rules.md" | head -1 | sed -E 's/.*"([0-9]{1,2}:[0-9]{2})".*/\1/')
fi
check_time "$TIME" alerts
install_job com.invest.alerts "$TIME"

if [ "$BRIEF" = 1 ]; then
  BT=$("$UV" run --project "$PROJECT" python -m engine brief-time 2>/dev/null |
    sed -nE 's/.*"brief_time": *"([0-9]{1,2}:[0-9]{2})".*/\1/p' | head -1 || true)
  [ -n "$BT" ] || BT="08:30"
  check_time "$BT" brief
  install_job com.invest.brief "$BT"
fi
