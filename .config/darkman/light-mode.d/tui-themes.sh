#!/usr/bin/env bash
set -euo pipefail

# Ghostty (light:rainby-light,dark:rainby-dark), Yazi ([flavor] dark/light),
# and Zellij (theme_dark/theme_light) adapt automatically via portal color-scheme.

btop_cfg="$HOME/.config/btop/btop.conf"
if [[ -f "$btop_cfg" && ! -L "$btop_cfg" ]]; then
    sed -i 's|^color_theme[[:space:]]*=.*|color_theme = "rainby-light"|' "$btop_cfg"
    pkill -SIGUSR2 btop 2>/dev/null || true
fi
