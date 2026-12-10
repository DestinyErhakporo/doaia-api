#!/usr/bin/env bash
# Builds requirements/dev.lock: the exact versions CI installs.
# Run it again whenever a dependency changes, then commit the result.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 --version
rm -rf .venv-lock
python3 -m venv .venv-lock
. .venv-lock/bin/activate
python -m pip install --upgrade pip
pip install -e "sdk/python[dev]" -e "mock-server[dev]"
mkdir -p requirements
pip freeze --exclude-editable > requirements/dev.lock
deactivate
rm -rf .venv-lock

echo "Wrote requirements/dev.lock with $(wc -l < requirements/dev.lock) packages. Commit it."
