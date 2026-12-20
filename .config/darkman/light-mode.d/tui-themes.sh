#!/usr/bin/env bash
set -euo pipefail

# Ghostty (light:rainby-light,dark:rainby-dark), Yazi ([flavor] dark/light),
# and Zellij (theme_dark/theme_light) adapt automatically via portal color-scheme.

btop_cfg="$HOME/.config/btop/btop.conf"
if [[ -f "$btop_cfg" && ! -L "$btop_cfg" ]]; then
    sed -i 's|^color_theme[[:space:]]*=.*|color_theme = "rainby-light"|' "$btop_cfg"
    pkill -SIGUSR2 btop 2>/dev/null || true
fi

cava_cfg="$HOME/.config/cava/config"
cava_theme="$HOME/.config/cava/themes/rainby-light"
if [[ -f "$cava_cfg" && ! -L "$cava_cfg" && -r "$cava_theme" ]]; then
    sed -i "s|^theme[[:space:]]*=.*|theme = 'rainby-light'|" "$cava_cfg"
    pkill -SIGUSR2 cava 2>/dev/null || true
fi
