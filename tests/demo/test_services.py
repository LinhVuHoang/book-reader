from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path
from typing import Any

import pytest

from config import settings
from src.database.repository import (
    PageData,
    create_book,
    insert_pages,
    soft_delete_book,
)
from src.demo import services
from src.demo.messages import message_for_code
from src.demo.services import UploadedItem
from src.generator.schemas import QueryResponse
from src.ingestion.errors import (
    DuplicateBookError,
    EmptyInputError,
    IngestionError,
    InvalidFormatError,
    LowConfidenceError,
    NoTextError,
    OcrEngineError,
    PdfReadError,
)

from demo_app_helpers import FakeLlm, FakeOcrEngine

_PDF = b"%PDF-1.4\n"
_PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def tracked_tmpdir(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    created: list[Path] = []
    real = tempfile.TemporaryDirectory

    def factory(*args: Any, **kwargs: Any) -> Any:
        directory = real(*args, **kwargs)
        created.append(Path(directory.name))
        return directory

    monkeypatch.setattr(services.tempfile, "TemporaryDirectory", factory)
    return created


def _record_book(db_path: Path, fallback_title: str = "Sách thử"):
    def fake_ingest(
        file_path: str | Path,
        db_path: Path | None = None,
        chunk_size: int | None = None,
        overlap_size: int | None = None,
        ocr_engine: Any = None,
        title: str | None = None,
    ) -> int:
        book = create_book(
            title or fallback_title,
            str(file_path),
            uuid.uuid4().hex,
            3,
            "completed",
            db_path,
        )
        insert_pages(
            book.id,
            [
                PageData(1, "text", "text"),
                PageData(2, "ocr", "ocr", 0.92),
                PageData(3, "", "text"),
            ],
            db_path,
        )
        return book.id

    return fake_ingest


def _lock_is_free() -> bool:
    acquired = services._ingest_lock.acquire(blocking=False)
    if acquired:
        services._ingest_lock.release()
    return acquired


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("../../evil.pdf", "evil"),
        ("C:\\x\\y.pdf", "y"),
        ("a/b@#$.pdf", "b___"),
        ("a" * 120 + ".pdf", "a" * 100),
        ("", "book"),
        ("...", "book"),
    ],
)
def test_safe_stem_sanitizes_names(name: str, expected: str) -> None:
    assert services.safe_stem(name) == expected


def test_safe_stem_is_always_portable() -> None:
    stem = services.safe_stem("..\\dir\\a:b*?\"<>|c.pdf")
    assert stem
    assert not set(stem) & set("\\/:*?\"<>|")
    assert stem == stem.strip(". ")


def test_pdf_upload_uses_safe_temp_path_settings_and_engine(
    db_path: Path, tracked_tmpdir: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = FakeOcrEngine()
    calls: list[dict[str, Any]] = []

    def fake_ingest(file_path: str | Path, **kwargs: Any) -> int:
        calls.append({"path": Path(file_path), **kwargs})
        return _record_book(db_path, "Tên PDF")(file_path, **kwargs)

    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(services, "get_ocr_engine", lambda: engine)
    monkeypatch.setattr(services, "ingest_pdf", fake_ingest)

    result = services.ingest_upload(
        [UploadedItem("../../my book.pdf", _PDF)], "pdf", "Tên PDF", 500, 50
    )

    assert result.status == "ok"
    assert result.book is not None
    assert result.book.title == "Tên PDF"
    assert calls[0]["path"].parent == tracked_tmpdir[0]
    assert calls[0]["path"].name == "my book.pdf"
    assert calls[0]["db_path"] == db_path
    assert calls[0]["chunk_size"] == 500
    assert calls[0]["overlap_size"] == 50
    assert calls[0]["ocr_engine"] is engine
    assert calls[0]["title"] == "Tên PDF"
    assert not tracked_tmpdir[0].exists()
    assert _lock_is_free()


def test_images_are_converted_in_natural_order_with_safe_title(
    db_path: Path, tracked_tmpdir: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    converted: dict[str, Any] = {}

    def fake_images_to_pdf(image_paths: list[Path], output: str | Path) -> Path:
        converted["paths"] = list(image_paths)
        converted["data"] = [path.read_bytes() for path in image_paths]
        Path(output).write_bytes(_PDF)
        return Path(output)

    def fake_ingest(file_path: str | Path, **kwargs: Any) -> int:
        converted["title"] = Path(file_path).stem
        converted["title_arg"] = kwargs.get("title")
        return _record_book(db_path, Path(file_path).stem)(file_path, **kwargs)

    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(services, "images_to_pdf", fake_images_to_pdf)
    monkeypatch.setattr(services, "ingest_pdf", fake_ingest)

    result = services.ingest_upload(
        [
            UploadedItem("page10.png", _PNG + b"10"),
            UploadedItem("page2.png", _PNG + b"2"),
            UploadedItem("page1.png", _PNG + b"1"),
        ],
        "images",
        "Tên sách",
        1000,
        200,
    )

    assert result.status == "ok"
    assert converted["title"] == "Tên sách"
    assert converted["title_arg"] is None
    assert [path.name for path in converted["paths"]] == [
        "img_001.png",
        "img_002.png",
        "img_003.png",
    ]
    assert converted["data"] == [_PNG + b"1", _PNG + b"2", _PNG + b"10"]
    assert not tracked_tmpdir[0].exists()


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (InvalidFormatError("bad"), "invalid_format"),
        (EmptyInputError("empty"), "empty_input"),
        (PdfReadError("broken"), "pdf_read"),
        (DuplicateBookError("duplicate"), "duplicate_book"),
        (NoTextError("blank"), "no_text"),
        (LowConfidenceError(4, 79, 80), "low_confidence"),
        (OcrEngineError("missing"), "ocr_engine"),
        (IngestionError("other"), "ingestion_error"),
    ],
)
def test_domain_errors_return_mapped_result_and_release_resources(
    exc: Exception,
    code: str,
    db_path: Path,
    tracked_tmpdir: list[Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_ingest(*args: Any, **kwargs: Any) -> int:
        raise exc

    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(services, "ingest_pdf", fake_ingest)

    result = services.ingest_upload(
        [UploadedItem("book.pdf", _PDF)], "pdf", "Sách thử", 1000, 200
    )

    assert result.status == "error"
    assert result.error_code == code
    assert result.message
    if code == "low_confidence":
        assert "4" in result.message and "79" in result.message and "80" in result.message
    assert not tracked_tmpdir[0].exists()
    assert _lock_is_free()


def test_unexpected_ingestion_error_logs_once_and_releases_resources(
    db_path: Path,
    tracked_tmpdir: list[Path],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)

    def fake_ingest(*args: Any, **kwargs: Any) -> int:
        raise RuntimeError("boom")

    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(services, "ingest_pdf", fake_ingest)

    result = services.ingest_upload(
        [UploadedItem("book.pdf", _PDF)], "pdf", "Sách thử", 1000, 200
    )

    assert result.status == "error"
    assert result.error_code == "internal_error"
    assert result.message == message_for_code("internal_error")
    assert len([record for record in caplog.records if record.levelno == logging.ERROR]) == 1
    assert not tracked_tmpdir[0].exists()
    assert _lock_is_free()


def test_busy_lock_rejects_second_ingestion(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[bool] = []

    def fake_ingest(*args: Any, **kwargs: Any) -> int:
        called.append(True)
        return 1

    monkeypatch.setattr(services, "ingest_pdf", fake_ingest)
    assert services._ingest_lock.acquire(blocking=False)
    try:
        result = services.ingest_upload(
            [UploadedItem("book.pdf", _PDF)], "pdf", "Sách thử", 1000, 200
        )
    finally:
        services._ingest_lock.release()

    assert result.status == "error"
    assert result.error_code == "busy"
    assert result.message == message_for_code("busy")
    assert called == []
    assert _lock_is_free()


def test_summary_counts_pages_and_ocr_confidence(db_path: Path) -> None:
    book = create_book(
        "Đếm trang", "book.pdf", "hash-count", 4, "completed", db_path
    )
    insert_pages(
        book.id,
        [
            PageData(1, "text", "text"),
            PageData(2, "", "text"),
            PageData(3, "ocr", "ocr", 0.92),
            PageData(4, "", "ocr", 0.88),
        ],
        db_path,
    )

    summary = services._build_summary(book.id, db_path)

    assert summary.text_pages == 1
    assert summary.empty_pages == 2
    assert summary.ocr_pages == 2
    assert summary.mean_ocr_confidence == pytest.approx(90.0)
    assert [page.confidence for page in summary.pages] == [None, None, 92.0, 88.0]


def test_list_library_hides_soft_deleted_books(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = create_book("Giữ lại", "a.pdf", "hash-a", 2, "completed", db_path)
    removed = create_book("Xóa", "b.pdf", "hash-b", 3, "completed", db_path)
    soft_delete_book(removed.id, db_path)
    monkeypatch.setattr(services, "get_db_path", lambda: db_path)

    library = services.list_library()

    assert [book.book_id for book in library] == [kept.id]
    assert library[0].title == "Giữ lại"
    assert library[0].total_pages == 2


def test_list_library_uses_default_db_path(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    create_book("Giữ lại", "a.pdf", "hash-a", 2, "completed", db_path)
    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    library = services.list_library()
    assert len(library) == 1


def test_ask_returns_answer_query_response(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLlm()
    captured: dict[str, Any] = {}
    expected = QueryResponse(status="ok", intent="get_content", content="nội dung")

    def fake_answer(query: str, *, db_path: Any, llm: Any) -> QueryResponse:
        captured.update(query=query, db_path=db_path, llm=llm)
        return expected

    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(services, "get_llm", lambda: llm)
    monkeypatch.setattr(services, "answer_query", fake_answer)

    assert services.ask("câu hỏi") is expected
    assert captured == {"query": "câu hỏi", "db_path": db_path, "llm": llm}


def test_ask_wraps_unexpected_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.ERROR)

    def fake_answer(*args: Any, **kwargs: Any) -> QueryResponse:
        raise RuntimeError("boom")

    monkeypatch.setattr(services, "answer_query", fake_answer)

    response = services.ask("câu hỏi")

    assert response.status == "error"
    assert response.error_code == "internal_error"
    assert len([record for record in caplog.records if record.levelno == logging.ERROR]) == 1


def test_generator_available_follows_key_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "GEMINI_API_KEY", None)
    assert services.generator_available() is False
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-123")
    assert services.generator_available() is True
