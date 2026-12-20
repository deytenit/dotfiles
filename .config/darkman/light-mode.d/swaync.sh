#!/usr/bin/env bash
set -euo pipefail

swaync_dir="$HOME/.config/swaync"
theme_file="$swaync_dir/.theme.css"

if [[ -d "$swaync_dir" && ! -L "$swaync_dir" && ! -L "$theme_file" ]]; then
    cat > "${theme_file}.tmp" <<'EOF'
/*BEGIN_SWAYNC_THEME*/
@import url("./light.css");
/*END_SWAYNC_THEME*/
EOF
    mv -f "${theme_file}.tmp" "$theme_file"
fi

if command -v swaync-client >/dev/null 2>&1 && pgrep -x swaync >/dev/null 2>&1; then
    swaync-client -rs >/dev/null 2>&1 || true
fi
