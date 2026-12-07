#!/usr/bin/env bash
# DOAIA Phase 1: contract clarifications, MIT license, SDK and mock-server skeletons,
# Python CI workflows, and a wording check. Run from the ROOT of your doaia-api repo.
# It works on a new branch called phase-1-foundations and leaves main alone.
set -euo pipefail
[ -d .git ] && [ -f docs.json ] && [ -f openapi/openapi.yaml ] || { echo "Run this from the root of the doaia-api repo." >&2; exit 1; }
if git show-ref --verify --quiet refs/heads/phase-1-foundations; then
  echo "A branch called phase-1-foundations already exists. Delete it or tell me." >&2; exit 1
fi

cat > /tmp/apply_phase1.py <<'PYEOF'
import sys, pathlib

CHECK_ONLY = "--check" in sys.argv

# Each entry: file -> list of (old, new). "old" must appear exactly once.
EDITS = {
 "openapi/openapi.yaml": [
  ("  title: DOAIA API\n  version: 1.0.0", "  title: DOAIA API\n  version: 1.1.0"),
  ("    - List endpoints use cursor pagination (`limit`, `cursor`).\n",
   "    - List endpoints use cursor pagination (`limit`, `cursor`).\n"
   "    - A request body can be at most 256 KB. A larger body returns `413 REQUEST_TOO_LARGE`.\n"
   "    - `400 INVALID_REQUEST` means the request itself is wrong: invalid JSON, a body that isn't an object,\n"
   "      a missing, unknown or wrongly typed top-level field, or a bad query parameter or cursor.\n"
   "    - `422 VALIDATION_ERROR` means the request is well formed but its content fails validation: the\n"
   "      `steps`, `outputs` or `input_schema` of a workflow, or the `input` of a run.\n"),
  ("            - INVALID_REQUEST\n            - UNAUTHENTICATED", "            - INVALID_REQUEST\n            - REQUEST_TOO_LARGE\n            - UNAUTHENTICATED"),
  ("    Unauthorized:\n      description: Missing or invalid credentials (`UNAUTHENTICATED`).",
   "    PayloadTooLarge:\n"
   "      description: The request body is larger than 256 KB (`REQUEST_TOO_LARGE`).\n"
   "      content:\n"
   "        application/json:\n"
   "          schema:\n"
   "            $ref: '#/components/schemas/ErrorResponse'\n"
   "          example:\n"
   "            error:\n"
   "              code: REQUEST_TOO_LARGE\n"
   "              message: The request body is larger than 256 KB.\n"
   "              request_id: req_01JXYZ136\n"
   "              details: []\n"
   "    Unauthorized:\n      description: Missing or invalid credentials (`UNAUTHENTICATED`)."),
  ("        '401':\n          $ref: '#/components/responses/Unauthorized'\n        '422':",
   "        '401':\n          $ref: '#/components/responses/Unauthorized'\n        '413':\n          $ref: '#/components/responses/PayloadTooLarge'\n        '422':"),
  ("        '409':\n          $ref: '#/components/responses/Conflict'\n        '422':\n          $ref: '#/components/responses/ValidationError'",
   "        '409':\n          $ref: '#/components/responses/Conflict'\n        '413':\n          $ref: '#/components/responses/PayloadTooLarge'\n        '422':\n          $ref: '#/components/responses/ValidationError'"),
  ("                      request_id: req_01JXYZ131\n                      details: []\n        '422':\n          $ref: '#/components/responses/ValidationError'",
   "                      request_id: req_01JXYZ131\n                      details: []\n        '413':\n          $ref: '#/components/responses/PayloadTooLarge'\n        '422':\n          $ref: '#/components/responses/ValidationError'"),
  ("        JSON Schema object describing the input a run must provide. The top-level `type` must be\n        `object`. Run input is limited to 256 KB.",
   "        JSON Schema object describing the input a run must provide. The top-level `type` must be\n"
   "        `object`. DOAIA checks only these keywords: `type`, `properties`, `required`, `enum`,\n"
   "        `minLength`, `maxLength`, `minimum` and `maximum`. A schema that uses any other keyword is\n"
   "        rejected with `422 VALIDATION_ERROR`, so no keyword is ever ignored silently. The whole\n"
   "        request body, including run input, can be at most 256 KB."),
  ("          description: Run input. Validated against the workflow's `input_schema`. Maximum 256 KB.",
   "          description: Run input. Validated against the workflow's `input_schema`. The whole request body can be at most 256 KB."),
  ("        Opaque cursor from the `next_cursor` field of a previous response. Omit to start from the\n        first page.",
   "        Opaque cursor from the `next_cursor` field of a previous response. Omit to start from the\n"
   "        first page. Don't build or change cursors, and keep the same filters while paging. A cursor\n"
   "        that is malformed, was changed, or doesn't match the filters returns `400 INVALID_REQUEST`."),
  ("        the same key with a different request returns `409 IDEMPOTENCY_CONFLICT`.",
   "        the same key with a different request returns `409 IDEMPOTENCY_CONFLICT`. Only run creation\n"
   "        accepts this header in v1. A key belongs to your account, and requests are compared by\n"
   "        method, path and body, so reusing a key for a different workflow also conflicts. If a second\n"
   "        request with the same key arrives while the first is still being processed, no second run is\n"
   "        created and the response is `409 IDEMPOTENCY_CONFLICT`, with a message saying the first\n"
   "        request is still in progress."),
  ("          description: Return only runs of this workflow.",
   "          description: Return only runs of this workflow. An ID that matches no workflow returns an empty page, not a 404."),
  ("      description: Rate limit exceeded (`RATE_LIMITED`).",
   "      description: >\n        Rate limit exceeded (`RATE_LIMITED`). The request was not processed, so it is safe to send\n        again after the `Retry-After` delay."),
  ("      description: Malformed request or invalid parameter (`INVALID_REQUEST`).",
   "      description: >\n        The request itself is wrong: invalid JSON, a body that isn't an object, a missing, unknown or\n        wrongly typed top-level field, or a bad query parameter or cursor (`INVALID_REQUEST`)."),
  ("      description: Workflow, step or input validation failed (`VALIDATION_ERROR`).",
   "      description: >\n        The request is well formed, but the workflow definition (`steps`, `outputs`, `input_schema`)\n        or the run `input` fails validation (`VALIDATION_ERROR`)."),
 ],
 "docs/reference/errors.mdx": [
  ("| `INVALID_REQUEST` | `400` | Malformed request or invalid parameter. |\n",
   "| `INVALID_REQUEST` | `400` | The request itself is wrong, for example invalid JSON or a bad parameter. |\n"
   "| `REQUEST_TOO_LARGE` | `413` | The request body is larger than 256 KB. |\n"),
  ("| `IDEMPOTENCY_CONFLICT` | `409` | The idempotency key was already used with a different request. |",
   "| `IDEMPOTENCY_CONFLICT` | `409` | The idempotency key was already used with a different request, or the first request with that key is still being processed. |"),
  ("## Handling errors\n",
   "## 400 or 422\n\n"
   "A `400` means the request itself is wrong: invalid JSON, a body that isn't an object, a missing, unknown or wrongly typed top-level field, or a bad query parameter or cursor. "
   "A `422` means the request is well formed but its content fails validation: the `steps`, `outputs` or `input_schema` of a workflow, or the `input` of a run. "
   "The `details` array names each field.\n\n"
   "## Handling errors\n"),
  ("- Do not retry `400`, `401`, `403`, `404` or `422` without changing the request.",
   "- Do not retry `400`, `401`, `403`, `404`, `413` or `422` without changing the request."),
  ("and `IDEMPOTENCY_CONFLICT` means use a new key.",
   "and `IDEMPOTENCY_CONFLICT` means the key was used with a different request, or the first request with that key hasn't finished. Use a new key for a different request, or check the original run."),
 ],
 "docs/reference/limits-and-retention.mdx": [
  ("| Workflow input | 256 KB |", "| Request body, including run input | 256 KB |"),
  ("A run that exceeds the run duration ends as `failed` with failure code `EXECUTION_TIMEOUT`.",
   "A run that exceeds the run duration ends as `failed` with failure code `EXECUTION_TIMEOUT`.\n\n"
   "A request body over 256 KB returns `413 REQUEST_TOO_LARGE`.\n\n"
   "The v1 contract doesn't say what happens when a run's final result goes over 1 MB, so don't rely on any particular behavior there."),
  ("The v1 contract does not specify numeric rate limits.",
   "A `429` means the request was not processed, so sending it again after the `Retry-After` delay is safe.\n\n"
   "The v1 contract does not specify numeric rate limits."),
 ],
 "docs/reference/pagination.mdx": [
  ("Treat cursors as opaque. Do not parse or build them, and keep the same filters while paging.",
   "Treat cursors as opaque. Do not parse or build them, and keep the same filters while paging. A cursor that is malformed, was changed, or doesn't match the current filters returns `400 INVALID_REQUEST`."),
 ],
 "docs/reference/versioning.mdx": [
  ("which the OpenAPI file declares as `1.0.0`.", "which the OpenAPI file declares as `1.1.0`. The [changelog](/docs/reference/changelog) lists what changed between versions."),
 ],
 "docs/concepts/execution-modes.mdx": [
  ("| Key older than 24 hours | The key has expired and is treated as new. |",
   "| Same key, first request still being processed | `409 IDEMPOTENCY_CONFLICT`. No second run is created. |\n"
   "| Key older than 24 hours | The key has expired and is treated as new. |"),
  ("Use a unique value per intended run, such as a UUID.",
   "Use a unique value per intended run, such as a UUID. A key belongs to your account, and a request is compared by its method, path and body, so using one key for two different workflows counts as a conflict. Only run creation accepts `Idempotency-Key` in v1."),
 ],
 "docs/concepts/workflows.mdx": [
  ("## Versioning\n\nNew workflows start",
   "## Input schema\n\n"
   "The input schema is a JSON Schema object. DOAIA checks only these keywords: `type`, `properties`, `required`, `enum`, `minLength`, `maxLength`, `minimum` and `maximum`. "
   "A schema that uses any other keyword is rejected with `422 VALIDATION_ERROR`, so nothing is silently ignored.\n\n"
   "## Versioning\n\nNew workflows start"),
 ],
 "docs/guides/create-a-workflow.mdx": [
  ("| `422` | The definition failed validation. | Read `error.details`, fix the named fields and resend. |",
   "| `413` | The body is larger than 256 KB. | Send less data. |\n"
   "| `422` | The definition failed validation. | Read `error.details`, fix the named fields and resend. |"),
 ],
 "docs/guides/run-a-workflow.mdx": [
  ("| `400` | Malformed request, or `wait_timeout_seconds` used with `async` or above 30. |\n",
   "| `400` | Malformed request, or `wait_timeout_seconds` used with `async` or above 30. |\n"
   "| `413` | The body is larger than 256 KB. |\n"),
  ("or the idempotency key was used with a different request (`IDEMPOTENCY_CONFLICT`). |",
   "or the idempotency key was used with a different request, or is still in use by a request that hasn't finished (`IDEMPOTENCY_CONFLICT`). |"),
 ],
 "docs/guides/inspect-a-run.mdx": [
  ("Both accept `status`, `created_after`, `created_before`, `limit` and `cursor`. See [Pagination](/docs/reference/pagination).",
   "Both accept `status`, `created_after`, `created_before`, `limit` and `cursor`. See [Pagination](/docs/reference/pagination). On `GET /v1/runs`, a `workflow_id` that matches no workflow returns an empty page."),
 ],
 "docs.json": [
  ('          "docs/reference/versioning"\n        ]', '          "docs/reference/versioning",\n          "docs/reference/changelog"\n        ]'),
 ],
 "docs/style-guide.mdx": [
  ("## Terminology\n",
   "## Wording\n\n"
   "Write the way you would explain the API to a colleague at the next desk.\n\n"
   "- Say what something does. Don't tell the reader it matters. Skip phrases like \"plays a vital role\", \"stands as\" and \"underscores\".\n"
   "- Cut filler connectors such as \"moreover\", \"furthermore\" and \"additionally\". When two sentences belong together, their order usually shows it.\n"
   "- Don't close a section by summing up what you just said.\n"
   "- Drop marketing adjectives like \"seamless\", \"robust\" and \"powerful\".\n"
   "- Be specific. A number, a field name or a status code beats \"various\" or \"a range of\".\n"
   "- Vary sentence length. A short sentence is fine, and so are contractions like \"doesn't\" and \"you'll\".\n"
   "- Use commas and periods instead of em dashes.\n"
   "- Go easy on bold text and bullet lists. A short paragraph is often clearer than a list of fragments.\n"
   "- Keep emoji out of pages, headings and commit messages.\n\n"
   "## Terminology\n"),
  ("4. Run the automated checks. They do not test wording, so a person still reads the page against this guide.",
   "4. Run the automated checks. The wording check catches a short list of filler phrases and em dashes, but it can't tell whether a page sounds natural.\n5. Read the page once, start to finish. If a sentence sounds like a brochure, rewrite it."),
 ],
 "docs/how-these-docs-are-built.mdx": [
  ("then scans the docs for links that do not resolve.",
   "then scans the docs for links that do not resolve. A small script also flags a short list of filler phrases and em dashes."),
  ("- They do not check wording, tone, or terminology. A person does that against the [style guide](/docs/style-guide).",
   "- They only catch a short list of filler phrases. They do not check tone or terminology, so a person reads each page against the [style guide](/docs/style-guide)."),
 ],
 ".github/workflows/validate.yml": [
  ("      - name: Check internal links\n        run: npx mint broken-links\n",
   "      - name: Check internal links\n        run: npx mint broken-links\n      - name: Check wording\n        run: python3 scripts/check_wording.py\n"),
 ],
 "README.md": [
  ("## Contributing", "## License\n\nMIT. See [LICENSE](LICENSE).\n\n## Contributing"),
 ],
}
APPENDS = {
 ".gitignore": ["", "# Python", "__pycache__/", "*.pyc", ".venv/", ".venv-lock/", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", "*.egg-info/", ".coverage", "htmlcov/"],
 ".mintignore": ["sdk/", "mock-server/", "examples/", "scripts/", "requirements/", "LICENSE"],
}

root = pathlib.Path(".")
problems, texts = [], {}
for f, pairs in EDITS.items():
    p = root / f
    if not p.exists():
        problems.append(f"missing file: {f}"); continue
    t = p.read_text(encoding="utf-8")
    for old, new in pairs:
        n = t.count(old)
        if n != 1:
            problems.append(f"{f}: expected one match, found {n}, for: {old[:70]!r}")
        else:
            t = t.replace(old, new)
    texts[f] = t
for f in APPENDS:
    if not (root / f).exists(): problems.append(f"missing file: {f}")
if problems:
    print("NOTHING CHANGED. Problems:")
    for x in problems: print(" -", x)
    sys.exit(1)
if CHECK_ONLY:
    print("All edit anchors found."); sys.exit(0)
for f, t in texts.items():
    (root / f).write_text(t, encoding="utf-8"); print("edited", f)
for f, lines in APPENDS.items():
    p = root / f; cur = p.read_text(encoding="utf-8"); have = set(cur.splitlines())
    add = [l for l in lines if l == "" or l not in have]
    if [l for l in add if l]:
        if not cur.endswith("\n"): cur += "\n"
        p.write_text(cur + "\n".join(add) + "\n", encoding="utf-8"); print("updated", f)
PYEOF

echo "Checking that every edit can be applied..."
python3 /tmp/apply_phase1.py --check

git checkout -b phase-1-foundations
echo "Applying edits..."
python3 /tmp/apply_phase1.py

echo "Adding new files..."
base64 -d <<'DOAIA_PAYLOAD' | tar xz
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
DOAIA_PAYLOAD
chmod +x scripts/*.sh

echo "Running the wording check..."
python3 scripts/check_wording.py || echo "The wording check found issues. Send me the lines above."

rm -f /tmp/apply_phase1.py -- "$0"
echo
echo "Phase 1 files are in place on branch phase-1-foundations."
echo "Next: bash scripts/make_lock.sh"
