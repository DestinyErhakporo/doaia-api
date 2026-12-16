"""Predictable IDs. A counter per prefix keeps test output stable."""

from __future__ import annotations


class Sequence:
    def __init__(self) -> None:
        self._counts: dict[str, int] = {}

    def next(self, prefix: str, width: int = 12) -> str:
        count = self._counts.get(prefix, 0) + 1
        self._counts[prefix] = count
        return f"{prefix}_{count:0{width}d}"
