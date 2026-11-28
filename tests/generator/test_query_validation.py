from __future__ import annotations

from typing import Any

import pytest

from config import settings
from src.generator.errors import (
    InvalidPageRangeError,
    InvalidQueryError,
    PageRangeError,
    UnsupportedRequestError,
)
from src.generator.schemas import ParsedQuery
from src.generator.validators import (
    resolve_page_range,
    validate_parsed_query,
    validate_query,
)


def parsed(
    intent: str = "summarize",
    title: str | None = "Book",
    start: Any = None,
    end: Any = None,
    reason: str | None = None,
) -> ParsedQuery:
    return ParsedQuery(
        intent=intent,
        book_title=title,
        start_page=start,
        end_page=end,
        unsupported_reason=reason,
    )


@pytest.mark.parametrize("bad", [None, "", "   ", 123, [], True])
def test_validate_query_rejects_bad_input(bad: object) -> None:
    with pytest.raises(InvalidQueryError):
        validate_query(bad)


def test_validate_query_limits_and_strips(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "QUERY_MAX_CHARS", 10)
    assert validate_query(" 1234567890 ") == "1234567890"
    with pytest.raises(InvalidQueryError):
        validate_query("12345678901")


@pytest.mark.parametrize("bad", [0, -5, 1.5, "7", True])
def test_validate_parsed_query_rejects_bad_pages(bad: Any) -> None:
    with pytest.raises(InvalidPageRangeError):
        validate_parsed_query(parsed(start=bad))


def test_validate_parsed_query_rejects_reversed_range() -> None:
    with pytest.raises(InvalidPageRangeError):
        validate_parsed_query(parsed(start=8, end=7))


def test_validate_parsed_query_rejects_unsupported_and_missing_title() -> None:
    with pytest.raises(UnsupportedRequestError) as exc_info:
        validate_parsed_query(parsed(intent="unsupported", reason="chapter 3"))
    assert exc_info.value.message == "chapter 3"

    with pytest.raises(UnsupportedRequestError):
        validate_parsed_query(parsed(title="  "))


@pytest.mark.parametrize(
    ("start", "end", "total", "expected"),
    [
        (None, None, 12, (1, 12)),
        (50, None, 100, (50, 100)),
        (None, 10, 100, (1, 10)),
        (12, 12, 12, (12, 12)),
    ],
)
def test_resolve_page_range(
    start: int | None, end: int | None, total: int, expected: tuple[int, int]
) -> None:
    assert resolve_page_range(parsed(start=start, end=end), total) == expected


@pytest.mark.parametrize("start,end", [(13, None), (None, 13), (11, 10)])
def test_resolve_page_range_never_clamps(start: int, end: int | None) -> None:
    with pytest.raises(PageRangeError):
        resolve_page_range(parsed(start=start, end=end), 12)
