#!/usr/bin/env bash
# Rainby screenshot helper: uses grimblast -> satty annotation when available,
# falling back cleanly to grimblast copysave or rofi screenshot menu.

set -euo pipefail

MODE="${1:-screen}"
OUT_DIR="${HOME}/Pictures/Screenshots"
mkdir -p "$OUT_DIR"
OUT_FILE="${OUT_DIR}/$(date +'%Y-%m-%d-%H%M%S.%3N.png')"

if command -v grimblast >/dev/null 2>&1 && command -v satty >/dev/null 2>&1; then
    tmpfile="$(mktemp --suffix=.png)"
    trap 'rm -f "$tmpfile"' EXIT
    if grimblast save "$MODE" "$tmpfile" && [[ -s "$tmpfile" ]]; then
        satty \
            --filename "$tmpfile" \
            --output-filename "$OUT_FILE" \
            --copy-command wl-copy \
            --early-exit
    fi
elif command -v grimblast >/dev/null 2>&1; then
    grimblast --notify copysave "$MODE" "$OUT_FILE"
elif [[ -x "${HOME}/.config/rofi/bin/screenshot" ]]; then
    exec bash "${HOME}/.config/rofi/bin/screenshot"
fi
