from __future__ import annotations

from config import settings
from src.database import repository

from . import runtime
from .schemas import (
    MAX_TITLE_ARG_CHARS,
    BookListItem,
    ListBooksResult,
    ToolFailure,
)
from .text import normalize_text


@runtime.tool_call("list_books")
def list_books(title_contains: str | None = None) -> dict:
    if title_contains is not None:
        if not isinstance(title_contains, str):
            raise ToolFailure(
                "invalid_argument",
                "title_contains must be a string or omitted.",
            )
        if len(title_contains) > MAX_TITLE_ARG_CHARS:
            raise ToolFailure(
                "invalid_argument",
                "title_contains is too long.",
            )

    books = repository.list_books(db_path=runtime.get_db_path())
    wanted = normalize_text(title_contains or "")
    if wanted:
        books = [
            book for book in books if wanted in normalize_text(book.title)
        ]

    limit = max(0, int(settings.TOOLS_LIST_MAX_BOOKS))
    selected = books[:limit]
    result = ListBooksResult(
        count=len(selected),
        truncated=len(books) > len(selected),
        books=[
            BookListItem(
                book_id=book.id,
                title=book.title,
                total_pages=book.total_pages,
                status=book.status,
            )
            for book in selected
        ],
    )
    return result.model_dump()
