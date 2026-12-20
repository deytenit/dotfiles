#!/usr/bin/env bash
set -euo pipefail

action="${1:-status}"

emit_dunst_status() {
  local paused count text alt class tooltip
  paused="$(dunstctl is-paused 2>/dev/null || echo false)"
  count="$(dunstctl count waiting 2>/dev/null || echo 0)"
  if [[ "$count" =~ ^[0-9]+$ ]] && (( count > 0 )); then
    text="$count"
    if [[ "$paused" == "true" ]]; then
      alt="dnd-notification"
      class="dnd-notification"
      tooltip="Do Not Disturb (${count} waiting)"
    else
      alt="notification"
      class="notification"
      tooltip="${count} waiting notifications"
    fi
  else
    text=""
    if [[ "$paused" == "true" ]]; then
      alt="dnd-none"
      class="dnd-none"
      tooltip="Do Not Disturb"
    else
      alt="none"
      class="none"
      tooltip="Notifications active"
    fi
  fi
  printf '{"text":"%s","alt":"%s","tooltip":"%s","class":"%s"}\n' "$text" "$alt" "$tooltip" "$class"
}

case "$action" in
  toggle)
    if command -v swaync-client >/dev/null 2>&1; then
      exec swaync-client -t -sw
    elif command -v dunstctl >/dev/null 2>&1; then
      exec dunstctl history-pop
    fi
    exit 0
    ;;
  dnd)
    if command -v swaync-client >/dev/null 2>&1; then
      exec swaync-client -d -sw
    elif command -v dunstctl >/dev/null 2>&1; then
      dunstctl set-paused toggle
      pkill -USR1 -f "waybar/scripts/custom-notification\.sh status" 2>/dev/null || true
    fi
    exit 0
    ;;
  status|*)
    if command -v swaync-client >/dev/null 2>&1; then
      exec swaync-client -swb
    elif command -v dunstctl >/dev/null 2>&1; then
      last=""
      refresh=0
      trap 'refresh=1' USR1
      while true; do
        current="$(emit_dunst_status)"
        if [[ "$current" != "$last" || "$refresh" -eq 1 ]]; then
          printf '%s\n' "$current"
          last="$current"
          refresh=0
        fi
        sleep 2 &
        wait "$!" 2>/dev/null || true
      done
    else
      printf '{"text":"","alt":"none","tooltip":"Notification daemon unavailable","class":"none"}\n'
    fi
    ;;
esac
