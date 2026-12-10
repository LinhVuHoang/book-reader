from __future__ import annotations

import json

from config import settings
from src.harness.errors import BudgetExceededError
from src.harness.runner import HarnessDeps, run_ingest, run_library, run_read

from harness_helpers import FakeLlm, parsed_request


def _grade(faithfulness=5):
    return {
        "faithfulness": faithfulness,
        "coverage": 4,
        "outside_knowledge": False,
        "language_ok": True,
        "notes": "",
    }


def _deps(planner=None, generator=None, evaluator=None) -> HarnessDeps:
    return HarnessDeps(
        planner_llm=planner or FakeLlm(),
        generator_llm=generator or FakeLlm(),
        evaluator_llm=evaluator or FakeLlm(),
    )


def _dump(result) -> dict:
    data = result.model_dump()
    json.dumps(data)
    return data


def test_run_library_returns_json(library) -> None:
    data = _dump(run_library("python"))
    assert data["status"] == "passed"
    assert data["rounds"] == 1
    assert len(data["answer"]["books"]) == 2


def test_run_library_emits_events(library) -> None:
    seen = []
    _dump(run_library(on_event=seen.append))
    assert [event.stage for event in seen] == [
        "planner",
        "generator",
        "evaluator",
    ]


def test_run_ingest_missing_file_is_rejected(input_dir) -> None:
    data = _dump(run_ingest("nope.pdf"))
    assert data["status"] == "rejected"
    assert data["error_code"] == "file_not_found"


def test_run_ingest_happy_path(make_pdf) -> None:
    make_pdf(["alpha beta", "gamma delta"], name="book.pdf")
    data = _dump(run_ingest("book.pdf"))
    assert data["status"] == "passed"
    assert data["answer"]["book"]["status"] == "completed"
    assert data["plan"]["total_pages"] == 2


def test_run_read_summarize_passes(library) -> None:
    planner = FakeLlm(
        json_outputs=[parsed_request("summarize", "Python Cơ Bản", 1, 8)]
    )
    generator = FakeLlm(text_outputs=["S1"])
    evaluator = FakeLlm(json_outputs=[_grade()])

    data = _dump(
        run_read(
            "Tóm tắt sách Python Cơ Bản",
            deps=_deps(planner, generator, evaluator),
        )
    )
    assert data["status"] == "passed"
    assert data["rounds"] == 1
    assert data["answer"]["summary"] == "S1"
    assert data["stats"]["llm_calls"] == 3


def test_run_read_get_content_passes(library) -> None:
    planner = FakeLlm(
        json_outputs=[parsed_request("get_content", "Python Cơ Bản", 1, 3)]
    )
    data = _dump(
        run_read(
            "Cho tôi nội dung trang 1 đến 3 của Python Cơ Bản",
            deps=_deps(planner),
        )
    )
    assert data["status"] == "passed"
    assert "basic page 1" in data["answer"]["content"]
    assert data["stats"]["llm_calls"] == 1
    assert data["rounds"] == 1


def test_run_read_repairs_failing_batch(library) -> None:
    planner = FakeLlm(
        json_outputs=[parsed_request("summarize", "Python Cơ Bản", 1, 8)]
    )
    generator = FakeLlm(text_outputs=["S1", "S2"])
    evaluator = FakeLlm(json_outputs=[_grade(faithfulness=2), _grade()])

    data = _dump(
        run_read(
            "Tóm tắt sách Python Cơ Bản",
            deps=_deps(planner, generator, evaluator),
        )
    )
    assert data["status"] == "passed"
    assert data["rounds"] == 2
    assert data["answer"]["summary"] == "S2"
    assert data["stats"]["llm_calls"] == 5
    repair_prompts = [call.user_prompt for call in generator.calls[1:]]
    assert any("<review_notes>" in prompt for prompt in repair_prompts)


def test_run_read_fails_when_rounds_exhausted(library, monkeypatch) -> None:
    monkeypatch.setattr(settings, "HARNESS_MAX_ROUNDS", 1)
    planner = FakeLlm(
        json_outputs=[parsed_request("summarize", "Python Cơ Bản", 1, 8)]
    )
    generator = FakeLlm(text_outputs=["S1"])
    evaluator = FakeLlm(json_outputs=[_grade(faithfulness=1)])

    data = _dump(
        run_read(
            "Tóm tắt sách Python Cơ Bản",
            deps=_deps(planner, generator, evaluator),
        )
    )
    assert data["status"] == "failed"
    assert data["rounds"] == 1
    assert "This answer is not verified." in data["warnings"]
    assert data["answer"]["summary"] == "S1"


def test_run_read_unsupported_is_rejected(library) -> None:
    planner = FakeLlm(
        json_outputs=[
            parsed_request("unsupported", "Python Cơ Bản", reason="no chapters")
        ]
    )
    data = _dump(
        run_read("Tóm tắt chương 2", deps=_deps(planner))
    )
    assert data["status"] == "rejected"
    assert data["error_code"] == "unsupported_request"


def test_run_read_ambiguous_is_rejected(library) -> None:
    planner = FakeLlm(
        json_outputs=[parsed_request("summarize", "Python", 1, 3)]
    )
    data = _dump(run_read("Tóm tắt sách Python", deps=_deps(planner)))
    assert data["status"] == "rejected"
    assert data["error_code"] == "ambiguous_book"
    assert len(data["candidates"]) == 2


class _BudgetBomb(FakeLlm):
    def generate_text(self, system_prompt, user_prompt):
        raise BudgetExceededError(
            "The run used its whole LLM call budget."
        )


def test_run_read_budget_exceeded(library) -> None:
    planner = FakeLlm(
        json_outputs=[parsed_request("summarize", "Python Cơ Bản", 1, 8)]
    )
    data = _dump(
        run_read(
            "Tóm tắt sách Python Cơ Bản",
            deps=_deps(planner, _BudgetBomb()),
        )
    )
    assert data["status"] == "error"
    assert data["error_code"] == "budget_exceeded"


def test_run_read_missing_api_key_is_config_error(library, monkeypatch) -> None:
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    data = _dump(run_read("Tóm tắt sách Python Cơ Bản"))
    assert data["status"] == "error"
    assert data["error_code"] == "config_error"


def test_run_ingest_unforeseen_tool_error(input_dir, make_pdf) -> None:
    make_pdf(["alpha beta"], name="book.pdf")

    class FailingTool:
        calls = 0

        def call(self, name, arguments):
            self.calls += 1
            return {
                "status": "error",
                "error_code": "low_confidence",
                "message": "OCR confidence below threshold.",
            }

    data = _dump(
        run_ingest("book.pdf", deps=HarnessDeps(tools=FailingTool()))
    )
    assert data["status"] == "error"
    assert data["error_code"] == "tool_error"
    assert data["details"]["error_code"] == "low_confidence"
