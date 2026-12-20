#!/usr/bin/env bash
set -euo pipefail

# Apply Rainby Light CSS overrides for GTK3 (adw-gtk3) & GTK4 (libadwaita)
for dir in "$HOME/.config/gtk-3.0" "$HOME/.config/gtk-4.0"; do
    if [[ -f "$dir/rainby-light.css" && ! -L "$dir/gtk.css" ]]; then
        tmp="$dir/.gtk.css.tmp.$$"
        printf '@import url("./rainby-light.css");\n' > "$tmp"
        mv -f "$tmp" "$dir/gtk.css"
    fi
done

command -v gsettings >/dev/null 2>&1 || exit 0

gsettings set org.gnome.desktop.interface color-scheme 'prefer-light'

if [[ -d /usr/share/themes/adw-gtk3 || -d "$HOME/.local/share/themes/adw-gtk3" ]]; then
    gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3'
else
    gsettings set org.gnome.desktop.interface gtk-theme 'Adwaita'
fi
