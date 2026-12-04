from __future__ import annotations

import importlib
import logging
import sqlite3
from pathlib import Path

import pytest

from config import settings
from src.database.repository import list_books as repository_list_books
from src.ingestion.Extract_OCR import OcrResult
from src.ingestion.errors import IngestionError
from src.tools import runtime
from src.tools.ingest_book import ingest_book
from src.tools.list_books import list_books
from src.tools.get_pages import get_pages


def _row_counts(db_path: Path) -> dict[str, int]:
    with sqlite3.connect(db_path) as connection:
        return {
            table: connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in ("books", "pages", "chunks", "page_chunk")
        }


def test_native_pdf_round_trip(make_pdf, monkeypatch, jsonable) -> None:
    monkeypatch.setattr(runtime, "get_ocr_engine", lambda: None)
    path = make_pdf(["alpha beta", "gamma delta", "epsilon"], "secret-name.pdf")

    result = jsonable(ingest_book("secret-name.pdf", title="Test Book"))

    assert result["status"] == "ok"
    assert result["book"]["title"] == "Test Book"
    assert result["book"]["total_pages"] == 3
    assert result["book"]["status"] == "completed"
    assert result["pages"] == {"text": 3, "ocr": 0, "empty": 0}
    assert result["mean_ocr_confidence"] is None

    listed = list_books(title_contains="test")
    assert listed["count"] == 1
    pages = get_pages(title="Test Book")
    assert [page["page_number"] for page in pages["pages"]] == [1, 2, 3]
    assert "alpha beta" in pages["pages"][0]["text"]
    assert path.exists()


def test_scanned_pdf_uses_ocr(
    make_scanned_pdf,
    monkeypatch,
    fake_engine,
) -> None:
    fake_engine.results = [OcrResult("alpha beta", 92.0)]
    monkeypatch.setattr(runtime, "get_ocr_engine", lambda: fake_engine)
    make_scanned_pdf(["alpha beta"], "scan.pdf")

    result = ingest_book("scan.pdf", title="Scanned")

    assert result["status"] == "ok"
    assert result["pages"] == {"text": 0, "ocr": 1, "empty": 0}
    assert result["mean_ocr_confidence"] == pytest.approx(0.92)
    pages = get_pages(title="Scanned")
    assert pages["pages"][0]["method"] == "ocr"
    assert pages["pages"][0]["confidence"] == pytest.approx(0.92)


def test_typed_title_is_stored_exactly(make_pdf) -> None:
    make_pdf(["alpha"], "file.pdf")
    result = ingest_book("file.pdf", title="Tên Sách")
    assert result["book"]["title"] == "Tên Sách"


def test_path_errors(make_pdf, tmp_path: Path) -> None:
    make_pdf(["alpha"], "inside.pdf")
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4\n")

    cases = [
        ("../outside.pdf", "path_not_allowed"),
        (str(outside), "path_not_allowed"),
        ("missing.pdf", "file_not_found"),
    ]
    for file_path, code in cases:
        result = ingest_book(file_path)
        assert result["error_code"] == code
        assert str(tmp_path) not in result["message"]


def test_format_and_size_errors(make_pdf, input_dir: Path, monkeypatch) -> None:
    (input_dir / "folder.pdf").mkdir()
    (input_dir / "book.txt").write_text("hello", encoding="utf-8")
    (input_dir / "fake.pdf").write_bytes(b"\x89PNG\r\n")
    (input_dir / "empty.pdf").write_bytes(b"")

    assert ingest_book("folder.pdf")["error_code"] == "invalid_format"
    assert ingest_book("book.txt")["error_code"] == "invalid_format"
    assert ingest_book("fake.pdf")["error_code"] == "invalid_format"
    assert ingest_book("empty.pdf")["error_code"] == "empty_input"

    make_pdf(["alpha"], "large.pdf")
    monkeypatch.setattr(settings, "TOOLS_MAX_FILE_MB", 0)
    assert ingest_book("large.pdf")["error_code"] == "file_too_large"


def test_damaged_pdf_is_reported(input_dir: Path) -> None:
    (input_dir / "damaged.pdf").write_bytes(b"%PDF-1.4\nnot really a pdf")
    result = ingest_book("damaged.pdf")
    assert result["error_code"] == "pdf_unreadable"


def test_duplicate_is_rejected(make_pdf) -> None:
    make_pdf(["alpha"], "same.pdf")
    assert ingest_book("same.pdf")["status"] == "ok"
    result = ingest_book("same.pdf")
    assert result["error_code"] == "duplicate_book"


def test_no_text_and_low_confidence_save_nothing(
    make_pdf,
    make_scanned_pdf,
    monkeypatch,
    fake_engine,
    db_path: Path,
) -> None:
    monkeypatch.setattr(runtime, "get_ocr_engine", lambda: fake_engine)
    make_pdf([""], "blank.pdf")

    before = _row_counts(db_path)
    no_text = ingest_book("blank.pdf")
    assert no_text["error_code"] == "no_text"
    assert _row_counts(db_path) == before

    fake_engine.calls.clear()
    fake_engine.results = [OcrResult("unclear", 79.0)]
    make_scanned_pdf(["unclear"], "blurry.pdf")
    low = ingest_book("blurry.pdf")
    assert low["error_code"] == "low_confidence"
    assert low["details"] == {
        "page_number": 1,
        "confidence": 79.0,
        "threshold": 80.0,
    }
    assert _row_counts(db_path) == before


def test_invalid_title_is_rejected_before_ingestion(
    make_pdf,
    monkeypatch,
    db_path: Path,
) -> None:
    make_pdf(["alpha"], "title.pdf")
    called = False

    def fake_ingest(*args, **kwargs):
        nonlocal called
        called = True
        return 1

    monkeypatch.setattr("src.tools.ingest_book.ingest_pdf", fake_ingest)
    result = ingest_book("title.pdf", title="x" * (settings.TITLE_MAX_CHARS + 1))
    assert result["error_code"] == "invalid_title"
    assert called is False
    assert _row_counts(db_path)["books"] == 0


def test_unknown_ingestion_error_is_mapped(make_pdf, monkeypatch) -> None:
    make_pdf(["alpha"], "error.pdf")

    def fake_ingest(*args, **kwargs):
        raise IngestionError("private path")

    monkeypatch.setattr("src.tools.ingest_book.ingest_pdf", fake_ingest)
    result = ingest_book("error.pdf")
    assert result["error_code"] == "ingestion_failed"
    assert "private path" not in result["message"]


def test_wrong_argument_types(make_pdf) -> None:
    make_pdf(["alpha"], "types.pdf")
    assert ingest_book(3)["error_code"] == "invalid_argument"
    assert ingest_book("")["error_code"] == "invalid_argument"
    assert ingest_book("types.pdf", title=3)["error_code"] == "invalid_argument"


def test_busy_when_lock_is_held(make_pdf, db_path: Path) -> None:
    make_pdf(["alpha"], "busy.pdf")
    module = importlib.import_module("src.tools.ingest_book")
    module._ingest_lock.acquire()
    try:
        result = ingest_book("busy.pdf")
    finally:
        module._ingest_lock.release()

    assert result["error_code"] == "busy"
    assert repository_list_books(db_path=db_path) == []


def test_logging_does_not_contain_private_values(
    make_pdf,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    make_pdf(["PRIVATE_PAGE_TEXT_123"], "PRIVATE_FILE_NAME.pdf")

    result = ingest_book("PRIVATE_FILE_NAME.pdf", title="PRIVATE_TITLE_123")

    assert result["status"] == "ok"
    assert "PRIVATE_FILE_NAME" not in caplog.text
    assert "PRIVATE_TITLE_123" not in caplog.text
    assert "PRIVATE_PAGE_TEXT_123" not in caplog.text
    assert "file_name=<redacted>" in caplog.text


@pytest.mark.ocr
def test_real_ocr_engine(make_scanned_pdf) -> None:
    make_scanned_pdf(["Hello world from OCR"], "real-ocr.pdf")

    result = ingest_book("real-ocr.pdf", title="Real OCR")

    assert result["status"] == "ok", result
    assert result["pages"]["ocr"] == 1
    assert result["mean_ocr_confidence"] >= 0.8
    pages = get_pages(title="Real OCR")
    assert pages["pages"][0]["method"] == "ocr"
    assert pages["pages"][0]["confidence"] >= 0.8
