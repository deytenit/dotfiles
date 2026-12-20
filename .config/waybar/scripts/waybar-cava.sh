#!/usr/bin/env bash
set -euo pipefail

# Lightweight Cava audio visualizer for Waybar (Arch Waybar lacks built-in libcava)
command -v cava >/dev/null 2>&1 || exit 0

config_file="$(mktemp --tmpdir waybar-cava.XXXXXX.conf)"
cleanup() {
  rm -f "$config_file"
}
trap cleanup EXIT INT TERM

cat >"$config_file" <<'EOF'
[general]
framerate = 30
bars = 8
sleep_timer = 2

[input]
method = pipewire
source = auto

[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 7
channels = mono

[smoothing]
monstercat = 1
waves = 0
EOF

bars=(▁ ▂ ▃ ▄ ▅ ▆ ▇ █)
silent=1

cava -p "$config_file" 2>/dev/null | while IFS= read -r line; do
  IFS=';' read -r -a values <<<"$line"
  output=""
  active=0
  for val in "${values[@]}"; do
    [[ -z "$val" ]] && continue
    if (( val > 0 )); then
      active=1
    fi
    if (( val < 0 )); then
      val=0
    elif (( val > 7 )); then
      val=7
    fi
    output+="${bars[$val]}"
  done

  if (( active == 0 )); then
    if (( silent == 0 )); then
      printf '\n'
      silent=1
    fi
  else
    printf '%s\n' "$output"
    silent=0
  fi
done
