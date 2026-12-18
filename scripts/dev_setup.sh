#!/usr/bin/env bash
# Sets up a local virtual environment with the exact versions CI uses.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
pip install --quiet -r requirements/dev.lock
pip install --quiet --no-deps -e sdk/python -e mock-server
echo "Ready. Run the checks with: bash scripts/check_python.sh"
