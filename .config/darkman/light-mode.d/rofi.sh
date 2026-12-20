#!/usr/bin/env bash
set -euo pipefail

rofi_cfg_dir="$HOME/.config/rofi/config"
theme_file="$rofi_cfg_dir/.theme.rasi"

if [[ -d "$rofi_cfg_dir" && ! -L "$rofi_cfg_dir" && ! -L "$theme_file" ]]; then
    cat > "${theme_file}.tmp" <<'EOF'
/*BEGIN_ROFI_THEME*/
@import "./light.rasi"
/*END_ROFI_THEME*/
EOF
    mv -f "${theme_file}.tmp" "$theme_file"
fi
