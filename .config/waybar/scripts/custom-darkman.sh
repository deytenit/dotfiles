#!/usr/bin/env bash
set -euo pipefail

mode="dark"
if command -v darkman >/dev/null 2>&1; then
  mode="$(darkman get 2>/dev/null || echo dark)"
fi

if [[ "$mode" == "light" ]]; then
  printf '{"text":"","tooltip":"Theme: Light (click to toggle)","class":"light"}\n'
else
  printf '{"text":"","tooltip":"Theme: Dark (click to toggle)","class":"dark"}\n'
fi
