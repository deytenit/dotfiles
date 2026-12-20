#!/usr/bin/env bash
set -euo pipefail

qt6ct_cfg="$HOME/.config/qt6ct/qt6ct.conf"
scheme_path="$HOME/.config/qt6ct/colors/rainby-dark.conf"

if [[ -f "$qt6ct_cfg" && ! -L "$qt6ct_cfg" && -e "$scheme_path" ]]; then
    if grep -q '^color_scheme_path=' "$qt6ct_cfg"; then
        sed -i "s|^color_scheme_path=.*|color_scheme_path=${scheme_path}|" "$qt6ct_cfg"
    else
        printf '\ncolor_scheme_path=%s\n' "$scheme_path" >> "$qt6ct_cfg"
    fi
fi

# Optional Kvantum hook: apply matching Rainby theme if installed
if command -v kvantummanager >/dev/null 2>&1; then
    if [[ -d /usr/share/Kvantum/rainby-dark || -d "$HOME/.config/Kvantum/rainby-dark" ]]; then
        kvantummanager --set rainby-dark >/dev/null 2>&1 || true
    fi
fi
