from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.generator import content
from src.generator.errors import EmptyContentError

_PAGE_RE = re.compile(r"\[Page (\d+)\]")


def _page_numbers(text: str) -> list[int]:
    return [int(number) for number in _PAGE_RE.findall(text)]


def test_range_and_whole_book_are_formatted_in_order(db_path: Path, library) -> None:
    pages = content.get_pages(library.main, 2, 4, db_path)
    parts, _ = content.format_pages(pages)
    assert [part.page_number for part in parts] == [2, 3, 4]
    assert all(part.text.startswith("[Page ") for part in parts)

    all_pages = content.get_pages(library.main, 1, 12, db_path)
    all_parts, _ = content.format_pages(all_pages)
    assert len(all_parts) == 12


def test_empty_and_ocr_pages_are_reported(db_path: Path, library) -> None:
    pages = content.get_pages(library.main, 3, 6, db_path)
    _, warnings = content.format_pages(pages)
    assert "Page 4 has no text" in warnings
    assert "Pages 5, 6 came from OCR" in warnings


def test_all_empty_range_raises(db_path: Path, library) -> None:
    pages = content.get_pages(library.main, 4, 4, db_path)
    with pytest.raises(EmptyContentError):
        content.format_pages(pages)


def test_truncation_keeps_whole_pages_and_continues(
    db_path: Path, library
) -> None:
    all_pages = content.get_pages(library.main, 1, 12, db_path)
    parts, _ = content.format_pages(all_pages)
    first_text, truncated, next_page = content.limit_content(parts, 90)
    assert truncated is True
    assert next_page is not None

    remaining_pages = content.get_pages(library.main, next_page, 12, db_path)
    remaining_parts, _ = content.format_pages(remaining_pages)
    second_text, second_truncated, _ = content.limit_content(remaining_parts, 90)

    first_numbers = _page_numbers(first_text)
    second_numbers = _page_numbers(second_text)
    assert first_numbers == list(range(1, next_page))
    assert second_numbers[0] == next_page
    assert second_truncated is True or second_numbers[-1] == 12


def test_single_page_larger_than_limit_is_returned_in_full(db_path: Path, library) -> None:
    page = content.get_pages(library.main, 1, 1, db_path)[0]
    parts, _ = content.format_pages([page])
    text, truncated, next_page = content.limit_content(parts, 5)
    assert text == parts[0].text
    assert truncated is False
    assert next_page is None
