from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ParsedRequest(BaseModel):
    intent: Literal["summarize", "get_content", "unsupported"]
    book_title: str | None = None
    start_page: int | float | str | bool | None = None
    end_page: int | float | str | bool | None = None
    unsupported_reason: str | None = None


class BookRef(BaseModel):
    book_id: int
    title: str
    total_pages: int
    status: str


class Batch(BaseModel):
    batch_id: int
    start_page: int
    end_page: int


class LibraryPlan(BaseModel):
    flow: Literal["library"] = "library"
    title_contains: str | None = None
    only_completed: bool = False


class IngestPlan(BaseModel):
    flow: Literal["ingest"] = "ingest"
    file_name: str
    title: str | None = None
    size_bytes: int
    total_pages: int
    estimated_ocr_pages: int
    expectations: dict[str, Any] = Field(default_factory=dict)


class ReadPlan(BaseModel):
    flow: Literal["read"] = "read"
    intent: Literal["summarize", "get_content"]
    book: BookRef
    start_page: int
    end_page: int
    batches: list[Batch]
    expectations: dict[str, Any] = Field(default_factory=dict)
    estimated_llm_calls: int
    language_hint: str = "en"


class BatchResult(BaseModel):
    batch_id: int
    start_page: int
    end_page: int
    pages: list[int] = Field(default_factory=list)
    summary: str | None = None


class GeneratorOutput(BaseModel):
    flow: str
    ok: bool = True
    error_code: str | None = None
    error_message: str | None = None
    tool_calls: int = 0
    llm_calls: int = 0

    books: list[dict[str, Any]] = Field(default_factory=list)
    count: int = 0
    truncated: bool = False

    tool_result: dict[str, Any] | None = None
    books_before: list[int] = Field(default_factory=list)

    pages_read: list[int] = Field(default_factory=list)
    batches: list[BatchResult] = Field(default_factory=list)
    final_text: str | None = None
    content: str | None = None
    next_page: int | None = None
    warnings: list[str] = Field(default_factory=list)
    page_texts: dict[int, str] = Field(default_factory=dict, exclude=True)


class Check(BaseModel):
    name: str
    passed: bool
    detail: str | None = None


class BatchGrade(BaseModel):
    faithfulness: int
    coverage: int
    outside_knowledge: bool = False
    language_ok: bool = True
    notes: str = ""


class FinalGrade(BaseModel):
    faithful_to_parts: int
    language_ok: bool = True
    structure_ok: bool = True
    notes: str = ""


class Feedback(BaseModel):
    batches_to_redo: list[int] = Field(default_factory=list)
    notes: dict[int, str] = Field(default_factory=dict)


class EvaluationReport(BaseModel):
    passed: bool
    checks: list[Check] = Field(default_factory=list)
    scores: dict[str, Any] = Field(default_factory=dict)
    feedback: Feedback | None = None
    repairable: bool = True


class HarnessEvent(BaseModel):
    stage: str
    round: int
    message: str


class HarnessResult(BaseModel):
    flow: str
    status: Literal["passed", "failed", "rejected", "error"]
    error_code: str | None = None
    error_message: str | None = None
    details: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    generator: dict[str, Any] | None = None
    evaluation: dict[str, Any] | None = None
    rounds: int = 0
    answer: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    stats: dict[str, Any] = Field(default_factory=dict)
    events: list[HarnessEvent] = Field(default_factory=list)
