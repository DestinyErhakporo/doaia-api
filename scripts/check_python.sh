#!/usr/bin/env bash
# Runs the same checks as CI for both Python packages. It fixes formatting and import order first,
# so commit the files it changes.
set -euo pipefail
cd "$(dirname "$0")/.."
. .venv/bin/activate

for package in mock-server sdk/python; do
  echo "== $package =="
  (
    cd "$package"
    ruff format .
    ruff check --fix .
    mypy src
    pytest -q
  )
done
echo "All Python checks passed."
