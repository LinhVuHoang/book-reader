from __future__ import annotations

import pytest

from src.generator.gemini_client import LlmError as GeneratorLlmError
from src.harness.errors import ToolError
from src.harness.generator import generate_read
from src.harness.schemas import Batch, BookRef, Feedback, ReadPlan
from src.harness.tool_client import DirectToolClient

from harness_helpers import FakeLlm


def _plan(book, intent, start, end, batches, expectations=None) -> ReadPlan:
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
        expectations=expectations or {},
        estimated_llm_calls=1,
        language_hint="en",
    )


class FailingTool:
    calls = 0

    def call(self, name, arguments):
        self.calls += 1
        return {
            "status": "error",
            "error_code": "not_found",
            "message": "missing",
        }


def test_content_cap_returns_whole_batches(library) -> None:
    plan = _plan(
        library.main,
        "get_content",
        1,
        6,
        [(1, 2), (3, 4), (5, 6)],
        expectations={"max_chars": 40},
    )
    output = generate_read(plan, DirectToolClient(), FakeLlm())

    assert output.pages_read == [1, 2]
    assert output.truncated is True
    assert output.next_page == 3
    assert "page 1" in output.content
    assert "page 3" not in output.content


def test_first_batch_always_returned(library) -> None:
    plan = _plan(
        library.main,
        "get_content",
        1,
        2,
        [(1, 2)],
        expectations={"max_chars": 1},
    )
    output = generate_read(plan, DirectToolClient(), FakeLlm())
    assert output.pages_read == [1, 2]
    assert output.content


def test_empty_pages_are_skipped_and_warned(library) -> None:
    plan = _plan(library.main, "summarize", 1, 6, [(1, 6)])
    llm = FakeLlm(text_outputs=["S"])
    output = generate_read(plan, DirectToolClient(), llm)

    assert any("Page 4" in warning for warning in output.warnings)
    prompt = llm.calls[0].user_prompt
    assert "[Page 3]" in prompt
    assert "[Page 4]" not in prompt
    assert "[Page 5]" in prompt
    assert output.batches[0].summary == "S"


def test_tool_error_stops(library) -> None:
    plan = _plan(library.main, "summarize", 1, 2, [(1, 2)])
    with pytest.raises(ToolError):
        generate_read(plan, FailingTool(), FakeLlm())


def test_llm_error_stops(library) -> None:
    plan = _plan(library.main, "summarize", 1, 2, [(1, 2)])
    llm = FakeLlm(text_error=GeneratorLlmError("boom"))
    with pytest.raises(GeneratorLlmError):
        generate_read(plan, DirectToolClient(), llm)


def test_merge_uses_extra_levels(add_book, monkeypatch) -> None:
    from config import settings

    monkeypatch.setattr(settings, "HARNESS_REDUCE_GROUP", 8)
    book = add_book("Long", [f"page {n}" for n in range(1, 91)])
    plan = _plan(
        book,
        "summarize",
        1,
        90,
        [(start, start + 9) for start in range(1, 91, 10)],
    )
    texts = [f"S{index}" for index in range(1, 10)] + ["M1", "M2"]
    llm = FakeLlm(text_outputs=texts)
    output = generate_read(plan, DirectToolClient(), llm)

    assert output.llm_calls == 11
    assert output.final_text == "M2"
    assert [batch.summary for batch in output.batches] == texts[:9]


def test_merge_only_repair_skips_tools(library) -> None:
    plan = _plan(library.main, "summarize", 1, 12, [(1, 10), (11, 12)])
    first = generate_read(
        plan, DirectToolClient(), FakeLlm(text_outputs=["S1", "S2", "FINAL"])
    )
    llm = FakeLlm(text_outputs=["NEW_FINAL"])
    repaired = generate_read(
        plan,
        DirectToolClient(),
        llm,
        previous=first,
        redo=Feedback(batches_to_redo=[0], notes={0: "fix merge"}),
    )

    assert repaired.tool_calls == 0
    assert repaired.final_text == "NEW_FINAL"
    assert [batch.summary for batch in repaired.batches] == ["S1", "S2"]
    assert "<review_notes>" not in llm.calls[0].user_prompt
