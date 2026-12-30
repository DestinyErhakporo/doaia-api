"""Small helpers shared by the resources."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from typing import Any, TypeVar
from urllib.parse import quote

from ..errors import DoaiaError
from ..models.common import Pagination

T = TypeVar("T")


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


def paginate(fetch: Callable[[str | None], tuple[Sequence[T], Pagination]]) -> Iterator[T]:
    """Walk every page of a list, yielding the items one by one.

    `fetch` takes a cursor (None for the first page) and returns that page's items and its
    pagination details. Pages are requested one at a time, as the caller asks for more items.
    """
    cursor: str | None = None
    while True:
        items, pagination = fetch(cursor)
        yield from items
        if not pagination.has_more:
            return
        if pagination.next_cursor is None or pagination.next_cursor == cursor:
            raise DoaiaError("The server said there are more pages but gave no new cursor.")
        cursor = pagination.next_cursor
