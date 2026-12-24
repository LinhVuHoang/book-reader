from __future__ import annotations

from pathlib import Path

import pytest

from src.database.repository import create_book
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


def _add(title: str, db_path: Path) -> int:
    return create_book(
        title, "volume.pdf", f"hash-{title}", 3, "completed", db_path
    ).id


def test_exact_volume_title_wins(db_path: Path, library) -> None:
    _add("Đấu La Đại Lục", db_path)
    last = _add("Đấu La Đại Lục chương cuối", db_path)
    assert find_book("đấu la đại lục chương cuối", db_path).id == last


def test_longer_request_finds_the_only_similar_book(db_path: Path, library) -> None:
    book_id = _add("Đấu La Đại Lục", db_path)
    assert find_book("Đấu La Đại Lục chương cuối", db_path).id == book_id


def test_several_volumes_are_offered_as_candidates(db_path: Path, library) -> None:
    ids = {_add(f"Đấu La Đại Lục tập {number}", db_path) for number in (1, 2)}
    with pytest.raises(AmbiguousBookError) as exc_info:
        find_book("Đấu La Đại Lục", db_path)
    assert {book.book_id for book in exc_info.value.candidates} == ids


@pytest.mark.parametrize("wanted", ["tập 1", "tập 2"])
def test_another_volume_is_not_similar(wanted: str, db_path: Path, library) -> None:
    _add("Đấu La Đại Lục tập 10", db_path)
    with pytest.raises(BookNotFoundError):
        find_book(f"Đấu La Đại Lục {wanted}", db_path)
