#!/usr/bin/env bash
set -euo pipefail

qt6ct_cfg="$HOME/.config/qt6ct/qt6ct.conf"
scheme_path="$HOME/.config/qt6ct/colors/rainby-light.conf"

if [[ -f "$qt6ct_cfg" && ! -L "$qt6ct_cfg" && -e "$scheme_path" ]]; then
    if grep -q '^color_scheme_path=' "$qt6ct_cfg"; then
        sed -i "s|^color_scheme_path=.*|color_scheme_path=${scheme_path}|" "$qt6ct_cfg"
    else
        printf '\ncolor_scheme_path=%s\n' "$scheme_path" >> "$qt6ct_cfg"
    fi
fi

# Optional Kvantum hook: apply matching Rainby theme if installed
if command -v kvantummanager >/dev/null 2>&1; then
    if [[ -d /usr/share/Kvantum/rainby-light || -d "$HOME/.config/Kvantum/rainby-light" ]]; then
        kvantummanager --set rainby-light >/dev/null 2>&1 || true
    fi
fi
