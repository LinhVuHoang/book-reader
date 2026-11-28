from __future__ import annotations

from config import settings

from .errors import (
    InvalidPageRangeError,
    InvalidQueryError,
    PageRangeError,
    QueryParseError,
    UnsupportedRequestError,
)
from .schemas import ParsedQuery

_DEFAULT_UNSUPPORTED = "Only summaries and page content are supported; please give page numbers."
_NO_TITLE = "Please specify which book you mean."


def _is_page_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_query(query: object) -> str:
    if not isinstance(query, str):
        raise InvalidQueryError("Query must be a string")
    stripped = query.strip()
    if not stripped:
        raise InvalidQueryError("Query must not be empty")
    if len(stripped) > settings.QUERY_MAX_CHARS:
        raise InvalidQueryError("Query is too long")
    return stripped


def validate_parsed_query(parsed: ParsedQuery) -> ParsedQuery:
    if parsed.intent == "unsupported":
        raise UnsupportedRequestError(parsed.unsupported_reason or _DEFAULT_UNSUPPORTED)
    if parsed.intent not in ("summarize", "get_content"):
        raise QueryParseError("Unknown intent")

    title = parsed.book_title.strip() if parsed.book_title else ""
    if not title:
        raise UnsupportedRequestError(_NO_TITLE)

    for value in (parsed.start_page, parsed.end_page):
        if value is not None and not _is_page_number(value):
            raise InvalidPageRangeError("Page values must be integers")
        if _is_page_number(value) and value < 1:
            raise InvalidPageRangeError("Page numbers must be at least 1")

    if (
        _is_page_number(parsed.start_page)
        and _is_page_number(parsed.end_page)
        and parsed.start_page > parsed.end_page
    ):
        raise InvalidPageRangeError("Start page must not be after end page")

    return parsed.model_copy(update={"book_title": title})


def resolve_page_range(parsed: ParsedQuery, total_pages: int) -> tuple[int, int]:
    if not isinstance(total_pages, int) or isinstance(total_pages, bool) or total_pages < 1:
        raise PageRangeError("Book has no valid page count")

    start = 1 if parsed.start_page is None else parsed.start_page
    end = total_pages if parsed.end_page is None else parsed.end_page
    if not _is_page_number(start) or not _is_page_number(end):
        raise PageRangeError("Page values must be integers")
    if start < 1 or end < 1:
        raise PageRangeError("Page numbers must be at least 1")
    if start > total_pages or end > total_pages:
        raise PageRangeError(f"Page range exceeds total_pages={total_pages}")
    if start > end:
        raise PageRangeError("Start page must not be after end page")
    return start, end
