from __future__ import annotations

from collections.abc import Sequence

from config import settings
from src.database import repository
from src.database.repository import PageRecord

from . import runtime
from .lookup import resolve_book
from .schemas import (
    MAX_TITLE_ARG_CHARS,
    BookInfo,
    GetPagesResult,
    PageItem,
    ToolFailure,
)

_MAX_OCR_PAGES_IN_WARNING = 20


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _page_list(numbers: Sequence[int]) -> str:
    joined = ", ".join(str(number) for number in numbers)
    return f"Page {joined}" if len(numbers) == 1 else f"Pages {joined}"


def _empty_warnings(pages: Sequence[PageRecord]) -> list[str]:
    empty = [page.page_number for page in pages if not page.content.strip()]
    if not empty:
        return []
    suffix = "has" if len(empty) == 1 else "have"
    return [f"{_page_list(empty)} {suffix} no text"]


def _ocr_warnings(pages: Sequence[PageRecord]) -> list[str]:
    ocr = [page.page_number for page in pages if page.method == "ocr"]
    if not ocr:
        return []
    if len(ocr) <= _MAX_OCR_PAGES_IN_WARNING:
        return [f"{_page_list(ocr)} came from OCR"]

    shown = ocr[:_MAX_OCR_PAGES_IN_WARNING]
    remaining = len(ocr) - len(shown)
    return [
        f"{_page_list(shown)} and {remaining} more came from OCR"
    ]


def _check_page_value(value: object) -> None:
    if value is None:
        return
    if not _is_int(value) or value < 1:
        raise ToolFailure(
            "invalid_page_range",
            "start_page and end_page must be positive integers.",
        )


@runtime.tool_call("get_pages")
def get_pages(
    title: str | None = None,
    start_page: int | None = None,
    end_page: int | None = None,
    book_id: int | None = None,
) -> dict:
    if title is not None and not isinstance(title, str):
        raise ToolFailure("invalid_argument", "title must be a string or omitted.")
    if isinstance(title, str) and len(title) > MAX_TITLE_ARG_CHARS:
        raise ToolFailure("invalid_argument", "title is too long.")
    if book_id is not None and (not _is_int(book_id) or book_id < 1):
        raise ToolFailure(
            "invalid_argument",
            "book_id must be a positive integer or omitted.",
        )

    clean_title = title.strip() if isinstance(title, str) else None
    if not clean_title and book_id is None:
        raise ToolFailure(
            "invalid_argument",
            "Provide a book title or a book_id.",
        )

    _check_page_value(start_page)
    _check_page_value(end_page)
    if start_page is not None and end_page is not None and start_page > end_page:
        raise ToolFailure(
            "invalid_page_range",
            "start_page must not be after end_page.",
        )

    book = resolve_book(
        title=clean_title,
        book_id=book_id,
        db_path=runtime.get_db_path(),
    )
    if book.status != "completed":
        raise ToolFailure(
            "book_not_ready",
            "That book is not ready to read yet.",
            {"status": book.status},
        )

    start = start_page if start_page is not None else 1
    end = end_page if end_page is not None else book.total_pages
    if start > book.total_pages or end > book.total_pages:
        raise ToolFailure(
            "page_out_of_range",
            "The requested page is outside the book.",
            {"total_pages": book.total_pages},
        )

    pages = repository.get_pages(
        book.id,
        start_page=start,
        end_page=end,
        db_path=runtime.get_db_path(),
    )
    if not pages or not any(page.content.strip() for page in pages):
        raise ToolFailure(
            "empty_content",
            "The requested pages have no text.",
        )

    limit = max(0, int(settings.TOOLS_MAX_CHARS))
    selected: list[PageRecord] = []
    used = 0
    for page in pages:
        length = len(page.content or "")
        if selected and used + length > limit:
            break
        selected.append(page)
        used += length

    truncated = len(selected) < len(pages)
    next_page = pages[len(selected)].page_number if truncated else None
    warnings = _empty_warnings(selected) + _ocr_warnings(selected)

    result = GetPagesResult(
        book=BookInfo(
            book_id=book.id,
            title=book.title,
            total_pages=book.total_pages,
        ),
        start_page=selected[0].page_number,
        end_page=selected[-1].page_number,
        pages=[
            PageItem(
                page_number=page.page_number,
                text=page.content,
                method=page.method,
                confidence=page.confidence,
            )
            for page in selected
        ],
        truncated=truncated,
        next_page=next_page,
        warnings=warnings,
    )
    return result.model_dump()
