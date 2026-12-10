from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.demo import messages, services
from src.demo.services import UploadedItem
from src.harness import HarnessResult

from demo_app_helpers import make_app


def _texts(at: Any) -> str:
    parts: list[str] = []
    for group in (
        at.caption,
        at.error,
        at.info,
        at.markdown,
        at.success,
        at.warning,
        at.title,
        at.header,
        at.subheader,
    ):
        for element in group:
            parts.append(str(getattr(element, "value", "")))
    for table in at.table:
        parts.append(str(getattr(table, "value", "")))
    return "\n".join(parts)


def _library_result(status: str = "passed") -> HarnessResult:
    return HarnessResult(
        flow="library",
        status=status,
        plan={"flow": "library", "title_contains": "Python"},
        generator={"books": [], "count": 1},
        evaluation={
            "passed": status == "passed",
            "checks": [
                {"name": "tool_ok", "passed": True, "detail": None},
                {"name": "matches_database", "passed": True, "detail": "db=1"},
            ],
            "scores": {"count": 1},
        },
        rounds=1,
        answer={
            "count": 1,
            "truncated": False,
            "books": [
                {
                    "book_id": 2,
                    "title": "Python Cơ Bản",
                    "total_pages": 12,
                    "status": "completed",
                }
            ],
        },
        stats={"tool_calls": 1, "llm_calls": 0, "rounds": 1, "seconds": 0.1},
    )


def test_harness_library_tab_shows_result(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        services, "harness_library", lambda *a, **k: _library_result()
    )
    at = make_app(db_path, tmp_path, monkeypatch).run()

    at.form_submit_button[2].click().run()

    assert not at.exception
    text = _texts(at)
    assert messages.HARNESS_STATUS_NAMES["passed"] in text
    assert messages.HARNESS_CHECK_NAMES["matches_database"] in text
    assert "Python Cơ Bản" in text


def test_harness_failed_result_shows_not_verified(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        services, "harness_library", lambda *a, **k: _library_result("failed")
    )
    at = make_app(db_path, tmp_path, monkeypatch).run()

    at.form_submit_button[2].click().run()

    assert messages.HARNESS_NOT_VERIFIED in _texts(at)


def test_harness_read_disabled_without_key(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = make_app(db_path, tmp_path, monkeypatch).run()
    at.radio(key="harness_mode").set_value(messages.HARNESS_MODE_READ).run()

    assert messages.HARNESS_READ_KEY_WARNING in _texts(at)
    assert at.form_submit_button[2].disabled is True


def test_harness_ambiguous_shows_candidates(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rejected = HarnessResult(
        flow="read",
        status="rejected",
        error_code="ambiguous_book",
        candidates=[
            {"book_id": 2, "title": "Python Cơ Bản", "total_pages": 12},
            {"book_id": 3, "title": "Python Nâng Cao", "total_pages": 9},
        ],
    )
    monkeypatch.setattr(services, "harness_read", lambda *a, **k: rejected)
    at = make_app(db_path, tmp_path, monkeypatch, api_key="key").run()
    at.radio(key="harness_mode").set_value(messages.HARNESS_MODE_READ).run()
    at.text_area(key="harness_request").set_value("Tóm tắt sách Python")
    at.form_submit_button[2].click().run()

    assert not at.exception
    text = _texts(at)
    assert messages.HARNESS_AMBIGUOUS_HEADER in text
    assert "Python Nâng Cao" in text
    assert len(at.selectbox) == 1


def test_harness_ingest_busy_returns_message(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert services._ingest_lock.acquire(blocking=False)
    try:
        result = services.harness_ingest(UploadedItem("book.pdf", b"%PDF-1.4\n"))
    finally:
        services._ingest_lock.release()
    assert result.status == "error"
    assert result.error_code == "busy"


def test_harness_ingest_unstages_on_failure(
    db_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, Any] = {}

    def fake_stage(name: str, data: bytes) -> str:
        calls["staged"] = name
        return "staged.pdf"

    def fake_run(*args: Any, **kwargs: Any) -> HarnessResult:
        return HarnessResult(flow="ingest", status="failed")

    def fake_unstage(name: str) -> None:
        calls["unstaged"] = name

    monkeypatch.setattr(services, "stage_pdf", fake_stage)
    monkeypatch.setattr(services, "run_ingest", fake_run)
    monkeypatch.setattr(services, "unstage", fake_unstage)

    result = services.harness_ingest(
        UploadedItem("book.pdf", b"%PDF-1.4\n"), "My Book"
    )

    assert result.status == "failed"
    assert calls["staged"] == "book.pdf"
    assert calls["unstaged"] == "staged.pdf"
