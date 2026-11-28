from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path

import pytest

from src.generator.__main__ import main
from src.generator.errors import LlmError, QueryParseError
from src.generator.service import answer_query

from conftest import FakeLlm, parsed_query

_TITLE = "Đắc Nhân Tâm"
_PAGE_CASES = [(None, None), (7, 7), (5, 10), (10, None), (None, 3)]


@pytest.mark.parametrize(("start", "end"), _PAGE_CASES)
def test_summarize_page_cases(
    start: int | None, end: int | None, db_path: Path, library
) -> None:
    llm = FakeLlm(parsed_query("summarize", _TITLE, start, end))
    response = answer_query("query", db_path=db_path, llm=llm)
    assert response.status == "ok"
    assert response.intent == "summarize"
    assert response.summary == "summary"
    assert response.content is None
    assert response.book is not None and response.book.book_id == library.main.id
    assert response.start_page is not None and response.end_page is not None
    assert response.start_page <= response.end_page


@pytest.mark.parametrize(("start", "end"), _PAGE_CASES)
def test_get_content_page_cases(
    start: int | None, end: int | None, db_path: Path, library
) -> None:
    llm = FakeLlm(parsed_query("get_content", _TITLE, start, end))
    response = answer_query("query", db_path=db_path, llm=llm)
    assert response.status == "ok"
    assert response.intent == "get_content"
    assert response.content is not None
    assert "[Page " in response.content
    assert response.summary is None
    assert llm.text_calls == 0


def test_known_errors_become_error_responses(db_path: Path, library) -> None:
    cases: list[tuple[str, FakeLlm, str]] = [
        ("", FakeLlm(), "invalid_query"),
        (
            "query",
            FakeLlm(json_error=QueryParseError("bad")),
            "parse_error",
        ),
        (
            "query",
            FakeLlm(parsed_query("unsupported", reason="chapter 3")),
            "unsupported_request",
        ),
        (
            "query",
            FakeLlm(parsed_query(start=0)),
            "invalid_page_range",
        ),
        (
            "query",
            FakeLlm(parsed_query(title="Unknown")),
            "book_not_found",
        ),
        (
            "query",
            FakeLlm(parsed_query(title="Python")),
            "ambiguous_book",
        ),
        (
            "query",
            FakeLlm(parsed_query(title="Sách Đang Xử Lý")),
            "book_not_ready",
        ),
        (
            "query",
            FakeLlm(parsed_query(start=99, end=100)),
            "page_out_of_range",
        ),
        (
            "query",
            FakeLlm(parsed_query(start=4, end=4)),
            "empty_content",
        ),
        (
            "query",
            FakeLlm(parsed_query(), text_error=LlmError("boom")),
            "llm_error",
        ),
    ]
    for query, llm, expected_code in cases:
        response = answer_query(query, db_path=db_path, llm=llm)
        assert response.status == "error"
        assert response.error_code == expected_code
        assert response.error_message


def test_ambiguous_error_includes_candidates(db_path: Path, library) -> None:
    response = answer_query(
        "query",
        db_path=db_path,
        llm=FakeLlm(parsed_query(title="Python")),
    )
    assert {candidate.book_id for candidate in response.candidates} == {
        library.basic.id,
        library.advanced.id,
    }


def test_unexpected_exception_is_internal_error(
    db_path: Path, library, monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    def boom(*_args, **_kwargs):
        raise RuntimeError("secret details")

    monkeypatch.setattr("src.generator.service.find_book", boom)
    caplog.set_level(logging.DEBUG)
    response = answer_query(
        "query", db_path=db_path, llm=FakeLlm(parsed_query())
    )
    assert response.status == "error"
    assert response.error_code == "internal_error"
    assert response.error_message == "Something went wrong"
    assert "secret details" not in response.model_dump_json()
    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert len(errors) == 1


def test_service_only_reads_database(db_path: Path, library) -> None:
    def counts() -> tuple[int, ...]:
        with sqlite3.connect(db_path) as connection:
            return tuple(
                connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("books", "pages", "chunks", "page_chunk")
            )

    before = counts()
    answer_query(
        "query",
        db_path=db_path,
        llm=FakeLlm(parsed_query("get_content", _TITLE, 1, 3)),
    )
    answer_query(
        "query",
        db_path=db_path,
        llm=FakeLlm(parsed_query("summarize", _TITLE, 1, 3)),
    )
    assert counts() == before


def test_cli_prints_json_and_exit_codes(
    db_path: Path, library, capsys: pytest.CaptureFixture[str]
) -> None:
    ok_code = main(
        ["summary"],
        llm=FakeLlm(parsed_query("summarize", _TITLE)),
        db_path=db_path,
    )
    ok_payload = json.loads(capsys.readouterr().out)
    assert ok_code == 0
    assert ok_payload["status"] == "ok"

    error_code = main(
        ["content"],
        llm=FakeLlm(parsed_query("get_content", "Unknown")),
        db_path=db_path,
    )
    error_payload = json.loads(capsys.readouterr().out)
    assert error_code == 1
    assert error_payload["status"] == "error"
    assert error_payload["error_code"] == "book_not_found"
