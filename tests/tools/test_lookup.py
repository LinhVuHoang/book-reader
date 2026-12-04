from __future__ import annotations

from src.tools.lookup import find_books, resolve_book
from src.tools.schemas import ToolFailure


def test_find_books_exact_match_wins(library, db_path) -> None:
    matches = find_books("python cơ bản", db_path=db_path)
    assert [book.id for book in matches] == [library.basic.id]


def test_find_books_partial_match(library, db_path) -> None:
    matches = find_books("python", db_path=db_path)
    assert {book.id for book in matches} == {
        library.basic.id,
        library.advanced.id,
    }


def test_long_text_does_not_match_short_title(library, db_path) -> None:
    assert find_books("Tôi muốn đọc Python Cơ Bản", db_path=db_path) == []


def test_resolve_book_uses_book_id_over_title(library, db_path) -> None:
    book = resolve_book(
        title="Sai tiêu đề",
        book_id=library.main.id,
        db_path=db_path,
    )
    assert book.id == library.main.id


def test_resolve_book_rejects_unknown_and_deleted(library, db_path) -> None:
    for title, book_id in (
        ("missing", None),
        (None, 9999),
        (None, library.deleted.id),
    ):
        try:
            resolve_book(title=title, book_id=book_id, db_path=db_path)
        except ToolFailure as exc:
            assert exc.error_code == "book_not_found"
        else:
            raise AssertionError("expected ToolFailure")
