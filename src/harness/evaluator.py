from __future__ import annotations

import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from config import settings
from src.generator.gemini_client import (
    ConfigError as GeneratorConfigError,
    LlmError as GeneratorLlmError,
    LlmClient,
)

from .errors import EvaluatorError, HarnessError
from .prompts import (
    FINAL_GRADE_SYSTEM_PROMPT,
    GRADE_SYSTEM_PROMPT,
    build_final_grade_prompt,
    build_grade_prompt,
)
from .readonly import ReadOnlyRepo
from .schemas import (
    BatchGrade,
    Check,
    EvaluationReport,
    Feedback,
    FinalGrade,
    GeneratorOutput,
    IngestPlan,
    LibraryPlan,
    ReadPlan,
)
from .text import normalize_text

logger = logging.getLogger(__name__)

_CITATION_RE = re.compile(r"\[p(\d+)\]")


def _check(name: str, passed: bool, detail: str | None = None) -> Check:
    return Check(name=name, passed=bool(passed), detail=detail)


def evaluate_library(
    plan: LibraryPlan, output: GeneratorOutput, repo: ReadOnlyRepo
) -> EvaluationReport:
    books = output.books
    ids = [book.get("book_id") for book in books]
    checks = [
        _check("tool_ok", output.ok),
        _check("count_matches", output.count == len(books)),
    ]

    wanted = normalize_text(plan.title_contains) if plan.title_contains else ""
    checks.append(
        _check(
            "filter_respected",
            all(
                (not wanted or wanted in normalize_text(book.get("title", "")))
                and (not plan.only_completed or book.get("status") == "completed")
                for book in books
            ),
        )
    )

    all_books = repo.list_books(include_deleted=True)
    deleted_ids = {book.id for book in all_books if book.status == "deleted"}
    checks.append(
        _check(
            "no_deleted_books",
            all(book_id not in deleted_ids for book_id in ids),
        )
    )

    expected = [book for book in all_books if book.status != "deleted"]
    if wanted:
        expected = [
            book for book in expected if wanted in normalize_text(book.title)
        ]
    if plan.only_completed:
        expected = [book for book in expected if book.status == "completed"]
    expected = sorted(expected, key=lambda book: book.id)
    expected_ids = [book.id for book in expected]
    status_by_id = {book.id: book.status for book in expected}

    matches = sorted(
        (book_id for book_id in ids if isinstance(book_id, int))
    ) == expected_ids
    statuses_match = all(
        status_by_id.get(book.get("book_id")) == book.get("status")
        for book in books
    )
    checks.append(
        _check(
            "matches_database",
            matches and statuses_match,
            f"db={len(expected_ids)} out={len(ids)}",
        )
    )
    checks.append(
        _check("ordered_by_id", ids == sorted(ids))
    )

    passed = all(check.passed for check in checks)
    return EvaluationReport(
        passed=passed,
        checks=checks,
        scores={"count": len(books), "truncated": output.truncated},
        repairable=True,
    )


def _page_methods_valid(pages: list[Any]) -> bool:
    for page in pages:
        if page.method not in ("text", "ocr"):
            return False
        if page.method == "text" and page.confidence is not None:
            return False
    return True


def _ocr_confidence_valid(pages: list[Any]) -> bool:
    threshold = settings.OCR_MIN_CONFIDENCE / 100
    for page in pages:
        if page.method != "ocr":
            continue
        if page.content.strip():
            if page.confidence is None or not (threshold - 1e-9 <= page.confidence <= 1):
                return False
        elif page.confidence is not None:
            return False
    return True


def _chunks_contiguous(chunks: list[Any]) -> bool:
    indexes = sorted(chunk.chunk_index for chunk in chunks)
    return indexes == list(range(len(indexes)))


def _chunk_offsets_valid(
    chunks: list[Any], offsets_by_chunk: dict[int, list[Any]]
) -> bool:
    for chunk in chunks:
        for offset in offsets_by_chunk[chunk.id]:
            if not (
                0
                <= offset.start_offset
                <= offset.end_offset
                <= len(offset.page.content)
            ):
                return False
    return True


def _chunks_reconstruct(
    chunks: list[Any], offsets_by_chunk: dict[int, list[Any]]
) -> bool:
    for chunk in chunks:
        offsets = sorted(
            offsets_by_chunk[chunk.id], key=lambda item: item.page.page_number
        )
        joined = "".join(
            offset.page.content[offset.start_offset : offset.end_offset]
            for offset in offsets
        )
        if joined != chunk.content:
            return False
    return True


def _pages_fully_covered(
    pages: list[Any], offsets_by_chunk: dict[int, list[Any]]
) -> bool:
    covered: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for offsets in offsets_by_chunk.values():
        for offset in offsets:
            covered[offset.page.id].append(
                (offset.start_offset, offset.end_offset)
            )

    for page in pages:
        length = len(page.content)
        if length == 0:
            continue
        intervals = sorted(covered.get(page.id, []))
        cursor = 0
        for start, end in intervals:
            if start > cursor:
                return False
            cursor = max(cursor, end)
        if cursor < length:
            return False
    return True


def _report_counts(result: dict[str, Any]) -> dict[str, int]:
    pages = result.get("pages") or {}
    return {
        "text": int(pages.get("text") or 0),
        "ocr": int(pages.get("ocr") or 0),
        "empty": int(pages.get("empty") or 0),
    }


def _db_counts(pages: list[Any]) -> dict[str, int]:
    return {
        "text": sum(
            1 for page in pages if page.method == "text" and page.content.strip()
        ),
        "ocr": sum(1 for page in pages if page.method == "ocr"),
        "empty": sum(1 for page in pages if not page.content.strip()),
    }


def _db_mean_confidence(pages: list[Any]) -> float | None:
    scores = [
        page.confidence
        for page in pages
        if page.method == "ocr" and page.confidence is not None
    ]
    return sum(scores) / len(scores) if scores else None


def _success_checks(
    plan: IngestPlan, output: GeneratorOutput, repo: ReadOnlyRepo
) -> list[Check]:
    result = output.tool_result or {}
    book = result.get("book") or {}
    book_id = book.get("book_id")
    record = None
    if isinstance(book_id, int) and not isinstance(book_id, bool):
        record = repo.get_book(book_id)
    checks: list[Check] = [
        _check("tool_ok", output.ok),
        _check(
            "book_exists_completed",
            record is not None and record.status == "completed",
        ),
        _check("book_in_database", record is not None),
    ]

    if record is not None:
        checks.append(_check("title_as_requested", True))
        if plan.title is not None:
            checks[-1] = _check(
                "title_as_requested", record.title == plan.title
            )

        pages = repo.pages_of_book(book_id)
        numbers = sorted(page.page_number for page in pages)
        checks.append(
            _check(
                "page_count_matches",
                numbers == list(range(1, plan.total_pages + 1))
                and record.total_pages == plan.total_pages,
                f"db={len(numbers)} plan={plan.total_pages}",
            )
        )
        checks.append(
            _check("page_methods_valid", _page_methods_valid(pages))
        )
        checks.append(
            _check("ocr_confidence_valid", _ocr_confidence_valid(pages))
        )

        counts = _report_counts(result)
        mean = result.get("mean_ocr_confidence")
        db_mean = _db_mean_confidence(pages)
        means_match = (
            (mean is None and db_mean is None)
            or (
                mean is not None
                and db_mean is not None
                and abs(float(mean) - db_mean) <= 0.001
            )
        )
        checks.append(
            _check(
                "report_matches_database",
                counts == _db_counts(pages) and means_match,
            )
        )

        chunks = repo.chunks_of_book(book_id)
        offsets_by_chunk = {
            chunk.id: repo.pages_of_chunk(chunk.id) for chunk in chunks
        }
        checks.append(
            _check("chunks_contiguous", _chunks_contiguous(chunks))
        )
        checks.append(
            _check(
                "chunk_offsets_valid",
                _chunk_offsets_valid(chunks, offsets_by_chunk),
            )
        )
        checks.append(
            _check(
                "chunks_reconstruct",
                _chunks_reconstruct(chunks, offsets_by_chunk),
            )
        )
        checks.append(
            _check(
                "pages_fully_covered",
                _pages_fully_covered(pages, offsets_by_chunk),
            )
        )
    else:
        for name in (
            "title_as_requested",
            "page_count_matches",
            "page_methods_valid",
            "ocr_confidence_valid",
            "report_matches_database",
            "chunks_contiguous",
            "chunk_offsets_valid",
            "chunks_reconstruct",
            "pages_fully_covered",
        ):
            checks.append(_check(name, False))

    return checks


def _failure_checks(
    plan: IngestPlan, output: GeneratorOutput, repo: ReadOnlyRepo
) -> list[Check]:
    current = sorted(
        book.id for book in repo.list_books(include_deleted=True)
    )
    checks = [
        _check("books_unchanged", current == sorted(output.books_before)),
    ]
    planned_name = Path(plan.file_name).name
    dirty = [
        book
        for book in repo.list_books(include_deleted=True)
        if Path(book.file_path).name == planned_name
        and book.status != "completed"
    ]
    checks.append(_check("failure_is_clean", not dirty))
    return checks


def evaluate_ingest(
    plan: IngestPlan, output: GeneratorOutput, repo: ReadOnlyRepo
) -> EvaluationReport:
    if output.ok:
        checks = _success_checks(plan, output, repo)
    else:
        checks = _failure_checks(plan, output, repo)

    passed = output.ok and all(check.passed for check in checks)
    return EvaluationReport(
        passed=passed,
        checks=checks,
        scores={"total_pages": plan.total_pages},
        repairable=False,
    )


def _expected_pages(plan: ReadPlan) -> list[int]:
    return list(range(plan.start_page, plan.end_page + 1))


def _prefix_pages(plan: ReadPlan, output: GeneratorOutput) -> list[int]:
    if output.truncated and isinstance(output.next_page, int):
        return [
            number
            for number in _expected_pages(plan)
            if number < output.next_page
        ]
    return _expected_pages(plan)


def _pages_checks(plan: ReadPlan, output: GeneratorOutput) -> list[Check]:
    expected = _prefix_pages(plan, output)
    actual = output.pages_read
    return [
        _check("no_tool_errors", output.ok and not output.error_code),
        _check(
            "pages_exactly_once",
            actual == expected,
            f"expected={len(expected)} read={len(actual)}",
        ),
        _check(
            "truncation_consistent",
            (
                output.truncated
                and isinstance(output.next_page, int)
                and output.next_page == (
                    output.pages_read[-1] + 1 if output.pages_read else plan.start_page
                )
            )
            or (not output.truncated and actual == _expected_pages(plan)),
        ),
    ]


def _content_checks(
    plan: ReadPlan, output: GeneratorOutput, repo: ReadOnlyRepo
) -> list[Check]:
    recorded = {
        page.page_number: page.content
        for page in repo.get_pages(
            plan.book.book_id, plan.start_page, plan.end_page
        )
    }
    verbatim = all(
        output.page_texts.get(number) == recorded.get(number)
        for number in output.pages_read
    )
    max_chars = plan.expectations.get("max_chars")
    within = (
        not isinstance(max_chars, int)
        or len(output.content or "") <= max_chars
        or bool(output.truncated)
    )
    return [
        _check("content_present", bool((output.content or "").strip())),
        _check("within_max_chars", within),
        _check("verbatim_matches_database", verbatim),
    ]


def _summary_checks(
    plan: ReadPlan, output: GeneratorOutput, repo: ReadOnlyRepo
) -> list[Check]:
    batches = output.batches
    batch_ids = [batch.batch_id for batch in batches]
    expected_ids = [batch.batch_id for batch in plan.batches]

    source_pages = repo.get_pages(
        plan.book.book_id, plan.start_page, plan.end_page
    )
    source_length = sum(len(page.content) for page in source_pages)
    summary_length = len(output.final_text or "")

    text_pages = {
        page.page_number
        for page in source_pages
        if page.content.strip()
    }
    citations: list[int] = []
    for batch in batches:
        citations.extend(
            int(value) for value in _CITATION_RE.findall(batch.summary or "")
        )
    citations.extend(
        int(value) for value in _CITATION_RE.findall(output.final_text or "")
    )
    citations_ok = all(
        number in output.pages_read and number in text_pages
        for number in citations
    )

    return [
        _check(
            "all_batches_done",
            sorted(batch_ids) == expected_ids,
            f"expected={len(expected_ids)} got={len(batch_ids)}",
        ),
        _check(
            "summary_not_empty",
            bool(batches)
            and all((batch.summary or "").strip() for batch in batches)
            and bool((output.final_text or "").strip()),
        ),
        _check(
            "summary_shorter_than_source",
            True if source_length < 200 else summary_length < source_length,
            "skipped" if source_length < 200 else f"{summary_length}/{source_length}",
        ),
        _check(
            "citations_in_range",
            citations_ok,
            "no citations" if not citations else None,
        ),
    ]


def _sample(plan: ReadPlan) -> list[Any]:
    batches = plan.batches
    sample = max(1, int(settings.HARNESS_EVAL_SAMPLE_BATCHES))
    if len(batches) <= sample:
        return list(batches)
    if sample == 1:
        return [batches[0]]
    positions = sorted(
        {
            round(index * (len(batches) - 1) / (sample - 1))
            for index in range(sample)
        }
    )
    return [batches[position] for position in positions]


def _grade_batch(
    llm: LlmClient,
    pages: list[tuple[int, str]],
    summary: str,
    language_hint: str,
) -> BatchGrade:
    grade = _generate_with_retry(
        llm,
        GRADE_SYSTEM_PROMPT,
        lambda: build_grade_prompt(pages, summary, language_hint),
        BatchGrade,
    )
    if not (1 <= grade.faithfulness <= 5 and 1 <= grade.coverage <= 5):
        raise EvaluatorError("The evaluator returned scores out of range.")
    return grade


def _grade_final(
    llm: LlmClient, parts: list[tuple[int, int, str]], final_summary: str
) -> FinalGrade:
    grade = _generate_with_retry(
        llm,
        FINAL_GRADE_SYSTEM_PROMPT,
        lambda: build_final_grade_prompt(parts, final_summary),
        FinalGrade,
    )
    if not 1 <= grade.faithful_to_parts <= 5:
        raise EvaluatorError("The evaluator returned scores out of range.")
    return grade


def _generate_with_retry(
    llm: LlmClient, system: str, prompt, schema: type
) -> Any:
    text = prompt() if not isinstance(prompt, str) else prompt
    last: Exception | None = None
    for _ in range(2):
        try:
            value = llm.generate_json(system, text, schema)
            if not isinstance(value, schema):
                value = schema.model_validate(value)
            return value
        except GeneratorConfigError:
            raise
        except HarnessError:
            raise
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise EvaluatorError("The evaluator LLM call failed.") from last


def _batch_failures(grade: BatchGrade) -> list[str]:
    reasons: list[str] = []
    if grade.faithfulness < settings.HARNESS_MIN_FAITHFULNESS:
        reasons.append("faithfulness")
    if grade.coverage < settings.HARNESS_MIN_COVERAGE:
        reasons.append("coverage")
    if grade.outside_knowledge:
        reasons.append("outside_knowledge")
    if not grade.language_ok:
        reasons.append("language")
    return reasons


def _grade_batches(
    plan: ReadPlan, output: GeneratorOutput, llm: LlmClient
) -> tuple[dict[str, Any], list[int], dict[int, str]]:
    by_id = {batch.batch_id: batch for batch in output.batches}
    scores: dict[str, Any] = {}
    redo: list[int] = []
    notes: dict[int, str] = {}

    for batch in _sample(plan):
        result = by_id.get(batch.batch_id)
        if result is None:
            continue
        pages = [
            (number, output.page_texts.get(number, ""))
            for number in result.pages
            if output.page_texts.get(number, "").strip()
        ]
        grade = _grade_batch(
            llm, pages, result.summary or "", plan.language_hint
        )
        scores[f"batch_{batch.batch_id}"] = grade.model_dump()
        failures = _batch_failures(grade)
        if failures:
            redo.append(batch.batch_id)
            note = grade.notes.strip() or "Improve faithfulness and coverage."
            notes[batch.batch_id] = f"{', '.join(failures)}: {note}"

    return scores, redo, notes


def evaluate_read(
    plan: ReadPlan,
    output: GeneratorOutput,
    repo: ReadOnlyRepo,
    llm: LlmClient,
) -> EvaluationReport:
    checks = _pages_checks(plan, output)

    if plan.intent == "get_content":
        checks.extend(_content_checks(plan, output, repo))
        passed = output.ok and all(check.passed for check in checks)
        return EvaluationReport(
            passed=passed,
            checks=checks,
            scores={"intent": "get_content"},
            repairable=output.ok,
        )

    checks.extend(_summary_checks(plan, output, repo))
    code_ok = output.ok and all(check.passed for check in checks)
    if not code_ok:
        return EvaluationReport(
            passed=False,
            checks=checks,
            scores={"intent": "summarize"},
            repairable=output.ok,
        )

    scores, redo, notes = _grade_batches(plan, output, llm)
    grades_ok = not redo

    if len(plan.batches) > 1:
        parts = [
            (batch.start_page, batch.end_page, batch.summary or "")
            for batch in output.batches
        ]
        final_grade = _grade_final(llm, parts, output.final_text or "")
        scores["final"] = final_grade.model_dump()
        if (
            final_grade.faithful_to_parts < settings.HARNESS_MIN_FAITHFULNESS
            or not final_grade.language_ok
            or not final_grade.structure_ok
        ):
            grades_ok = False
            redo = [0]
            note = final_grade.notes.strip() or "Improve the merged summary."
            notes = {0: f"final_check: {note}"}

    passed = grades_ok
    logger.info(
        "read evaluation intent=summarize sampled=%d failures=%d passed=%s",
        len(scores) - (1 if "final" in scores else 0),
        len(set(redo)),
        passed,
    )
    return EvaluationReport(
        passed=passed,
        checks=checks,
        scores=scores,
        feedback=(
            None
            if passed
            else Feedback(
                batches_to_redo=sorted(set(redo)), notes=notes
            )
        ),
        repairable=output.ok,
    )
