#!/usr/bin/env bash
set -euo pipefail

# Launch a floating Rainby TUI inside Ghostty with graceful fallbacks.
# Usage: launch-tui.sh <primary-tui> [fallback1] [fallback2...]
primary="${1:-}"
shift || true

is_gui_app() {
  case "$1" in
    pavucontrol|pwvucontrol|blueman-manager|nm-connection-editor)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

run_candidate() {
  local cmd="$1"
  command -v "$cmd" >/dev/null 2>&1 || return 1
  if is_gui_app "$cmd"; then
    exec "$cmd"
  elif command -v ghostty >/dev/null 2>&1; then
    exec ghostty --class=com.rainby.tui-float -e "$cmd"
  elif [[ -n "${TERMINAL:-}" ]] && command -v "$TERMINAL" >/dev/null 2>&1; then
    exec "$TERMINAL" -e "$cmd"
  fi
  return 1
}

if [[ -n "$primary" ]]; then
  run_candidate "$primary" || true
fi

for fallback in "$@"; do
  run_candidate "$fallback" || true
done

exit 0
