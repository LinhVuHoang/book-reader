from __future__ import annotations

import logging
from typing import Any

from config import settings
from src.generator.gemini_client import (
    ConfigError as GeneratorConfigError,
    LlmError as GeneratorLlmError,
    LlmClient,
)

from .errors import (
    HarnessError,
    LlmError,
    ToolError,
)
from .prompts import (
    MERGE_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    build_merge_prompt,
    build_summary_prompt,
)
from .schemas import (
    BatchResult,
    Feedback,
    GeneratorOutput,
    IngestPlan,
    LibraryPlan,
    ReadPlan,
)
from .readonly import ReadOnlyRepo
from .tool_client import ToolClient

logger = logging.getLogger(__name__)


def _tool_call(
    tools: ToolClient, name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    result = tools.call(name, arguments)
    if result.get("status") != "ok":
        raise ToolError(
            f"The {name} tool failed.",
            result.get("error_code"),
        )
    return result


def _call_llm_text(llm: LlmClient, system: str, prompt: str) -> str:
    try:
        return llm.generate_text(system, prompt)
    except (GeneratorLlmError, GeneratorConfigError, HarnessError):
        raise
    except Exception as exc:  # noqa: BLE001
        raise LlmError("The LLM call failed.") from exc


def generate_library(plan: LibraryPlan, tools: ToolClient) -> GeneratorOutput:
    arguments: dict[str, Any] = {}
    if plan.title_contains:
        arguments["title_contains"] = plan.title_contains
    result = _tool_call(tools, "list_books", arguments)

    books = list(result.get("books") or [])
    if plan.only_completed:
        books = [book for book in books if book.get("status") == "completed"]

    return GeneratorOutput(
        flow="library",
        ok=True,
        tool_calls=1,
        books=books,
        count=len(books),
        truncated=bool(result.get("truncated")),
        tool_result=result,
    )


def generate_ingest(
    plan: IngestPlan, tools: ToolClient, repo: ReadOnlyRepo | None = None
) -> GeneratorOutput:
    read_repo = repo if repo is not None else ReadOnlyRepo()
    books_before = sorted(
        book.id for book in read_repo.list_books(include_deleted=True)
    )

    arguments: dict[str, Any] = {"file_path": plan.file_name}
    if plan.title:
        arguments["title"] = plan.title
    result = tools.call("ingest_book", arguments)
    ok = result.get("status") == "ok"

    return GeneratorOutput(
        flow="ingest",
        ok=ok,
        error_code=None if ok else result.get("error_code"),
        tool_calls=1,
        tool_result=result,
        books_before=books_before,
    )


def _read_range(
    tools: ToolClient, book_id: int, start: int, end: int
) -> tuple[list[tuple[int, str]], list[str]]:
    pages: list[tuple[int, str]] = []
    warnings: list[str] = []
    seen: set[int] = set()
    cursor = start
    while cursor <= end:
        result = _tool_call(
            tools,
            "get_pages",
            {"book_id": book_id, "start_page": cursor, "end_page": end},
        )
        returned = result.get("pages") or []
        added = False
        for item in returned:
            number = item.get("page_number")
            text = item.get("text") or ""
            if not isinstance(number, int) or isinstance(number, bool):
                continue
            if number in seen:
                continue
            seen.add(number)
            pages.append((number, text))
            added = True
        warnings.extend(result.get("warnings") or [])
        next_page = result.get("next_page")
        if not added or not isinstance(next_page, int):
            break
        if next_page <= cursor:
            break
        cursor = next_page
    return pages, warnings


def _empty_warnings(pages: list[tuple[int, str]]) -> list[str]:
    empty = [number for number, text in pages if not text.strip()]
    if not empty:
        return []
    if len(empty) == 1:
        return [f"Page {empty[0]} has no text"]
    joined = ", ".join(str(number) for number in empty)
    return [f"Pages {joined} have no text"]


def _reduce_merge(
    title: str,
    parts: list[tuple[int, int, str]],
    llm: LlmClient,
) -> tuple[str, int]:
    if not parts:
        return "", 0
    if len(parts) == 1:
        return parts[0][2], 0

    group = max(1, int(settings.HARNESS_REDUCE_GROUP))
    level = list(parts)
    calls = 0
    levels = 0
    while len(level) > 1 and levels < 3:
        next_level: list[tuple[int, int, str]] = []
        for index in range(0, len(level), group):
            chunk = level[index : index + group]
            if len(chunk) == 1:
                next_level.append(chunk[0])
                continue
            text = _call_llm_text(
                llm,
                MERGE_SYSTEM_PROMPT,
                build_merge_prompt(title, chunk),
            )
            calls += 1
            next_level.append((chunk[0][0], chunk[-1][1], text))
        level = next_level
        levels += 1
    return level[0][2], calls


def _compose_content(pages: list[tuple[int, str]]) -> str:
    return "\n\n".join(f"[Page {number}]\n{text}" for number, text in pages)


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _summarize_batch(
    plan: ReadPlan,
    llm: LlmClient,
    pages: list[tuple[int, str]],
    note: str | None,
    warnings: list[str],
) -> str:
    warnings.extend(_empty_warnings(pages))
    content_pages = [(number, text) for number, text in pages if text.strip()]
    if not content_pages:
        return "These pages have no text."
    return _call_llm_text(
        llm,
        SUMMARY_SYSTEM_PROMPT,
        build_summary_prompt(plan.book.title, content_pages, plan.language_hint, feedback=note),
    )


def generate_read(
    plan: ReadPlan,
    tools: ToolClient,
    llm: LlmClient,
    previous: GeneratorOutput | None = None,
    redo: Feedback | None = None,
) -> GeneratorOutput:
    tool_calls = 0
    llm_calls = 0
    warnings: list[str] = []
    page_texts: dict[int, str] = {}
    batch_results: list[BatchResult] = []
    parts: list[tuple[int, int, str]] = []

    redo_ids = set(redo.batches_to_redo) if redo else set()
    notes = redo.notes if redo else {}
    previous_batches = {
        batch.batch_id: batch for batch in (previous.batches if previous else [])
    }
    merge_only = 0 in redo_ids

    if merge_only and previous is not None:
        batch_results = list(previous.batches)
        page_texts = dict(previous.page_texts)
        parts = [
            (batch.start_page, batch.end_page, batch.summary or "")
            for batch in batch_results
        ]
    else:
        for batch in plan.batches:
            existing = previous_batches.get(batch.batch_id)
            if redo is not None and existing is not None and batch.batch_id not in redo_ids:
                batch_results.append(existing)
                for number in existing.pages:
                    if previous is not None and number in previous.page_texts:
                        page_texts[number] = previous.page_texts[number]
                parts.append((batch.start_page, batch.end_page, existing.summary or ""))
                continue

            before_calls = tools.calls
            pages, batch_warnings = _read_range(
                tools, plan.book.book_id, batch.start_page, batch.end_page
            )
            tool_calls += tools.calls - before_calls
            warnings.extend(batch_warnings)
            for number, text in pages:
                page_texts[number] = text

            if plan.intent == "get_content":
                continue

            summary = _summarize_batch(
                plan, llm, pages, notes.get(batch.batch_id), warnings
            )
            llm_calls += 1
            batch_results.append(
                BatchResult(
                    batch_id=batch.batch_id,
                    start_page=batch.start_page,
                    end_page=batch.end_page,
                    pages=[number for number, _ in pages],
                    summary=summary,
                )
            )
            parts.append((batch.start_page, batch.end_page, summary))

    lockdown = sorted(page_texts)

    if plan.intent == "get_content":
        max_chars = plan.expectations.get("max_chars")
        capped: list[tuple[int, str]] = []
        truncated = False
        next_page: int | None = None
        for batch in plan.batches:
            batch_pages = [
                (number, page_texts[number])
                for number in lockdown
                if batch.start_page <= number <= batch.end_page
            ]
            if not batch_pages:
                continue
            candidate = _compose_content(capped + batch_pages)
            if (
                isinstance(max_chars, int)
                and capped
                and len(candidate) > max_chars
            ):
                truncated = True
                next_page = batch.start_page
                break
            capped.extend(batch_pages)
        content = _compose_content(capped)
        if isinstance(max_chars, int) and len(content) > max_chars and not capped:
            content = content[:max_chars]
        if truncated:
            warnings.append("The content was truncated to the size limit.")
        read_numbers = [number for number, _ in capped]
        return GeneratorOutput(
            flow="read",
            ok=True,
            tool_calls=tool_calls,
            llm_calls=0,
            pages_read=read_numbers,
            content=content,
            truncated=truncated,
            next_page=next_page,
            warnings=_dedupe(warnings),
            page_texts={number: page_texts[number] for number in read_numbers},
        )

    final_text, merge_calls = _reduce_merge(plan.book.title, parts, llm)
    llm_calls += merge_calls
    logger.info(
        "read generation done intent=%s batches=%d tool_calls=%d llm_calls=%d",
        plan.intent,
        len(plan.batches),
        tool_calls,
        llm_calls,
    )
    return GeneratorOutput(
        flow="read",
        ok=True,
        tool_calls=tool_calls,
        llm_calls=llm_calls,
        pages_read=sorted(page_texts),
        batches=batch_results,
        final_text=final_text,
        warnings=_dedupe(warnings),
        page_texts=page_texts,
    )
