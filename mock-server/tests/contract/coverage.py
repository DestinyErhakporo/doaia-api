"""The coverage table kept in mock-server/CONTRACT_COVERAGE.md."""

from __future__ import annotations

from .cases import CASES, EXEMPT
from .oas import documented_pairs, operations

ORDER = [
    "listWorkflows",
    "createWorkflow",
    "getWorkflow",
    "updateWorkflow",
    "archiveWorkflow",
    "createRun",
    "listWorkflowRuns",
    "listRuns",
    "getRun",
    "getRunResults",
    "cancelRun",
    "retryRun",
]


def covered_pairs() -> set[tuple[str, int]]:
    return {(case.op, case.status) for case in CASES}


def missing_pairs() -> list[tuple[str, int]]:
    covered = covered_pairs()
    return [pair for pair in documented_pairs() if pair not in covered and pair not in EXEMPT]


def render_markdown() -> str:
    documented = documented_pairs()
    covered = covered_pairs()
    lines = [
        "# Contract coverage",
        "",
        "Every response the OpenAPI file documents has at least one test that makes the mock produce it and",
        "checks the status, the body and the documented headers against the contract.",
        "",
        "This file is generated. Run `python scripts/contract_coverage.py` after the contract or the cases",
        "change. A test fails if the file is out of date.",
        "",
        "| Operation | Method and path | Documented codes | Covered |",
        "| --- | --- | --- | --- |",
    ]
    ops = operations()
    for op_id in ORDER:
        method, path, _ = ops[op_id]
        codes = [code for name, code in documented if name == op_id]
        done = [code for code in codes if (op_id, code) in covered]
        lines.append(
            f"| `{op_id}` | `{method} {path}` | {', '.join(str(c) for c in codes)} | {len(done)} of {len(codes)} |"
        )
    total_done = len([pair for pair in documented if pair in covered])
    lines += [
        "",
        f"{total_done} of {len(documented)} documented responses are covered by {len(CASES)} cases.",
        "",
    ]
    if EXEMPT:
        lines += ["Not covered:", ""]
        lines += [f"- `{op}` {code}: {reason}" for (op, code), reason in sorted(EXEMPT.items())]
    else:
        lines += ["Nothing is left out on purpose.", ""]
    return "\n".join(lines).rstrip("\n") + "\n"
