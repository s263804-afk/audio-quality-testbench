#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  "${AQT_PYTHON:-python3.12}" -m venv .venv
fi
exec .venv/bin/python scripts/tasks.py setup
