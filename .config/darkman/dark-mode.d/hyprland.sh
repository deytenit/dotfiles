#!/usr/bin/env bash
set -euo pipefail

hypr_dir="$HOME/.config/hypr"

if [[ -d "$hypr_dir" && ! -L "$hypr_dir" ]]; then
    if [[ -r "$hypr_dir/rainby-dark.lua" && ! -L "$hypr_dir/.theme.lua" ]]; then
        cp -L "$hypr_dir/rainby-dark.lua" "$hypr_dir/.theme.lua.tmp"
        mv -f "$hypr_dir/.theme.lua.tmp" "$hypr_dir/.theme.lua"
    fi
    if [[ -r "$hypr_dir/rainby-dark.conf" && ! -L "$hypr_dir/.theme.conf" ]]; then
        cp -L "$hypr_dir/rainby-dark.conf" "$hypr_dir/.theme.conf.tmp"
        mv -f "$hypr_dir/.theme.conf.tmp" "$hypr_dir/.theme.conf"
    fi
fi

command -v hyprctl >/dev/null 2>&1 || exit 0

if [[ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
    for sock in "${XDG_RUNTIME_DIR:-/run/user/${UID}}/hypr"/*/.socket.sock; do
        if [[ -S "$sock" ]]; then
            HYPRLAND_INSTANCE_SIGNATURE="$(basename "$(dirname "$sock")")"
            export HYPRLAND_INSTANCE_SIGNATURE
            break
        fi
    done
fi

[[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] || exit 0

hyprctl keyword general:col.active_border "rgba(5F9EFBFF) rgba(837FFAFF) 45deg" >/dev/null 2>&1 || true
hyprctl keyword general:col.inactive_border "rgba(4F4F4FCC)" >/dev/null 2>&1 || true
hyprctl keyword decoration:glow:color "rgba(5F9EFB99) rgba(837FFA99) 45deg" >/dev/null 2>&1 || true
hyprctl keyword decoration:shadow:color "rgba(262626CC)" >/dev/null 2>&1 || true
