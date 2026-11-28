from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from config import settings
from src.database import repository
from src.database.repository import BookRecord, PageRecord

from .errors import EmptyContentError
from .schemas import BookInfo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FormattedPage:
    page_number: int
    text: str


def _book_id(book: BookRecord | BookInfo) -> int:
    book_id = getattr(book, "book_id", None)
    return int(book_id) if book_id is not None else int(book.id)


def _page_list(numbers: Sequence[int]) -> str:
    joined = ", ".join(str(number) for number in numbers)
    return f"Page {joined}" if len(numbers) == 1 else f"Pages {joined}"


def get_pages(
    book: BookRecord | BookInfo,
    start: int,
    end: int,
    db_path: Path | None = None,
) -> list[PageRecord]:
    return repository.get_pages(
        _book_id(book), start_page=start, end_page=end, db_path=db_path
    )


def format_pages(pages: Sequence[PageRecord]) -> tuple[list[FormattedPage], list[str]]:
    parts: list[FormattedPage] = []
    warnings: list[str] = []
    empty_pages: list[int] = []
    ocr_pages: list[int] = []

    for page in pages:
        text = page.content or ""
        parts.append(
            FormattedPage(
                page_number=page.page_number,
                text=f"[Page {page.page_number}]\n{text}",
            )
        )
        if not text.strip():
            empty_pages.append(page.page_number)
        if page.method == "ocr":
            ocr_pages.append(page.page_number)

    if empty_pages:
        suffix = "has" if len(empty_pages) == 1 else "have"
        warnings.append(f"{_page_list(empty_pages)} {suffix} no text")
        logger.warning("empty pages count=%d", len(empty_pages))
    if ocr_pages:
        warnings.append(f"{_page_list(ocr_pages)} came from OCR")

    if not parts or len(empty_pages) == len(pages):
        raise EmptyContentError("No content in the requested page range")
    return parts, warnings


def limit_content(
    parts: Sequence[FormattedPage],
    max_chars: int | None = None,
) -> tuple[str, bool, int | None]:
    limit = settings.CONTENT_MAX_CHARS if max_chars is None else max_chars
    limit = max(0, limit)
    kept: list[str] = []
    used = 0

    for part in parts:
        addition = len(part.text) + (2 if kept else 0)
        if kept and used + addition > limit:
            return "\n\n".join(kept), True, part.page_number
        kept.append(part.text)
        used += addition

    return "\n\n".join(kept), False, None
