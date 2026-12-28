#!/usr/bin/env bash
# DOAIA Phase 5b: the Python SDK client with all 12 operations.
# Run from the ROOT of your doaia-api repo, on an up-to-date main, after Phase 5a is merged.
# It works on a new branch called phase-5b-sdk-client.
set -euo pipefail
[ -d .git ] && [ -f sdk/python/src/doaia/errors.py ] && [ -f sdk/python/src/doaia/steps.py ] || { echo "Run this from the root of the doaia-api repo, after Phase 5a is merged." >&2; exit 1; }
if [ "$(git branch --show-current)" != "main" ]; then
  echo "Switch to main first: git checkout main && git pull" >&2; exit 1
fi
if git show-ref --verify --quiet refs/heads/phase-5b-sdk-client; then
  echo "A branch called phase-5b-sdk-client already exists. Delete it or tell me." >&2; exit 1
fi

cat > /tmp/apply_phase5b.py <<'PYEOF'
import sys, pathlib
CHECK_ONLY = "--check" in sys.argv
EDITS = {
 "sdk/python/README.md": [
  ("Status: in progress. The models, the exceptions and the step helpers exist. The client that sends requests comes next.",
   "Status: in progress. The client covers all 12 operations. Retries, waiting for a run to finish and "
   "paging helpers come next.\n\n"
   "## Try it\n\n"
   "Start the mock server in one terminal:\n\n"
   "```bash\npython -m doaia_mock --port 8000\n```\n\n"
   "Then, in another:\n\n"
   "```python\n"
   "from doaia import DoaiaClient\n\n"
   "client = DoaiaClient(api_key=\"local_test_key\", base_url=\"http://127.0.0.1:8000\")\n"
   "run = client.runs.create(\"wf_trim_text\", input={\"text\": \"  hello  \"}, mode=\"sync\")\n"
   "print(run.status)\n"
   "print(client.runs.results(run.id).result)\n"
   "```\n\n"
   "Without a `base_url`, the client points at the placeholder host `https://api.example.com`, "
   "which doesn't exist."),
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

python3 /tmp/apply_phase5b.py --check
git checkout -b phase-5b-sdk-client
python3 /tmp/apply_phase5b.py

echo "Adding new files..."
base64 -d <<'DOAIA_PAYLOAD' | tar xz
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
DOAIA_PAYLOAD

rm -f /tmp/apply_phase5b.py -- "$0"
echo
echo "Phase 5b files are in place on branch phase-5b-sdk-client."
echo "Next: bash scripts/dev_setup.sh && bash scripts/check_python.sh"
