from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from src.demo import messages, services
from src.demo.services import BookSummary, UploadedItem
from src.generator.schemas import BookInfo, QueryResponse

from demo_app_helpers import make_app

_PDF = b"%PDF-1.4\n"


def _texts(at: Any) -> str:
    parts: list[str] = []
    for group in (at.error, at.warning, at.info):
        for element in group:
            parts.append(str(getattr(element, "value", "")))
    return "\n".join(parts)


def _summary() -> BookSummary:
    return BookSummary(
        book_id=42,
        title="Sách A",
        total_pages=1,
        status="completed",
        text_pages=1,
        ocr_pages=0,
        empty_pages=0,
        mean_ocr_confidence=None,
        pages=[],
    )


def test_logging_ingestion_events_have_counts_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(services, "ingest_pdf", lambda *args, **kwargs: 42)
    monkeypatch.setattr(services, "_build_summary", lambda book_id, db_path: _summary())

    result = services.ingest_upload(
        [UploadedItem("secret-name.pdf", _PDF)], "pdf", "Sách thử", 1000, 200
    )

    assert result.status == "ok"
    assert "upload received kind=pdf files=1 total_bytes=9" in caplog.text
    assert "ingestion started kind=pdf" in caplog.text
    assert "ingestion finished status=ok book_id=42" in caplog.text
    assert "secret-name.pdf" not in caplog.text


def test_logging_question_events_have_lengths_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    question = "câu hỏi bí mật"
    answer = "nội dung bí mật"

    def fake_answer(query: str, *, db_path: Any, llm: Any) -> QueryResponse:
        return QueryResponse(
            status="ok", intent="get_content", content=answer, summary=None
        )

    monkeypatch.setattr(services, "answer_query", fake_answer)
    services.ask(question)

    assert f"question submitted query_chars={len(question)}" in caplog.text
    assert "answer returned status=ok intent=get_content error_code=None" in caplog.text
    assert question not in caplog.text
    assert answer not in caplog.text


def test_logging_validation_failure_has_code_only(
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING)
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.file_uploader[0].upload("secret.pdf", _PDF, "application/pdf")
    at.text_input(key="book_name").set_value("Sách thử")
    at.number_input[0].set_value(0)
    at.form_submit_button(key="ingest_submit").click().run()

    assert not at.exception
    assert "validation failed code=invalid_chunk_settings" in caplog.text
    assert "secret.pdf" not in caplog.text


def test_logging_file_has_no_private_text(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api_key = "test-key-999"
    question = "Câu hỏi bí mật riêng tư"
    answer = "Nội dung bí mật riêng tư"

    def fake_answer(query: str, *, db_path: Any, llm: Any) -> QueryResponse:
        return QueryResponse(
            status="ok",
            intent="get_content",
            book=BookInfo(book_id=7, title="Sách A", total_pages=3),
            start_page=1,
            end_page=3,
            content=answer,
        )

    monkeypatch.setattr(services, "answer_query", fake_answer)
    at = make_app(db_path, tmp_path, monkeypatch, api_key=api_key).run()
    at.text_area(key="question").set_value(question)
    at.form_submit_button(key="ask_submit").click().run()

    log_text = (tmp_path / "logs" / "demo.log").read_text(encoding="utf-8")
    assert "question submitted query_chars=" in log_text
    assert "answer returned status=ok intent=get_content" in log_text
    assert api_key not in log_text
    assert question not in log_text
    assert answer not in log_text
    assert "Traceback" not in log_text


def test_unexpected_render_error_shows_generic_message_and_recovers(
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    state = {"fail": True}

    def flaky_library() -> list[Any]:
        if state["fail"]:
            state["fail"] = False
            raise RuntimeError("boom secret")
        return []

    monkeypatch.setattr(services, "list_library", flaky_library)
    at = make_app(db_path, tmp_path, monkeypatch).run()

    assert not at.exception
    assert messages.VALIDATION_MESSAGES["internal_error"] in _texts(at)
    assert "Traceback" not in _texts(at)
    assert "boom secret" not in _texts(at)
    assert len([record for record in caplog.records if record.levelno == logging.ERROR]) == 1

    at.run()
    assert not at.exception
    assert len(at.form_submit_button) == 2
