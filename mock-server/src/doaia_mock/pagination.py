"""Cursor pagination. A cursor is opaque to clients: it carries a position and the filters in use."""

from __future__ import annotations

import base64
import json
from typing import Protocol, TypeVar

from .errors import detail, invalid_request

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


class HasSeq(Protocol):
    seq: int


T = TypeVar("T", bound=HasSeq)


def encode_cursor(after: int, fingerprint: str) -> str:
    raw = json.dumps({"after": after, "filter": fingerprint}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str, fingerprint: str) -> int:
    problem = [detail("cursor", "The cursor is not valid. Start again without one.")]
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
    except ValueError:
        raise invalid_request("The cursor is not valid.", problem) from None
    after = data.get("after") if isinstance(data, dict) else None
    if not isinstance(after, int) or isinstance(after, bool):
        raise invalid_request("The cursor is not valid.", problem)
    if data.get("filter") != fingerprint:
        raise invalid_request(
            "The cursor doesn't match the filters of this request.",
            [detail("cursor", "Keep the same filters while paging.")],
        )
    return after


def paginate(
    items: list[T], limit: int, cursor: str | None, fingerprint: str
) -> tuple[list[T], str | None, bool]:
    """Take newest-first items and return one page, the next cursor, and whether more remain."""
    if cursor is not None:
        after = decode_cursor(cursor, fingerprint)
        items = [item for item in items if item.seq < after]
    page = items[:limit]
    has_more = len(items) > limit
    next_cursor = encode_cursor(page[-1].seq, fingerprint) if has_more else None
    return page, next_cursor, has_more
