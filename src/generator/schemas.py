from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ParsedQuery(BaseModel):
    intent: Literal["summarize", "get_content", "unsupported"]
    book_title: str | None = None
    start_page: int | float | str | bool | None = None
    end_page: int | float | str | bool | None = None
    unsupported_reason: str | None = None


class BookInfo(BaseModel):
    book_id: int
    title: str
    total_pages: int


class QueryResponse(BaseModel):
    status: Literal["ok", "error"]
    intent: str | None = None
    book: BookInfo | None = None
    start_page: int | None = None
    end_page: int | None = None
    content: str | None = None
    summary: str | None = None
    truncated: bool = False
    next_page: int | None = None
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    candidates: list[BookInfo] = Field(default_factory=list)
