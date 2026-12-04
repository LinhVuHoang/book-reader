from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

MAX_TITLE_ARG_CHARS = 200

ERROR_CODES = frozenset(
    {
        "invalid_argument",
        "internal_error",
        "path_not_allowed",
        "file_not_found",
        "invalid_format",
        "file_too_large",
        "empty_input",
        "pdf_unreadable",
        "duplicate_book",
        "no_text",
        "low_confidence",
        "ocr_unavailable",
        "invalid_title",
        "busy",
        "ingestion_failed",
        "book_not_found",
        "ambiguous_book",
        "book_not_ready",
        "invalid_page_range",
        "page_out_of_range",
        "empty_content",
    }
)


class ToolFailure(Exception):
    def __init__(
        self,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.error_code = error_code
        self.message = message
        self.details = details
        super().__init__(message)


class ErrorResult(BaseModel):
    status: Literal["error"] = "error"
    error_code: str
    message: str
    details: dict[str, Any] | None = None


class BookInfo(BaseModel):
    book_id: int
    title: str
    total_pages: int


class BookListItem(BookInfo):
    status: str


class ListBooksResult(BaseModel):
    status: Literal["ok"] = "ok"
    count: int
    truncated: bool
    books: list[BookListItem]


class PageItem(BaseModel):
    page_number: int
    text: str
    method: str
    confidence: float | None = None


class GetPagesResult(BaseModel):
    status: Literal["ok"] = "ok"
    book: BookInfo
    start_page: int
    end_page: int
    pages: list[PageItem]
    truncated: bool = False
    next_page: int | None = None
    warnings: list[str] = Field(default_factory=list)


class IngestedBook(BaseModel):
    book_id: int
    title: str
    total_pages: int
    status: str


class PageCounts(BaseModel):
    text: int
    ocr: int
    empty: int


class IngestBookResult(BaseModel):
    status: Literal["ok"] = "ok"
    book: IngestedBook
    pages: PageCounts
    mean_ocr_confidence: float | None = None
    warnings: list[str] = Field(default_factory=list)
