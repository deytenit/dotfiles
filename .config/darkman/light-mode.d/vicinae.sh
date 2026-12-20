#!/usr/bin/env bash
set -euo pipefail

if command -v vicinae >/dev/null 2>&1; then
    vicinae theme set rainby-light >/dev/null 2>&1 || true
fi
