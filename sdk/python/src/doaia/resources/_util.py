"""Small helpers shared by the resources."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote


def path_id(prefix: str, value: str, suffix: str = "") -> str:
    """Build a path such as /v1/runs/<id>/results, with the ID made safe for a URL."""
    return f"{prefix}/{quote(value, safe='')}{suffix}"


def query(**values: Any) -> dict[str, str]:
    """Turn keyword arguments into query parameters, leaving out the ones that are None."""
    found: dict[str, str] = {}
    for name, value in values.items():
        if value is None:
            continue
        found[name] = value.isoformat() if isinstance(value, datetime) else str(value)
    return found
