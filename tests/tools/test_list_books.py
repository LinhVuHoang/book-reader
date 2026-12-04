from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from config import settings
from src.tools.list_books import list_books


def _row_count(db_path: Path) -> int:
    with sqlite3.connect(db_path) as connection:
        return connection.execute("SELECT COUNT(*) FROM books").fetchone()[0]


def test_empty_library_is_success() -> None:
    result = list_books()
    assert result == {
        "status": "ok",
        "count": 0,
        "truncated": False,
        "books": [],
    }


def test_lists_non_deleted_books_in_order(library, jsonable) -> None:
    result = jsonable(list_books())
    ids = [book["book_id"] for book in result["books"]]
    assert ids == sorted(ids)
    assert library.deleted.id not in ids
    assert library.processing.id in ids
    assert all(
        set(book) == {"book_id", "title", "total_pages", "status"}
        for book in result["books"]
    )


def test_filter_ignores_case_and_accents(library) -> None:
    result = list_books(title_contains="dac nhan")
    assert result["count"] == 1
    assert result["books"][0]["book_id"] == library.main.id


def test_blank_filter_lists_everything(library) -> None:
    assert list_books(title_contains="   ")["count"] == 4


def test_no_match_is_not_an_error() -> None:
    result = list_books(title_contains="missing")
    assert result["status"] == "ok"
    assert result["count"] == 0


def test_limit_sets_truncated(library, monkeypatch) -> None:
    monkeypatch.setattr(settings, "TOOLS_LIST_MAX_BOOKS", 2)
    result = list_books()
    assert len(result["books"]) == 2
    assert result["truncated"] is True


@pytest.mark.parametrize("value", [1, True, object(), "x" * 201])
def test_invalid_filter_is_rejected(value) -> None:
    result = list_books(title_contains=value)
    assert result["status"] == "error"
    assert result["error_code"] == "invalid_argument"


def test_list_books_does_not_change_database(library, db_path: Path) -> None:
    before = _row_count(db_path)
    list_books()
    assert _row_count(db_path) == before
