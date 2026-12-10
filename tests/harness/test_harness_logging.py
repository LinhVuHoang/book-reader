from __future__ import annotations

import logging

import pytest

from src.harness import runner
from src.harness.runner import HarnessDeps, run_ingest, run_library, run_read

from harness_helpers import FakeLlm, parsed_request


def _grade():
    return {
        "faithfulness": 5,
        "coverage": 4,
        "outside_knowledge": False,
        "language_ok": True,
        "notes": "TOPSECRET_NOTES",
    }


def test_library_logs_do_not_leak_filter(
    library, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    result = run_library("SECRET_FILTER")
    assert result.status == "passed"
    text = caplog.text
    assert "flow=library" in text
    assert "harness plan ready" in text
    assert "harness run done" in text
    assert "SECRET_FILTER" not in text


def test_read_logs_do_not_leak_text(
    library, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    planner = FakeLlm(
        json_outputs=[parsed_request("summarize", "Python Cơ Bản", 1, 2)]
    )
    generator = FakeLlm(text_outputs=["SECRET_SUMMARY"])
    evaluator = FakeLlm(json_outputs=[_grade()])
    result = run_read(
        "SECRET_REQUEST",
        deps=HarnessDeps(
            planner_llm=planner,
            generator_llm=generator,
            evaluator_llm=evaluator,
        ),
    )
    assert result.status == "passed"
    text = caplog.text
    assert "flow=read" in text
    assert "harness evaluation finished" in text
    for secret in (
        "SECRET_REQUEST",
        "Python Cơ Bản",
        "SECRET_SUMMARY",
        "TOPSECRET_NOTES",
    ):
        assert secret not in text


def test_rejection_logs_warning(input_dir, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    result = run_ingest("SECRET_FILE.pdf")
    assert result.status == "rejected"
    assert any(
        record.levelno == logging.WARNING for record in caplog.records
    )
    assert "SECRET_FILE" not in caplog.text


def test_unexpected_error_logs_once(
    library, monkeypatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    def explode(plan, tools):
        raise RuntimeError("boom")

    monkeypatch.setattr(runner, "generate_library", explode)
    result = run_library()

    assert result.status == "error"
    assert result.error_code == "internal_error"
    errors = [
        record for record in caplog.records if record.levelno == logging.ERROR
    ]
    assert len(errors) == 1
    assert errors[0].exc_info is not None
