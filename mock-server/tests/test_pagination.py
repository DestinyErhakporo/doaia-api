from dataclasses import dataclass

from doaia_mock.errors import ApiError
from doaia_mock.pagination import decode_cursor, encode_cursor, paginate


@dataclass
class Item:
    seq: int


def items() -> list[Item]:
    return [Item(seq) for seq in range(5, 0, -1)]


def bad_cursor(cursor: str, fingerprint: str = "f") -> ApiError:
    try:
        decode_cursor(cursor, fingerprint)
    except ApiError as error:
        assert error.status == 400
        return error
    raise AssertionError("expected a 400")


def test_cursor_round_trip() -> None:
    assert decode_cursor(encode_cursor(7, "f"), "f") == 7


def test_walk_every_page() -> None:
    seen: list[int] = []
    cursor = None
    while True:
        page, cursor, more = paginate(items(), 2, cursor, "f")
        seen += [item.seq for item in page]
        if not more:
            break
    assert seen == [5, 4, 3, 2, 1]
    assert cursor is None


def test_exact_fit_has_no_more() -> None:
    page, cursor, more = paginate(items(), 5, None, "f")
    assert len(page) == 5 and cursor is None and more is False


def test_garbage_and_tampered_cursors() -> None:
    bad_cursor("not-a-cursor!")
    bad_cursor("e30")  # decodes to {}
    bad_cursor(encode_cursor(3, "other"))


def test_cursor_must_match_filters() -> None:
    error = bad_cursor(encode_cursor(3, "custom|active"), "all|active")
    assert "filters" in error.message
