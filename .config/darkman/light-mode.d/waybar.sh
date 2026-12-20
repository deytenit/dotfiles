#!/usr/bin/env bash
set -euo pipefail

waybar_dir="$HOME/.config/waybar"
theme_file="$waybar_dir/.theme.css"

if [[ -d "$waybar_dir" && ! -L "$waybar_dir" && ! -L "$theme_file" ]]; then
    cat > "${theme_file}.tmp" <<'EOF'
/*BEGIN_WAYBAR_THEME*/
@import url("./light.css");
/*END_WAYBAR_THEME*/
EOF
    mv -f "${theme_file}.tmp" "$theme_file"
fi

pkill -SIGUSR2 waybar 2>/dev/null || true
pkill -RTMIN+9 waybar 2>/dev/null || true
