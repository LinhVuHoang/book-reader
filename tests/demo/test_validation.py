from __future__ import annotations

import pytest

from src.demo.messages import VALIDATION_MESSAGES
from src.demo.validation import (
    DemoValidationError,
    validate_book_name,
    validate_chunk_settings,
    validate_question,
    validate_uploads,
)

_PDF = b"%PDF-1.4\n"
_PNG = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize(
    ("files", "code"),
    [
        ([], "no_file"),
        ([("empty.pdf", b"")], "empty_file"),
        ([("notes.txt", b"text")], "unsupported_type"),
        ([("a.pdf", _PDF), ("b.png", _PNG)], "mixed_types"),
        ([("a.pdf", _PDF), ("b.pdf", _PDF)], "too_many_pdfs"),
        ([("a.png", _PNG), ("b.png", _PNG), ("c.png", _PNG)], "too_many_images"),
        ([("big.pdf", _PDF + b"x" * 16)], "file_too_large"),
    ],
)
def test_validate_uploads_rejects_bad_files(
    files: list[tuple[str, bytes]], code: str
) -> None:
    with pytest.raises(DemoValidationError) as exc:
        validate_uploads(files, max_mb=0, max_images=2)
    assert exc.value.code == code
    assert VALIDATION_MESSAGES[code] in str(exc.value)


def test_validate_uploads_rejects_renamed_image() -> None:
    with pytest.raises(DemoValidationError) as exc:
        validate_uploads([("renamed.pdf", _PNG)], max_mb=50, max_images=30)
    assert exc.value.code == "not_a_pdf"


@pytest.mark.parametrize(
    ("files", "kind"),
    [
        ([("book.PDF", _PDF)], "pdf"),
        ([("10.png", _PNG), ("2.JPG", _PNG)], "images"),
    ],
)
def test_validate_uploads_accepts_supported_files(
    files: list[tuple[str, bytes]], kind: str
) -> None:
    assert validate_uploads(files, max_mb=50, max_images=30) == kind


def test_validate_book_name() -> None:
    assert validate_book_name("  Sách mới  ") == "Sách mới"
    for name in (None, "", "   ", "x" * 101):
        with pytest.raises(DemoValidationError) as exc:
            validate_book_name(name)
        assert exc.value.code == "invalid_book_name"


@pytest.mark.parametrize(
    ("chunk_size", "overlap_size"),
    [(0, 0), (-1, 0), (100, -1), (100, 100), (100, 200), (True, 0), (100.0, 10)],
)
def test_validate_chunk_settings_rejects_invalid_values(
    chunk_size: object, overlap_size: object
) -> None:
    with pytest.raises(DemoValidationError) as exc:
        validate_chunk_settings(chunk_size, overlap_size)
    assert exc.value.code == "invalid_chunk_settings"


def test_validate_chunk_settings_accepts_defaults() -> None:
    assert validate_chunk_settings(1000, 200) == (1000, 200)
    assert validate_chunk_settings(10, 0) == (10, 0)


@pytest.mark.parametrize(
    ("question", "code"),
    [(None, "empty_question"), ("", "empty_question"), ("   ", "empty_question"), ("x" * 11, "question_too_long")],
)
def test_validate_question_rejects_invalid_text(question: str | None, code: str) -> None:
    with pytest.raises(DemoValidationError) as exc:
        validate_question(question, max_chars=10)
    assert exc.value.code == code


def test_validate_question_accepts_text_at_limit() -> None:
    assert validate_question("  " + "x" * 10 + "  ", max_chars=10) == "x" * 10


def test_every_validation_code_has_a_message() -> None:
    for code in (
        "no_file",
        "empty_file",
        "unsupported_type",
        "mixed_types",
        "too_many_pdfs",
        "too_many_images",
        "file_too_large",
        "not_a_pdf",
        "invalid_book_name",
        "invalid_chunk_settings",
        "empty_question",
        "question_too_long",
    ):
        assert VALIDATION_MESSAGES[code].strip()
