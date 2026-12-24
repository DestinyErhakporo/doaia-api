#!/usr/bin/env bash
# DOAIA Phase 4: contract tests. Every response the OpenAPI file documents is produced by the
# mock and checked against the contract. Run from the ROOT of your doaia-api repo, on an
# up-to-date main. It works on a new branch called phase-4-contract-tests.
set -euo pipefail
[ -d .git ] && [ -f mock-server/src/doaia_mock/runs.py ] && [ -f scripts/make_lock.sh ] || { echo "Run this from the root of the doaia-api repo, after Phase 3 is merged." >&2; exit 1; }
if [ "$(git branch --show-current)" != "main" ]; then
  echo "Switch to main first: git checkout main && git pull" >&2; exit 1
fi
if git show-ref --verify --quiet refs/heads/phase-4-contract-tests; then
  echo "A branch called phase-4-contract-tests already exists. Delete it or tell me." >&2; exit 1
fi

cat > /tmp/apply_phase4.py <<'PYEOF'
import sys, pathlib
CHECK_ONLY = "--check" in sys.argv
EDITS = {
 "mock-server/pyproject.toml": [
  ('dev = ["pytest", "pytest-cov", "ruff", "mypy", "httpx"]',
   'dev = ["pytest", "pytest-cov", "ruff", "mypy", "httpx", "jsonschema", "referencing", "pyyaml"]'),
 ],
 "mock-server/README.md": [
  ("## How it's built\n",
   "## Contract tests\n\n"
   "`tests/contract/` checks the mock against `openapi/openapi.yaml`. There is a case for every response the contract "
   "documents. Each case makes the mock produce that response, then checks the status code, the body against the schema "
   "and the documented headers. `CONTRACT_COVERAGE.md` lists what is covered.\n\n"
   "That file is generated. Run `python scripts/contract_coverage.py` after the contract or the cases change. A test "
   "fails if the file is out of date.\n\n"
   "These tests show that the mock follows the contract. They say nothing about how a real DOAIA service would behave, "
   "because there isn't one.\n\n"
   "## How it's built\n"),
 ],
}
root = pathlib.Path("."); problems = []; texts = {}
for f, pairs in EDITS.items():
    p = root / f
    if not p.exists(): problems.append(f"missing file: {f}"); continue
    t = p.read_text(encoding="utf-8")
    for old, new in pairs:
        n = t.count(old)
        if n != 1: problems.append(f"{f}: expected one match, found {n}, for: {old[:60]!r}")
        else: t = t.replace(old, new)
    texts[f] = t
if problems:
    print("NOTHING CHANGED. Problems:"); [print(" -", x) for x in problems]; sys.exit(1)
if CHECK_ONLY: print("All edit anchors found."); sys.exit(0)
for f, t in texts.items():
    (root / f).write_text(t, encoding="utf-8"); print("edited", f)
PYEOF

python3 /tmp/apply_phase4.py --check
git checkout -b phase-4-contract-tests
python3 /tmp/apply_phase4.py

echo "Adding new files..."
base64 -d <<'DOAIA_PAYLOAD' | tar xz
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
DOAIA_PAYLOAD

rm -f /tmp/apply_phase4.py -- "$0"
echo
echo "Phase 4 files are in place on branch phase-4-contract-tests."
echo "The tests need three new packages, so rebuild the lock file first:"
echo "  bash scripts/make_lock.sh && bash scripts/dev_setup.sh && bash scripts/check_python.sh"
