from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import streamlit as st

from config import settings
from src.demo import messages, services
from src.demo.messages import RESPONSE_MESSAGES
from src.demo.services import LibraryBook
from src.generator.schemas import BookInfo, QueryResponse

from demo_app_helpers import make_app

_FAKE_KEY = "test-key-123"
_QUESTION = "Tóm tắt sách Sách A"


def _ask(at: Any, question: str = _QUESTION) -> None:
    at.text_area(key="question").set_value(question)
    at.form_submit_button(key="ask_submit").click().run()


def _texts(at: Any) -> str:
    parts: list[str] = []
    for group in (
        at.caption,
        at.error,
        at.expander,
        at.info,
        at.markdown,
        at.success,
        at.warning,
        at.title,
        at.header,
        at.subheader,
    ):
        for element in group:
            parts.append(str(getattr(element, "value", getattr(element, "label", ""))))
    for table in at.table:
        parts.append(str(getattr(table, "value", "")))
    return "\n".join(parts)


def _response(**overrides: Any) -> QueryResponse:
    values: dict[str, Any] = {
        "status": "ok",
        "intent": "get_content",
        "book": BookInfo(book_id=7, title="Sách A", total_pages=10),
        "start_page": 2,
        "end_page": 4,
        "content": "Nội dung trang 2 đến 4",
        "warnings": ["Một trang bị thiếu."],
    }
    values.update(overrides)
    return QueryResponse(**values)


def test_questions_tab_warns_and_stays_disabled_without_key(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called: list[bool] = []

    def fake_ask(query: str) -> QueryResponse:
        called.append(True)
        return _response()

    monkeypatch.setattr(services, "ask", fake_ask)
    at = make_app(db_path, tmp_path, monkeypatch).run()

    assert not at.exception
    assert messages.KEY_WARNING in _texts(at)
    assert getattr(at.form_submit_button(key="ask_submit").proto, "disabled", False)
    assert called == []


def test_questions_tab_is_ready_with_key(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()

    assert not at.exception
    assert messages.KEY_STATUS_READY in _texts(at)
    assert not getattr(at.form_submit_button(key="ask_submit").proto, "disabled", False)


@pytest.mark.parametrize(
    "question",
    ["", "   ", "x" * (settings.QUERY_MAX_CHARS + 1)],
)
def test_invalid_question_shows_message_without_call(
    question: str,
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: list[bool] = []

    def fake_ask(query: str) -> QueryResponse:
        called.append(True)
        return _response()

    monkeypatch.setattr(services, "ask", fake_ask)
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    at.text_area(key="question").set_value(question)
    at.form_submit_button(key="ask_submit").click().run()

    assert not at.exception
    expected = (
        messages.VALIDATION_MESSAGES["question_too_long"]
        if len(question) > settings.QUERY_MAX_CHARS
        else messages.VALIDATION_MESSAGES["empty_question"]
    )
    assert expected in _texts(at)
    assert called == []


def test_example_buttons_fill_question_box(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        services,
        "list_library",
        lambda: [LibraryBook(7, "Sách A", 10, "completed")],
    )
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    expected = {
        "summary_whole": messages.EXAMPLE_SUMMARY_WHOLE.format(title="Sách A"),
        "summary_range": messages.EXAMPLE_SUMMARY_RANGE.format(
            title="Sách A", start=3, end=5
        ),
        "content_range": messages.EXAMPLE_CONTENT_RANGE.format(
            title="Sách A", start=3, end=5
        ),
        "content_whole": messages.EXAMPLE_CONTENT_WHOLE.format(title="Sách A"),
    }

    for key, question in expected.items():
        at.button(key=key).click().run()
        assert not at.exception
        assert at.text_area(key="question").value == question


def test_get_content_answer_shows_text_download_and_warnings(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []
    downloads: list[dict[str, Any]] = []
    real_download_button = st.download_button

    def fake_ask(query: str) -> QueryResponse:
        captured.append(query)
        return _response()

    def spy_download_button(*args: Any, **kwargs: Any) -> Any:
        downloads.append(kwargs)
        return real_download_button(*args, **kwargs)

    monkeypatch.setattr(services, "ask", fake_ask)
    monkeypatch.setattr(st, "download_button", spy_download_button)
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    question = "Cho nội dung sách Sách A trang 2 đến 4"
    _ask(at, question)

    assert not at.exception
    assert captured == [question]
    assert messages.ANSWER_HEADER_CONTENT.format(title="Sách A", start=2, end=4) in _texts(
        at
    )
    assert at.text_area(key="answer_content").value == "Nội dung trang 2 đến 4"
    download = at.download_button[0]
    assert messages.DOWNLOAD_LABEL in download.label
    assert downloads[0]["data"].decode("utf-8") == "Nội dung trang 2 đến 4"
    assert downloads[0]["file_name"] == messages.DOWNLOAD_FILE_NAME.format(
        title="Sách A", start=2, end=4
    )
    assert messages.WARNINGS_HEADER in _texts(at)
    assert "Một trang bị thiếu." in _texts(at)


def test_summarize_answer_shows_summary_and_header(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        services,
        "ask",
        lambda query: _response(
            intent="summarize", content=None, summary="Tóm tắt giả", warnings=[]
        ),
    )
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ask(at)

    assert not at.exception
    assert messages.ANSWER_HEADER_SUMMARY.format(title="Sách A", start=2, end=4) in _texts(
        at
    )
    assert "Tóm tắt giả" in _texts(at)
    assert len(at.download_button) == 0


def test_truncated_answer_button_fills_continuation_question(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        services,
        "ask",
        lambda query: _response(truncated=True, next_page=5, warnings=[]),
    )
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ask(at)

    assert not at.exception
    assert messages.TRUNCATED_INFO.format(next_page=5) in _texts(at)
    at.button(key="continue_question").click().run()
    assert at.text_area(key="question").value == messages.continuation_question(
        "Sách A", 5
    )


@pytest.mark.parametrize("code", list(RESPONSE_MESSAGES))
def test_error_answers_show_mapped_message(
    code: str,
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidates = [BookInfo(book_id=9, title="Sách B", total_pages=12)]
    monkeypatch.setattr(
        services,
        "ask",
        lambda query: QueryResponse(
            status="error", error_code=code, candidates=candidates
        ),
    )
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ask(at)

    assert not at.exception
    assert RESPONSE_MESSAGES[code] in _texts(at)
    if code == "ambiguous_book":
        assert messages.AMBIGUOUS_HEADER in _texts(at)
        assert "Sách B" in _texts(at)


def test_answer_survives_sidebar_refresh(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "ask", lambda query: _response(warnings=[]))
    at = make_app(db_path, tmp_path, monkeypatch, api_key=_FAKE_KEY).run()
    _ask(at)
    at.sidebar.button[0].click().run()

    assert not at.exception
    assert at.text_area(key="answer_content").value == "Nội dung trang 2 đến 4"
