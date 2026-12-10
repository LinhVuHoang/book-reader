from __future__ import annotations

from src.harness.evaluator import evaluate_read
from src.harness.generator import generate_read
from src.harness.readonly import ReadOnlyRepo
from src.harness.schemas import (
    Batch,
    BookRef,
    Feedback,
    GeneratorOutput,
    ReadPlan,
)
from src.harness.tool_client import DirectToolClient

from harness_helpers import FakeLlm


def _book_ref(book) -> BookRef:
    return BookRef(
        book_id=book.id,
        title=book.title,
        total_pages=book.total_pages,
        status=book.status,
    )


def _plan(book, intent, start, end, batches, language="en") -> ReadPlan:
    return ReadPlan(
        intent=intent,
        book=_book_ref(book),
        start_page=start,
        end_page=end,
        batches=[
            Batch(batch_id=index + 1, start_page=s, end_page=e)
            for index, (s, e) in enumerate(batches)
        ],
        expectations={"max_chars": 200000} if intent == "get_content" else {},
        estimated_llm_calls=1,
        language_hint=language,
    )


def _grade(faithfulness=5, coverage=4, outside=False, language=True):
    return {
        "faithfulness": faithfulness,
        "coverage": coverage,
        "outside_knowledge": outside,
        "language_ok": language,
        "notes": "",
    }


def test_generate_read_content_is_verbatim(library) -> None:
    plan = _plan(library.main, "get_content", 1, 3, [(1, 3)])
    llm = FakeLlm()
    output = generate_read(plan, DirectToolClient(), llm)

    assert output.llm_calls == 0
    assert llm.text_calls == 0
    assert output.pages_read == [1, 2, 3]
    assert "SECRET_BOOK_TEXT_987 page 1" in output.content
    assert "SECRET_BOOK_TEXT_987 page 3" in output.content

    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert report.passed is True


def test_generate_read_summarizes_in_batches(library) -> None:
    plan = _plan(library.main, "summarize", 1, 12, [(1, 10), (11, 12)])
    llm = FakeLlm(text_outputs=["S1", "S2", "FINAL"])
    output = generate_read(plan, DirectToolClient(), llm)

    assert [batch.summary for batch in output.batches] == ["S1", "S2"]
    assert output.final_text == "FINAL"
    assert output.llm_calls == 3
    assert output.pages_read == list(range(1, 13))

    evaluator_llm = FakeLlm(
        json_outputs=[
            _grade(),
            _grade(),
            {
                "faithful_to_parts": 5,
                "language_ok": True,
                "structure_ok": True,
                "notes": "",
            },
        ]
    )
    report = evaluate_read(plan, output, ReadOnlyRepo(), evaluator_llm)
    assert report.passed is True
    assert report.repairable is True


def test_generate_read_follows_next_page(library, monkeypatch) -> None:
    from config import settings

    monkeypatch.setattr(settings, "TOOLS_MAX_CHARS", 1)
    plan = _plan(library.advanced, "get_content", 1, 3, [(1, 3)])
    tools = DirectToolClient()
    output = generate_read(plan, tools, FakeLlm())

    assert output.pages_read == [1, 2, 3]
    assert output.tool_calls == 3


def test_repair_uses_feedback_notes(library) -> None:
    plan = _plan(library.main, "summarize", 1, 12, [(1, 10), (11, 12)])
    first_llm = FakeLlm(text_outputs=["S1", "S2", "FINAL"])
    first = generate_read(plan, DirectToolClient(), first_llm)

    repair_llm = FakeLlm(text_outputs=["S2_FIXED", "FINAL2"])
    feedback = Feedback(batches_to_redo=[2], notes={2: "add citations"})
    second = generate_read(
        plan,
        DirectToolClient(),
        repair_llm,
        previous=first,
        redo=feedback,
    )

    assert second.batches[0].summary == "S1"
    assert second.batches[1].summary == "S2_FIXED"
    assert second.final_text == "FINAL2"
    prompts = [call.user_prompt for call in repair_llm.calls]
    assert any("<review_notes>\nadd citations\n</review_notes>" in p for p in prompts)


def test_evaluation_flags_low_faithfulness(library) -> None:
    plan = _plan(library.main, "summarize", 5, 10, [(5, 10)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S"])
    )
    report = evaluate_read(
        plan,
        output,
        ReadOnlyRepo(),
        FakeLlm(json_outputs=[_grade(faithfulness=2)]),
    )
    assert report.passed is False
    assert report.repairable is True
    assert report.feedback is not None
    assert report.feedback.batches_to_redo == [1]


def test_final_grade_failure_redoes_all_batches(library) -> None:
    plan = _plan(library.main, "summarize", 1, 12, [(1, 10), (11, 12)])
    output = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S1", "S2", "FINAL"])
    )
    report = evaluate_read(
        plan,
        output,
        ReadOnlyRepo(),
        FakeLlm(
            json_outputs=[
                _grade(),
                _grade(),
                {
                    "faithful_to_parts": 2,
                    "language_ok": True,
                    "structure_ok": False,
                    "notes": "off topic",
                },
            ]
        ),
    )
    assert report.passed is False
    assert report.feedback is not None
    assert report.feedback.batches_to_redo == [0]


def test_evaluation_flags_missing_content(library) -> None:
    plan = _plan(library.main, "get_content", 1, 3, [(1, 3)])
    output = GeneratorOutput(
        flow="read",
        ok=True,
        pages_read=[1, 2, 3],
        content="[Page 1]\nSECRET_BOOK_TEXT_987 page 1",
    )
    report = evaluate_read(plan, output, ReadOnlyRepo(), FakeLlm())
    assert report.passed is False
    assert any(
        check.name == "verbatim_matches_database" and not check.passed
        for check in report.checks
    )
