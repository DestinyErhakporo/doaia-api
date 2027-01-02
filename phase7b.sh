#!/usr/bin/env bash
# DOAIA Phase 7b: six Python SDK guides (steps, waiting for runs, paging, errors, retries, testing).
# Run from the ROOT of your doaia-api repo, on an up-to-date main, after Phase 7a is merged.
# It works on a new branch called phase-7b-sdk-guides.
set -euo pipefail
[ -d .git ] && [ -f docs/python-sdk/reference.mdx ] && [ -f scripts/generate_sdk_reference.py ] || { echo "Run this from the root of the doaia-api repo, after Phase 7a is merged." >&2; exit 1; }
if [ "$(git branch --show-current)" != "main" ]; then
  echo "Switch to main first: git checkout main && git pull" >&2; exit 1
fi
if git show-ref --verify --quiet refs/heads/phase-7b-sdk-guides; then
  echo "A branch called phase-7b-sdk-guides already exists. Delete it or tell me." >&2; exit 1
fi

cat > /tmp/apply_phase7b.py <<'PYEOF'
import sys, pathlib
CHECK_ONLY = "--check" in sys.argv
EDITS = {
 "docs.json": [
  ('          "docs/python-sdk/configuration",\n          "docs/python-sdk/reference"',
   '          "docs/python-sdk/configuration",\n          "docs/python-sdk/write-steps",\n'
   '          "docs/python-sdk/wait-for-runs",\n          "docs/python-sdk/paging",\n'
   '          "docs/python-sdk/handle-errors",\n          "docs/python-sdk/retries-and-idempotency",\n'
   '          "docs/python-sdk/test-against-the-mock",\n          "docs/python-sdk/reference"'),
 ],
 "docs/python-sdk/overview.mdx": [
  ("- [Configure the client](/docs/python-sdk/configuration): API key, base URL, timeouts and retries.\n",
   "- [Configure the client](/docs/python-sdk/configuration): API key, base URL, timeouts and retries.\n"
   "- [Write workflow steps](/docs/python-sdk/write-steps): the step helpers and `ref()`.\n"
   "- [Wait for runs](/docs/python-sdk/wait-for-runs): sync and async runs, cancelling and retrying.\n"
   "- [Page through lists](/docs/python-sdk/paging): one page at a time, or everything.\n"
   "- [Handle errors](/docs/python-sdk/handle-errors): what the SDK raises, and why.\n"
   "- [Retries and idempotency](/docs/python-sdk/retries-and-idempotency): what gets repeated for you.\n"
   "- [Test against the mock](/docs/python-sdk/test-against-the-mock): make requests fail on purpose.\n"),
 ],
 "docs/python-sdk/quickstart.mdx": [
  ("- [Configure the client](/docs/python-sdk/configuration) to change the base URL, timeouts and retries.\n",
   "- [Configure the client](/docs/python-sdk/configuration) to change the base URL, timeouts and retries.\n"
   "- [Write workflow steps](/docs/python-sdk/write-steps) to build your own workflows.\n"
   "- [Wait for runs](/docs/python-sdk/wait-for-runs) for sync runs, cancelling and retrying.\n"
   "- [Handle errors](/docs/python-sdk/handle-errors) to catch what can go wrong.\n"),
 ],
 "docs/python-sdk/configuration.mdx": [
  ("The [reference](/docs/python-sdk/reference#doaiaclient) describes the waits and the idempotency key.",
   "[Retries and idempotency](/docs/python-sdk/retries-and-idempotency) explains the rules, the waits and the idempotency key."),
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

python3 /tmp/apply_phase7b.py --check
git checkout -b phase-7b-sdk-guides
python3 /tmp/apply_phase7b.py

echo "Adding new files..."
base64 -d <<'DOAIA_PAYLOAD' | tar xz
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
AA==
DOAIA_PAYLOAD

echo "Checking the wording and the generated reference..."
python3 scripts/check_wording.py
python3 scripts/generate_sdk_reference.py --check

rm -f /tmp/apply_phase7b.py -- "$0"
echo
echo "Phase 7b files are in place on branch phase-7b-sdk-guides."
echo "Next: npm run check"
