"""Rewrites mock-server/CONTRACT_COVERAGE.md from the OpenAPI file and the contract test cases."""

import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "mock-server"
sys.path[:0] = [str(root), str(root / "src")]

from tests.contract.coverage import render_markdown  # noqa: E402

target = root / "CONTRACT_COVERAGE.md"
target.write_text(render_markdown(), encoding="utf-8")
print(f"Wrote {target}")
