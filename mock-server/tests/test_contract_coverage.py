from pathlib import Path

from .contract.coverage import render_markdown

COVERAGE_FILE = Path(__file__).resolve().parents[1] / "CONTRACT_COVERAGE.md"


def test_the_coverage_table_is_up_to_date() -> None:
    assert COVERAGE_FILE.read_text(encoding="utf-8") == render_markdown(), (
        "CONTRACT_COVERAGE.md is out of date. Run: python scripts/contract_coverage.py"
    )
