from __future__ import annotations

import logging
import threading

from config import settings
from src.database import repository
from src.ingestion.errors import (
    DuplicateBookError,
    EmptyInputError,
    IngestionError,
    InvalidFormatError,
    InvalidTitleError,
    LowConfidenceError,
    NoTextError,
    OcrEngineError,
    PdfReadError,
)
from src.ingestion.pipeline import ingest_pdf

from . import runtime
from .paths import resolve_input_path
from .schemas import (
    IngestBookResult,
    IngestedBook,
    PageCounts,
    ToolFailure,
)

logger = logging.getLogger(__name__)
_ingest_lock = threading.Lock()


def _map_ingestion_error(exc: IngestionError) -> ToolFailure:
    if isinstance(exc, InvalidFormatError):
        return ToolFailure(
            "invalid_format",
            "Only PDF files can be ingested. Convert images to PDF first.",
        )
    if isinstance(exc, EmptyInputError):
        return ToolFailure("empty_input", "The PDF is empty or has no pages.")
    if isinstance(exc, PdfReadError):
        return ToolFailure(
            "pdf_unreadable",
            "The PDF could not be read; it may be damaged or password protected.",
        )
    if isinstance(exc, DuplicateBookError):
        return ToolFailure(
            "duplicate_book",
            "This book is already in the library. Use list_books to see it.",
        )
    if isinstance(exc, NoTextError):
        return ToolFailure(
            "no_text",
            "No text could be found in the book, even with OCR.",
        )
    if isinstance(exc, LowConfidenceError):
        return ToolFailure(
            "low_confidence",
            "OCR confidence is below the minimum; nothing was saved. "
            "Try a clearer scan.",
            {
                "page_number": exc.page_number,
                "confidence": exc.confidence,
                "threshold": exc.threshold,
            },
        )
    if isinstance(exc, OcrEngineError):
        return ToolFailure(
            "ocr_unavailable",
            "OCR is not available. Check that Tesseract and its language data are installed.",
        )
    if isinstance(exc, InvalidTitleError):
        return ToolFailure("invalid_title", "The title is invalid or too long.")
    return ToolFailure("ingestion_failed", "The book could not be ingested.")


def _empty_warning(count: int) -> list[str]:
    if count == 0:
        return []
    suffix = "page has" if count == 1 else "pages have"
    return [f"{count} {suffix} no text"]


def _ocr_warning(count: int) -> list[str]:
    if count == 0:
        return []
    suffix = "page was" if count == 1 else "pages were"
    return [f"{count} {suffix} read with OCR"]


@runtime.tool_call("ingest_book")
def ingest_book(file_path: str, title: str | None = None) -> dict:
    if title is not None and not isinstance(title, str):
        raise ToolFailure("invalid_argument", "title must be a string or omitted.")
    if isinstance(title, str):
        if not title.strip():
            raise ToolFailure("invalid_title", "The title must not be empty.")
        if len(title) > settings.TITLE_MAX_CHARS:
            raise ToolFailure("invalid_title", "The title is too long.")

    path = resolve_input_path(file_path, runtime.get_input_dir())
    if not path.exists():
        raise ToolFailure(
            "file_not_found",
            "No file exists at that path inside the input folder.",
        )
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise ToolFailure(
            "invalid_format",
            "Only PDF files can be ingested. Convert images to PDF first.",
        )

    try:
        size_bytes = path.stat().st_size
    except OSError as exc:
        raise ToolFailure(
            "file_not_found",
            "The file could not be read.",
        ) from exc

    if size_bytes == 0:
        raise ToolFailure("empty_input", "The PDF is empty or has no pages.")
    if size_bytes > settings.TOOLS_MAX_FILE_MB * 1024 * 1024:
        raise ToolFailure(
            "file_too_large",
            "The PDF is larger than the allowed size limit.",
        )

    if not _ingest_lock.acquire(blocking=False):
        raise ToolFailure(
            "busy",
            "Another book is being ingested. Try again later.",
        )

    try:
        try:
            with runtime._redact_ingestion_logging():
                book_id = ingest_pdf(
                    path,
                    db_path=runtime.get_db_path(),
                    ocr_engine=runtime.get_ocr_engine(),
                    title=title,
                )
        except IngestionError as exc:
            raise _map_ingestion_error(exc) from None
        except FileNotFoundError as exc:
            raise ToolFailure(
                "file_not_found",
                "The file could not be found.",
            ) from exc

        book = repository.get_book(book_id, db_path=runtime.get_db_path())
        if book is None:
            raise ToolFailure(
                "ingestion_failed",
                "The book was saved but its summary could not be read.",
            )
        pages = repository.get_pages(book_id, db_path=runtime.get_db_path())
        text_pages = sum(1 for page in pages if page.method == "text")
        ocr_pages = sum(1 for page in pages if page.method == "ocr")
        empty_pages = sum(1 for page in pages if not page.content.strip())
        ocr_scores = [
            page.confidence
            for page in pages
            if page.method == "ocr" and page.confidence is not None
        ]
        mean_confidence = (
            sum(ocr_scores) / len(ocr_scores) if ocr_scores else None
        )

        logger.info(
            "ingestion summary book_id=%d file_ext=%s size_bytes=%d "
            "text_pages=%d ocr_pages=%d empty_pages=%d",
            book.id,
            path.suffix.lower(),
            size_bytes,
            text_pages,
            ocr_pages,
            empty_pages,
        )

        result = IngestBookResult(
            book=IngestedBook(
                book_id=book.id,
                title=book.title,
                total_pages=book.total_pages,
                status=book.status,
            ),
            pages=PageCounts(
                text=text_pages,
                ocr=ocr_pages,
                empty=empty_pages,
            ),
            mean_ocr_confidence=mean_confidence,
            warnings=_empty_warning(empty_pages) + _ocr_warning(ocr_pages),
        )
        return result.model_dump()
    finally:
        _ingest_lock.release()
