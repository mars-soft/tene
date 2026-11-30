#!/usr/bin/env bash
set -euo pipefail

python3 -m unittest discover -s tests -v

if command -v ruff >/dev/null 2>&1; then
  ruff check .
fi

if command -v node >/dev/null 2>&1; then
  node --check tene/assets/app.js
fi

if command -v shellcheck >/dev/null 2>&1; then
  shellcheck install.sh scripts/ci-local.sh scripts/ship/ship-steps.sh
fi
