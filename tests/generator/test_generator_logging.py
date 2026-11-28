from __future__ import annotations

import logging
from pathlib import Path

import pytest

from config import settings
from config.logging_config import HANDLER_TAG, setup_logging
from src.generator.errors import LlmError
from src.generator.schemas import ParsedQuery
from src.generator.service import answer_query

from conftest import FakeLlm, parsed_query

_TITLE = "Đắc Nhân Tâm"


def test_successful_query_logs_intent_and_book_id(
    db_path: Path, library, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    response = answer_query(
        "query",
        db_path=db_path,
        llm=FakeLlm(parsed_query("summarize", _TITLE, 1, 2)),
    )
    assert response.status == "ok"
    assert "intent=summarize" in caplog.text
    assert f"book_id={library.main.id}" in caplog.text
    assert "status=ok" in caplog.text


def test_final_llm_error_logs_one_error(
    db_path: Path, library, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    llm = FakeLlm(parsed=parsed_query("summarize", _TITLE, 1, 1))
    llm.text_error = LlmError("llm failed")
    response = answer_query("query", db_path=db_path, llm=llm)
    assert response.error_code == "llm_error"
    assert "error_code=llm_error" in caplog.text
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 1


def test_unsupported_request_warns_without_error(
    db_path: Path, library, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    response = answer_query(
        "query",
        db_path=db_path,
        llm=FakeLlm(parsed_query("unsupported", reason="chapter 3")),
    )
    assert response.error_code == "unsupported_request"
    assert "error_code=unsupported_request" in caplog.text
    assert not [record for record in caplog.records if record.levelno == logging.ERROR]


def test_logs_contain_no_query_book_summary_or_key(
    db_path: Path,
    library,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key-123")
    log_path = tmp_path / "logs" / "book_reader.log"
    setup_logging("DEBUG", str(log_path))
    caplog.set_level(logging.DEBUG)

    llm = FakeLlm(
        parsed=ParsedQuery(intent="summarize", book_title=_TITLE),
        texts=["SECRET_SUMMARY_654"],
    )
    response = answer_query("SECRET_QUERY_321 summarize", db_path=db_path, llm=llm)
    assert response.status == "ok"

    for handler in logging.getLogger().handlers:
        if getattr(handler, HANDLER_TAG, False):
            handler.flush()
    logged = caplog.text + log_path.read_text(encoding="utf-8")
    for secret in (
        "SECRET_QUERY_321",
        "SECRET_BOOK_TEXT_987",
        "SECRET_SUMMARY_654",
        "test-key-123",
    ):
        assert secret not in logged
