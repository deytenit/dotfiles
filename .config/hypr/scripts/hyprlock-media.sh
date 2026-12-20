#!/usr/bin/env bash
# Hyprlock MPRIS now-playing label helper (silent when nothing is playing)

set -euo pipefail

command -v playerctl >/dev/null 2>&1 || exit 0

status="$(playerctl status 2>/dev/null || true)"
case "$status" in
    Playing) icon="󰎈" ;;
    Paused)  icon="󰏤" ;;
    *)       exit 0 ;;
esac

title="$(playerctl metadata --format '{{title}}' 2>/dev/null || true)"
artist="$(playerctl metadata --format '{{artist}}' 2>/dev/null || true)"

[[ -n "$title" ]] || exit 0

if [[ -n "$artist" ]]; then
    text="${artist} — ${title}"
else
    text="${title}"
fi

# Truncate long metadata to keep the lockscreen pill tidy
if (( ${#text} > 54 )); then
    text="${text:0:53}…"
fi

# Escape Pango markup characters
text="${text//&/&amp;}"
text="${text//</&lt;}"
text="${text//>/&gt;}"

printf '%s  %s\n' "$icon" "$text"
