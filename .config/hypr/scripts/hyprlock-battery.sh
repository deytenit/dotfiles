#!/usr/bin/env bash
# Hyprlock battery status label helper (silent on desktops without a battery)

set -euo pipefail

bat=""
for candidate in /sys/class/power_supply/BAT*; do
    if [[ -d "$candidate" && -r "$candidate/capacity" ]]; then
        bat="$candidate"
        break
    fi
done

[[ -n "$bat" ]] || exit 0

capacity="$(<"$bat/capacity")"
status="Unknown"
[[ -r "$bat/status" ]] && status="$(<"$bat/status")"

if [[ "$status" == "Charging" ]]; then
    icon="󰂄"
elif [[ "$status" == "Full" || "$capacity" -ge 95 ]]; then
    icon="󰁹"
elif (( capacity >= 80 )); then
    icon="󰂁"
elif (( capacity >= 60 )); then
    icon="󰁿"
elif (( capacity >= 40 )); then
    icon="󰁽"
elif (( capacity >= 20 )); then
    icon="󰁻"
else
    icon="󰂃"
fi

printf '%s %s%%\n' "$icon" "$capacity"
