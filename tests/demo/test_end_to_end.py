from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pymupdf as fitz
import pytest
from PIL import Image, ImageDraw

from config import settings
from src.database.connection import connect
from src.demo import messages, services
from src.generator.schemas import ParsedQuery
from src.ingestion import validators as ingestion_validators
from src.ingestion.Extract_OCR import OcrResult, TesseractEngine

from demo_app_helpers import FakeLlm, FakeOcrEngine, make_app

_FAKE_KEY = "test-key-123"


def _make_pdf(texts: list[str], tmp_path: Path, name: str) -> bytes:
    path = tmp_path / name
    document = fitz.open()
    for text in texts:
        page = document.new_page()
        page.insert_text((72, 72), text)
    document.save(path)
    document.close()
    return path.read_bytes()


def _make_scanned_pdf(
    text: str, tmp_path: Path, name: str, fontsize: float = 24
) -> bytes:
    path = tmp_path / name
    source = fitz.open()
    page = source.new_page()
    page.insert_text((72, 72), text, fontsize=fontsize)
    image_bytes = page.get_pixmap(dpi=300).tobytes("png")
    output = fitz.open()
    scanned = output.new_page(width=page.rect.width, height=page.rect.height)
    scanned.insert_image(scanned.rect, stream=image_bytes)
    output.save(path)
    output.close()
    source.close()
    return path.read_bytes()


def _make_image(text: str, tmp_path: Path, name: str) -> bytes:
    path = tmp_path / name
    image = Image.new("RGB", (600, 180), "white")
    ImageDraw.Draw(image).text((20, 60), text, fill="black")
    image.save(path)
    return path.read_bytes()


def _texts(at: Any) -> str:
    parts: list[str] = []
    for group in (
        at.caption,
        at.error,
        at.expander,
        at.info,
        at.markdown,
        at.success,
        at.warning,
        at.title,
        at.header,
        at.subheader,
    ):
        for element in group:
            parts.append(str(getattr(element, "value", getattr(element, "label", ""))))
    for table in at.table:
        parts.append(str(getattr(table, "value", "")))
    return "\n".join(parts)


def _metric_value(at: Any, label: str) -> str:
    for metric in at.metric:
        if getattr(metric, "label", "") == label:
            return str(getattr(metric, "value", ""))
    raise AssertionError(f"metric not found: {label}")


def _ingest(
    at: Any, name: str, data: bytes, mime: str, book_name: str | None = None
) -> None:
    at.file_uploader[0].upload(name, data, mime)
    at.text_input(key="book_name").set_value(book_name or Path(name).stem)
    at.form_submit_button(key="ingest_submit").click().run()


def _ask(at: Any, question: str) -> None:
    at.text_area(key="question").set_value(question)
    at.form_submit_button(key="ask_submit").click().run()


def _row_counts(db_path: Path) -> tuple[int, int, int, int]:
    with connect(db_path=db_path) as connection:
        return tuple(
            int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("books", "pages", "chunks", "page_chunk")
        )


def test_native_pdf_content_end_to_end_through_app(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page_text = "NATIVE PAGE ONE"
    pdf_bytes = _make_pdf([page_text], tmp_path, "native.pdf")
    llm = FakeLlm(
        parsed=ParsedQuery(
            intent="get_content", book_title="Tên riêng", start_page=1, end_page=1
        )
    )
    monkeypatch.setattr(services, "get_llm", lambda: llm)

    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ingest(at, "native.pdf", pdf_bytes, "application/pdf", book_name="Tên riêng")

    assert not at.exception
    assert messages.INGEST_SUCCESS in _texts(at)
    assert messages.STORED_TITLE.format(title="Tên riêng") in _texts(at)
    assert _metric_value(at, messages.METRIC_OCR_PAGES) == "0"
    log_text = (tmp_path / "logs" / "demo.log").read_text(encoding="utf-8")
    assert "native.pdf" not in log_text
    assert "file_name=<redacted>" in log_text
    _ask(at, "Cho nội dung sách Tên riêng trang 1")

    assert not at.exception
    assert messages.ANSWER_HEADER_CONTENT.format(
        title="Tên riêng", start=1, end=1
    ) in _texts(at)
    assert page_text in at.text_area(key="answer_content").value
    assert [book.title for book in services.list_library()] == ["Tên riêng"]


def test_scanned_pdf_summary_end_to_end_through_app(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_bytes = _make_scanned_pdf("SCANNED PAGE ONE", tmp_path, "scanned.pdf")
    engine = FakeOcrEngine(default=OcrResult("OCR PAGE TEXT", 92.0))
    llm = FakeLlm(
        parsed=ParsedQuery(intent="summarize", book_title="Sách scan"),
        texts=["Tóm tắt OCR"],
    )
    monkeypatch.setattr(services, "get_ocr_engine", lambda: engine)
    monkeypatch.setattr(services, "get_llm", lambda: llm)

    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ingest(at, "scanned.pdf", pdf_bytes, "application/pdf", book_name="Sách scan")

    assert not at.exception
    assert _metric_value(at, messages.METRIC_OCR_PAGES) == "1"
    assert _metric_value(at, messages.METRIC_MEAN_CONFIDENCE) == "92.0%"
    _ask(at, "Tóm tắt sách Sách scan")

    assert not at.exception
    assert messages.ANSWER_HEADER_SUMMARY.format(
        title="Sách scan", start=1, end=1
    ) in _texts(at)
    assert "Tóm tắt OCR" in _texts(at)
    assert "Sách scan" in [book.title for book in services.list_library()]


def test_images_content_end_to_end_in_file_name_order(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page_two = _make_image("PAGE TWO", tmp_path, "page2.png")
    page_one = _make_image("PAGE ONE", tmp_path, "page1.png")
    engine = FakeOcrEngine(
        results=[
            OcrResult("PAGE ONE", 95.0),
            OcrResult("PAGE TWO", 94.0),
        ]
    )
    llm = FakeLlm(parsed=ParsedQuery(intent="get_content", book_title="Picture Book"))
    monkeypatch.setattr(services, "get_ocr_engine", lambda: engine)
    monkeypatch.setattr(services, "get_llm", lambda: llm)

    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    at.file_uploader[0].set_value(
        [
            ("page2.png", page_two, "image/png"),
            ("page1.png", page_one, "image/png"),
        ]
    )
    at.text_input(key="book_name").set_value("Picture Book")
    at.form_submit_button(key="ingest_submit").click().run()

    assert not at.exception
    assert messages.STORED_TITLE.format(title="Picture Book") in _texts(at)
    _ask(at, "Cho nội dung sách Picture Book")

    assert not at.exception
    content = at.text_area(key="answer_content").value
    assert "PAGE ONE" in content
    assert "PAGE TWO" in content
    assert content.index("PAGE ONE") < content.index("PAGE TWO")


def test_duplicate_pdf_end_to_end_keeps_one_book(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_bytes = _make_pdf(["DUPLICATE PAGE"], tmp_path, "duplicate.pdf")
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ingest(at, "duplicate.pdf", pdf_bytes, "application/pdf")
    _ingest(at, "duplicate.pdf", pdf_bytes, "application/pdf")

    assert not at.exception
    assert messages.INGESTION_MESSAGES["duplicate_book"] in _texts(at)
    assert [book.title for book in services.list_library()] == ["duplicate"]


def test_low_confidence_end_to_end_stores_no_rows(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _row_counts(db_path)
    pdf_bytes = _make_scanned_pdf("BLURRY PAGE", tmp_path, "blurry.pdf")
    engine = FakeOcrEngine(default=OcrResult("UNCERTAIN TEXT", 79.0))
    monkeypatch.setattr(services, "get_ocr_engine", lambda: engine)

    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ingest(at, "blurry.pdf", pdf_bytes, "application/pdf")

    assert not at.exception
    assert "Trang 1 chỉ đạt 79/100; mức tối thiểu là 80/100." in _texts(at)
    assert _row_counts(db_path) == before


def test_invalid_upload_end_to_end_does_not_change_rows(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = _row_counts(db_path)
    monkeypatch.setattr(
        ingestion_validators,
        "IMAGE_SUFFIXES",
        (*ingestion_validators.IMAGE_SUFFIXES, ".txt"),
    )
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].set_value([("notes.txt", b"not a book", "text/plain")])
    at.form_submit_button(key="ingest_submit").click().run()

    assert not at.exception
    assert messages.VALIDATION_MESSAGES["unsupported_type"] in _texts(at)
    assert _row_counts(db_path) == before


@pytest.mark.ocr
def test_real_ocr_ingestion_through_demo_service(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not (settings.TESSERACT_CMD or shutil.which("tesseract")):
        pytest.skip("Tesseract is not installed")
    try:
        engine = TesseractEngine(languages="eng")
    except Exception as exc:
        pytest.skip(f"Tesseract is unavailable: {type(exc).__name__}")

    pdf_bytes = _make_scanned_pdf(
        "HELLO WORLD", tmp_path, "real_ocr.pdf", fontsize=36
    )
    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    monkeypatch.setattr(services, "get_ocr_engine", lambda: engine)
    result = services.ingest_upload(
        [services.UploadedItem("real_ocr.pdf", pdf_bytes)],
        "pdf",
        "Sách OCR thật",
        settings.CHUNK_SIZE,
        settings.CHUNK_OVERLAP,
    )

    assert result.status == "ok"
    assert result.book is not None
    assert result.book.ocr_pages >= 1
    assert result.book.mean_ocr_confidence is not None
    assert result.book.mean_ocr_confidence >= settings.OCR_MIN_CONFIDENCE


@pytest.mark.llm
def test_real_llm_question_through_demo_service(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not settings.GEMINI_API_KEY:
        pytest.skip("GEMINI_API_KEY is not set")

    pdf_bytes = _make_pdf(["REAL LLM PAGE"], tmp_path, "Llm Book.pdf")
    monkeypatch.setattr(services, "get_db_path", lambda: db_path)
    result = services.ingest_upload(
        [services.UploadedItem("Llm Book.pdf", pdf_bytes)],
        "pdf",
        "Llm Book",
        settings.CHUNK_SIZE,
        settings.CHUNK_OVERLAP,
    )

    assert result.status == "ok"
    response = services.ask("Cho nội dung sách Llm Book trang 1")

    assert response.status == "ok"
    assert "REAL LLM PAGE" in (response.content or "")
