#!/usr/bin/env bash
set -euo pipefail

# Apply Rainby Dark CSS overrides for GTK3 (adw-gtk3-dark) & GTK4 (libadwaita)
for dir in "$HOME/.config/gtk-3.0" "$HOME/.config/gtk-4.0"; do
    if [[ -f "$dir/rainby-dark.css" && ! -L "$dir/gtk.css" ]]; then
        tmp="$dir/.gtk.css.tmp.$$"
        printf '@import url("./rainby-dark.css");\n' > "$tmp"
        mv -f "$tmp" "$dir/gtk.css"
    fi
done

command -v gsettings >/dev/null 2>&1 || exit 0

gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark'

if [[ -d /usr/share/themes/adw-gtk3-dark || -d "$HOME/.local/share/themes/adw-gtk3-dark" ]]; then
    gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3-dark'
else
    gsettings set org.gnome.desktop.interface gtk-theme 'Adwaita-dark'
fi
