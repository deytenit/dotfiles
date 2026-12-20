#!/usr/bin/env bash
set -euo pipefail

swayosd_dir="$HOME/.config/swayosd"
theme_file="$swayosd_dir/.theme.css"

if [[ -d "$swayosd_dir" && ! -L "$swayosd_dir" && ! -L "$theme_file" ]]; then
    cat > "${theme_file}.tmp" <<'EOF'
/*BEGIN_SWAYOSD_THEME*/
@import url("./light.css");
/*END_SWAYOSD_THEME*/
EOF
    mv -f "${theme_file}.tmp" "$theme_file"
fi

if pgrep -x swayosd-server >/dev/null 2>&1 && command -v swayosd-server >/dev/null 2>&1; then
    pkill -x swayosd-server 2>/dev/null || true
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        pgrep -x swayosd-server >/dev/null 2>&1 || break
        sleep 0.1
    done
    setsid -f swayosd-server >/dev/null 2>&1 </dev/null
fi
