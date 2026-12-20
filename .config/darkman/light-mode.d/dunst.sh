#!/usr/bin/env bash
set -euo pipefail

dunst_dir="$HOME/.config/dunst"
src="$dunst_dir/rainby-light.conf"
dst_dir="$dunst_dir/dunstrc.d"
dst="$dst_dir/90-theme.conf"

if [[ -r "$src" && -d "$dunst_dir" && ! -L "$dunst_dir" && ! -L "$dst_dir" && ! -L "$dst" ]]; then
    mkdir -p "$dst_dir"
    cp -L "$src" "${dst}.tmp"
    mv -f "${dst}.tmp" "$dst"
fi

if pgrep -x dunst >/dev/null 2>&1 && command -v dunstctl >/dev/null 2>&1; then
    dunstctl reload >/dev/null 2>&1 || true
fi
