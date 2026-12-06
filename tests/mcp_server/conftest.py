from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from config.logging_config import HANDLER_TAG
from src.database.init_db import init_db
from src.database.repository import (
    PageData,
    create_book,
    insert_pages,
    soft_delete_book,
)
from src.ingestion.Extract_OCR import OcrResult
from src.tools import runtime


class FakeOcrEngine:
    def __init__(
        self,
        results: list[OcrResult] | None = None,
        default: OcrResult | None = None,
        started: threading.Event | None = None,
        release: threading.Event | None = None,
    ) -> None:
        self.results = list(results or [])
        self.default = default or OcrResult("", None)
        self.started = started
        self.release = release
        self.calls: list[tuple[int, int]] = []

    def recognize(self, image) -> OcrResult:
        self.calls.append(image.size)
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            self.release.wait(5)
        index = len(self.calls) - 1
        return self.results[index] if index < len(self.results) else self.default


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def clean_logging():
    root = logging.getLogger()
    previous_level = root.level
    yield
    for handler in list(root.handlers):
        if getattr(handler, HANDLER_TAG, False):
            root.removeHandler(handler)
            handler.close()
    root.setLevel(previous_level)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "mcp.db"
    init_db(path)
    return path


@pytest.fixture
def input_dir(tmp_path: Path) -> Path:
    path = tmp_path / "inbox"
    path.mkdir()
    return path


@pytest.fixture
def fake_engine() -> FakeOcrEngine:
    return FakeOcrEngine()


@pytest.fixture(autouse=True)
def tools_environment(monkeypatch, db_path: Path, input_dir: Path, fake_engine):
    monkeypatch.setattr(runtime, "get_db_path", lambda: db_path)
    monkeypatch.setattr(runtime, "get_input_dir", lambda: input_dir)
    monkeypatch.setattr(runtime, "get_ocr_engine", lambda: fake_engine)
    return fake_engine


@pytest.fixture
def make_pdf(input_dir: Path):
    def _make(texts: list[str], name: str = "sample.pdf") -> Path:
        path = input_dir / name
        document = fitz.open()
        for text in texts:
            page = document.new_page()
            if text:
                page.insert_text((72, 72), text)
        document.save(path)
        document.close()
        return path

    return _make


@pytest.fixture
def make_scanned_pdf(input_dir: Path):
    def _make(texts: list[str], name: str = "scanned.pdf") -> Path:
        path = input_dir / name
        source = fitz.open()
        output = fitz.open()
        for text in texts:
            native_page = source.new_page()
            if text:
                native_page.insert_text((72, 72), text)
            image_bytes = native_page.get_pixmap(dpi=300).tobytes("png")
            page = output.new_page(
                width=native_page.rect.width,
                height=native_page.rect.height,
            )
            page.insert_image(page.rect, stream=image_bytes)
        output.save(path)
        output.close()
        source.close()
        return path

    return _make


@pytest.fixture
def library(db_path: Path) -> SimpleNamespace:
    main = create_book(
        "Đắc Nhân Tâm",
        "dac.pdf",
        "hash-dac",
        12,
        "completed",
        db_path,
    )
    pages = [
        PageData(number, f"SECRET_BOOK_TEXT_987 page {number}", "text")
        for number in range(1, 13)
    ]
    pages[3] = PageData(4, "", "text")
    pages[4] = PageData(5, "OCR page five", "ocr", 0.9)
    pages[5] = PageData(6, "OCR page six", "ocr", 0.8)
    insert_pages(main.id, pages, db_path)

    basic = create_book(
        "Python Cơ Bản",
        "basic.pdf",
        "hash-basic",
        8,
        "completed",
        db_path,
    )
    insert_pages(
        basic.id,
        [PageData(number, f"basic page {number}", "text") for number in range(1, 9)],
        db_path,
    )
    advanced = create_book(
        "Python Nâng Cao",
        "advanced.pdf",
        "hash-advanced",
        9,
        "completed",
        db_path,
    )
    insert_pages(
        advanced.id,
        [
            PageData(number, f"advanced page {number}", "text")
            for number in range(1, 10)
        ],
        db_path,
    )
    processing = create_book(
        "Sách Đang Xử Lý",
        "processing.pdf",
        "hash-processing",
        3,
        "processing",
        db_path,
    )
    deleted = create_book(
        "Sách Đã Xóa",
        "deleted.pdf",
        "hash-deleted",
        4,
        "completed",
        db_path,
    )
    soft_delete_book(deleted.id, db_path)
    return SimpleNamespace(
        main=main,
        pages=pages,
        basic=basic,
        advanced=advanced,
        processing=processing,
        deleted=deleted,
    )


@pytest.fixture
def result_payload():
    def _unwrap(result) -> dict:
        structured = getattr(result, "structuredContent", None)
        if structured is not None:
            return structured
        texts = [
            item.text
            for item in result.content
            if getattr(item, "type", None) == "text"
        ]
        assert texts, "tool result has no text content"
        return json.loads(texts[0])

    return _unwrap
