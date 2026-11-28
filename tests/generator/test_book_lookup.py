from __future__ import annotations

from pathlib import Path

import pytest

from src.generator.book_lookup import find_book, normalize_title
from src.generator.errors import (
    AmbiguousBookError,
    BookNotReadyError,
    BookNotFoundError,
)


def test_normalize_title_handles_accents_and_d() -> None:
    assert normalize_title("  Đắc   Nhân-Tâm! ") == "dac nhan tam"


@pytest.mark.parametrize(
    "title",
    ["Đắc Nhân Tâm", "dắc nhân tâm", "dac nhan tam", "DAC NHAN TAM"],
)
def test_lookup_is_case_and_accent_insensitive(
    title: str, db_path: Path, library
) -> None:
    assert find_book(title, db_path).id == library.main.id


@pytest.mark.parametrize("title", ["Nhân Tâm", "dac nhan"])
def test_partial_title_with_one_match_is_found(title: str, db_path: Path, library) -> None:
    assert find_book(title, db_path).id == library.main.id


def test_python_is_ambiguous(db_path: Path, library) -> None:
    with pytest.raises(AmbiguousBookError) as exc_info:
        find_book("Python", db_path)
    ids = {candidate.book_id for candidate in exc_info.value.candidates}
    assert ids == {library.basic.id, library.advanced.id}


def test_exact_match_wins_over_partial(db_path: Path, library) -> None:
    assert find_book("Python Cơ Bản", db_path).id == library.basic.id


def test_unknown_and_deleted_books_are_not_found(db_path: Path, library) -> None:
    for title in ("Unknown Book", "Sách Đã Xóa"):
        with pytest.raises(BookNotFoundError):
            find_book(title, db_path)


def test_processing_book_is_not_ready(db_path: Path, library) -> None:
    with pytest.raises(BookNotReadyError) as exc_info:
        find_book("Sách Đang Xử Lý", db_path)
    assert "processing" in exc_info.value.message
