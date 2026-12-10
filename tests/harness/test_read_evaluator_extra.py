from __future__ import annotations

import pytest

from src.harness.errors import EvaluatorError
from src.harness.evaluator import evaluate_read
from src.harness.generator import generate_read
from src.harness.readonly import ReadOnlyRepo
from src.harness.schemas import (
    Batch,
    BatchResult,
    BookRef,
    GeneratorOutput,
    ReadPlan,
)
from src.harness.tool_client import DirectToolClient

from harness_helpers import FakeLlm


def _plan(book, intent, start, end, batches, language="en") -> ReadPlan:
    return ReadPlan(
        intent=intent,
        book=BookRef(
            book_id=book.id,
            title=book.title,
            total_pages=book.total_pages,
            status=book.status,
        ),
        start_page=start,
        end_page=end,
        batches=[
            Batch(batch_id=index + 1, start_page=s, end_page=e)
            for index, (s, e) in enumerate(batches)
        ],
        expectations={"max_chars": 200000}
        if intent == "get_content"
        else {"pages_total": end - start + 1},
        estimated_llm_calls=1,
        language_hint=language,
    )


def _grade(**overrides):
    data = {
        "faithfulness": 5,
        "coverage": 4,
        "outside_knowledge": False,
        "language_ok": True,
        "notes": "",
    }
    data.update(overrides)
    return data


def _final(**overrides):
    data = {
        "faithful_to_parts": 5,
        "language_ok": True,
        "structure_ok": True,
        "notes": "",
    }
    data.update(overrides)
    return data


def _failed(report) -> set[str]:
    return {check.name for check in report.checks if not check.passed}


def _summary_output(library):
    plan = _plan(library.main, "summarize", 1, 12, [(1, 10), (11, 12)])
    llm = FakeLlm(text_outputs=["S1", "S2", "FINAL"])
    output = generate_read(plan, DirectToolClient(), llm)
    return plan, output


def _passing_evaluator() -> FakeLlm:
    return FakeLlm(json_outputs=[_grade(), _grade(), _final()])


def test_correct_summary_passes(library) -> None:
    plan, output = _summary_output(library)
    report = evaluate_read(plan, output, ReadOnlyRepo(), _passing_evaluator())
    assert report.passed is True
    assert report.feedback is None


def test_missing_batch_fails(library) -> None:
    plan, output = _summary_output(library)
    output.batches = output.batches[:1]
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert "all_batches_done" in _failed(report)


def test_repeated_page_fails(library) -> None:
    plan, output = _summary_output(library)
    output.pages_read.append(output.pages_read[0])
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert "pages_exactly_once" in _failed(report)


def test_tool_error_fails(library) -> None:
    plan, output = _summary_output(library)
    output.ok = False
    output.error_code = "tool_error"
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert "no_tool_errors" in _failed(report)
    assert report.repairable is False


def test_truncation_mismatch_fails(library) -> None:
    plan, output = _summary_output(library)
    output.truncated = True
    output.next_page = 99
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert "truncation_consistent" in _failed(report)


def test_summary_not_empty_and_shorter(library) -> None:
    plan, output = _summary_output(library)
    output.batches[0].summary = ""
    output.final_text = "x" * 10000
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    failed = _failed(report)
    assert "summary_not_empty" in failed
    assert "summary_shorter_than_source" in failed


def test_citation_out_of_range_fails(library) -> None:
    plan, output = _summary_output(library)
    output.batches[0].summary = "S1 [p99]"
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert "citations_in_range" in _failed(report)


def test_citation_on_empty_page_fails(library) -> None:
    plan = _plan(library.main, "summarize", 1, 6, [(1, 6)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S [p4]"])
    )
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert "citations_in_range" in _failed(report)


def test_thresholds_pass_and_fail(library) -> None:
    plan = _plan(library.main, "summarize", 1, 2, [(1, 2)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S"])
    )
    passing = evaluate_read(
        plan,
        output,
        ReadOnlyRepo(),
        FakeLlm(json_outputs=[_grade(faithfulness=4, coverage=3)]),
    )
    assert passing.passed is True

    failing = evaluate_read(
        plan,
        output,
        ReadOnlyRepo(),
        FakeLlm(json_outputs=[_grade(coverage=2)]),
    )
    assert failing.passed is False
    assert failing.feedback.batches_to_redo == [1]


def test_outside_knowledge_and_language_fail(library) -> None:
    plan = _plan(library.main, "summarize", 1, 2, [(1, 2)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S"])
    )
    report = evaluate_read(
        plan,
        output,
        ReadOnlyRepo(),
        FakeLlm(json_outputs=[_grade(outside_knowledge=True, language_ok=False)]),
    )
    assert report.passed is False
    assert report.feedback is not None


def test_final_failure_redoes_merge_only(library) -> None:
    plan, output = _summary_output(library)
    report = evaluate_read(
        plan,
        output,
        ReadOnlyRepo(),
        FakeLlm(
            json_outputs=[_grade(), _grade(), _final(structure_ok=False)]
        ),
    )
    assert report.feedback.batches_to_redo == [0]


def test_invalid_grade_is_retried_once(library) -> None:
    plan = _plan(library.main, "summarize", 1, 2, [(1, 2)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S"])
    )
    evaluator = FakeLlm(
        json_outputs=[{"faithfulness": 5}, _grade()]
    )
    report = evaluate_read(plan, output, ReadOnlyRepo(), evaluator)
    assert report.passed is True
    assert evaluator.json_calls == 2


def test_invalid_grade_twice_raises(library) -> None:
    plan = _plan(library.main, "summarize", 1, 2, [(1, 2)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S"])
    )
    with pytest.raises(EvaluatorError):
        evaluate_read(
            plan,
            output,
            ReadOnlyRepo(),
            FakeLlm(json_outputs=[{"x": 1}, {"y": 2}]),
        )


def test_sampling_grades_first_middle_last(add_book) -> None:
    book = add_book("Long", ["x" * 50 for _ in range(100)])
    plan = _plan(
        book,
        "summarize",
        1,
        100,
        [(start, min(start + 9, 100)) for start in range(1, 100, 10)],
    )
    output = GeneratorOutput(
        flow="read",
        ok=True,
        pages_read=list(range(1, 101)),
        page_texts={number: "x" * 50 for number in range(1, 101)},
        batches=[
            BatchResult(
                batch_id=batch.batch_id,
                start_page=batch.start_page,
                end_page=batch.end_page,
                pages=list(range(batch.start_page, batch.end_page + 1)),
                summary="short",
            )
            for batch in plan.batches
        ],
        final_text="final",
    )
    evaluator = FakeLlm(
        json_outputs=[_grade(), _grade(), _grade(), _final()]
    )
    report = evaluate_read(plan, output, ReadOnlyRepo(), evaluator)
    assert report.passed is True
    assert evaluator.json_calls == 4


def test_evaluator_uses_its_own_client(library) -> None:
    plan, output = _summary_output(library)
    planner = FakeLlm()
    generator = FakeLlm()
    evaluator = _passing_evaluator()

    evaluate_read(plan, output, ReadOnlyRepo(), evaluator)

    assert evaluator.json_calls == 3
    assert planner.calls == []
    assert generator.calls == []
