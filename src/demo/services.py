from __future__ import annotations

import logging
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
import shutil
from config import settings
from src.database import repository
from src.generator.schemas import QueryResponse
from src.generator.service import answer_query
from src.harness import (
    HarnessDeps,
    HarnessResult,
    run_ingest,
    run_library,
    run_read,
    stage_pdf,
    unstage,
)
from src.ingestion.errors import IngestionError
from src.ingestion.image_to_pdf import images_to_pdf
from src.ingestion.pipeline import ingest_pdf

from . import validation
from .messages import message_for_code, message_for_exception

logger = logging.getLogger(__name__)
_ingest_lock = threading.Lock()
_UNSAFE_CHARS = re.compile(r"[^\w\s.()\-]")
_DIGITS = re.compile(r"(\d+)")


class LlmLike(Protocol):
    def generate_text(self, system_prompt: str, user_prompt: str) -> str: ...

    def generate_json(
        self, system_prompt: str, user_prompt: str, schema: type[Any]
    ) -> Any: ...


class OcrEngineLike(Protocol):
    def recognize(self, image: Any) -> Any: ...


@dataclass(frozen=True)
class UploadedItem:
    name: str
    data: bytes


@dataclass(frozen=True)
class PageInfo:
    page_number: int
    method: str
    confidence: float | None


@dataclass(frozen=True)
class BookSummary:
    book_id: int
    title: str
    total_pages: int
    status: str
    text_pages: int
    ocr_pages: int
    empty_pages: int
    mean_ocr_confidence: float | None
    pages: list[PageInfo] = field(default_factory=list)


@dataclass(frozen=True)
class LibraryBook:
    book_id: int
    title: str
    total_pages: int
    status: str


@dataclass(frozen=True)
class IngestResult:
    status: str
    book: BookSummary | None = None
    error_code: str | None = None
    message: str | None = None


def get_db_path() -> Path:
    return settings.DATABASE_PATH


def get_llm() -> LlmLike | None:
    return None


def get_ocr_engine() -> OcrEngineLike | None:
    return None


def generator_available() -> bool:
    return bool(settings.GEMINI_API_KEY)


def safe_stem(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    stem = Path(base).stem
    cleaned = _UNSAFE_CHARS.sub("_", stem).strip(". ")
    cleaned = cleaned[:100].strip(". ")
    return cleaned or "book"


def _natural_key(name: str) -> tuple[Any, ...]:
    parts = _DIGITS.split(name)
    return tuple(int(part) if part.isdigit() else part.lower() for part in parts)


def _write_uploads(items: list[UploadedItem], kind: str, root: Path) -> tuple[Path, str]:
    if kind == "pdf":
        item = items[0]
        path = root / f"{safe_stem(item.name)}.pdf"
        path.write_bytes(item.data)
        return path, safe_stem(item.name)

    ordered = sorted(items, key=lambda item: _natural_key(item.name))
    paths: list[Path] = []
    for index, item in enumerate(ordered, start=1):
        suffix = Path(item.name).suffix.lower()
        path = root / f"img_{index:03d}{suffix}"
        path.write_bytes(item.data)
        paths.append(path)
    return paths, ""


def _build_summary(book_id: int, db_path: Path) -> BookSummary:
    book = repository.get_book(book_id, db_path=db_path)
    if book is None:
        raise RuntimeError("book missing after ingestion")
    pages = repository.get_pages(book_id, db_path=db_path)
    page_info = [
        PageInfo(
            page_number=page.page_number,
            method=page.method,
            confidence=None if page.confidence is None else page.confidence * 100,
        )
        for page in pages
    ]
    ocr_scores = [
        page.confidence * 100
        for page in pages
        if page.method == "ocr" and page.confidence is not None
    ]
    return BookSummary(
        book_id=book.id,
        title=book.title,
        total_pages=book.total_pages,
        status=book.status,
        text_pages=sum(
            1
            for page in pages
            if page.method == "text" and bool(page.content.strip())
        ),
        ocr_pages=sum(1 for page in pages if page.method == "ocr"),
        empty_pages=sum(1 for page in pages if not page.content.strip()),
        mean_ocr_confidence=(
            sum(ocr_scores) / len(ocr_scores) if ocr_scores else None
        ),
        pages=page_info,
    )


def ingest_upload(
    items: list[UploadedItem],
    kind: str,
    book_name: str,
    chunk_size: int,
    overlap_size: int,
) -> IngestResult:
    if not _ingest_lock.acquire(blocking=False):
        logger.warning("ingestion rejected status=busy")
        return IngestResult(
            status="error",
            error_code="busy",
            message=message_for_code("busy"),
        )

    started = time.perf_counter()
    try:
        total_bytes = sum(len(item.data) for item in items)
        logger.info(
            "upload received kind=%s files=%d total_bytes=%d",
            kind,
            len(items),
            total_bytes,
        )
        with tempfile.TemporaryDirectory() as raw_root:
            root = Path(raw_root)
            source, _ = _write_uploads(items, kind, root)
            if kind == "images":
                target = root / f"{safe_stem(book_name)}.pdf"
                source = images_to_pdf(source, target)

            logger.info("ingestion started kind=%s", kind)
            db_path = get_db_path()
            title = None if kind == "images" else book_name
            book_id = ingest_pdf(
                source,
                db_path=db_path,
                chunk_size=chunk_size,
                overlap_size=overlap_size,
                ocr_engine=get_ocr_engine(),
                title=title,
            )
            summary = _build_summary(book_id, db_path)
            logger.info(
                "ingestion finished status=ok book_id=%d pages=%d elapsed_seconds=%.3f",
                book_id,
                summary.total_pages,
                time.perf_counter() - started,
            )
            return IngestResult(status="ok", book=summary)
    except IngestionError as exc:
        code, message = message_for_exception(exc)
        logger.info(
            "ingestion finished status=error error_code=%s elapsed_seconds=%.3f",
            code,
            time.perf_counter() - started,
        )
        return IngestResult(status="error", error_code=code, message=message)
    except Exception as exc:
        logger.exception(
            "ingestion finished status=error error_type=%s",
            type(exc).__name__,
        )
        return IngestResult(
            status="error",
            error_code="internal_error",
            message=message_for_code("internal_error"),
        )
    finally:
        _ingest_lock.release()


def list_library() -> list[LibraryBook]:
    return [
        LibraryBook(
            book_id=book.id,
            title=book.title,
            total_pages=book.total_pages,
            status=book.status,
        )
        for book in repository.list_books(db_path=get_db_path())
    ]


def ask(query: str) -> QueryResponse:
    started = time.perf_counter()
    logger.info("question submitted query_chars=%d", len(query))
    try:
        response = answer_query(query, db_path=get_db_path(), llm=get_llm())
        logger.info(
            "answer returned status=%s intent=%s error_code=%s elapsed_seconds=%.3f",
            response.status,
            response.intent,
            response.error_code,
            time.perf_counter() - started,
        )
        return response
    except Exception as exc:
        logger.exception(
            "answer returned status=error error_type=%s",
            type(exc).__name__,
        )
        return QueryResponse(status="error", error_code="internal_error")


def get_harness_deps() -> HarnessDeps | None:
    return None


def _busy_result() -> HarnessResult:
    return HarnessResult(
        flow="ingest",
        status="error",
        error_code="busy",
        error_message=message_for_code("busy"),
    )


def harness_library(
    title_contains: str | None = None,
    only_completed: bool = False,
    on_event=None,
) -> HarnessResult:
    logger.info("harness run started flow=library")
    try:
        return run_library(
            title_contains,
            only_completed,
            deps=get_harness_deps(),
            on_event=on_event,
        )
    except Exception as exc:
        logger.exception(
            "harness run failed flow=library error_type=%s", type(exc).__name__
        )
        return HarnessResult(
            flow="library",
            status="error",
            error_code="internal_error",
            error_message=message_for_code("internal_error"),
        )


def harness_ingest(
    item: UploadedItem, title: str | None = None, on_event=None
) -> HarnessResult:
    if not _ingest_lock.acquire(blocking=False):
        logger.warning("harness ingestion rejected status=busy")
        return _busy_result()

    staged: str | None = None
    try:
        kind = validation.validate_uploads(
            [(item.name, item.data)], settings.DEMO_MAX_UPLOAD_MB, 1
        )
        if kind != "pdf":
            raise validation.DemoValidationError("unsupported_type")
        staged = stage_pdf(item.name, item.data)
        logger.info("harness run started flow=ingest")
        result = run_ingest(
            staged,
            title,
            deps=get_harness_deps(),
            on_event=on_event,
        )
        if result.status != "passed":
            unstage(staged)
        return result
    except validation.DemoValidationError as exc:
        logger.warning("harness upload validation failed code=%s", exc.code)
        if staged is not None:
            unstage(staged)
        return HarnessResult(
            flow="ingest",
            status="rejected",
            error_code=exc.code,
            error_message=message_for_code(exc.code),
        )
    except Exception as exc:
        logger.exception(
            "harness run failed flow=ingest error_type=%s", type(exc).__name__
        )
        if staged is not None:
            unstage(staged)
        return HarnessResult(
            flow="ingest",
            status="error",
            error_code="internal_error",
            error_message=message_for_code("internal_error"),
        )
    finally:
        _ingest_lock.release()


def harness_read(
    request: str,
    book_id: int | None = None,
    on_event=None,
) -> HarnessResult:
    logger.info("harness run started flow=read")
    try:
        return run_read(
            request,
            book_id=book_id,
            deps=get_harness_deps(),
            on_event=on_event,
        )
    except Exception as exc:
        logger.exception(
            "harness run failed flow=read error_type=%s", type(exc).__name__
        )
        return HarnessResult(
            flow="read",
            status="error",
            error_code="internal_error",
            error_message=message_for_code("internal_error"),
        )
