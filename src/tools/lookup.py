from __future__ import annotations

from pathlib import Path

from src.database import repository
from src.database.repository import BookRecord

from .schemas import BookInfo, ToolFailure
from .text import normalize_text


def find_books(title: str, db_path: Path | None = None) -> list[BookRecord]:
    wanted = normalize_text(title)
    if not wanted:
        return []

    books = repository.list_books(db_path=db_path)
    exact = [book for book in books if normalize_text(book.title) == wanted]
    if exact:
        return exact
    return [book for book in books if wanted in normalize_text(book.title)]


def _candidates(books: list[BookRecord]) -> list[dict[str, object]]:
    return [
        BookInfo(
            book_id=book.id,
            title=book.title,
            total_pages=book.total_pages,
        ).model_dump()
        for book in books[:10]
    ]


def resolve_book(
    title: str | None = None,
    book_id: int | None = None,
    db_path: Path | None = None,
) -> BookRecord:
    if book_id is not None:
        book = repository.get_book(book_id, db_path=db_path)
        if book is None or book.status == "deleted":
            raise ToolFailure(
                "book_not_found",
                "No book matches that book_id. Use list_books to check exact titles.",
            )
        return book

    if title is None or not title.strip():
        raise ToolFailure(
            "invalid_argument",
            "Provide a book title or a book_id.",
        )

    matches = find_books(title, db_path=db_path)
    if not matches:
        raise ToolFailure(
            "book_not_found",
            "No book matches that title. Use list_books to check exact titles.",
        )
    if len(matches) > 1:
        raise ToolFailure(
            "ambiguous_book",
            "Several books match that title. Call again with book_id set to one of the candidates.",
            {"candidates": _candidates(matches)},
        )
    return matches[0]
