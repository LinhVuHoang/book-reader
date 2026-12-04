from __future__ import annotations

import pytest

from config import settings
from src.tools.get_pages import get_pages


def test_whole_book_returns_all_pages(library) -> None:
    result = get_pages(title="Đắc Nhân Tâm")
    assert result["status"] == "ok"
    assert result["start_page"] == 1
    assert result["end_page"] == 12
    assert [page["page_number"] for page in result["pages"]] == list(range(1, 13))
    assert result["truncated"] is False
    assert result["next_page"] is None


def test_range_and_single_page(library) -> None:
    result = get_pages(title="dac nhan tam", start_page=2, end_page=4)
    assert [page["page_number"] for page in result["pages"]] == [2, 3, 4]

    only_start = get_pages(title="Đắc Nhân Tâm", start_page=11)
    assert [page["page_number"] for page in only_start["pages"]] == [11, 12]

    only_end = get_pages(title="Đắc Nhân Tâm", end_page=2)
    assert [page["page_number"] for page in only_end["pages"]] == [1, 2]


def test_page_fields_and_text_are_preserved(library) -> None:
    result = get_pages(title="Đắc Nhân Tâm", start_page=5, end_page=6)
    assert result["pages"] == [
        {
            "page_number": 5,
            "text": "OCR page five",
            "method": "ocr",
            "confidence": 0.9,
        },
        {
            "page_number": 6,
            "text": "OCR page six",
            "method": "ocr",
            "confidence": 0.8,
        },
    ]


def test_empty_and_ocr_warnings(library) -> None:
    result = get_pages(title="Đắc Nhân Tâm")
    warnings = result["warnings"]
    assert any("Page 4" in warning and "no text" in warning for warning in warnings)
    assert any("Pages 5, 6" in warning and "OCR" in warning for warning in warnings)


def test_empty_range_returns_empty_content(library) -> None:
    result = get_pages(title="Đắc Nhân Tâm", start_page=4, end_page=4)
    assert result["status"] == "error"
    assert result["error_code"] == "empty_content"


@pytest.mark.parametrize(
    "value",
    [0, -1, 1.5, "1", True],
)
def test_invalid_page_ranges(library, value) -> None:
    result = get_pages(title="Đắc Nhân Tâm", start_page=value)
    assert result["status"] == "error"
    assert result["error_code"] == "invalid_page_range"


def test_start_after_end_is_invalid(library) -> None:
    result = get_pages(title="Đắc Nhân Tâm", start_page=5, end_page=4)
    assert result["error_code"] == "invalid_page_range"


def test_page_above_total_is_not_clamped(library) -> None:
    result = get_pages(title="Đắc Nhân Tâm", end_page=13)
    assert result["error_code"] == "page_out_of_range"
    assert result["details"]["total_pages"] == 12


def test_unknown_title_and_book_id(library) -> None:
    assert get_pages(title="missing")["error_code"] == "book_not_found"
    assert get_pages(book_id=9999)["error_code"] == "book_not_found"
    assert get_pages(book_id=library.deleted.id)["error_code"] == "book_not_found"


def test_processing_book_is_not_ready(library) -> None:
    result = get_pages(book_id=library.processing.id)
    assert result["error_code"] == "book_not_ready"
    assert result["details"]["status"] == "processing"


def test_ambiguous_partial_title_and_book_id_selection(library) -> None:
    result = get_pages(title="python")
    assert result["error_code"] == "ambiguous_book"
    candidates = result["details"]["candidates"]
    assert {candidate["book_id"] for candidate in candidates} == {
        library.basic.id,
        library.advanced.id,
    }

    selected = get_pages(book_id=library.advanced.id)
    assert selected["status"] == "ok"
    assert selected["book"]["book_id"] == library.advanced.id


def test_book_id_wins_over_wrong_title(library) -> None:
    result = get_pages(title="wrong", book_id=library.basic.id)
    assert result["status"] == "ok"
    assert result["book"]["book_id"] == library.basic.id


def test_exact_title_wins_over_partial(library, db_path) -> None:
    from src.database.repository import PageData, create_book, insert_pages

    exact = create_book(
        "Python",
        "python.pdf",
        "hash-python",
        1,
        "completed",
        db_path,
    )
    insert_pages(exact.id, [PageData(1, "exact page", "text")], db_path)
    result = get_pages(title="Python")
    assert result["status"] == "ok"
    assert result["book"]["book_id"] == exact.id


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"title": "   "},
        {"title": 3},
        {"title": "x" * 201},
        {"book_id": 0},
        {"book_id": -1},
        {"book_id": True},
        {"book_id": 1.5},
        {"book_id": "1"},
    ],
)
def test_invalid_arguments(kwargs) -> None:
    result = get_pages(**kwargs)
    assert result["status"] == "error"
    assert result["error_code"] == "invalid_argument"


def test_truncated_reads_cover_each_page_once(library, monkeypatch) -> None:
    monkeypatch.setattr(settings, "TOOLS_MAX_CHARS", 60)
    expected = [page.content for page in library.pages]
    collected: list[str] = []
    page_number = 1

    while True:
        result = get_pages(title="Đắc Nhân Tâm", start_page=page_number)
        assert result["status"] == "ok"
        collected.extend(page["text"] for page in result["pages"])
        if not result["truncated"]:
            break
        page_number = result["next_page"]

    assert collected == expected


def test_first_page_larger_than_limit_is_returned(library, monkeypatch) -> None:
    monkeypatch.setattr(settings, "TOOLS_MAX_CHARS", 1)
    result = get_pages(title="Đắc Nhân Tâm")
    assert len(result["pages"]) == 1
    assert result["truncated"] is True
    assert result["next_page"] == 2
