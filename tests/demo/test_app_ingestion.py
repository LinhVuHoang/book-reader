from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from config import settings
from src.demo import messages
from src.demo import services
from src.demo.messages import VALIDATION_MESSAGES
from src.demo.services import BookSummary, IngestResult, LibraryBook, PageInfo
from src.ingestion import validators as ingestion_validators

from demo_app_helpers import make_app

_PDF = b"%PDF-1.4\n"
_PNG = b"\x89PNG\r\n\x1a\n"


def _texts(at: Any) -> str:
    parts: list[str] = []
    for group in (
        at.caption,
        at.error,
        at.info,
        at.markdown,
        at.success,
        at.warning,
        at.title,
        at.header,
        at.subheader,
    ):
        for element in group:
            parts.append(str(getattr(element, "value", "")))
    for table in at.table:
        parts.append(str(getattr(table, "value", "")))
    return "\n".join(parts)


def _metric_value(at: Any, label: str) -> str:
    for metric in at.metric:
        if getattr(metric, "label", "") == label:
            return str(getattr(metric, "value", ""))
    raise AssertionError(f"metric not found: {label}")


def _set_book_name(at: Any, value: str = "Sách A") -> None:
    at.text_input(key="book_name").set_value(value)


def _summary(book_id: int = 7) -> BookSummary:
    return BookSummary(
        book_id=book_id,
        title="Sách A",
        total_pages=3,
        status="completed",
        text_pages=2,
        ocr_pages=1,
        empty_pages=0,
        mean_ocr_confidence=92.0,
        pages=[
            PageInfo(1, "text", None),
            PageInfo(2, "ocr", 92.0),
            PageInfo(3, "text", None),
        ],
    )


def test_app_starts_with_both_tabs_and_empty_library(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = make_app(db_path, tmp_path, monkeypatch).run()

    assert not at.exception
    assert len(at.tabs) == 3
    assert messages.TAB_INGEST in _texts(at)
    assert messages.TAB_ASK in _texts(at)
    assert messages.NO_BOOKS in _texts(at)
    assert messages.KEY_STATUS_MISSING in _texts(at)
    assert len(at.file_uploader) == 1
    assert len(at.form_submit_button) == 3


def test_successful_pdf_ingestion_shows_summary_and_metrics(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        captured["args"] = args
        return IngestResult(status="ok", book=_summary())

    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    monkeypatch.setattr(
        services, "list_library", lambda: [LibraryBook(7, "Sách A", 3, "completed")]
    )
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload("book.pdf", _PDF, "application/pdf")
    _set_book_name(at)
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert messages.INGEST_SUCCESS in _texts(at)
    assert messages.STORED_TITLE.format(title="Sách A") in _texts(at)
    assert messages.STORED_ID.format(book_id=7) in _texts(at)
    assert _metric_value(at, messages.METRIC_TOTAL_PAGES) == "3"
    assert _metric_value(at, messages.METRIC_TEXT_PAGES) == "2"
    assert _metric_value(at, messages.METRIC_OCR_PAGES) == "1"
    assert _metric_value(at, messages.METRIC_MEAN_CONFIDENCE) == "92.0%"
    assert messages.METHOD_OCR in _texts(at)
    assert captured["args"][1] == "pdf"
    assert captured["args"][2] == "Sách A"


def test_result_survives_sidebar_refresh(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        services,
        "ingest_upload",
        lambda *args, **kwargs: IngestResult(status="ok", book=_summary()),
    )
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload("book.pdf", _PDF, "application/pdf")
    _set_book_name(at)
    at.form_submit_button[0].click().run()
    at.sidebar.button[0].click().run()

    assert not at.exception
    assert messages.INGEST_SUCCESS in _texts(at)


@pytest.mark.parametrize(
    ("files", "code", "max_mb"),
    [
        ([("empty.pdf", b"", "application/pdf")], "empty_file", 50),
        ([("notes.txt", b"text", "text/plain")], "unsupported_type", 50),
        ([("renamed.pdf", _PNG, "application/pdf")], "not_a_pdf", 50),
        ([("big.pdf", _PDF, "application/pdf")], "file_too_large", 0),
        (
            [("a.pdf", _PDF, "application/pdf"), ("b.png", _PNG, "image/png")],
            "mixed_types",
            50,
        ),
        (
            [("a.pdf", _PDF, "application/pdf"), ("b.pdf", _PDF, "application/pdf")],
            "too_many_pdfs",
            50,
        ),
    ],
)
def test_invalid_uploads_show_friendly_error_without_service_call(
    files: list[tuple[str, bytes, str]],
    code: str,
    max_mb: int,
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[bool] = []

    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        called.append(True)
        return IngestResult(status="ok", book=_summary())

    monkeypatch.setattr(settings, "DEMO_MAX_UPLOAD_MB", max_mb)
    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    if code == "unsupported_type":
        monkeypatch.setattr(
            ingestion_validators,
            "IMAGE_SUFFIXES",
            (*ingestion_validators.IMAGE_SUFFIXES, ".txt"),
        )
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].set_value(files)
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert VALIDATION_MESSAGES[code] in _texts(at)
    assert called == []


def test_images_use_default_book_name(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, Any] = {}

    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        captured["args"] = args
        return IngestResult(status="ok", book=_summary())

    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].set_value(
        [("page2.png", _PNG, "image/png"), ("page1.png", _PNG, "image/png")]
    )
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert captured["args"][1] == "images"
    assert captured["args"][2] == "page2"
    assert at.text_input(key="book_name").value == "page2"


@pytest.mark.parametrize(
    "upload",
    [
        ("page1.png", _PNG, "image/png"),
        ("book.pdf", _PDF, "application/pdf"),
    ],
)
def test_blank_book_name_is_rejected(
    upload: tuple[str, bytes, str],
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[bool] = []

    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        called.append(True)
        return IngestResult(status="ok", book=_summary())

    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload(*upload)
    at.text_input(key="book_name").set_value("   ")
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert VALIDATION_MESSAGES["invalid_book_name"] in _texts(at)
    assert called == []


@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [(0, 0), (1000, -1), (100, 200)],
)
def test_invalid_chunk_settings_are_rejected(
    chunk_size: int,
    overlap: int,
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[bool] = []

    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        called.append(True)
        return IngestResult(status="ok", book=_summary())

    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload("book.pdf", _PDF, "application/pdf")
    _set_book_name(at)
    at.number_input[0].set_value(chunk_size)
    at.number_input[1].set_value(overlap)
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert VALIDATION_MESSAGES["invalid_chunk_settings"] in _texts(at)
    assert called == []


@pytest.mark.parametrize(
    ("code", "message"),
    [
        ("duplicate_book", messages.INGESTION_MESSAGES["duplicate_book"]),
        ("no_text", messages.INGESTION_MESSAGES["no_text"]),
        ("low_confidence", "Trang 3 chỉ đạt 79/100; mức tối thiểu là 80/100."),
        ("ocr_engine", messages.INGESTION_MESSAGES["ocr_engine"]),
        ("pdf_read", messages.INGESTION_MESSAGES["pdf_read"]),
        ("busy", VALIDATION_MESSAGES["busy"]),
    ],
)
def test_domain_errors_show_messages_without_tracebacks(
    code: str,
    message: str,
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        return IngestResult(status="error", error_code=code, message=message)

    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload("book.pdf", _PDF, "application/pdf")
    _set_book_name(at)
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert message in _texts(at)
    assert "Traceback" not in _texts(at)


def test_unexpected_error_shows_generic_message_and_recovers(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def fake_ingest(*args: Any, **kwargs: Any) -> IngestResult:
        name = args[0][0].name
        calls.append(name)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return IngestResult(status="ok", book=_summary())

    monkeypatch.setattr(services, "ingest_upload", fake_ingest)
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload("book.pdf", _PDF, "application/pdf")
    _set_book_name(at)
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert VALIDATION_MESSAGES["internal_error"] in _texts(at)
    assert "boom" not in _texts(at)
    assert "Traceback" not in _texts(at)

    at.file_uploader[0].upload("new-book.pdf", _PDF, "application/pdf")
    at.form_submit_button[0].click().run()

    assert not at.exception
    assert messages.INGEST_SUCCESS in _texts(at)
    assert calls == ["book.pdf", "new-book.pdf"]
